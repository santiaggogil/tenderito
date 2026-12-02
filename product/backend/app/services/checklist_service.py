"""Checklist de configuración de la tienda (HU-34, RF-034).

Se calcula siempre a partir de los datos reales de la tienda (no se guarda): AC-111 lista los pasos,
AC-112 el porcentaje se actualiza al completar cada uno, AC-113 al 100 % la tienda está lista y
AC-114 decide si la tienda aparece en la búsqueda de clientes.
"""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.catalogo import Producto
from app.models.tienda import Categoria, Horario, Tienda, ZonaEnvio

# (clave, título) en el orden de AC-111. "zonas" solo aplica si la tienda ofrece domicilio.
PASOS = (
    ("datos", "Datos básicos"),
    ("horarios", "Horarios de atención"),
    ("modalidades", "Modalidades de entrega"),
    ("zonas", "Zonas y tarifas de domicilio"),
    ("categoria", "Al menos una categoría"),
    ("producto", "Al menos un producto activo"),
)


@dataclass(frozen=True)
class Paso:
    clave: str
    titulo: str
    completo: bool


@dataclass(frozen=True)
class Checklist:
    tienda_id: int
    pasos: tuple[Paso, ...]

    @property
    def completos(self) -> int:
        return sum(p.completo for p in self.pasos)

    @property
    def porcentaje(self) -> int:
        return round(100 * self.completos / len(self.pasos)) if self.pasos else 100

    @property
    def lista(self) -> bool:
        return all(p.completo for p in self.pasos)

    @property
    def pendientes(self) -> list[Paso]:
        return [p for p in self.pasos if not p.completo]

    def como_dict(self) -> dict:
        return {"tienda_id": self.tienda_id, "porcentaje": self.porcentaje, "lista": self.lista,
                "pasos": [{"clave": p.clave, "titulo": p.titulo, "completo": p.completo} for p in self.pasos]}


def tiene_horario(db: Session, tienda_id: int) -> bool:
    return db.query(Horario.id).filter(Horario.tienda_id == tienda_id).first() is not None


def tiene_producto_activo(db: Session, tienda_id: int) -> bool:
    return db.query(Producto.id).filter(Producto.tienda_id == tienda_id,
                                        Producto.activo == True).first() is not None  # noqa: E712


def visible_para_clientes(db: Session, tienda_id: int) -> bool:
    """AC-114: sin horario o sin productos activos la tienda no aparece en la búsqueda."""
    return tiene_horario(db, tienda_id) and tiene_producto_activo(db, tienda_id)


def calcular(db: Session, tienda: Tienda) -> Checklist:
    t = tienda.id
    estado = {
        "datos": all((x or "").strip() for x in (tienda.nombre, tienda.direccion, tienda.telefono, tienda.categoria)),
        "horarios": tiene_horario(db, t),
        "modalidades": bool(tienda.recogida_tienda or tienda.domicilio),
        "zonas": db.query(ZonaEnvio.id).filter(ZonaEnvio.tienda_id == t).first() is not None,
        "categoria": db.query(Categoria.id).filter(Categoria.tienda_id == t).first() is not None,
        "producto": tiene_producto_activo(db, t),
    }
    pasos = tuple(Paso(clave, titulo, estado[clave]) for clave, titulo in PASOS
                  if clave != "zonas" or tienda.domicilio)
    return Checklist(t, pasos)


def checklist(db: Session, tienda_id: int) -> Checklist | None:
    tienda = db.get(Tienda, tienda_id)
    return calcular(db, tienda) if tienda else None
