"""Panel de la tienda en la Mini App (HU-41, RF-041).

AC-131: solo Administrador o Empleado con perm_pedidos de esa tienda (``verificar_acceso(..., "pedidos")``);
un usuario de otra tienda o sin el permiso recibe 403, y un pedido de otra tienda responde 404.
AC-132: indicadores del día. AC-133: tablero por estado con las acciones válidas de la máquina de estados.
AC-134: las acciones usan exactamente los servicios del bot (``pedido_service.cambiar_estado`` y
``asignar_domiciliario``); la API notifica igual que el bot (cliente, alertas, domiciliario).
"""
from sqlalchemy.orm import Session

from app.models.pedido import (
    CANCELADO, CONFIRMADO, DESPACHADO, EN_PREPARACION, ENTREGADO, LISTO, RECHAZADO, REGISTRADO, TRANSFERENCIA, Cliente,
    Pedido,
)
from app.models.tienda import ADMIN, Tienda
from app.services import alertas_service, contexto_service, horario_service, pedido_service, reportes_service
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error
from app.services.pedido_service import NOMBRE_ESTADO, NOMBRE_MODALIDAD, NOMBRE_PAGO, TIENDA
from app.services.tienda_service import obtener_usuario_id

# Columnas del tablero (AC-133). Despachado se muestra como "En camino".
COLUMNAS = ((REGISTRADO, "Registrado"), (CONFIRMADO, "Confirmado"), (EN_PREPARACION, "En preparación"),
            (LISTO, "Listo"), (DESPACHADO, "En camino"))

# Acción por destino: etiqueta del botón, si pide motivo y la pregunta de confirmación ({p} = número).
ACCIONES = {
    CONFIRMADO: ("✅ Confirmar", False, "¿Confirmar el pedido #{p}? Se descontarán las existencias y se avisará al cliente."),
    RECHAZADO: ("⛔ Rechazar", True, "¿Rechazar el pedido #{p}? El cliente verá el motivo."),
    EN_PREPARACION: ("🧺 Pasar a En preparación", False, "¿Pasar el pedido #{p} a En preparación? Se avisará al cliente."),
    LISTO: ("📦 Marcar Listo", False, "¿Marcar Listo el pedido #{p}? Se avisará al cliente."),
    DESPACHADO: ("🛵 Marcar En camino", False, "¿Marcar En camino el pedido #{p}? Se avisará al cliente."),
    ENTREGADO: ("🤝 Marcar Entregado", False, "¿Marcar Entregado el pedido #{p}? El pedido quedará cerrado."),
    CANCELADO: ("✖️ Cancelar pedido", True, "¿Cancelar el pedido #{p}? Se reintegran las existencias si ya se habían descontado."),
}


def autorizar(db: Session, telegram_id, tienda_id: int) -> int:
    """AC-131: devuelve el id interno del usuario si puede usar el panel de la tienda."""
    usuario_id = obtener_usuario_id(db, telegram_id)
    verificar_acceso(db, usuario_id, tienda_id, "pedidos")
    if db.get(Tienda, tienda_id) is None:
        raise error(404, "TIENDA_NO_ENCONTRADA", "La tienda no existe")
    return usuario_id


def minutos_desde(dt) -> int:
    """Minutos desde ``dt`` (UTC guardado) con el mismo reloj del horario (hora de Colombia + 5 h)."""
    ahora_utc = horario_service.ahora_local() + reportes_service.OFFSET_COLOMBIA
    return max(0, int((ahora_utc - dt).total_seconds() // 60))


def _hoy_utc() -> tuple:
    hoy = horario_service.ahora_local().date()
    return reportes_service._limites_utc(hoy, hoy)


def indicadores(db: Session, tienda_id: int) -> dict:
    """AC-132: del día (hora de Colombia), salvo pendientes e inventario, que son la foto actual."""
    inicio, fin = _hoy_utc()
    hoy = db.query(Pedido).filter(Pedido.tienda_id == tienda_id, Pedido.creado_en >= inicio, Pedido.creado_en < fin).all()
    pendientes = db.query(Pedido).filter(Pedido.tienda_id == tienda_id, Pedido.estado == REGISTRADO).count()
    inventario = reportes_service.inventario_critico(db, tienda_id)
    return {
        "pedidos_hoy": len(hoy),
        "ventas_hoy": sum(p.total for p in hoy if p.estado == ENTREGADO),
        "entregados_hoy": sum(1 for p in hoy if p.estado == ENTREGADO),
        "pendientes": pendientes,
        "agotados": len(inventario["agotados"]), "bajos": len(inventario["bajos"]),
        "agotados_lista": inventario["agotados"], "bajos_lista": inventario["bajos"],
    }


def tablero(db: Session, tienda_id: int) -> list[dict]:
    """AC-133: pedidos activos por columna, los más antiguos primero (se atienden en orden)."""
    pedidos = (db.query(Pedido).filter(Pedido.tienda_id == tienda_id, Pedido.estado.in_([e for e, _ in COLUMNAS]))
               .order_by(Pedido.creado_en, Pedido.id).all())
    columnas = []
    for estado, nombre in COLUMNAS:
        tarjetas = [{
            "id": p.id, "cliente": db.get(Cliente, p.cliente_id).nombre, "total": p.total,
            "modalidad": p.modalidad, "modalidad_nombre": NOMBRE_MODALIDAD[p.modalidad],
            "medio_pago": p.medio_pago, "minutos": minutos_desde(p.creado_en),
            "espera_comprobante": p.medio_pago == TRANSFERENCIA and not p.comprobante_file_id,
        } for p in pedidos if p.estado == estado]
        columnas.append({"estado": estado, "nombre": nombre, "cantidad": len(tarjetas), "pedidos": tarjetas})
    return columnas


def resumen(db: Session, telegram_id, tienda_id: int) -> dict:
    """Encabezado (rol y estado de la tienda), indicadores y tablero en una sola consulta (refrescar)."""
    autorizar(db, telegram_id, tienda_id)
    tienda = db.get(Tienda, tienda_id)
    ctx = contexto_service.contexto_en_tienda(db, telegram_id, tienda_id)
    atencion = horario_service.estado_atencion(db, tienda_id)
    return {
        "tienda": {"id": tienda.id, "nombre": tienda.nombre, "abierta": atencion.abierta,
                   "mensaje_horario": atencion.mensaje, "proximo_horario": atencion.proximo_horario,
                   "cerrada_temporalmente": atencion.cerrada_temporalmente, "motivo_cierre": atencion.motivo_cierre,
                   "reapertura": atencion.reapertura},
        "rol": ctx.etiqueta if ctx else None,
        "es_admin": bool(ctx and ctx.rol == ADMIN),
        "indicadores": indicadores(db, tienda_id),
        "tablero": tablero(db, tienda_id),
    }


def detalle(db: Session, telegram_id, tienda_id: int, pedido_id: int) -> dict:
    """Detalle con productos y acciones válidas (mismas reglas que el bot: ``detalle_para_tienda``)."""
    usuario_id = autorizar(db, telegram_id, tienda_id)
    d = pedido_service.detalle_para_tienda(db, tienda_id, usuario_id, pedido_id)
    pedido = db.get(Pedido, pedido_id)
    acciones = [{"destino": destino, "etiqueta": ACCIONES[destino][0], "requiere_motivo": ACCIONES[destino][1],
                 "confirmacion": ACCIONES[destino][2].format(p=pedido_id)}
                for destino in d["transiciones"] if destino in ACCIONES]
    espera = d["medio_pago"] == TRANSFERENCIA and not d["comprobante_file_id"]
    if espera:  # AC-087: sin comprobante no se puede confirmar (el servicio también lo impide)
        acciones = [a for a in acciones if a["destino"] != CONFIRMADO]
    domiciliarios = pedido_service.domiciliarios_disponibles(db, tienda_id, usuario_id) if d["puede_asignar"] else []
    return {
        **{k: d[k] for k in ("id", "estado", "estado_nombre", "modalidad", "subtotal", "descuento", "costo_domicilio",
                             "total", "creado_en", "direccion", "zona", "observaciones", "motivo", "cliente",
                             "domiciliario", "items", "historial", "puede_asignar")},
        "modalidad_nombre": NOMBRE_MODALIDAD[d["modalidad"]], "medio_pago": d["medio_pago"],
        "medio_pago_nombre": NOMBRE_PAGO[d["medio_pago"]], "minutos": minutos_desde(pedido.creado_en),
        "transferencia": d["medio_pago"] == TRANSFERENCIA, "tiene_comprobante": bool(d["comprobante_file_id"]),
        "espera_comprobante": espera, "acciones": acciones, "domiciliarios": domiciliarios,
        "entrega_domiciliario": bool(d["asignacion_habilitada"] and d["modalidad"] == "DOMICILIO" and d["domiciliario"]
                                     and d["estado"] in (LISTO, DESPACHADO)
                                     and not {DESPACHADO, ENTREGADO} & set(d["transiciones"])),
    }


def cambiar_estado(db: Session, telegram_id, tienda_id: int, pedido_id: int, destino: str,
                   motivo: str | None) -> tuple[dict, list[dict]]:
    """AC-133 / AC-134: la misma puerta que el bot (DD-01). Devuelve (info para notificar, alertas)."""
    usuario_id = autorizar(db, telegram_id, tienda_id)
    if destino not in ACCIONES:
        raise error(422, "ESTADO_INVALIDO", "Esa acción no existe")
    info = pedido_service.cambiar_estado(db, pedido_id, destino, TIENDA, usuario_id, motivo=motivo, tienda_id=tienda_id)
    return info, alertas_service.tomar(db)


def asignar(db: Session, telegram_id, tienda_id: int, pedido_id: int, domiciliario_id: int) -> dict:
    usuario_id = autorizar(db, telegram_id, tienda_id)
    return pedido_service.asignar_domiciliario(db, tienda_id, usuario_id, pedido_id, domiciliario_id)


def comprobante(db: Session, telegram_id, tienda_id: int, pedido_id: int) -> str:
    """file_id del comprobante (solo para la tienda del pedido)."""
    usuario_id = autorizar(db, telegram_id, tienda_id)
    d = pedido_service.detalle_para_tienda(db, tienda_id, usuario_id, pedido_id)
    if not d["comprobante_file_id"]:
        raise error(404, "SIN_COMPROBANTE", f"El pedido #{pedido_id} aún no tiene comprobante.")
    return d["comprobante_file_id"]


def ventas(db: Session, telegram_id, tienda_id: int) -> dict:
    """AC-136 / AC-137: gráfica de 7 días y top 5 (reporte: solo el Administrador, D-25)."""
    usuario_id = autorizar(db, telegram_id, tienda_id)
    return reportes_service.ventas_semana(db, tienda_id, usuario_id)

