from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.models.tienda import RolTienda, EventoSeguridad

def verificar_acceso(db: Session, usuario_id: int, tienda_id: int, permiso: str) -> bool:
    rol = db.query(RolTienda).filter(
        RolTienda.usuario_id == usuario_id, 
        RolTienda.tienda_id == tienda_id,
        RolTienda.activo == True
    ).first()

    permitido = False
    if rol:
        if rol.rol == 'admin':
            permitido = True
        elif rol.rol == 'empleado':
            if permiso == 'disponibilidad' and rol.perm_disponibilidad: permitido = True
            elif permiso == 'pedidos' and rol.perm_pedidos: permitido = True
            elif permiso == 'catalogo' and rol.perm_catalogo: permitido = True

    evento = EventoSeguridad(
        usuario_id=usuario_id,
        tienda_id=tienda_id,
        accion=f"acceso_{permiso}",
        resultado="permitido" if permitido else "denegado"
    )
    db.add(evento)
    db.commit()

    if not permitido:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "ACCESS_DENIED", "message": "No tiene permisos para esta acción"}
        )
    return True