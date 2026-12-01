"""Esquemas del catálogo e inventario (HU-06 a HU-10).

Las reglas de negocio con mensaje propio (precio > 0, duplicados, modo de inventario)
se validan en los servicios para responder siempre {"code", "message"} legibles.
"""
from typing import Optional

from pydantic import BaseModel, Field


class CategoriaUpdate(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=100)
    orden: Optional[int] = Field(None, ge=0)


class CategoriaResponse(BaseModel):
    id: int
    nombre: str
    orden: int

    model_config = {"from_attributes": True}


class ProductoCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    descripcion: str = Field("", max_length=500)
    categoria_id: int
    unidad: str = Field(..., min_length=1, max_length=30)
    precio: int
    foto_file_id: str = Field(..., min_length=1)


class ProductoUpdate(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=100)
    descripcion: Optional[str] = Field(None, max_length=500)
    categoria_id: Optional[int] = None
    unidad: Optional[str] = Field(None, min_length=1, max_length=30)
    precio: Optional[int] = None
    foto_file_id: Optional[str] = Field(None, min_length=1)


class InventarioConfig(BaseModel):
    modo: str
    existencias: Optional[int] = None
    umbral_bajo: Optional[int] = None
    disponible: Optional[bool] = None


class CantidadExistencias(BaseModel):
    existencias: int


class EstadoDisponibilidad(BaseModel):
    disponible: bool


class ProductoCatalogo(BaseModel):
    id: int
    nombre: str
    descripcion: str
    categoria_id: int
    unidad: str
    precio: int
    foto_file_id: str
    modo_inventario: str
    existencias: Optional[int]
    disponible: bool
