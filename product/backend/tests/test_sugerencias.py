"""HU-46 · Asistente del carrito (docs/SPEC-v1.3-asistente-carrito.md, AC-144 a AC-148).
Gemini siempre simulada con httpx (fixture ``gemini`` de test_ia): nunca hay llamadas reales."""
from datetime import date

import httpx
import pytest

from app.models.catalogo import Producto
from app.models.pedido import CANCELADO, CONFIRMADO, ENTREGADO, Pedido, REGISTRADO
from app.services.promociones_service import crear_promocion
from tests.test_ciclo_pedido import crear_pedido
from tests.test_ia import _respuesta, gemini  # noqa: F401  (fixture)

T = 7
URL = f"/api/v1/miniapp/tiendas/{T}/carrito/sugerencias"
CLIENTE, OTRO = 900, 901


@pytest.fixture
def tienda(tienda_cliente):
    """Tienda 7 (Arroz 1, Pan 2, Leche 3 agotada, Queso 4 inactivo) + Huevos 6 y Mantequilla 7 (Lácteos)."""
    db = tienda_cliente
    comunes = dict(foto_file_id="F", descripcion="d", modo_inventario="SIMPLE", disponible=True)
    db.add_all([Producto(id=6, tienda_id=T, categoria_id=2, nombre="Huevos", unidad="docena", precio=12000, **comunes),
                Producto(id=7, tienda_id=T, categoria_id=2, nombre="Mantequilla", unidad="barra", precio=6000, **comunes)])
    db.commit()
    return db


def _carrito(c, *items):
    for pid, cant in items:
        assert c.post(f"/api/v1/tiendas/{T}/carrito/items", json={"producto_id": pid, "cantidad": cant}).status_code == 200


def _pedido(db, items, estado=CONFIRMADO, cliente=OTRO, tienda_id=T):
    pid = crear_pedido(db, estado=estado, items=items, cliente_tg=str(cliente))
    if tienda_id != T:
        db.get(Pedido, pid).tienda_id = tienda_id
        db.commit()
    return pid


def _ids(r):
    return [s["producto_id"] for s in r.json()["sugerencias"]]


# ================================================================ AC-147

def test_ac_147_carrito_vacio_sin_sugerencias(como, tienda):
    _pedido(tienda, ((1, 1), (2, 1)))
    r = como(CLIENTE).get(URL)
    assert r.status_code == 200 and r.json() == {"sugerencias": []}


def test_ac_147_sin_candidatos_lista_vacia(como, tienda):
    _carrito(como(CLIENTE), (1, 1))                                        # nadie compró nada ni hay ofertas
    assert como(CLIENTE).get(URL).json()["sugerencias"] == []


# ================================================================ AC-144

def test_ac_144_excluye_agotados_inactivos_y_lo_que_ya_esta_en_el_carrito(como, tienda):
    _pedido(tienda, ((1, 1), (2, 1), (3, 1), (4, 1), (6, 1)))              # Leche agotada, Queso inactivo
    c = como(CLIENTE)
    _carrito(c, (1, 1), (6, 1))
    ids = _ids(c.get(URL))
    assert ids == [2]                                                      # ni 3, ni 4, ni 1/6 (en carrito)


def test_ac_144_solo_cuentan_pedidos_confirmados_en_adelante(como, tienda):
    _pedido(tienda, ((1, 1), (6, 1)), estado=REGISTRADO)
    _pedido(tienda, ((1, 1), (6, 1)), estado=CANCELADO)
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    assert _ids(c.get(URL)) == []
    _pedido(tienda, ((1, 1), (6, 1)), estado=ENTREGADO)
    assert _ids(c.get(URL)) == [6]


# ================================================================ AC-145

def test_ac_145_prioriza_comprados_juntos_con_motivo_y_plantilla(como, tienda):
    crear_promocion(tienda, T, 1, "PORCENTAJE", 10, date(2026, 11, 1), date(2026, 12, 31), producto_id=7)
    for _ in range(2):
        _pedido(tienda, ((1, 1), (6, 1)))
    _pedido(tienda, ((1, 1), (2, 1)))
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    s = c.get(URL).json()["sugerencias"]
    assert [x["producto_id"] for x in s] == [6, 2, 7]                      # más frecuente primero; la oferta después
    assert s[0]["foto"].startswith("/api/v1/productos/6/foto")
    assert {k: v for k, v in s[0].items() if k != "foto"} == {
        "producto_id": 6, "nombre": "Huevos", "precio": 12000, "precio_anterior": None,
        "motivo": "comprado_junto", "motivo_texto": "Comprado junto con Arroz", "mensaje": "Suele llevarse con Arroz",
        "fuente": "plantilla"}


def test_ac_145_ofertas_con_precio_anterior_y_categorias_del_carrito_primero(como, tienda):
    crear_promocion(tienda, T, 1, "PORCENTAJE", 50, date(2026, 11, 1), date(2026, 12, 31), producto_id=2)   # Granos
    crear_promocion(tienda, T, 1, "PORCENTAJE", 10, date(2026, 11, 1), date(2026, 12, 31), producto_id=7)   # Lácteos
    c = como(CLIENTE)
    _carrito(c, (6, 1))                                                    # Huevos: Lácteos
    s = c.get(URL).json()["sugerencias"]
    assert [x["producto_id"] for x in s] == [7, 2]                         # primero la de su categoría
    assert (s[0]["precio"], s[0]["precio_anterior"], s[0]["motivo"], s[0]["mensaje"]) == (5400, 6000, "oferta", "Hoy en oferta")
    assert (s[1]["precio"], s[1]["precio_anterior"]) == (250, 500)


def test_ac_145_maximo_3(como, tienda):
    _pedido(tienda, ((1, 1), (2, 1), (6, 1), (7, 1)))
    crear_promocion(tienda, T, 1, "PORCENTAJE", 10, date(2026, 11, 1), date(2026, 12, 31), producto_id=7)
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    tienda.add(Producto(id=8, tienda_id=T, categoria_id=1, nombre="Lentejas", unidad="lb", precio=3000, foto_file_id="F",
                        descripcion="d", modo_inventario="SIMPLE", disponible=True))
    tienda.commit()
    _pedido(tienda, ((1, 1), (8, 1)))
    assert len(c.get(URL).json()["sugerencias"]) == 3


def test_habituales_del_mismo_cliente_y_no_de_otros(como, tienda):
    _pedido(tienda, ((7, 2),), estado=ENTREGADO, cliente=CLIENTE)          # Mantequilla: habitual de 900
    _pedido(tienda, ((6, 1),), estado=ENTREGADO, cliente=OTRO)             # Huevos: de otro cliente, sin relación
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    s = c.get(URL).json()["sugerencias"]
    assert [(x["producto_id"], x["motivo"], x["mensaje"]) for x in s] == [(7, "habitual", "Sueles llevarlo")]
    otro = como(OTRO)
    _carrito(otro, (1, 1))
    assert _ids(otro.get(URL)) == [6]                                     # el habitual de 901, no el de 900


# ================================================================ AC-146 IA y contingencia

def test_ac_146_con_ia_redacta_solo_candidatos(como, tienda, gemini):  # noqa: F811
    _pedido(tienda, ((1, 1), (2, 1), (6, 1)))
    gemini.responder(lambda req: _respuesta({"sugerencias": [
        {"producto_id": 6, "mensaje": "Con el arroz, unos huevitos para el desayuno 🍳" + " muy rico" * 10},
        {"producto_id": 999, "mensaje": "inventado"}, {"producto_id": 3, "mensaje": "agotada"},
        {"producto_id": 2, "mensaje": "Pan fresquito"}]}))
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    s = c.get(URL).json()["sugerencias"]
    assert [(x["producto_id"], x["fuente"]) for x in s] == [(6, "ia"), (2, "ia")]   # 999 y 3 descartados
    assert len(s[0]["mensaje"]) <= 90 and s[0]["mensaje"].startswith("Con el arroz")
    enviado = gemini.peticiones[0].content.decode()
    assert "Arroz" in enviado and "Ana" not in enviado                     # AC-148: sin datos de clientes


@pytest.mark.parametrize("falla", [
    lambda req: httpx.Response(500, text="error"),
    lambda req: _respuesta("no es json"),
    lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("timeout", request=req)),
    lambda req: _respuesta({"sugerencias": [{"producto_id": 999, "mensaje": "inventado"}]}),
])
def test_ac_146_si_la_ia_falla_usa_plantillas(como, tienda, gemini, falla):  # noqa: F811
    _pedido(tienda, ((1, 1), (6, 1)))
    gemini.responder(falla)
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    r = c.get(URL)
    assert r.status_code == 200
    assert [(x["producto_id"], x["fuente"], x["mensaje"]) for x in r.json()["sugerencias"]] == [
        (6, "plantilla", "Suele llevarse con Arroz")]


def test_ac_146_sin_clave_usa_plantillas(como, tienda):
    _pedido(tienda, ((1, 1), (6, 1)))
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    assert c.get(URL).json()["sugerencias"][0]["fuente"] == "plantilla"


def test_rnf_007_una_consulta_de_ia_por_apertura(como, tienda, gemini):  # noqa: F811
    _pedido(tienda, ((1, 1), (6, 1)))
    gemini.responder(lambda req: _respuesta({"sugerencias": [{"producto_id": 6, "mensaje": "Huevos para tu arroz"}]}))
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    assert c.get(URL).json()["sugerencias"][0]["fuente"] == "ia"
    assert c.get(URL).json()["sugerencias"][0]["fuente"] == "plantilla"    # antes de la espera: sin IA
    assert len(gemini.peticiones) == 1


# ================================================================ AC-148 privacidad y aislamiento

def test_ac_148_no_usa_pedidos_de_otra_tienda(como, tienda):
    _pedido(tienda, ((1, 1), (6, 1)), tienda_id=8)                         # pedido de la tienda 8
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    assert _ids(c.get(URL)) == []


def test_ac_148_la_respuesta_no_trae_datos_de_otros_clientes(como, tienda):
    _pedido(tienda, ((1, 1), (6, 3)))
    c = como(CLIENTE)
    _carrito(c, (1, 1))
    s = c.get(URL).json()["sugerencias"][0]
    assert set(s) == {"producto_id", "nombre", "foto", "precio", "precio_anterior", "motivo", "motivo_texto", "mensaje", "fuente"}
    assert "Ana" not in str(s)


def test_requiere_initdata(client, tienda):
    assert client.get(URL).status_code == 401
