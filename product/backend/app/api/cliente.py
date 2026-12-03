"""API del cliente para la Mini App (RF-014 a RF-019).

Todo exige ``Authorization: tma <initData>`` salvo la foto del producto, que se carga con
``<img src>`` (el navegador no puede enviar ese header) y solo expone fotos de productos activos.
"""
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.schemas.pedido import CantidadIn, CheckoutIn, ClienteIn, ItemCarritoIn
from app.services import (
    carrito_service, exploracion_service, fotos_service, notificaciones_service, pedido_service, seguimiento_service,
    sugerencias_service,
)
from app.services.cliente_service import datos_cliente, guardar_datos, obtener_o_crear_usuario

router = APIRouter(tags=["cliente"])


def usuario_actual(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return obtener_o_crear_usuario(db, user)


# ------------------------------------------------------------------ exploración (RF-014 a RF-017)

@router.get("/tiendas")
def buscar_tiendas(q: str | None = None, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return exploracion_service.buscar_tiendas(db, q)


@router.get("/tiendas/{tienda_id}")
def get_tienda(tienda_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return exploracion_service.info_tienda(db, tienda_id)


@router.get("/tiendas/{tienda_id}/categorias")
def get_categorias(tienda_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return exploracion_service.categorias_tienda(db, tienda_id)


@router.get("/tiendas/{tienda_id}/productos")
def get_productos(tienda_id: int, categoria: int | None = None, q: str | None = None,
                  db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return exploracion_service.productos_cliente(db, tienda_id, categoria, q)


@router.get("/productos/{producto_id}")
def get_producto(producto_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return exploracion_service.detalle_producto(db, producto_id)


@router.get("/productos/{producto_id}/foto")
async def get_foto(producto_id: int, db: Session = Depends(get_db)):
    file_id = exploracion_service.obtener_producto_activo(db, producto_id).foto_file_id
    contenido, tipo = await fotos_service.obtener_foto(file_id)
    return Response(content=contenido, media_type=tipo, headers={"Cache-Control": "public, max-age=86400"})


class ConsultaAsistenteIn(BaseModel):
    consulta: str = Field(min_length=3, max_length=200)


@router.post("/tiendas/{tienda_id}/asistente")
async def post_asistente(tienda_id: int, data: ConsultaAsistenteIn, db: Session = Depends(get_db),
                         user: dict = Depends(get_current_user)):
    """HU-44: asistente de compra con IA (solo productos activos y disponibles de esa tienda)."""
    return await exploracion_service.asistente_compra(db, tienda_id, user["id"], data.consulta.strip())


# ------------------------------------------------------------------ carrito (RF-018)

@router.get("/tiendas/{tienda_id}/carrito")
def get_carrito(tienda_id: int, db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    return carrito_service.ver_carrito(db, usuario.id, tienda_id)


@router.post("/tiendas/{tienda_id}/carrito/items")
def post_item(tienda_id: int, data: ItemCarritoIn, db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    return carrito_service.agregar_producto(db, usuario.id, tienda_id, data.producto_id, data.cantidad)


@router.put("/tiendas/{tienda_id}/carrito/items/{producto_id}")
def put_item(tienda_id: int, producto_id: int, data: CantidadIn,
             db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    return carrito_service.cambiar_cantidad(db, usuario.id, tienda_id, producto_id, data.cantidad)


@router.delete("/tiendas/{tienda_id}/carrito/items/{producto_id}")
def delete_item(tienda_id: int, producto_id: int, db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    return carrito_service.quitar_producto(db, usuario.id, tienda_id, producto_id)


@router.get("/miniapp/tiendas/{tienda_id}/carrito/sugerencias")
async def get_sugerencias_carrito(tienda_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user),
                                  usuario=Depends(usuario_actual)):
    """HU-46: asistente del carrito (datos reales + IA opcional; AC-144 a AC-148)."""
    return await sugerencias_service.sugerencias(db, tienda_id, usuario.id, user["id"])


# ------------------------------------------------------------------ pedido (RF-019)

@router.post("/tiendas/{tienda_id}/pedidos/previsualizar")
def post_previsualizar(tienda_id: int, data: CheckoutIn, db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    return pedido_service.previsualizar(db, tienda_id, usuario.id, data)


@router.post("/tiendas/{tienda_id}/pedidos", status_code=status.HTTP_201_CREATED)
async def post_pedido(tienda_id: int, data: CheckoutIn, db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    registrado = pedido_service.registrar_pedido(db, tienda_id, usuario, data)
    await notificaciones_service.notificar_pedido_registrado(registrado)  # DD-08: un fallo no revierte
    return {k: v for k, v in registrado.items() if k not in ("destinatarios_tienda", "cliente")}


# ------------------------------------------------------------------ seguimiento y volver a pedir (HU-37, HU-39)
# Solo pedidos del cliente autenticado por initData: un pedido ajeno responde 404.

@router.get("/pedidos")
def get_mis_pedidos(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return seguimiento_service.mis_pedidos(db, user["id"])


@router.get("/pedidos/{pedido_id}")
def get_pedido(pedido_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return seguimiento_service.detalle(db, user["id"], pedido_id)


@router.post("/pedidos/{pedido_id}/cancelar")
async def post_cancelar(pedido_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user),
                        usuario=Depends(usuario_actual)):
    """AC-085: el cliente cancela solo en Registrado (misma máquina de estados que el bot) y se avisa a la tienda."""
    info = seguimiento_service.cancelar(db, user["id"], usuario.id, pedido_id)
    await notificaciones_service.notificar_cambio_estado(info)  # HU-28
    return seguimiento_service.detalle(db, user["id"], pedido_id)


@router.post("/pedidos/{pedido_id}/volver-a-pedir")
def post_volver_a_pedir(pedido_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user),
                        usuario=Depends(usuario_actual)):
    return seguimiento_service.volver_a_pedir(db, user["id"], usuario.id, pedido_id)


# ------------------------------------------------------------------ datos del cliente (D-13)

@router.get("/cliente")
def get_cliente(db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    return datos_cliente(db, usuario.id)


@router.put("/cliente")
def put_cliente(data: ClienteIn, db: Session = Depends(get_db), usuario=Depends(usuario_actual)):
    guardar_datos(db, usuario.id, **data.model_dump(exclude_unset=True))
    return datos_cliente(db, usuario.id)
