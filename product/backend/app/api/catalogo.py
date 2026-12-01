"""API del catálogo e inventario (HU-06 a HU-10). La lógica vive en los servicios.

Editar o desactivar productos se hace desde el bot, que pide confirmación con resumen (AC-068).
"""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.schemas.catalogo import (
    CantidadExistencias, CategoriaResponse, CategoriaUpdate, EstadoDisponibilidad, ProductoCatalogo, ProductoCreate,
)
from app.services.catalogo_service import actualizar_categoria, listar_categorias, registrar_producto
from app.services.inventario_service import (
    actualizar_disponibilidad, actualizar_existencias, catalogo_tienda, esta_disponible,
)
from app.services.tienda_service import obtener_usuario_id

router = APIRouter(prefix="/tiendas", tags=["catalogo"])


def _catalogo(p) -> ProductoCatalogo:
    return ProductoCatalogo(
        id=p.id, nombre=p.nombre, descripcion=p.descripcion, categoria_id=p.categoria_id, unidad=p.unidad,
        precio=p.precio, foto_file_id=p.foto_file_id, modo_inventario=p.modo_inventario,
        existencias=p.existencias, disponible=esta_disponible(p),
    )


@router.get("/{tienda_id}/categorias", response_model=list[CategoriaResponse])
def get_categorias(tienda_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return listar_categorias(db, tienda_id)


@router.put("/{tienda_id}/categorias/{categoria_id}", response_model=CategoriaResponse)
def put_categoria(tienda_id: int, categoria_id: int, data: CategoriaUpdate,
                  db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return actualizar_categoria(db, tienda_id, obtener_usuario_id(db, user["id"]), categoria_id, data)


@router.get("/{tienda_id}/productos", response_model=list[ProductoCatalogo])
def get_productos(tienda_id: int, categoria: int | None = None,
                  db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return [_catalogo(p) for p in catalogo_tienda(db, tienda_id, categoria)]


@router.post("/{tienda_id}/productos", response_model=ProductoCatalogo, status_code=status.HTTP_201_CREATED)
def post_producto(tienda_id: int, data: ProductoCreate,
                  db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return _catalogo(registrar_producto(db, tienda_id, obtener_usuario_id(db, user["id"]), data))


@router.put("/{tienda_id}/productos/{producto_id}/existencias", response_model=ProductoCatalogo)
def put_existencias(tienda_id: int, producto_id: int, data: CantidadExistencias,
                    db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    usuario_id = obtener_usuario_id(db, user["id"])
    return _catalogo(actualizar_existencias(db, tienda_id, usuario_id, producto_id, data.existencias))


@router.put("/{tienda_id}/productos/{producto_id}/disponibilidad", response_model=ProductoCatalogo)
def put_disponibilidad(tienda_id: int, producto_id: int, data: EstadoDisponibilidad,
                       db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    usuario_id = obtener_usuario_id(db, user["id"])
    return _catalogo(actualizar_disponibilidad(db, tienda_id, usuario_id, producto_id, data.disponible))
