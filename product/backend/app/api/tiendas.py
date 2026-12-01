from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.security import get_current_user
from app.schemas.tienda import TiendaCreate, TiendaResponse, HorarioConfig, ModalidadEntregaConfig, ZonaEnvioCreate, CategoriaCreate
from app.services.tienda_service import registrar_tienda, obtener_usuario_id, configurar_horarios, configurar_modalidades, registrar_zona
from app.services.catalogo_service import registrar_categoria

router = APIRouter(prefix="/tiendas", tags=["tiendas"])

@router.post("/", response_model=TiendaResponse, status_code=status.HTTP_201_CREATED)
def create_tienda(data: TiendaCreate, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return registrar_tienda(db, data, user)

@router.post("/{tienda_id}/horarios", status_code=status.HTTP_200_OK)
def update_horarios(tienda_id: int, data: HorarioConfig, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    configurar_horarios(db, tienda_id, obtener_usuario_id(db, user["id"]), data)
    return {"message": "Horarios actualizados"}

@router.post("/{tienda_id}/modalidades", status_code=status.HTTP_200_OK)
def update_modalidades(tienda_id: int, data: ModalidadEntregaConfig, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    configurar_modalidades(db, tienda_id, obtener_usuario_id(db, user["id"]), data)
    return {"message": "Modalidades actualizadas"}

@router.post("/{tienda_id}/zonas", status_code=status.HTTP_201_CREATED)
def add_zona(tienda_id: int, data: ZonaEnvioCreate, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    registrar_zona(db, tienda_id, obtener_usuario_id(db, user["id"]), data)
    return {"message": "Zona registrada"}

@router.post("/{tienda_id}/categorias", status_code=status.HTTP_201_CREATED)
def add_categoria(tienda_id: int, data: CategoriaCreate, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    registrar_categoria(db, tienda_id, obtener_usuario_id(db, user["id"]), data)
    return {"message": "Categoría registrada"}
