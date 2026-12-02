"""POST /api/v1/diagnostico/cliente — la Mini App reporta aquí los fallos de red o de respuesta.

Telegram no deja ver fácilmente la consola del WebView: con esto el fallo queda en los logs del
servidor (Render) con la ruta, el tipo y el detalle. Solo registra (no guarda nada en la base).
La autenticación es opcional para poder reportar también fallos de autenticación.
"""
import logging

from fastapi import APIRouter, Header, Response
from pydantic import BaseModel, Field

from app.core.security import verify_telegram_auth

router = APIRouter(prefix="/diagnostico", tags=["diagnostico"])
logger = logging.getLogger("miniapp")


class FalloCliente(BaseModel):
    tipo: str = Field(..., max_length=40)          # SIN_CONEXION | TIEMPO_AGOTADO | HTTP | RESPUESTA_INVALIDA
    metodo: str = Field("GET", max_length=10)
    ruta: str = Field(..., max_length=200)
    estado: int | None = None
    detalle: str = Field("", max_length=1000)
    agente: str = Field("", max_length=300)


@router.post("/cliente", status_code=204)
def post_fallo_cliente(data: FalloCliente, authorization: str | None = Header(None)):
    usuario = None
    if authorization and authorization.startswith("tma "):
        usuario = (verify_telegram_auth(authorization[4:]) or {}).get("id")
    logger.warning("Mini App: %s en %s %s (estado=%s, usuario=%s): %s | %s", data.tipo, data.metodo, data.ruta,
                   data.estado, usuario or "sin verificar", data.detalle, data.agente)
    return Response(status_code=204)
