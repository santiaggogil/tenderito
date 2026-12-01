"""Clientes y privacidad (CMP-07): identidad por Telegram (D-13) y autorización Ley 1581 (D-28)."""
from sqlalchemy.orm import Session

from app.models.pedido import AutorizacionDatos, Cliente, utc_ahora
from app.models.tienda import Usuario, ZonaEnvio
from app.services.catalogo_service import error, limpiar

VERSION_AUTORIZACION = "v1-2026-12"
TEXTO_AUTORIZACION = (
    "Autorizo de manera previa, expresa e informada el tratamiento de mis datos personales "
    "(nombre, teléfono y dirección) para gestionar y entregar mis pedidos, conforme a la Ley 1581 "
    "de 2012 y sus decretos reglamentarios. Mis datos solo serán visibles para la tienda del pedido "
    "y el domiciliario asignado mientras la entrega esté activa. Puedo consultar, actualizar o "
    "solicitar la supresión de mis datos en cualquier momento desde el bot."
)


def obtener_o_crear_usuario(db: Session, tg_user: dict) -> Usuario:
    """El cliente se identifica por su cuenta de Telegram; no necesita registrarse (D-13)."""
    if not tg_user or tg_user.get("id") is None:
        raise error(401, "AUTH_FAILED", "No se pudo identificar tu cuenta de Telegram")
    usuario = db.query(Usuario).filter(Usuario.telegram_id == str(tg_user["id"])).first()
    if not usuario:
        usuario = Usuario(telegram_id=str(tg_user["id"]), nombre=tg_user.get("first_name") or "Cliente")
        db.add(usuario)
        db.commit()
    return usuario


def obtener_cliente(db: Session, usuario_id: int) -> Cliente | None:
    return db.query(Cliente).filter(Cliente.usuario_id == usuario_id).first()


def tiene_autorizacion(db: Session, cliente: Cliente | None) -> bool:
    if cliente is None:
        return False
    return db.query(AutorizacionDatos).filter(
        AutorizacionDatos.cliente_id == cliente.id,
        AutorizacionDatos.version_texto == VERSION_AUTORIZACION,
    ).first() is not None


def datos_cliente(db: Session, usuario_id: int) -> dict:
    """Datos guardados para precargar el checkout (AC-078)."""
    c = obtener_cliente(db, usuario_id)
    return {
        "nombre": c.nombre if c else None,
        "telefono": c.telefono if c else None,
        "direccion": c.direccion if c else None,
        "zona_id": c.zona_id if c else None,
        "autorizacion_vigente": tiene_autorizacion(db, c),
        "version_autorizacion": VERSION_AUTORIZACION,
        "texto_autorizacion": TEXTO_AUTORIZACION,
    }


def validar_telefono(telefono: str) -> str:
    digitos = "".join(ch for ch in (telefono or "") if ch.isdigit())
    if not 7 <= len(digitos) <= 15:
        raise error(422, "TELEFONO_INVALIDO", "Escribe un teléfono válido (7 a 15 dígitos)")
    return limpiar(telefono)


def guardar_datos(
    db: Session, usuario_id: int, nombre: str | None = None, telefono: str | None = None,
    direccion: str | None = None, zona_id: int | None = None, commit: bool = True,
) -> Cliente:
    """Crea o actualiza los datos del cliente (editables en cada pedido, D-13)."""
    cliente = obtener_cliente(db, usuario_id)
    if cliente is None:
        cliente = Cliente(usuario_id=usuario_id)
        db.add(cliente)
    if nombre is not None:
        if not limpiar(nombre):
            raise error(422, "NOMBRE_REQUERIDO", "Escribe tu nombre")
        cliente.nombre = limpiar(nombre)
    if telefono is not None:
        cliente.telefono = validar_telefono(telefono)
    if direccion is not None:
        cliente.direccion = limpiar(direccion) or None
    if zona_id is not None:
        if db.get(ZonaEnvio, zona_id) is None:
            raise error(404, "ZONA_NO_ENCONTRADA", "La zona no existe")
        cliente.zona_id = zona_id
    cliente.actualizado_en = utc_ahora()
    db.flush()
    if commit:
        db.commit()
    return cliente


def registrar_autorizacion(db: Session, cliente: Cliente) -> AutorizacionDatos:
    """Guarda versión del texto y fecha de aceptación (RNF-003). No hace commit."""
    autorizacion = AutorizacionDatos(cliente_id=cliente.id, version_texto=VERSION_AUTORIZACION, aceptada_en=utc_ahora())
    db.add(autorizacion)
    return autorizacion
