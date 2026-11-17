from pydantic import BaseModel, Field
from typing import List
from datetime import time
from app.schemas.base import BaseResponse

class TiendaCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    direccion: str = Field(..., min_length=1, max_length=200)
    telefono: str = Field(..., min_length=7, max_length=20)
    categoria: str = Field(..., min_length=1, max_length=50)

class HorarioCreate(BaseModel):
    dia_semana: int = Field(..., ge=0, le=6)
    apertura: time
    cierre: time

class HorarioConfig(BaseModel):
    horarios: List[HorarioCreate]

class ModalidadEntregaConfig(BaseModel):
    recogida_tienda: bool
    domicilio: bool
    pedido_minimo: float = Field(..., ge=0)

class ZonaEnvioCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    # tarifa >= 0 la valida el servicio (TARIFA_INVALIDA, 422) para que API y bot den el mismo error.
    tarifa: float

class TiendaResponse(BaseResponse):
    id: int
    nombre: str