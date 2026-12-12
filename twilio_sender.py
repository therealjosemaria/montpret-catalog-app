"""
twilio_sender.py — WhatsApp sends + sales handoff (1 retry).
"""

import json
import logging
from config import app_config

logger = logging.getLogger("montpret")


def send_text(to_number: str, body: str) -> bool:
    """Send a plain WhatsApp text message. Returns True on success."""
    try:
        msg = app_config.twilio_client.messages.create(
            from_=app_config.env["TWILIO_WHATSAPP_NUMBER"],
            to=to_number,
            body=body,
        )
        logger.info("send_text success to=%s sid=%s body_len=%d", to_number, msg.sid, len(body))
        return True
    except Exception as exc:
        logger.error("send_text failed to %s: %s", to_number, exc, exc_info=True)
        return False


def send_template(to_number: str, content_sid: str, content_variables: dict = None) -> bool:
    """Send a content template (interactive list or message template). Returns True on success."""
    try:
        create_params = {
            "from_": app_config.env["TWILIO_WHATSAPP_NUMBER"],
            "to": to_number,
            "content_sid": content_sid,
        }

        if content_variables:
            # Twilio expects content_variables as a JSON string
            create_params["content_variables"] = json.dumps(content_variables)

        msg = app_config.twilio_client.messages.create(**create_params)
        logger.info("send_template success to=%s sid=%s template=%s", to_number, msg.sid, content_sid[-8:])
        return True
    except Exception as exc:
        logger.error(
            "send_template failed to %s (sid=%s): %s",
            to_number,
            content_sid,
            exc,
            exc_info=True,
        )
        return False


def send_diameter_list(to_number: str) -> bool:
    return send_template(to_number, app_config.env["DIAMETER_TEMPLATE_SID"])


def send_length_list(to_number: str) -> bool:
    return send_template(to_number, app_config.env["LENGTH_TEMPLATE_SID"])


def send_sales_handoff(quote_data: dict, user_id: str) -> bool:
    """
    Send WhatsApp handoff to both sales numbers using approved template.
    Retry max 1 per number on failure.
    Returns True if at least one send eventually successful.

    Template variables (1-9):
    1: client_name, 2: client_phone, 3: delivery_zone, 4: diameter,
    5: length, 6: quantity, 7: total_formatted, 8: formatted_date_bo,
    9: inbound_whatsapp_number
    """
    sales_numbers = [
        f"whatsapp:{app_config.env['SALES_HANDOFF_NUMBER']}",
        f"whatsapp:{app_config.env['SALES_HANDOFF_NUMBER_2']}",
    ]

    template_sid = app_config.env["SALES_HANDOFF_TEMPLATE_SID"]

    # Build content variables dict (string keys "1" through "9")
    content_variables = {
        "1": quote_data.get("customer_name", "N/A"),
        "2": quote_data.get("customer_phone", "N/A"),
        "3": quote_data.get("transport_zone", "N/A"),
        "4": str(quote_data.get("diameter", "N/A")),
        "5": str(quote_data.get("length", "N/A")),
        "6": str(quote_data.get("quantity", "N/A")),
        "7": f"Bs {quote_data.get('total_price', 0):.2f}",
        "8": quote_data.get("created_at_bo", "N/A"),  # Note: to_dict() uses "created_at_bo" not "created_at_bo_str"
        "9": user_id,
    }

    logger.debug("sales_handoff content_variables: %s", content_variables)

    success_count = 0

    for sales_number in sales_numbers:
        logger.info("sales_handoff attempt to=%s template=%s", sales_number, template_sid[-8:])

        # First attempt
        if send_template(sales_number, template_sid, content_variables):
            logger.info("sales_handoff success on first attempt to=%s", sales_number)
            success_count += 1
            continue

        logger.warning("Sales handoff first attempt failed to %s, retrying once.", sales_number)

        # Retry
        if send_template(sales_number, template_sid, content_variables):
            logger.info("sales_handoff success on retry to=%s", sales_number)
            success_count += 1
        else:
            logger.critical("Sales handoff FAILED after retry to %s", sales_number)

    if success_count == 0:
        logger.critical("Sales handoff FAILED to ALL numbers")
        return False

    if success_count < len(sales_numbers):
        logger.warning("Sales handoff succeeded to %d/%d numbers", success_count, len(sales_numbers))

    return True
