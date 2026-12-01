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
    asignacion_domiciliario: bool = False

class ZonaEnvioCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    tarifa: float

class CategoriaCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    orden: int = Field(0, ge=0)

class TiendaResponse(BaseResponse):
    id: int
    nombre: str
