from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.security import get_current_user
from app.schemas.tienda import TiendaCreate, TiendaResponse
from app.services.tienda_service import registrar_tienda

router = APIRouter(prefix="/tiendas", tags=["tiendas"])

@router.post("/", response_model=TiendaResponse, status_code=status.HTTP_201_CREATED)
def create_tienda(data: TiendaCreate, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return registrar_tienda(db, data, user)