"""HU-06 / RF-006 — Gestión de categorías (AC-016, AC-017, AC-018) y regresión del defecto del bot."""
import logging

import pytest
from fastapi import HTTPException

from app.models.tienda import Categoria, RolTienda, Tienda, Usuario
from app.schemas.catalogo import CategoriaUpdate
from app.schemas.tienda import CategoriaCreate
from app.services.catalogo_service import actualizar_categoria, listar_categorias, registrar_categoria
from tests.bot_helpers import _callback, _texto, ultimo

T = 7  # tienda del fixture tienda_admin (usuario interno 1)


def _cat(db, nombre, orden=0, tienda_id=T):
    return registrar_categoria(db, tienda_id, 1, CategoriaCreate(nombre=nombre, orden=orden))


# ---------------------------------------------------------------- servicio

def test_ac_016_crear_categoria_con_nombre_y_orden(tienda_admin):
    cat = _cat(tienda_admin, "Bebidas", 2)
    assert (cat.id, cat.nombre, cat.orden) == (cat.id, "Bebidas", 2)
    assert [c.nombre for c in listar_categorias(tienda_admin, T)] == ["Bebidas"]


@pytest.mark.parametrize("repetido", ["Bebidas", "bebidas", "  BEBIDAS  ", "Bebidas   "])
def test_ac_017_no_permite_duplicado_al_registrar(tienda_admin, repetido):
    _cat(tienda_admin, "Bebidas")
    with pytest.raises(HTTPException) as exc:
        _cat(tienda_admin, repetido)
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "CATEGORIA_DUPLICADA"
    assert "ya existe" in exc.value.detail["message"]
    assert tienda_admin.query(Categoria).count() == 1


def test_ac_017_no_permite_duplicado_al_editar(tienda_admin):
    _cat(tienda_admin, "Frutas")
    lacteos = _cat(tienda_admin, "Lácteos")
    with pytest.raises(HTTPException) as exc:
        actualizar_categoria(tienda_admin, T, 1, lacteos.id, CategoriaUpdate(nombre="FRUTAS"))
    assert exc.value.detail["code"] == "CATEGORIA_DUPLICADA"
    # Cambiar solo mayúsculas de su propio nombre sí se permite.
    assert actualizar_categoria(tienda_admin, T, 1, lacteos.id, CategoriaUpdate(nombre="LÁCTEOS")).nombre == "LÁCTEOS"


def test_misma_categoria_en_otra_tienda_permitida(tienda_admin):
    tienda_admin.add_all([Tienda(id=8, nombre="T2", direccion="D2", telefono="1234567", categoria="C"),
                          RolTienda(usuario_id=1, tienda_id=8, rol="admin", activo=True)])
    tienda_admin.commit()
    _cat(tienda_admin, "Snacks")
    _cat(tienda_admin, "snacks", tienda_id=8)
    assert tienda_admin.query(Categoria).count() == 2


def test_ac_018_editar_nombre_y_orden_refleja_nuevo_orden(tienda_admin):
    a, b, c = _cat(tienda_admin, "Aseo", 1), _cat(tienda_admin, "Bebidas", 2), _cat(tienda_admin, "Carnes", 3)
    actualizar_categoria(tienda_admin, T, 1, c.id, CategoriaUpdate(orden=0))
    actualizar_categoria(tienda_admin, T, 1, a.id, CategoriaUpdate(nombre="Aseo hogar"))
    assert [x.nombre for x in listar_categorias(tienda_admin, T)] == ["Carnes", "Aseo hogar", "Bebidas"]
    assert b.id  # sin cambios


def test_editar_categoria_de_otra_tienda_no_encontrada(tienda_admin):
    tienda_admin.add(Tienda(id=8, nombre="Otra", direccion="X", telefono="1234567", categoria="C"))
    tienda_admin.add(Categoria(id=50, tienda_id=8, nombre="Ajena", orden=0))
    tienda_admin.commit()
    with pytest.raises(HTTPException) as exc:
        actualizar_categoria(tienda_admin, T, 1, 50, CategoriaUpdate(nombre="Mía"))
    assert exc.value.status_code == 404


def test_categoria_sin_permiso_catalogo_denegada(tienda_admin, agregar_empleado):
    agregar_empleado(disponibilidad=True)
    with pytest.raises(HTTPException) as exc:
        registrar_categoria(tienda_admin, T, 2, CategoriaCreate(nombre="X"))
    assert exc.value.status_code == 403


# ---------------------------------------------------------------- API

def test_api_categorias_crear_duplicado_listar_y_editar(auth_client, tienda_admin):
    url = f"/api/v1/tiendas/{T}/categorias"
    assert auth_client.post(url, json={"nombre": "Lácteos", "orden": 2}).status_code == 201
    r = auth_client.post(url, json={"nombre": "lácteos  ", "orden": 1})
    assert r.status_code == 409 and r.json()["code"] == "CATEGORIA_DUPLICADA"
    assert auth_client.post(url, json={"nombre": "Frutas", "orden": 1}).status_code == 201

    lista = auth_client.get(url).json()
    assert [c["nombre"] for c in lista] == ["Frutas", "Lácteos"]
    r = auth_client.put(f"{url}/{lista[1]['id']}", json={"orden": 0})
    assert r.status_code == 200 and r.json()["orden"] == 0
    assert [c["nombre"] for c in auth_client.get(url).json()] == ["Lácteos", "Frutas"]


# ---------------------------------------------------------------- bot

def _crear_en_bot(process, nombre, orden=None):
    process(_callback(f"cat_nueva_{T}"))
    process(_texto(nombre))
    process(_callback("cat_orden_auto") if orden is None else _texto(str(orden)))
    process(_callback("cat_confirmar"))


def test_bug_hu06_segunda_categoria_muestra_exito(bot_env, tienda_admin, caplog):
    """Defecto: la categoría se guardaba pero el bot respondía "Ocurrió un error" (teclado mal armado)."""
    app, process, api = bot_env
    with caplog.at_level(logging.ERROR):
        _crear_en_bot(process, "Frutas")
        texto, botones = ultimo(api)
        assert texto.startswith("✅") and "Frutas" in texto
        _crear_en_bot(process, "Lacteos")
        texto, botones = ultimo(api)
    assert texto.startswith("✅") and "Lacteos" in texto, texto
    assert "Ocurrió un error" not in texto
    assert botones == [f"cat_nueva_{T}", f"conf_categorias_{T}", f"tienda_{T}"]
    assert [(c.nombre, c.orden) for c in listar_categorias(tienda_admin, T)] == [("Frutas", 1), ("Lacteos", 2)]
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_ac_016_bot_pide_orden_y_resumen_antes_de_guardar(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"cat_nueva_{T}"))
    process(_texto("Panadería"))
    assert "posición" in ultimo(api)[0]
    process(_texto("3"))
    texto, botones = ultimo(api)
    assert "Resumen" in texto and "Orden: 3" in texto and botones == ["cat_confirmar", "cat_cancelar"]
    assert tienda_admin.query(Categoria).count() == 0
    process(_callback("cat_confirmar"))
    assert [(c.nombre, c.orden) for c in listar_categorias(tienda_admin, T)] == [("Panadería", 3)]


def test_ac_017_bot_duplicado_sin_mayusculas_muestra_message(bot_env, tienda_admin):
    app, process, api = bot_env
    _crear_en_bot(process, "Lácteos")
    process(_callback(f"cat_nueva_{T}"))
    process(_texto("  LÁCTEOS "))
    texto, _ = ultimo(api)
    assert "ya existe" in texto and "{" not in texto and "code" not in texto
    process(_texto("Quesos"))  # sigue en el mismo paso y puede reintentar
    assert "posición" in ultimo(api)[0]


def test_cancelar_creacion_no_guarda(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"cat_nueva_{T}"))
    process(_texto("Temporal"))
    process(_texto("1"))
    process(_callback("cat_cancelar"))
    assert "cancelada" in ultimo(api)[0]
    assert tienda_admin.query(Categoria).count() == 0


def test_ac_018_bot_editar_nombre_y_orden(bot_env, tienda_admin):
    app, process, api = bot_env
    _crear_en_bot(process, "Frutas")
    _crear_en_bot(process, "Verduras")
    frutas, verduras = listar_categorias(tienda_admin, T)

    process(_callback(f"conf_categorias_{T}"))
    texto, botones = ultimo(api)
    assert texto.index("Frutas") < texto.index("Verduras")
    assert f"cat_ver_{T}_{verduras.id}" in botones

    process(_callback(f"cat_edord_{T}_{verduras.id}"))
    process(_texto("0"))
    assert "2 → 0" in ultimo(api)[0]
    process(_callback("cat_edconf"))
    assert ultimo(api)[0].startswith("✅")

    process(_callback(f"cat_ednom_{T}_{frutas.id}"))
    process(_texto("verduras"))  # duplicado sin distinguir mayúsculas
    assert "ya existe" in ultimo(api)[0]
    process(_texto("Frutas frescas"))
    process(_callback("cat_edconf"))

    tienda_admin.expire_all()
    assert [c.nombre for c in listar_categorias(tienda_admin, T)] == ["Verduras", "Frutas frescas"]
    process(_callback(f"conf_categorias_{T}"))
    texto, _ = ultimo(api)
    assert texto.index("Verduras") < texto.index("Frutas frescas")


def test_error_inesperado_en_bot_se_registra_en_log(bot_env, tienda_admin, caplog, monkeypatch):
    """Un fallo de programación ya no queda oculto tras el mensaje genérico."""
    from app.services import catalogo_service

    def falla(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(catalogo_service, "registrar_categoria", falla)
    app, process, api = bot_env
    with caplog.at_level(logging.ERROR):
        _crear_en_bot(process, "Frutas")
    assert "Ocurrió un error" in ultimo(api)[0]
    assert any("boom" in str(r.exc_info) for r in caplog.records if r.exc_info)


def test_usuario_sin_rol_no_ve_categorias(bot_env, db_session):
    app, process, api = bot_env
    db_session.add(Usuario(id=9, telegram_id="123", nombre="X"))
    db_session.add(Tienda(id=T, nombre="T", direccion="D", telefono="1234567", categoria="C"))
    db_session.commit()
    process(_callback(f"conf_categorias_{T}"))
    assert "No tiene permisos" in ultimo(api)[0]
