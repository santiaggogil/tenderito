"""Respuestas a mensajes de texto sueltos por palabras clave (sin IA).

Solo atiende texto que ningún handler del grupo 0 consumió: los flujos que piden nombre, precio,
dirección, etc. siguen recibiendo su texto. Cada intención reutiliza el handler existente (/start,
/mis_pedidos, Pedidos de la tienda, /catalogo, /ayuda); las operaciones de tienda siguen pasando por
``verificar_acceso`` dentro de los servicios.
"""
import re
import unicodedata

from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, TypeHandler, filters

from app.bot.comun import teclado

INICIO, PEDIDOS, CATALOGO, AYUDA = "inicio", "pedidos", "catalogo", "ayuda"

# Orden de prioridad: lo más específico primero ("hola, ¿cómo funciona?" es ayuda; "hola" solo, inicio).
PALABRAS_CLAVE: tuple[tuple[str, tuple[str, ...]], ...] = (
    (AYUDA, ("ayuda", "como funciona", "no entiendo")),
    (PEDIDOS, ("pedido", "pedidos", "mis pedidos", "mi pedido", "estado de mi pedido")),
    (CATALOGO, ("catalogo", "comprar", "tiendas", "productos")),
    (INICIO, ("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches", "menu", "inicio", "empezar")),
)

NO_ENTENDI = "No te entendí 🤔. Usa el menú o escribe /ayuda."


def normalizar(texto: str | None) -> str:
    """Minúsculas, sin tildes y sin signos: '¡Buenos DÍAS!' → 'buenos dias'."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]|_", " ", sin_tildes.casefold()).split())


def detectar_intencion(texto: str | None) -> str | None:
    """Intención por palabras completas (``"pedidosya"`` no es ``"pedidos"``); None si nada coincide."""
    norma = f" {normalizar(texto)} "
    if not norma.strip():
        return None
    for intencion, frases in PALABRAS_CLAVE:
        if any(f" {frase} " in norma for frase in frases):
            return intencion
    return None


# ---------------------------------------------------------------- handler

async def responder_texto_libre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Importaciones diferidas: bot.py importa este módulo.
    from app.bot import cliente, inicio, pedidos
    from app.bot.bot import start
    from app.db.session import SessionLocal
    from app.models.tienda import ADMIN, EMPLEADO
    from app.services import contexto_service

    intencion = detectar_intencion(update.message.text)
    if intencion == INICIO:
        return await start(update, context)
    if intencion == CATALOGO:
        return await cliente.catalogo_cmd(update, context)
    if intencion == AYUDA:
        return await inicio.ayuda(update, context)
    if intencion == PEDIDOS:
        db = SessionLocal()
        try:
            ctx = contexto_service.contexto_actual(db, update.effective_user.id)
        finally:
            db.close()
        if ctx.rol in (ADMIN, EMPLEADO):
            # Sin perm_pedidos, verificar_acceso (en pedidos_de_tienda) responde "No tiene permisos".
            return await pedidos.mostrar_pedidos_tienda(update, context, ctx.tienda_id)
        if ctx.rol == contexto_service.CLIENTE:
            return await pedidos.mis_pedidos(update, context)
        await update.message.reply_text(
            f"No tienes acceso a pedidos de tienda como {ctx.etiqueta}.\n👉 Revisa tus entregas con /entregas "
            "o cambia de rol con /rol.", reply_markup=teclado([[("📋 Menú principal", inicio.CB_MENU)]]))
        return None
    await update.message.reply_text(NO_ENTENDI, reply_markup=teclado([[("📋 Menú principal", inicio.CB_MENU)]]))
    return None


class TextoSinAtender(MessageHandler):
    """MessageHandler que solo actúa si ningún handler del grupo 0 atendió el update.

    Los grupos de python-telegram-bot son independientes y se procesan en orden: un handler del grupo 2
    respondería también al texto que ya consumió un flujo del grupo 0, y revisar el grupo 0 desde el
    grupo 2 llega tarde (el flujo ya cambió de estado). Por eso ``anotar`` (registrado en el grupo -2,
    antes de todo) decide si algún handler del grupo 0 lo tomará, y este handler solo responde si no.
    """

    def __init__(self, callback, application: Application, group: int = 0):
        super().__init__(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, callback)
        self._application = application
        self._group = group
        self._sin_atender: set[int] = set()

    async def anotar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if isinstance(update, Update) and super().check_update(update):
            if not any(h.check_update(update) for h in self._application.handlers.get(self._group, [])):
                self._sin_atender.add(update.update_id)

    def check_update(self, update: object):
        resultado = super().check_update(update)
        if not resultado or not isinstance(update, Update) or update.update_id not in self._sin_atender:
            return None
        return resultado

    async def handle_update(self, update, application, check_result, context):
        self._sin_atender.discard(update.update_id)
        return await super().handle_update(update, application, check_result, context)


def handlers_texto_libre(application: Application) -> list[tuple[object, int]]:
    """(handler, grupo): el anotador va en el grupo -2 (antes de todo) y la respuesta en el grupo 2."""
    respuesta = TextoSinAtender(responder_texto_libre, application, group=0)
    return [(TypeHandler(Update, respuesta.anotar), -2), (respuesta, 2)]
