"""Handlers del bot para historial y reportes (lote 6: HU-30, HU-31). Solo el Administrador.

"Mis tiendas > tienda > 📊 Historial y reportes":
  * Historial: periodo (hoy, 7 días, mes o rango) → estado → lista de pedidos → trazabilidad con
    fecha, hora, responsable y motivo (AC-062, AC-063, AC-097).
  * Reporte: periodo → mensaje de texto estructurado (AC-064, AC-098, AC-099).
El periodo viaja en el callback_data: HOY | SEMANA | MES | R<aaaammdd>x<aaaammdd>.
"""
import logging
import re
from datetime import date

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, ConversationHandler, MessageHandler

from app.bot.comun import CB_MIS_TIENDAS, _FlujoActivo, cb_tienda, ids, responder, teclado, texto_en_flujo, texto_error
from app.db.session import SessionLocal
from app.models.pedido import ESTADOS_PEDIDO
from app.models.tienda import Tienda
from app.services import grafica_service
from app.services import reportes_service as rep
from app.services.pedido_service import NOMBRE_ESTADO, pesos
from app.services.tienda_service import obtener_usuario_id

logger = logging.getLogger("app.bot")

RANGO_TEXTO = 600
FLUJO_RANGO = "rango_reporte"

PAT_MENU = r"^conf_hist_(\d+)$"
PAT_ELEGIR = r"^(hist|rep)_per_(\d+)$"
PAT_PERIODO = r"^(hist|rep)_p_(\d+)_(HOY|SEMANA|MES)$"
PAT_RANGO = r"^(hist|rep)_p_(\d+)_R$"
_P = r"(HOY|SEMANA|MES|R\d{8}x\d{8})"
PAT_HIST_ESTADO = rf"^hist_e_(\d+)_{_P}_([A-Z_]+)$"
PAT_HIST_VER = rf"^hist_v_(\d+)_(\d+)_{_P}_([A-Z_]+)$"


def cb_menu(t) -> str:
    return f"conf_hist_{t}"


def codificar(desde: date, hasta: date) -> str:
    return f"R{desde:%Y%m%d}x{hasta:%Y%m%d}"


def decodificar(codigo: str) -> tuple[date, date, str]:
    if codigo.startswith("R"):
        a, b = codigo[1:].split("x")
        return rep.periodo(rep.RANGO, date(int(a[:4]), int(a[4:6]), int(a[6:])), date(int(b[:4]), int(b[4:6]), int(b[6:])))
    return rep.periodo(codigo)


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (t,) = ids(PAT_MENU, query.data)
    await query.edit_message_text("📊 Historial y reportes", reply_markup=teclado([
        [("📜 Historial de pedidos", f"hist_per_{t}")], [("📊 Reporte de gestión", f"rep_per_{t}")],
        [("⬅️ Volver al menú", cb_tienda(t))]]))
    return ConversationHandler.END


async def elegir_periodo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    modo, t = query.data.split("_per_")
    t = int(t)
    titulo = "📜 Historial: elige el periodo" if modo == "hist" else "📊 Reporte: elige el periodo"
    await query.edit_message_text(titulo, reply_markup=teclado([
        [("Hoy", f"{modo}_p_{t}_HOY"), ("Últimos 7 días", f"{modo}_p_{t}_SEMANA")],
        [("Este mes", f"{modo}_p_{t}_MES"), ("Rango de fechas", f"{modo}_p_{t}_R")], [("⬅️ Volver", cb_menu(t))]]))
    return ConversationHandler.END


async def _siguiente(update: Update, context, modo: str, t: int, codigo: str):
    """Tras elegir el periodo: estados (historial) o el reporte."""
    if modo == "hist":
        filas = [[("Todos los estados", f"hist_e_{t}_{codigo}_TODOS")]]
        estados = list(ESTADOS_PEDIDO)
        filas += [[(NOMBRE_ESTADO[a], f"hist_e_{t}_{codigo}_{a}") for a in estados[i:i + 2]] for i in range(0, len(estados), 2)]
        await responder(update, "📜 Historial: ¿qué estado?", teclado([*filas, [("⬅️ Periodo", f"hist_per_{t}")]]))
        return ConversationHandler.END
    db = SessionLocal()
    try:
        desde, hasta, etiqueta = decodificar(codigo)
        datos = rep.reporte(db, t, obtener_usuario_id(db, update.effective_user.id), desde, hasta)
        nombre = db.get(Tienda, t).nombre
        texto = rep.texto_reporte(nombre, etiqueta, datos)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "reporte"), teclado([[("⬅️ Volver", cb_menu(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    await responder(update, texto, teclado([[("📊 Otro periodo", f"rep_per_{t}")], [("⬅️ Volver", cb_menu(t))]]))
    if datos is not None:  # HU-42 / AC-135; sin datos solo el mensaje (AC-137)
        try:
            png = grafica_service.png_reporte(nombre, etiqueta, datos["por_dia"], datos["mas_pedidos"])
            await context.bot.send_photo(chat_id=update.effective_chat.id, photo=png,
                                         caption=f"📈 Ventas por día y productos más solicitados · {etiqueta}")
        except Exception:  # noqa: BLE001  (el reporte en texto ya se envió)
            logger.exception("No se pudo enviar la gráfica del reporte de la tienda %s", t)
    return ConversationHandler.END


async def periodo_fijo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    modo, _, t, codigo = query.data.split("_", 3)
    return await _siguiente(update, context, modo, int(t), codigo)


async def rango_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    modo, _, t, _ = query.data.split("_", 3)
    db = SessionLocal()
    try:
        rep._solo_admin(db, obtener_usuario_id(db, update.effective_user.id), int(t))
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "reportes"), teclado([[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(flujo=FLUJO_RANGO, rango={"modo": modo, "t": int(t)})
    await query.edit_message_text("Escribe el rango así: 01/11/2026 - 30/11/2026 (o una sola fecha).",
                                  reply_markup=teclado([[("⬅️ Volver", f"{modo}_per_{t}")]]))
    return RANGO_TEXTO


async def rango_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = context.user_data["rango"]
    try:
        desde, hasta = rep.parse_rango(update.message.text)
        rep.periodo(rep.RANGO, desde, hasta)  # valida orden y tamaño
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\nEscríbelo de nuevo:")
        return RANGO_TEXTO
    context.user_data.pop("flujo", None)
    context.user_data.pop("rango", None)
    return await _siguiente(update, context, datos["modo"], datos["t"], codificar(desde, hasta))


async def historial_lista(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-062 / AC-097."""
    query = update.callback_query
    await query.answer()
    t, codigo, estado = ids_hist(PAT_HIST_ESTADO, query.data)
    db = SessionLocal()
    try:
        desde, hasta, etiqueta = decodificar(codigo)
        r = rep.historial(db, t, obtener_usuario_id(db, update.effective_user.id), desde, hasta,
                          None if estado == "TODOS" else estado)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "historial"), teclado([[("⬅️ Volver", cb_menu(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    filtro = "todos los estados" if estado == "TODOS" else f"estado {NOMBRE_ESTADO[estado]}"
    volver = [[("🔎 Cambiar filtros", f"hist_per_{t}")], [("⬅️ Volver", cb_menu(t))]]
    if not r["pedidos"]:
        await query.edit_message_text(f"📜 No hay pedidos para {etiqueta} con {filtro}.", reply_markup=teclado(volver))
        return ConversationHandler.END
    texto = f"📜 Pedidos · {etiqueta} · {filtro}: {r['total']}"
    if r["total"] > r["mostrados"]:
        texto += f" (se muestran los {r['mostrados']} más recientes)"
    filas = [[(f"#{p['id']} · {p['fecha'][:10]} · {p['estado_nombre']} · {pesos(p['total'])}",
               f"hist_v_{t}_{p['id']}_{codigo}_{estado}")] for p in r["pedidos"]]
    await query.edit_message_text(texto, reply_markup=teclado([*filas, *volver]))
    return ConversationHandler.END


async def historial_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-063: trazabilidad completa del pedido."""
    query = update.callback_query
    await query.answer()
    t, pid, codigo, estado = re.match(PAT_HIST_VER, query.data).groups()
    t, pid = int(t), int(pid)
    db = SessionLocal()
    try:
        d = rep.trazabilidad(db, t, obtener_usuario_id(db, update.effective_user.id), pid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "trazabilidad"), teclado([[("⬅️ Volver", cb_menu(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    lineas = [f"🧾 Pedido #{d['id']} · {d['estado_nombre']} · {pesos(d['total'])}", f"Cliente: {d['cliente']['nombre']}",
              "Trazabilidad:"]
    lineas += [f"  · {h['fecha']} — {h['estado']} — {h['responsable']}" + (f" — Motivo: {h['motivo']}" if h["motivo"] else "")
               for h in d["historial"]]
    await query.edit_message_text("\n".join(lineas), reply_markup=teclado([
        [("⬅️ Lista", f"hist_e_{t}_{codigo}_{estado}")], [("⬅️ Volver", cb_menu(t))]]))
    return ConversationHandler.END


def ids_hist(patron: str, data: str):
    t, codigo, estado = re.match(patron, data).groups()
    return int(t), codigo, estado


# ================================================================ registro de handlers

NAVEGACION = [
    (PAT_MENU, menu),
    (PAT_ELEGIR, elegir_periodo),
    (PAT_PERIODO, periodo_fijo),
    (PAT_HIST_ESTADO, historial_lista),
    (PAT_HIST_VER, historial_ver),
]


def handlers_navegacion() -> list:
    return [CallbackQueryHandler(fn, pattern=pat) for pat, fn in NAVEGACION]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_rango = _FlujoActivo(FLUJO_RANGO)
    f_rango.application = application
    return [ConversationHandler(
        entry_points=[CallbackQueryHandler(rango_inicio, pattern=PAT_RANGO)],
        states={RANGO_TEXTO: [MessageHandler(texto_en_flujo(f_rango), rango_texto)]},
        fallbacks=fallbacks(), name="rango_reporte", **comunes,
    )]
