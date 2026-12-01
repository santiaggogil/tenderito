"""HU-09 / RF-009 (AC-025, AC-069) y HU-10 / RF-010 (AC-026, AC-027, AC-070): inventario y disponibilidad."""
import pytest
from fastapi import HTTPException

from app.core.security import get_current_user
from app.models.catalogo import Producto, ProductoCambio
from app.models.tienda import Categoria
from app.schemas.catalogo import InventarioConfig, ProductoCreate
from app.services.catalogo_service import desactivar_producto, registrar_producto
from app.services.inventario_service import (
    actualizar_disponibilidad, actualizar_existencias, catalogo_tienda, configurar_inventario, esta_disponible,
    validar_agregable_al_carrito,
)
from main import app as fastapi_app
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto, ultimo

T = 7


@pytest.fixture
def prods(tienda_admin):
    """Dos productos: Arroz (EXISTENCIAS: 10, umbral 3) y Pan (SIMPLE, disponible)."""
    tienda_admin.add(Categoria(id=1, tienda_id=T, nombre="Básicos", orden=1))
    tienda_admin.commit()
    arroz = registrar_producto(tienda_admin, T, 1, ProductoCreate(
        nombre="Arroz", categoria_id=1, unidad="kg", precio=4500, foto_file_id="F1"))
    pan = registrar_producto(tienda_admin, T, 1, ProductoCreate(
        nombre="Pan", categoria_id=1, unidad="unidad", precio=500, foto_file_id="F2"))
    configurar_inventario(tienda_admin, T, 1, arroz.id, InventarioConfig(modo="EXISTENCIAS", existencias=10, umbral_bajo=3))
    return tienda_admin, arroz.id, pan.id


def _p(db, pid) -> Producto:
    db.expire_all()
    return db.get(Producto, pid)


def _code(e):
    return e.value.detail["code"]


# ================================================================ HU-09 servicio

def test_ac_025_configura_modo_existencias(prods):
    db, arroz, _ = prods
    p = _p(db, arroz)
    assert (p.modo_inventario, p.existencias, p.umbral_bajo, p.disponible) == ("EXISTENCIAS", 10, 3, True)
    assert db.query(ProductoCambio).filter_by(producto_id=arroz, campo="modo_inventario").count() == 1


def test_ac_025_configura_modo_simple_y_cambia_de_modo(prods):
    db, arroz, _ = prods
    configurar_inventario(db, T, 1, arroz, InventarioConfig(modo="SIMPLE", disponible=False))
    p = _p(db, arroz)
    assert (p.modo_inventario, p.existencias, p.umbral_bajo, p.disponible) == ("SIMPLE", None, None, False)
    assert not esta_disponible(p)


@pytest.mark.parametrize("config,code", [
    (dict(modo="OTRO"), "MODO_INVALIDO"),
    (dict(modo="EXISTENCIAS", existencias=-1, umbral_bajo=0), "CANTIDAD_INVALIDA"),
    (dict(modo="EXISTENCIAS", existencias=5), "CANTIDAD_INVALIDA"),
    (dict(modo="SIMPLE"), "ESTADO_REQUERIDO"),
])
def test_ac_025_configuracion_invalida_rechazada(prods, config, code):
    db, _, pan = prods
    with pytest.raises(HTTPException) as e:
        configurar_inventario(db, T, 1, pan, InventarioConfig(**config))
    assert _code(e) == code


def test_ac_025_configurar_modo_exige_permiso_de_catalogo(prods, agregar_empleado):
    db, _, pan = prods
    agregar_empleado(disponibilidad=True)
    with pytest.raises(HTTPException) as e:
        configurar_inventario(db, T, 2, pan, InventarioConfig(modo="SIMPLE", disponible=True))
    assert e.value.status_code == 403


def test_ac_069_modo_simple_rechaza_cantidad_numerica(prods):
    db, _, pan = prods
    with pytest.raises(HTTPException) as e:
        actualizar_existencias(db, T, 1, pan, 20)
    assert _code(e) == "PRODUCTO_SIN_CONTROL_EXISTENCIAS"
    assert "no controla existencias" in e.value.detail["message"]
    assert _p(db, pan).existencias is None


# ================================================================ HU-10 servicio

def test_ac_026_actualizar_existencias_se_refleja_en_catalogo(prods, agregar_empleado):
    db, arroz, _ = prods
    empleado = agregar_empleado(disponibilidad=True)
    actualizar_existencias(db, T, empleado, arroz, 25)
    db.expire_all()
    en_catalogo = {p.id: p for p in catalogo_tienda(db, T)}
    assert en_catalogo[arroz].existencias == 25 and esta_disponible(en_catalogo[arroz])
    cambio = db.query(ProductoCambio).filter_by(producto_id=arroz, campo="existencias").one()
    assert (cambio.valor_anterior, cambio.valor_nuevo, cambio.usuario_id) == ("10", "25", empleado)


def test_ac_026_cantidad_negativa_rechazada(prods):
    db, arroz, _ = prods
    with pytest.raises(HTTPException) as e:
        actualizar_existencias(db, T, 1, arroz, -3)
    assert _code(e) == "CANTIDAD_INVALIDA"


def test_ac_027_marcar_agotado_impide_agregar_al_carrito(prods, agregar_empleado):
    db, arroz, pan = prods
    empleado = agregar_empleado(disponibilidad=True)
    validar_agregable_al_carrito(_p(db, pan))  # disponible: no lanza
    actualizar_disponibilidad(db, T, empleado, pan, False)
    with pytest.raises(HTTPException) as e:
        validar_agregable_al_carrito(_p(db, pan))
    assert _code(e) == "PRODUCTO_AGOTADO"
    # En modo existencias, llegar a 0 también lo agota.
    actualizar_existencias(db, T, empleado, arroz, 0)
    with pytest.raises(HTTPException) as e:
        validar_agregable_al_carrito(_p(db, arroz))
    assert _code(e) == "PRODUCTO_AGOTADO"


def test_carrito_rechaza_cantidad_mayor_a_existencias_y_productos_inactivos(prods):
    db, arroz, pan = prods
    with pytest.raises(HTTPException) as e:
        validar_agregable_al_carrito(_p(db, arroz), cantidad=11)
    assert _code(e) == "EXISTENCIAS_INSUFICIENTES"
    desactivar_producto(db, T, 1, pan)
    with pytest.raises(HTTPException) as e:
        validar_agregable_al_carrito(_p(db, pan))
    assert _code(e) == "PRODUCTO_NO_DISPONIBLE"


def test_modo_existencias_no_acepta_disponible_agotado(prods):
    db, arroz, _ = prods
    with pytest.raises(HTTPException) as e:
        actualizar_disponibilidad(db, T, 1, arroz, False)
    assert _code(e) == "PRODUCTO_CONTROLA_EXISTENCIAS"


@pytest.mark.parametrize("operacion", ["existencias", "disponibilidad"])
def test_ac_070_empleado_sin_permiso_denegado(prods, agregar_empleado, operacion):
    db, arroz, pan = prods
    empleado = agregar_empleado(disponibilidad=False, catalogo=True, pedidos=True)
    with pytest.raises(HTTPException) as e:
        if operacion == "existencias":
            actualizar_existencias(db, T, empleado, arroz, 1)
        else:
            actualizar_disponibilidad(db, T, empleado, pan, False)
    assert e.value.status_code == 403 and _code(e) == "SIN_PERMISO_DISPONIBILIDAD"
    assert "No tienes permiso" in e.value.detail["message"]
    assert (_p(db, arroz).existencias, _p(db, pan).disponible) == (10, True)


def test_ac_070_api_backend_deniega_sin_permiso(client, prods, agregar_empleado):
    db, arroz, pan = prods
    agregar_empleado(disponibilidad=False)
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"id": 456, "first_name": "Empleado"}
    try:
        r = client.put(f"/api/v1/tiendas/{T}/productos/{arroz}/existencias", json={"existencias": 1})
        assert r.status_code == 403 and r.json() == {
            "code": "SIN_PERMISO_DISPONIBILIDAD",
            "message": "No tienes permiso para actualizar existencias o disponibilidad en esta tienda",
        }
        r = client.put(f"/api/v1/tiendas/{T}/productos/{pan}/disponibilidad", json={"disponible": False})
        assert r.status_code == 403
    finally:
        fastapi_app.dependency_overrides.pop(get_current_user, None)


def test_ac_026_027_api_actualiza_y_catalogo_refleja(auth_client, prods):
    db, arroz, pan = prods
    url = f"/api/v1/tiendas/{T}/productos"
    assert auth_client.put(f"{url}/{arroz}/existencias", json={"existencias": 7}).json()["existencias"] == 7
    assert auth_client.put(f"{url}/{pan}/disponibilidad", json={"disponible": False}).json()["disponible"] is False
    r = auth_client.put(f"{url}/{pan}/existencias", json={"existencias": 3})
    assert r.status_code == 409 and r.json()["code"] == "PRODUCTO_SIN_CONTROL_EXISTENCIAS"  # AC-069 vía API
    catalogo = {p["nombre"]: p for p in auth_client.get(url).json()}
    assert catalogo["Arroz"]["existencias"] == 7 and catalogo["Pan"]["disponible"] is False


# ================================================================ bot

def test_ac_025_bot_configura_existencias(bot_env, prods):
    db, _, pan = prods
    app, process, api = bot_env
    process(_callback(f"inv_modo_{T}_{pan}"))
    texto, botones = ultimo(api)
    assert "Simplificado" in texto and botones[:2] == ["inv_set_EXISTENCIAS", "inv_set_SIMPLE"]
    process(_callback("inv_set_EXISTENCIAS"))
    process(_texto("-2"))
    assert "mayor o igual a cero" in ultimo(api)[0]
    process(_texto("40"))
    process(_texto("5"))
    texto, _ = ultimo(api)
    assert texto.startswith("✅") and "Existencias: 40" in texto and "Umbral bajo: 5" in texto
    p = _p(db, pan)
    assert (p.modo_inventario, p.existencias, p.umbral_bajo) == ("EXISTENCIAS", 40, 5)


def test_ac_025_bot_configura_simple(bot_env, prods):
    db, arroz, _ = prods
    app, process, api = bot_env
    process(_callback(f"inv_modo_{T}_{arroz}"))
    process(_callback("inv_set_SIMPLE"))
    process(_callback("inv_disp_no"))
    assert "Agotado" in ultimo(api)[0]
    p = _p(db, arroz)
    assert (p.modo_inventario, p.disponible, p.existencias) == ("SIMPLE", False, None)


def test_ac_026_bot_empleado_actualiza_existencias(bot_env, prods, agregar_empleado):
    db, arroz, _ = prods
    agregar_empleado(disponibilidad=True)
    app, process, api = bot_env
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    botones = ultimo(api)[1]
    assert f"conf_disponibilidad_{T}" in botones
    assert f"conf_productos_{T}" not in botones and f"conf_horarios_{T}" not in botones
    process(_callback(f"conf_disponibilidad_{T}", TG_EMPLEADO))
    assert f"disp_ver_{T}_{arroz}" in ultimo(api)[1]
    process(_callback(f"disp_ver_{T}_{arroz}", TG_EMPLEADO))
    assert "10 kg" in ultimo(api)[0]
    process(_texto("2", TG_EMPLEADO))
    texto = next(m["text"] for m in api["log"] if m.get("text", "").startswith("✅ Existencias de"))
    assert "umbral" in texto  # 2 <= umbral 3
    # HU-11 (lote 6): alerta al administrador y al empleado con permiso de disponibilidad.
    alertados = {str(m.get("chat_id")) for m in api["log"] if "Existencias bajas" in m.get("text", "")}
    assert alertados == {"123", "456"}
    assert _p(db, arroz).existencias == 2


def test_ac_027_bot_marca_agotado(bot_env, prods, agregar_empleado):
    db, _, pan = prods
    agregar_empleado(disponibilidad=True)
    app, process, api = bot_env
    process(_callback(f"disp_ver_{T}_{pan}", TG_EMPLEADO))
    assert ultimo(api)[1][:2] == ["disp_set_si", "disp_set_no"]
    process(_callback("disp_set_no", TG_EMPLEADO))
    assert "Agotado" in ultimo(api)[0]
    assert _p(db, pan).disponible is False
    with pytest.raises(HTTPException):
        validar_agregable_al_carrito(_p(db, pan))


def test_ac_069_bot_cantidad_en_modo_simple_rechazada(bot_env, prods):
    db, _, pan = prods
    app, process, api = bot_env
    process(_callback(f"disp_ver_{T}_{pan}"))
    process(_texto("15"))
    assert "no controla existencias" in ultimo(api)[0]
    assert _p(db, pan).existencias is None


def test_ac_070_bot_empleado_sin_permiso(bot_env, prods, agregar_empleado):
    db, arroz, _ = prods
    agregar_empleado(disponibilidad=False, catalogo=True)
    app, process, api = bot_env
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    assert f"conf_disponibilidad_{T}" not in ultimo(api)[1]
    # Aunque use un botón viejo o forjado, el backend lo deniega.
    process(_callback(f"conf_disponibilidad_{T}", TG_EMPLEADO))
    assert "No tienes permiso para actualizar existencias" in ultimo(api)[0]
    process(_callback(f"disp_ver_{T}_{arroz}", TG_EMPLEADO))
    texto = ultimo(api)[0]
    assert "No tienes permiso" in texto and "code" not in texto
    assert api["answer"].await_count == 3
