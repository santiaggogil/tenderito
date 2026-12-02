"""API del panel de la tienda en la Mini App (HU-41, HU-42).

Todo exige ``Authorization: tma <initData>`` y ``verificar_acceso(..., "pedidos")`` sobre la tienda de la
ruta (AC-131). Las acciones notifican igual que el bot (AC-134): cliente (HU-27), alertas de inventario
(HU-11) y domiciliario asignado (AC-058). DD-08: un fallo al notificar no revierte la operación.
"""
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.services import fotos_service, notificaciones_service, panel_service

router = APIRouter(prefix="/panel", tags=["panel"])


class CambioEstadoIn(BaseModel):
    destino: str = Field(max_length=20)
    motivo: str | None = Field(default=None, max_length=300)


class AsignacionIn(BaseModel):
    domiciliario_id: int


@router.get("/tiendas/{tienda_id}")
def get_resumen(tienda_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return panel_service.resumen(db, user["id"], tienda_id)


@router.get("/tiendas/{tienda_id}/ventas")
def get_ventas(tienda_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return panel_service.ventas(db, user["id"], tienda_id)


@router.get("/tiendas/{tienda_id}/pedidos/{pedido_id}")
def get_pedido(tienda_id: int, pedido_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return panel_service.detalle(db, user["id"], tienda_id, pedido_id)


@router.post("/tiendas/{tienda_id}/pedidos/{pedido_id}/estado")
async def post_estado(tienda_id: int, pedido_id: int, data: CambioEstadoIn, db: Session = Depends(get_db),
                      user: dict = Depends(get_current_user)):
    info, alertas = panel_service.cambiar_estado(db, user["id"], tienda_id, pedido_id, data.destino, data.motivo)
    await notificaciones_service.notificar_cambio_estado(info)
    await notificaciones_service.notificar_alertas(alertas)
    return panel_service.detalle(db, user["id"], tienda_id, pedido_id)


@router.post("/tiendas/{tienda_id}/pedidos/{pedido_id}/domiciliario")
async def post_domiciliario(tienda_id: int, pedido_id: int, data: AsignacionIn, db: Session = Depends(get_db),
                            user: dict = Depends(get_current_user)):
    info = panel_service.asignar(db, user["id"], tienda_id, pedido_id, data.domiciliario_id)
    await notificaciones_service.notificar_asignacion(info)
    return panel_service.detalle(db, user["id"], tienda_id, pedido_id)


@router.get("/tiendas/{tienda_id}/pedidos/{pedido_id}/comprobante")
async def get_comprobante(tienda_id: int, pedido_id: int, db: Session = Depends(get_db),
                          user: dict = Depends(get_current_user)):
    file_id = panel_service.comprobante(db, user["id"], tienda_id, pedido_id)
    contenido, tipo = await fotos_service.obtener_foto(file_id)
    return Response(content=contenido, media_type=tipo, headers={"Cache-Control": "private, no-store"})
