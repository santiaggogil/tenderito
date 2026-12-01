"""Lote 6 · HU-29 / RF-029 (AC-059, AC-060, AC-061, AC-096; D-29, D-30, CL-11)."""
import pytest
from fastapi import HTTPException

from app.models.pedido import CANCELADO, CONFIRMADO, DOMICILIO, ENTREGADO, Cliente, Pedido
from app.services import cliente_service
from app.services.pedido_service import TIENDA, cambiar_estado
from tests.bot_helpers import _callback, _texto
from tests.test_ciclo_pedido import crear_pedido, usuario_cliente

CLIENTE = {"id": 900, "is_bot": False, "first_name": "Ana"}


def _cliente(db) -> Cliente:
    db.expire_all()
    return db.query(Cliente).one()


# ================================================================ servicio

def test_ac_096_eliminacion_bloqueada_con_pedidos_en_curso(tienda_cliente):
    db = tienda_cliente
    a = crear_pedido(db)
    b = crear_pedido(db)
    cambiar_estado(db, b, CONFIRMADO, TIENDA, 1)
    with pytest.raises(HTTPException) as e:
        cliente_service.eliminar_datos(db, usuario_cliente(db))
    assert e.value.detail["code"] == "ELIMINACION_BLOQUEADA" and e.value.detail["pedidos"] == [a, b]
    assert f"#{a}, #{b}" in e.value.detail["message"] and "cuando estén Entregados" in e.value.detail["message"]
    assert _cliente(db).nombre == "Ana Pérez"                                   # nada cambió


def test_ac_061_elimina_anonimizando_y_conserva_pedidos(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, modalidad=DOMICILIO)
    p = db.get(Pedido, pid)
    p.estado, p.observaciones = ENTREGADO, "Llamar a Ana al 300"
    db.commit()
    info = cliente_service.eliminar_datos(db, usuario_cliente(db))
    c = _cliente(db)
    assert (c.nombre, c.telefono, c.direccion, c.anonimizado) == ("Cliente anónimo", None, None, True)
    pedido = db.get(Pedido, pid)
    assert info["pedidos_conservados"] == 1 and pedido.total > 0                # conservado para reportes
    assert (pedido.direccion_entrega, pedido.observaciones) == ("(dato eliminado)", None)
    datos = cliente_service.datos_cliente(db, usuario_cliente(db))
    assert (datos["nombre"], datos["telefono"], datos["direccion"]) == (None, None, None)  # nada que precargar
    with pytest.raises(HTTPException) as e:
        cliente_service.eliminar_datos(db, usuario_cliente(db))
    assert e.value.detail["code"] == "SIN_DATOS"


def test_tras_eliminar_vuelve_a_pedir_los_datos(tienda_cliente, como, notificaciones):
    db = tienda_cliente
    pid = crear_pedido(db)
    cambiar_estado(db, pid, CANCELADO, "CLIENTE", usuario_cliente(db))
    cliente_service.eliminar_datos(db, usuario_cliente(db))
    c = como(900)
    c.post("/api/v1/tiendas/7/carrito/items", json={"producto_id": 1, "cantidad": 5})
    pv = c.post("/api/v1/tiendas/7/pedidos/previsualizar", json={"modalidad": "RECOGIDA", "medio_pago": "EFECTIVO"}).json()
    assert pv["problemas"][0]["code"] == "DATOS_REQUERIDOS"                     # no usa "Cliente anónimo"
    cliente_service.guardar_datos(db, usuario_cliente(db), nombre="Ana Nueva", telefono="3110000000")
    c2 = _cliente(db)
    assert (c2.nombre, c2.anonimizado, c2.direccion) == ("Ana Nueva", False, None)


def test_eliminar_sin_datos(tienda_cliente):
    with pytest.raises(HTTPException) as e:
        cliente_service.eliminar_datos(tienda_cliente, 1)                       # el admin no es cliente
    assert e.value.detail["code"] == "SIN_DATOS"


# ================================================================ bot

def _comando(texto):
    upd = _texto(texto, CLIENTE)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto)}]
    return upd


def test_ac_059_consultar_mis_datos(bot_env, tienda_cliente):
    crear_pedido(tienda_cliente)
    app, process, api = bot_env
    process(_comando("/misdatos"))
    m = api["log"][-1]
    assert "Ana Pérez" in m["text"] and "3001234567" in m["text"]
    botones = [b.callback_data for f in m["reply_markup"].inline_keyboard for b in f]
    assert botones == ["md_ed_nombre", "md_ed_telefono", "md_ed_direccion", "md_del"]


def test_ac_059_sin_datos(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_comando("/misdatos"))
    assert "No tenemos datos personales tuyos" in api["log"][-1]["text"]


def test_ac_060_actualizar_con_confirmacion(bot_env, tienda_cliente):
    db = tienda_cliente
    crear_pedido(db)
    app, process, api = bot_env
    process(_callback("md_ed_telefono", CLIENTE))
    process(_texto("12", CLIENTE))
    assert "teléfono válido" in api["log"][-1]["text"]
    process(_texto("311 222 3344", CLIENTE))
    assert "3001234567 → 311 222 3344" in api["log"][-1]["text"]
    assert _cliente(db).telefono == "3001234567"                                # aún sin confirmar
    process(_callback("md_no", CLIENTE))
    assert _cliente(db).telefono == "3001234567"
    process(_callback("md_ed_telefono", CLIENTE))
    process(_texto("311 222 3344", CLIENTE))
    process(_callback("md_ok", CLIENTE))
    assert _cliente(db).telefono == "311 222 3344" and "actualizado" in api["log"][-1]["text"]


def test_ac_096_bot_eliminacion_bloqueada(bot_env, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    app, process, api = bot_env
    process(_callback("md_del", CLIENTE))
    texto = api["log"][-1]["text"]
    assert "No podemos eliminar tus datos todavía" in texto and f"#{pid}" in texto
    assert _cliente(tienda_cliente).anonimizado is False


def test_ac_061_bot_eliminar_con_confirmacion(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    cambiar_estado(db, pid, "RECHAZADO", TIENDA, 1, motivo="x")
    app, process, api = bot_env
    process(_callback("md_del", CLIENTE))
    assert "Se borrarán tu nombre, teléfono y dirección" in api["log"][-1]["text"]
    process(_callback("md_ver", CLIENTE))                                       # cancelar
    assert _cliente(db).anonimizado is False
    process(_callback("md_del", CLIENTE))
    process(_callback("md_delok", CLIENTE))
    assert _cliente(db).anonimizado is True and "fueron eliminados" in api["log"][-1]["text"]
