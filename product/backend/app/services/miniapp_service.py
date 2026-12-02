"""URLs de la Mini App (sección 3 del documento 06).

Telegram solo abre Mini Apps servidas por https. Parámetros que entiende la Mini App:
``?tienda=<id>`` abre el catálogo de esa tienda (HU-38) y ``?pedido=<id>`` el seguimiento de ese
pedido (HU-37).
"""
from urllib.parse import urlencode

from app.core.config import settings


def disponible() -> bool:
    return (settings.MINIAPP_URL or "").startswith("https://")


def url(**parametros: int | None) -> str:
    base = settings.MINIAPP_URL
    query = {k: int(v) for k, v in parametros.items() if v is not None}
    if not query:
        return base
    return f"{base}{'&' if '?' in base else '?'}{urlencode(query)}"
