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

def obtener_usuario_id(db: Session, telegram_id) -> int:
    """Traduce el id de Telegram al id interno de Usuario (el que usan los roles)."""
    usuario = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    if not usuario:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "ACCESS_DENIED", "message": "No tiene permisos"})
    return usuario.id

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

def _normalizar_nombre(nombre: str) -> str:
    return " ".join(nombre.split()).casefold()

def registrar_zona(db: Session, tienda_id: int, user_id: int, data: ZonaEnvioCreate) -> ZonaEnvio:
    """Zona única por (tienda_id, nombre), sin distinguir mayúsculas ni espacios (AC-094).

    La validación se hace aquí y no solo en la BD: la restricción UNIQUE es sensible a
    mayúsculas y puede no existir en bases creadas antes de añadirla.
    """
    verificar_acceso(db, user_id, tienda_id, "disponibilidad")
    nombre = data.nombre.strip()
    if data.tarifa is None or data.tarifa < 0:
        raise HTTPException(status_code=422, detail={"code": "TARIFA_INVALIDA", "message": "La tarifa no puede ser negativa"})
    clave = _normalizar_nombre(nombre)
    existentes = db.query(ZonaEnvio.nombre).filter(ZonaEnvio.tienda_id == tienda_id).all()
    if any(_normalizar_nombre(n) == clave for (n,) in existentes):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "ZONA_DUPLICADA", "message": f"Ya existe una zona llamada «{nombre}» en esta tienda"})
    zona = ZonaEnvio(tienda_id=tienda_id, nombre=nombre, tarifa=data.tarifa)
    try:
        db.add(zona)
        db.commit()
    except IntegrityError:  # carrera con otra inserción: la restricción de la BD es la última barrera
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "ZONA_DUPLICADA", "message": f"Ya existe una zona llamada «{nombre}» en esta tienda"})
    return zona