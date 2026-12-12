"""
alert_service.py — SendGrid error alerts.
"""

import logging
import traceback
from config import app_config

logger = logging.getLogger("montpret")


def send_alert(subject: str, body: str) -> bool:
    """
    Send an error alert email via SendGrid.
    Returns True on success. Never raises — logs errors internally.
    """
    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail

        message = Mail(
            from_email=app_config.env["SENDGRID_FROM_EMAIL"],
            to_emails=app_config.env["SENDGRID_TO_EMAIL"],
            subject=f"[Montpret Alert] {subject}",
            html_content=f"<pre>{body}</pre>",
        )

        sg = SendGridAPIClient(app_config.env["SENDGRID_API_KEY"])
        response = sg.send(message)
        logger.info("Alert email sent: %s (status=%s)", subject, response.status_code)
        return True

    except Exception as exc:
        logger.error("Failed to send alert email: %s", exc, exc_info=True)
        return False


def alert_startup_failure(error: str):
    send_alert("Startup Failure", error)


def alert_sales_handoff_failure(user_id: str, error: str):
    send_alert(
        "Sales Handoff Failure",
        f"User: {user_id}\nError: {error}",
    )


def alert_unhandled_exception(exc: Exception, context: str = ""):
    tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
    send_alert(
        "Unhandled Exception",
        f"Context: {context}\n\n{''.join(tb)}",
    )
