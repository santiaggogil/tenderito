"""Servicios del catálogo (CMP-03): categorías (RF-006) y productos (RF-007, RF-008).

Cada operación verifica el acceso con ``verificar_acceso`` y filtra por ``tienda_id`` (RNF-001).
Los errores se lanzan como HTTPException con detail {"code", "message"}.
"""
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.catalogo import Producto, ProductoCambio
from app.models.tienda import Categoria
from app.schemas.catalogo import CategoriaUpdate, ProductoCreate, ProductoUpdate
from app.schemas.tienda import CategoriaCreate
from app.services.auth_service import verificar_acceso


def error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def normalizar(texto: str) -> str:
    """Clave de comparación: sin espacios extremos/repetidos y sin distinguir mayúsculas."""
    return " ".join((texto or "").split()).casefold()


def limpiar(texto: str) -> str:
    return " ".join((texto or "").split())


# ------------------------------------------------------------------ categorías (RF-006)

def listar_categorias(db: Session, tienda_id: int) -> list[Categoria]:
    """Orden de despliegue del catálogo (AC-018): por ``orden`` y luego por nombre."""
    return (
        db.query(Categoria).filter(Categoria.tienda_id == tienda_id)
        .order_by(Categoria.orden, Categoria.nombre, Categoria.id).all()
    )


def obtener_categoria(db: Session, tienda_id: int, categoria_id: int) -> Categoria:
    categoria = (
        db.query(Categoria).filter(Categoria.id == categoria_id, Categoria.tienda_id == tienda_id).first()
    )
    if not categoria:
        raise error(status.HTTP_404_NOT_FOUND, "CATEGORIA_NO_ENCONTRADA", "La categoría no existe en esta tienda")
    return categoria


def verificar_categoria_unica(db: Session, tienda_id: int, nombre: str, excluir_id: int | None = None) -> None:
    """AC-017: nombre único por tienda, sin distinguir mayúsculas ni espacios."""
    clave = normalizar(nombre)
    q = db.query(Categoria.id, Categoria.nombre).filter(Categoria.tienda_id == tienda_id)
    if any(normalizar(n) == clave and cid != excluir_id for cid, n in q.all()):
        raise error(
            status.HTTP_409_CONFLICT, "CATEGORIA_DUPLICADA",
            f"La categoría «{limpiar(nombre)}» ya existe en esta tienda. No se permiten categorías duplicadas.",
        )


def registrar_categoria(db: Session, tienda_id: int, user_id: int, data: CategoriaCreate) -> Categoria:
    verificar_acceso(db, user_id, tienda_id, "catalogo")
    nombre = limpiar(data.nombre)
    verificar_categoria_unica(db, tienda_id, nombre)
    categoria = Categoria(tienda_id=tienda_id, nombre=nombre, orden=data.orden)
    try:
        db.add(categoria)
        db.commit()
    except IntegrityError:
        db.rollback()
        verificar_categoria_unica(db, tienda_id, nombre)
        raise
    return categoria


def actualizar_categoria(
    db: Session, tienda_id: int, user_id: int, categoria_id: int, data: CategoriaUpdate
) -> Categoria:
    """AC-018: cambia nombre y/o orden; los productos conservan su categoria_id (CL-05)."""
    verificar_acceso(db, user_id, tienda_id, "catalogo")
    categoria = obtener_categoria(db, tienda_id, categoria_id)
    if data.nombre is not None:
        nombre = limpiar(data.nombre)
        if not nombre:
            raise error(422, "NOMBRE_INVALIDO", "El nombre no puede estar vacío")
        verificar_categoria_unica(db, tienda_id, nombre, excluir_id=categoria.id)
        categoria.nombre = nombre
    if data.orden is not None:
        categoria.orden = data.orden
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise error(status.HTTP_409_CONFLICT, "CATEGORIA_DUPLICADA", "Ya existe una categoría con ese nombre en esta tienda")
    return categoria


# ------------------------------------------------------------------ productos (RF-007, RF-008)

def validar_precio(precio) -> int:
    """BR-008 / AC-020: precio entero estrictamente positivo."""
    if precio is None or isinstance(precio, bool) or not isinstance(precio, int) or precio <= 0:
        raise error(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "PRECIO_INVALIDO",
            "El precio debe ser un número mayor a cero (ej: 2500)",
        )
    return precio


def verificar_producto_unico(
    db: Session, tienda_id: int, nombre: str, unidad: str, excluir_id: int | None = None
) -> None:
    """BR-009 / AC-021 / AC-024: (nombre, unidad) único por tienda, sin distinguir mayúsculas."""
    clave = (normalizar(nombre), normalizar(unidad))
    q = db.query(Producto.id, Producto.nombre, Producto.unidad, Producto.activo).filter(Producto.tienda_id == tienda_id)
    for pid, n, u, activo in q.all():
        if pid != excluir_id and (normalizar(n), normalizar(u)) == clave:
            extra = "" if activo else " (está inactivo: puedes reactivarlo desde Productos)"
            raise error(
                status.HTTP_409_CONFLICT, "PRODUCTO_DUPLICADO",
                f"El producto «{limpiar(nombre)}» ({limpiar(unidad)}) ya está registrado en esta tienda{extra}",
            )


def registrar_producto(db: Session, tienda_id: int, user_id: int, data: ProductoCreate) -> Producto:
    """AC-019: guarda el producto activo y visible en el catálogo (modo SIMPLE, disponible)."""
    verificar_acceso(db, user_id, tienda_id, "catalogo")
    nombre, unidad = limpiar(data.nombre), limpiar(data.unidad)
    if not nombre or not unidad:
        raise error(422, "DATOS_INVALIDOS", "El nombre y la unidad de medida son obligatorios")
    if not (data.foto_file_id or "").strip():
        raise error(422, "FOTO_REQUERIDA", "La fotografía del producto es obligatoria")
    validar_precio(data.precio)
    obtener_categoria(db, tienda_id, data.categoria_id)
    verificar_producto_unico(db, tienda_id, nombre, unidad)
    producto = Producto(
        tienda_id=tienda_id, categoria_id=data.categoria_id, nombre=nombre,
        descripcion=(data.descripcion or "").strip(), unidad=unidad, precio=data.precio,
        foto_file_id=data.foto_file_id, modo_inventario="SIMPLE", disponible=True, activo=True,
    )
    try:
        db.add(producto)
        db.commit()
    except IntegrityError:
        db.rollback()
        verificar_producto_unico(db, tienda_id, nombre, unidad)
        raise
    return producto


def listar_productos(
    db: Session, tienda_id: int, user_id: int, permiso: str = "catalogo", solo_activos: bool = False
) -> list[Producto]:
    verificar_acceso(db, user_id, tienda_id, permiso)
    q = db.query(Producto).filter(Producto.tienda_id == tienda_id)
    if solo_activos:
        q = q.filter(Producto.activo == True)  # noqa: E712
    return q.order_by(Producto.activo.desc(), Producto.nombre, Producto.unidad).all()


def obtener_producto(db: Session, tienda_id: int, producto_id: int) -> Producto:
    producto = db.query(Producto).filter(Producto.id == producto_id, Producto.tienda_id == tienda_id).first()
    if not producto:
        raise error(status.HTTP_404_NOT_FOUND, "PRODUCTO_NO_ENCONTRADO", "El producto no existe en esta tienda")
    return producto


def registrar_cambio(db: Session, producto_id: int, usuario_id: int, campo: str, anterior, nuevo) -> None:
    db.add(ProductoCambio(
        producto_id=producto_id, usuario_id=usuario_id, campo=campo,
        valor_anterior=None if anterior is None else str(anterior),
        valor_nuevo=None if nuevo is None else str(nuevo),
    ))


def actualizar_producto(
    db: Session, tienda_id: int, user_id: int, producto_id: int, data: ProductoUpdate
) -> Producto:
    """AC-022 / AC-024: valida y aplica cambios, registrando cada uno en producto_cambios.

    La confirmación con resumen del cambio de precio (AC-068) la pide el canal (bot) antes de llamar aquí.
    """
    verificar_acceso(db, user_id, tienda_id, "catalogo")
    producto = obtener_producto(db, tienda_id, producto_id)
    cambios = data.model_dump(exclude_unset=True)

    for campo in ("nombre", "unidad"):
        if campo in cambios:
            cambios[campo] = limpiar(cambios[campo] or "")
            if not cambios[campo]:
                raise error(422, "DATOS_INVALIDOS", "El nombre y la unidad de medida no pueden estar vacíos")
    if "descripcion" in cambios:
        cambios["descripcion"] = (cambios["descripcion"] or "").strip()
    if "precio" in cambios:
        validar_precio(cambios["precio"])
    if "categoria_id" in cambios:
        obtener_categoria(db, tienda_id, cambios["categoria_id"])
    if "foto_file_id" in cambios and not (cambios["foto_file_id"] or "").strip():
        raise error(422, "FOTO_REQUERIDA", "La fotografía del producto es obligatoria")
    if "nombre" in cambios or "unidad" in cambios:
        verificar_producto_unico(
            db, tienda_id, cambios.get("nombre", producto.nombre), cambios.get("unidad", producto.unidad),
            excluir_id=producto.id,
        )

    for campo, nuevo in cambios.items():
        anterior = getattr(producto, campo)
        if anterior != nuevo:
            registrar_cambio(db, producto.id, user_id, campo, anterior, nuevo)
            setattr(producto, campo, nuevo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_DUPLICADO", "Ya existe un producto con ese nombre y unidad en esta tienda")
    return producto


def cambiar_estado_producto(db: Session, tienda_id: int, user_id: int, producto_id: int, activo: bool) -> Producto:
    """AC-023: desactivar oculta el producto del catálogo sin borrar su historial."""
    verificar_acceso(db, user_id, tienda_id, "catalogo")
    producto = obtener_producto(db, tienda_id, producto_id)
    if producto.activo == activo:
        raise error(
            status.HTTP_409_CONFLICT, "ESTADO_SIN_CAMBIO",
            "El producto ya está activo" if activo else "El producto ya está inactivo",
        )
    registrar_cambio(db, producto.id, user_id, "activo", producto.activo, activo)
    producto.activo = activo
    db.commit()
    return producto


def desactivar_producto(db: Session, tienda_id: int, user_id: int, producto_id: int) -> Producto:
    return cambiar_estado_producto(db, tienda_id, user_id, producto_id, False)


def activar_producto(db: Session, tienda_id: int, user_id: int, producto_id: int) -> Producto:
    return cambiar_estado_producto(db, tienda_id, user_id, producto_id, True)
