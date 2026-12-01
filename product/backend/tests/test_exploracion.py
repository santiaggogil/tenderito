"""RF-014 a RF-017: buscar tiendas, categorías, búsqueda de productos y detalle (API de la Mini App)."""
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services import fotos_service

CLIENTE = 900
API = "/api/v1"


# ================================================================ RF-014 tiendas

def test_ac_033_buscar_tiendas_por_nombre(como, tienda_cliente):
    c = como(CLIENTE)
    for q in ["doña", "DONA ROSA", "  tienda  "]:
        r = c.get(f"{API}/tiendas", params={"q": q})
        assert r.status_code == 200
        assert "Tienda Doña Rosa" in [t["nombre"] for t in r.json()], q
    t = c.get(f"{API}/tiendas", params={"q": "rosa"}).json()[0]
    assert t["abierta"] is True and t["id"] == 7


def test_ac_074_sin_coincidencias_lista_vacia(como, tienda_cliente):
    r = como(CLIENTE).get(f"{API}/tiendas", params={"q": "ferretería"})
    assert r.status_code == 200 and r.json() == []


@pytest.mark.parametrize("q", ["", "   ", "%%%", None])
def test_cl_07_busqueda_de_tiendas_invalida(como, tienda_cliente, q):
    r = como(CLIENTE).get(f"{API}/tiendas", params={} if q is None else {"q": q})
    assert r.status_code == 422 and r.json()["code"] == "BUSQUEDA_INVALIDA"


def test_ac_034_cliente_sin_registro_ve_el_catalogo(como, tienda_cliente):
    """El cliente 900 no tiene rol ni datos: igual ve tienda, categorías y productos activos."""
    c = como(CLIENTE)
    info = c.get(f"{API}/tiendas/7").json()
    assert info["nombre"] == "Tienda Doña Rosa" and info["recogida"] and info["domicilio"]
    assert info["pedido_minimo"] == 20000 and info["zonas"] == [{"id": 1, "nombre": "Norte", "tarifa": 5000}]
    productos = c.get(f"{API}/tiendas/7/productos").json()
    assert [p["nombre"] for p in productos] == ["Arroz", "Pan", "Leche"]  # Queso inactivo no aparece


def test_api_exige_initdata(client, tienda_cliente):
    r = client.get(f"{API}/tiendas", params={"q": "rosa"})
    assert r.status_code == 401 and r.json()["code"] == "AUTH_REQUIRED"


def test_tienda_cerrada_informa_proximo_horario(como, tienda_cliente, reloj):
    reloj(datetime(2026, 12, 6, 9, 0))  # domingo: no atiende
    info = como(CLIENTE).get(f"{API}/tiendas/7").json()
    assert info["abierta"] is False and info["proximo_horario"] == "mañana de 08:00 a 18:00"


# ================================================================ RF-015 categorías

def test_ac_035_categoria_muestra_solo_sus_productos(como, tienda_cliente):
    c = como(CLIENTE)
    cats = c.get(f"{API}/tiendas/7/categorias").json()
    assert [x["nombre"] for x in cats] == ["Granos", "Lácteos", "Aseo"]
    assert [p["nombre"] for p in c.get(f"{API}/tiendas/7/productos", params={"categoria": 1}).json()] == ["Arroz", "Pan"]
    assert [p["nombre"] for p in c.get(f"{API}/tiendas/7/productos", params={"categoria": 2}).json()] == ["Leche"]


def test_ac_075_categoria_sin_productos_activos(como, tienda_cliente):
    c = como(CLIENTE)
    aseo = next(x for x in c.get(f"{API}/tiendas/7/categorias").json() if x["nombre"] == "Aseo")
    assert aseo["tiene_productos"] is False
    r = c.get(f"{API}/tiendas/7/productos", params={"categoria": 3})
    assert r.status_code == 200 and r.json() == []


def test_categoria_de_otra_tienda_no_encontrada(como, tienda_cliente):
    r = como(CLIENTE).get(f"{API}/tiendas/7/productos", params={"categoria": 9})
    assert r.status_code == 404 and r.json()["code"] == "CATEGORIA_NO_ENCONTRADA"


# ================================================================ RF-016 búsqueda

def test_ac_036_buscar_productos_por_nombre(como, tienda_cliente):
    c = como(CLIENTE)
    assert [p["nombre"] for p in c.get(f"{API}/tiendas/7/productos", params={"q": "ARR"}).json()] == ["Arroz"]
    # Búsqueda aislada por tienda: el café es de la tienda 8.
    assert c.get(f"{API}/tiendas/7/productos", params={"q": "café"}).json() == []


def test_ac_037_busqueda_sin_resultados(como, tienda_cliente):
    r = como(CLIENTE).get(f"{API}/tiendas/7/productos", params={"q": "jabón"})
    assert r.status_code == 200 and r.json() == []


def test_cl_07_busqueda_de_productos_invalida(como, tienda_cliente):
    r = como(CLIENTE).get(f"{API}/tiendas/7/productos", params={"q": "  ** "})
    assert r.status_code == 422 and r.json()["code"] == "BUSQUEDA_INVALIDA"


# ================================================================ RF-017 detalle

def test_ac_038_detalle_con_foto_precio_promocion_y_disponibilidad(como, tienda_cliente):
    d = como(CLIENTE).get(f"{API}/productos/1").json()
    assert d["nombre"] == "Arroz" and d["descripcion"] == "desc" and d["precio"] == 4500
    assert d["precio_final"] == 4500 and d["promocion"] is None  # sin promociones hasta el lote 6
    assert d["disponible"] and d["agregable"] and d["max_cantidad"] == 10 and d["categoria"] == "Granos"
    assert d["foto_url"].startswith("/api/v1/productos/1/foto")


def test_ac_076_agotado_visible_y_no_agregable(como, tienda_cliente):
    c = como(CLIENTE)
    d = c.get(f"{API}/productos/3").json()
    assert d["disponible"] is False and d["agregable"] is False and "agotado" in d["mensaje_disponibilidad"].lower()
    r = c.post(f"{API}/tiendas/7/carrito/items", json={"producto_id": 3, "cantidad": 1})
    assert r.status_code == 409 and r.json()["code"] == "PRODUCTO_AGOTADO"


def test_detalle_de_producto_inactivo_no_existe(como, tienda_cliente):
    r = como(CLIENTE).get(f"{API}/productos/4")
    assert r.status_code == 404


def test_foto_se_descarga_de_telegram_y_se_cachea(client, tienda_cliente, mock_bot):
    fotos_service._cache.clear()
    archivo = MagicMock(file_path="photos/file_1.jpg")
    archivo.download_as_bytearray = AsyncMock(return_value=bytearray(b"\xff\xd8JPEG"))
    mock_bot.bot = MagicMock()
    mock_bot.bot.get_file = AsyncMock(return_value=archivo)
    for _ in range(2):
        r = client.get(f"{API}/productos/1/foto")  # pública: la usa <img src>
        assert r.status_code == 200 and r.content == b"\xff\xd8JPEG" and r.headers["content-type"] == "image/jpeg"
    mock_bot.bot.get_file.assert_awaited_once_with("F")
    assert client.get(f"{API}/productos/4/foto").status_code == 404  # inactivo: no se expone
    fotos_service._cache.clear()
