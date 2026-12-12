"""
response_builder.py — All Spanish copy for the bot.
"""

from quote import Quote


# ---------------------------------------------------------------------------
# Greeting
# ---------------------------------------------------------------------------

def greeting() -> str:
    return (
        "¡Bienvenido a Montpret S.R.L.!\n"
        "Fabricamos tubos de concreto a medida"
    )


# ---------------------------------------------------------------------------
# Menus
# ---------------------------------------------------------------------------

def menu_prompt_first() -> str:
    """Menu prompt on first interaction."""
    return "¿En qué podemos ayudarte?"


def menu_prompt_returning() -> str:
    """Menu prompt for returning interactions."""
    return "¿Deseas que te ayudemos en algo más?"


def main_menu() -> str:
    """Standard 3-option menu text."""
    return (
        "¿En qué podemos ayudarte?\n\n"
        "1. Realizar cotización\n"
        "2. Ver catálogo\n"
        "3. Contactar ejecutivo"
    )


def extended_menu() -> str:
    """4-option menu when active quote exists."""
    return (
        "¿En qué podemos ayudarte?\n\n"
        "1. Realizar cotización\n"
        "2. Ver catálogo\n"
        "3. Contactar ejecutivo\n"
        "4. Ver última cotización"
    )


# ---------------------------------------------------------------------------
# Quote flow
# ---------------------------------------------------------------------------

def prompt_diameter() -> str:
    return "Selecciona el diámetro:"


def diameter_confirmed(diameter: str) -> str:
    return f"{diameter} mm"


def prompt_length() -> str:
    return "Selecciona el largo:"


def length_confirmed(length: str) -> str:
    return f"{length} m"


def prompt_quantity() -> str:
    return "Indica la cantidad (1-100):"


def prompt_transport_zone() -> str:
    return "¿Requiere transporte para la entrega? Indique la zona o municipio. Si no lo necesita, escriba No."


def prompt_name() -> str:
    return "¿A nombre de qué empresa o persona hacemos la cotización?"


def prompt_phone(suggested: str | None = None) -> str:
    if suggested:
        return f"¿Número de contacto?\nSugerencia: {suggested}"
    return "¿Número de contacto?"


def quote_summary(q: Quote) -> str:
    """
    Structured block format. Required fields per spec §5:
    - Diámetro
    - Largo
    - Cantidad
    - Precio unitario
    - Total (Bs formatted, 2 decimals fixed)
    - Fecha de cotización (Bolivia TZ, DD/MM/YYYY HH:MM, 24h)
    """
    return (
        f"📋 *Cotización*\n"
        f"\n"
        f"Cliente: {q.customer_name}\n"
        f"Contacto: {q.customer_phone}\n"
        f"Transporte/Zona: {q.transport_zone}\n"
        f"\n"
        f"Diámetro: {q.diameter} mm\n"
        f"Largo: {q.length} m\n"
        f"Cantidad: {q.quantity}\n"
        f"\n"
        f"Precio unitario: Bs {q.unit_price:.2f}\n"
        f"Total: Bs {q.total_price:.2f}\n"
        f"\n"
        f"Fecha de cotización: {q.created_at_bo_str}\n"
        f"\n"
        f"Esta cotización es válida por 24 horas."
    )


def quote_availability() -> str:
    return "Este chat expirará en 15 minutos por inactividad."


def quote_not_found() -> str:
    return (
        "No se encontró una cotización válida para esa combinación.\n"
        "Por favor intenta nuevamente."
    )


# ---------------------------------------------------------------------------
# TTL / Session
# ---------------------------------------------------------------------------

def session_expired() -> str:
    return (
        "Tu sesión ha expirado por inactividad "
        "Volvamos al menú principal"
    )


# ---------------------------------------------------------------------------
# Validation errors — invalid_attempts > 3 (spec §2)
# ---------------------------------------------------------------------------

def invalid_input_limit() -> str:
    return (
        "Parece que hay un problema. "
        "Volvamos al menú principal para empezar de nuevo."
    )


# ---------------------------------------------------------------------------
# Sales handoff (spec §6)
# ---------------------------------------------------------------------------

def sales_confirmation() -> str:
    """Sent to user after successful handoff (Case A or B)."""
    return (
        "Tu solicitud fue enviada a nuestro equipo comercial. "
        "Un asesor te contactará por este medio."
    )


def sales_handoff_with_quote(q: Quote) -> str:
    """Message sent TO the sales number (Case A: active quote)."""
    return (
        f"Cliente solicita contacto.\n"
        f"\n"
        f"Nombre: {q.customer_name}\n"
        f"Teléfono: {q.customer_phone}\n"
        f"Transporte/Zona: {q.transport_zone}\n"
        f"Diámetro: {q.diameter} mm\n"
        f"Largo: {q.length} m\n"
        f"Cantidad: {q.quantity}\n"
        f"Total: Bs {q.total_price:.2f}\n"
        f"Fecha: {q.created_at_bo_str}"
    )


def sales_handoff_no_quote() -> str:
    """Message sent TO the sales number (Case B: no active quote)."""
    return "Cliente solicita contacto. No tiene cotización activa."


def sales_handoff_failure() -> str:
    """Shown to user when handoff fails after retry (spec §6)."""
    return (
        "Hubo un problema al contactar a nuestro equipo. "
        "Intenta nuevamente más tarde."
    )


# ---------------------------------------------------------------------------
# Rate limit
# ---------------------------------------------------------------------------

def rate_limited() -> str:
    return "Estás enviando mensajes muy rápido. Espera unos segundos."


# ---------------------------------------------------------------------------
# CAS conflict (spec §7)
# ---------------------------------------------------------------------------

def concurrency_error() -> str:
    return (
        "Hubo un problema procesando tu solicitud. "
        "Por favor intenta nuevamente."
    )
