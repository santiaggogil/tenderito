"""Servicios de inventario (CMP-04): modo de inventario (RF-009) y existencias/disponibilidad (RF-010).

- Configurar el modo es parte de la gestión del producto: permiso ``catalogo`` (Administrador).
- Actualizar existencias o disponibilidad exige el permiso ``disponibilidad`` (D-05, AC-070).
"""
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.catalogo import MODO_EXISTENCIAS, MODO_SIMPLE, MODOS_INVENTARIO, Producto
from app.models.tienda import Categoria
from app.schemas.catalogo import InventarioConfig
from app.services import alertas_service
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error, obtener_producto, registrar_cambio

MSG_SIN_PERMISO = "No tienes permiso para actualizar existencias o disponibilidad en esta tienda"
MSG_SIN_CONTROL = (
    "Este producto no controla existencias (modo simplificado): solo puedes marcarlo como disponible o agotado"
)
MSG_CONTROLA = "Este producto controla existencias: actualiza la cantidad (0 = agotado)"


def _cantidad_valida(valor, nombre: str) -> int:
    if valor is None or isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CANTIDAD_INVALIDA", f"{nombre} debe ser un número entero mayor o igual a cero")
    return valor


def verificar_permiso_disponibilidad(db: Session, user_id: int, tienda_id: int) -> None:
    """AC-070: el backend deniega e informa la falta del permiso de disponibilidad."""
    try:
        verificar_acceso(db, user_id, tienda_id, "disponibilidad")
    except HTTPException as e:
        if e.status_code == status.HTTP_403_FORBIDDEN:
            raise error(status.HTTP_403_FORBIDDEN, "SIN_PERMISO_DISPONIBILIDAD", MSG_SIN_PERMISO) from e
        raise


def configurar_inventario(
    db: Session, tienda_id: int, user_id: int, producto_id: int, data: InventarioConfig
) -> Producto:
    """AC-025: guarda el modo (EXISTENCIAS con cantidad inicial y umbral, o SIMPLE con estado)."""
    verificar_acceso(db, user_id, tienda_id, "catalogo")
    producto = obtener_producto(db, tienda_id, producto_id)
    modo = (data.modo or "").upper()
    if modo not in MODOS_INVENTARIO:
        raise error(422, "MODO_INVALIDO", "El modo de inventario debe ser EXISTENCIAS o SIMPLE")

    anterior = producto.modo_inventario
    if modo == MODO_EXISTENCIAS:
        existencias = _cantidad_valida(data.existencias, "La cantidad inicial")
        umbral = _cantidad_valida(data.umbral_bajo, "El umbral de existencias bajas")
        producto.existencias, producto.umbral_bajo, producto.disponible = existencias, umbral, existencias > 0
        detalle = f"{modo} (existencias={existencias}, umbral_bajo={umbral})"
    else:
        if data.disponible is None:
            raise error(422, "ESTADO_REQUERIDO", "Indica si el producto está disponible o agotado")
        producto.existencias, producto.umbral_bajo, producto.disponible = None, None, data.disponible
        detalle = f"{modo} ({'disponible' if data.disponible else 'agotado'})"
    producto.modo_inventario = modo
    registrar_cambio(db, producto.id, user_id, "modo_inventario", anterior, detalle)
    alertas_service.evaluar(db, producto)  # AC-028 / AC-071
    db.commit()
    return producto


def actualizar_existencias(db: Session, tienda_id: int, user_id: int, producto_id: int, cantidad) -> Producto:
    """AC-026 / AC-069: solo productos en modo EXISTENCIAS; el catálogo lo refleja al instante."""
    verificar_permiso_disponibilidad(db, user_id, tienda_id)
    producto = obtener_producto(db, tienda_id, producto_id)
    if not producto.activo:
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_INACTIVO", "El producto está inactivo")
    if producto.modo_inventario != MODO_EXISTENCIAS:
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_SIN_CONTROL_EXISTENCIAS", MSG_SIN_CONTROL)
    cantidad = _cantidad_valida(cantidad, "La cantidad")
    registrar_cambio(db, producto.id, user_id, "existencias", producto.existencias, cantidad)
    producto.existencias, producto.disponible = cantidad, cantidad > 0
    alertas_service.evaluar(db, producto)  # AC-028 / AC-071
    db.commit()
    return producto


def actualizar_disponibilidad(db: Session, tienda_id: int, user_id: int, producto_id: int, disponible: bool) -> Producto:
    """AC-027: en modo SIMPLE marca disponible o agotado."""
    verificar_permiso_disponibilidad(db, user_id, tienda_id)
    producto = obtener_producto(db, tienda_id, producto_id)
    if not producto.activo:
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_INACTIVO", "El producto está inactivo")
    if producto.modo_inventario != MODO_SIMPLE:
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_CONTROLA_EXISTENCIAS", MSG_CONTROLA)
    registrar_cambio(db, producto.id, user_id, "disponible", producto.disponible, bool(disponible))
    producto.disponible = bool(disponible)
    db.commit()
    return producto


def productos_para_disponibilidad(db: Session, tienda_id: int, user_id: int) -> list[Producto]:
    """Productos activos que el empleado puede actualizar (exige permiso de disponibilidad)."""
    verificar_permiso_disponibilidad(db, user_id, tienda_id)
    return (
        db.query(Producto).filter(Producto.tienda_id == tienda_id, Producto.activo == True)  # noqa: E712
        .order_by(Producto.nombre, Producto.unidad).all()
    )


# ------------------------------------------------------------------ consultas del catálogo

def esta_disponible(producto: Producto) -> bool:
    if not producto.activo:
        return False
    if producto.modo_inventario == MODO_EXISTENCIAS:
        return (producto.existencias or 0) > 0
    return bool(producto.disponible)


def validar_agregable_al_carrito(producto: Producto, cantidad: int = 1) -> None:
    """AC-027 / CL-06: regla que usará el carrito (lote de pedidos) antes de agregar un producto."""
    if not producto.activo:
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_NO_DISPONIBLE", f"El producto «{producto.nombre}» ya no está disponible")
    if not esta_disponible(producto):
        raise error(status.HTTP_409_CONFLICT, "PRODUCTO_AGOTADO", f"El producto «{producto.nombre}» está agotado")
    if producto.modo_inventario == MODO_EXISTENCIAS and cantidad > (producto.existencias or 0):
        raise error(
            status.HTTP_409_CONFLICT, "EXISTENCIAS_INSUFICIENTES",
            f"Solo hay {producto.existencias} {producto.unidad} de «{producto.nombre}»",
        )


def catalogo_tienda(db: Session, tienda_id: int, categoria_id: int | None = None) -> list[Producto]:
    """Catálogo para clientes: solo productos activos, en el orden de sus categorías (AC-018, AC-023)."""
    q = (
        db.query(Producto).join(Categoria, Categoria.id == Producto.categoria_id)
        .filter(Producto.tienda_id == tienda_id, Producto.activo == True)  # noqa: E712
    )
    if categoria_id is not None:
        q = q.filter(Producto.categoria_id == categoria_id)
    return q.order_by(Categoria.orden, Categoria.nombre, Producto.nombre).all()
