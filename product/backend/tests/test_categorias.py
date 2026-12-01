"""Pruebas unitarias y de integración para HU-06 (Gestión de Categorías: AC-008, AC-009, BR-004)."""
import pytest
from fastapi import HTTPException
from app.models.tienda import RolTienda, Tienda, Usuario, Categoria
from app.schemas.tienda import CategoriaCreate
from app.services.tienda_service import registrar_categoria


@pytest.fixture
def tienda_ctx(db_session):
    db_session.add_all([
        Usuario(id=1, telegram_id="123", nombre="Admin"),
        Tienda(id=1, nombre="T1", direccion="D1", telefono="1234567", categoria="C"),
        RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True),
    ])
    db_session.commit()
    return db_session


def _cat(db, tienda_id, nombre, orden=0):
    return registrar_categoria(db, tienda_id, 1, CategoriaCreate(nombre=nombre, orden=orden))


def test_ac_008_crear_categoria_exitosamente(tienda_ctx):
    """AC-008: Crear categoría con nombre que no existe en la tienda."""
    cat = _cat(tienda_ctx, 1, "Bebidas")
    assert cat.id is not None
    assert cat.nombre == "Bebidas"
    assert cat.orden == 0
    assert tienda_ctx.query(Categoria).filter(Categoria.tienda_id == 1).count() == 1


@pytest.mark.parametrize("repetido", ["Bebidas", "bebidas", "  BEBIDAS  ", "Bebidas   "])
def test_ac_009_no_permite_duplicidad_misma_tienda(tienda_ctx, repetido):
    """AC-009: Impedir categorías duplicadas dentro de la misma tienda (insensible a mayúsculas y espacios)."""
    _cat(tienda_ctx, 1, "Bebidas")
    with pytest.raises(HTTPException) as exc:
        _cat(tienda_ctx, 1, repetido)
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "CATEGORIA_DUPLICADA"
    assert "ya existe" in exc.value.detail["message"]
    assert tienda_ctx.query(Categoria).filter(Categoria.tienda_id == 1).count() == 1


def test_misma_categoria_otra_tienda_permitida(db_session):
    """Una misma categoría puede existir en diferentes tiendas."""
    db_session.add_all([
        Usuario(id=1, telegram_id="123", nombre="Admin"),
        Tienda(id=1, nombre="T1", direccion="D1", telefono="1", categoria="C"),
        Tienda(id=2, nombre="T2", direccion="D2", telefono="2", categoria="C"),
        RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True),
        RolTienda(usuario_id=1, tienda_id=2, rol="admin", activo=True),
    ])
    db_session.commit()
    _cat(db_session, 1, "Snacks")
    _cat(db_session, 2, "snacks")
    assert db_session.query(Categoria).count() == 2


def test_api_categoria_exitosos_y_duplicados(auth_client, tienda_ctx):
    """Verificar el endpoint POST /api/v1/tiendas/{tienda_id}/categorias."""
    url = "/api/v1/tiendas/1/categorias"
    r1 = auth_client.post(url, json={"nombre": "Lácteos", "orden": 1})
    assert r1.status_code == 201
    assert r1.json() == {"message": "Categoría registrada"}

    # Intento duplicado
    r2 = auth_client.post(url, json={"nombre": "lácteos  ", "orden": 2})
    assert r2.status_code == 409
    assert r2.json()["code"] == "CATEGORIA_DUPLICADA"
