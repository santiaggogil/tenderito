from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.models.tienda import RolTienda, EventoSeguridad

def verificar_acceso(db: Session, usuario_id: int, tienda_id: int, permiso: str) -> bool:
    roles = db.query(RolTienda).filter(
        RolTienda.usuario_id == usuario_id, 
        RolTienda.tienda_id == tienda_id,
        RolTienda.activo == True
    ).all()

    permitido = any(
        (r.rol == 'admin') or 
        (r.rol == 'empleado' and (
            (permiso == 'disponibilidad' and r.perm_disponibilidad) or
            (permiso == 'pedidos' and r.perm_pedidos) or
            (permiso == 'catalogo' and r.perm_catalogo)
        ))
        for r in roles
    )

    evento = EventoSeguridad(
        usuario_id=usuario_id, tienda_id=tienda_id,
        accion=f"acceso_{permiso}", resultado="permitido" if permitido else "denegado"
    )
    db.add(evento)
    db.commit()

    if not permitido:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": "ACCESS_DENIED", "message": "No tiene permisos"})
    return True