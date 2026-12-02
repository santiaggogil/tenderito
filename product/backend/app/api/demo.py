"""POST /api/v1/demo/cargar — carga los datos de demostración una sola vez.

Protegido con el header ``X-Demo-Token`` (variable DEMO_SEED_TOKEN). Si DEMO_SEED_TOKEN está vacía,
el endpoint no existe (404). Pensado para Render gratuito, que no ofrece consola para ejecutar scripts.
"""
import hmac

from fastapi import APIRouter, Depends, Header, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.services.catalogo_service import error
from app.services.demo_service import cargar_demo

router = APIRouter(prefix="/demo", tags=["demo"])


class DemoIn(BaseModel):
    # Tu id numérico de Telegram (p. ej. de @userinfobot) para quedar como administrador de la tienda demo.
    admin_telegram_id: str | None = None


@router.post("/cargar", status_code=status.HTTP_201_CREATED)
def post_cargar_demo(data: DemoIn | None = None, x_demo_token: str | None = Header(None), db: Session = Depends(get_db)):
    if not settings.DEMO_SEED_TOKEN:
        raise error(404, "NOT_FOUND", "Not Found")
    if not x_demo_token or not hmac.compare_digest(x_demo_token, settings.DEMO_SEED_TOKEN):
        raise error(403, "ACCESS_DENIED", "Token de demostración inválido")
    return cargar_demo(db, data.admin_telegram_id if data else None)
