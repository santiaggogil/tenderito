"""Esquemas del flujo del cliente (RF-018, RF-019). Las reglas con mensaje propio van en servicios."""
from typing import Optional

from pydantic import BaseModel, Field


class ItemCarritoIn(BaseModel):
    producto_id: int
    cantidad: int = 1


class CantidadIn(BaseModel):
    cantidad: int


class LineaEsperada(BaseModel):
    producto_id: int
    cantidad: int
    precio_unitario: int
    descuento: int = 0


class ResumenEsperado(BaseModel):
    """Lo que el cliente vio en el resumen; si al registrar algo difiere, se informa (D-20)."""
    items: list[LineaEsperada]
    costo_domicilio: int = 0
    total: int


class CheckoutIn(BaseModel):
    modalidad: str
    zona_id: Optional[int] = None
    direccion: Optional[str] = Field(None, max_length=300)
    nombre: Optional[str] = Field(None, max_length=100)
    telefono: Optional[str] = Field(None, max_length=30)
    medio_pago: str
    observaciones: Optional[str] = Field(None, max_length=500)
    acepta_autorizacion: bool = False
    esperado: Optional[ResumenEsperado] = None


class ClienteIn(BaseModel):
    nombre: Optional[str] = Field(None, max_length=100)
    telefono: Optional[str] = Field(None, max_length=30)
    direccion: Optional[str] = Field(None, max_length=300)
    zona_id: Optional[int] = None
