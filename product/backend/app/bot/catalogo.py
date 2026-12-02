"""Handlers del bot para catálogo e inventario (lote 2: HU-06 a HU-10).

Mismos patrones que el lote 1:
  * Todo se abre desde "Mis tiendas > tienda" y cada pantalla tiene botón de volver.
  * Cada callback hace ``query.answer()``; los errores muestran solo ``message``.
  * Operaciones importantes (cambio de precio, desactivar) muestran resumen con Confirmar/Cancelar (D-27).
  * Cada conversación usa prefijos de callback propios, para que un estado "huérfano" de otra
    conversación no capture sus botones, y filtra el texto libre por el flujo activo.
  * Guardar y mostrar el resultado van separados: si falla la respuesta en Telegram después de
    guardar, el usuario no ve "no se guardó" (causa del defecto de HU-06).
"""
import logging
import re

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, ConversationHandler, MessageHandler

from app.bot import tienda as tienda_bot
from app.bot.comun import (
    CB_MIS_TIENDAS, _FlujoActivo, cb_tienda, foto_en_flujo, ids, parse_entero, pesos, responder, teclado,
    teclado_volver, texto_en_flujo, texto_error, verificar,
)
from app.db.session import SessionLocal
from app.models.catalogo import MODO_EXISTENCIAS
from app.models.tienda import Categoria
from app.schemas.catalogo import CategoriaUpdate, InventarioConfig, ProductoCreate, ProductoUpdate
from app.schemas.tienda import CategoriaCreate
from app.services import catalogo_service as cat_srv
from app.services import alertas_service, ia_service, notificaciones_service
from app.services import inventario_service as inv_srv
from app.services.tienda_service import obtener_usuario_id

logger = logging.getLogger("app.bot")

# ---------------------------------------------------------------- estados y flujos
(CAT_NOMBRE, CAT_ORDEN, CAT_CONFIRMAR, CAT_EDIT_VALOR, CAT_EDIT_CONFIRMAR,
 PROD_NOMBRE, PROD_UNIDAD, PROD_DESC, PROD_CATEGORIA, PROD_PRECIO, PROD_FOTO, PROD_CONFIRMAR,
 PE_VALOR, PE_CONFIRMAR,
 INV_MODO, INV_CANTIDAD, INV_UMBRAL, INV_DISPONIBLE,
 DISP_VALOR) = range(100, 119)

# HU-43: ficha del producto sugerida por IA a partir de la foto
PROD_IA, PROD_IA_EDIT = 140, 141

FLUJO_CATEGORIAS = "categorias"
FLUJO_PRODUCTO = "producto"
FLUJO_PRODUCTO_EDICION = "producto_edicion"
FLUJO_INVENTARIO = "inventario"
FLUJO_DISPONIBILIDAD = "disponibilidad"

# ---------------------------------------------------------------- callback_data ↔ patterns
# Categorías (HU-06)
PAT_CATEGORIAS = r"^conf_categorias_(\d+)$"
PAT_CAT_NUEVA = r"^cat_nueva_(\d+)$"
PAT_CAT_VER = r"^cat_ver_(\d+)_(\d+)$"
PAT_CAT_EDITAR = r"^cat_ed(nom|ord)_(\d+)_(\d+)$"
CB_CAT_ORDEN_AUTO = "cat_orden_auto"
CB_CONFIRMAR_CAT = "cat_confirmar"
CB_CAT_ED_CONFIRMAR = "cat_edconf"
CB_CANCELAR_CAT = "cat_cancelar"
# Productos (HU-07, HU-08)
PAT_PRODUCTOS = r"^conf_productos_(\d+)$"
PAT_PROD_NUEVO = r"^prod_nuevo_(\d+)$"
PAT_PROD_UNIDAD = r"^prod_uni_(\d+)$"
PAT_PROD_CAT = r"^prod_cat_(\d+)$"
CB_PROD_CONFIRMAR = "prod_confirmar"
CB_PROD_CANCELAR = "prod_cancelar"
CB_IA_SUGERIR, CB_IA_MANUAL, CB_IA_USAR, CB_IA_EDITAR, CB_IA_DESCARTAR, CB_IA_MANTENER = (
    "prod_ia", "prod_iaman", "prod_iausar", "prod_iaed", "prod_iades", "prod_iamant")
PAT_IA_CAT = r"^prod_iacat_(\d+)$"
PAT_PROD_VER = r"^prod_ver_(\d+)_(\d+)$"
PAT_PROD_EDITAR = r"^prod_ed_(\d+)_(\d+)_(nombre|descripcion|categoria|unidad|precio|foto)$"
PAT_PE_UNIDAD = r"^pe_uni_(\d+)$"
PAT_PE_CAT = r"^pe_cat_(\d+)$"
CB_PE_CONFIRMAR = "pe_confirmar"
CB_PE_CANCELAR = "pe_cancelar"
PAT_PROD_DESACTIVAR = r"^prod_des_(\d+)_(\d+)$"
PAT_PROD_DESACT_CONF = r"^prod_desconf_(\d+)_(\d+)$"
PAT_PROD_ACTIVAR = r"^prod_act_(\d+)_(\d+)$"
# Inventario (HU-09)
PAT_INVENTARIO = r"^inv_modo_(\d+)_(\d+)$"
PAT_INV_SET = r"^inv_set_(EXISTENCIAS|SIMPLE)$"
PAT_INV_DISP = r"^inv_disp_(si|no)$"
# Disponibilidad (HU-10)
PAT_DISPONIBILIDAD = r"^conf_disponibilidad_(\d+)$"
PAT_DISP_VER = r"^disp_ver_(\d+)_(\d+)$"
PAT_DISP_SET = r"^disp_set_(si|no)$"

UNIDADES = ["unidad", "kg", "g", "lb", "litro", "ml", "paquete", "docena"]
CAMPOS = {"nombre": "Nombre", "descripcion": "Descripción", "categoria": "Categoría",
          "unidad": "Unidad", "precio": "Precio", "foto": "Foto"}


def cb_categorias(t) -> str:
    return f"conf_categorias_{t}"


def cb_productos(t) -> str:
    return f"conf_productos_{t}"


def cb_producto(t, p) -> str:
    return f"prod_ver_{t}_{p}"


def cb_disponibilidad(t) -> str:
    return f"conf_disponibilidad_{t}"


def _btn_volver_tienda(t):
    return [("⬅️ Volver al menú", cb_tienda(t))]


def _teclado_unidades(prefijo: str, extra=()):
    filas = [[(u, f"{prefijo}{i}") for i, u in enumerate(UNIDADES[k:k + 4], start=k)] for k in (0, 4)]
    return teclado([*filas, *extra])


def _estado_inventario(modo, existencias, disponible, unidad="") -> str:
    if modo == MODO_EXISTENCIAS:
        return f"{existencias} {unidad}".strip() if existencias else "Agotado (0)"
    return "Disponible" if disponible else "Agotado"


async def _error_apertura(update: Update, e: Exception, contexto: str, tienda_id=None):
    volver = teclado_volver(tienda_id) if tienda_id else teclado([[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]])
    await responder(update, texto_error(e, contexto), volver)
    return ConversationHandler.END


# ================================================================ HU-06 categorías

async def categorias_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (t,) = ids(PAT_CATEGORIAS, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        cats = [(c.id, c.nombre, c.orden) for c in cat_srv.listar_categorias(db, t)]
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "categorías")
    finally:
        db.close()
    context.user_data["tienda_id"] = t
    lineas = "\n".join(f"{orden}. {nombre}" for _, nombre, orden in cats) or "(ninguna)"
    await query.edit_message_text(
        f"📂 Categorías (en orden de despliegue):\n{lineas}\n\nElige una para editarla o crea una nueva.",
        reply_markup=teclado([
            [("➕ Nueva categoría", f"cat_nueva_{t}")],
            *[[(f"✏️ {nombre}", f"cat_ver_{t}_{cid}")] for cid, nombre, _ in cats],
            _btn_volver_tienda(t),
        ]),
    )
    return ConversationHandler.END


async def categoria_nueva(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (t,) = ids(PAT_CAT_NUEVA, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        ordenes = [c.orden for c in cat_srv.listar_categorias(db, t)]
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "nueva categoría")
    finally:
        db.close()
    context.user_data.update(tienda_id=t, flujo=FLUJO_CATEGORIAS,
                             cat_data={"siguiente": max(ordenes) + 1 if ordenes else 1})
    await query.edit_message_text(
        "📂 Nueva categoría\nEscribe el nombre de la categoría:",
        reply_markup=teclado([[("⬅️ Categorías", cb_categorias(t))]]),
    )
    return CAT_NOMBRE


async def categoria_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    t = context.user_data["tienda_id"]
    nombre = cat_srv.limpiar(update.message.text)
    volver = teclado([[("⬅️ Categorías", cb_categorias(t))]])
    if not nombre:
        await update.message.reply_text("El nombre no puede estar vacío. Escribe el nombre de la categoría:", reply_markup=volver)
        return CAT_NOMBRE
    db = SessionLocal()
    try:
        cat_srv.verificar_categoria_unica(db, t, nombre)  # AC-017: aviso temprano, se revalida al guardar
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\nEscribe otro nombre:", reply_markup=volver)
        return CAT_NOMBRE
    finally:
        db.close()
    datos = context.user_data["cat_data"]
    datos["nombre"] = nombre
    await update.message.reply_text(
        f"¿En qué posición se muestra «{nombre}»? Escribe un número (0 = primero) o ponla al final.",
        reply_markup=teclado([[(f"Al final ({datos['siguiente']})", CB_CAT_ORDEN_AUTO)], [("⬅️ Categorías", cb_categorias(t))]]),
    )
    return CAT_ORDEN


async def _categoria_resumen(update: Update, context, orden: int):
    datos = context.user_data["cat_data"]
    datos["orden"] = orden
    await responder(
        update,
        f"Resumen nueva categoría:\n• Nombre: {datos['nombre']}\n• Orden: {orden}\n¿Confirmar creación?",
        teclado([[("✅ Confirmar", CB_CONFIRMAR_CAT), ("✖️ Cancelar", CB_CANCELAR_CAT)]]),
    )
    return CAT_CONFIRMAR


async def categoria_orden_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    orden = parse_entero(update.message.text)
    if orden is None or orden < 0:
        await update.message.reply_text("Escribe un número entero mayor o igual a 0 (ej: 1).")
        return CAT_ORDEN
    return await _categoria_resumen(update, context, orden)


async def categoria_orden_auto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    return await _categoria_resumen(update, context, context.user_data["cat_data"]["siguiente"])


async def categoria_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    datos = context.user_data.pop("cat_data", {})
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        cat = cat_srv.registrar_categoria(
            db, t, verificar(db, update.effective_user.id, t),
            CategoriaCreate(nombre=datos.get("nombre", ""), orden=datos.get("orden", 0)),
        )
        nombre, orden = cat.nombre, cat.orden
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(
            texto_error(e, "crear categoría"),
            reply_markup=teclado([[("🔁 Intentar de nuevo", f"cat_nueva_{t}")], [("⬅️ Categorías", cb_categorias(t))]]),
        )
        return ConversationHandler.END
    finally:
        db.close()
    extra, lista = tienda_bot.avance(context, update.effective_user.id, t)
    await query.edit_message_text(
        f"✅ Categoría «{nombre}» creada en la posición {orden}.{extra}",
        reply_markup=teclado([
            [("➕ Agregar otra categoría", f"cat_nueva_{t}")],
            [("📂 Ver categorías", cb_categorias(t))],
            _btn_volver_tienda(t),
        ]),
    )
    await _qr_si_quedo_lista(update, context, t, lista)
    return ConversationHandler.END


async def categoria_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, c = ids(PAT_CAT_VER, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        cat = cat_srv.obtener_categoria(db, t, c)
        nombre, orden = cat.nombre, cat.orden
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "ver categoría", t)
    finally:
        db.close()
    await query.edit_message_text(
        f"📂 Categoría «{nombre}»\n• Orden: {orden}",
        reply_markup=teclado([
            [("✏️ Cambiar nombre", f"cat_ednom_{t}_{c}"), ("🔢 Cambiar orden", f"cat_edord_{t}_{c}")],
            [("⬅️ Categorías", cb_categorias(t))],
        ]),
    )
    return ConversationHandler.END


async def categoria_editar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tipo, t, c = re.match(PAT_CAT_EDITAR, query.data).groups()
    t, c = int(t), int(c)
    campo = "nombre" if tipo == "nom" else "orden"
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        cat = cat_srv.obtener_categoria(db, t, c)
        nombre, orden = cat.nombre, cat.orden
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "editar categoría", t)
    finally:
        db.close()
    context.user_data.update(
        tienda_id=t, flujo=FLUJO_CATEGORIAS,
        cat_edit={"id": c, "campo": campo, "nombre": nombre, "anterior": nombre if campo == "nombre" else orden},
    )
    pregunta = (f"Nombre actual: {nombre}\nEscribe el nuevo nombre:" if campo == "nombre"
                else f"Orden actual de «{nombre}»: {orden}\nEscribe el nuevo orden (0 = primero):")
    await query.edit_message_text(pregunta, reply_markup=teclado([[("⬅️ Categorías", cb_categorias(t))]]))
    return CAT_EDIT_VALOR


async def categoria_edit_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    t = context.user_data["tienda_id"]
    ed = context.user_data["cat_edit"]
    volver = teclado([[("⬅️ Categorías", cb_categorias(t))]])
    if ed["campo"] == "nombre":
        nuevo = cat_srv.limpiar(update.message.text)
        if not nuevo:
            await update.message.reply_text("El nombre no puede estar vacío. Escribe el nuevo nombre:", reply_markup=volver)
            return CAT_EDIT_VALOR
        db = SessionLocal()
        try:
            cat_srv.verificar_categoria_unica(db, t, nuevo, excluir_id=ed["id"])
        except Exception as e:  # noqa: BLE001
            await update.message.reply_text(f"{texto_error(e)}\nEscribe otro nombre:", reply_markup=volver)
            return CAT_EDIT_VALOR
        finally:
            db.close()
    else:
        nuevo = parse_entero(update.message.text)
        if nuevo is None or nuevo < 0:
            await update.message.reply_text("Escribe un número entero mayor o igual a 0.", reply_markup=volver)
            return CAT_EDIT_VALOR
    ed["nuevo"] = nuevo
    await update.message.reply_text(
        f"Resumen del cambio en «{ed['nombre']}»:\n• {ed['campo'].capitalize()}: {ed['anterior']} → {nuevo}\n¿Confirmar?",
        reply_markup=teclado([[("✅ Confirmar", CB_CAT_ED_CONFIRMAR), ("✖️ Cancelar", CB_CANCELAR_CAT)]]),
    )
    return CAT_EDIT_CONFIRMAR


async def categoria_edit_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    ed = context.user_data.pop("cat_edit", {})
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        cat = cat_srv.actualizar_categoria(
            db, t, verificar(db, update.effective_user.id, t), ed["id"], CategoriaUpdate(**{ed["campo"]: ed["nuevo"]}),
        )
        nombre, orden = cat.nombre, cat.orden
    except Exception as e:  # noqa: BLE001
        tipo = "nom" if ed.get("campo") == "nombre" else "ord"
        await query.edit_message_text(
            texto_error(e, "editar categoría"),
            reply_markup=teclado([[("🔁 Intentar de nuevo", f"cat_ed{tipo}_{t}_{ed.get('id')}")], [("⬅️ Categorías", cb_categorias(t))]]),
        )
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(
        f"✅ Categoría actualizada: «{nombre}» (orden {orden}).",
        reply_markup=teclado([[("📂 Ver categorías", cb_categorias(t))], _btn_volver_tienda(t)]),
    )
    return ConversationHandler.END


async def categorias_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    for k in ("flujo", "cat_data", "cat_edit"):
        context.user_data.pop(k, None)
    t = context.user_data.get("tienda_id")
    await query.edit_message_text(
        "Operación cancelada. No se hicieron cambios.",
        reply_markup=teclado([[("📂 Categorías", cb_categorias(t))]]) if t else teclado([[("Mis tiendas", CB_MIS_TIENDAS)]]),
    )
    return ConversationHandler.END


# ================================================================ HU-07 / HU-08 productos

async def productos_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (t,) = ids(PAT_PRODUCTOS, query.data)
    db = SessionLocal()
    try:
        uid = verificar(db, update.effective_user.id, t)
        prods = [
            (p.id, f"{'🟢' if p.activo else '⚫'} {p.nombre} ({p.unidad}) · {pesos(p.precio)}")
            for p in cat_srv.listar_productos(db, t, uid)
        ]
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "productos")
    finally:
        db.close()
    context.user_data["tienda_id"] = t
    texto = "🛒 Productos de la tienda (🟢 activo · ⚫ inactivo)\n"
    texto += "Elige un producto para verlo, editarlo o desactivarlo." if prods else "Aún no hay productos."
    await query.edit_message_text(
        texto,
        reply_markup=teclado([
            [("➕ Nuevo producto", f"prod_nuevo_{t}")],
            *[[(label, cb_producto(t, pid))] for pid, label in prods],
            _btn_volver_tienda(t),
        ]),
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- registro (HU-07)

def _cancelar_registro():
    return [("✖️ Cancelar", CB_PROD_CANCELAR)]


async def producto_nuevo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (t,) = ids(PAT_PROD_NUEVO, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        cats = [(c.id, c.nombre) for c in cat_srv.listar_categorias(db, t)]
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "nuevo producto")
    finally:
        db.close()
    if not cats:
        await query.edit_message_text(
            "Para registrar productos primero crea al menos una categoría.",
            reply_markup=teclado([[("📂 Categorías", cb_categorias(t))], _btn_volver_tienda(t)]),
        )
        return ConversationHandler.END
    context.user_data.update(tienda_id=t, flujo=FLUJO_PRODUCTO, prod={}, prod_cats=dict(cats))
    texto = "🆕 Nuevo producto (paso 1 de 6)\nEscribe el nombre del producto:"
    if ia_service.disponible():
        texto += "\n\n✨ ¿Tienes la foto a mano? Envíala primero y te sugiero la ficha con IA."
    await query.edit_message_text(texto, reply_markup=teclado([_cancelar_registro()]))
    return PROD_NOMBRE


async def producto_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nombre = cat_srv.limpiar(update.message.text)
    if not nombre:
        await update.message.reply_text("El nombre no puede estar vacío. Escribe el nombre del producto:")
        return PROD_NOMBRE
    context.user_data["prod"]["nombre"] = nombre
    await update.message.reply_text(
        f"Paso 2 de 6 · Unidad de medida de «{nombre}»: elige una o escríbela (ej: bolsa 500 g).",
        reply_markup=_teclado_unidades("prod_uni_", [_cancelar_registro()]),
    )
    return PROD_UNIDAD


async def _producto_unidad(update: Update, context, unidad: str):
    t = context.user_data["tienda_id"]
    prod = context.user_data["prod"]
    if not unidad:
        await responder(update, "Escribe la unidad de medida:", _teclado_unidades("prod_uni_", [_cancelar_registro()]))
        return PROD_UNIDAD
    db = SessionLocal()
    try:
        cat_srv.verificar_producto_unico(db, t, prod["nombre"], unidad)  # AC-021: aviso temprano
    except Exception as e:  # noqa: BLE001
        await responder(update, f"{texto_error(e)}\nEscribe otro nombre para el producto:", teclado([_cancelar_registro()]))
        return PROD_NOMBRE
    finally:
        db.close()
    prod["unidad"] = unidad
    await responder(update, "Paso 3 de 6 · Escribe una descripción breve del producto:", teclado([_cancelar_registro()]))
    return PROD_DESC


async def producto_unidad_boton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    (i,) = ids(PAT_PROD_UNIDAD, update.callback_query.data)
    return await _producto_unidad(update, context, UNIDADES[i] if i < len(UNIDADES) else "")


async def producto_unidad_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _producto_unidad(update, context, cat_srv.limpiar(update.message.text))


async def producto_descripcion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["prod"]["descripcion"] = update.message.text.strip()
    cats = context.user_data["prod_cats"]
    await update.message.reply_text(
        "Paso 4 de 6 · Elige la categoría:",
        reply_markup=teclado([*[[(nombre, f"prod_cat_{cid}")] for cid, nombre in cats.items()], _cancelar_registro()]),
    )
    return PROD_CATEGORIA


async def producto_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (cid,) = ids(PAT_PROD_CAT, query.data)
    cats = context.user_data["prod_cats"]
    if cid not in cats:
        await query.edit_message_text("Esa categoría no es válida. Elige una de la lista.",
                                      reply_markup=teclado([*[[(n, f"prod_cat_{c}")] for c, n in cats.items()], _cancelar_registro()]))
        return PROD_CATEGORIA
    context.user_data["prod"]["categoria_id"] = cid
    await query.edit_message_text(
        f"Categoría: {cats[cid]}\nPaso 5 de 6 · Escribe el precio en pesos (entero mayor a cero, ej: 2500):",
        reply_markup=teclado([_cancelar_registro()]),
    )
    return PROD_PRECIO


async def producto_precio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    precio = parse_entero(update.message.text)
    try:
        if precio is None:
            raise cat_srv.error(422, "PRECIO_INVALIDO", "El precio debe ser un número entero, por ejemplo 2500")
        cat_srv.validar_precio(precio)  # AC-020
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\nEscribe el precio de nuevo:", reply_markup=teclado([_cancelar_registro()]))
        return PROD_PRECIO
    context.user_data["prod"]["precio"] = precio
    if context.user_data["prod"].get("foto_file_id"):  # HU-43: la foto llegó al principio
        return await _resumen_producto(update, context)
    await update.message.reply_text("Paso 6 de 6 · 📷 Envía una foto del producto:", reply_markup=teclado([_cancelar_registro()]))
    return PROD_FOTO


async def producto_foto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["prod"]["foto_file_id"] = update.message.photo[-1].file_id  # DD-04: solo el file_id
    return await _resumen_producto(update, context)


async def _resumen_producto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    prod = context.user_data["prod"]
    cat_nombre = context.user_data["prod_cats"].get(prod["categoria_id"], "")
    await update.message.reply_text(
        "Resumen del nuevo producto:\n"
        f"• Nombre: {prod['nombre']}\n• Unidad: {prod['unidad']}\n• Descripción: {prod['descripcion'] or '—'}\n"
        f"• Categoría: {cat_nombre}\n• Precio: {pesos(prod['precio'])}\n• Foto: recibida ✅\n¿Confirmar registro?",
        reply_markup=teclado([[("✅ Confirmar", CB_PROD_CONFIRMAR), ("✖️ Cancelar", CB_PROD_CANCELAR)]]),
    )
    return PROD_CONFIRMAR


# ---------------------------------------------------------------- HU-43: ficha con IA desde la foto
# BR-034: la IA solo propone; el Administrador revisa (usar todo, campo por campo o descartar), el precio
# siempre lo escribe él y nada se guarda hasta el resumen con "✅ Confirmar".
# BR-035: sin clave o si la IA falla, se informa y sigue el registro manual (la foto ya queda guardada).
# RNF-006: la consulta corre como tarea aparte (no bloquea el bot) con tiempo límite de 15 s.
# RNF-007: una sola sugerencia por foto.

CAMPOS_IA = ("nombre", "unidad", "descripcion", "categoria")
NOMBRE_CAMPO_IA = {"nombre": "Nombre", "unidad": "Unidad", "descripcion": "Descripción", "categoria": "Categoría"}


async def producto_foto_primero(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """La foto llegó en el paso 1: se guarda y se ofrece "✨ Sugerir con IA" (AC-138)."""
    context.user_data["prod"]["foto_file_id"] = update.message.photo[-1].file_id
    if not ia_service.disponible():
        await update.message.reply_text(
            "📷 Foto guardada ✅. La sugerencia con IA no está activada; sigamos a mano.\n"
            "Paso 1 de 6 · Escribe el nombre del producto:", reply_markup=teclado([_cancelar_registro()]))
        return PROD_NOMBRE
    await update.message.reply_text(
        "📷 Foto recibida ✅\n¿Quieres que la IA te sugiera nombre, descripción, unidad y categoría?\n"
        "Tú revisas todo antes de guardar y el precio lo pones tú.",
        reply_markup=teclado([[("✨ Sugerir con IA", CB_IA_SUGERIR)], [("✍️ Llenar a mano", CB_IA_MANUAL)],
                              _cancelar_registro()]))
    return PROD_IA


async def producto_ia_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data.pop("prod_ia", None)
    context.user_data["prod"]["ia_cancelada"] = True
    await update.callback_query.edit_message_text(
        "✍️ Listo, a mano (la foto ya quedó ✅).\nPaso 1 de 6 · Escribe el nombre del producto:",
        reply_markup=teclado([_cancelar_registro()]))
    return PROD_NOMBRE


def _texto_propuesta(sug: dict) -> str:
    categoria = sug["categoria"] or "ninguna de tus categorías encaja: la eliges tú"
    return ("✨ Esto propone la IA (revísalo):\n"
            f"• Nombre: {sug['nombre']}\n• Unidad: {sug['unidad']}\n• Descripción: {sug['descripcion'] or '—'}\n"
            f"• Categoría: {categoria}\n\n💲 El precio lo pones tú. Nada se guarda hasta que confirmes.")


def _teclado_propuesta():
    return teclado([[("✅ Usar todo", CB_IA_USAR)], [("✏️ Editar campo por campo", CB_IA_EDITAR)],
                    [("🗑 Descartar", CB_IA_DESCARTAR)], _cancelar_registro()])


async def producto_ia_sugerir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-138: lanza la consulta como tarea aparte y libera el bot de inmediato (RNF-006)."""
    query = update.callback_query
    await query.answer()
    prod = context.user_data["prod"]
    if prod.get("ia_usada"):  # RNF-007: una sugerencia por foto
        await query.edit_message_text("Ya te sugerí una ficha para esta foto. Escribe el nombre para seguir a mano.",
                                      reply_markup=teclado([_cancelar_registro()]))
        return PROD_IA
    prod["ia_usada"] = True
    await query.edit_message_text("✨ Mirando la foto… (puede tardar hasta 15 s)\n"
                                  "Si prefieres, escribe el nombre y seguimos a mano.")
    context.application.create_task(
        _tarea_sugerencia(context, query.message.chat_id, query.message.message_id, prod["foto_file_id"],
                          list(context.user_data["prod_cats"].values())),
        update=update, name="ia_ficha_producto")
    return PROD_IA


async def _tarea_sugerencia(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int, file_id: str,
                            categorias: list[str]) -> None:
    prod = context.user_data.get("prod")
    try:
        archivo = await context.bot.get_file(file_id)
        imagen = bytes(await archivo.download_as_bytearray())
        mime = "image/png" if (archivo.file_path or "").lower().endswith(".png") else "image/jpeg"
        sugerencia = await ia_service.sugerir_ficha(imagen, mime, categorias)
    except ia_service.IAError as e:
        texto, markup = f"😕 {e.message}\n👉 Sigamos a mano (la foto ya quedó ✅): escribe el nombre del producto.", None
    except Exception:  # noqa: BLE001  (p. ej. no se pudo descargar la foto)
        logger.exception("Fallo inesperado al sugerir la ficha con IA")
        texto, markup = "😕 No pude analizar la foto.\n👉 Sigamos a mano: escribe el nombre del producto.", None
    else:
        texto, markup = _texto_propuesta(sugerencia), _teclado_propuesta()
        if prod is not None:
            context.user_data["prod_ia"] = sugerencia
    # Si mientras tanto canceló, cambió de flujo o siguió a mano, no se interrumpe con la propuesta.
    if (context.user_data.get("flujo") != FLUJO_PRODUCTO or context.user_data.get("prod") is not prod
            or prod is None or prod.get("nombre") or prod.get("ia_cancelada")):
        context.user_data.pop("prod_ia", None)
        return
    try:
        await context.bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=texto,
                                            reply_markup=markup or teclado([_cancelar_registro()]))
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo mostrar la sugerencia de la IA")


async def _seguir_con_sugerencia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Aplica la ficha (ya revisada) y pide lo que falte: categoría si no hubo y siempre el precio (BR-034)."""
    t = context.user_data["tienda_id"]
    prod = context.user_data["prod"]
    db = SessionLocal()
    try:
        cat_srv.verificar_producto_unico(db, t, prod["nombre"], prod["unidad"])  # AC-021
    except Exception as e:  # noqa: BLE001
        prod.pop("nombre", None)
        await responder(update, f"{texto_error(e)}\nEscribe otro nombre para el producto:", teclado([_cancelar_registro()]))
        return PROD_NOMBRE
    finally:
        db.close()
    cats = context.user_data["prod_cats"]
    if prod.get("categoria_id") not in cats:
        await responder(update, "Elige la categoría del producto:",
                        teclado([*[[(n, f"prod_cat_{c}")] for c, n in cats.items()], _cancelar_registro()]))
        return PROD_CATEGORIA
    await responder(update, f"Categoría: {cats[prod['categoria_id']]}\n"
                            "💲 El precio lo pones tú: escríbelo en pesos (entero mayor a cero, ej: 2500):",
                    teclado([_cancelar_registro()]))
    return PROD_PRECIO


def _aplicar_sugerencia(context, sug: dict) -> None:
    prod = context.user_data["prod"]
    prod.update(nombre=sug["nombre"], unidad=sug["unidad"], descripcion=sug["descripcion"])
    por_nombre = {n: c for c, n in context.user_data["prod_cats"].items()}
    if sug.get("categoria") in por_nombre:
        prod["categoria_id"] = por_nombre[sug["categoria"]]


async def producto_ia_usar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    sug = context.user_data.pop("prod_ia", None)
    if not sug:
        return await producto_ia_manual(update, context)
    _aplicar_sugerencia(context, sug)
    return await _seguir_con_sugerencia(update, context)


async def producto_ia_descartar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data.pop("prod_ia", None)
    context.user_data["prod"]["ia_cancelada"] = True
    await update.callback_query.edit_message_text(
        "🗑 Descarté la sugerencia. Sigamos a mano (la foto ya quedó ✅).\nPaso 1 de 6 · Escribe el nombre del producto:",
        reply_markup=teclado([_cancelar_registro()]))
    return PROD_NOMBRE


async def _preguntar_campo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sug = context.user_data["prod_ia"]
    i = context.user_data["ia_campo"]
    if i >= len(CAMPOS_IA):
        context.user_data.pop("ia_campo", None)
        _aplicar_sugerencia(context, context.user_data.pop("prod_ia"))
        return await _seguir_con_sugerencia(update, context)
    campo = CAMPOS_IA[i]
    paso = f"✏️ {i + 1} de {len(CAMPOS_IA)} · {NOMBRE_CAMPO_IA[campo]}"
    if campo == "categoria":
        cats = context.user_data["prod_cats"]
        actual = f"sugerida: «{sug['categoria']}»" if sug["categoria"] else "la IA no encontró una que encaje"
        filas = [[(n, f"prod_iacat_{c}")] for c, n in cats.items()]
        if sug["categoria"]:
            filas.insert(0, [("✅ Mantener", CB_IA_MANTENER)])
        await responder(update, f"{paso} ({actual}). Elige la categoría:", teclado([*filas, _cancelar_registro()]))
    else:
        await responder(update, f"{paso} sugerido: «{sug[campo] or '—'}»\nEscribe el nuevo valor o toca ✅ Mantener.",
                        teclado([[("✅ Mantener", CB_IA_MANTENER)], _cancelar_registro()]))
    return PROD_IA_EDIT


async def producto_ia_editar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    if not context.user_data.get("prod_ia"):
        return await producto_ia_manual(update, context)
    context.user_data["ia_campo"] = 0
    return await _preguntar_campo(update, context)


async def producto_ia_mantener(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data["ia_campo"] = context.user_data.get("ia_campo", 0) + 1
    return await _preguntar_campo(update, context)


async def producto_ia_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    (cid,) = ids(PAT_IA_CAT, update.callback_query.data)
    cats = context.user_data["prod_cats"]
    if cid in cats:
        context.user_data["prod_ia"]["categoria"] = cats[cid]
        context.user_data["ia_campo"] = context.user_data.get("ia_campo", 0) + 1
    return await _preguntar_campo(update, context)


async def producto_ia_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    campo = CAMPOS_IA[context.user_data.get("ia_campo", 0)]
    if campo == "categoria":
        return await _preguntar_campo(update, context)
    valor = cat_srv.limpiar(update.message.text)
    limite = {"nombre": 80, "unidad": 30, "descripcion": 150}[campo]
    if (not valor and campo != "descripcion") or len(valor) > limite:
        await update.message.reply_text(f"Escribe un valor de máximo {limite} caracteres (o toca ✅ Mantener).",
                                        reply_markup=teclado([[("✅ Mantener", CB_IA_MANTENER)], _cancelar_registro()]))
        return PROD_IA_EDIT
    context.user_data["prod_ia"][campo] = valor
    context.user_data["ia_campo"] = context.user_data.get("ia_campo", 0) + 1
    return await _preguntar_campo(update, context)


async def producto_foto_invalida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Envía una fotografía (como foto, no como archivo) del producto.",
                                    reply_markup=teclado([_cancelar_registro()]))
    return PROD_FOTO


async def producto_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    datos = context.user_data.pop("prod", {})
    context.user_data.pop("flujo", None)
    context.user_data.pop("prod_cats", None)
    db = SessionLocal()
    try:
        p = cat_srv.registrar_producto(db, t, verificar(db, update.effective_user.id, t), ProductoCreate(**datos))
        pid, nombre = p.id, p.nombre
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(
            texto_error(e, "registrar producto"),
            reply_markup=teclado([[("🔁 Intentar de nuevo", f"prod_nuevo_{t}")], [("🛒 Productos", cb_productos(t))]]),
        )
        return ConversationHandler.END
    finally:
        db.close()
    extra, lista = tienda_bot.avance(context, update.effective_user.id, t)
    await query.edit_message_text(
        f"✅ Producto «{nombre}» registrado y activo en el catálogo (modo simplificado: disponible).\n"
        f"Puedes configurar ahora su inventario.{extra}",
        reply_markup=teclado([
            [("📦 Configurar inventario", f"inv_modo_{t}_{pid}")],
            [("➕ Otro producto", f"prod_nuevo_{t}")],
            [("🛒 Productos", cb_productos(t))],
        ]),
    )
    await _qr_si_quedo_lista(update, context, t, lista)
    return ConversationHandler.END


async def _qr_si_quedo_lista(update: Update, context: ContextTypes.DEFAULT_TYPE, t: int, lista: bool):
    """AC-113: al llegar al 100 % se envía el QR de la tienda."""
    if lista:
        try:
            await tienda_bot.enviar_qr(context.bot, update.effective_chat.id, t)
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo enviar el QR de la tienda %s", t)


async def producto_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    for k in ("flujo", "prod", "prod_cats", "prod_ia", "ia_campo"):
        context.user_data.pop(k, None)
    t = context.user_data.get("tienda_id")
    await query.edit_message_text(
        "Registro de producto cancelado. No se guardó nada.",
        reply_markup=teclado([[("🛒 Productos", cb_productos(t))]]) if t else teclado([[("Mis tiendas", CB_MIS_TIENDAS)]]),
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- detalle, edición y desactivación (HU-08)

async def producto_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, pid = ids(PAT_PROD_VER, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        p = cat_srv.obtener_producto(db, t, pid)
        cat = db.get(Categoria, p.categoria_id)
        if p.modo_inventario == MODO_EXISTENCIAS:
            inv = f"Existencias (exacto): {p.existencias} {p.unidad} · umbral bajo: {p.umbral_bajo}"
        else:
            inv = f"Simplificado: {'Disponible' if p.disponible else 'Agotado'}"
        texto = (
            f"{'🟢 Activo' if p.activo else '⚫ Inactivo (oculto para clientes)'}\n"
            f"• Nombre: {p.nombre}\n• Unidad: {p.unidad}\n• Descripción: {p.descripcion or '—'}\n"
            f"• Categoría: {cat.nombre if cat else '—'}\n• Precio: {pesos(p.precio)}\n• Inventario: {inv}"
        )
        activo = p.activo
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "ver producto", t)
    finally:
        db.close()
    ed = lambda campo: f"prod_ed_{t}_{pid}_{campo}"  # noqa: E731
    await query.edit_message_text(
        texto,
        reply_markup=teclado([
            [("✏️ Nombre", ed("nombre")), ("✏️ Descripción", ed("descripcion"))],
            [("🗂 Categoría", ed("categoria")), ("📏 Unidad", ed("unidad"))],
            [("💲 Precio", ed("precio")), ("📷 Foto", ed("foto"))],
            [("📦 Inventario", f"inv_modo_{t}_{pid}")],
            [("🚫 Desactivar", f"prod_des_{t}_{pid}")] if activo else [("✅ Reactivar", f"prod_act_{t}_{pid}")],
            [("⬅️ Productos", cb_productos(t))],
        ]),
    )
    return ConversationHandler.END


def _cancelar_edicion():
    return [("✖️ Cancelar", CB_PE_CANCELAR)]


async def producto_editar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, pid, campo = re.match(PAT_PROD_EDITAR, query.data).groups()
    t, pid = int(t), int(pid)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        p = cat_srv.obtener_producto(db, t, pid)
        actual = {"nombre": p.nombre, "descripcion": p.descripcion or "—", "unidad": p.unidad,
                  "precio": p.precio, "categoria": p.categoria_id, "foto": None}[campo]
        nombre = p.nombre
        cats = [(c.id, c.nombre) for c in cat_srv.listar_categorias(db, t)] if campo == "categoria" else []
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "editar producto", t)
    finally:
        db.close()
    context.user_data.update(tienda_id=t, flujo=FLUJO_PRODUCTO_EDICION,
                             pe={"p": pid, "campo": campo, "nombre": nombre, "actual": actual})
    if campo == "categoria":
        markup = teclado([*[[(("• " if c == actual else "") + n, f"pe_cat_{c}")] for c, n in cats], _cancelar_edicion()])
        pregunta = f"Elige la nueva categoría de «{nombre}»:"
    elif campo == "unidad":
        markup = _teclado_unidades("pe_uni_", [_cancelar_edicion()])
        pregunta = f"Unidad actual de «{nombre}»: {actual}\nElige o escribe la nueva unidad:"
    elif campo == "foto":
        markup = teclado([_cancelar_edicion()])
        pregunta = f"📷 Envía la nueva foto de «{nombre}»:"
    elif campo == "precio":
        markup = teclado([_cancelar_edicion()])
        pregunta = f"Precio actual de «{nombre}»: {pesos(actual)}\nEscribe el nuevo precio (entero mayor a cero):"
    else:
        markup = teclado([_cancelar_edicion()])
        pregunta = f"{CAMPOS[campo]} actual: {actual}\nEscribe el nuevo valor:"
    await query.edit_message_text(pregunta, reply_markup=markup)
    return PE_VALOR


async def _aplicar_edicion(update: Update, context, cambios: dict):
    t = context.user_data["tienda_id"]
    pe = context.user_data["pe"]
    db = SessionLocal()
    try:
        cat_srv.actualizar_producto(db, t, verificar(db, update.effective_user.id, t), pe["p"], ProductoUpdate(**cambios))
    except Exception as e:  # noqa: BLE001
        # AC-024: se muestra la regla incumplida y se puede reintentar en el mismo paso.
        await responder(update, f"{texto_error(e, 'editar producto')}\nIntenta de nuevo:", teclado([_cancelar_edicion()]))
        return PE_VALOR
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    context.user_data.pop("pe", None)
    await responder(
        update, f"✅ {CAMPOS[pe['campo']]} de «{pe['nombre']}» actualizado.",
        teclado([[("👁 Ver producto", cb_producto(t, pe["p"]))], [("🛒 Productos", cb_productos(t))]]),
    )
    return ConversationHandler.END


async def producto_editar_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pe = context.user_data["pe"]
    campo, texto = pe["campo"], update.message.text
    if campo == "precio":
        precio = parse_entero(texto)
        try:
            if precio is None:
                raise cat_srv.error(422, "PRECIO_INVALIDO", "El precio debe ser un número entero, por ejemplo 2500")
            cat_srv.validar_precio(precio)
        except Exception as e:  # noqa: BLE001
            await update.message.reply_text(f"{texto_error(e)}\nEscribe el precio de nuevo:", reply_markup=teclado([_cancelar_edicion()]))
            return PE_VALOR
        pe["nuevo"] = precio
        # AC-068: resumen con valor anterior y nuevo; solo se aplica al confirmar.
        await update.message.reply_text(
            f"💲 Cambio de precio de «{pe['nombre']}»\n• Precio anterior: {pesos(pe['actual'])}\n"
            f"• Precio nuevo: {pesos(precio)}\n¿Confirmar el cambio?",
            reply_markup=teclado([[("✅ Confirmar", CB_PE_CONFIRMAR), ("✖️ Cancelar", CB_PE_CANCELAR)]]),
        )
        return PE_CONFIRMAR
    if campo == "categoria":
        await update.message.reply_text("Elige la categoría con los botones.")
        return PE_VALOR
    if campo == "foto":
        await update.message.reply_text("Envía una fotografía (como foto, no como archivo).")
        return PE_VALOR
    return await _aplicar_edicion(update, context, {campo: texto})


async def producto_editar_unidad_boton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    (i,) = ids(PAT_PE_UNIDAD, update.callback_query.data)
    if context.user_data["pe"]["campo"] != "unidad" or i >= len(UNIDADES):
        return PE_VALOR
    return await _aplicar_edicion(update, context, {"unidad": UNIDADES[i]})


async def producto_editar_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    (cid,) = ids(PAT_PE_CAT, update.callback_query.data)
    if context.user_data["pe"]["campo"] != "categoria":
        return PE_VALOR
    return await _aplicar_edicion(update, context, {"categoria_id": cid})


async def producto_editar_foto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data["pe"]["campo"] != "foto":
        await update.message.reply_text("Ahora se espera un texto, no una foto.")
        return PE_VALOR
    return await _aplicar_edicion(update, context, {"foto_file_id": update.message.photo[-1].file_id})


async def producto_precio_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    return await _aplicar_edicion(update, context, {"precio": context.user_data["pe"]["nuevo"]})


async def producto_editar_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    pe = context.user_data.pop("pe", {})
    t = context.user_data.get("tienda_id")
    filas = [[("👁 Ver producto", cb_producto(t, pe["p"]))]] if t and pe else [[("Mis tiendas", CB_MIS_TIENDAS)]]
    await query.edit_message_text("Cambio cancelado. El producto no se modificó.", reply_markup=teclado(filas))
    return ConversationHandler.END


async def producto_desactivar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-068: resumen del efecto de la desactivación antes de aplicarla."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, pid = ids(PAT_PROD_DESACTIVAR, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        p = cat_srv.obtener_producto(db, t, pid)
        nombre, unidad = p.nombre, p.unidad
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "desactivar producto", t)
    finally:
        db.close()
    await query.edit_message_text(
        f"🚫 Desactivar «{nombre}» ({unidad})\n"
        "Efecto: dejará de mostrarse en el catálogo para clientes y no podrá agregarse a nuevos carritos. "
        "Sus datos e historial se conservan y puedes reactivarlo después.\n¿Confirmar la desactivación?",
        reply_markup=teclado([[("✅ Confirmar", f"prod_desconf_{t}_{pid}"), ("✖️ Cancelar", cb_producto(t, pid))]]),
    )
    return ConversationHandler.END


async def _cambiar_estado(update: Update, context, patron: str, activo: bool):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, pid = ids(patron, query.data)
    db = SessionLocal()
    try:
        uid = verificar(db, update.effective_user.id, t)
        p = cat_srv.cambiar_estado_producto(db, t, uid, pid, activo)
        nombre = p.nombre
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "estado de producto"),
                                      reply_markup=teclado([[("👁 Ver producto", cb_producto(t, pid))]]))
        return ConversationHandler.END
    finally:
        db.close()
    texto = (f"✅ «{nombre}» reactivado: vuelve a mostrarse en el catálogo." if activo
             else f"✅ «{nombre}» desactivado: ya no se muestra a los clientes.")
    await query.edit_message_text(
        texto, reply_markup=teclado([[("👁 Ver producto", cb_producto(t, pid))], [("🛒 Productos", cb_productos(t))]]),
    )
    return ConversationHandler.END


async def producto_desactivar_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _cambiar_estado(update, context, PAT_PROD_DESACT_CONF, False)


async def producto_activar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _cambiar_estado(update, context, PAT_PROD_ACTIVAR, True)


# ================================================================ HU-09 modo de inventario

async def inventario_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, pid = ids(PAT_INVENTARIO, query.data)
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t)
        p = cat_srv.obtener_producto(db, t, pid)
        nombre = p.nombre
        actual = ("Existencias (exacto): " + _estado_inventario(p.modo_inventario, p.existencias, p.disponible, p.unidad)
                  if p.modo_inventario == MODO_EXISTENCIAS
                  else "Simplificado: " + _estado_inventario(p.modo_inventario, p.existencias, p.disponible))
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "inventario", t)
    finally:
        db.close()
    context.user_data.update(tienda_id=t, flujo=FLUJO_INVENTARIO, inv={"p": pid, "nombre": nombre})
    await query.edit_message_text(
        f"📦 Inventario de «{nombre}»\nModo actual: {actual}\n\nElige el modo:\n"
        "• Existencias: controla la cantidad exacta, con umbral de existencias bajas.\n"
        "• Simplificado: solo disponible o agotado.",
        reply_markup=teclado([
            [("🔢 Existencias", "inv_set_EXISTENCIAS"), ("✅ Simplificado", "inv_set_SIMPLE")],
            [("⬅️ Ver producto", cb_producto(t, pid))],
        ]),
    )
    return INV_MODO


async def inventario_modo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (modo,) = re.match(PAT_INV_SET, query.data).groups()
    inv = context.user_data["inv"]
    inv["modo"] = modo
    volver = [("⬅️ Ver producto", cb_producto(context.user_data["tienda_id"], inv["p"]))]
    if modo == MODO_EXISTENCIAS:
        await query.edit_message_text("Escribe la cantidad inicial de existencias (entero ≥ 0):", reply_markup=teclado([volver]))
        return INV_CANTIDAD
    await query.edit_message_text(
        f"¿«{inv['nombre']}» está disponible?",
        reply_markup=teclado([[("✅ Disponible", "inv_disp_si"), ("❌ Agotado", "inv_disp_no")], volver]),
    )
    return INV_DISPONIBLE


async def inventario_cantidad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    n = parse_entero(update.message.text)
    if n is None or n < 0:
        await update.message.reply_text("La cantidad debe ser un número entero mayor o igual a cero. Escríbela de nuevo:")
        return INV_CANTIDAD
    context.user_data["inv"]["existencias"] = n
    await update.message.reply_text("Escribe el umbral de existencias bajas (entero ≥ 0, ej: 5):")
    return INV_UMBRAL


async def inventario_umbral(update: Update, context: ContextTypes.DEFAULT_TYPE):
    n = parse_entero(update.message.text)
    if n is None or n < 0:
        await update.message.reply_text("El umbral debe ser un número entero mayor o igual a cero. Escríbelo de nuevo:")
        return INV_UMBRAL
    context.user_data["inv"]["umbral_bajo"] = n
    return await _inventario_guardar(update, context)


async def inventario_disponible(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data["inv"]["disponible"] = update.callback_query.data.endswith("_si")
    return await _inventario_guardar(update, context)


async def _inventario_guardar(update: Update, context):
    t = context.user_data["tienda_id"]
    inv = context.user_data.pop("inv", {})
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        p = inv_srv.configurar_inventario(
            db, t, verificar(db, update.effective_user.id, t), inv["p"],
            InventarioConfig(modo=inv["modo"], existencias=inv.get("existencias"),
                             umbral_bajo=inv.get("umbral_bajo"), disponible=inv.get("disponible")),
        )
        if p.modo_inventario == MODO_EXISTENCIAS:
            resumen = f"• Modo: Existencias\n• Existencias: {p.existencias} {p.unidad}\n• Umbral bajo: {p.umbral_bajo}"
        else:
            resumen = f"• Modo: Simplificado\n• Estado: {'Disponible' if p.disponible else 'Agotado'}"
        alertas = alertas_service.tomar(db)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "configurar inventario"),
                        teclado([[("🔁 Intentar de nuevo", f"inv_modo_{t}_{inv.get('p')}")], [("🛒 Productos", cb_productos(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    await responder(
        update, f"✅ Inventario de «{inv['nombre']}» configurado:\n{resumen}",
        teclado([[("👁 Ver producto", cb_producto(t, inv["p"]))], [("🛒 Productos", cb_productos(t))]]),
    )
    await notificaciones_service.notificar_alertas(alertas, bot=context.bot)
    return ConversationHandler.END


# ================================================================ HU-10 disponibilidad / existencias

async def disponibilidad_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (t,) = ids(PAT_DISPONIBILIDAD, query.data)
    db = SessionLocal()
    try:
        uid = obtener_usuario_id(db, update.effective_user.id)
        prods = [
            (p.id, f"{p.nombre} ({p.unidad}) · {_estado_inventario(p.modo_inventario, p.existencias, p.disponible)}")
            for p in inv_srv.productos_para_disponibilidad(db, t, uid)  # AC-070: verifica el permiso
        ]
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "disponibilidad", t)
    finally:
        db.close()
    context.user_data["tienda_id"] = t
    await query.edit_message_text(
        "📦 Disponibilidad y existencias\n" + ("Elige un producto para actualizarlo." if prods else "No hay productos activos."),
        reply_markup=teclado([*[[(label, f"disp_ver_{t}_{pid}")] for pid, label in prods], _btn_volver_tienda(t)]),
    )
    return ConversationHandler.END


async def disponibilidad_producto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, pid = ids(PAT_DISP_VER, query.data)
    db = SessionLocal()
    try:
        inv_srv.verificar_permiso_disponibilidad(db, obtener_usuario_id(db, update.effective_user.id), t)
        p = cat_srv.obtener_producto(db, t, pid)
        info = {"p": pid, "nombre": p.nombre, "unidad": p.unidad, "modo": p.modo_inventario,
                "existencias": p.existencias, "disponible": p.disponible, "umbral": p.umbral_bajo}
    except Exception as e:  # noqa: BLE001
        return await _error_apertura(update, e, "disponibilidad de producto", t)
    finally:
        db.close()
    context.user_data.update(tienda_id=t, flujo=FLUJO_DISPONIBILIDAD, disp=info)
    volver = [("⬅️ Disponibilidad", cb_disponibilidad(t))]
    if info["modo"] == MODO_EXISTENCIAS:
        await query.edit_message_text(
            f"🔢 «{info['nombre']}»: {info['existencias']} {info['unidad']} en existencias.\nEscribe la nueva cantidad:",
            reply_markup=teclado([volver]),
        )
    else:
        await query.edit_message_text(
            f"«{info['nombre']}» está {'Disponible' if info['disponible'] else 'Agotado'} (modo simplificado).\n¿Cómo quieres marcarlo?",
            reply_markup=teclado([[("✅ Disponible", "disp_set_si"), ("❌ Agotado", "disp_set_no")], volver]),
        )
    return DISP_VALOR


async def _fin_disponibilidad(update: Update, context, texto: str):
    t = context.user_data["tienda_id"]
    context.user_data.pop("flujo", None)
    context.user_data.pop("disp", None)
    await responder(update, texto, teclado([[("📦 Disponibilidad", cb_disponibilidad(t))], _btn_volver_tienda(t)]))
    return ConversationHandler.END


async def disponibilidad_cantidad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    t = context.user_data["tienda_id"]
    info = context.user_data["disp"]
    volver = teclado([[("⬅️ Disponibilidad", cb_disponibilidad(t))]])
    cantidad = parse_entero(update.message.text)
    if cantidad is None:
        await update.message.reply_text("Escribe un número entero (ej: 12).", reply_markup=volver)
        return DISP_VALOR
    db = SessionLocal()
    try:
        # En modo simplificado el servicio rechaza la cantidad (AC-069).
        p = inv_srv.actualizar_existencias(db, t, obtener_usuario_id(db, update.effective_user.id), info["p"], cantidad)
        existencias, umbral = p.existencias, p.umbral_bajo
        alertas = alertas_service.tomar(db)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(texto_error(e, "actualizar existencias"), reply_markup=volver)
        return DISP_VALOR
    finally:
        db.close()
    texto = f"✅ Existencias de «{info['nombre']}» actualizadas: {existencias} {info['unidad']}. El catálogo ya muestra el cambio."
    if existencias == 0:
        texto += "\n⚠️ Quedó agotado: no se podrá agregar a nuevos carritos."
    elif umbral is not None and existencias <= umbral:
        texto += f"\n⚠️ Está en o por debajo del umbral de existencias bajas ({umbral})."
    resultado = await _fin_disponibilidad(update, context, texto)
    await notificaciones_service.notificar_alertas(alertas, bot=context.bot)
    return resultado


async def disponibilidad_estado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    info = context.user_data["disp"]
    disponible = query.data.endswith("_si")
    db = SessionLocal()
    try:
        inv_srv.actualizar_disponibilidad(db, t, obtener_usuario_id(db, update.effective_user.id), info["p"], disponible)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "actualizar disponibilidad"),
                                      reply_markup=teclado([[("⬅️ Disponibilidad", cb_disponibilidad(t))]]))
        return DISP_VALOR
    finally:
        db.close()
    estado = "Disponible" if disponible else "Agotado (no se podrá agregar a nuevos carritos)"
    return await _fin_disponibilidad(update, context, f"✅ «{info['nombre']}» marcado como {estado}.")


# ================================================================ registro de handlers

# Pantallas de navegación (sin estado). Se registran en el grupo 0 y también como fallbacks
# de cada conversación, para que salir a otra pantalla cierre la conversación abierta.
NAVEGACION = [
    (PAT_CATEGORIAS, categorias_menu),
    (PAT_CAT_VER, categoria_ver),
    (PAT_PRODUCTOS, productos_menu),
    (PAT_PROD_VER, producto_ver),
    (PAT_PROD_DESACTIVAR, producto_desactivar),
    (PAT_PROD_DESACT_CONF, producto_desactivar_confirmar),
    (PAT_PROD_ACTIVAR, producto_activar),
    (PAT_DISPONIBILIDAD, disponibilidad_menu),
]


def handlers_navegacion() -> list[CallbackQueryHandler]:
    return [CallbackQueryHandler(fn, pattern=pat) for pat, fn in NAVEGACION]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    """``fallbacks``: función que devuelve handlers de navegación nuevos para cada conversación."""
    f_cat, f_prod, f_pe, f_inv, f_disp = (
        _FlujoActivo(FLUJO_CATEGORIAS), _FlujoActivo(FLUJO_PRODUCTO), _FlujoActivo(FLUJO_PRODUCTO_EDICION),
        _FlujoActivo(FLUJO_INVENTARIO), _FlujoActivo(FLUJO_DISPONIBILIDAD),
    )
    for f in (f_cat, f_prod, f_pe, f_inv, f_disp):
        f.application = application

    categorias = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(categoria_nueva, pattern=PAT_CAT_NUEVA),
            CallbackQueryHandler(categoria_editar, pattern=PAT_CAT_EDITAR),
        ],
        states={
            CAT_NOMBRE: [MessageHandler(texto_en_flujo(f_cat), categoria_nombre)],
            CAT_ORDEN: [
                MessageHandler(texto_en_flujo(f_cat), categoria_orden_texto),
                CallbackQueryHandler(categoria_orden_auto, pattern=f"^{CB_CAT_ORDEN_AUTO}$"),
            ],
            CAT_CONFIRMAR: [CallbackQueryHandler(categoria_confirmar, pattern=f"^{CB_CONFIRMAR_CAT}$")],
            CAT_EDIT_VALOR: [MessageHandler(texto_en_flujo(f_cat), categoria_edit_valor)],
            CAT_EDIT_CONFIRMAR: [CallbackQueryHandler(categoria_edit_confirmar, pattern=f"^{CB_CAT_ED_CONFIRMAR}$")],
        },
        fallbacks=[CallbackQueryHandler(categorias_cancelar, pattern=f"^{CB_CANCELAR_CAT}$"), *fallbacks()],
        name="categorias", **comunes,
    )
    productos = ConversationHandler(
        entry_points=[CallbackQueryHandler(producto_nuevo, pattern=PAT_PROD_NUEVO)],
        states={
            PROD_NOMBRE: [MessageHandler(texto_en_flujo(f_prod), producto_nombre),
                          MessageHandler(foto_en_flujo(f_prod), producto_foto_primero)],  # HU-43
            PROD_IA: [
                CallbackQueryHandler(producto_ia_sugerir, pattern=f"^{CB_IA_SUGERIR}$"),
                CallbackQueryHandler(producto_ia_manual, pattern=f"^{CB_IA_MANUAL}$"),
                CallbackQueryHandler(producto_ia_usar, pattern=f"^{CB_IA_USAR}$"),
                CallbackQueryHandler(producto_ia_editar, pattern=f"^{CB_IA_EDITAR}$"),
                CallbackQueryHandler(producto_ia_descartar, pattern=f"^{CB_IA_DESCARTAR}$"),
                MessageHandler(texto_en_flujo(f_prod), producto_nombre),  # seguir a mano en cualquier momento
            ],
            PROD_IA_EDIT: [
                MessageHandler(texto_en_flujo(f_prod), producto_ia_texto),
                CallbackQueryHandler(producto_ia_mantener, pattern=f"^{CB_IA_MANTENER}$"),
                CallbackQueryHandler(producto_ia_categoria, pattern=PAT_IA_CAT),
            ],
            PROD_UNIDAD: [
                MessageHandler(texto_en_flujo(f_prod), producto_unidad_texto),
                CallbackQueryHandler(producto_unidad_boton, pattern=PAT_PROD_UNIDAD),
            ],
            PROD_DESC: [MessageHandler(texto_en_flujo(f_prod), producto_descripcion)],
            PROD_CATEGORIA: [CallbackQueryHandler(producto_categoria, pattern=PAT_PROD_CAT)],
            PROD_PRECIO: [MessageHandler(texto_en_flujo(f_prod), producto_precio)],
            PROD_FOTO: [
                MessageHandler(foto_en_flujo(f_prod), producto_foto),
                MessageHandler(texto_en_flujo(f_prod), producto_foto_invalida),
            ],
            PROD_CONFIRMAR: [CallbackQueryHandler(producto_confirmar, pattern=f"^{CB_PROD_CONFIRMAR}$")],
        },
        fallbacks=[CallbackQueryHandler(producto_cancelar, pattern=f"^{CB_PROD_CANCELAR}$"), *fallbacks()],
        name="productos", **comunes,
    )
    edicion = ConversationHandler(
        entry_points=[CallbackQueryHandler(producto_editar, pattern=PAT_PROD_EDITAR)],
        states={
            PE_VALOR: [
                MessageHandler(texto_en_flujo(f_pe), producto_editar_texto),
                MessageHandler(foto_en_flujo(f_pe), producto_editar_foto),
                CallbackQueryHandler(producto_editar_unidad_boton, pattern=PAT_PE_UNIDAD),
                CallbackQueryHandler(producto_editar_categoria, pattern=PAT_PE_CAT),
            ],
            PE_CONFIRMAR: [CallbackQueryHandler(producto_precio_confirmar, pattern=f"^{CB_PE_CONFIRMAR}$")],
        },
        fallbacks=[CallbackQueryHandler(producto_editar_cancelar, pattern=f"^{CB_PE_CANCELAR}$"), *fallbacks()],
        name="producto_edicion", **comunes,
    )
    inventario = ConversationHandler(
        entry_points=[CallbackQueryHandler(inventario_inicio, pattern=PAT_INVENTARIO)],
        states={
            INV_MODO: [CallbackQueryHandler(inventario_modo, pattern=PAT_INV_SET)],
            INV_CANTIDAD: [MessageHandler(texto_en_flujo(f_inv), inventario_cantidad)],
            INV_UMBRAL: [MessageHandler(texto_en_flujo(f_inv), inventario_umbral)],
            INV_DISPONIBLE: [CallbackQueryHandler(inventario_disponible, pattern=PAT_INV_DISP)],
        },
        fallbacks=fallbacks(),
        name="inventario", **comunes,
    )
    disponibilidad = ConversationHandler(
        entry_points=[CallbackQueryHandler(disponibilidad_producto, pattern=PAT_DISP_VER)],
        states={
            DISP_VALOR: [
                MessageHandler(texto_en_flujo(f_disp), disponibilidad_cantidad),
                CallbackQueryHandler(disponibilidad_estado, pattern=PAT_DISP_SET),
            ],
        },
        fallbacks=fallbacks(),
        name="disponibilidad", **comunes,
    )
    return [categorias, productos, edicion, inventario, disponibilidad]
