"""Lote 4 en el bot: gestión de pedidos de la tienda y /mis_pedidos del cliente (dispatch real)."""
from unittest.mock import AsyncMock

import pytest
from telegram.ext import ExtBot

from app.models.catalogo import Producto
from app.models.pedido import CANCELADO, CONFIRMADO, DOMICILIO, LISTO, RECHAZADO, TRANSFERENCIA, Pedido
from app.services.pedido_service import TIENDA, cambiar_estado
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto
from tests.test_ciclo_pedido import crear_pedido

T = 7
CLIENTE = {"id": 900, "is_bot": False, "first_name": "Ana"}


def editado(api) -> tuple[str, list[str]]:
    """Último mensaje editado (la pantalla del bot), ignorando notificaciones enviadas después."""
    kwargs = api["edit"].await_args.kwargs
    markup = kwargs.get("reply_markup")
    return kwargs.get("text", ""), [b.callback_data for fila in markup.inline_keyboard for b in fila] if markup else []


def enviados_a(api, chat_id) -> list[str]:
    return [m["text"] for m in api["log"] if str(m.get("chat_id")) == str(chat_id) and "text" in m]


def _estado(db, pid):
    db.expire_all()
    return db.get(Pedido, pid).estado


def _comando(texto, user):
    upd = _texto(texto, user)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto)}]
    return upd


# ================================================================ menú y permisos

def test_menu_de_tienda_muestra_pedidos_segun_permiso(bot_env, tienda_cliente, agregar_empleado):
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    assert f"conf_pedidos_{T}" in editado(api)[1]                       # administrador
    agregar_empleado(disponibilidad=True)                                # sin perm_pedidos
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    assert f"conf_pedidos_{T}" not in editado(api)[1]
    process(_callback(f"conf_pedidos_{T}", TG_EMPLEADO))                 # botón forjado: se deniega
    assert "No tiene permisos" in editado(api)[0]


def test_empleado_con_perm_pedidos_gestiona(bot_env, tienda_cliente, agregar_empleado):
    agregar_empleado(pedidos=True)
    pid = crear_pedido(tienda_cliente)
    app, process, api = bot_env
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    assert editado(api)[1][0] == f"conf_pedidos_{T}"
    process(_callback(f"ped_ok_{T}_{pid}_CONFIRMADO", TG_EMPLEADO))
    assert _estado(tienda_cliente, pid) == CONFIRMADO


# ================================================================ HU-21

def test_lista_y_detalle_de_pedidos_registrados(bot_env, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    app, process, api = bot_env
    process(_callback(f"conf_pedidos_{T}"))
    texto, botones = editado(api)
    assert "Registrado: 1" in texto and f"ped_ver_{T}_{pid}" in botones
    process(_callback(f"ped_ver_{T}_{pid}"))
    texto, botones = editado(api)
    assert f"Pedido #{pid}" in texto and "Ana Pérez" in texto and "4 × Arroz" in texto and "Historial" in texto
    assert botones[:2] == [f"ped_conf_{T}_{pid}", f"ped_mot_{T}_{pid}_RECHAZADO"]


def test_ac_088_confirmar_muestra_resumen_y_solo_aplica_al_confirmar(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 4),))
    app, process, api = bot_env
    process(_callback(f"ped_conf_{T}_{pid}"))
    texto, botones = editado(api)
    assert "¿Confirmar el pedido" in texto and "descontarán las existencias" in texto
    assert botones == [f"ped_ok_{T}_{pid}_CONFIRMADO", f"ped_ver_{T}_{pid}"]
    assert _estado(db, pid) == "REGISTRADO"
    process(_callback(f"ped_ok_{T}_{pid}_CONFIRMADO"))
    assert "Registrado → Confirmado" in editado(api)[0]
    assert _estado(db, pid) == CONFIRMADO and db.get(Producto, 1).existencias == 6   # AC-086
    assert any("ahora está: Confirmado" in t for t in enviados_a(api, 900))           # AC-045 / AC-056


def test_ac_046_rechazar_con_motivo_resumen_y_notificacion(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    app, process, api = bot_env
    process(_callback(f"ped_mot_{T}_{pid}_RECHAZADO"))
    assert "motivo del rechazo" in api["log"][-1]["text"]
    process(_texto("   "))
    assert "obligatorio" in api["log"][-1]["text"]
    process(_texto("No tenemos domiciliario"))
    texto = api["log"][-1]["text"]
    assert "Rechazar el pedido" in texto and "Motivo: No tenemos domiciliario" in texto
    assert _estado(db, pid) == "REGISTRADO"                                           # AC-088
    process(_callback("ped_motok"))
    assert _estado(db, pid) == RECHAZADO
    aviso = enviados_a(api, 900)[-1]
    assert "Rechazado" in aviso and "Motivo: No tenemos domiciliario" in aviso         # AC-095


def test_rechazo_puede_desistirse(bot_env, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    app, process, api = bot_env
    process(_callback(f"ped_mot_{T}_{pid}_RECHAZADO"))
    process(_texto("Lo pensé mejor"))
    process(_callback("ped_motno"))
    assert "No se hicieron cambios" in editado(api)[0] and _estado(tienda_cliente, pid) == "REGISTRADO"


def test_ac_079_transferencia_sin_comprobante_no_deja_confirmar(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, medio=TRANSFERENCIA)
    app, process, api = bot_env
    process(_callback(f"ped_ver_{T}_{pid}"))
    assert "Esperando el comprobante" in editado(api)[0]
    process(_callback(f"ped_conf_{T}_{pid}"))
    texto, botones = editado(api)
    assert "no se puede confirmar" in texto and f"ped_mot_{T}_{pid}_RECHAZADO" in botones
    process(_callback(f"ped_ok_{T}_{pid}_CONFIRMADO"))                                 # botón forjado
    assert "aún no envía el comprobante" in editado(api)[0] and _estado(db, pid) == "REGISTRADO"


def test_ac_087_empleado_ve_el_comprobante_y_lo_rechaza(bot_env, tienda_cliente, monkeypatch):
    db = tienda_cliente
    pid = crear_pedido(db, medio=TRANSFERENCIA, comprobante="FOTO_COMP")
    send_photo = AsyncMock()
    monkeypatch.setattr(ExtBot, "send_photo", send_photo)
    app, process, api = bot_env
    process(_callback(f"ped_ver_{T}_{pid}"))
    assert editado(api)[1][0] == f"ped_comp_{T}_{pid}"
    process(_callback(f"ped_comp_{T}_{pid}"))
    kwargs = send_photo.await_args.kwargs
    assert kwargs["photo"] == "FOTO_COMP" and f"#{pid}" in kwargs["caption"]
    botones = [b.callback_data for fila in kwargs["reply_markup"].inline_keyboard for b in fila]
    assert botones[:2] == [f"ped_conf_{T}_{pid}", f"ped_mot_{T}_{pid}_RECHAZADO"]
    process(_callback(f"ped_mot_{T}_{pid}_RECHAZADO"))
    process(_texto("El comprobante es de otro valor"))
    process(_callback("ped_motok"))
    assert _estado(db, pid) == RECHAZADO
    assert "El comprobante es de otro valor" in enviados_a(api, 900)[-1]


# ================================================================ HU-22 / HU-23

def test_ac_047_048_cadena_de_preparacion_en_recogida(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    app, process, api = bot_env
    process(_callback(f"ped_ok_{T}_{pid}_CONFIRMADO"))
    process(_callback(f"ped_ver_{T}_{pid}"))
    assert editado(api)[1][0] == f"ped_set_{T}_{pid}_EN_PREPARACION"
    process(_callback(f"ped_set_{T}_{pid}_EN_PREPARACION"))
    process(_callback(f"ped_set_{T}_{pid}_LISTO"))
    process(_callback(f"ped_ver_{T}_{pid}"))
    assert f"ped_set_{T}_{pid}_ENTREGADO" in editado(api)[1]
    process(_callback(f"ped_set_{T}_{pid}_ENTREGADO"))
    assert _estado(db, pid) == "ENTREGADO"
    avisos = enviados_a(api, 900)
    assert ["Confirmado" in avisos[0], "En preparación" in avisos[1], "Ya puedes recogerlo" in avisos[2],
            "Entregado" in avisos[3]] == [True] * 4                                          # AC-056 en cada cambio


def test_domicilio_listo_no_ofrece_entregado(bot_env, tienda_cliente):
    pid = crear_pedido(tienda_cliente, estado=LISTO, modalidad=DOMICILIO)
    app, process, api = bot_env
    process(_callback(f"ped_ver_{T}_{pid}"))
    botones = editado(api)[1]
    assert f"ped_set_{T}_{pid}_ENTREGADO" not in botones and f"ped_mot_{T}_{pid}_CANCELADO" in botones


def test_ac_089_boton_viejo_indica_transiciones_validas(bot_env, tienda_cliente):
    pid = crear_pedido(tienda_cliente, estado=CONFIRMADO)
    app, process, api = bot_env
    process(_callback(f"ped_set_{T}_{pid}_LISTO"))
    texto = editado(api)[0]
    assert "de Confirmado a Listo" in texto and "En preparación, Cancelado" in texto
    assert _estado(tienda_cliente, pid) == CONFIRMADO


def test_ac_090_tienda_cancela_con_motivo_y_reintegra(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 4),))
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, 1)
    app, process, api = bot_env
    process(_callback(f"ped_mot_{T}_{pid}_CANCELADO"))
    assert "Se reintegrarán las existencias" in api["log"][-1]["text"]
    process(_texto("Se dañó la nevera"))
    process(_callback("ped_motok"))
    assert _estado(db, pid) == CANCELADO and db.get(Producto, 1).existencias == 10
    assert "Se reintegraron las existencias" in editado(api)[0]
    assert "Motivo: Se dañó la nevera" in enviados_a(api, 900)[-1]


@pytest.mark.parametrize("estado", ["DESPACHADO", "ENTREGADO"])
def test_ac_091_bot_no_permite_cancelar_despachado_o_entregado(bot_env, tienda_cliente, estado):
    pid = crear_pedido(tienda_cliente, estado=estado, modalidad=DOMICILIO)
    app, process, api = bot_env
    process(_callback(f"ped_mot_{T}_{pid}_CANCELADO"))
    texto = editado(api)[0]
    assert "No se puede cancelar" in texto and estado.capitalize() in texto


# ================================================================ HU-20 cliente

def test_ac_043_mis_pedidos_lista_y_detalle(bot_env, tienda_cliente):
    db = tienda_cliente
    a = crear_pedido(db)
    b = crear_pedido(db)
    cambiar_estado(db, b, CONFIRMADO, TIENDA, 1)
    app, process, api = bot_env
    process(_comando("/mis_pedidos", CLIENTE))
    kwargs = api["log"][-1]
    botones = [x.callback_data for fila in kwargs["reply_markup"].inline_keyboard for x in fila]
    assert botones == [f"cli_ped_{b}", f"cli_ped_{a}"]
    process(_callback(f"cli_ped_{b}", CLIENTE))
    texto, botones = editado(api)
    assert "Confirmado" in texto and "Registrado —" in texto and "Confirmado —" in texto
    assert f"cli_can_{b}" not in botones
    process(_callback(f"cli_ped_{a}", CLIENTE))
    assert f"cli_can_{a}" in editado(api)[1]


def test_ac_044_cliente_cancela_con_confirmacion_y_avisa_a_la_tienda(bot_env, tienda_cliente, agregar_empleado):
    db = tienda_cliente
    agregar_empleado(pedidos=True)
    pid = crear_pedido(db)
    app, process, api = bot_env
    process(_callback(f"cli_can_{pid}", CLIENTE))
    texto, botones = editado(api)
    assert "¿Seguro que quieres cancelar" in texto and botones == [f"cli_canok_{pid}", f"cli_ped_{pid}"]
    assert _estado(db, pid) == "REGISTRADO"
    process(_callback(f"cli_canok_{pid}", CLIENTE))
    assert _estado(db, pid) == CANCELADO and "Cancelaste el pedido" in editado(api)[0]
    for staff in (123, 456):                                                             # HU-28
        assert any("canceló el pedido" in t for t in enviados_a(api, staff))


def test_ac_085_cliente_no_cancela_si_ya_no_esta_registrado(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    app, process, api = bot_env
    process(_callback(f"cli_can_{pid}", CLIENTE))           # pregunta...
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, 1)          # ...y mientras tanto la tienda confirma
    process(_callback(f"cli_canok_{pid}", CLIENTE))
    texto = editado(api)[0]
    assert "No puedes cancelar" in texto and "su estado actual es Confirmado" in texto
    assert _estado(db, pid) == CONFIRMADO
    process(_callback(f"cli_can_{pid}", CLIENTE))
    assert "su estado actual es Confirmado" in editado(api)[0]


def test_cliente_no_ve_pedidos_ajenos(bot_env, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    app, process, api = bot_env
    otro = {"id": 901, "is_bot": False, "first_name": "Otro"}
    process(_callback(f"cli_ped_{pid}", otro))
    assert "El pedido no existe" in editado(api)[0]
    process(_callback(f"cli_canok_{pid}", otro))
    assert _estado(tienda_cliente, pid) == "REGISTRADO"


def test_mis_pedidos_sin_pedidos(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_comando("/mis_pedidos", CLIENTE))
    assert "Aún no tienes pedidos" in api["log"][-1]["text"]


# ================================================================ HU-28

def test_ac_057_aviso_a_la_tienda_al_registrar_sigue_funcionando(como, tienda_cliente, notificaciones, agregar_empleado):
    """Verificación del lote 3: al quedar Registrado se avisa al admin y a empleados con perm_pedidos."""
    agregar_empleado(pedidos=True)
    c = como(900)
    assert c.post("/api/v1/tiendas/7/carrito/items", json={"producto_id": 1, "cantidad": 5}).status_code == 200
    datos = dict(modalidad="RECOGIDA", medio_pago="EFECTIVO", nombre="Ana", telefono="3001234567")
    pv = c.post("/api/v1/tiendas/7/pedidos/previsualizar", json=datos).json()["resumen"]
    esperado = {"items": [{k: i[k] for k in ("producto_id", "cantidad", "precio_unitario", "descuento")} for i in pv["items"]],
                "costo_domicilio": pv["costo_domicilio"], "total": pv["total"]}
    assert c.post("/api/v1/tiendas/7/pedidos", json={**datos, "acepta_autorizacion": True, "esperado": esperado}).status_code == 201
    assert {"123", "456"} <= {chat for chat, texto in notificaciones if "Nuevo pedido" in texto}
