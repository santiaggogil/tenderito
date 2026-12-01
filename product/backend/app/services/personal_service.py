"""Personal de la tienda (CMP-02): invitaciones (RF-004) y permisos de empleados (RF-005).

- Solo el Administrador de la tienda gestiona el personal (BR-006): ``verificar_acceso(..., "personal")``
  deja pasar al rol admin y deniega a cualquier empleado (y registra el evento de seguridad).
- Invitación: código de un solo uso que vence a las 24 h; fija rol y permisos al generarla (D-02).
- Un usuario puede tener roles en varias tiendas; los permisos se evalúan por tienda (D-03).
- Desactivar revoca el acceso de inmediato y conserva el historial (D-04): la fila no se borra.
"""
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models.pedido import LISTO, Pedido, utc_ahora
from app.models.tienda import ADMIN, DOMICILIARIO, EMPLEADO, EventoSeguridad, Invitacion, RolTienda, Tienda, Usuario
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error
from app.services.cliente_service import obtener_o_crear_usuario

VIGENCIA_INVITACION = timedelta(hours=24)
PREFIJO_ENLACE = "inv_"
ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin 0/O ni 1/I: se puede dictar o escribir
LARGO_CODIGO = 8
NOMBRE_ROL = {ADMIN: "Administrador", EMPLEADO: "Empleado", DOMICILIARIO: "Domiciliario"}
PERMISOS_EMPLEADO = ("perm_disponibilidad", "perm_pedidos", "perm_catalogo")
NOMBRE_PERMISO = {"perm_disponibilidad": "Gestionar disponibilidad", "perm_pedidos": "Gestionar pedidos",
                  "perm_catalogo": "Gestionar catálogo"}


def _solo_admin(db: Session, usuario_id: int, tienda_id: int) -> None:
    verificar_acceso(db, usuario_id, tienda_id, "personal")


def _evento(db: Session, usuario_id: int, tienda_id: int, accion: str) -> None:
    db.add(EventoSeguridad(usuario_id=usuario_id, tienda_id=tienda_id, accion=accion, resultado="denegado"))
    db.commit()


def rol_de_tienda(db: Session, tienda_id: int, admin_id: int, rol_id: int) -> RolTienda:
    """AC-015: el rol debe pertenecer a la tienda del administrador; si no, se registra el intento."""
    rol = db.get(RolTienda, rol_id)
    if rol is None or rol.tienda_id != tienda_id:
        _evento(db, admin_id, tienda_id, "gestionar_personal_ajeno")
        raise error(403, "ACCESS_DENIED", "Ese usuario no pertenece a tu tienda")
    return rol


# ------------------------------------------------------------------ invitaciones (HU-04)

def _codigo_nuevo(db: Session) -> str:
    while True:
        codigo = "".join(secrets.choice(ALFABETO) for _ in range(LARGO_CODIGO))
        if not db.query(Invitacion.id).filter(Invitacion.codigo == codigo).first():
            return codigo


def crear_invitacion(
    db: Session, tienda_id: int, admin_id: int, rol: str,
    perm_disponibilidad: bool = False, perm_pedidos: bool = False, perm_catalogo: bool = False,
) -> Invitacion:
    _solo_admin(db, admin_id, tienda_id)
    if rol not in (EMPLEADO, DOMICILIARIO):
        raise error(422, "ROL_INVALIDO", "Solo se invita a empleados o domiciliarios")
    es_empleado = rol == EMPLEADO
    ahora = utc_ahora()
    inv = Invitacion(
        tienda_id=tienda_id, codigo=_codigo_nuevo(db), rol=rol, creada_por=admin_id, creada_en=ahora,
        expira_en=ahora + VIGENCIA_INVITACION,
        perm_disponibilidad=es_empleado and perm_disponibilidad, perm_pedidos=es_empleado and perm_pedidos,
        perm_catalogo=es_empleado and perm_catalogo,
    )
    db.add(inv)
    db.commit()
    return inv


def normalizar_codigo(texto: str) -> str:
    """Acepta 'abcd2345', ' ABCD 2345 ' o 'inv_ABCD2345' (deep link)."""
    codigo = "".join((texto or "").split()).upper()
    return codigo[len(PREFIJO_ENLACE):] if codigo.startswith(PREFIJO_ENLACE.upper()) else codigo


def aceptar_invitacion(db: Session, codigo: str, tg_user: dict) -> dict:
    """AC-010 / AC-012 / AC-065 / AC-066: vincula al usuario con el rol en esa tienda."""
    codigo = normalizar_codigo(codigo)
    inv = (db.query(Invitacion).filter(Invitacion.codigo == codigo).with_for_update().first() if codigo else None)
    invalida = error(409, "INVITACION_INVALIDA",
                     "El código de invitación no es válido: no existe, ya fue usado o venció (dura 24 horas). "
                     "Pide una nueva invitación al administrador de la tienda.")
    if inv is None or inv.usada_por is not None or inv.rol not in (EMPLEADO, DOMICILIARIO):
        raise invalida
    if inv.expira_en is None or utc_ahora() >= inv.expira_en:
        raise invalida
    usuario = obtener_o_crear_usuario(db, tg_user)
    if db.query(RolTienda).filter(RolTienda.usuario_id == usuario.id, RolTienda.tienda_id == inv.tienda_id,
                                  RolTienda.rol == ADMIN, RolTienda.activo == True).first():  # noqa: E712
        raise error(409, "YA_ES_ADMIN", "Ya eres administrador de esta tienda")
    rol = db.query(RolTienda).filter(RolTienda.usuario_id == usuario.id, RolTienda.tienda_id == inv.tienda_id,
                                     RolTienda.rol == inv.rol).first()
    if rol is not None and rol.activo:
        raise error(409, "ROL_EXISTENTE", f"Ya eres {NOMBRE_ROL[inv.rol].lower()} de esta tienda")
    if rol is None:  # roles en otras tiendas no se tocan (D-03)
        rol = RolTienda(usuario_id=usuario.id, tienda_id=inv.tienda_id, rol=inv.rol)
        db.add(rol)
    rol.activo = True  # una invitación nueva reactiva a alguien desactivado
    rol.perm_disponibilidad, rol.perm_pedidos, rol.perm_catalogo = (
        bool(inv.perm_disponibilidad), bool(inv.perm_pedidos), bool(inv.perm_catalogo))
    inv.usada_por, inv.usada_en = usuario.id, utc_ahora()
    db.commit()
    tienda = db.get(Tienda, inv.tienda_id)
    return {"tienda_id": tienda.id, "tienda": tienda.nombre, "rol": inv.rol, "rol_nombre": NOMBRE_ROL[inv.rol],
            "permisos": [NOMBRE_PERMISO[p] for p in PERMISOS_EMPLEADO if getattr(rol, p)],
            "usuario": usuario.nombre, "admins": _admins(db, tienda.id)}


def _admins(db: Session, tienda_id: int) -> list[str]:
    filas = (db.query(Usuario.telegram_id).join(RolTienda, RolTienda.usuario_id == Usuario.id)
             .filter(RolTienda.tienda_id == tienda_id, RolTienda.rol == ADMIN, RolTienda.activo == True).all())  # noqa: E712
    return [t for (t,) in filas]


# ------------------------------------------------------------------ lista, desactivación y permisos

def _fila(db: Session, r: RolTienda) -> dict:
    u = db.get(Usuario, r.usuario_id)
    return {"rol_id": r.id, "usuario_id": u.id, "nombre": u.nombre, "rol": r.rol, "rol_nombre": NOMBRE_ROL.get(r.rol, r.rol),
            "activo": r.activo, **{p: bool(getattr(r, p)) for p in PERMISOS_EMPLEADO}}


def listar_personal(db: Session, tienda_id: int, admin_id: int) -> list[dict]:
    _solo_admin(db, admin_id, tienda_id)
    roles = (db.query(RolTienda).filter(RolTienda.tienda_id == tienda_id, RolTienda.rol.in_((EMPLEADO, DOMICILIARIO)))
             .order_by(RolTienda.activo.desc(), RolTienda.rol, RolTienda.id).all())
    return [_fila(db, r) for r in roles]


def ver_personal(db: Session, tienda_id: int, admin_id: int, rol_id: int) -> dict:
    _solo_admin(db, admin_id, tienda_id)
    rol = rol_de_tienda(db, tienda_id, admin_id, rol_id)
    datos = _fila(db, rol)
    datos["pedidos_asignados"] = db.query(Pedido).filter(
        Pedido.tienda_id == tienda_id, Pedido.domiciliario_id == rol.usuario_id, Pedido.estado.in_((LISTO, "DESPACHADO"))
    ).count() if rol.rol == DOMICILIARIO else 0
    return datos


def desactivar(db: Session, tienda_id: int, admin_id: int, rol_id: int) -> dict:
    """AC-011 / D-04: revoca el acceso de inmediato (la confirmación con resumen la pide el bot, AC-067).

    Los pedidos Listo asignados a un domiciliario desactivado quedan sin asignar para reasignarlos.
    """
    _solo_admin(db, admin_id, tienda_id)
    rol = rol_de_tienda(db, tienda_id, admin_id, rol_id)
    if rol.rol == ADMIN:
        raise error(409, "NO_PERMITIDO", "No se puede desactivar a un administrador")
    if not rol.activo:
        raise error(409, "YA_INACTIVO", "Ese usuario ya está desactivado")
    rol.activo = False
    liberados = 0
    if rol.rol == DOMICILIARIO:
        liberados = (db.query(Pedido).filter(Pedido.tienda_id == tienda_id, Pedido.domiciliario_id == rol.usuario_id,
                                             Pedido.estado == LISTO)
                     .update({Pedido.domiciliario_id: None}, synchronize_session=False))
    db.commit()
    return {**_fila(db, rol), "pedidos_liberados": liberados}


def actualizar_permisos(db: Session, tienda_id: int, admin_id: int, rol_id: int, permisos: dict) -> dict:
    """AC-013: guarda y aplica de inmediato (verificar_acceso lee la fila en cada operación)."""
    _solo_admin(db, admin_id, tienda_id)
    rol = rol_de_tienda(db, tienda_id, admin_id, rol_id)
    if rol.rol != EMPLEADO:
        raise error(409, "NO_PERMITIDO", "Solo los empleados tienen permisos configurables")
    if not rol.activo:
        raise error(409, "YA_INACTIVO", "El empleado está desactivado; invítalo de nuevo para reactivarlo")
    for p in PERMISOS_EMPLEADO:
        if p in permisos:
            setattr(rol, p, bool(permisos[p]))
    db.commit()
    return _fila(db, rol)


# ------------------------------------------------------------------ roles del usuario

def es_domiciliario_activo(db: Session, usuario_id: int, tienda_id: int | None = None) -> bool:
    q = db.query(RolTienda).filter(RolTienda.usuario_id == usuario_id, RolTienda.rol == DOMICILIARIO,
                                   RolTienda.activo == True)  # noqa: E712
    if tienda_id is not None:
        q = q.filter(RolTienda.tienda_id == tienda_id)
    return q.first() is not None
