"""Confirmación de pedido (RF-019, FL-11).

``previsualizar`` arma el resumen (AC-042) y lista lo que impide confirmar: horario (AC-080),
pedido mínimo en domicilio (AC-081), disponibilidad, modalidad, zona y datos del cliente
(AC-078). También informa cambios de precio frente a lo que el cliente vio al agregar (D-20).

``registrar_pedido`` revalida todo (DD-06) y compara con el resumen que el cliente confirmó:
si algo cambió devuelve 409 PEDIDO_CAMBIOS con las diferencias y no registra (AC-082). Si todo
coincide, en UNA transacción guarda datos del cliente y autorización (D-13, D-28), crea el pedido
en estado Registrado con copia de nombre y precio, inserta el historial (DD-03) y vacía el carrito.
Las notificaciones se envían después, fuera de la transacción (DD-08).
"""
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models.catalogo import Producto
from app.models.pedido import (
    DOMICILIO, EFECTIVO, MEDIOS_PAGO, MODALIDADES, RECOGIDA, REGISTRADO, TRANSFERENCIA,
    Carrito, HistorialEstado, ItemPedido, Pedido, utc_ahora,
)
from app.models.tienda import RolTienda, Tienda, Usuario, ZonaEnvio
from app.schemas.pedido import CheckoutIn
from app.services import horario_service
from app.services.carrito_service import items_de, obtener_carrito, problema_item, vaciar
from app.services.catalogo_service import error, limpiar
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
    for item in items_de(db, carrito):
        p = db.get(Producto, item.producto_id)
        promo = calcular_promocion(db, p, item.cantidad)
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
    guardado = lambda campo: getattr(cliente, campo) if cliente else None  # noqa: E731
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
