"""Confirmación de pedido (RF-019, FL-11).

``previsualizar`` arma el resumen (AC-042) y lista lo que impide confirmar: horario (AC-080),
pedido mínimo en domicilio (AC-081), disponibilidad, modalidad, zona y datos del cliente
(AC-078). También informa cambios de precio frente a lo que el cliente vio al agregar (D-20).

``registrar_pedido`` revalida todo (DD-06) y compara con el resumen que el cliente confirmó:
si algo cambió devuelve 409 PEDIDO_CAMBIOS con las diferencias y no registra (AC-082). Si todo
coincide, en UNA transacción guarda datos del cliente y autorización (D-13, D-28), crea el pedido
en estado Registrado con copia de nombre y precio, inserta el historial (DD-03) y vacía el carrito.
Las notificaciones se envían después, fuera de la transacción (DD-08).

Ciclo de vida (RF-020 a RF-023): la máquina de estados vive SOLO aquí (DD-01, ``TRANSICIONES``,
sección 10b de la SPEC). ``cambiar_estado`` es la única forma de mover un pedido: valida actor,
permiso, transición y motivo; al confirmar descuenta existencias y al cancelar una tienda las
reintegra, en la misma transacción y con bloqueo de fila (DD-02); y registra el historial (DD-03).
"""
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models.catalogo import MODO_EXISTENCIAS, Producto
from app.models.pedido import (
    CANCELADO, CONFIRMADO, DESCUENTO, DESPACHADO, DOMICILIO, EFECTIVO, EN_PREPARACION, ENTREGADO, LISTO,
    MEDIOS_PAGO, MODALIDADES, RECHAZADO, RECOGIDA, REGISTRADO, REINTEGRO, TRANSFERENCIA,
    Carrito, Cliente, HistorialEstado, ItemPedido, MovimientoExistencias, NovedadEntrega, Pedido, utc_ahora,
)
from app.models.tienda import DOMICILIARIO as ROL_DOMICILIARIO
from app.models.tienda import RolTienda, Tienda, Usuario, ZonaEnvio
from app.schemas.pedido import CheckoutIn
from app.services import horario_service
from app.services.carrito_service import items_de, obtener_carrito, problema_item, vaciar
from app.services import alertas_service
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error, limpiar, registrar_cambio
from app.services.cliente_service import (
    TEXTO_AUTORIZACION, VERSION_AUTORIZACION, guardar_datos, obtener_cliente, registrar_autorizacion,
    tiene_autorizacion, validar_telefono,
)
from app.services.exploracion_service import obtener_tienda
from app.services.promociones_service import calcular_promocion

NOMBRE_MODALIDAD = {RECOGIDA: "Recogida en tienda", DOMICILIO: "Domicilio"}
NOMBRE_PAGO = {EFECTIVO: "Efectivo", TRANSFERENCIA: "Transferencia"}


def pesos(valor: int) -> str:
    return "$" + f"{int(valor):,}".replace(",", ".")


@dataclass
class Calculo:
    tienda: Tienda
    carrito: Carrito | None
    lineas: list[dict] = field(default_factory=list)
    subtotal: int = 0
    descuento: int = 0
    costo_domicilio: int = 0
    total: int = 0
    zona: ZonaEnvio | None = None
    problemas: list[dict] = field(default_factory=list)
    cambios: list[dict] = field(default_factory=list)
    datos: dict = field(default_factory=dict)

    def problema(self, code: str, message: str, status: int = 422):
        self.problemas.append({"code": code, "message": message, "status": status})

    def resumen(self, modalidad: str, medio_pago: str) -> dict:
        return {
            "items": self.lineas, "subtotal": self.subtotal, "descuento": self.descuento,
            "costo_domicilio": self.costo_domicilio, "total": self.total,
            "modalidad": modalidad, "medio_pago": medio_pago,
            "zona": {"id": self.zona.id, "nombre": self.zona.nombre, "tarifa": int(round(self.zona.tarifa))} if self.zona else None,
        }


def _calcular(db: Session, tienda_id: int, usuario_id: int, datos: CheckoutIn, carrito: Carrito | None) -> Calculo:
    tienda = obtener_tienda(db, tienda_id)
    calc = Calculo(tienda=tienda, carrito=carrito)

    # --- líneas, revalidando precio, promoción y disponibilidad actuales (DD-06)
    items = [(item, db.get(Producto, item.producto_id)) for item in items_de(db, carrito)]
    subtotal_pedido = sum(p.precio * item.cantidad for item, p in items)  # condición de valor mínimo (D-10a)
    for item, p in items:
        promo = calcular_promocion(db, p, item.cantidad, subtotal_pedido)
        linea = {
            "producto_id": p.id, "nombre": p.nombre, "unidad": p.unidad, "cantidad": item.cantidad,
            "precio_unitario": p.precio, "descuento": promo.descuento_unitario * item.cantidad,
            "promocion": promo.descripcion, "subtotal": p.precio * item.cantidad,
            "problema": problema_item(p, item.cantidad),
        }
        calc.lineas.append(linea)
        calc.subtotal += linea["subtotal"]
        calc.descuento += linea["descuento"]
        precio_actual = max(p.precio - promo.descuento_unitario, 0)
        if precio_actual != item.precio_referencia:
            calc.cambios.append({
                "producto_id": p.id, "tipo": "PRECIO", "antes": item.precio_referencia, "despues": precio_actual,
                "mensaje": f"El precio de «{p.nombre}» cambió de {pesos(item.precio_referencia)} a {pesos(precio_actual)}",
            })
        if linea["problema"]:
            calc.cambios.append({"producto_id": p.id, "tipo": "DISPONIBILIDAD", "antes": None, "despues": None,
                                 "mensaje": f"«{p.nombre}»: {linea['problema']}"})
            calc.problema("PRODUCTO_NO_DISPONIBLE", f"«{p.nombre}»: {linea['problema']}. Ajusta tu carrito.", 409)
    if not calc.lineas:
        calc.problema("CARRITO_VACIO", "Tu carrito está vacío", 409)

    # --- modalidad y zona (BR-004)
    modalidad, medio = (datos.modalidad or "").upper(), (datos.medio_pago or "").upper()
    if modalidad not in MODALIDADES:
        calc.problema("MODALIDAD_INVALIDA", "Elige recogida en tienda o domicilio")
    elif (modalidad == RECOGIDA and not tienda.recogida_tienda) or (modalidad == DOMICILIO and not tienda.domicilio):
        calc.problema("MODALIDAD_NO_DISPONIBLE", f"La tienda no ofrece {NOMBRE_MODALIDAD[modalidad].lower()}")
    if modalidad == DOMICILIO:
        if datos.zona_id is None:
            calc.problema("ZONA_REQUERIDA", "Elige la zona de entrega")
        else:
            zona = db.get(ZonaEnvio, datos.zona_id)
            if not zona or zona.tienda_id != tienda.id:
                calc.problema("ZONA_NO_ENCONTRADA", "La zona elegida no existe en esta tienda")
            else:
                calc.zona = zona
                calc.costo_domicilio = int(round(zona.tarifa))
    if medio not in MEDIOS_PAGO:
        calc.problema("MEDIO_PAGO_INVALIDO", "Elige efectivo o transferencia")
    calc.total = calc.subtotal - calc.descuento + calc.costo_domicilio

    # --- datos del cliente: lo enviado, o lo guardado (precarga, D-13 / AC-078)
    cliente = obtener_cliente(db, usuario_id)
    guardado = lambda campo: getattr(cliente, campo) if cliente and not cliente.anonimizado else None  # noqa: E731
    calc.datos = {
        "nombre": limpiar(datos.nombre) if datos.nombre is not None else guardado("nombre"),
        "telefono": limpiar(datos.telefono) if datos.telefono is not None else guardado("telefono"),
        "direccion": limpiar(datos.direccion) if datos.direccion is not None else guardado("direccion"),
    }
    faltan = [n for n, v in (("nombre", calc.datos["nombre"]), ("teléfono", calc.datos["telefono"])) if not v]
    if modalidad == DOMICILIO and not calc.datos["direccion"]:
        faltan.append("dirección")
    if faltan:
        calc.problema("DATOS_REQUERIDOS", "Completa tus datos: " + ", ".join(faltan))
    elif calc.datos["telefono"]:
        try:
            validar_telefono(calc.datos["telefono"])
        except Exception as e:  # noqa: BLE001
            calc.problema(e.detail["code"], e.detail["message"])

    # --- horario (AC-080) y pedido mínimo en domicilio (AC-081)
    atencion = horario_service.estado_atencion(db, tienda.id, horario_service.ahora_local())
    if not atencion.abierta:
        calc.problema("TIENDA_CERRADA", atencion.mensaje, 409)
    minimo = int(round(tienda.pedido_minimo or 0))
    if modalidad == DOMICILIO and calc.lineas and calc.subtotal < minimo:
        calc.problema(
            "PEDIDO_MINIMO",
            f"El pedido mínimo para domicilio es {pesos(minimo)}. Te faltan {pesos(minimo - calc.subtotal)}.",
        )
    return calc


def previsualizar(db: Session, tienda_id: int, usuario_id: int, datos: CheckoutIn) -> dict:
    """AC-041 / AC-042: resumen con subtotal, descuentos, domicilio y total, y lo que falta."""
    carrito, expirado = obtener_carrito(db, usuario_id, tienda_id)
    calc = _calcular(db, tienda_id, usuario_id, datos, carrito)
    cliente = obtener_cliente(db, usuario_id)
    requiere = not tiene_autorizacion(db, cliente)
    return {
        "resumen": calc.resumen((datos.modalidad or "").upper(), (datos.medio_pago or "").upper()),
        "problemas": [{"code": p["code"], "message": p["message"]} for p in calc.problemas],
        "cambios": calc.cambios,
        "puede_confirmar": not calc.problemas,
        "carrito_expirado": expirado,
        "requiere_autorizacion": requiere,
        "texto_autorizacion": TEXTO_AUTORIZACION if requiere else None,
        "version_autorizacion": VERSION_AUTORIZACION,
        "requiere_comprobante": (datos.medio_pago or "").upper() == TRANSFERENCIA,
        "datos_cliente": calc.datos,
    }


def _diferencias(calc: Calculo, esperado) -> list[dict]:
    """Compara lo que el cliente confirmó con el cálculo actual (AC-082)."""
    cambios = []
    vistos = {l.producto_id: l for l in esperado.items}
    actuales = {l["producto_id"]: l for l in calc.lineas}
    for pid, linea in actuales.items():
        antes = vistos.get(pid)
        if antes is None or antes.cantidad != linea["cantidad"]:
            cambios.append({"producto_id": pid, "tipo": "CARRITO", "antes": None, "despues": None,
                            "mensaje": f"El carrito cambió: revisa «{linea['nombre']}»"})
            continue
        if antes.precio_unitario != linea["precio_unitario"]:
            cambios.append({"producto_id": pid, "tipo": "PRECIO", "antes": antes.precio_unitario, "despues": linea["precio_unitario"],
                            "mensaje": f"El precio de «{linea['nombre']}» cambió de {pesos(antes.precio_unitario)} a {pesos(linea['precio_unitario'])}"})
        if antes.descuento != linea["descuento"]:
            cambios.append({"producto_id": pid, "tipo": "PROMOCION", "antes": antes.descuento, "despues": linea["descuento"],
                            "mensaje": f"La promoción de «{linea['nombre']}» cambió: descuento {pesos(antes.descuento)} → {pesos(linea['descuento'])}"})
    for pid in vistos.keys() - actuales.keys():
        cambios.append({"producto_id": pid, "tipo": "CARRITO", "antes": None, "despues": None,
                        "mensaje": "Un producto ya no está en tu carrito"})
    if esperado.costo_domicilio != calc.costo_domicilio:
        cambios.append({"producto_id": None, "tipo": "DOMICILIO", "antes": esperado.costo_domicilio, "despues": calc.costo_domicilio,
                        "mensaje": f"El costo de domicilio cambió de {pesos(esperado.costo_domicilio)} a {pesos(calc.costo_domicilio)}"})
    if not cambios and esperado.total != calc.total:
        cambios.append({"producto_id": None, "tipo": "TOTAL", "antes": esperado.total, "despues": calc.total,
                        "mensaje": f"El total cambió de {pesos(esperado.total)} a {pesos(calc.total)}"})
    return cambios


def _destinatarios_tienda(db: Session, tienda_id: int) -> list[str]:
    """Administradores y empleados con permiso de pedidos (D-24)."""
    filas = (
        db.query(Usuario.telegram_id).join(RolTienda, RolTienda.usuario_id == Usuario.id)
        .filter(RolTienda.tienda_id == tienda_id, RolTienda.activo == True)  # noqa: E712
        .filter((RolTienda.rol == "admin") | ((RolTienda.rol == "empleado") & (RolTienda.perm_pedidos == True)))  # noqa: E712
        .distinct().all()
    )
    return [t for (t,) in filas]


def registrar_pedido(db: Session, tienda_id: int, usuario: Usuario, datos: CheckoutIn) -> dict:
    """AC-083: registra el pedido y devuelve los datos para responder y notificar."""
    carrito, expirado = obtener_carrito(db, usuario.id, tienda_id)
    if expirado:
        raise error(409, "CARRITO_EXPIRADO", "Tu carrito se vació porque pasaron 24 horas sin actividad")
    calc = _calcular(db, tienda_id, usuario.id, datos, carrito)
    if calc.problemas:
        p = calc.problemas[0]
        exc = error(p["status"], p["code"], p["message"])
        exc.detail["problemas"] = [{"code": x["code"], "message": x["message"]} for x in calc.problemas]
        raise exc

    cliente = obtener_cliente(db, usuario.id)
    autorizado = tiene_autorizacion(db, cliente)
    if not autorizado and not datos.acepta_autorizacion:
        # AC-084: no se registra nada y el carrito queda intacto.
        raise error(422, "AUTORIZACION_REQUERIDA",
                    "Para registrar tu primer pedido debes aceptar la autorización de tratamiento de datos personales")

    if datos.esperado is None:
        raise error(422, "RESUMEN_REQUERIDO", "Revisa el resumen del pedido antes de confirmar")
    cambios = _diferencias(calc, datos.esperado)
    if cambios:
        exc = error(409, "PEDIDO_CAMBIOS", "Algunos datos de tu pedido cambiaron. Revísalos y confirma de nuevo.")
        exc.detail["cambios"] = cambios
        exc.detail["resumen"] = calc.resumen((datos.modalidad or "").upper(), (datos.medio_pago or "").upper())
        raise exc

    modalidad, medio = datos.modalidad.upper(), datos.medio_pago.upper()
    cliente = guardar_datos(
        db, usuario.id, nombre=calc.datos["nombre"], telefono=calc.datos["telefono"],
        direccion=calc.datos["direccion"] if modalidad == DOMICILIO else None,
        zona_id=calc.zona.id if calc.zona else None, commit=False,
    )
    if not autorizado:
        registrar_autorizacion(db, cliente)
    pedido = Pedido(
        tienda_id=tienda_id, cliente_id=cliente.id, estado=REGISTRADO, modalidad=modalidad,
        zona_id=calc.zona.id if calc.zona else None,
        direccion_entrega=calc.datos["direccion"] if modalidad == DOMICILIO else None,
        medio_pago=medio, observaciones=limpiar(datos.observaciones or "") or None,
        subtotal=calc.subtotal, descuento=calc.descuento, costo_domicilio=calc.costo_domicilio, total=calc.total,
        creado_en=utc_ahora(),
    )
    db.add(pedido)
    db.flush()
    for linea in calc.lineas:
        db.add(ItemPedido(
            pedido_id=pedido.id, producto_id=linea["producto_id"], nombre=linea["nombre"], unidad=linea["unidad"],
            precio_unitario=linea["precio_unitario"], cantidad=linea["cantidad"], descuento=linea["descuento"],
        ))
    db.add(HistorialEstado(pedido_id=pedido.id, estado_anterior=None, estado_nuevo=REGISTRADO,
                           usuario_id=usuario.id, fecha=pedido.creado_en))
    vaciar(db, carrito)
    db.commit()

    return {
        "pedido_id": pedido.id, "estado": REGISTRADO, "tienda_id": tienda_id, "tienda": calc.tienda.nombre,
        "creado_en": pedido.creado_en.isoformat() + "Z", "modalidad": modalidad, "medio_pago": medio,
        "subtotal": calc.subtotal, "descuento": calc.descuento, "costo_domicilio": calc.costo_domicilio,
        "total": calc.total, "requiere_comprobante": medio == TRANSFERENCIA,
        "items": [{k: l[k] for k in ("nombre", "unidad", "cantidad", "precio_unitario", "subtotal")} for l in calc.lineas],
        "cliente": {"nombre": cliente.nombre, "telefono": cliente.telefono, "telegram_id": usuario.telegram_id},
        "direccion_entrega": pedido.direccion_entrega, "zona": calc.zona.nombre if calc.zona else None,
        "observaciones": pedido.observaciones,
        "destinatarios_tienda": _destinatarios_tienda(db, tienda_id),
    }


# ------------------------------------------------------------------ comprobante de transferencia (DD-04)

def pedido_pendiente_de_comprobante(db: Session, telegram_id) -> Pedido | None:
    usuario = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    cliente = obtener_cliente(db, usuario.id) if usuario else None
    if not cliente:
        return None
    return (
        db.query(Pedido).filter(
            Pedido.cliente_id == cliente.id, Pedido.medio_pago == TRANSFERENCIA,
            Pedido.comprobante_file_id.is_(None), Pedido.estado == REGISTRADO,
        ).order_by(Pedido.creado_en.desc(), Pedido.id.desc()).first()
    )


def adjuntar_comprobante(db: Session, telegram_id, file_id: str) -> dict:
    """Guarda el file_id del comprobante en el pedido Registrado más reciente que lo espera."""
    pedido = pedido_pendiente_de_comprobante(db, telegram_id)
    if pedido is None:
        raise error(404, "SIN_PEDIDO_PENDIENTE", "No tienes pedidos por transferencia esperando comprobante")
    pedido.comprobante_file_id = file_id
    db.commit()
    tienda = db.get(Tienda, pedido.tienda_id)
    cliente = obtener_cliente(db, db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first().id)
    return {
        "pedido_id": pedido.id, "tienda": tienda.nombre, "total": pedido.total,
        "cliente": cliente.nombre, "destinatarios_tienda": _destinatarios_tienda(db, pedido.tienda_id),
    }


# ================================================================== ciclo de vida (DD-01)

TIENDA, CLIENTE, DOMICILIARIO = "TIENDA", "CLIENTE", "DOMICILIARIO"

NOMBRE_ESTADO = {
    REGISTRADO: "Registrado", CONFIRMADO: "Confirmado", EN_PREPARACION: "En preparación", LISTO: "Listo",
    DESPACHADO: "Despachado", ENTREGADO: "Entregado", CANCELADO: "Cancelado", RECHAZADO: "Rechazado",
}
ESTADOS_ACTIVOS = (REGISTRADO, CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO)
ESTADOS_FINALES = (ENTREGADO, CANCELADO, RECHAZADO)


@dataclass(frozen=True)
class Transicion:
    origen: str
    destino: str
    actores: tuple[str, ...]
    requiere_motivo: bool = False
    modalidad: str | None = None  # None = cualquier modalidad


# Sección 10b de la SPEC. Cualquier otra transición se rechaza (AC-089).
# TIENDA = Administrador o Empleado con permiso de pedidos. Despachar y entregar a domicilio los hace
# el domiciliario asignado, o la tienda si la asignación no está habilitada (D-22, ver ``entrega_por_tienda``).
TRANSICIONES: tuple[Transicion, ...] = (
    Transicion(REGISTRADO, CONFIRMADO, (TIENDA,)),
    Transicion(REGISTRADO, RECHAZADO, (TIENDA,), requiere_motivo=True),
    Transicion(REGISTRADO, CANCELADO, (CLIENTE,)),
    Transicion(CONFIRMADO, EN_PREPARACION, (TIENDA,)),
    Transicion(EN_PREPARACION, LISTO, (TIENDA,)),
    Transicion(LISTO, ENTREGADO, (TIENDA,), modalidad=RECOGIDA),
    Transicion(LISTO, DESPACHADO, (DOMICILIARIO, TIENDA), modalidad=DOMICILIO),
    Transicion(DESPACHADO, ENTREGADO, (DOMICILIARIO, TIENDA)),
    Transicion(CONFIRMADO, CANCELADO, (TIENDA,), requiere_motivo=True),
    Transicion(EN_PREPARACION, CANCELADO, (TIENDA,), requiere_motivo=True),
    Transicion(LISTO, CANCELADO, (TIENDA,), requiere_motivo=True),
)


def buscar_transicion(estado: str, destino: str, actor: str, modalidad: str) -> Transicion | None:
    return next((t for t in TRANSICIONES if t.origen == estado and t.destino == destino and actor in t.actores
                 and t.modalidad in (None, modalidad)), None)


# Transiciones de la entrega a domicilio: con asignación habilitada son del domiciliario (D-22).
TRANSICIONES_ENTREGA = {(LISTO, DESPACHADO), (DESPACHADO, ENTREGADO)}


def domiciliario_activo(db: Session, tienda_id: int, usuario_id: int | None) -> bool:
    return usuario_id is not None and db.query(RolTienda).filter(
        RolTienda.usuario_id == usuario_id, RolTienda.tienda_id == tienda_id, RolTienda.rol == ROL_DOMICILIARIO,
        RolTienda.activo == True).first() is not None  # noqa: E712


def entrega_por_tienda(db: Session, pedido: Pedido) -> bool:
    """AC-052: sin asignación habilitada, la tienda marca Despachado y Entregado. Con asignación, solo si
    el domiciliario asignado fue desactivado (D-04), para que el pedido no quede atascado."""
    tienda = db.get(Tienda, pedido.tienda_id)
    if not tienda.asignacion_domiciliario:
        return True
    return pedido.domiciliario_id is not None and not domiciliario_activo(db, pedido.tienda_id, pedido.domiciliario_id)


def transiciones_disponibles(pedido: Pedido, actor: str, entrega_tienda: bool = True) -> list[str]:
    """Destinos válidos desde el estado actual para ese actor (en el orden de la tabla)."""
    return [t.destino for t in TRANSICIONES if t.origen == pedido.estado and actor in t.actores
            and t.modalidad in (None, pedido.modalidad)
            and not (actor == TIENDA and (t.origen, t.destino) in TRANSICIONES_ENTREGA and not entrega_tienda)]


def _error_asignacion(pedido: Pedido):
    if pedido.domiciliario_id is None:
        return error(409, "ASIGNACION_HABILITADA",
                     f"La tienda tiene habilitada la asignación de domiciliarios: asigna un domiciliario al pedido "
                     f"#{pedido.id}; él marcará Despachado y Entregado.")
    return error(409, "ASIGNACION_HABILITADA",
                 f"El pedido #{pedido.id} tiene un domiciliario asignado: él marca Despachado y Entregado.")


def fecha_local(dt) -> str:
    """UTC guardado → hora de Colombia legible."""
    return (dt + timedelta(hours=-5)).strftime("%d/%m/%Y %I:%M %p").replace("AM", "a. m.").replace("PM", "p. m.")


def _obtener_pedido(db: Session, pedido_id: int) -> Pedido:
    pedido = db.get(Pedido, pedido_id)
    if not pedido:
        raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe")
    return pedido


def _verificar_actor(db: Session, pedido: Pedido, actor: str, usuario_id: int, tienda_id: int | None) -> None:
    """Solo la tienda del pedido (Administrador o Empleado con perm_pedidos) o el cliente dueño."""
    if actor == TIENDA:
        if tienda_id is not None and tienda_id != pedido.tienda_id:
            raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe en esta tienda")
        verificar_acceso(db, usuario_id, pedido.tienda_id, "pedidos")
    elif actor == CLIENTE:
        cliente = db.get(Cliente, pedido.cliente_id)
        if cliente is None or cliente.usuario_id != usuario_id:
            raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe")
    elif actor == DOMICILIARIO:
        # D-23 / AC-094: solo su pedido asignado y mientras siga activo como domiciliario de esa tienda.
        if pedido.domiciliario_id != usuario_id or not domiciliario_activo(db, pedido.tienda_id, usuario_id):
            raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe o no está asignado a ti")
    else:
        raise error(403, "ACCESS_DENIED", "No tiene permisos")


def _error_transicion(pedido: Pedido, destino: str, actor: str):
    actual = NOMBRE_ESTADO[pedido.estado]
    if destino == CANCELADO and actor == CLIENTE:
        # AC-085 / D-19
        return error(409, "CANCELACION_NO_PERMITIDA",
                     f"No puedes cancelar el pedido #{pedido.id}: su estado actual es {actual}. Solo se puede "
                     "cancelar mientras está Registrado; si necesitas algo, comunícate con la tienda.")
    if destino == CANCELADO and pedido.estado in (DESPACHADO, ENTREGADO):
        # AC-091 / D-19
        return error(409, "CANCELACION_NO_PERMITIDA", f"No se puede cancelar el pedido #{pedido.id}: está {actual}.")
    validas = transiciones_disponibles(pedido, actor)
    texto = ", ".join(NOMBRE_ESTADO[d] for d in validas) or (
        "ninguno (estado final)" if pedido.estado in ESTADOS_FINALES else "ninguno por ahora")
    exc = error(409, "TRANSICION_INVALIDA",
                f"No se puede pasar el pedido #{pedido.id} de {actual} a {NOMBRE_ESTADO.get(destino, destino)}. "
                f"Desde {actual} puede pasar a: {texto}.")
    exc.detail["transiciones_validas"] = validas  # AC-089
    return exc


def _bloquear(db: Session, modelo, id_):
    """SELECT ... FOR UPDATE en PostgreSQL (DD-02); SQLite ya serializa las escrituras."""
    return db.query(modelo).filter(modelo.id == id_).with_for_update().populate_existing().one()


def _descontar_existencias(db: Session, pedido: Pedido, usuario_id: int) -> None:
    """AC-086 / D-08: al confirmar se descuentan las existencias de productos en modo EXISTENCIAS."""
    cantidades: dict[int, int] = {}
    for item in db.query(ItemPedido).filter(ItemPedido.pedido_id == pedido.id).all():
        cantidades[item.producto_id] = cantidades.get(item.producto_id, 0) + item.cantidad
    for producto_id, cantidad in sorted(cantidades.items()):  # orden fijo de bloqueo: evita interbloqueos
        p = _bloquear(db, Producto, producto_id)
        if p.modo_inventario != MODO_EXISTENCIAS:
            continue
        if (p.existencias or 0) < cantidad:
            nombre, quedan, unidad = p.nombre, p.existencias or 0, p.unidad
            db.rollback()
            alertas_service.descartar(db)
            raise error(409, "EXISTENCIAS_INSUFICIENTES",
                        f"No hay existencias suficientes de «{nombre}»: el pedido tiene {cantidad} {unidad} y quedan "
                        f"{quedan}. Actualiza el inventario o rechaza el pedido indicando el motivo.")
        antes = p.existencias
        p.existencias = antes - cantidad
        p.disponible = p.existencias > 0
        registrar_cambio(db, p.id, usuario_id, "existencias", antes, p.existencias)
        alertas_service.evaluar(db, p)  # AC-028: la venta confirmada puede dejarlo bajo o agotado
        db.add(MovimientoExistencias(pedido_id=pedido.id, producto_id=p.id, tipo=DESCUENTO, cantidad=cantidad,
                                     usuario_id=usuario_id))


def _reintegrar_existencias(db: Session, pedido: Pedido, usuario_id: int) -> None:
    """AC-090 / D-08: devuelve exactamente lo descontado por este pedido."""
    pendientes: dict[int, int] = {}
    for m in db.query(MovimientoExistencias).filter(MovimientoExistencias.pedido_id == pedido.id).all():
        pendientes[m.producto_id] = pendientes.get(m.producto_id, 0) + (m.cantidad if m.tipo == DESCUENTO else -m.cantidad)
    for producto_id, cantidad in sorted(pendientes.items()):
        if cantidad <= 0:
            continue
        p = _bloquear(db, Producto, producto_id)
        if p.modo_inventario == MODO_EXISTENCIAS:
            antes = p.existencias or 0
            p.existencias = antes + cantidad
            p.disponible = True
            registrar_cambio(db, p.id, usuario_id, "existencias", antes, p.existencias)
            alertas_service.evaluar(db, p)  # el reintegro puede devolverlo a normal (se rearma la alerta)
        db.add(MovimientoExistencias(pedido_id=pedido.id, producto_id=p.id, tipo=REINTEGRO, cantidad=cantidad,
                                     usuario_id=usuario_id))


def validar_transicion(db: Session, pedido_id: int, destino: str, actor: str) -> Pedido:
    """Falla con el mismo mensaje de ``cambiar_estado`` si la transición no aplica (para avisar antes)."""
    pedido = _obtener_pedido(db, pedido_id)
    if buscar_transicion(pedido.estado, destino, actor, pedido.modalidad) is None:
        raise _error_transicion(pedido, destino, actor)
    if actor == TIENDA and (pedido.estado, destino) in TRANSICIONES_ENTREGA and not entrega_por_tienda(db, pedido):
        raise _error_asignacion(pedido)
    return pedido


def cambiar_estado(
    db: Session, pedido_id: int, destino: str, actor: str, usuario_id: int,
    motivo: str | None = None, tienda_id: int | None = None,
) -> dict:
    """Única puerta para mover un pedido por la máquina de estados (DD-01)."""
    pedido = _obtener_pedido(db, pedido_id)
    _verificar_actor(db, pedido, actor, usuario_id, tienda_id)  # puede hacer commit (evento de seguridad)
    pedido = _bloquear(db, Pedido, pedido_id)                   # estado fresco y fila bloqueada
    transicion = buscar_transicion(pedido.estado, destino, actor, pedido.modalidad)
    if transicion is None:
        raise _error_transicion(pedido, destino, actor)
    if actor == TIENDA and (pedido.estado, destino) in TRANSICIONES_ENTREGA and not entrega_por_tienda(db, pedido):
        raise _error_asignacion(pedido)
    motivo = limpiar(motivo or "") or None
    if transicion.requiere_motivo and not motivo:
        accion = "del rechazo" if destino == RECHAZADO else "de la cancelación"
        raise error(422, "MOTIVO_REQUERIDO", f"Escribe el motivo {accion}")

    anterior = pedido.estado
    if destino == CONFIRMADO:
        if pedido.medio_pago == TRANSFERENCIA and not pedido.comprobante_file_id:
            raise error(409, "COMPROBANTE_REQUERIDO",
                        f"El pedido #{pedido.id} es por transferencia y el cliente aún no envía el comprobante: no se "
                        "puede confirmar sin validarlo. Si no llega o no es válido, rechaza el pedido indicando el motivo.")
        _descontar_existencias(db, pedido, usuario_id)
    if destino == CANCELADO and anterior in (CONFIRMADO, EN_PREPARACION, LISTO):
        _reintegrar_existencias(db, pedido, usuario_id)

    pedido.estado = destino
    if motivo:
        pedido.motivo = motivo
    db.add(HistorialEstado(pedido_id=pedido.id, estado_anterior=anterior, estado_nuevo=destino,
                           usuario_id=usuario_id, motivo=motivo, fecha=utc_ahora()))
    db.commit()

    tienda = db.get(Tienda, pedido.tienda_id)
    cliente = db.get(Cliente, pedido.cliente_id)
    usuario_cliente = db.get(Usuario, cliente.usuario_id)
    return {
        "pedido_id": pedido.id, "tienda_id": pedido.tienda_id, "tienda": tienda.nombre,
        "estado_anterior": anterior, "estado": destino, "motivo": motivo, "actor": actor,
        "modalidad": pedido.modalidad, "medio_pago": pedido.medio_pago, "total": pedido.total,
        "cliente_nombre": cliente.nombre, "cliente_telegram_id": usuario_cliente.telegram_id,
        "domiciliario": _nombre_usuario(db, pedido.domiciliario_id),
        "destinatarios_tienda": _destinatarios_tienda(db, pedido.tienda_id),
    }


# ------------------------------------------------------------------ consultas

def detalle(db: Session, pedido: Pedido) -> dict:
    tienda = db.get(Tienda, pedido.tienda_id)
    cliente = db.get(Cliente, pedido.cliente_id)
    zona = db.get(ZonaEnvio, pedido.zona_id) if pedido.zona_id else None
    items = db.query(ItemPedido).filter(ItemPedido.pedido_id == pedido.id).order_by(ItemPedido.id).all()
    historial = (db.query(HistorialEstado).filter(HistorialEstado.pedido_id == pedido.id)
                 .order_by(HistorialEstado.fecha, HistorialEstado.id).all())
    return {
        "id": pedido.id, "tienda_id": pedido.tienda_id, "tienda": tienda.nombre,
        "estado": pedido.estado, "estado_nombre": NOMBRE_ESTADO[pedido.estado],
        "modalidad": pedido.modalidad, "medio_pago": pedido.medio_pago,
        "comprobante_file_id": pedido.comprobante_file_id,
        "subtotal": pedido.subtotal, "descuento": pedido.descuento, "costo_domicilio": pedido.costo_domicilio,
        "total": pedido.total, "creado_en": fecha_local(pedido.creado_en),
        "direccion": pedido.direccion_entrega, "zona": zona.nombre if zona else None,
        "observaciones": pedido.observaciones, "motivo": pedido.motivo,
        "cliente": {"nombre": cliente.nombre, "telefono": cliente.telefono},
        "domiciliario": _nombre_usuario(db, pedido.domiciliario_id),
        "items": [{"nombre": i.nombre, "unidad": i.unidad, "cantidad": i.cantidad,
                   "precio_unitario": i.precio_unitario, "subtotal": i.precio_unitario * i.cantidad} for i in items],
        "historial": [{"estado": NOMBRE_ESTADO[h.estado_nuevo], "fecha": fecha_local(h.fecha), "motivo": h.motivo,
                       "responsable": _responsable(db, h.usuario_id, pedido)} for h in historial],
    }


def _cliente_de(db: Session, telegram_id) -> Cliente | None:
    usuario = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    return obtener_cliente(db, usuario.id) if usuario else None


def pedidos_de_cliente(db: Session, telegram_id, limite: int = 15) -> list[dict]:
    """AC-043: pedidos del cliente (todas las tiendas), del más reciente al más antiguo."""
    cliente = _cliente_de(db, telegram_id)
    if cliente is None:
        return []
    pedidos = (db.query(Pedido).filter(Pedido.cliente_id == cliente.id)
               .order_by(Pedido.creado_en.desc(), Pedido.id.desc()).limit(limite).all())
    return [{"id": p.id, "tienda": db.get(Tienda, p.tienda_id).nombre, "estado": p.estado,
             "estado_nombre": NOMBRE_ESTADO[p.estado], "total": p.total, "creado_en": fecha_local(p.creado_en)}
            for p in pedidos]


def detalle_para_cliente(db: Session, telegram_id, pedido_id: int) -> dict:
    cliente = _cliente_de(db, telegram_id)
    pedido = db.get(Pedido, pedido_id)
    if cliente is None or pedido is None or pedido.cliente_id != cliente.id:
        raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe")
    datos = detalle(db, pedido)
    datos["puede_cancelar"] = CANCELADO in transiciones_disponibles(pedido, CLIENTE)
    return datos


def pedidos_de_tienda(db: Session, tienda_id: int, usuario_id: int, estados=ESTADOS_ACTIVOS) -> list[dict]:
    """HU-21: pedidos de la tienda (por defecto los activos), los más antiguos primero."""
    verificar_acceso(db, usuario_id, tienda_id, "pedidos")
    pedidos = (db.query(Pedido).filter(Pedido.tienda_id == tienda_id, Pedido.estado.in_(estados))
               .order_by(Pedido.creado_en, Pedido.id).all())
    resultado = []
    for p in pedidos:
        cliente = db.get(Cliente, p.cliente_id)
        resultado.append({"id": p.id, "estado": p.estado, "estado_nombre": NOMBRE_ESTADO[p.estado],
                          "cliente": cliente.nombre, "total": p.total, "modalidad": p.modalidad,
                          "medio_pago": p.medio_pago, "comprobante": bool(p.comprobante_file_id)})
    return resultado


def detalle_para_tienda(db: Session, tienda_id: int, usuario_id: int, pedido_id: int) -> dict:
    pedido = _obtener_pedido(db, pedido_id)
    _verificar_actor(db, pedido, TIENDA, usuario_id, tienda_id)
    datos = detalle(db, pedido)
    datos["transiciones"] = transiciones_disponibles(pedido, TIENDA, entrega_por_tienda(db, pedido))
    tienda = db.get(Tienda, pedido.tienda_id)
    datos["asignacion_habilitada"] = bool(tienda.asignacion_domiciliario)
    datos["puede_asignar"] = (bool(tienda.asignacion_domiciliario) and pedido.modalidad == DOMICILIO
                              and pedido.estado == LISTO)
    return datos



def _responsable(db: Session, usuario_id: int, pedido: Pedido) -> str:
    """D-26 / AC-063: nombre y rol de quien hizo la transición."""
    cliente = db.get(Cliente, pedido.cliente_id)
    if cliente and cliente.usuario_id == usuario_id:
        return f"{cliente.nombre} (Cliente)"
    roles = {r for (r,) in db.query(RolTienda.rol).filter(RolTienda.usuario_id == usuario_id,
                                                           RolTienda.tienda_id == pedido.tienda_id).all()}
    rol = next((n for r, n in (("admin", "Administrador"), ("empleado", "Empleado"), (ROL_DOMICILIARIO, "Domiciliario"))
                if r in roles), "Usuario")
    return f"{_nombre_usuario(db, usuario_id)} ({rol})"


def _nombre_usuario(db: Session, usuario_id: int | None) -> str | None:
    u = db.get(Usuario, usuario_id) if usuario_id else None
    return u.nombre if u else None


# ================================================================== domicilios (HU-25, HU-26)

ESTADOS_ENTREGA_ACTIVA = (LISTO, DESPACHADO)


def domiciliarios_disponibles(db: Session, tienda_id: int, usuario_id: int) -> list[dict]:
    """AC-093: solo domiciliarios activos de la tienda."""
    verificar_acceso(db, usuario_id, tienda_id, "pedidos")
    filas = (db.query(Usuario).join(RolTienda, RolTienda.usuario_id == Usuario.id)
             .filter(RolTienda.tienda_id == tienda_id, RolTienda.rol == ROL_DOMICILIARIO, RolTienda.activo == True)  # noqa: E712
             .order_by(Usuario.nombre).all())
    return [{"usuario_id": u.id, "nombre": u.nombre} for u in filas]


def asignar_domiciliario(db: Session, tienda_id: int, usuario_id: int, pedido_id: int, domiciliario_id: int) -> dict:
    """AC-051: registra el domiciliario sin cambiar el estado; devuelve los datos para notificarlo (AC-058)."""
    pedido = _obtener_pedido(db, pedido_id)
    _verificar_actor(db, pedido, TIENDA, usuario_id, tienda_id)
    pedido = _bloquear(db, Pedido, pedido_id)
    tienda = db.get(Tienda, pedido.tienda_id)
    if not tienda.asignacion_domiciliario:
        raise error(409, "ASIGNACION_DESHABILITADA",
                    "La asignación de domiciliarios no está habilitada: marca tú Despachado y Entregado (Modalidades).")
    if pedido.modalidad != DOMICILIO:
        raise error(409, "NO_ES_DOMICILIO", "Solo los pedidos a domicilio llevan domiciliario")
    if pedido.estado != LISTO:
        raise error(409, "ESTADO_NO_PERMITE_ASIGNAR",
                    f"Solo se asigna domiciliario a pedidos Listo; el pedido #{pedido.id} está {NOMBRE_ESTADO[pedido.estado]}.")
    if not domiciliario_activo(db, tienda_id, domiciliario_id):
        raise error(404, "DOMICILIARIO_NO_DISPONIBLE", "Ese domiciliario no está activo en esta tienda")
    anterior = pedido.domiciliario_id
    pedido.domiciliario_id = domiciliario_id  # el estado no cambia: asignar no es un estado (BR-021)
    db.commit()
    domiciliario = db.get(Usuario, domiciliario_id)
    datos = detalle(db, pedido)
    return {**datos, "domiciliario_telegram_id": domiciliario.telegram_id, "domiciliario_nombre": domiciliario.nombre,
            "reasignado_desde": _nombre_usuario(db, anterior) if anterior and anterior != domiciliario_id else None,
            "anterior_telegram_id": db.get(Usuario, anterior).telegram_id if anterior and anterior != domiciliario_id else None}


def _usuario_por_telegram(db: Session, telegram_id) -> Usuario | None:
    return db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()


def entregas_de_domiciliario(db: Session, telegram_id) -> list[dict]:
    """AC-053 / AC-094: solo sus pedidos asignados con entrega activa, en tiendas donde sigue activo."""
    usuario = _usuario_por_telegram(db, telegram_id)
    if usuario is None:
        return []
    pedidos = (db.query(Pedido).filter(Pedido.domiciliario_id == usuario.id, Pedido.estado.in_(ESTADOS_ENTREGA_ACTIVA))
               .order_by(Pedido.creado_en, Pedido.id).all())
    resultado = []
    for p in pedidos:
        if not domiciliario_activo(db, p.tienda_id, usuario.id):
            continue
        cliente = db.get(Cliente, p.cliente_id)
        resultado.append({"id": p.id, "tienda": db.get(Tienda, p.tienda_id).nombre, "estado": p.estado,
                          "estado_nombre": NOMBRE_ESTADO[p.estado], "direccion": p.direccion_entrega,
                          "cliente": cliente.nombre, "telefono": cliente.telefono, "total": p.total})
    return resultado


def detalle_entrega(db: Session, telegram_id, pedido_id: int) -> dict:
    """AC-094: un pedido no asignado o ya finalizado no existe para el domiciliario (ni sus datos)."""
    usuario = _usuario_por_telegram(db, telegram_id)
    pedido = db.get(Pedido, pedido_id)
    if (usuario is None or pedido is None or pedido.domiciliario_id != usuario.id
            or pedido.estado not in ESTADOS_ENTREGA_ACTIVA or not domiciliario_activo(db, pedido.tienda_id, usuario.id)):
        raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe o no está asignado a ti")
    datos = detalle(db, pedido)
    datos["transiciones"] = transiciones_disponibles(pedido, DOMICILIARIO)
    return datos


def reportar_novedad(db: Session, telegram_id, pedido_id: int, descripcion: str) -> dict:
    """AC-055: guarda la novedad y devuelve a quién avisar en la tienda."""
    datos = detalle_entrega(db, telegram_id, pedido_id)
    texto = limpiar(descripcion or "")
    if not texto:
        raise error(422, "NOVEDAD_VACIA", "Describe la novedad (ej: el cliente no contesta)")
    usuario = _usuario_por_telegram(db, telegram_id)
    db.add(NovedadEntrega(pedido_id=pedido_id, domiciliario_id=usuario.id, descripcion=texto[:500], fecha=utc_ahora()))
    db.commit()
    return {"pedido_id": pedido_id, "tienda": datos["tienda"], "domiciliario": usuario.nombre, "descripcion": texto[:500],
            "cliente": datos["cliente"]["nombre"], "direccion": datos["direccion"],
            "destinatarios_tienda": _destinatarios_tienda(db, datos["tienda_id"])}
