"""
validator.py — 7-step validation pipeline.

Strict execution order (mandatory):
  1. Unicode NFC normalization
  2. Trim leading/trailing whitespace
  3. Length limits
  4. Control character rejection (0x00-0x1F, 0x7F, \\x1b, \\033)
  5. Allowlist exact match
  6. Quantity regex + zero-strip + int conversion + range 1-100
  7. invalid_attempts enforcement (handled by orchestrator since it needs session)

Steps 1-4 are shared. Steps 5-6 are type-specific.
Step 7 is enforced by orchestrator after this module returns a failure.

On ANY validation failure:
  - No routing
  - No business logic
  - No state mutation
  - No version increment
  - Immediate error response
  - Not treated as abuse
"""

import re
import unicodedata
import logging
from config import app_config, MENU_IDS

logger = logging.getLogger("montpret")

# Control chars: ASCII 0x00-0x1F, 0x7F, plus ESC (\x1b / \033)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

# Quantity: digits only, 1-5 chars
_QUANTITY_RE = re.compile(r"^[0-9]{1,5}$")

# Length limits
MAX_QUANTITY_CHARS = 5
MAX_LIST_SELECTION_CHARS = 50
MAX_FREE_TEXT_CHARS = 200


class ValidationResult:
    __slots__ = ("ok", "value", "error_code", "error_msg")

    def __init__(self, ok: bool, value=None, error_code=None, error_msg=None):
        self.ok = ok
        self.value = value
        self.error_code = error_code
        self.error_msg = error_msg


def _fail(code: str, msg: str) -> ValidationResult:
    return ValidationResult(ok=False, error_code=code, error_msg=msg)


def _success(value) -> ValidationResult:
    return ValidationResult(ok=True, value=value)


# ---------------------------------------------------------------------------
# Steps 1-4: Shared normalization + rejection
# ---------------------------------------------------------------------------

def _normalize_and_check(raw: str, max_len: int) -> tuple[str | None, ValidationResult | None]:
    """
    Execute steps 1-4 in order.
    Returns (normalized_string, None) on success.
    Returns (None, ValidationResult) on failure.
    """
    # Step 1: Unicode NFC normalization
    val = unicodedata.normalize("NFC", raw)

    # Step 2: Trim leading/trailing whitespace
    val = val.strip()

    # Step 3: Length limit
    if len(val) > max_len:
        return None, _fail("too_long", "Entrada demasiado larga.")

    # Step 4: Reject control characters (0x00-0x1F, 0x7F including \r, \n, \x1b)
    if _CONTROL_CHARS.search(val):
        return None, _fail("control_chars", "Entrada inválida.")

    return val, None


# ---------------------------------------------------------------------------
# Public validation functions (steps 5-6 are type-specific)
# ---------------------------------------------------------------------------

def validate_diameter(raw: str) -> ValidationResult:
    """Validate interactive list diameter selection (steps 1-5)."""
    val, err = _normalize_and_check(raw, MAX_LIST_SELECTION_CHARS)
    if err:
        return err
    # Step 5: Allowlist exact match
    if val not in app_config.diameter_ids:
        return _fail("not_in_allowlist", "Diámetro no válido. Selecciona una opción del listado.")
    return _success(val)


def validate_length(raw: str) -> ValidationResult:
    """Validate interactive list length selection (steps 1-5)."""
    val, err = _normalize_and_check(raw, MAX_LIST_SELECTION_CHARS)
    if err:
        return err
    # Step 5: Allowlist exact match
    if val not in app_config.length_ids:
        return _fail("not_in_allowlist", "Largo no válido. Selecciona una opción del listado.")
    return _success(val)


def validate_menu(raw: str) -> ValidationResult:
    """Validate interactive list menu selection (steps 1-5)."""
    val, err = _normalize_and_check(raw, MAX_LIST_SELECTION_CHARS)
    if err:
        return err
    # Step 5: Allowlist exact match
    if val not in MENU_IDS:
        return _fail("not_in_allowlist", "Opción no válida. Selecciona una opción del menú.")
    return _success(val)


def validate_quantity(raw: str) -> ValidationResult:
    """Validate free-text quantity input (steps 1-6)."""
    val, err = _normalize_and_check(raw, MAX_QUANTITY_CHARS)
    if err:
        return err

    # Step 6a: Regex — digits only
    if not _QUANTITY_RE.match(val):
        return _fail("bad_format", "Indica la cantidad en formato numérico (ej: 10).")

    # Step 6b: Strip leading zeros, convert to int
    # "0005" → "5" → 5
    qty = int(val)  # int() handles leading zeros naturally

    # Step 6c: Range check 1-100
    if qty < 1 or qty > 100:
        return _fail("out_of_range", "La cantidad debe estar entre 1 y 100.")

    # Store as integer
    return _success(qty)


MAX_NAME_CHARS = 80
MAX_PHONE_CHARS = 20
MAX_TRANSPORT_ZONE_CHARS = 150

# Phone: optional +, then digits, spaces, dashes allowed, 7-20 chars stripped
_PHONE_RE = re.compile(r"^\+?[\d\s\-]{7,20}$")


def validate_transport_zone(raw: str) -> ValidationResult:
    """Validate transport zone/logistics info (steps 1-4 + length)."""
    val, err = _normalize_and_check(raw, MAX_TRANSPORT_ZONE_CHARS)
    if err:
        return err
    if len(val) < 2:
        return _fail("too_short", "Por favor indica la zona o escribe 'No' si no necesitas transporte.")
    return _success(val)


def validate_name(raw: str) -> ValidationResult:
    """Validate customer name (steps 1-4 + length + non-empty)."""
    val, err = _normalize_and_check(raw, MAX_NAME_CHARS)
    if err:
        return err
    if len(val) < 2:
        return _fail("too_short", "Por favor ingresa un nombre válido (mínimo 2 caracteres).")
    return _success(val)


def validate_phone(raw: str) -> ValidationResult:
    """Validate phone number (steps 1-4 + format)."""
    val, err = _normalize_and_check(raw, MAX_PHONE_CHARS)
    if err:
        return err
    if not _PHONE_RE.match(val):
        return _fail("bad_format", "Por favor ingresa un número de teléfono válido (ej: +591 71234567).")
    return _success(val)


def validate_free_text(raw: str) -> ValidationResult:
    """Validate generic free-text input (steps 1-4 + length)."""
    val, err = _normalize_and_check(raw, MAX_FREE_TEXT_CHARS)
    if err:
        return err
    return _success(val)
