"""RF-018: carrito por usuario y tienda (AC-039, AC-040, AC-077), sin reservar existencias."""
from datetime import timedelta

from app.models.catalogo import Producto
from app.models.pedido import Carrito, ItemCarrito, utc_ahora

CLIENTE, OTRO = 900, 901
URL = "/api/v1/tiendas/7/carrito"


def _agregar(c, producto_id, cantidad=1, tienda=7):
    return c.post(f"/api/v1/tiendas/{tienda}/carrito/items", json={"producto_id": producto_id, "cantidad": cantidad})


def test_ac_039_agregar_y_sumar_cantidades(como, tienda_cliente):
    c = como(CLIENTE)
    assert c.get(URL).json()["items"] == []
    _agregar(c, 1, 2)
    r = _agregar(c, 1, 3)
    assert r.status_code == 200
    carrito = r.json()
    assert [(i["nombre"], i["cantidad"], i["subtotal"]) for i in carrito["items"]] == [("Arroz", 5, 22500)]
    _agregar(c, 2, 4)
    carrito = c.get(URL).json()
    assert carrito["cantidad_items"] == 9 and carrito["subtotal"] == 24500 and carrito["puede_continuar"]


def test_cambiar_cantidad_y_quitar(como, tienda_cliente):
    c = como(CLIENTE)
    _agregar(c, 1, 2)
    _agregar(c, 2, 1)
    r = c.put(f"{URL}/items/1", json={"cantidad": 7})
    assert r.status_code == 200 and r.json()["items"][0]["cantidad"] == 7
    r = c.put(f"{URL}/items/2", json={"cantidad": 0})  # 0 = quitar
    assert [i["producto_id"] for i in r.json()["items"]] == [1]
    r = c.delete(f"{URL}/items/1")
    assert r.json()["items"] == []
    assert c.delete(f"{URL}/items/1").status_code == 404


def test_ac_040_agotado_rechazado(como, tienda_cliente):
    r = _agregar(como(CLIENTE), 3)
    assert r.status_code == 409 and r.json()["code"] == "PRODUCTO_AGOTADO" and "agotado" in r.json()["message"]


def test_ac_040_supera_existencias_rechazado(como, tienda_cliente):
    c = como(CLIENTE)
    r = _agregar(c, 1, 11)
    assert r.status_code == 409 and r.json()["code"] == "EXISTENCIAS_INSUFICIENTES"
    assert "Solo hay 10" in r.json()["message"]
    _agregar(c, 1, 8)
    assert _agregar(c, 1, 3).status_code == 409             # 8 + 3 > 10
    assert c.put(f"{URL}/items/1", json={"cantidad": 11}).status_code == 409
    assert c.get(URL).json()["items"][0]["cantidad"] == 8   # sin cambios


def test_cantidad_invalida(como, tienda_cliente):
    c = como(CLIENTE)
    for cantidad in (0, -2):
        r = _agregar(c, 1, cantidad)
        assert r.status_code == 422 and r.json()["code"] == "CANTIDAD_INVALIDA"


def test_carrito_no_reserva_existencias(como, tienda_cliente):
    """Dos clientes pueden tener 10 kg de arroz cada uno: las existencias no cambian."""
    assert _agregar(como(CLIENTE), 1, 10).status_code == 200
    assert _agregar(como(OTRO), 1, 10).status_code == 200
    tienda_cliente.expire_all()
    assert tienda_cliente.get(Producto, 1).existencias == 10


def test_producto_que_se_agota_queda_marcado_en_el_carrito(como, tienda_cliente):
    c = como(CLIENTE)
    _agregar(c, 1, 5)
    p = tienda_cliente.get(Producto, 1)
    p.existencias = 3
    tienda_cliente.commit()
    carrito = c.get(URL).json()
    assert carrito["items"][0]["problema"] == "Solo quedan 3 kg" and carrito["puede_continuar"] is False
    assert c.put(f"{URL}/items/1", json={"cantidad": 3}).json()["puede_continuar"] is True  # bajar sí se permite


def test_ac_077_carrito_se_vacia_tras_24h_sin_actividad(como, tienda_cliente):
    c = como(CLIENTE)
    _agregar(c, 1, 2)
    carrito = tienda_cliente.query(Carrito).one()
    carrito.actualizado_en = utc_ahora() - timedelta(hours=24, minutes=1)
    tienda_cliente.commit()
    r = c.get(URL).json()
    assert r["items"] == [] and r["expirado"] is True and "24 horas" in r["mensaje_expirado"]
    assert tienda_cliente.query(ItemCarrito).count() == 0
    assert c.get(URL).json()["expirado"] is False  # se informa una sola vez


def test_ac_077_carrito_con_actividad_reciente_se_conserva(como, tienda_cliente):
    c = como(CLIENTE)
    _agregar(c, 1, 2)
    carrito = tienda_cliente.query(Carrito).one()
    carrito.actualizado_en = utc_ahora() - timedelta(hours=23)
    tienda_cliente.commit()
    _agregar(c, 2, 1)  # actividad: renueva el plazo
    tienda_cliente.expire_all()
    assert utc_ahora() - tienda_cliente.query(Carrito).one().actualizado_en < timedelta(minutes=1)
    assert len(c.get(URL).json()["items"]) == 2


def test_aislamiento_carrito_por_usuario_y_tienda(como, tienda_cliente):
    c = como(CLIENTE)
    _agregar(c, 1, 1)
    # Producto de la tienda 8 en el carrito de la tienda 7: no existe para esta tienda.
    r = _agregar(c, 5, 1)
    assert r.status_code == 404 and r.json()["code"] == "PRODUCTO_NO_ENCONTRADO"
    # Cada tienda tiene su propio carrito (D-12).
    _agregar(c, 5, 1, tienda=8)
    assert [i["nombre"] for i in c.get("/api/v1/tiendas/8/carrito").json()["items"]] == ["Café"]
    assert [i["nombre"] for i in c.get(URL).json()["items"]] == ["Arroz"]
    # Otro cliente no ve ni modifica el carrito del primero.
    otro = como(OTRO)
    assert otro.get(URL).json()["items"] == []
    assert otro.delete(f"{URL}/items/1").status_code == 404
    assert [i["nombre"] for i in como(CLIENTE).get(URL).json()["items"]] == ["Arroz"]


def test_tienda_inexistente(como, tienda_cliente):
    r = como(CLIENTE).get("/api/v1/tiendas/999/carrito")
    assert r.status_code == 404 and r.json()["code"] == "TIENDA_NO_ENCONTRADA"
