"""Horario de atención (D-14, BR-003): fuera del horario se explora pero no se confirma.

Los horarios se interpretan en hora de Colombia (UTC-5, sin horario de verano). Se usa un
desfase fijo para no depender de la base tz de Windows. Una tienda sin horarios configurados
se considera cerrada: no hay "horario de atención" en el cual confirmar.

HU-40 / BR-033: una tienda en cierre temporal se comporta como fuera de horario (se explora pero no se
pide) y el mensaje trae el motivo y la fecha de reapertura. AC-120: el día de la reapertura vuelve a
abrir sola (el cierre deja de estar vigente aunque nadie lo desactive).
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.tienda import Horario, Tienda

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
    cerrada_temporalmente: bool = False
    motivo_cierre: str | None = None
    reapertura: str | None = None


def texto_fecha(d: date) -> str:
    """'lunes 15/12/2026'."""
    return f"{DIAS[d.weekday()]} {d:%d/%m/%Y}"


def cierre_vigente(tienda: Tienda | None, ahora: datetime | None = None) -> bool:
    """El cierre temporal aplica hasta el día anterior a la reapertura (AC-120)."""
    if tienda is None or not tienda.cierre_temporal:
        return False
    ahora = ahora or ahora_local()
    return tienda.cierre_hasta is None or ahora.date() < tienda.cierre_hasta


def mensaje_cierre(tienda: Tienda) -> str:
    texto = f"Cerrada temporalmente: {tienda.cierre_motivo or 'cierre temporal'}."
    if tienda.cierre_hasta:
        return texto + f" Vuelve a abrir el {texto_fecha(tienda.cierre_hasta)}."
    return texto + " Volverá a recibir pedidos cuando la tienda reabra."


def _hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def estado_atencion(db: Session, tienda_id: int, ahora: datetime | None = None) -> EstadoAtencion:
    ahora = ahora or ahora_local()
    tienda = db.get(Tienda, tienda_id)
    if cierre_vigente(tienda, ahora):  # BR-033
        return EstadoAtencion(False, None, mensaje_cierre(tienda), True, tienda.cierre_motivo,
                              texto_fecha(tienda.cierre_hasta) if tienda.cierre_hasta else None)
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
