"""Bloque 3 de la SPEC v1.2 (Mini App del cliente): seguimiento del pedido (HU-37, AC-125 a AC-128),
volver a pedir (HU-39, AC-129, AC-130) y datos de estado de tienda para la Mini App (HU-36, AC-123)."""
import asyncio
from datetime import datetime

import pytest

from app.models.catalogo import Producto
from app.models.pedido import CANCELADO, CONFIRMADO, DESPACHADO, DOMICILIO, EN_PREPARACION, ENTREGADO, LISTO, RECHAZADO
from app.services import notificaciones_service
from app.services.pedido_service import CLIENTE, TIENDA, cambiar_estado
from tests.test_ciclo_pedido import crear_pedido

API = "/api/v1"
ADMIN = 1
CLIENTE_TG, OTRO_TG = 900, 901


def _avanzar(db, pid, *estados, motivo=None):
    for e in estados:
        cambiar_estado(db, pid, e, TIENDA, ADMIN, motivo=motivo, tienda_id=7)


def _entregado(db, **kw):
    pid = crear_pedido(db, **kw)
    _avanzar(db, pid, CONFIRMADO, EN_PREPARACION, LISTO, ENTREGADO)
    return pid


# ================================================================ AC-125 Mis pedidos

def test_ac_125_mis_pedidos_con_estado_actual(como, tienda_cliente):
    db = tienda_cliente
    a = crear_pedido(db)
    b = crear_pedido(db, modalidad=DOMICILIO)
    _avanzar(db, b, CONFIRMADO)
    lista = como(CLIENTE_TG).get(f"{API}/pedidos").json()
    assert [(p["id"], p["estado"], p["estado_nombre"]) for p in lista] == [(b, "CONFIRMADO", "Confirmado"),
                                                                          (a, "REGISTRADO", "Registrado")]
    assert lista[0]["tienda"] == "Tienda Doña Rosa" and lista[0]["cantidad_items"] == 6
    assert lista[0]["descripcion"] == "La tienda lo confirmó" and lista[0]["modalidad"] == "DOMICILIO"


def test_ac_125_solo_pedidos_del_cliente_autenticado(como, client, tienda_cliente):
    crear_pedido(tienda_cliente)
    assert como(OTRO_TG).get(f"{API}/pedidos").json() == []
    from main import app
    from app.core.security import get_current_user
    app.dependency_overrides.pop(get_current_user, None)
    assert client.get(f"{API}/pedidos").status_code == 401             # sin initData no hay nada


def test_ac_125_pedido_ajeno_es_404(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    r = como(OTRO_TG).get(f"{API}/pedidos/{pid}")
    assert r.status_code == 404 and r.json()["code"] == "PEDIDO_NO_ENCONTRADO"
    assert como(OTRO_TG).post(f"{API}/pedidos/{pid}/volver-a-pedir").status_code == 404
    assert como(CLIENTE_TG).get(f"{API}/pedidos/99999").status_code == 404


# ================================================================ AC-126 línea de tiempo según modalidad

def test_ac_126_recogida_recorridos_con_fecha_y_pendientes(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    _avanzar(tienda_cliente, pid, CONFIRMADO)
    d = como(CLIENTE_TG).get(f"{API}/pedidos/{pid}").json()
    linea = [(p["estado"], p["situacion"]) for p in d["linea_tiempo"]]
    assert linea == [("REGISTRADO", "hecho"), ("CONFIRMADO", "actual"), ("EN_PREPARACION", "pendiente"),
                     ("LISTO", "pendiente"), ("ENTREGADO", "pendiente")]          # recogida: sin Despachado
    assert all(p["fecha"] for p in d["linea_tiempo"][:2]) and all(p["fecha"] is None for p in d["linea_tiempo"][2:])
    assert d["linea_tiempo"][3]["descripcion"] == "Listo para recoger en la tienda"
    assert "comprobante_file_id" not in d and "historial" not in d       # sin datos internos


def test_ac_126_domicilio_incluye_despachado(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente, modalidad=DOMICILIO)
    _avanzar(tienda_cliente, pid, CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO)
    linea = como(CLIENTE_TG).get(f"{API}/pedidos/{pid}").json()["linea_tiempo"]
    assert [p["estado"] for p in linea] == ["REGISTRADO", "CONFIRMADO", "EN_PREPARACION", "LISTO", "DESPACHADO", "ENTREGADO"]
    assert [p["situacion"] for p in linea] == ["hecho"] * 4 + ["actual", "pendiente"]
    assert linea[3]["descripcion"] == "Listo para salir hacia tu dirección" and linea[4]["descripcion"] == "Va en camino"


def test_ac_126_entregado_todo_recorrido(como, tienda_cliente):
    pid = _entregado(tienda_cliente)
    d = como(CLIENTE_TG).get(f"{API}/pedidos/{pid}").json()
    assert {p["situacion"] for p in d["linea_tiempo"]} == {"hecho"} and d["puede_volver_a_pedir"] is True


# ================================================================ AC-127 rechazado o cancelado con motivo

def test_ac_127_rechazado_con_motivo_sin_pendientes(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    _avanzar(tienda_cliente, pid, RECHAZADO, motivo="No tenemos domiciliarios hoy")
    linea = como(CLIENTE_TG).get(f"{API}/pedidos/{pid}").json()["linea_tiempo"]
    assert [(p["estado"], p["situacion"]) for p in linea] == [("REGISTRADO", "hecho"), ("RECHAZADO", "fallido")]
    assert linea[-1]["motivo"] == "No tenemos domiciliarios hoy" and linea[-1]["fecha"]


def test_ac_127_cancelado_por_la_tienda_con_motivo(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    _avanzar(tienda_cliente, pid, CONFIRMADO, EN_PREPARACION)
    _avanzar(tienda_cliente, pid, CANCELADO, motivo="Se dañó la nevera")
    d = como(CLIENTE_TG).get(f"{API}/pedidos/{pid}").json()
    assert d["linea_tiempo"][-1]["situacion"] == "fallido" and d["linea_tiempo"][-1]["motivo"] == "Se dañó la nevera"
    assert not any(p["situacion"] == "pendiente" for p in d["linea_tiempo"]) and d["puede_volver_a_pedir"] is False


def test_ac_127_cancelado_por_el_cliente(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    from app.models.tienda import Usuario
    uid = tienda_cliente.query(Usuario).filter_by(telegram_id="900").one().id
    cambiar_estado(tienda_cliente, pid, CANCELADO, CLIENTE, uid)
    linea = como(CLIENTE_TG).get(f"{API}/pedidos/{pid}").json()["linea_tiempo"]
    assert linea[-1]["estado"] == "CANCELADO" and linea[-1]["situacion"] == "fallido"


# ================================================================ AC-128 actualizar

def test_ac_128_al_refrescar_se_ve_el_nuevo_estado(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    c = como(CLIENTE_TG)
    assert c.get(f"{API}/pedidos/{pid}").json()["estado"] == "REGISTRADO"
    _avanzar(tienda_cliente, pid, CONFIRMADO, EN_PREPARACION)
    d = c.get(f"{API}/pedidos/{pid}").json()
    assert d["estado"] == "EN_PREPARACION" and d["linea_tiempo"][2]["situacion"] == "actual"


# ================================================================ AC-129 / AC-130 volver a pedir

def test_ac_129_carga_los_productos_en_el_carrito_de_esa_tienda(como, tienda_cliente):
    pid = _entregado(tienda_cliente)                                    # Arroz ×4, Pan ×2
    c = como(CLIENTE_TG)
    r = c.post(f"{API}/pedidos/{pid}/volver-a-pedir")
    assert r.status_code == 200
    v = r.json()
    assert v["tienda_id"] == 7 and v["omitidos"] == []
    assert [(a["nombre"], a["cantidad"]) for a in v["agregados"]] == [("Arroz", 4), ("Pan", 2)]
    carrito = c.get(f"{API}/tiendas/7/carrito").json()
    assert [(i["nombre"], i["cantidad"]) for i in carrito["items"]] == [("Arroz", 4), ("Pan", 2)]
    assert "todos los productos" in v["mensaje"]


def test_ac_129_solo_pedidos_entregados(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    r = como(CLIENTE_TG).post(f"{API}/pedidos/{pid}/volver-a-pedir")
    assert r.status_code == 409 and r.json()["code"] == "PEDIDO_NO_ENTREGADO"


def test_ac_130_precios_vigentes(como, tienda_cliente):
    pid = _entregado(tienda_cliente)
    tienda_cliente.get(Producto, 2).precio = 700                        # el Pan subió de $500 a $700
    tienda_cliente.commit()
    v = como(CLIENTE_TG).post(f"{API}/pedidos/{pid}/volver-a-pedir").json()
    pan = next(i for i in v["carrito"]["items"] if i["nombre"] == "Pan")
    assert pan["precio_unitario"] == 700 and pan["subtotal"] == 1400


def test_ac_130_omite_inactivos_y_agotados_e_informa(como, tienda_cliente):
    db = tienda_cliente
    pid = _entregado(db)                                                # el pedido descontó 4 de Arroz: quedan 6
    db.get(Producto, 2).activo = False                                  # Pan inactivo
    db.get(Producto, 1).existencias = 0                                 # Arroz agotado
    db.commit()
    v = como(CLIENTE_TG).post(f"{API}/pedidos/{pid}/volver-a-pedir").json()
    assert v["agregados"] == []
    assert v["omitidos"] == [{"nombre": "Arroz", "motivo": "Agotado"}, {"nombre": "Pan", "motivo": "Ya no está en el catálogo"}]
    assert "Ninguno" in v["mensaje"] and v["carrito"]["items"] == []


def test_ac_130_si_quedan_pocas_existencias_agrega_lo_disponible(como, tienda_cliente):
    db = tienda_cliente
    pid = _entregado(db)
    db.get(Producto, 1).existencias = 3                                 # pidió 4 de Arroz; hay 3
    db.get(Producto, 2).disponible = False                              # Pan agotado (modo simplificado)
    db.commit()
    v = como(CLIENTE_TG).post(f"{API}/pedidos/{pid}/volver-a-pedir").json()
    assert [(a["nombre"], a["cantidad"], a["pedida"]) for a in v["agregados"]] == [("Arroz", 3, 4)]
    assert v["omitidos"] == [{"nombre": "Pan", "motivo": "Agotado"}] and "1 no están disponibles" in v["mensaje"]


def test_volver_a_pedir_con_la_tienda_en_cierre_temporal_igual_arma_el_carrito(como, tienda_cliente):
    """BR-033: se puede armar el carrito (explorar) aunque no se pueda pedir todavía."""
    from datetime import date
    from app.services import cierre_service
    pid = _entregado(tienda_cliente)
    cierre_service.activar_cierre(tienda_cliente, 7, ADMIN, "Vacaciones", date(2026, 12, 15))
    v = como(CLIENTE_TG).post(f"{API}/pedidos/{pid}/volver-a-pedir").json()
    assert len(v["agregados"]) == 2


# ================================================================ AC-123 estado de la tienda en la búsqueda

def test_ac_123_busqueda_incluye_proximo_horario(como, tienda_cliente, reloj):
    reloj(datetime(2026, 11, 30, 20, 0))                                # lunes 8 p. m.: cerrada
    t = como(CLIENTE_TG).get(f"{API}/tiendas", params={"q": "rosa"}).json()[0]
    assert t["abierta"] is False and t["proximo_horario"] == "mañana de 08:00 a 18:00"
    assert t["cerrada_temporalmente"] is False


# ================================================================ botón "Ver seguimiento" en el bot

@pytest.fixture
def capturar(monkeypatch):
    enviados = []

    async def falso_enviar(chat_id, texto, bot=None, **kwargs):
        enviados.append((str(chat_id), texto, kwargs.get("reply_markup")))
        return True
    monkeypatch.setattr(notificaciones_service, "enviar", falso_enviar)
    return enviados


def _url_boton(markup):
    return markup.inline_keyboard[0][0].web_app.url if markup else None


def test_confirmacion_y_cambios_de_estado_traen_ver_seguimiento(capturar, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://demo.trycloudflare.com/app/")
    registrado = {"pedido_id": 41, "tienda": "MercaTodo", "total": 1000, "modalidad": "RECOGIDA", "medio_pago": "EFECTIVO",
                  "requiere_comprobante": False, "cliente": {"telegram_id": "900", "nombre": "Ana", "telefono": "1"},
                  "items": [], "subtotal": 1000, "descuento": 0, "costo_domicilio": 0, "destinatarios_tienda": ["123"]}
    asyncio.run(notificaciones_service.notificar_pedido_registrado(registrado))
    al_cliente = next(e for e in capturar if e[0] == "900")
    assert _url_boton(al_cliente[2]) == "https://demo.trycloudflare.com/app/?pedido=41"
    assert al_cliente[2].inline_keyboard[0][0].text == "📍 Ver seguimiento"
    assert next(e for e in capturar if e[0] == "123")[2] is None        # a la tienda no
    cambio = {"actor": "TIENDA", "estado": "CONFIRMADO", "pedido_id": 41, "tienda": "MercaTodo",
              "cliente_telegram_id": "900", "modalidad": "RECOGIDA"}
    asyncio.run(notificaciones_service.notificar_cambio_estado(cambio))
    assert _url_boton(capturar[-1][2]) == "https://demo.trycloudflare.com/app/?pedido=41"


def test_sin_https_no_hay_boton_de_seguimiento(capturar):
    cambio = {"actor": "TIENDA", "estado": "LISTO", "pedido_id": 3, "tienda": "T", "cliente_telegram_id": "900",
              "modalidad": "RECOGIDA"}
    asyncio.run(notificaciones_service.notificar_cambio_estado(cambio))
    assert capturar[-1][2] is None


def test_registrar_por_api_envia_ver_seguimiento(como, tienda_cliente, capturar, monkeypatch):
    from app.core.config import settings
    from tests.test_pedidos import RECOGIDA, _carrito, _confirmar
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://x.dev/app/")
    c = como(CLIENTE_TG)
    _carrito(c, (1, 5))
    r = _confirmar(c, **RECOGIDA)
    pid = r.json()["pedido_id"]
    assert _url_boton(next(e for e in capturar if e[0] == "900")[2]) == f"https://x.dev/app/?pedido={pid}"
