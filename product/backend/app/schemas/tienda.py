from pydantic import BaseModel, Field
from app.schemas.base import BaseResponse

class TiendaCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    direccion: str = Field(..., min_length=1, max_length=200)
    telefono: str = Field(..., min_length=7, max_length=20)
    categoria: str = Field(..., min_length=1, max_length=50)

class TiendaResponse(BaseResponse):
    id: int
    nombre: str