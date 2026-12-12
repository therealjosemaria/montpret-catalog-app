"""
orchestrator.py — Flow coordination.

Request Processing Order (Strict, per TTL+Dedup Invariant):
  1. Transport checks (app.py)
  2. Load session — do NOT delete if expired
  3. Dedup check (BEFORE any mutation)
     - If hit → return cached/no-op, STOP
  4. TTL evaluation (AFTER dedup)
     - If expired → delete + recreate session, send TTL message + standard menu, STOP
  5. Rate limit
  6. Validator (7-step pipeline)
  7. Router
  8. Business logic (CAS for quote gen + sales handoff only)
  9. Build actions
  (app.py sends via TwilioSender, returns HTTP 200)

Prohibited patterns:
  - Dedup after session deletion
  - TTL destruction before dedup
  - Partial reset (stage-only)
"""

import os
import logging
from dataclasses import dataclass, field

from state_manager import state_manager, Session, metrics
from router import route, Intent, EventType
from validator import (
    validate_diameter,
    validate_length,
    validate_menu,
    validate_quantity,
    validate_transport_zone,
    validate_name,
    validate_phone,
    validate_free_text,
)
from pricing_engine import calculate_price
from quote import Quote
from config import app_config
import response_builder as rb
import twilio_sender as ts
import alert_service

logger = logging.getLogger("montpret")

_CATALOGUE_PATH = os.path.join(os.path.dirname(__file__), "catalogue.txt")
with open(_CATALOGUE_PATH, "r", encoding="utf-8") as f:
    CATALOGUE_TEXT = f.read()


# ---------------------------------------------------------------------------
# Action types
# ---------------------------------------------------------------------------
@dataclass
class Action:
    kind: str  # "text", "list", "noop"
    body: str = ""
    template_sid: str = ""


@dataclass
class ActionList:
    actions: list[Action] = field(default_factory=list)

    def add_text(self, body: str):
        self.actions.append(Action(kind="text", body=body))

    def add_list(self, template_sid: str):
        self.actions.append(Action(kind="list", template_sid=template_sid))

    def noop(self):
        self.actions.append(Action(kind="noop"))


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def handle_request(
    user_id: str,
    message_sid: str,
    message_type: str,
    body: str,
    list_id: str | None,
    event_id: str = "",
) -> ActionList:
    result = ActionList()

    # ── Step 2: Load session (do NOT delete if expired) ──
    session = state_manager.get_or_create_session(user_id)

    # ── Step 3: Dedup check (BEFORE any mutation) ──
    cached = state_manager.check_dedup(session, message_sid)
    if cached is not None:
        logger.info(
            "event=%s user=%s dedupe_hit=true message_sid=%s",
            event_id, user_id, message_sid,
        )
        result.noop()
        return result  # STOP

    # ── Step 4: TTL evaluation (AFTER dedup) ──
    if session.is_expired():
        logger.info(
            "event=%s user=%s session_expired=true", event_id, user_id
        )
        # Record dedup on the OLD session before replacing it
        state_manager.record_dedup(session, message_sid, "ttl_expired")

        # Delete full session, create fresh
        session = state_manager.reset_session(user_id)

        # Copy the dedup entry to the new session so re-delivery is caught
        state_manager.record_dedup(session, message_sid, "ttl_expired")

        result.add_text(rb.session_expired())
        _send_dynamic_menu(session, result)
        return result  # STOP — no further processing

    # Touch activity timestamp (session is alive)
    session.touch()

    # ── Step 5: Rate limit ──
    if state_manager.check_rate_limit(session):
        logger.warning(
            "event=%s user=%s rate_limited=true", event_id, user_id
        )
        result.add_text(rb.rate_limited())
        state_manager.record_dedup(session, message_sid)
        return result

    # ── Step 6: Validator (7-step pipeline) ──
    event_type, validated_value, validation_error = _classify_and_validate(
        session, message_type, body, list_id
    )

    if validation_error:
        # NO routing, NO business logic, NO state mutation, NO version increment
        session.invalid_attempts += 1

        logger.info(
            "event=%s user=%s stage=%s validation_failed=true "
            "invalid_attempts=%d error=%s",
            event_id, user_id, session.stage,
            session.invalid_attempts, validation_error,
        )

        if session.invalid_attempts > 3:
            session.invalid_attempts = 0
            session.stage = "MENU"
            session.temp_diameter = None
            session.temp_length = None
            result.add_text(rb.invalid_input_limit())
            _send_dynamic_menu(session, result)
        else:
            result.add_text(validation_error)
            # Re-send the appropriate list if in QUOTE stage
            if session.stage == "QUOTE":
                if session.temp_diameter is None:
                    result.add_list(app_config.env["DIAMETER_TEMPLATE_SID"])
                elif session.temp_length is None:
                    result.add_list(app_config.env["LENGTH_TEMPLATE_SID"])

        state_manager.record_dedup(session, message_sid)
        return result

    # ── Step 7: Router ──
    intent = route(session.stage, event_type, validated_value)

    # Refine TEXT_INPUT intent in QUOTE stage based on sub-step
    if (
        intent == Intent.ENTER_QUANTITY
        and session.stage == "QUOTE"
        and event_type == EventType.TEXT_INPUT
    ):
        if session.temp_quantity is not None and session.temp_transport_zone is None:
            intent = Intent.ENTER_TRANSPORT_ZONE
        elif session.temp_transport_zone is not None and session.temp_name is None:
            intent = Intent.ENTER_NAME
        elif session.temp_name is not None and session.temp_phone is None:
            intent = Intent.ENTER_PHONE

    logger.info(
        "event=%s user=%s stage=%s intent=%s version=%d invalid_attempts=%d",
        event_id, user_id, session.stage,
        intent.value if intent else "NONE",
        session.version, session.invalid_attempts,
    )

    if intent is None:
        _send_greeting_if_needed(session, result)
        _send_dynamic_menu(session, result)
        state_manager.record_dedup(session, message_sid)
        return result

    # Reset invalid_attempts on successful valid input
    session.invalid_attempts = 0

    # ── Step 8: Business logic ──
    _execute_intent(session, intent, validated_value, user_id, event_id, result)

    # ── Record dedup ──
    state_manager.record_dedup(session, message_sid)

    return result


# ---------------------------------------------------------------------------
# Classify + validate (step 6)
# ---------------------------------------------------------------------------
def _classify_and_validate(
    session: Session,
    message_type: str,
    body: str,
    list_id: str | None,
) -> tuple[EventType, str | int | None, str | None]:

    if message_type == "interactive" and list_id:
        # Try menu first
        menu_result = validate_menu(list_id)
        if menu_result.ok:
            return EventType.MENU_SELECTION, menu_result.value, None

        # Diameter (QUOTE stage, no diameter yet)
        if session.stage == "QUOTE" and session.temp_diameter is None:
            diam_result = validate_diameter(list_id)
            if diam_result.ok:
                return EventType.LIST_SELECTION, diam_result.value, None
            return EventType.LIST_SELECTION, None, diam_result.error_msg

        # Length (QUOTE stage, diameter set, no length yet)
        if (
            session.stage == "QUOTE"
            and session.temp_diameter is not None
            and session.temp_length is None
        ):
            len_result = validate_length(list_id)
            if len_result.ok:
                return EventType.LIST_SELECTION, len_result.value, None
            return EventType.LIST_SELECTION, None, len_result.error_msg

        # MENU stage but invalid menu ID
        if session.stage == "MENU":
            return EventType.MENU_SELECTION, None, menu_result.error_msg

        # Fallback
        diam_result = validate_diameter(list_id)
        if diam_result.ok:
            return EventType.LIST_SELECTION, diam_result.value, None
        len_result = validate_length(list_id)
        if len_result.ok:
            return EventType.LIST_SELECTION, len_result.value, None

        return EventType.LIST_SELECTION, None, "Selección no válida."

    # Text input during QUOTE stage — determine which step we're at
    if session.stage == "QUOTE":
        # Still waiting for diameter or length list selection
        if session.temp_diameter is None:
            return EventType.TEXT_INPUT, None, "Por favor selecciona una opción del listado de diámetros."
        if session.temp_length is None:
            return EventType.TEXT_INPUT, None, "Por favor selecciona una opción del listado de largos."
        # Quantity step
        if session.temp_quantity is None:
            qty_result = validate_quantity(body)
            if qty_result.ok:
                return EventType.TEXT_INPUT, qty_result.value, None
            return EventType.TEXT_INPUT, None, qty_result.error_msg
        # Transport zone step
        if session.temp_transport_zone is None:
            transport_result = validate_transport_zone(body)
            if transport_result.ok:
                return EventType.TEXT_INPUT, transport_result.value, None
            return EventType.TEXT_INPUT, None, transport_result.error_msg
        # Name step
        if session.temp_name is None:
            name_result = validate_name(body)
            if name_result.ok:
                return EventType.TEXT_INPUT, name_result.value, None
            return EventType.TEXT_INPUT, None, name_result.error_msg
        # Phone step
        if session.temp_phone is None:
            phone_result = validate_phone(body)
            if phone_result.ok:
                return EventType.TEXT_INPUT, phone_result.value, None
            return EventType.TEXT_INPUT, None, phone_result.error_msg

    # Generic free text
    ft_result = validate_free_text(body)
    if ft_result.ok:
        return EventType.TEXT_INPUT, ft_result.value, None
    return EventType.TEXT_INPUT, None, ft_result.error_msg


# ---------------------------------------------------------------------------
# Intent execution (step 8)
# ---------------------------------------------------------------------------
def _execute_intent(
    session: Session,
    intent: Intent,
    value: str | int | None,
    user_id: str,
    event_id: str,
    result: ActionList,
):
    if intent == Intent.GO_TO_MENU:
        session.stage = "MENU"
        _send_greeting_if_needed(session, result)
        _send_dynamic_menu(session, result)

    elif intent == Intent.GO_TO_QUOTE:
        session.stage = "QUOTE"
        session.temp_diameter = None
        session.temp_length = None
        session.temp_quantity = None
        session.temp_transport_zone = None
        session.temp_name = None
        session.temp_phone = None
        session.invalid_attempts = 0
        result.add_list(app_config.env["DIAMETER_TEMPLATE_SID"])

    elif intent == Intent.SELECT_DIAMETER:
        if session.temp_diameter is None:
            session.temp_diameter = value
            result.add_list(app_config.env["LENGTH_TEMPLATE_SID"])
        elif session.temp_length is None:
            session.temp_length = value
            result.add_text(rb.prompt_quantity())

    elif intent == Intent.SELECT_LENGTH:
        session.temp_length = value
        result.add_text(rb.prompt_quantity())

    elif intent == Intent.ENTER_QUANTITY:
        session.temp_quantity = value
        result.add_text(rb.prompt_transport_zone())

    elif intent == Intent.ENTER_TRANSPORT_ZONE:
        session.temp_transport_zone = value
        result.add_text(rb.prompt_name())

    elif intent == Intent.ENTER_NAME:
        session.temp_name = value
        # Suggest phone from WhatsApp number (strip "whatsapp:" prefix)
        suggested_phone = user_id.replace("whatsapp:", "")
        result.add_text(rb.prompt_phone(suggested_phone))

    elif intent == Intent.ENTER_PHONE:
        session.temp_phone = value
        _handle_generate_quote(session, user_id, event_id, result)

    elif intent == Intent.VIEW_CATALOGUE:
        session.stage = "CATALOGUE"
        result.add_text(CATALOGUE_TEXT)
        _send_dynamic_menu(session, result)

    elif intent == Intent.CONTACT_SALES:
        _handle_sales_handoff(session, user_id, event_id, result)

    elif intent == Intent.VIEW_LAST_QUOTE:
        _handle_view_last_quote(session, result)


def _handle_generate_quote(
    session: Session,
    user_id: str,
    event_id: str,
    result: ActionList,
):
    """CAS-protected quote generation — called after all inputs collected."""
    expected_version = session.version
    diameter = session.temp_diameter
    length = session.temp_length
    quantity = session.temp_quantity

    if diameter is None or length is None or quantity is None:
        result.add_text(rb.concurrency_error())
        return

    unit_price, total_price = calculate_price(diameter, length, quantity)
    if unit_price is None:
        logger.warning(
            "event=%s user=%s quote_not_found diameter=%r length=%r quantity=%d",
            event_id, user_id, diameter, length, quantity,
        )
        result.add_text(rb.quote_not_found())
        return

    if not state_manager.compare_and_swap(session, expected_version):
        logger.warning(
            "event=%s user=%s optimistic_conflict=quote_gen "
            "expected=%d actual=%d",
            event_id, user_id, expected_version, session.version,
        )
        result.add_text(rb.concurrency_error())
        return

    quote = Quote(
        diameter=diameter,
        length=length,
        quantity=quantity,
        unit_price=unit_price,
        total_price=total_price,
        transport_zone=session.temp_transport_zone or "",
        customer_name=session.temp_name or "",
        customer_phone=session.temp_phone or "",
    )
    session.last_quote = quote
    session.stage = "QUOTE_COMPLETE"
    session.temp_diameter = None
    session.temp_length = None
    session.temp_quantity = None
    session.temp_transport_zone = None
    session.temp_name = None
    session.temp_phone = None

    result.add_text(rb.quote_summary(quote))
    # Show contact sales prompt (Si/No) after quote
    result.add_list(app_config.env["CONTACT_SALES_PROMPT_SID"])


def _handle_sales_handoff(
    session: Session, user_id: str, event_id: str, result: ActionList
):
    """CAS-protected sales handoff."""
    expected_version = session.version

    if not state_manager.compare_and_swap(session, expected_version):
        logger.warning(
            "event=%s user=%s optimistic_conflict=sales_handoff "
            "expected=%d actual=%d",
            event_id, user_id, expected_version, session.version,
        )
        result.add_text(rb.concurrency_error())
        return

    # Build quote data dict for template
    if session.has_active_quote():
        quote_data = session.last_quote.to_dict()
    else:
        # No active quote - populate with placeholder values
        quote_data = {
            "customer_name": "Sin cotización",
            "customer_phone": "N/A",
            "transport_zone": "N/A",
            "diameter": "N/A",
            "length": "N/A",
            "quantity": "N/A",
            "total_price": 0,
            "created_at_bo": "N/A",
        }

    success = ts.send_sales_handoff(quote_data, user_id)

    if success:
        result.add_text(rb.sales_confirmation())
    else:
        logger.critical(
            "event=%s user=%s sales_handoff_failed=true after_retry=true",
            event_id, user_id,
        )
        alert_service.alert_sales_handoff_failure(user_id, "Failed after 1 retry")
        result.add_text(rb.sales_handoff_failure())


def _handle_view_last_quote(session: Session, result: ActionList):
    if session.has_active_quote():
        result.add_text(rb.quote_summary(session.last_quote))
    else:
        result.add_text("Por favor realiza una cotización primero")
    _send_dynamic_menu(session, result)


# ---------------------------------------------------------------------------
# Greeting (only once per session)
# ---------------------------------------------------------------------------
def _send_greeting_if_needed(session: Session, result: ActionList):
    """Send greeting only if not yet sent in this session."""
    if not session.greeting_sent:
        result.add_text(rb.greeting())
        session.greeting_sent = True


# ---------------------------------------------------------------------------
# Dynamic menu
# ---------------------------------------------------------------------------
def _send_dynamic_menu(session: Session, result: ActionList):
    # Single 4-option menu always (includes "Ver última cotización")
    result.add_list(app_config.env["MENU_TEMPLATE_SID"])
