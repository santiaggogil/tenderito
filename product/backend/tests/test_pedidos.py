"""RF-019: previsualizar y registrar pedido (AC-041, AC-042, AC-078 a AC-084) y comprobante por el bot."""
from datetime import datetime

import pytest

from app.models.catalogo import Producto
from app.models.pedido import (
    AutorizacionDatos, Carrito, Cliente, HistorialEstado, ItemCarrito, ItemPedido, Pedido,
)
from app.models.tienda import RolTienda, Usuario
from app.services.cliente_service import VERSION_AUTORIZACION
from tests.bot_helpers import _callback, _foto, _texto, ultimo

CLIENTE, OTRO = 900, 901
API = "/api/v1/tiendas/7"
RECOGIDA = dict(modalidad="RECOGIDA", medio_pago="EFECTIVO", nombre="Ana Pérez", telefono="300 123 4567")
DOMICILIO = dict(RECOGIDA, modalidad="DOMICILIO", zona_id=1, direccion="Calle 1 # 2-3")


def _carrito(c, *items):
    for pid, cant in items:
        assert c.post(f"{API}/carrito/items", json={"producto_id": pid, "cantidad": cant}).status_code == 200


def _preview(c, **datos):
    r = c.post(f"{API}/pedidos/previsualizar", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def _esperado(resumen):
    return {"items": [{k: i[k] for k in ("producto_id", "cantidad", "precio_unitario", "descuento")} for i in resumen["items"]],
            "costo_domicilio": resumen["costo_domicilio"], "total": resumen["total"]}


def _confirmar(c, acepta=True, **datos):
    pv = _preview(c, **datos)
    return c.post(f"{API}/pedidos", json={**datos, "acepta_autorizacion": acepta, "esperado": _esperado(pv["resumen"])})


# ================================================================ resumen

def test_ac_042_resumen_con_subtotal_descuento_domicilio_total(como, tienda_cliente):
    c = como(CLIENTE)
    _carrito(c, (1, 4), (2, 6))                       # 18.000 + 3.000
    pv = _preview(c, **DOMICILIO)
    r = pv["resumen"]
    assert (r["subtotal"], r["descuento"], r["costo_domicilio"], r["total"]) == (21000, 0, 5000, 26000)
    assert r["zona"] == {"id": 1, "nombre": "Norte", "tarifa": 5000}
    assert [(i["nombre"], i["cantidad"], i["subtotal"]) for i in r["items"]] == [("Arroz", 4, 18000), ("Pan", 6, 3000)]
    assert pv["puede_confirmar"] is True and pv["problemas"] == []
    assert _preview(c, **RECOGIDA)["resumen"]["costo_domicilio"] == 0


# ================================================================ autorización y datos

def test_ac_041_primer_pedido_solicita_autorizacion(como, tienda_cliente):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    pv = _preview(c, **RECOGIDA)
    assert pv["requiere_autorizacion"] is True and "Ley 1581" in pv["texto_autorizacion"]
    assert c.get("/api/v1/cliente").json()["autorizacion_vigente"] is False


def test_ac_084_sin_aceptar_no_registra_y_conserva_carrito(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    r = _confirmar(c, acepta=False, **RECOGIDA)
    assert r.status_code == 422 and r.json()["code"] == "AUTORIZACION_REQUERIDA"
    assert tienda_cliente.query(Pedido).count() == 0 and tienda_cliente.query(AutorizacionDatos).count() == 0
    assert [i["cantidad"] for i in c.get(f"{API}/carrito").json()["items"]] == [5]
    assert notificaciones == []


def test_ac_041_autorizacion_se_guarda_con_version_y_fecha_y_no_se_vuelve_a_pedir(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    assert _confirmar(c, **RECOGIDA).status_code == 201
    a = tienda_cliente.query(AutorizacionDatos).one()
    assert a.version_texto == VERSION_AUTORIZACION and a.aceptada_en is not None
    _carrito(c, (2, 1))
    assert _preview(c, **RECOGIDA)["requiere_autorizacion"] is False
    assert _confirmar(c, acepta=False, **RECOGIDA).status_code == 201  # ya autorizado


def test_ac_078_datos_requeridos_se_guardan_y_precargan(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    pv = _preview(c, modalidad="DOMICILIO", zona_id=1, medio_pago="EFECTIVO")
    assert "DATOS_REQUERIDOS" in [p["code"] for p in pv["problemas"]] and pv["puede_confirmar"] is False
    assert "nombre, teléfono, dirección" in pv["problemas"][0]["message"]
    r = c.post(f"{API}/pedidos", json={"modalidad": "DOMICILIO", "zona_id": 1, "medio_pago": "EFECTIVO",
                                       "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 422 and r.json()["code"] == "DATOS_REQUERIDOS"

    assert _confirmar(c, **DOMICILIO).status_code == 201
    datos = c.get("/api/v1/cliente").json()
    assert (datos["nombre"], datos["telefono"], datos["direccion"], datos["zona_id"]) == ("Ana Pérez", "300 123 4567", "Calle 1 # 2-3", 1)
    # Siguiente pedido: se precargan (no hace falta enviarlos) y son editables.
    _carrito(c, (1, 5))
    pv = _preview(c, modalidad="DOMICILIO", zona_id=1, medio_pago="EFECTIVO")
    assert pv["puede_confirmar"] and pv["datos_cliente"]["direccion"] == "Calle 1 # 2-3"
    assert c.put("/api/v1/cliente", json={"telefono": "311 000 0000"}).json()["telefono"] == "311 000 0000"


def test_telefono_invalido(como, tienda_cliente):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    pv = _preview(c, **dict(RECOGIDA, telefono="12"))
    assert pv["problemas"][0]["code"] == "TELEFONO_INVALIDO"


# ================================================================ medio de pago

def test_ac_079_efectivo_no_pide_comprobante(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    r = _confirmar(c, **RECOGIDA)
    assert r.json()["requiere_comprobante"] is False
    texto_cliente = next(t for chat, t in notificaciones if chat == str(CLIENTE))
    assert "comprobante" not in texto_cliente


def test_ac_079_transferencia_pide_comprobante_por_el_bot(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    r = _confirmar(c, **dict(RECOGIDA, medio_pago="TRANSFERENCIA"))
    assert r.status_code == 201 and r.json()["requiere_comprobante"] is True
    texto_cliente = next(t for chat, t in notificaciones if chat == str(CLIENTE))
    assert "foto del comprobante" in texto_cliente
    assert tienda_cliente.query(Pedido).one().comprobante_file_id is None


def test_medio_de_pago_y_modalidad_invalidos(como, tienda_cliente):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    codes = [p["code"] for p in _preview(c, **dict(RECOGIDA, modalidad="DRON", medio_pago="BITCOIN"))["problemas"]]
    assert "MODALIDAD_INVALIDA" in codes and "MEDIO_PAGO_INVALIDO" in codes


def test_modalidad_no_ofrecida_por_la_tienda(como, tienda_cliente):
    from app.models.tienda import Tienda
    tienda_cliente.get(Tienda, 7).domicilio = False
    tienda_cliente.commit()
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    assert "MODALIDAD_NO_DISPONIBLE" in [p["code"] for p in _preview(c, **DOMICILIO)["problemas"]]


# ================================================================ horario y pedido mínimo

@pytest.mark.parametrize("cuando,proximo", [
    (datetime(2026, 11, 30, 7, 59), "hoy de 08:00 a 18:00"),        # lunes antes de abrir
    (datetime(2026, 11, 30, 18, 0), "mañana de 08:00 a 18:00"),     # lunes al cerrar
    (datetime(2026, 12, 5, 20, 0), "el lunes de 08:00 a 18:00"),    # sábado en la noche
])
def test_ac_080_fuera_de_horario_impide_registrar_e_informa_proximo(como, tienda_cliente, reloj, notificaciones, cuando, proximo):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    reloj(cuando)
    pv = _preview(c, **RECOGIDA)
    assert pv["puede_confirmar"] is False
    problema = next(p for p in pv["problemas"] if p["code"] == "TIENDA_CERRADA")
    assert proximo in problema["message"]
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 409 and r.json()["code"] == "TIENDA_CERRADA" and proximo in r.json()["message"]
    assert tienda_cliente.query(Pedido).count() == 0
    # D-14: fuera de horario sí se puede explorar y armar el carrito.
    assert c.post(f"{API}/carrito/items", json={"producto_id": 2, "cantidad": 1}).status_code == 200


def test_ac_080_tienda_sin_horarios_no_recibe_pedidos(como, tienda_cliente):
    from app.models.tienda import Horario
    tienda_cliente.query(Horario).filter(Horario.tienda_id == 7).delete()
    tienda_cliente.commit()
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    assert _preview(c, **RECOGIDA)["problemas"][0]["code"] == "TIENDA_CERRADA"


def test_ac_081_pedido_minimo_en_domicilio_indica_faltante(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 2), (2, 3))                       # 9.000 + 1.500 = 10.500 < 20.000
    pv = _preview(c, **DOMICILIO)
    problema = next(p for p in pv["problemas"] if p["code"] == "PEDIDO_MINIMO")
    assert "$20.000" in problema["message"] and "Te faltan $9.500" in problema["message"]
    r = c.post(f"{API}/pedidos", json={**DOMICILIO, "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 422 and r.json()["code"] == "PEDIDO_MINIMO"
    # El mínimo es solo para domicilio (D-15): recogida sí se puede.
    assert _confirmar(c, **RECOGIDA).status_code == 201


# ================================================================ revalidación (D-20 / DD-06)

def test_ac_082_cambio_de_precio_se_informa_y_pide_confirmar_de_nuevo(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    pv = _preview(c, **RECOGIDA)
    esperado = _esperado(pv["resumen"])
    p = tienda_cliente.get(Producto, 1)
    p.precio = 5000                                   # cambia mientras el cliente revisa el resumen
    tienda_cliente.commit()

    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": esperado})
    assert r.status_code == 409 and r.json()["code"] == "PEDIDO_CAMBIOS"
    cambio = r.json()["cambios"][0]
    assert cambio["tipo"] == "PRECIO" and (cambio["antes"], cambio["despues"]) == (4500, 5000)
    assert "$4.500 a $5.000" in cambio["mensaje"] and r.json()["resumen"]["total"] == 25000
    assert tienda_cliente.query(Pedido).count() == 0

    # El cliente vuelve a ver el resumen (con el aviso frente a lo que vio al agregar) y confirma.
    pv = _preview(c, **RECOGIDA)
    assert pv["cambios"][0]["tipo"] == "PRECIO"
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 201 and r.json()["total"] == 25000


def test_ac_082_producto_agotado_al_confirmar_impide_registrar(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5), (2, 1))
    pv = _preview(c, **RECOGIDA)
    tienda_cliente.get(Producto, 2).disponible = False
    tienda_cliente.commit()
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 409 and r.json()["code"] == "PRODUCTO_NO_DISPONIBLE" and "Pan" in r.json()["message"]
    pv = _preview(c, **RECOGIDA)
    assert any(x["tipo"] == "DISPONIBILIDAD" for x in pv["cambios"]) and pv["puede_confirmar"] is False


def test_ac_082_cambio_de_tarifa_de_domicilio(como, tienda_cliente, notificaciones):
    from app.models.tienda import ZonaEnvio
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    pv = _preview(c, **DOMICILIO)
    tienda_cliente.get(ZonaEnvio, 1).tarifa = 7000
    tienda_cliente.commit()
    r = c.post(f"{API}/pedidos", json={**DOMICILIO, "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 409 and r.json()["cambios"][0]["tipo"] == "DOMICILIO"


def test_registrar_exige_resumen_confirmado(como, tienda_cliente):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True})
    assert r.status_code == 422 and r.json()["code"] == "RESUMEN_REQUERIDO"


def test_carrito_expirado_al_confirmar(como, tienda_cliente):
    from datetime import timedelta
    from app.models.pedido import utc_ahora
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    pv = _preview(c, **RECOGIDA)
    tienda_cliente.query(Carrito).one().actualizado_en = utc_ahora() - timedelta(hours=25)
    tienda_cliente.commit()
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": _esperado(pv["resumen"])})
    assert r.status_code == 409 and r.json()["code"] == "CARRITO_EXPIRADO"
    assert tienda_cliente.query(Pedido).count() == 0


# ================================================================ registro

def test_ac_083_registra_pedido_con_items_historial_y_notifica(como, tienda_cliente, notificaciones, agregar_empleado):
    agregar_empleado(pedidos=True)                    # empleado 456 con permiso de pedidos
    tienda_cliente.add_all([Usuario(id=3, telegram_id="789", nombre="SinPermiso"),
                            RolTienda(usuario_id=3, tienda_id=7, rol="empleado", activo=True, perm_disponibilidad=True)])
    tienda_cliente.commit()
    c = como(CLIENTE)
    _carrito(c, (1, 4), (2, 6))
    r = _confirmar(c, observaciones="Sin bolsa", **DOMICILIO)
    assert r.status_code == 201
    body = r.json()
    assert body["estado"] == "REGISTRADO" and body["total"] == 26000 and body["creado_en"].endswith("Z")
    assert "destinatarios_tienda" not in body and "cliente" not in body

    db = tienda_cliente
    db.expire_all()
    pedido = db.query(Pedido).one()
    assert (pedido.estado, pedido.modalidad, pedido.medio_pago, pedido.zona_id) == ("REGISTRADO", "DOMICILIO", "EFECTIVO", 1)
    assert (pedido.subtotal, pedido.costo_domicilio, pedido.total, pedido.direccion_entrega, pedido.observaciones) == \
        (21000, 5000, 26000, "Calle 1 # 2-3", "Sin bolsa")
    # Copia de nombre y precio: cambiar el producto después no altera el pedido.
    db.get(Producto, 1).precio = 9999
    db.commit()
    items = {i.nombre: (i.precio_unitario, i.cantidad) for i in db.query(ItemPedido).all()}
    assert items == {"Arroz": (4500, 4), "Pan": (500, 6)}
    # Historial con fecha, hora y responsable (DD-03).
    h = db.query(HistorialEstado).one()
    usuario = db.query(Usuario).filter_by(telegram_id=str(CLIENTE)).one()
    assert (h.estado_anterior, h.estado_nuevo, h.usuario_id) == (None, "REGISTRADO", usuario.id) and h.fecha
    # El carrito queda vacío y las existencias NO se descuentan al registrar (D-08: se descuentan al confirmar).
    assert db.query(ItemCarrito).count() == 0 and db.get(Producto, 1).existencias == 10
    # Notificaciones: cliente, administrador (123) y empleado con perm_pedidos (456); no el 789.
    destinos = [chat for chat, _ in notificaciones]
    assert sorted(destinos) == ["123", "456", str(CLIENTE)]
    texto_tienda = dict(notificaciones)["123"]
    assert "Nuevo pedido" in texto_tienda and "Ana Pérez" in texto_tienda and "Sin bolsa" in texto_tienda
    assert "Calle 1 # 2-3" in texto_tienda and "$26.000" in texto_tienda


def test_fallo_al_notificar_no_revierte_el_pedido(como, tienda_cliente, monkeypatch):
    from app.services import notificaciones_service

    class BotQueFalla:
        async def send_message(self, **kwargs):
            raise RuntimeError("Telegram caído")
    monkeypatch.setattr(notificaciones_service, "_bot", lambda: BotQueFalla())
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    assert _confirmar(c, **RECOGIDA).status_code == 201
    assert tienda_cliente.query(Pedido).count() == 1


def test_aislamiento_zona_de_otra_tienda_y_carrito_de_otro_cliente(como, tienda_cliente, notificaciones):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    codes = [p["code"] for p in _preview(c, **dict(DOMICILIO, zona_id=9))["problemas"]]
    assert "ZONA_NO_ENCONTRADA" in codes
    # Otro cliente no puede pedir con el carrito del primero.
    otro = como(OTRO)
    pv = _preview(otro, **RECOGIDA)
    assert pv["problemas"][0]["code"] == "CARRITO_VACIO"
    # El pedido registrado queda en la tienda del carrito.
    assert _confirmar(como(CLIENTE), **RECOGIDA).status_code == 201
    assert tienda_cliente.query(Pedido).one().tienda_id == 7


# ================================================================ bot: comprobante y Mini App

def _registrar_transferencia(como):
    c = como(CLIENTE)
    _carrito(c, (1, 5))
    assert _confirmar(c, **dict(RECOGIDA, medio_pago="TRANSFERENCIA")).status_code == 201


def test_ac_079_bot_guarda_comprobante_y_lo_reenvia_a_la_tienda(como, tienda_cliente, notificaciones, bot_env, monkeypatch):
    from telegram.ext import ExtBot
    from unittest.mock import AsyncMock
    _registrar_transferencia(como)
    app, process, api = bot_env
    send_photo = AsyncMock()
    monkeypatch.setattr(ExtBot, "send_photo", send_photo)
    cliente_tg = {"id": CLIENTE, "is_bot": False, "first_name": "Ana"}
    process(_foto("COMPROBANTE_1", cliente_tg))
    texto, _ = ultimo(api)
    assert "Comprobante recibido para el pedido #1" in texto
    tienda_cliente.expire_all()
    assert tienda_cliente.query(Pedido).one().comprobante_file_id == "COMPROBANTE_1"
    kwargs = send_photo.await_args.kwargs
    assert kwargs["chat_id"] == "123" and kwargs["photo"] == "COMPROBANTE_1" and "#1" in kwargs["caption"]
    # Una segunda foto ya no tiene pedido pendiente.
    process(_foto("OTRA", cliente_tg))
    assert "No tienes pedidos por transferencia" in ultimo(api)[0]


def test_bot_foto_sin_pedido_pendiente(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_foto("X", {"id": 555, "is_bot": False, "first_name": "Z"}))
    assert "No tienes pedidos por transferencia" in ultimo(api)[0]


def _comando(texto, user=None):
    upd = _texto(texto) if user is None else _texto(texto, user)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto)}]
    return upd


def test_bot_catalogo_abre_la_mini_app(bot_env, tienda_cliente, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://demo.trycloudflare.com/app/")
    app, process, api = bot_env
    process(_comando("/catalogo"))
    boton = api["log"][-1]["reply_markup"].inline_keyboard[0][0]
    assert boton.web_app.url == "https://demo.trycloudflare.com/app/"
    process(_callback("rol_set_cliente_0"))  # HU-33: el catálogo está en el menú del rol Cliente
    process(_comando("/start"))
    filas = api["log"][-1]["reply_markup"].inline_keyboard
    assert filas[0][0].web_app.url == "https://demo.trycloudflare.com/app/"
    assert [b.callback_data for fila in filas[1:] for b in fila] == [
        "cli_peds", "md_ver", "reg_start", "inv_codigo", "rol_ver", "ayuda_inicio"]
    process(_comando("/mis_pedidos"))
    assert "Aún no tienes pedidos" in ultimo(api)[0]  # lote 4: /mis_pedidos ya funciona


def test_bot_catalogo_sin_https_avisa(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_comando("/catalogo"))  # MINIAPP_URL de pruebas es http
    assert "MINIAPP_URL" in ultimo(api)[0]


def test_configuracion_del_bot_menu_y_webhook(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    import main
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://demo.trycloudflare.com/app/")
    monkeypatch.setattr(settings, "WEBHOOK_URL", "https://demo.trycloudflare.com/api/v1/telegram/webhook")
    bot = AsyncMock()
    asyncio.run(main.configurar_bot_telegram(bot))
    boton = bot.set_chat_menu_button.await_args.kwargs["menu_button"]
    assert boton.web_app.url == "https://demo.trycloudflare.com/app/"
    assert bot.set_webhook.await_args.kwargs == {
        "url": "https://demo.trycloudflare.com/api/v1/telegram/webhook", "secret_token": settings.TELEGRAM_WEBHOOK_SECRET}


def test_cliente_datos_cliente_sin_pedidos(como, tienda_cliente):
    datos = como(CLIENTE).get("/api/v1/cliente").json()
    assert datos["nombre"] is None and datos["autorizacion_vigente"] is False
    assert tienda_cliente.query(Cliente).count() == 0


def test_fastapi_sirve_la_mini_app_en_app(client, tmp_path):
    from main import app as fastapi_app
    montaje = next(r for r in fastapi_app.routes if getattr(r, "name", "") == "miniapp")
    original = montaje.app.directory
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<div id=root></div>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    montaje.app.directory = str(tmp_path)
    montaje.app.all_directories = [str(tmp_path)]
    try:
        r = client.get("/app/")
        assert r.status_code == 200 and "root" in r.text and r.headers["cache-control"] == "no-cache"
        assert client.get("/app/assets/app.js").status_code == 200
    finally:
        montaje.app.directory = original
        montaje.app.all_directories = [original]
