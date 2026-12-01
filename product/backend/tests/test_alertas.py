"""Lote 6 · HU-11 / RF-011 (AC-028, AC-071, D-07): alertas de existencias bajas y agotado."""
import pytest
from fastapi import HTTPException

from app.models.catalogo import Producto
from app.models.pedido import CANCELADO, CONFIRMADO
from app.models.tienda import RolTienda, Usuario
from app.schemas.catalogo import InventarioConfig
from app.services import alertas_service
from app.services.inventario_service import actualizar_existencias, configurar_inventario, validar_agregable_al_carrito
from app.services.notificaciones_service import texto_alerta
from app.services.pedido_service import TIENDA, cambiar_estado
from tests.bot_helpers import _callback
from tests.test_ciclo_pedido import crear_pedido

T, ADMIN = 7, 1     # Arroz (producto 1): EXISTENCIAS 10, umbral_bajo 2


def _alertas(db):
    return alertas_service.tomar(db)


def _arroz(db) -> Producto:
    db.expire_all()
    return db.get(Producto, 1)


@pytest.fixture
def personal(tienda_cliente, agregar_empleado):
    """Empleado 456 con perm_disponibilidad y otro (789) sin él."""
    agregar_empleado(disponibilidad=True)
    tienda_cliente.add_all([Usuario(id=3, telegram_id="789", nombre="SinPermiso"),
                            RolTienda(usuario_id=3, tienda_id=T, rol="empleado", activo=True, perm_pedidos=True)])
    tienda_cliente.commit()
    return tienda_cliente


def test_ac_028_venta_confirmada_que_deja_el_stock_bajo_alerta(personal):
    db = personal
    pid = crear_pedido(db, items=((1, 8),))                                 # 10 → 2 (umbral 2)
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    [alerta] = _alertas(db)
    assert (alerta["nivel"], alerta["existencias"], alerta["umbral"]) == ("BAJO", 2, 2)
    assert sorted(alerta["destinatarios"]) == ["123", "456"]                # admin + perm_disponibilidad, no 789
    assert "Existencias bajas: quedan 2 kg de «Arroz»" in texto_alerta(alerta)
    assert _arroz(db).nivel_alerta == "BAJO"


def test_no_se_repite_mientras_siga_en_el_mismo_nivel(personal):
    db = personal
    actualizar_existencias(db, T, ADMIN, 1, 2)
    assert len(_alertas(db)) == 1
    actualizar_existencias(db, T, ADMIN, 1, 1)                               # sigue bajo
    assert _alertas(db) == []
    pid = crear_pedido(db, items=((1, 1),))
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)                       # 1 → 0: empeora a agotado
    [alerta] = _alertas(db)
    assert alerta["nivel"] == "AGOTADO"
    actualizar_existencias(db, T, ADMIN, 1, 0)                               # sigue agotado
    assert _alertas(db) == []


def test_ac_071_agotado_por_actualizacion_manual(personal):
    db = personal
    actualizar_existencias(db, T, 2, 1, 0)                                   # el empleado con permiso
    [alerta] = _alertas(db)
    assert alerta["nivel"] == "AGOTADO" and "se quedó sin existencias" in texto_alerta(alerta)
    with pytest.raises(HTTPException) as e:                                  # agotado: no se agrega al carrito
        validar_agregable_al_carrito(_arroz(db))
    assert e.value.detail["code"] == "PRODUCTO_AGOTADO"


def test_al_reponer_se_rearma_la_alerta(personal):
    db = personal
    actualizar_existencias(db, T, ADMIN, 1, 0)
    _alertas(db)
    actualizar_existencias(db, T, ADMIN, 1, 20)                              # repuesto: normal
    assert _alertas(db) == [] and _arroz(db).nivel_alerta is None
    actualizar_existencias(db, T, ADMIN, 1, 1)                               # vuelve a bajar: nueva alerta
    assert [a["nivel"] for a in _alertas(db)] == ["BAJO"]


def test_reintegro_por_cancelacion_restablece_el_nivel(personal):
    db = personal
    pid = crear_pedido(db, items=((1, 10),))
    cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    assert [a["nivel"] for a in _alertas(db)] == ["AGOTADO"]
    cambiar_estado(db, pid, CANCELADO, TIENDA, ADMIN, motivo="x")
    assert _alertas(db) == [] and _arroz(db).nivel_alerta is None and _arroz(db).existencias == 10


def test_configurar_inventario_en_cero_alerta(personal):
    db = personal
    configurar_inventario(db, T, ADMIN, 2, InventarioConfig(modo="EXISTENCIAS", existencias=0, umbral_bajo=5))
    assert [(a["producto"], a["nivel"]) for a in _alertas(db)] == [("Pan", "AGOTADO")]


def test_existencias_insuficientes_no_deja_alertas(personal):
    db = personal
    actualizar_existencias(db, T, ADMIN, 1, 3)
    _alertas(db)
    pid = crear_pedido(db, items=((1, 5),))
    with pytest.raises(HTTPException):
        cambiar_estado(db, pid, CONFIRMADO, TIENDA, ADMIN)
    assert _alertas(db) == [] and _arroz(db).existencias == 3


def test_modo_simple_no_genera_alertas(personal):
    db = personal
    configurar_inventario(db, T, ADMIN, 1, InventarioConfig(modo="SIMPLE", disponible=False))
    assert _alertas(db) == [] and _arroz(db).nivel_alerta is None


def test_api_existencias_notifica(personal, auth_client, notificaciones):
    r = auth_client.put("/api/v1/tiendas/7/productos/1/existencias", json={"existencias": 0})
    assert r.status_code == 200
    destinos = sorted(chat for chat, texto in notificaciones if "Agotado" in texto)
    assert destinos == ["123", "456"]


def test_bot_confirmar_pedido_envia_alerta(bot_env, personal):
    db = personal
    pid = crear_pedido(db, items=((1, 9),))                                  # 10 → 1: bajo
    app, process, api = bot_env
    process(_callback(f"ped_ok_{T}_{pid}_CONFIRMADO"))
    alertados = {str(m.get("chat_id")) for m in api["log"] if "Existencias bajas" in m.get("text", "")}
    assert alertados == {"123", "456"}
