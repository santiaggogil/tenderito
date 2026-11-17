from sqlalchemy.orm import Session
from app.models.tienda import RolTienda, EventoSeguridad

def verificar_acceso(db: Session, usuario_id: int, tienda_id: int, permiso: str) -> bool:
    rol = db.query(RolTienda).filter(RolTienda.usuario_id == usuario_id, RolTienda.tienda_id == tienda_id).first()
    permitido = rol is not None and (rol.rol == 'admin' or rol.rol == permiso)
    
    evento = EventoSeguridad(
        usuario_id=usuario_id,
        tienda_id=tienda_id,
        accion=f"acceso_{permiso}",
        resultado="permitido" if permitido else "denegado"
    )
    db.add(evento)
    db.commit()
    return permitido