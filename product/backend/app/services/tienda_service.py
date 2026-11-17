from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.models.tienda import Tienda, Usuario, RolTienda, Horario, ZonaEnvio
from app.schemas.tienda import TiendaCreate, HorarioConfig, ModalidadEntregaConfig, ZonaEnvioCreate
from fastapi import HTTPException, status
from app.services.auth_service import verificar_acceso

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

def configurar_horarios(db: Session, tienda_id: int, user_id: int, data: HorarioConfig):
    verificar_acceso(db, user_id, tienda_id, "disponibilidad")
    db.query(Horario).filter(Horario.tienda_id == tienda_id).delete()
    for h in data.horarios:
        if h.apertura >= h.cierre:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": "HORARIO_INVALIDO", "message": "La apertura debe ser anterior al cierre"})
        horario = Horario(tienda_id=tienda_id, dia_semana=h.dia_semana, apertura=h.apertura, cierre=h.cierre)
        db.add(horario)
    db.commit()

def configurar_modalidades(db: Session, tienda_id: int, user_id: int, data: ModalidadEntregaConfig):
    verificar_acceso(db, user_id, tienda_id, "disponibilidad")
    tienda = db.query(Tienda).filter(Tienda.id == tienda_id).first()
    if not tienda:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "TIENDA_NOT_FOUND", "message": "Tienda no encontrada"})
    tienda.recogida_tienda = data.recogida_tienda
    tienda.domicilio = data.domicilio
    tienda.pedido_minimo = data.pedido_minimo
    db.commit()

def registrar_zona(db: Session, tienda_id: int, user_id: int, data: ZonaEnvioCreate):
    verificar_acceso(db, user_id, tienda_id, "disponibilidad")
    zona = ZonaEnvio(tienda_id=tienda_id, nombre=data.nombre, tarifa=data.tarifa)
    db.add(zona)
    db.commit()