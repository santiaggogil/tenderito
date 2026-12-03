"""Servicio único de IA (bloque 5 de la SPEC v1.2) sobre la API gratuita de Gemini.

* HU-43: ``sugerir_ficha`` propone nombre, descripción, unidad y categoría desde la foto del producto.
* HU-44: ``sugerir_productos`` elige productos de la lista recibida para una necesidad del cliente.

Reglas:
* BR-034: la IA solo propone. La categoría tiene que ser una de las existentes y los ids, de la lista
  enviada: todo lo demás se descarta aquí. Nada se guarda sin la confirmación del usuario (lo hacen
  los flujos que llaman a este servicio) y el precio nunca lo propone la IA.
* BR-035 / RNF-006: sin ``GEMINI_API_KEY`` las funciones se ocultan (``disponible()``); si la API falla,
  tarda más de 15 s o responde algo que no es el JSON pedido, se lanza ``IAError`` con un mensaje claro
  y el flujo manual sigue. La llamada es asíncrona (httpx), así que no bloquea el bucle del bot.
* RNF-007: ``permitir`` limita a una consulta cada pocos segundos por usuario.
"""
import base64
import json
import logging
import time
import unicodedata

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
TIEMPO_MAX = 15.0          # RNF-006
ESPERA_ENTRE_CONSULTAS = 5  # RNF-007 (segundos, por usuario y función)
MAX_DESCRIPCION = 150
MAX_SUGERIDOS = 6


class IAError(Exception):
    """Falla de la IA con un mensaje para el usuario (BR-035)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def disponible() -> bool:
    return bool((settings.GEMINI_API_KEY or "").strip())


# ------------------------------------------------------------------ límite por usuario (RNF-007)

_ultimas: dict[str, float] = {}


def permitir(clave: str, segundos: float = ESPERA_ENTRE_CONSULTAS) -> bool:
    """True si ``clave`` (p. ej. "asistente:<telegram_id>") no consultó en los últimos ``segundos``."""
    ahora = time.monotonic()
    if ahora - _ultimas.get(clave, -1e9) < segundos:
        return False
    _ultimas[clave] = ahora
    if len(_ultimas) > 5000:  # evita crecer sin límite
        for k, t in list(_ultimas.items()):
            if ahora - t > 60:
                _ultimas.pop(k, None)
    return True


# ------------------------------------------------------------------ llamada a Gemini

async def _generar(partes: list[dict], esquema: dict) -> dict:
    """POST generateContent pidiendo JSON con ``esquema``; devuelve el JSON ya interpretado."""
    if not disponible():
        raise IAError("IA_NO_CONFIGURADA", "La inteligencia artificial no está activada en esta tienda.")
    cuerpo = {
        "contents": [{"role": "user", "parts": partes}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": esquema,
                             "temperature": 0.2, "maxOutputTokens": 600},
    }
    try:
        async with httpx.AsyncClient(timeout=TIEMPO_MAX) as cliente:
            r = await cliente.post(URL.format(modelo=settings.GEMINI_MODEL), json=cuerpo,
                                   headers={"x-goog-api-key": settings.GEMINI_API_KEY.strip()})
    except httpx.TimeoutException:
        raise IAError("IA_TIEMPO_AGOTADO", "La IA tardó demasiado en responder.") from None
    except httpx.HTTPError as e:
        logger.warning("Gemini no respondió: %s", e)
        raise IAError("IA_NO_DISPONIBLE", "No pudimos hablar con la IA en este momento.") from None
    if r.status_code == 429:
        raise IAError("IA_LIMITE", "La IA llegó a su límite gratuito por ahora. Intenta en un rato.")
    if r.status_code >= 400:
        logger.warning("Gemini respondió HTTP %s: %s", r.status_code, r.text[:300])
        raise IAError("IA_NO_DISPONIBLE", "No pudimos hablar con la IA en este momento.")
    try:
        texto = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        datos = json.loads(texto)
    except (ValueError, KeyError, IndexError, TypeError):
        logger.warning("Gemini respondió algo que no es el JSON pedido: %s", r.text[:300])
        raise IAError("IA_RESPUESTA_INVALIDA", "La IA respondió algo que no pudimos entender.") from None
    if not isinstance(datos, dict):
        raise IAError("IA_RESPUESTA_INVALIDA", "La IA respondió algo que no pudimos entender.")
    return datos


def _clave(texto: str) -> str:
    sin = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return " ".join(sin.split()).casefold()


def _texto(valor, maximo: int) -> str:
    return " ".join(str(valor or "").split())[:maximo].strip()


# ------------------------------------------------------------------ HU-43: ficha desde la foto

ESQUEMA_FICHA = {
    "type": "OBJECT",
    "properties": {
        "nombre": {"type": "STRING"},
        "descripcion": {"type": "STRING"},
        "unidad": {"type": "STRING"},
        "categoria": {"type": "STRING", "nullable": True},
    },
    "required": ["nombre", "descripcion", "unidad"],
}


async def sugerir_ficha(imagen: bytes, mime: str, categorias: list[str]) -> dict:
    """Propuesta {nombre, descripcion (≤150), unidad, categoria (una existente o None)}. Nunca precio."""
    instrucciones = (
        "Eres el asistente de una tienda de barrio en Colombia. Mira la foto del producto y propone su ficha "
        "en español: nombre comercial corto (sin precio), descripción breve de máximo 150 caracteres, "
        "unidad de venta (por ejemplo: unidad, kg, libra, litro, paquete, bolsa 500 g) y la categoría. "
        "La categoría debe ser EXACTAMENTE una de esta lista o null si ninguna aplica: "
        f"{json.dumps(categorias, ensure_ascii=False)}. No inventes marcas que no se vean en la foto. "
        "Responde solo el JSON."
    )
    datos = await _generar(
        [{"text": instrucciones}, {"inline_data": {"mime_type": mime or "image/jpeg", "data": base64.b64encode(imagen).decode()}}],
        ESQUEMA_FICHA,
    )
    nombre, unidad = _texto(datos.get("nombre"), 80), _texto(datos.get("unidad"), 30)
    if not nombre or not unidad:
        raise IAError("IA_RESPUESTA_INVALIDA", "La IA no reconoció el producto en la foto.")
    por_clave = {_clave(c): c for c in categorias}
    categoria = por_clave.get(_clave(datos.get("categoria") or ""))  # BR-034: solo una existente
    return {"nombre": nombre, "descripcion": _texto(datos.get("descripcion"), MAX_DESCRIPCION),
            "unidad": unidad, "categoria": categoria}


# ------------------------------------------------------------------ HU-44: asistente de compra

ESQUEMA_ASISTENTE = {
    "type": "OBJECT",
    "properties": {
        "ids": {"type": "ARRAY", "items": {"type": "INTEGER"}},
        "explicacion": {"type": "STRING"},
    },
    "required": ["ids", "explicacion"],
}


async def sugerir_productos(consulta: str, productos: list[dict]) -> dict:
    """{ids, explicacion}: ids SOLO de ``productos`` (los demás se descartan, BR-034), en el orden sugerido."""
    lista = [{"id": p["id"], "nombre": p["nombre"], "categoria": p.get("categoria"), "unidad": p["unidad"]} for p in productos]
    instrucciones = (
        "Eres el asistente de compras de una tienda de barrio en Colombia. El cliente escribe lo que necesita "
        f"y tú eliges, SOLO de esta lista de productos disponibles, hasta {MAX_SUGERIDOS} que le sirvan. "
        "No inventes productos ni ids. Si nada de la lista sirve, responde ids vacío. "
        "La explicación es una sola frase corta, cercana y en español (máximo 160 caracteres).\n"
        f"Productos: {json.dumps(lista, ensure_ascii=False)}\n"
        f"Necesidad del cliente: {json.dumps(consulta, ensure_ascii=False)}\nResponde solo el JSON."
    )
    datos = await _generar([{"text": instrucciones}], ESQUEMA_ASISTENTE)
    validos = {p["id"] for p in productos}
    ids, vistos = [], set()
    for x in datos.get("ids") or []:
        if isinstance(x, bool) or not isinstance(x, (int, float, str)):
            continue
        try:
            pid = int(x)
        except ValueError:
            continue
        if pid in validos and pid not in vistos:  # BR-034: se descarta todo id que no venga de la lista
            ids.append(pid)
            vistos.add(pid)
    return {"ids": ids[:MAX_SUGERIDOS], "explicacion": _texto(datos.get("explicacion"), 200)}

# ------------------------------------------------------------------ HU-46: asistente del carrito

MAX_SUGERENCIAS_CARRITO = 3
MAX_MENSAJE_CARRITO = 90

ESQUEMA_CARRITO = {
    "type": "OBJECT",
    "properties": {
        "sugerencias": {
            "type": "ARRAY",
            "items": {"type": "OBJECT", "properties": {"producto_id": {"type": "INTEGER"}, "mensaje": {"type": "STRING"}},
                      "required": ["producto_id", "mensaje"]},
        },
    },
    "required": ["sugerencias"],
}


async def redactar_sugerencias_carrito(carrito: list[str], candidatos: list[dict]) -> list[dict]:
    """Hasta 3 {producto_id, mensaje (≤90)} SOLO de candidatos (los demás ids se descartan, BR-034)."""
    lista = [{"id": c["producto_id"], "nombre": c["nombre"], "precio": c["precio"], "motivo": c["motivo_texto"]}
             for c in candidatos]
    instrucciones = (
        "Eres el tendero de una tienda de barrio en Colombia. El cliente tiene en su carrito: "
        f"{json.dumps(carrito, ensure_ascii=False)}. Elige hasta {MAX_SUGERENCIAS_CARRITO} productos SOLO de esta lista "
        "de candidatos y escribe para cada uno un mensaje corto (máximo 90 caracteres), cercano y sin presionar, "
        "que explique por qué le sirve. No inventes productos, ids ni precios.\n"
        f"Candidatos: {json.dumps(lista, ensure_ascii=False)}\nResponde solo el JSON."
    )
    datos = await _generar([{"text": instrucciones}], ESQUEMA_CARRITO)
    validos = {c["producto_id"] for c in candidatos}
    elegidos, vistos = [], set()
    for s in datos.get("sugerencias") or []:
        if not isinstance(s, dict):
            continue
        pid = s.get("producto_id")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid not in validos or pid in vistos:
            continue
        mensaje = _texto(s.get("mensaje"), MAX_MENSAJE_CARRITO)
        if mensaje:
            elegidos.append({"producto_id": pid, "mensaje": mensaje})
            vistos.add(pid)
    return elegidos[:MAX_SUGERENCIAS_CARRITO]
