"""HU-07 / RF-007 (AC-019 a AC-021) y HU-08 / RF-008 (AC-022 a AC-024, AC-068): productos."""
import pytest
from fastapi import HTTPException

from app.models.catalogo import Producto, ProductoCambio
from app.models.tienda import Categoria, Tienda
from app.schemas.catalogo import ProductoCreate, ProductoUpdate
from app.services.catalogo_service import (
    activar_producto, actualizar_producto, desactivar_producto, registrar_producto,
)
from app.services.inventario_service import catalogo_tienda
from tests.bot_helpers import _callback, _foto, _texto, ultimo

T = 7


@pytest.fixture
def cats(tienda_admin):
    tienda_admin.add_all([Categoria(id=1, tienda_id=T, nombre="Granos", orden=1),
                          Categoria(id=2, tienda_id=T, nombre="Lácteos", orden=2)])
    tienda_admin.commit()
    return tienda_admin


def _datos(**k):
    base = dict(nombre="Arroz", descripcion="Arroz blanco", categoria_id=1, unidad="kg", precio=4500, foto_file_id="F1")
    return ProductoCreate(**{**base, **k})


def _producto(db, **k):
    return registrar_producto(db, T, 1, _datos(**k))


def _code(exc_info):
    return exc_info.value.detail["code"]


# ================================================================ HU-07 servicio

def test_ac_019_registra_producto_activo_en_catalogo(cats):
    p = _producto(cats)
    assert (p.nombre, p.unidad, p.precio, p.foto_file_id, p.categoria_id) == ("Arroz", "kg", 4500, "F1", 1)
    assert p.activo and p.modo_inventario == "SIMPLE" and p.disponible
    assert [x.id for x in catalogo_tienda(cats, T)] == [p.id]


@pytest.mark.parametrize("precio", [0, -1, -4500])
def test_ac_020_precio_menor_o_igual_a_cero_rechazado(cats, precio):
    with pytest.raises(HTTPException) as e:
        _producto(cats, precio=precio)
    assert e.value.status_code == 422 and _code(e) == "PRECIO_INVALIDO"
    assert "mayor a cero" in e.value.detail["message"]
    assert cats.query(Producto).count() == 0


@pytest.mark.parametrize("nombre,unidad", [("Arroz", "kg"), ("ARROZ", "KG"), ("  arroz ", "kg ")])
def test_ac_021_duplicado_nombre_y_unidad_rechazado(cats, nombre, unidad):
    _producto(cats)
    with pytest.raises(HTTPException) as e:
        _producto(cats, nombre=nombre, unidad=unidad)
    assert e.value.status_code == 409 and _code(e) == "PRODUCTO_DUPLICADO"
    assert "ya está registrado" in e.value.detail["message"]
    assert cats.query(Producto).count() == 1


def test_ac_021_mismo_nombre_otra_unidad_permitido(cats):
    _producto(cats)
    _producto(cats, unidad="libra")
    assert cats.query(Producto).count() == 2


def test_registro_exige_categoria_de_la_tienda_y_foto(cats):
    cats.add(Tienda(id=8, nombre="Otra", direccion="X", telefono="1234567", categoria="C"))
    cats.add(Categoria(id=99, tienda_id=8, nombre="Ajena", orden=0))
    cats.commit()
    with pytest.raises(HTTPException) as e:
        _producto(cats, categoria_id=99)
    assert _code(e) == "CATEGORIA_NO_ENCONTRADA"
    with pytest.raises(HTTPException) as e:
        _producto(cats, foto_file_id="   ")
    assert _code(e) == "FOTO_REQUERIDA"


def test_registro_sin_permiso_catalogo_denegado(cats, agregar_empleado):
    agregar_empleado(disponibilidad=True)
    with pytest.raises(HTTPException) as e:
        registrar_producto(cats, T, 2, _datos())
    assert e.value.status_code == 403


def test_api_registro_producto(auth_client, cats):
    url = f"/api/v1/tiendas/{T}/productos"
    body = _datos().model_dump()
    r = auth_client.post(url, json=body)
    assert r.status_code == 201 and r.json()["disponible"] is True
    r = auth_client.post(url, json={**body, "nombre": "arroz"})
    assert r.status_code == 409 and r.json()["code"] == "PRODUCTO_DUPLICADO"
    r = auth_client.post(url, json={**body, "nombre": "Frijol", "precio": 0})
    assert r.status_code == 422 and r.json()["code"] == "PRECIO_INVALIDO"
    assert [p["nombre"] for p in auth_client.get(url).json()] == ["Arroz"]


# ================================================================ HU-08 servicio

def test_ac_022_edita_campos_y_registra_trazabilidad(cats):
    p = _producto(cats)
    actualizar_producto(cats, T, 1, p.id, ProductoUpdate(precio=5000, descripcion="Nuevo", categoria_id=2, foto_file_id="F2"))
    cats.refresh(p)
    assert (p.precio, p.descripcion, p.categoria_id, p.foto_file_id) == (5000, "Nuevo", 2, "F2")
    cambios = {c.campo: (c.valor_anterior, c.valor_nuevo, c.usuario_id) for c in cats.query(ProductoCambio).all()}
    assert cambios["precio"] == ("4500", "5000", 1)
    assert cambios["categoria_id"] == ("1", "2", 1)
    assert set(cambios) == {"precio", "descripcion", "categoria_id", "foto_file_id"}


def test_ac_023_desactivar_oculta_del_catalogo_y_conserva_registro(cats):
    p = _producto(cats)
    desactivar_producto(cats, T, 1, p.id)
    assert catalogo_tienda(cats, T) == []
    cats.refresh(p)
    assert p.activo is False and cats.query(Producto).count() == 1
    assert cats.query(ProductoCambio).filter_by(campo="activo").one().valor_nuevo == "False"
    activar_producto(cats, T, 1, p.id)
    assert [x.id for x in catalogo_tienda(cats, T)] == [p.id]


@pytest.mark.parametrize("cambio,code", [
    (dict(precio=0), "PRECIO_INVALIDO"),
    (dict(precio=-10), "PRECIO_INVALIDO"),
    (dict(nombre="FRIJOL"), "PRODUCTO_DUPLICADO"),
    (dict(nombre="frijol", unidad="KG"), "PRODUCTO_DUPLICADO"),
])
def test_ac_024_edicion_invalida_rechazada_sin_cambios(cats, cambio, code):
    p = _producto(cats)
    _producto(cats, nombre="Frijol")
    with pytest.raises(HTTPException) as e:
        actualizar_producto(cats, T, 1, p.id, ProductoUpdate(**cambio))
    assert _code(e) == code
    cats.refresh(p)
    assert (p.nombre, p.unidad, p.precio) == ("Arroz", "kg", 4500)
    assert cats.query(ProductoCambio).count() == 0


def test_editar_producto_de_otra_tienda_no_encontrado(cats):
    cats.add(Tienda(id=8, nombre="Otra", direccion="X", telefono="1234567", categoria="C"))
    cats.commit()
    p = _producto(cats)
    with pytest.raises(HTTPException) as e:
        actualizar_producto(cats, 8, 1, p.id, ProductoUpdate(precio=1))
    assert e.value.status_code == 403  # sin rol en la tienda 8


# ================================================================ bot

def _registrar_en_bot(process, nombre="Leche", unidad_btn="prod_uni_4", precio="3.200", foto="FOTO_LECHE"):
    process(_callback(f"prod_nuevo_{T}"))
    process(_texto(nombre))
    process(_callback(unidad_btn))           # litro
    process(_texto("Leche entera"))
    process(_callback("prod_cat_2"))         # Lácteos
    process(_texto(precio))
    process(_foto(foto))


def test_ac_019_bot_registro_completo_con_foto(bot_env, cats):
    app, process, api = bot_env
    _registrar_en_bot(process)
    texto, botones = ultimo(api)
    assert "Resumen" in texto and "Leche" in texto and "litro" in texto and "$3.200" in texto and "Lácteos" in texto
    assert botones == ["prod_confirmar", "prod_cancelar"]
    assert cats.query(Producto).count() == 0  # nada se guarda antes de confirmar
    process(_callback("prod_confirmar"))
    texto, botones = ultimo(api)
    assert texto.startswith("✅") and "Leche" in texto
    p = cats.query(Producto).one()
    assert (p.unidad, p.precio, p.foto_file_id, p.categoria_id, p.activo) == ("litro", 3200, "FOTO_LECHE", 2, True)
    assert f"inv_modo_{T}_{p.id}" in botones


def test_bot_categorias_se_eligen_con_botones(bot_env, cats):
    app, process, api = bot_env
    process(_callback(f"prod_nuevo_{T}"))
    process(_texto("Queso"))
    process(_texto("bloque 500 g"))  # unidad escrita a mano
    process(_texto("Queso campesino"))
    texto, botones = ultimo(api)
    assert "categoría" in texto and botones[:2] == ["prod_cat_1", "prod_cat_2"]


def test_bot_sin_categorias_pide_crearlas(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"prod_nuevo_{T}"))
    texto, botones = ultimo(api)
    assert "primero crea" in texto and f"conf_categorias_{T}" in botones


@pytest.mark.parametrize("precio", ["0", "-500"])
def test_ac_020_bot_precio_invalido_se_pide_de_nuevo(bot_env, cats, precio):
    app, process, api = bot_env
    _registrar_en_bot(process, precio=precio)
    texto, _ = ultimo(api)
    assert "mayor a cero" in texto and "Escribe el precio" in texto
    process(_texto("2500"))                  # sigue en el paso del precio
    assert "foto" in ultimo(api)[0]


def test_ac_021_bot_duplicado_avisa_y_pide_otro_nombre(bot_env, cats):
    app, process, api = bot_env
    _producto(cats, nombre="Leche", unidad="litro", categoria_id=2)
    process(_callback(f"prod_nuevo_{T}"))
    process(_texto("LECHE"))
    process(_callback("prod_uni_4"))
    texto, _ = ultimo(api)
    assert "ya está registrado" in texto and "otro nombre" in texto and "{" not in texto
    process(_texto("Leche deslactosada"))
    process(_callback("prod_uni_4"))
    assert "descripción" in ultimo(api)[0]


def test_bot_foto_obligatoria(bot_env, cats):
    app, process, api = bot_env
    process(_callback(f"prod_nuevo_{T}"))
    process(_texto("Yogur"))
    process(_callback("prod_uni_0"))
    process(_texto("Yogur fresa"))
    process(_callback("prod_cat_2"))
    process(_texto("1500"))
    process(_texto("no tengo foto"))
    assert "Envía una fotografía" in ultimo(api)[0]
    assert cats.query(Producto).count() == 0


def test_ac_068_bot_cambio_de_precio_requiere_confirmacion(bot_env, cats):
    app, process, api = bot_env
    p = _producto(cats)
    process(_callback(f"prod_ed_{T}_{p.id}_precio"))
    process(_texto("0"))
    assert "mayor a cero" in ultimo(api)[0]          # AC-024 en el bot
    process(_texto("5.200"))
    texto, botones = ultimo(api)
    assert "Precio anterior: $4.500" in texto and "Precio nuevo: $5.200" in texto
    assert botones == ["pe_confirmar", "pe_cancelar"]
    cats.refresh(p)
    assert p.precio == 4500                           # aún sin aplicar
    process(_callback("pe_cancelar"))
    cats.refresh(p)
    assert p.precio == 4500 and "no se modificó" in ultimo(api)[0]

    process(_callback(f"prod_ed_{T}_{p.id}_precio"))
    process(_texto("5200"))
    process(_callback("pe_confirmar"))
    cats.refresh(p)
    assert p.precio == 5200 and ultimo(api)[0].startswith("✅")


def test_ac_068_bot_desactivar_muestra_efecto_y_confirma(bot_env, cats):
    app, process, api = bot_env
    p = _producto(cats)
    process(_callback(f"prod_ver_{T}_{p.id}"))
    assert f"prod_des_{T}_{p.id}" in ultimo(api)[1]
    process(_callback(f"prod_des_{T}_{p.id}"))
    texto, botones = ultimo(api)
    assert "dejará de mostrarse" in texto and botones == [f"prod_desconf_{T}_{p.id}", f"prod_ver_{T}_{p.id}"]
    process(_callback(f"prod_ver_{T}_{p.id}"))       # Cancelar
    cats.refresh(p)
    assert p.activo
    process(_callback(f"prod_des_{T}_{p.id}"))
    process(_callback(f"prod_desconf_{T}_{p.id}"))
    cats.refresh(p)
    assert p.activo is False and "desactivado" in ultimo(api)[0]
    process(_callback(f"prod_ver_{T}_{p.id}"))
    assert "Inactivo" in ultimo(api)[0] and f"prod_act_{T}_{p.id}" in ultimo(api)[1]


def test_ac_022_bot_editar_campos(bot_env, cats):
    app, process, api = bot_env
    p = _producto(cats)
    process(_callback(f"prod_ed_{T}_{p.id}_descripcion"))
    process(_texto("Arroz premium"))
    process(_callback(f"prod_ed_{T}_{p.id}_categoria"))
    assert "pe_cat_2" in ultimo(api)[1]
    process(_callback("pe_cat_2"))
    process(_callback(f"prod_ed_{T}_{p.id}_unidad"))
    process(_callback("pe_uni_3"))                    # lb
    process(_callback(f"prod_ed_{T}_{p.id}_foto"))
    process(_foto("FOTO_NUEVA"))
    cats.refresh(p)
    assert (p.descripcion, p.categoria_id, p.unidad, p.foto_file_id) == ("Arroz premium", 2, "lb", "FOTO_NUEVA")
    assert cats.query(ProductoCambio).count() == 4


def test_ac_024_bot_nombre_duplicado_muestra_regla(bot_env, cats):
    app, process, api = bot_env
    p = _producto(cats)
    _producto(cats, nombre="Frijol")
    process(_callback(f"prod_ed_{T}_{p.id}_nombre"))
    process(_texto("frijol"))
    texto, _ = ultimo(api)
    assert "ya está registrado" in texto and "Intenta de nuevo" in texto
    cats.refresh(p)
    assert p.nombre == "Arroz"


def test_bot_listado_de_productos(bot_env, cats):
    app, process, api = bot_env
    a = _producto(cats)
    b = _producto(cats, nombre="Frijol")
    desactivar_producto(cats, T, 1, b.id)
    process(_callback(f"conf_productos_{T}"))
    texto, botones = ultimo(api)
    assert botones[0] == f"prod_nuevo_{T}"
    assert f"prod_ver_{T}_{a.id}" in botones and f"prod_ver_{T}_{b.id}" in botones
    labels = [b.text for fila in api["log"][-1]["reply_markup"].inline_keyboard for b in fila]
    assert any(l.startswith("🟢 Arroz") and "$4.500" in l for l in labels)
    assert any(l.startswith("⚫ Frijol") for l in labels)
