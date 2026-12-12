"""
app.py — Flask webhook receiver, transport-level checks, action executor.

Processing order (spec §9):
  1. Transport-level checks (this file)
  2-8. Orchestrator (orchestrator.py)
  9. Execute actions via TwilioSender, return HTTP 200
"""

import os
import sys
import uuid
import time
import logging
import logging.handlers
from datetime import datetime, timezone

from flask import Flask, request

# ---------------------------------------------------------------------------
# Logging setup — before any imports that use logger
# ---------------------------------------------------------------------------
LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
os.makedirs(LOG_DIR, exist_ok=True)

logger = logging.getLogger("montpret")
logger.setLevel(logging.DEBUG)

# Formatter — UTC ISO 8601
formatter = logging.Formatter(
    fmt="%(asctime)s [%(levelname)s] %(name)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
formatter.converter = lambda *_: datetime.now(timezone.utc).timetuple()

# File handler — daily rotation
file_handler = logging.handlers.TimedRotatingFileHandler(
    os.path.join(LOG_DIR, "app.log"),
    when="midnight",
    interval=1,
    backupCount=30,
    utc=True,
)
file_handler.setFormatter(formatter)
file_handler.setLevel(logging.DEBUG)

# Stdout handler
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(formatter)
stdout_handler.setLevel(logging.DEBUG)

logger.addHandler(file_handler)
logger.addHandler(stdout_handler)

# ---------------------------------------------------------------------------
# App init + startup (hard-fail)
# ---------------------------------------------------------------------------
from config import app_config  # noqa: E402
from orchestrator import handle_request, Action  # noqa: E402
from state_manager import state_manager  # noqa: E402
import twilio_sender as ts  # noqa: E402
import alert_service  # noqa: E402

from twilio.request_validator import RequestValidator  # noqa: E402

try:
    app_config.init()
except SystemExit:
    raise
except Exception as exc:
    logger.critical("startup_failure: %s", exc, exc_info=True)
    alert_service.alert_startup_failure(str(exc))
    sys.exit(1)

# Start background cleanup (every 5 min, purges sessions > 16 min inactive)
state_manager.start_cleanup_loop()

_validator = RequestValidator(app_config.env["TWILIO_AUTH_TOKEN"])

app = Flask(__name__)

MAX_BODY_SIZE = 256 * 1024  # 256 KB


# ---------------------------------------------------------------------------
# Webhook — Step 1: Transport-level checks
# ---------------------------------------------------------------------------
@app.route("/webhook", methods=["POST"])
def webhook():
    event_id = str(uuid.uuid4())

    # --- Transport check 1: body size ---
    content_length = request.content_length or 0
    if content_length > MAX_BODY_SIZE:
        logger.warning(
            "event=%s transport_reject=body_too_large size=%d",
            event_id,
            content_length,
        )
        return "", 400

    # --- Transport check 2: Twilio signature ---
    signature = request.headers.get("X-Twilio-Signature", "")

    proto = request.headers.get("X-Forwarded-Proto", "https")
    host = request.headers.get("X-Forwarded-Host", request.host)
    url = f"{proto}://{host}{request.path}"
    params = request.form.to_dict()

    if not _validator.validate(url, params, signature):
        logger.warning("event=%s transport_reject=invalid_signature", event_id)
        return "", 403

    # --- Extract payload ---
    user_id = params.get("From", "")
    message_sid = params.get("MessageSid", event_id)
    message_type = params.get("MessageType", "text")
    body = params.get("Body", "")
    list_id = params.get("ListId")

    # Sanitize user input for logging
    safe_body_len = len(body)
    safe_list_id = list_id[:50] if list_id else None

    logger.info(
        "event=%s user=%s stage=received type=%s body_len=%d list_id=%s",
        event_id,
        user_id,
        message_type,
        safe_body_len,
        safe_list_id,
    )

    # --- Steps 2-8: Orchestrate ---
    try:
        action_list = handle_request(
            user_id=user_id,
            message_sid=message_sid,
            message_type=message_type,
            body=body,
            list_id=list_id,
            event_id=event_id,
        )
    except Exception as exc:
        logger.error(
            "event=%s unhandled_exception: %s", event_id, exc, exc_info=True
        )
        alert_service.alert_unhandled_exception(exc, context=f"event={event_id}")
        return "", 500

    # --- Step 9: Execute actions via TwilioSender ---
    logger.debug(
        "event=%s action_count=%d order=%s",
        event_id,
        len(action_list.actions),
        [f"{a.kind}:{a.body[:30] if a.kind == 'text' else a.template_sid[-8:]}"
         for a in action_list.actions]
    )
    for i, action in enumerate(action_list.actions):
        _execute_action(user_id, action, event_id)
        # Add 300ms delay between messages to ensure WhatsApp delivery order
        if i < len(action_list.actions) - 1:
            time.sleep(0.5)

    return "", 200


def _execute_action(user_id: str, action: Action, event_id: str):
    """Execute a single action returned by the orchestrator."""
    if action.kind == "noop":
        return

    if action.kind == "text":
        success = ts.send_text(user_id, action.body)
        if not success:
            logger.error(
                "event=%s action=text send_failed user=%s", event_id, user_id
            )

    elif action.kind == "list":
        success = ts.send_template(user_id, action.template_sid)
        if not success:
            logger.error(
                "event=%s action=list send_failed user=%s sid=%s",
                event_id,
                user_id,
                action.template_sid,
            )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logger.info("Montpret WhatsApp Bot starting on port 5000")
    app.run(host="0.0.0.0", port=5000)
