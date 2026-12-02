"""Contexto activo del usuario en el bot (HU-32, HU-33).

Un usuario puede ser Administrador, Empleado o Domiciliario en varias tiendas (D-03) y, además,
siempre puede comprar como Cliente. El contexto elegido con "Cambiar de rol" se guarda en
``usuarios.rol_activo`` / ``usuarios.tienda_activa_id`` (persistente entre sesiones). Si el rol
guardado ya no está activo (p. ej. lo desactivaron), se usa el predeterminado: el primero de
``roles_activos`` (Administrador > Empleado > Domiciliario > Cliente).

El contexto solo decide qué menú se muestra: cada operación vuelve a verificar permisos.
"""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.exceptions import BaseAppException
from app.models.tienda import ADMIN, DOMICILIARIO, EMPLEADO, RolTienda, Tienda, Usuario

CLIENTE = "cliente"
ORDEN_ROL = {ADMIN: 0, EMPLEADO: 1, DOMICILIARIO: 2, CLIENTE: 3}
EMOJI_ROL = {ADMIN: "🏪", EMPLEADO: "👷", DOMICILIARIO: "🛵", CLIENTE: "🛒"}
NOMBRE_ROL = {ADMIN: "Administrador", EMPLEADO: "Empleado", DOMICILIARIO: "Domiciliario", CLIENTE: "Cliente"}
NOMBRE_PERMISO_CORTO = (("perm_pedidos", "pedidos"), ("perm_catalogo", "catálogo"),
                        ("perm_disponibilidad", "disponibilidad"))


@dataclass(frozen=True)
class Contexto:
    rol: str
    tienda_id: int | None = None
    tienda: str | None = None
    permisos: tuple[str, ...] = ()

    @property
    def clave(self) -> str:
        """Para el callback_data: ``rol_set_<rol>_<tienda o 0>``."""
        return f"{self.rol}_{self.tienda_id or 0}"

    @property
    def etiqueta(self) -> str:
        """'🏪 Administrador · MercaTodo', '👷 Empleado · MercaTodo (pedidos, catálogo)', '🛒 Cliente'."""
        texto = f"{EMOJI_ROL[self.rol]} {NOMBRE_ROL[self.rol]}"
        if self.tienda:
            texto += f" · {self.tienda}"
        if self.rol == EMPLEADO:
            texto += f" ({', '.join(self.permisos)})" if self.permisos else " (sin permisos aún)"
        return texto


CONTEXTO_CLIENTE = Contexto(CLIENTE)


def _usuario(db: Session, telegram_id) -> Usuario | None:
    return db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()


def es_usuario_nuevo(db: Session, telegram_id) -> bool:
    """Nuevo = nunca ha usado el producto (no tiene registro de usuario)."""
    return _usuario(db, telegram_id) is None


def roles_activos(db: Session, telegram_id) -> list[Contexto]:
    """Roles activos del usuario por tienda, ordenados por rol y tienda; Cliente siempre al final."""
    usuario = _usuario(db, telegram_id)
    if usuario is None:
        return [CONTEXTO_CLIENTE]
    filas = (db.query(RolTienda, Tienda).join(Tienda, Tienda.id == RolTienda.tienda_id)
             .filter(RolTienda.usuario_id == usuario.id, RolTienda.activo == True)  # noqa: E712
             .all())
    roles = []
    for r, t in filas:
        if r.rol not in ORDEN_ROL:
            continue
        permisos = tuple(n for campo, n in NOMBRE_PERMISO_CORTO if getattr(r, campo)) if r.rol == EMPLEADO else ()
        roles.append(Contexto(r.rol, t.id, t.nombre, permisos))
    roles.sort(key=lambda c: (ORDEN_ROL[c.rol], c.tienda.lower(), c.tienda_id))
    # Un mismo rol en la misma tienda no se repite.
    unicos = list(dict.fromkeys(roles))
    return [*unicos, CONTEXTO_CLIENTE]


def contexto_actual(db: Session, telegram_id) -> Contexto:
    roles = roles_activos(db, telegram_id)
    usuario = _usuario(db, telegram_id)
    if usuario is not None and usuario.rol_activo:
        for c in roles:
            if c.rol == usuario.rol_activo and (c.tienda_id or None) == (usuario.tienda_activa_id or None):
                return c
    return roles[0]


def elegir_contexto(db: Session, telegram_id, rol: str, tienda_id: int | None) -> Contexto:
    """Guarda el contexto elegido; solo se puede elegir un rol activo del propio usuario."""
    tienda_id = tienda_id or None
    for c in roles_activos(db, telegram_id):
        if c.rol == rol and c.tienda_id == tienda_id:
            usuario = _usuario(db, telegram_id)
            if usuario is not None:
                usuario.rol_activo, usuario.tienda_activa_id = c.rol, c.tienda_id
                db.commit()
            return c
    raise BaseAppException(
        "ROL_NO_DISPONIBLE",
        "Ese rol ya no está activo para ti. Elige otro de la lista o pide al administrador que te vuelva a invitar.",
        status_code=403,
    )


def contexto_en_tienda(db: Session, telegram_id, tienda_id: int) -> Contexto | None:
    """Rol de gestión (Administrador o Empleado) del usuario en la tienda, si lo tiene."""
    for c in roles_activos(db, telegram_id):
        if c.tienda_id == tienda_id and c.rol in (ADMIN, EMPLEADO):
            return c
    return None


def registrar_usuario(db: Session, telegram_id, nombre: str | None) -> Usuario:
    """Crea el usuario la primera vez que elige qué quiere hacer (deja de ser 'nuevo')."""
    usuario = _usuario(db, telegram_id)
    if usuario is None:
        usuario = Usuario(telegram_id=str(telegram_id), nombre=nombre or "Veci")
        db.add(usuario)
        db.commit()
    return usuario


def encabezado_aviso(rol: str, tienda: str | None) -> str:
    """Primera línea de los avisos que envía el bot: a qué rol y tienda van dirigidos (HU-33)."""
    if rol == "equipo":
        return f"📣 Para: 🏪 Equipo de «{tienda}» (administración)"
    texto = f"📣 Para: {EMOJI_ROL[rol]} {NOMBRE_ROL[rol]}"
    return texto + (f" · «{tienda}»" if tienda else "")
