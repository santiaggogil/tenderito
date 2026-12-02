"""Fotos de productos (DD-04): se guardan como file_id y se descargan de Telegram al pedirlas.

Caché en memoria (LRU) para no descargar la misma foto en cada visita; el enlace de descarga de
Telegram dura ~1 h, por eso se cachean los bytes y no la URL.
"""
from collections import OrderedDict

from app.services.catalogo_service import error

MAX_FOTOS = 200
_cache: "OrderedDict[str, tuple[bytes, str]]" = OrderedDict()

_TIPOS = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


def _bot():
    from app import bot as paquete_bot
    return getattr(paquete_bot.bot_app, "bot", None)


async def obtener_foto(file_id: str) -> tuple[bytes, str]:
    if file_id.startswith("demo:"):  # datos de demostración: no hay foto en Telegram (la Mini App pone un ícono)
        raise error(404, "FOTO_NO_DISPONIBLE", "Producto de demostración sin foto")
    if file_id in _cache:
        _cache.move_to_end(file_id)
        return _cache[file_id]
    bot = _bot()
    if bot is None:
        raise error(503, "FOTO_NO_DISPONIBLE", "Las fotos no están disponibles en este momento")
    try:
        archivo = await bot.get_file(file_id)
        contenido = bytes(await archivo.download_as_bytearray())
    except Exception as e:  # noqa: BLE001
        raise error(404, "FOTO_NO_DISPONIBLE", "No se pudo obtener la foto del producto") from e
    extension = (archivo.file_path or "").rsplit(".", 1)[-1].lower()
    resultado = (contenido, _TIPOS.get(extension, "image/jpeg"))
    _cache[file_id] = resultado
    if len(_cache) > MAX_FOTOS:
        _cache.popitem(last=False)
    return resultado
