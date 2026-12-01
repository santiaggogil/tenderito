"""Lote 6 · HU-30 / RF-030 (AC-062, AC-063, AC-097) y HU-31 / RF-031 (AC-064, AC-098, AC-099)."""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.models.catalogo import Producto
from app.models.tienda import RolTienda, Usuario
from app.models.pedido import CANCELADO, CONFIRMADO, ENTREGADO, EN_PREPARACION, LISTO, RECHAZADO, Pedido
from app.services import reportes_service as rep
from app.services.pedido_service import CLIENTE, TIENDA, cambiar_estado
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto
from tests.test_ciclo_pedido import crear_pedido, usuario_cliente

T, ADMIN = 7, 1     # reloj: lunes 30/11/2026 10:00 (Colombia)


def _fecha(db, pid, dt_local: datetime):
    """Ubica el pedido en una fecha local (se guarda en UTC = local + 5 h)."""
    db.get(Pedido, pid).creado_en = dt_local + rep.OFFSET_COLOMBIA
    db.commit()


@pytest.fixture
def pedidos(tienda_cliente):
    """Tres pedidos hoy (Entregado, Cancelado, Registrado), uno hace 3 días (Rechazado) y uno el mes pasado."""
    db = tienda_cliente
    hoy = crear_pedido(db, items=((1, 2), (2, 4)))                       # Arroz 2 + Pan 4 = 11.000
    for destino in (CONFIRMADO, EN_PREPARACION, LISTO, ENTREGADO):
        cambiar_estado(db, hoy, destino, TIENDA, ADMIN)
    cancelado = crear_pedido(db, items=((1, 5),))
    cambiar_estado(db, cancelado, CANCELADO, CLIENTE, usuario_cliente(db))
    registrado = crear_pedido(db, items=((2, 3),))
    rechazado = crear_pedido(db, items=((1, 1),))
    cambiar_estado(db, rechazado, RECHAZADO, TIENDA, ADMIN, motivo="Sin cobertura")
    viejo = crear_pedido(db, items=((1, 1),))
    for pid in (hoy, cancelado, registrado):
        _fecha(db, pid, datetime(2026, 11, 30, 9, 0))
    _fecha(db, rechazado, datetime(2026, 11, 27, 18, 0))
    _fecha(db, viejo, datetime(2026, 10, 15, 12, 0))
    return db, {"entregado": hoy, "cancelado": cancelado, "registrado": registrado, "rechazado": rechazado, "viejo": viejo}


def _empleado(db):
    """Empleado 456 con todos los permisos de empleado (usuario interno 50)."""
    db.add_all([Usuario(id=50, telegram_id="456", nombre="Empleado"),
                RolTienda(usuario_id=50, tienda_id=T, rol="empleado", activo=True, perm_pedidos=True,
                          perm_catalogo=True, perm_disponibilidad=True)])
    db.commit()
    return 50


# ================================================================ periodos

def test_periodos(tienda_cliente):
    assert rep.periodo(rep.HOY)[:2] == (date(2026, 11, 30), date(2026, 11, 30))
    assert rep.periodo(rep.SEMANA)[:2] == (date(2026, 11, 24), date(2026, 11, 30))
    assert rep.periodo(rep.MES)[:2] == (date(2026, 11, 1), date(2026, 11, 30))
    assert rep.parse_rango("01/10/2026 - 31/10/2026") == (date(2026, 10, 1), date(2026, 10, 31))
    assert rep.parse_rango("5/11/2026") == (date(2026, 11, 5), date(2026, 11, 5))
    for malo in ("ayer", "31/02/2026", "1/1/2026 - 2/1/2026 - 3/1/2026"):
        with pytest.raises(HTTPException):
            rep.parse_rango(malo)
    with pytest.raises(HTTPException) as e:
        rep.periodo(rep.RANGO, date(2026, 11, 30), date(2026, 11, 1))
    assert e.value.detail["code"] == "RANGO_INVALIDO"


def test_limite_del_dia_en_hora_de_colombia(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db)
    _fecha(db, pid, datetime(2026, 11, 29, 23, 30))                     # domingo 11:30 p. m. (lunes 04:30 UTC)
    assert rep.historial(db, T, ADMIN, *rep.periodo(rep.HOY)[:2])["total"] == 0
    assert rep.historial(db, T, ADMIN, date(2026, 11, 29), date(2026, 11, 29))["total"] == 1


# ================================================================ HU-30 historial

def test_ac_062_filtra_por_periodo_y_estado(pedidos):
    db, p = pedidos
    hoy = rep.periodo(rep.HOY)[:2]
    assert {f["id"] for f in rep.historial(db, T, ADMIN, *hoy)["pedidos"]} == {p["entregado"], p["cancelado"], p["registrado"]}
    assert [f["id"] for f in rep.historial(db, T, ADMIN, *hoy, estado=ENTREGADO)["pedidos"]] == [p["entregado"]]
    semana = rep.historial(db, T, ADMIN, *rep.periodo(rep.SEMANA)[:2], estado=RECHAZADO)
    assert [f["id"] for f in semana["pedidos"]] == [p["rechazado"]]
    octubre = rep.historial(db, T, ADMIN, date(2026, 10, 1), date(2026, 10, 31))
    assert [f["id"] for f in octubre["pedidos"]] == [p["viejo"]]


def test_ac_097_sin_resultados(pedidos):
    db, _ = pedidos
    assert rep.historial(db, T, ADMIN, *rep.periodo(rep.HOY)[:2], estado=LISTO) == {"total": 0, "pedidos": [], "mostrados": 0}


def test_ac_063_trazabilidad_con_fecha_responsable_y_motivo(pedidos):
    db, p = pedidos
    d = rep.trazabilidad(db, T, ADMIN, p["entregado"])
    assert [h["estado"] for h in d["historial"]] == ["Registrado", "Confirmado", "En preparación", "Listo", "Entregado"]
    assert d["historial"][0]["responsable"] == "Ana Pérez (Cliente)"
    assert d["historial"][1]["responsable"] == "Admin (Administrador)"
    assert all(len(h["fecha"]) >= 16 for h in d["historial"])            # fecha y hora
    r = rep.trazabilidad(db, T, ADMIN, p["rechazado"])
    assert r["historial"][-1]["motivo"] == "Sin cobertura"


def test_solo_el_administrador_y_aislamiento(pedidos):
    db, p = pedidos
    emp = _empleado(db)
    with pytest.raises(HTTPException) as e:
        rep.historial(db, T, emp, *rep.periodo(rep.HOY)[:2])
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        rep.reporte(db, T, emp, *rep.periodo(rep.HOY)[:2])
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        rep.trazabilidad(db, 8, ADMIN, p["entregado"])                    # no es admin de la tienda 8
    assert e.value.status_code == 403


# ================================================================ HU-31 reportes

def test_ac_064_098_reporte_estructurado(pedidos):
    db, p = pedidos
    db.get(Producto, 2).disponible = False                                 # Pan agotado (modo simple)
    db.get(Producto, 1).existencias = 2                                    # Arroz en el umbral (2)
    db.commit()
    r = rep.reporte(db, T, ADMIN, *rep.periodo(rep.SEMANA)[:2])
    assert r["total_pedidos"] == 4
    assert r["por_estado"] == {"REGISTRADO": 1, "ENTREGADO": 1, "CANCELADO": 1, "RECHAZADO": 1}
    assert (r["ventas"], r["entregados"]) == (11000, 1)                    # solo Entregados
    assert r["mas_pedidos"] == [{"producto": "Pan (unidad)", "unidades": 7}, {"producto": "Arroz (kg)", "unidades": 2}]
    assert set(r["agotados"]) == {"Leche (litro)", "Pan (unidad)"}            # Leche ya venía agotada
    assert any(b.startswith("Arroz (kg): 2") for b in r["bajos"])
    texto = rep.texto_reporte("Tienda Doña Rosa", "últimos 7 días", r)
    for parte in ("📊 Reporte de «Tienda Doña Rosa» · últimos 7 días", "🧾 Pedidos: 4", "Entregado: 1",
                  "Ventas registradas (Entregados): $11.000", "1. Pan (unidad) — 7 u.", "🔴 Agotado: Pan (unidad)",
                  "⚠️ Bajo: Arroz (kg): 2"):
        assert parte in texto, parte


def test_ac_099_periodo_sin_datos(pedidos):
    db, _ = pedidos
    desde, hasta, etiqueta = rep.periodo(rep.RANGO, date(2025, 1, 1), date(2025, 1, 31))
    r = rep.reporte(db, T, ADMIN, desde, hasta)
    assert r is None
    assert "No hay datos para ese periodo" in rep.texto_reporte("T", etiqueta, r)


# ================================================================ bot

def _botones(m):
    return [b.callback_data for f in m["reply_markup"].inline_keyboard for b in f]


def test_bot_historial_y_trazabilidad(bot_env, pedidos):
    db, p = pedidos
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    assert f"conf_hist_{T}" in _botones(api["log"][-1])
    process(_callback(f"conf_hist_{T}"))
    process(_callback(f"hist_per_{T}"))
    process(_callback(f"hist_p_{T}_HOY"))
    assert f"hist_e_{T}_HOY_TODOS" in _botones(api["log"][-1])
    process(_callback(f"hist_e_{T}_HOY_ENTREGADO"))
    m = api["log"][-1]
    assert "Pedidos · hoy · estado Entregado: 1" in m["text"]
    process(_callback(f"hist_v_{T}_{p['entregado']}_HOY_ENTREGADO"))
    texto = api["log"][-1]["text"]
    assert "Trazabilidad" in texto and "Admin (Administrador)" in texto and "Entregado" in texto
    process(_callback(f"hist_e_{T}_HOY_LISTO"))                            # AC-097
    assert "No hay pedidos para hoy con estado Listo" in api["log"][-1]["text"]


def test_bot_reporte_por_rango_y_sin_datos(bot_env, pedidos):
    app, process, api = bot_env
    process(_callback(f"rep_p_{T}_SEMANA"))
    assert "🧾 Pedidos: 4" in api["log"][-1]["text"]
    process(_callback(f"rep_p_{T}_R"))
    process(_texto("al revés"))
    assert "Escribe el rango así" in api["log"][-1]["text"] or "escríbelo de nuevo" in api["log"][-1]["text"]
    process(_texto("01/01/2025 - 31/01/2025"))
    assert "No hay datos para ese periodo" in api["log"][-1]["text"]       # AC-099


def test_bot_empleado_no_accede(bot_env, pedidos):
    _empleado(pedidos[0])
    app, process, api = bot_env
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    assert f"conf_hist_{T}" not in _botones(api["log"][-1])
    process(_callback(f"rep_p_{T}_HOY", TG_EMPLEADO))
    assert "No tiene permisos" in api["log"][-1]["text"]
