from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.models.tienda import Tienda, Usuario, RolTienda
from app.schemas.tienda import TiendaCreate
from fastapi import HTTPException, status

def registrar_tienda(db: Session, data: TiendaCreate, telegram_user: dict) -> Tienda:
    usuario = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_user['id'])).first()
    if not usuario:
        usuario = Usuario(telegram_id=str(telegram_user['id']), nombre=telegram_user.get('first_name', 'Usuario'))
        db.add(usuario)
        db.flush()

    tienda = Tienda(nombre=data.nombre, direccion=data.direccion, telefono=data.telefono, categoria=data.categoria)
    try:
        db.add(tienda)
        db.flush()
        rol = RolTienda(usuario_id=usuario.id, tienda_id=tienda.id, rol='admin', activo=True)
        db.add(rol)
        db.commit()
        return tienda
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": "TIENDA_DUPLICADA", "message": "Ya existe una tienda con ese nombre y dirección"})