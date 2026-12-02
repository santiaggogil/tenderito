"""Bloque 4 de la SPEC v1.2: panel de la tienda en la Mini App (HU-41, AC-131 a AC-134), reporte con
gráfica (HU-42, AC-135 a AC-137) y "Cancelar pedido" del cliente en la Mini App (AC-085)."""
import io
from datetime import date, datetime

import pytest
from PIL import Image

from app.models.catalogo import Producto
from app.models.pedido import (
    CONFIRMADO, DESPACHADO, DOMICILIO, EN_PREPARACION, ENTREGADO, LISTO, REGISTRADO, TRANSFERENCIA,
    HistorialEstado, MovimientoExistencias, Pedido,
)
from app.models.tienda import RolTienda, Tienda, Usuario
from app.services import fotos_service, grafica_service, reportes_service as rep
from app.services.pedido_service import TIENDA, cambiar_estado
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto
from tests.test_ciclo_pedido import crear_pedido
from tests.test_reportes import _fecha, pedidos  # noqa: F401  (fixture)

T, ADMIN = 7, 1
API = f"/api/v1/panel/tiendas/{T}"
ADMIN_TG, EMPLEADO_TG, AJENO_TG, CLIENTE_TG = 123, 456, 789, 900


@pytest.fixture
def capturar(monkeypatch):
    """Mensajes que enviaría el backend: (chat_id, texto)."""
    from app.services import notificaciones_service
    enviados = []

    async def falso(chat_id, texto, bot=None, **kwargs):
        enviados.append((str(chat_id), texto))
        return True
    monkeypatch.setattr(notificaciones_service, "enviar", falso)
    return enviados


@pytest.fixture
def ajeno(tienda_cliente):
    """Administrador (Telegram 789) de la tienda 8, sin rol en la 7."""
    tienda_cliente.add_all([Usuario(id=70, telegram_id=str(AJENO_TG), nombre="Otro admin"),
                            RolTienda(usuario_id=70, tienda_id=8, rol="admin", activo=True)])
    tienda_cliente.commit()


def _empleado(db, pedidos=True):
    db.add_all([Usuario(id=50, telegram_id=str(EMPLEADO_TG), nombre="Empleado"),
                RolTienda(usuario_id=50, tienda_id=T, rol="empleado", activo=True, perm_pedidos=pedidos,
                          perm_catalogo=True, perm_disponibilidad=True)])
    db.commit()


# ================================================================ AC-131 acceso y permisos

def test_ac_131_admin_abre_el_panel_con_rol_y_estado(como, tienda_cliente):
    r = como(ADMIN_TG).get(API)
    assert r.status_code == 200
    d = r.json()
    assert d["rol"] == "🏪 Administrador · Tienda Doña Rosa" and d["es_admin"] is True
    assert d["tienda"]["nombre"] == "Tienda Doña Rosa" and d["tienda"]["abierta"] is True
    assert d["tienda"]["cerrada_temporalmente"] is False


def test_ac_131_empleado_con_perm_pedidos_entra_sin_reportes(como, tienda_cliente):
    _empleado(tienda_cliente)
    d = como(EMPLEADO_TG).get(API).json()
    assert d["rol"].startswith("👷 Empleado · Tienda Doña Rosa") and d["es_admin"] is False
    r = como(EMPLEADO_TG).get(f"{API}/ventas")                         # la gráfica es reporte: solo Administrador
    assert r.status_code == 403


@pytest.mark.parametrize("ruta, metodo, cuerpo", [
    ("", "get", None), ("/ventas", "get", None), ("/pedidos/{p}", "get", None),
    ("/pedidos/{p}/estado", "post", {"destino": "CONFIRMADO"}),
    ("/pedidos/{p}/domiciliario", "post", {"domiciliario_id": 1}), ("/pedidos/{p}/comprobante", "get", None),
])
def test_ac_131_empleado_sin_perm_pedidos_y_usuario_de_otra_tienda_reciben_403(como, tienda_cliente, ajeno, ruta, metodo, cuerpo):
    _empleado(tienda_cliente, pedidos=False)
    pid = crear_pedido(tienda_cliente)
    url = API + ruta.format(p=pid)
    for tg in (EMPLEADO_TG, AJENO_TG, 555):                            # sin perm_pedidos, otra tienda, desconocido
        c = como(tg)
        r = c.get(url) if metodo == "get" else c.post(url, json=cuerpo)
        assert r.status_code == 403, (tg, ruta)
        assert r.json()["message"] == "No tiene permisos"
    tienda_cliente.expire_all()
    assert tienda_cliente.get(Pedido, pid).estado == REGISTRADO


def test_ac_131_sin_initdata_401(client, tienda_cliente):
    assert client.get(API).status_code == 401


def test_ac_131_nunca_expone_pedidos_de_otra_tienda(como, tienda_cliente, ajeno):
    db = tienda_cliente
    pid = crear_pedido(db)
    db.get(Pedido, pid).tienda_id = 8                                   # pedido de la tienda 8
    db.commit()
    c = como(ADMIN_TG)
    assert c.get(f"{API}/pedidos/{pid}").status_code == 404             # por el panel de la 7 no existe
    assert c.post(f"{API}/pedidos/{pid}/estado", json={"destino": "CONFIRMADO"}).status_code == 404
    assert all(t["id"] != pid for col in c.get(API).json()["tablero"] for t in col["pedidos"])
    assert como(AJENO_TG).get(f"/api/v1/panel/tiendas/8").status_code == 200


def _botones_markup(api):
    return [b for fila in api["log"][-1]["reply_markup"].inline_keyboard for b in fila]


def test_ac_131_boton_panel_en_el_menu_del_bot(bot_env, tienda_cliente, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://demo.trycloudflare.com/app/")
    _empleado(tienda_cliente, pedidos=False)
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    botones = _botones_markup(api)
    panel = next(b for b in botones if b.text == "📊 Panel")
    assert panel.web_app.url == "https://demo.trycloudflare.com/app/?panel=7"
    assert botones[0].callback_data == "conf_pedidos_7" and botones[1] is panel   # junto a 🧾 Pedidos
    process(_callback(f"tienda_{T}", TG_EMPLEADO))                       # empleado sin perm_pedidos: no lo ve
    assert not any(b.text == "📊 Panel" for b in _botones_markup(api))


# ================================================================ AC-132 indicadores del día

def test_ac_132_indicadores_del_dia(como, pedidos):  # noqa: F811
    db, ids = pedidos
    d = como(ADMIN_TG).get(API).json()["indicadores"]
    # Hoy: entregado (11.000), cancelado y registrado; el rechazado es de hace 3 días.
    assert d["pedidos_hoy"] == 3 and d["ventas_hoy"] == 11000 and d["entregados_hoy"] == 1
    assert d["pendientes"] == 2                                         # registrados: el de hoy y el del mes pasado
    assert d["agotados"] == 1 and d["agotados_lista"] == ["Leche (litro)"]
    db.get(Producto, 1).existencias = 2                                 # umbral 2 → existencias bajas
    db.commit()
    assert como(ADMIN_TG).get(API).json()["indicadores"]["bajos"] == 1


# ================================================================ AC-133 tablero y acciones

def test_ac_133_tablero_por_estado_con_contadores(como, tienda_cliente):
    db = tienda_cliente
    a = crear_pedido(db)
    b = crear_pedido(db, modalidad=DOMICILIO)
    for e in (CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO):
        cambiar_estado(db, b, e, TIENDA, ADMIN)
    entregado = crear_pedido(db)
    for e in (CONFIRMADO, EN_PREPARACION, LISTO, ENTREGADO):
        cambiar_estado(db, entregado, e, TIENDA, ADMIN)
    _fecha(db, a, datetime(2026, 11, 30, 9, 35))                        # hace 25 min
    tablero = como(ADMIN_TG).get(API).json()["tablero"]
    assert [(c["estado"], c["nombre"], c["cantidad"]) for c in tablero] == [
        ("REGISTRADO", "Registrado", 1), ("CONFIRMADO", "Confirmado", 0), ("EN_PREPARACION", "En preparación", 0),
        ("LISTO", "Listo", 0), ("DESPACHADO", "En camino", 1)]                   # el entregado no está
    tarjeta = tablero[0]["pedidos"][0]
    assert tarjeta == {"id": a, "cliente": "Ana Pérez", "total": 19000, "modalidad": "RECOGIDA",
                       "modalidad_nombre": "Recogida en tienda", "medio_pago": "EFECTIVO", "minutos": 25,
                       "espera_comprobante": False}


def test_ac_133_detalle_con_acciones_validas(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    d = como(ADMIN_TG).get(f"{API}/pedidos/{pid}").json()
    assert [(a["destino"], a["requiere_motivo"]) for a in d["acciones"]] == [("CONFIRMADO", False), ("RECHAZADO", True)]
    assert d["acciones"][0]["confirmacion"].startswith(f"¿Confirmar el pedido #{pid}?")
    assert [i["nombre"] for i in d["items"]] == ["Arroz", "Pan"] and d["cliente"]["nombre"] == "Ana Pérez"
    assert "comprobante_file_id" not in d


def test_ac_133_transferencia_sin_comprobante_no_se_confirma(como, tienda_cliente, monkeypatch):
    db = tienda_cliente
    pid = crear_pedido(db, medio=TRANSFERENCIA)
    c = como(ADMIN_TG)
    d = c.get(f"{API}/pedidos/{pid}").json()
    assert d["espera_comprobante"] is True and d["tiene_comprobante"] is False
    assert [a["destino"] for a in d["acciones"]] == ["RECHAZADO"]
    r = c.post(f"{API}/pedidos/{pid}/estado", json={"destino": "CONFIRMADO"})
    assert r.status_code == 409 and r.json()["code"] == "COMPROBANTE_REQUERIDO"
    assert c.get(f"{API}/pedidos/{pid}/comprobante").json()["code"] == "SIN_COMPROBANTE"
    db.get(Pedido, pid).comprobante_file_id = "FOTO_1"                  # llega el comprobante
    db.commit()

    async def foto(file_id):
        assert file_id == "FOTO_1"
        return b"\xff\xd8jpeg", "image/jpeg"
    monkeypatch.setattr(fotos_service, "obtener_foto", foto)
    d = c.get(f"{API}/pedidos/{pid}").json()
    assert d["tiene_comprobante"] is True and "CONFIRMADO" in [a["destino"] for a in d["acciones"]]
    r = c.get(f"{API}/pedidos/{pid}/comprobante")
    assert r.status_code == 200 and r.content == b"\xff\xd8jpeg" and r.headers["content-type"] == "image/jpeg"


def test_ac_133_rechazar_y_cancelar_exigen_motivo(como, tienda_cliente, capturar):
    db = tienda_cliente
    pid = crear_pedido(db)
    c = como(ADMIN_TG)
    r = c.post(f"{API}/pedidos/{pid}/estado", json={"destino": "RECHAZADO", "motivo": "  "})
    assert r.status_code == 422 and r.json()["code"] == "MOTIVO_REQUERIDO"
    r = c.post(f"{API}/pedidos/{pid}/estado", json={"destino": "RECHAZADO", "motivo": "Sin domiciliarios hoy"})
    assert r.status_code == 200 and r.json()["estado"] == "RECHAZADO" and r.json()["motivo"] == "Sin domiciliarios hoy"
    assert any(chat == "900" and "Sin domiciliarios hoy" in texto for chat, texto in capturar)


def test_ac_133_transicion_invalida_se_rechaza(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    c = como(ADMIN_TG)
    assert c.post(f"{API}/pedidos/{pid}/estado", json={"destino": "LISTO"}).status_code == 409
    assert c.post(f"{API}/pedidos/{pid}/estado", json={"destino": "INVENTADO"}).status_code == 422


def test_ac_133_flujo_completo_a_domicilio_desde_el_panel(como, tienda_cliente, capturar):
    pid = crear_pedido(tienda_cliente, modalidad=DOMICILIO)
    c = como(ADMIN_TG)
    for destino in ("CONFIRMADO", "EN_PREPARACION", "LISTO", "DESPACHADO", "ENTREGADO"):
        d = c.post(f"{API}/pedidos/{pid}/estado", json={"destino": destino}).json()
        assert d["estado"] == destino
    assert d["acciones"] == []
    assert len([1 for chat, _ in capturar if chat == "900"]) == 5       # el cliente supo cada cambio


def test_ac_133_asignar_domiciliario(como, tienda_cliente, capturar):
    db = tienda_cliente
    db.get(Tienda, T).asignacion_domiciliario = True
    db.add_all([Usuario(id=60, telegram_id="600", nombre="Andrés"), RolTienda(usuario_id=60, tienda_id=T, rol="domiciliario", activo=True)])
    db.commit()
    pid = crear_pedido(db, modalidad=DOMICILIO)
    for e in (CONFIRMADO, EN_PREPARACION, LISTO):
        cambiar_estado(db, pid, e, TIENDA, ADMIN)
    c = como(ADMIN_TG)
    d = c.get(f"{API}/pedidos/{pid}").json()
    assert d["puede_asignar"] is True and d["domiciliarios"] == [{"usuario_id": 60, "nombre": "Andrés"}]
    assert "DESPACHADO" not in [a["destino"] for a in d["acciones"]]     # con asignación lo marca el domiciliario
    d = c.post(f"{API}/pedidos/{pid}/domiciliario", json={"domiciliario_id": 60}).json()
    assert d["domiciliario"] == "Andrés" and d["estado"] == "LISTO" and d["entrega_domiciliario"] is True
    assert any(chat == "600" and "Te asignaron el pedido" in texto for chat, texto in capturar)


# ================================================================ AC-134 mismos servicios que el bot

def test_ac_134_mismo_historial_existencias_y_alertas(como, tienda_cliente, capturar):
    db = tienda_cliente
    pid = crear_pedido(db, items=((1, 9),))                             # Arroz: 10 → 1 (umbral 2)
    como(ADMIN_TG).post(f"{API}/pedidos/{pid}/estado", json={"destino": "CONFIRMADO"})
    db.expire_all()
    assert db.get(Producto, 1).existencias == 1
    assert db.query(MovimientoExistencias).filter_by(pedido_id=pid).count() == 1
    h = db.query(HistorialEstado).filter_by(pedido_id=pid).order_by(HistorialEstado.id).all()[-1]
    assert (h.estado_anterior, h.estado_nuevo, h.usuario_id) == ("REGISTRADO", "CONFIRMADO", ADMIN)
    assert any("Existencias bajas" in texto for _, texto in capturar)  # HU-11, igual que en el bot
    d = como(ADMIN_TG).get(f"{API}/pedidos/{pid}").json()
    assert d["historial"][-1]["responsable"] == "Admin (Administrador)"


def test_ac_134_empleado_con_perm_pedidos_opera_igual(como, tienda_cliente, capturar):
    _empleado(tienda_cliente)
    pid = crear_pedido(tienda_cliente)
    r = como(EMPLEADO_TG).post(f"{API}/pedidos/{pid}/estado", json={"destino": "CONFIRMADO"})
    assert r.status_code == 200 and r.json()["historial"][-1]["responsable"] == "Empleado (Empleado)"


# ================================================================ AC-135 a AC-137 gráficas

def test_ac_136_ventas_de_los_ultimos_7_dias(como, pedidos):  # noqa: F811
    v = como(ADMIN_TG).get(f"{API}/ventas").json()
    assert v["hay_datos"] is True and len(v["por_dia"]) == 7
    assert v["por_dia"][0]["fecha"] == "2026-11-24" and v["por_dia"][-1] == {"fecha": "2026-11-30", "ventas": 11000, "pedidos": 3}
    assert next(d for d in v["por_dia"] if d["fecha"] == "2026-11-27") == {"fecha": "2026-11-27", "ventas": 0, "pedidos": 1}
    assert v["mas_pedidos"] == [{"producto": "Pan (unidad)", "unidades": 7}, {"producto": "Arroz (kg)", "unidades": 2}]


def test_ac_137_sin_datos_la_api_lo_indica(como, tienda_cliente):
    v = como(ADMIN_TG).get(f"{API}/ventas").json()
    assert v["hay_datos"] is False and v["mas_pedidos"] == [] and all(d["ventas"] == 0 for d in v["por_dia"])


def test_ac_135_el_reporte_del_bot_incluye_la_grafica(bot_env, pedidos):  # noqa: F811
    app, process, api = bot_env
    process(_callback(f"rep_p_{T}_SEMANA"))
    assert "🧾 Pedidos: 4" in api["log"][-1]["text"]                    # el texto de siempre
    foto = api["foto"].await_args.kwargs
    imagen = Image.open(io.BytesIO(foto["photo"]))
    assert imagen.format == "PNG" and imagen.width == 1000
    assert "Ventas por día" in foto["caption"] and "últimos 7 días" in foto["caption"]


def test_ac_137_sin_datos_el_bot_no_envia_grafica(bot_env, pedidos):  # noqa: F811
    app, process, api = bot_env
    process(_callback(f"rep_p_{T}_R"))
    process(_texto("01/01/2025 - 31/01/2025"))
    assert "No hay datos para ese periodo" in api["log"][-1]["text"]
    api["foto"].assert_not_awaited()


def test_ac_135_reporte_trae_ventas_por_dia(pedidos):  # noqa: F811
    db, _ = pedidos
    r = rep.reporte(db, T, ADMIN, date(2026, 11, 1), date(2026, 11, 30))
    assert len(r["por_dia"]) == 30 and r["por_dia"][-1]["ventas"] == 11000


def test_grafica_png_por_dia_y_por_semana():
    dias = [{"fecha": f"2026-11-{d:02d}", "ventas": d * 1000, "pedidos": 1} for d in range(24, 31)]
    assert [e for e, _ in grafica_service.agrupar(dias)][-1] == "lun\n30/11"
    largos = [{"fecha": date.fromordinal(date(2026, 1, 1).toordinal() + i).isoformat(), "ventas": 1000, "pedidos": 1}
              for i in range(60)]
    semanas = grafica_service.agrupar(largos)
    assert len(semanas) == 9 and semanas[0] == ("01/01", 7000)        # más de 31 días: por semana
    png = grafica_service.png_reporte("T", "este mes", largos, [])
    assert Image.open(io.BytesIO(png)).format == "PNG"
    assert grafica_service.pesos_cortos(1_300_000) == "$1,3M" and grafica_service.pesos_cortos(45_000) == "$45k"


# ================================================================ AC-085 cancelar desde la Mini App del cliente

def test_ac_085_cliente_cancela_en_registrado_desde_la_mini_app(como, tienda_cliente, capturar):
    pid = crear_pedido(tienda_cliente)
    r = como(CLIENTE_TG).post(f"/api/v1/pedidos/{pid}/cancelar")
    assert r.status_code == 200 and r.json()["estado"] == "CANCELADO" and r.json()["puede_cancelar"] is False
    assert r.json()["linea_tiempo"][-1]["situacion"] == "fallido"
    assert any(chat == "123" and "canceló el pedido" in texto for chat, texto in capturar)   # HU-28: se avisa a la tienda


def test_ac_085_no_se_cancela_si_ya_fue_confirmado(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    cambiar_estado(tienda_cliente, pid, CONFIRMADO, TIENDA, ADMIN)
    r = como(CLIENTE_TG).post(f"/api/v1/pedidos/{pid}/cancelar")
    assert r.status_code == 409
    tienda_cliente.expire_all()
    assert tienda_cliente.get(Pedido, pid).estado == CONFIRMADO


def test_ac_085_no_cancela_pedidos_ajenos(como, tienda_cliente):
    pid = crear_pedido(tienda_cliente)
    assert como(901).post(f"/api/v1/pedidos/{pid}/cancelar").status_code == 404
    tienda_cliente.expire_all()
    assert tienda_cliente.get(Pedido, pid).estado == REGISTRADO
