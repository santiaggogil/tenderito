"""Cierre temporal de la tienda (HU-40, RF-040, BR-033).

AC-118: el Administrador lo activa con motivo y fecha opcional de reapertura (el bot pide confirmación).
AC-119: mientras está vigente, ``horario_service.estado_atencion`` trata la tienda como cerrada.
AC-120: se reabre manualmente o sola al llegar la fecha de reapertura.
"""
import re
from datetime import date

from sqlalchemy.orm import Session

from app.models.tienda import Tienda
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error, limpiar
from app.services import horario_service
from app.services.horario_service import cierre_vigente, texto_fecha

MAX_MOTIVO = 120
_FECHA = re.compile(r"^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2}|\d{4}))?$")


def validar_motivo(texto: str | None) -> str:
    motivo = limpiar(texto or "")
    if not motivo:
        raise error(422, "MOTIVO_REQUERIDO", "Escribe el motivo del cierre, por ejemplo «Vacaciones».")
    if len(motivo) > MAX_MOTIVO:
        raise error(422, "MOTIVO_LARGO", f"El motivo es muy largo: usa máximo {MAX_MOTIVO} caracteres.")
    return motivo


def leer_fecha(texto: str, hoy: date | None = None) -> date:
    """'15/12/2026', '15-12-26' o '15/12' (este año, o el próximo si ya pasó). Debe ser posterior a hoy."""
    hoy = hoy or horario_service.ahora_local().date()
    m = _FECHA.match((texto or "").strip())
    if not m:
        raise error(422, "FECHA_INVALIDA", "No entendí la fecha. Escríbela como día/mes/año, por ejemplo 15/12/2026.")
    dia, mes, anio = int(m.group(1)), int(m.group(2)), m.group(3)
    try:
        if anio:
            fecha = date(int(anio) + (2000 if len(anio) == 2 else 0), mes, dia)
        else:
            fecha = date(hoy.year, mes, dia)
            if fecha <= hoy:
                fecha = date(hoy.year + 1, mes, dia)
    except ValueError:
        raise error(422, "FECHA_INVALIDA", "Esa fecha no existe. Revísala, por ejemplo 15/12/2026.") from None
    validar_reapertura(fecha, hoy)
    return fecha


def validar_reapertura(fecha: date | None, hoy: date | None = None) -> None:
    hoy = hoy or horario_service.ahora_local().date()
    if fecha is not None and fecha <= hoy:
        raise error(422, "FECHA_REAPERTURA_INVALIDA", "La fecha de reapertura debe ser posterior a hoy.")


def activar_cierre(db: Session, tienda_id: int, usuario_id: int, motivo: str, hasta: date | None) -> dict:
    verificar_acceso(db, usuario_id, tienda_id, "configuracion")
    tienda = db.get(Tienda, tienda_id)
    if tienda is None:
        raise error(404, "TIENDA_NO_ENCONTRADA", "La tienda no existe")
    motivo = validar_motivo(motivo)
    validar_reapertura(hasta)
    tienda.cierre_temporal, tienda.cierre_motivo, tienda.cierre_hasta = True, motivo, hasta
    db.commit()
    return estado_cierre(db, tienda_id)


def reabrir(db: Session, tienda_id: int, usuario_id: int) -> dict:
    verificar_acceso(db, usuario_id, tienda_id, "configuracion")
    tienda = db.get(Tienda, tienda_id)
    tienda.cierre_temporal, tienda.cierre_motivo, tienda.cierre_hasta = False, None, None
    db.commit()
    return estado_cierre(db, tienda_id)


def estado_cierre(db: Session, tienda_id: int) -> dict:
    tienda = db.get(Tienda, tienda_id)
    vigente = cierre_vigente(tienda)
    return {
        "tienda": tienda.nombre, "cerrada_temporalmente": vigente,
        "motivo": tienda.cierre_motivo if vigente else None,
        "reapertura": texto_fecha(tienda.cierre_hasta) if vigente and tienda.cierre_hasta else None,
    }
