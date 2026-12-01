"""Horario de atención (D-14, BR-003): fuera del horario se explora pero no se confirma.

Los horarios se interpretan en hora de Colombia (UTC-5, sin horario de verano). Se usa un
desfase fijo para no depender de la base tz de Windows. Una tienda sin horarios configurados
se considera cerrada: no hay "horario de atención" en el cual confirmar.
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.tienda import Horario

ZONA_COLOMBIA = timezone(timedelta(hours=-5), "America/Bogota")
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def ahora_local() -> datetime:
    """Hora actual en Colombia, sin zona (las pruebas la reemplazan)."""
    return datetime.now(ZONA_COLOMBIA).replace(tzinfo=None)


@dataclass
class EstadoAtencion:
    abierta: bool
    proximo_horario: str | None
    mensaje: str


def _hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def estado_atencion(db: Session, tienda_id: int, ahora: datetime | None = None) -> EstadoAtencion:
    ahora = ahora or ahora_local()
    horarios = db.query(Horario).filter(Horario.tienda_id == tienda_id).all()
    if not horarios:
        return EstadoAtencion(False, None, "La tienda aún no ha configurado su horario de atención; por ahora no recibe pedidos.")
    hoy, hora = ahora.weekday(), ahora.time()
    for h in horarios:
        if h.dia_semana == hoy and h.apertura <= hora < h.cierre:
            return EstadoAtencion(True, None, f"Abierta hasta las {_hhmm(h.cierre)}")
    # Próxima apertura en los siguientes 7 días (hoy más tarde incluido).
    for delta in range(0, 8):
        dia = (hoy + delta) % 7
        candidatos = sorted(
            (h for h in horarios if h.dia_semana == dia and (delta > 0 or h.apertura > hora)),
            key=lambda h: h.apertura,
        )
        if candidatos:
            h = candidatos[0]
            cuando = "hoy" if delta == 0 else ("mañana" if delta == 1 else f"el {DIAS[dia]}")
            proximo = f"{cuando} de {_hhmm(h.apertura)} a {_hhmm(h.cierre)}"
            return EstadoAtencion(False, proximo, f"La tienda está cerrada. Próximo horario de atención: {proximo}.")
    return EstadoAtencion(False, None, "La tienda está cerrada.")
