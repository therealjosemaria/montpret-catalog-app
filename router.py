"""
router.py — (stage + event) → Intent FSM routing.
"""

from enum import Enum


class Intent(Enum):
    GO_TO_QUOTE = "GO_TO_QUOTE"
    SELECT_DIAMETER = "SELECT_DIAMETER"
    SELECT_LENGTH = "SELECT_LENGTH"
    ENTER_QUANTITY = "ENTER_QUANTITY"
    ENTER_TRANSPORT_ZONE = "ENTER_TRANSPORT_ZONE"
    ENTER_NAME = "ENTER_NAME"
    ENTER_PHONE = "ENTER_PHONE"
    GO_TO_MENU = "GO_TO_MENU"
    CONTACT_SALES = "CONTACT_SALES"
    VIEW_CATALOGUE = "VIEW_CATALOGUE"
    VIEW_LAST_QUOTE = "VIEW_LAST_QUOTE"


class EventType(Enum):
    MENU_SELECTION = "MENU_SELECTION"
    LIST_SELECTION = "LIST_SELECTION"
    TEXT_INPUT = "TEXT_INPUT"


# Menu ID → Intent mapping
_MENU_INTENT = {
    "cotización": Intent.GO_TO_QUOTE,
    "catálogo": Intent.VIEW_CATALOGUE,
    "ejecutivo": Intent.CONTACT_SALES,
    "uCotización": Intent.VIEW_LAST_QUOTE,
    "yes_contact_sales": Intent.CONTACT_SALES,
    "no_contact_sales": Intent.GO_TO_MENU,
}


def route(stage: str, event_type: EventType, value: str | int) -> Intent | None:
    """
    Given current stage and inbound event, return the Intent to execute.
    Returns None if routing is invalid (no valid transition).
    """

    if stage == "MENU":
        if event_type == EventType.MENU_SELECTION:
            return _MENU_INTENT.get(value)
        # Greeting / free text when at menu → treat as wanting menu
        if event_type == EventType.TEXT_INPUT:
            return Intent.GO_TO_MENU
        return None

    if stage == "QUOTE":
        # Expecting diameter or length list selection, or text input
        if event_type == EventType.LIST_SELECTION:
            # Orchestrator determines if this is diameter or length
            # based on session temp state
            return Intent.SELECT_DIAMETER  # placeholder; orchestrator refines
        if event_type == EventType.TEXT_INPUT:
            # Router returns generic; orchestrator already validated
            # the correct sub-step (quantity/name/phone) in classify
            return Intent.ENTER_QUANTITY  # overridden below by orchestrator mapping
        # Menu selection during quote → allow menu nav
        if event_type == EventType.MENU_SELECTION:
            return _MENU_INTENT.get(value)
        return None

    if stage == "QUOTE_COMPLETE":
        if event_type == EventType.MENU_SELECTION:
            return _MENU_INTENT.get(value)
        if event_type == EventType.TEXT_INPUT:
            return Intent.GO_TO_MENU
        return None

    if stage == "CATALOGUE":
        if event_type == EventType.MENU_SELECTION:
            return _MENU_INTENT.get(value)
        if event_type == EventType.TEXT_INPUT:
            return Intent.GO_TO_MENU
        return None

    return None
