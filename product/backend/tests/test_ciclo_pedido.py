"""Lote 4: máquina de estados (DD-01, sección 10b) y HU-20 a HU-23, HU-27, HU-28."""
import itertools

import pytest
from fastapi import HTTPException

from app.models.catalogo import Producto, ProductoCambio
from app.models.pedido import (
    CANCELADO, CONFIRMADO, DESCUENTO, DESPACHADO, DOMICILIO, EFECTIVO, EN_PREPARACION, ENTREGADO,
    ESTADOS_PEDIDO, LISTO, RECHAZADO, RECOGIDA, REGISTRADO, REINTEGRO, TRANSFERENCIA,
    Cliente, HistorialEstado, ItemPedido, MovimientoExistencias, Pedido, utc_ahora,
)
from app.models.tienda import RolTienda, Tienda, Usuario
from app.services import pedido_service
from app.services.notificaciones_service import texto_cambio_cliente
from app.services.pedido_service import CLIENTE, DOMICILIARIO, TIENDA, TRANSICIONES, cambiar_estado

ADMIN = 1          # usuario interno del administrador (Telegram 123)
CLIENTE_TG = "900"


def crear_pedido(db, estado=REGISTRADO, modalidad=RECOGIDA, medio=EFECTIVO, comprobante=None,
                 items=((1, 4), (2, 2)), cliente_tg=CLIENTE_TG) -> int:
    """Pedido de la tienda 7 creado directamente (Arroz=1 EXISTENCIAS 10 u., Pan=2 SIMPLE)."""
    usuario = db.query(Usuario).filter_by(telegram_id=cliente_tg).first()
    if usuario is None:
        usuario = Usuario(telegram_id=cliente_tg, nombre="Ana")
        db.add(usuario)
        db.flush()
    cliente = db.query(Cliente).filter_by(usuario_id=usuario.id).first()
    if cliente is None:
        cliente = Cliente(usuario_id=usuario.id, nombre="Ana Pérez", telefono="3001234567")
        db.add(cliente)
        db.flush()
    productos = {pid: db.get(Producto, pid) for pid, _ in items}
    subtotal = sum(productos[pid].precio * c for pid, c in items)
    domicilio = 5000 if modalidad == DOMICILIO else 0
    pedido = Pedido(tienda_id=7, cliente_id=cliente.id, estado=estado, modalidad=modalidad, medio_pago=medio,
                    zona_id=1 if modalidad == DOMICILIO else None,
                    direccion_entrega="Calle 1" if modalidad == DOMICILIO else None,
                    comprobante_file_id=comprobante, subtotal=subtotal, descuento=0, costo_domicilio=domicilio,
                    total=subtotal + domicilio, creado_en=utc_ahora())
    db.add(pedido)
    db.flush()
    for pid, c in items:
        p = productos[pid]
        db.add(ItemPedido(pedido_id=pedido.id, producto_id=pid, nombre=p.nombre, unidad=p.unidad,
                          precio_unitario=p.precio, cantidad=c))
    db.add(HistorialEstado(pedido_id=pedido.id, estado_anterior=None, estado_nuevo=REGISTRADO, usuario_id=usuario.id))
    db.commit()
    return pedido.id


def usuario_cliente(db, tg=CLIENTE_TG) -> int:
    return db.query(Usuario).filter_by(telegram_id=tg).one().id


def _estado(db, pid):
    db.expire_all()
    return db.get(Pedido, pid).estado


def _existencias(db, producto_id=1):
    db.expire_all()
    return db.get(Producto, producto_id).existencias


def _actor_valido(t):
    return TIENDA if TIENDA in t.actores else t.actores[0]


# ================================================================ máquina de estados: tabla completa

VALIDAS = [(t.origen, t.destino, _actor_valido(t), t.modalidad or RECOGIDA) for t in TRANSICIONES]


def test_tabla_es_exactamente_la_seccion_10b():
    pares = {(t.origen, t.destino) for t in TRANSICIONES}
    assert pares == {
        (REGISTRADO, CONFIRMADO), (REGISTRADO, RECHAZADO), (REGISTRADO, CANCELADO),
        (CONFIRMADO, EN_PREPARACION), (EN_PREPARACION, LISTO), (LISTO, ENTREGADO), (LISTO, DESPACHADO),
        (DESPACHADO, ENTREGADO), (CONFIRMADO, CANCELADO), (EN_PREPARACION, CANCELADO), (LISTO, CANCELADO),
    }
    assert all(t.requiere_motivo for t in TRANSICIONES if t.destino == RECHAZADO or (t.destino == CANCELADO and TIENDA in t.actores))


@pytest.mark.parametrize("origen,destino,actor,modalidad", VALIDAS)
def test_cada_transicion_valida_registra_historial(tienda_cliente, origen, destino, actor, modalidad):
    db = tienda_cliente
    pid = crear_pedido(db, estado=origen, modalidad=modalidad)
    usuario = usuario_cliente(db) if actor == CLIENTE else ADMIN
    if actor == DOMICILIARIO:
        db.get(Pedido, pid).domiciliario_id = usuario
        db.commit()
    motivo = "Motivo de prueba" if destino in (RECHAZADO, CANCELADO) and actor == TIENDA else None
    info = cambiar_estado(db, pid, destino, actor, usuario, motivo=motivo)
    assert (info["estado_anterior"], info["estado"]) == (origen, destino)
    assert _estado(db, pid) == destino
    h = db.query(HistorialEstado).filter_by(pedido_id=pid).order_by(HistorialEstado.id.desc()).first()
    assert (h.estado_anterior, h.estado_nuevo, h.usuario_id, h.motivo) == (origen, destino, usuario, motivo)
    assert h.fecha is not None  # DD-03: usuario, fecha y motivo


INVALIDAS = [
    (o, d) for o, d in itertools.product(ESTADOS_PEDIDO, ESTADOS_PEDIDO)
    if not any(t.origen == o and t.destino == d and TIENDA in t.actores for t in TRANSICIONES)
]


@pytest.mark.parametrize("origen,destino", INVALIDAS)
def test_cada_transicion_invalida_se_rechaza(tienda_cliente, origen, destino):
    """AC-089: cualquier transición fuera de la tabla se rechaza sin cambiar nada."""
    db = tienda_cliente
    pid = crear_pedido(db, estado=origen)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, destino, TIENDA, ADMIN, motivo="x")
    assert e.value.status_code == 409
    assert e.value.detail["code"] in ("TRANSICION_INVALIDA", "CANCELACION_NO_PERMITIDA")
    assert _estado(db, pid) == origen
    assert db.query(HistorialEstado).filter_by(pedido_id=pid).count() == 1


def test_ac_089_indica_las_transiciones_validas(tienda_cliente):
    pid = crear_pedido(tienda_cliente, estado=CONFIRMADO)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(tienda_cliente, pid, LISTO, TIENDA, ADMIN)
    assert e.value.detail["code"] == "TRANSICION_INVALIDA"
    assert "de Confirmado a Listo" in e.value.detail["message"]
    assert "Desde Confirmado puede pasar a: En preparación, Cancelado" in e.value.detail["message"]
    assert e.value.detail["transiciones_validas"] == [EN_PREPARACION, CANCELADO]


def test_estado_final_no_tiene_transiciones(tienda_cliente):
    pid = crear_pedido(tienda_cliente, estado=RECHAZADO)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(tienda_cliente, pid, CONFIRMADO, TIENDA, ADMIN)
    assert "ninguno (estado final)" in e.value.detail["message"]


@pytest.mark.parametrize("modalidad,destino,valida", [
    (RECOGIDA, ENTREGADO, True), (DOMICILIO, ENTREGADO, False),
    (DOMICILIO, DESPACHADO, True), (RECOGIDA, DESPACHADO, False),
])
def test_listo_depende_de_la_modalidad(tienda_cliente, modalidad, destino, valida):
    pid = crear_pedido(tienda_cliente, estado=LISTO, modalidad=modalidad)
    if valida:
        assert cambiar_estado(tienda_cliente, pid, destino, TIENDA, ADMIN)["estado"] == destino
    else:
        with pytest.raises(HTTPException) as e:
            cambiar_estado(tienda_cliente, pid, destino, TIENDA, ADMIN)
        assert e.value.detail["code"] == "TRANSICION_INVALIDA"


def test_el_cliente_no_puede_hacer_transiciones_de_la_tienda(tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(tienda_cliente, pid, CONFIRMADO, CLIENTE, usuario_cliente(tienda_cliente))
    assert e.value.detail["code"] == "TRANSICION_INVALIDA"


def test_la_tienda_no_cancela_un_pedido_registrado_sino_que_lo_rechaza(tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(tienda_cliente, pid, CANCELADO, TIENDA, ADMIN, motivo="x")
    assert "Rechazado" in e.value.detail["message"]


# ================================================================ permisos

def test_solo_admin_o_empleado_con_perm_pedidos(tienda_cliente, agregar_empleado):
    db = tienda_cliente
    agregar_empleado(disponibilidad=True, catalogo=True)            # sin perm_pedidos (usuario interno 2)
    pid = crear_pedido(db)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, CONFIRMADO, TIENDA, 2)
    assert e.value.status_code == 403 and _estado(db, pid) == REGISTRADO
    db.query(RolTienda).filter_by(usuario_id=2).one().perm_pedidos = True
    db.commit()
    assert cambiar_estado(db, pid, CONFIRMADO, TIENDA, 2)["estado"] == CONFIRMADO


def test_aislamiento_entre_tiendas_y_clientes(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    db.add_all([Usuario(id=70, telegram_id="770", nombre="Admin8"), RolTienda(usuario_id=70, tienda_id=8, rol="admin", activo=True)])
    db.commit()
    with pytest.raises(HTTPException) as e:                          # admin de otra tienda
        cambiar_estado(db, pid, CONFIRMADO, TIENDA, 70)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:                          # pedido consultado desde otra tienda
        cambiar_estado(db, pid, CONFIRMADO, TIENDA, 70, tienda_id=8)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:                          # otro cliente
        cambiar_estado(db, pid, CANCELADO, CLIENTE, 70)
    assert e.value.status_code == 404
    assert _estado(db, pid) == REGISTRADO


# ================================================================ HU-20 cliente

def test_ac_044_cliente_cancela_registrado(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    info = cambiar_estado(db, pid, CANCELADO, CLIENTE, usuario_cliente(db))
    assert _estado(db, pid) == CANCELADO and info["actor"] == CLIENTE
    assert _existencias(db) == 10  # nunca se descontó


@pytest.mark.parametrize("estado", [CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO, ENTREGADO, CANCELADO, RECHAZADO])
def test_ac_085_cliente_no_cancela_fuera_de_registrado(tienda_cliente, estado):
    db = tienda_cliente
    pid = crear_pedido(db, estado=estado)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, CANCELADO, CLIENTE, usuario_cliente(db))
    assert e.value.detail["code"] == "CANCELACION_NO_PERMITIDA"
    assert f"su estado actual es {pedido_service.NOMBRE_ESTADO[estado]}" in e.value.detail["message"]
    assert _estado(db, pid) == estado


def test_ac_043_historial_del_cliente(tienda_cliente):
    db = tienda_cliente
    a = crear_pedido(db)
    b = crear_pedido(db)
    cambiar_estado(db, b, CONFIRMADO, TIENDA, ADMIN)
    lista = pedido_service.pedidos_de_cliente(db, CLIENTE_TG)
    assert [(p["id"], p["estado_nombre"]) for p in lista] == [(b, "Confirmado"), (a, "Registrado")]
    d = pedido_service.detalle_para_cliente(db, CLIENTE_TG, b)
    assert [h["estado"] for h in d["historial"]] == ["Registrado", "Confirmado"] and d["puede_cancelar"] is False
    assert pedido_service.detalle_para_cliente(db, CLIENTE_TG, a)["puede_cancelar"] is True
    with pytest.raises(HTTPException):
        pedido_service.detalle_para_cliente(db, "999", a)  # otro cliente no lo ve


# ================================================================ HU-21 confirmar / rechazar

def test_ac_045_086_confirmar_descuenta_existencias_en_la_misma_transaccion(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 4), (2, 2)))
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    assert _estado(db, pid) == CONFIRMADO and _existencias(db) == 6
    assert db.get(Producto, 2).existencias is None  # SIMPLE: no controla existencias
    m = db.query(MovimientoExistencias).one()
    assert (m.producto_id, m.tipo, m.cantidad, m.usuario_id) == (1, DESCUENTO, 4, ADMIN)
    cambio = db.query(ProductoCambio).filter_by(producto_id=1, campo="existencias").one()
    assert (cambio.valor_anterior, cambio.valor_nuevo) == ("10", "6")


def test_ac_086_existencias_insuficientes_no_confirma_ni_descuenta(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 4),))
    db.get(Producto, 1).existencias = 3
    db.commit()
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    assert e.value.detail["code"] == "EXISTENCIAS_INSUFICIENTES" and "quedan 3" in e.value.detail["message"]
    assert _estado(db, pid) == REGISTRADO and _existencias(db) == 3
    assert db.query(MovimientoExistencias).count() == 0


def test_confirmar_hasta_cero_marca_agotado(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 10),))
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    db.expire_all()
    p = db.get(Producto, 1)
    assert (p.existencias, p.disponible) == (0, False)


def test_ac_046_rechazar_exige_y_guarda_motivo(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, RECHAZADO, TIENDA, ADMIN, motivo="   ")
    assert e.value.detail["code"] == "MOTIVO_REQUERIDO"
    info = cambiar_estado(db, pid, RECHAZADO, TIENDA, ADMIN, motivo="Sin cobertura hoy")
    db.expire_all()
    assert db.get(Pedido, pid).motivo == "Sin cobertura hoy" and info["motivo"] == "Sin cobertura hoy"
    assert _existencias(db) == 10


def test_ac_079_transferencia_sin_comprobante_no_se_confirma(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, medio=TRANSFERENCIA)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    assert e.value.detail["code"] == "COMPROBANTE_REQUERIDO"
    assert _estado(db, pid) == REGISTRADO and _existencias(db) == 10
    db.get(Pedido, pid).comprobante_file_id = "COMP"
    db.commit()
    assert cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)["estado"] == CONFIRMADO


def test_ac_087_comprobante_invalido_se_rechaza_con_motivo(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, medio=TRANSFERENCIA, comprobante="COMP")
    info = cambiar_estado(db, pid, RECHAZADO, TIENDA, ADMIN, motivo="El comprobante no corresponde al valor")
    assert info["estado"] == RECHAZADO and "no corresponde" in texto_cambio_cliente(info)


# ================================================================ HU-22 / HU-23

def test_ac_047_048_preparacion_y_entrega_en_recogida(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    for destino in (CONFIRMADO, EN_PREPARACION, LISTO, ENTREGADO):
        cambiar_estado(db, pid, destino, TIENDA, ADMIN)
    historial = [h.estado_nuevo for h in db.query(HistorialEstado).filter_by(pedido_id=pid).order_by(HistorialEstado.id)]
    assert historial == [REGISTRADO, CONFIRMADO, EN_PREPARACION, LISTO, ENTREGADO]


@pytest.mark.parametrize("estado_al_cancelar", [CONFIRMADO, EN_PREPARACION, LISTO])
def test_ac_049_090_cancelar_reintegra_existencias(tienda_cliente, estado_al_cancelar):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 4),))
    for destino in (CONFIRMADO, EN_PREPARACION, LISTO):
        cambiar_estado(db, pid, destino, TIENDA, ADMIN)
        if destino == estado_al_cancelar:
            break
    assert _existencias(db) == 6
    info = cambiar_estado(db, pid, CANCELADO, TIENDA, ADMIN, motivo="Se dañó el producto")
    assert _existencias(db) == 10 and info["motivo"] == "Se dañó el producto"
    tipos = [m.tipo for m in db.query(MovimientoExistencias).order_by(MovimientoExistencias.id)]
    assert tipos == [DESCUENTO, REINTEGRO]


def test_ac_090_reintegra_lo_descontado_aunque_cambie_el_modo(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 4),))
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    p = db.get(Producto, 1)
    p.modo_inventario, p.existencias = "SIMPLE", None
    db.commit()
    cambiar_estado(db, pid, CANCELADO, TIENDA, ADMIN, motivo="x")
    assert _existencias(db) is None  # en modo simple no hay cantidad que reintegrar
    assert db.query(MovimientoExistencias).filter_by(tipo=REINTEGRO).count() == 1


@pytest.mark.parametrize("estado", [DESPACHADO, ENTREGADO])
def test_ac_091_no_se_cancela_despachado_o_entregado(tienda_cliente, estado):
    db = tienda_cliente
    pid = crear_pedido(db, estado=estado, modalidad=DOMICILIO)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, CANCELADO, TIENDA, ADMIN, motivo="x")
    assert e.value.detail["code"] == "CANCELACION_NO_PERMITIDA"
    assert f"está {pedido_service.NOMBRE_ESTADO[estado]}" in e.value.detail["message"]


def test_cancelar_tienda_exige_motivo(tienda_cliente):
    pid = crear_pedido(tienda_cliente, estado=CONFIRMADO)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(tienda_cliente, pid, CANCELADO, TIENDA, ADMIN)
    assert e.value.detail["code"] == "MOTIVO_REQUERIDO"


# ================================================================ HU-27 textos

@pytest.mark.parametrize("estado,esperado", [
    (CONFIRMADO, "ahora está: Confirmado"), (EN_PREPARACION, "En preparación"),
    (LISTO, "Ya puedes recogerlo"), (ENTREGADO, "Entregado"),
])
def test_ac_056_texto_de_cada_estado(estado, esperado):
    info = {"pedido_id": 5, "tienda": "T", "estado": estado, "modalidad": RECOGIDA, "motivo": None}
    assert esperado in texto_cambio_cliente(info)


@pytest.mark.parametrize("estado", [RECHAZADO, CANCELADO])
def test_ac_095_rechazo_y_cancelacion_incluyen_motivo(estado):
    info = {"pedido_id": 5, "tienda": "T", "estado": estado, "modalidad": RECOGIDA, "motivo": "No hay domiciliario",
            "medio_pago": TRANSFERENCIA}
    texto = texto_cambio_cliente(info)
    assert "Motivo: No hay domiciliario" in texto and "reembolso" in texto
    assert "reembolso" not in texto_cambio_cliente({**info, "medio_pago": EFECTIVO})
