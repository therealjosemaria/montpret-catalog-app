"""
config.py — Environment loading, Twilio list fetch, hard-fail startup.
"""

import os
import sys
import logging
from dotenv import load_dotenv
from twilio.rest import Client

logger = logging.getLogger("montpret")

# ---------------------------------------------------------------------------
# Required env vars
# ---------------------------------------------------------------------------
REQUIRED_ENV = [
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_WHATSAPP_NUMBER",
    "DIAMETER_TEMPLATE_SID",
    "LENGTH_TEMPLATE_SID",
    "MENU_TEMPLATE_SID",
    "CONTACT_SALES_PROMPT_SID",
    "SALES_HANDOFF_NUMBER",
    "SALES_HANDOFF_NUMBER_2",
    "SALES_HANDOFF_TEMPLATE_SID",
    "SENDGRID_API_KEY",
    "SENDGRID_FROM_EMAIL",
    "SENDGRID_TO_EMAIL",
]


def _load_env() -> dict:
    """Load .env and validate all required vars exist."""
    load_dotenv()
    cfg: dict = {}
    missing = []
    for key in REQUIRED_ENV:
        val = os.environ.get(key)
        if not val:
            missing.append(key)
        else:
            cfg[key] = val
    if missing:
        logger.critical("startup_failure: missing env vars: %s", missing)
        sys.exit(1)
    return cfg


def _fetch_list_item_ids(client: Client, content_sid: str) -> frozenset:
    """
    Fetch a Twilio Content Template and extract the list-picker item IDs.
    Returns a frozenset of valid selection IDs (strings).
    """
    try:
        content = client.content.v1.contents(content_sid).fetch()
        # Content templates store body in .types dict
        # For list_picker type: types.whatsapp.body -> actions -> items -> id
        types_data = content.types

        # Twilio Content API returns types as a dict keyed by channel
        # The list picker items are under 'twilio/list-picker' or similar
        item_ids = set()

        # Navigate the content structure to extract item IDs
        # types is a dict like {'twilio/list-picker': {'body': ..., 'items': [...]}}
        for type_key, type_val in types_data.items():
            if "list" in type_key.lower() or "picker" in type_key.lower():
                # Items can be nested in 'items' or 'actions'
                items = type_val.get("items", [])
                for item in items:
                    if "id" in item:
                        item_ids.add(str(item["id"]))
                # Also check nested structure
                actions = type_val.get("actions", [])
                for action in actions:
                    items_inner = action.get("items", [])
                    for item in items_inner:
                        if "id" in item:
                            item_ids.add(str(item["id"]))

        if not item_ids:
            # Fallback: try to parse from the raw structure
            logger.warning(
                "Could not extract item IDs from content %s via known paths. "
                "Raw types: %s",
                content_sid,
                types_data,
            )
            # Attempt deep extraction
            item_ids = _deep_extract_ids(types_data)

        if not item_ids:
            raise ValueError(
                f"No list item IDs found in content template {content_sid}"
            )

        logger.info(
            "Fetched %d item IDs from %s: %s",
            len(item_ids),
            content_sid,
            item_ids,
        )
        return frozenset(item_ids)

    except Exception as exc:
        logger.critical(
            "startup_failure: failed to fetch list IDs from %s — %s",
            content_sid,
            exc,
            exc_info=True,
        )
        sys.exit(1)


def _deep_extract_ids(obj, key="id") -> set:
    """Recursively extract all 'id' values from a nested dict/list."""
    ids = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, str):
                ids.add(v)
            else:
                ids.update(_deep_extract_ids(v, key))
    elif isinstance(obj, list):
        for item in obj:
            ids.update(_deep_extract_ids(item, key))
    return ids


# ---------------------------------------------------------------------------
# Menu IDs — From Twilio menu templates
# ---------------------------------------------------------------------------
MENU_IDS: frozenset = frozenset({
    "cotización",           # Realizar cotización
    "catálogo",             # Ver catálogo
    "ejecutivo",            # Contactar ejecutivo
    "uCotización",          # Ver última cotización
    "yes_contact_sales",    # Contact sales prompt: Sí
    "no_contact_sales",     # Contact sales prompt: No
})


# ---------------------------------------------------------------------------
# Singleton config holder
# ---------------------------------------------------------------------------
class AppConfig:
    """Immutable app configuration populated at startup."""

    def __init__(self):
        self.env: dict = {}
        self.twilio_client: Client | None = None
        self.diameter_ids: frozenset = frozenset()
        self.length_ids: frozenset = frozenset()

    def init(self):
        """Run once at startup. Hard-fails on any error."""
        self.env = _load_env()

        # Init Twilio client
        try:
            self.twilio_client = Client(
                self.env["TWILIO_ACCOUNT_SID"],
                self.env["TWILIO_AUTH_TOKEN"],
            )
        except Exception as exc:
            logger.critical(
                "startup_failure: Twilio client init failed — %s",
                exc,
                exc_info=True,
            )
            sys.exit(1)

        # Fetch and cache allowlists
        self.diameter_ids = _fetch_list_item_ids(
            self.twilio_client,
            self.env["DIAMETER_TEMPLATE_SID"],
        )
        self.length_ids = _fetch_list_item_ids(
            self.twilio_client,
            self.env["LENGTH_TEMPLATE_SID"],
        )

        logger.info(
            "Startup OK — diameter_ids=%s, length_ids=%s",
            self.diameter_ids,
            self.length_ids,
        )


# Module-level singleton
app_config = AppConfig()
