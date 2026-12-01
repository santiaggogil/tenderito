"""Lote 6 · HU-12 / RF-012 (AC-029, AC-030, AC-072) y HU-13 / RF-013 (AC-031, AC-032, AC-073)."""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.models.catalogo import Producto
from app.models.pedido import ItemPedido, Pedido
from app.models.promocion import PORCENTAJE, PRECIO_ESPECIAL, Promocion
from app.services import promociones_service as ps
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto

T, ADMIN, CLIENTE = 7, 1, 900
HOY = date(2026, 11, 30)          # el reloj de las pruebas: lunes 30/11/2026 10:00
API = "/api/v1/tiendas/7"
RECOGIDA = dict(modalidad="RECOGIDA", medio_pago="EFECTIVO", nombre="Ana", telefono="3001234567")


def crear(db, tipo=PORCENTAJE, valor=10, producto_id=1, categoria_id=None, inicio=HOY, fin=HOY, **condiciones):
    return ps.crear_promocion(db, T, ADMIN, tipo, valor, inicio, fin, producto_id=None if categoria_id else producto_id,
                              categoria_id=categoria_id, **condiciones)


def _p(db, pid=1) -> Producto:
    return db.get(Producto, pid)


def _code(e):
    return e.value.detail["code"]


def _esperado(r):
    return {"items": [{k: i[k] for k in ("producto_id", "cantidad", "precio_unitario", "descuento")} for i in r["items"]],
            "costo_domicilio": r["costo_domicilio"], "total": r["total"]}


# ================================================================ AC-072 validaciones

@pytest.mark.parametrize("tipo,valor,inicio,fin,code", [
    (PORCENTAJE, 0, HOY, HOY, "PORCENTAJE_INVALIDO"),
    (PORCENTAJE, 101, HOY, HOY, "PORCENTAJE_INVALIDO"),
    (PRECIO_ESPECIAL, 0, HOY, HOY, "PRECIO_INVALIDO"),
    (PORCENTAJE, 10, date(2026, 12, 5), date(2026, 12, 1), "VIGENCIA_INVALIDA"),
    ("2X1", 10, HOY, HOY, "TIPO_INVALIDO"),
])
def test_ac_072_datos_invalidos_se_rechazan(tienda_cliente, tipo, valor, inicio, fin, code):
    with pytest.raises(HTTPException) as e:
        crear(tienda_cliente, tipo=tipo, valor=valor, inicio=inicio, fin=fin)
    assert e.value.status_code == 422 and _code(e) == code
    assert tienda_cliente.query(Promocion).count() == 0


def test_ac_072_limites_validos_y_alcance(tienda_cliente):
    db = tienda_cliente
    assert crear(db, valor=1).id and crear(db, valor=100).id                          # 1 y 100 son válidos
    with pytest.raises(HTTPException) as e:
        crear(db, producto_id=5)                                                    # producto de otra tienda
    assert _code(e) == "PRODUCTO_NO_ENCONTRADO"
    with pytest.raises(HTTPException) as e:
        crear(db, categoria_id=9)                                                   # categoría de otra tienda
    assert _code(e) == "CATEGORIA_NO_ENCONTRADA"
    with pytest.raises(HTTPException) as e:
        ps.crear_promocion(db, T, ADMIN, PORCENTAJE, 10, HOY, HOY)                    # sin alcance
    assert _code(e) == "ALCANCE_INVALIDO"
    with pytest.raises(HTTPException) as e:
        crear(db, cantidad_minima=0)
    assert _code(e) == "CONDICION_INVALIDA"


def test_solo_el_administrador_gestiona_promociones(tienda_cliente, agregar_empleado):
    agregar_empleado(catalogo=True, pedidos=True, disponibilidad=True)
    with pytest.raises(HTTPException) as e:
        ps.crear_promocion(tienda_cliente, T, 2, PORCENTAJE, 10, HOY, HOY, producto_id=1)
    assert e.value.status_code == 403


# ================================================================ AC-029 vigencia

def test_ac_029_se_aplica_durante_la_vigencia(tienda_cliente, reloj, como):
    db = tienda_cliente
    crear(db, valor=10, inicio=date(2026, 12, 1), fin=date(2026, 12, 3))              # programada
    c = como(CLIENTE)
    assert c.get("/api/v1/productos/1").json()["precio_final"] == 4500
    reloj(datetime(2026, 12, 1, 9, 0))                                                # empieza
    d = c.get("/api/v1/productos/1").json()
    assert (d["precio"], d["precio_final"], d["promocion"]) == (4500, 4050, "-10%")
    assert d["promociones"] == ["-10%"]
    reloj(datetime(2026, 12, 3, 23, 0))                                               # último día incluido
    assert c.get("/api/v1/productos/1").json()["precio_final"] == 4050
    reloj(datetime(2026, 12, 4, 0, 1))                                                # vencida
    assert c.get("/api/v1/productos/1").json()["precio_final"] == 4500


def test_promocion_de_categoria_aplica_a_sus_productos(tienda_cliente, como):
    crear(tienda_cliente, valor=20, categoria_id=1)                                   # Granos: Arroz y Pan
    productos = {p["nombre"]: p for p in como(CLIENTE).get(f"{API}/productos").json()}
    assert productos["Arroz"]["precio_final"] == 3600 and productos["Pan"]["precio_final"] == 400
    assert productos["Leche"]["precio_final"] == 3200                                 # otra categoría


def test_precio_especial(tienda_cliente):
    crear(tienda_cliente, tipo=PRECIO_ESPECIAL, valor=4000)
    assert ps.calcular_promocion(tienda_cliente, _p(tienda_cliente)).descuento_unitario == 500
    crear(tienda_cliente, tipo=PRECIO_ESPECIAL, valor=600, producto_id=2)             # mayor que el precio ($500)
    assert ps.calcular_promocion(tienda_cliente, _p(tienda_cliente, 2)).descuento_unitario == 0


# ================================================================ AC-030 condiciones

def test_ac_030_cantidad_minima(tienda_cliente, como):
    db = tienda_cliente
    crear(db, valor=10, cantidad_minima=3)
    assert ps.calcular_promocion(db, _p(db), 2).descuento_unitario == 0
    assert ps.calcular_promocion(db, _p(db), 3).descuento_unitario == 450
    c = como(CLIENTE)
    r = c.post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 2}).json()
    assert r["descuento"] == 0
    r = c.post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 1}).json()
    assert r["items"][0]["descuento"] == 1350 and r["descuento"] == 1350 and r["total"] == 13500 - 1350
    # En el detalle se informa la promoción condicionada, pero el precio unitario no cambia.
    d = c.get("/api/v1/productos/1").json()
    assert d["precio_final"] == 4500 and d["promociones"] == ["-10% (desde 3 unidades)"]


def test_ac_030_valor_minimo_del_pedido(tienda_cliente, como):
    db = tienda_cliente
    crear(db, valor=50, producto_id=2, valor_minimo_pedido=20000)                     # Pan a mitad de precio
    c = como(CLIENTE)
    r = c.post(f"{API}/carrito/items", json={"producto_id": 2, "cantidad": 2}).json()
    assert r["descuento"] == 0                                                        # subtotal $1.000
    r = c.post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 5}).json()  # + $22.500
    pan = next(i for i in r["items"] if i["producto_id"] == 2)
    assert pan["descuento"] == 500 and r["descuento"] == 500
    assert ps.calcular_promocion(db, _p(db, 2), 2).descuento_unitario == 0            # sin subtotal no aplica


# ================================================================ AC-032 superpuestas

def test_ac_032_varias_aplicables_solo_la_de_mayor_beneficio(tienda_cliente, como):
    db = tienda_cliente
    crear(db, valor=10)                                                               # -450
    mejor = crear(db, valor=20, categoria_id=1)                                       # -900  ← mejor
    crear(db, tipo=PRECIO_ESPECIAL, valor=4000)                                       # -500
    crear(db, valor=50, cantidad_minima=10)                                           # mejor, pero no cumple
    r = ps.calcular_promocion(db, _p(db), 4)
    assert (r.descuento_unitario, r.promocion_id) == (900, mejor.id)
    carrito = como(CLIENTE).post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 4}).json()
    assert carrito["descuento"] == 3600                                               # no se acumulan (≠ 4*1850)
    # Con 10 unidades se cumple la condición y gana el 50 %.
    assert ps.calcular_promocion(db, _p(db), 10).descuento_unitario == 2250


# ================================================================ pedido: descuentos y revalidación (D-20)

def test_descuento_por_item_y_total_en_el_pedido(tienda_cliente, como, notificaciones):
    db = tienda_cliente
    crear(db, valor=10)
    c = como(CLIENTE)
    c.post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 2})
    c.post(f"{API}/carrito/items", json={"producto_id": 2, "cantidad": 2})
    pv = c.post(f"{API}/pedidos/previsualizar", json=RECOGIDA).json()["resumen"]
    assert (pv["subtotal"], pv["descuento"], pv["total"]) == (10000, 900, 9100)
    assert pv["items"][0]["promocion"] == "-10%" and pv["items"][0]["descuento"] == 900
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": _esperado(pv)})
    assert r.status_code == 201 and r.json()["descuento"] == 900
    pedido = db.query(Pedido).one()
    assert (pedido.subtotal, pedido.descuento, pedido.total) == (10000, 900, 9100)
    assert {i.nombre: i.descuento for i in db.query(ItemPedido)} == {"Arroz": 900, "Pan": 0}


def test_d20_cambio_de_promocion_al_confirmar_se_informa(tienda_cliente, como, notificaciones):
    db = tienda_cliente
    promo = crear(db, valor=10)
    c = como(CLIENTE)
    c.post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 2})
    pv = c.post(f"{API}/pedidos/previsualizar", json=RECOGIDA).json()["resumen"]
    ps.desactivar_promocion(db, T, ADMIN, promo.id)                                   # cambia mientras revisa
    r = c.post(f"{API}/pedidos", json={**RECOGIDA, "acepta_autorizacion": True, "esperado": _esperado(pv)})
    assert r.status_code == 409 and r.json()["code"] == "PEDIDO_CAMBIOS"
    assert r.json()["cambios"][0]["tipo"] == "PROMOCION" and r.json()["resumen"]["descuento"] == 0
    assert db.query(Pedido).count() == 0


# ================================================================ AC-031 / AC-073 gestión

def test_ac_031_editar_valor_vigencia_y_condiciones(tienda_cliente):
    db = tienda_cliente
    promo = crear(db, valor=10)
    p = ps.actualizar_promocion(db, T, ADMIN, promo.id, {"valor": 15, "fin": date(2026, 12, 10)})
    assert (p["valor"], p["fin"]) == (15, date(2026, 12, 10))
    p = ps.actualizar_promocion(db, T, ADMIN, promo.id, {"cantidad_minima": 2})
    assert p["descripcion"] == "-15% (desde 2 unidades)"
    with pytest.raises(HTTPException) as e:                                          # AC-072 también al editar
        ps.actualizar_promocion(db, T, ADMIN, promo.id, {"valor": 150})
    assert _code(e) == "PORCENTAJE_INVALIDO"
    with pytest.raises(HTTPException) as e:
        ps.actualizar_promocion(db, T, ADMIN, promo.id, {"fin": date(2026, 11, 1)})
    assert _code(e) == "VIGENCIA_INVALIDA"


def test_lista_con_estados(tienda_cliente):
    db = tienda_cliente
    crear(db, valor=10)
    crear(db, valor=5, inicio=date(2026, 12, 2), fin=date(2026, 12, 5))
    crear(db, valor=5, inicio=date(2026, 11, 1), fin=date(2026, 11, 2))
    desactivada = crear(db, valor=7)
    ps.desactivar_promocion(db, T, ADMIN, desactivada.id)
    assert [p["estado"] for p in ps.listar_promociones(db, T, ADMIN)] == ["VIGENTE", "PROGRAMADA", "VENCIDA", "INACTIVA"]


def test_ac_073_desactivar_deja_de_aplicar(tienda_cliente):
    db = tienda_cliente
    promo = crear(db, valor=10)
    ps.desactivar_promocion(db, T, ADMIN, promo.id)
    assert ps.calcular_promocion(db, _p(db)).descuento_unitario == 0
    with pytest.raises(HTTPException) as e:
        ps.desactivar_promocion(db, T, ADMIN, promo.id)
    assert _code(e) == "PROMOCION_INACTIVA"


# ================================================================ bot

def test_bot_crear_promocion_completa(bot_env, tienda_cliente):
    db = tienda_cliente
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    assert f"conf_promos_{T}" in [b.callback_data for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    process(_callback(f"conf_promos_{T}"))
    process(_callback(f"promo_nueva_{T}"))
    process(_callback("pr_tipo_PORCENTAJE"))
    process(_callback("pr_alc_CATEGORIA"))
    process(_callback("pr_obj_1"))
    process(_texto("150"))
    assert "entre 1 y 100" in api["log"][-1]["text"]                                  # AC-072
    process(_texto("15"))
    process(_texto("05/12/2026 - 01/12/2026"))
    assert "anterior a la de inicio" in api["log"][-1]["text"]                         # AC-072
    process(_texto("30/11/2026 - 31/12/2026"))
    process(_callback("pr_cond_CANT"))
    process(_texto("2"))
    texto = api["log"][-1]["text"]
    assert "15% de descuento" in texto and "categoría Granos" in texto and "cantidad mínima 2" in texto
    assert db.query(Promocion).count() == 0                                           # aún sin confirmar
    process(_callback("pr_ok"))
    promo = db.query(Promocion).one()
    assert (promo.tipo, promo.valor, promo.categoria_id, promo.cantidad_minima) == (PORCENTAJE, 15, 1, 2)
    assert "Ya se está aplicando" in api["log"][-1]["text"]


def test_bot_editar_y_desactivar_con_confirmacion(bot_env, tienda_cliente):
    db = tienda_cliente
    promo = crear(db, valor=10)
    app, process, api = bot_env
    process(_callback(f"promo_ed_{T}_{promo.id}_valor"))
    process(_texto("25"))
    assert "Promoción actualizada" in api["log"][-1]["text"]
    db.expire_all()
    assert db.get(Promocion, promo.id).valor == 25
    process(_callback(f"promo_des_{T}_{promo.id}"))
    assert "deja de aplicarse" in api["log"][-1]["text"]                               # AC-073: resumen
    process(_callback(f"promo_ver_{T}_{promo.id}"))                                    # cancelar
    db.expire_all()
    assert db.get(Promocion, promo.id).activa is True
    process(_callback(f"promo_des_{T}_{promo.id}"))
    process(_callback(f"promo_desok_{T}_{promo.id}"))
    db.expire_all()
    assert db.get(Promocion, promo.id).activa is False


def test_bot_empleado_no_ve_promociones(bot_env, tienda_cliente, agregar_empleado):
    agregar_empleado(catalogo=True, pedidos=True, disponibilidad=True)
    app, process, api = bot_env
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    assert f"conf_promos_{T}" not in [b.callback_data for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    process(_callback(f"conf_promos_{T}", TG_EMPLEADO))
    assert "No tiene permisos" in api["log"][-1]["text"]
