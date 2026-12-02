"""Migraciones mínimas e idempotentes al arrancar.

``Base.metadata.create_all`` crea tablas nuevas pero no agrega columnas a tablas existentes. Una
base ya creada (local.db en desarrollo o PostgreSQL en Render/Neon) necesitaría estas columnas
nuevas; aquí se agregan si faltan con ``ALTER TABLE ... ADD COLUMN`` (válido en SQLite y PostgreSQL).
Solo se agregan columnas que admiten nulos o tienen valor por defecto.
"""
import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# (tabla, columna, definición SQL)
COLUMNAS: list[tuple[str, str, str]] = [
    ("tiendas", "asignacion_domiciliario", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("invitaciones", "rol", "VARCHAR"),
    ("invitaciones", "perm_disponibilidad", "BOOLEAN DEFAULT FALSE"),
    ("invitaciones", "perm_pedidos", "BOOLEAN DEFAULT FALSE"),
    ("invitaciones", "perm_catalogo", "BOOLEAN DEFAULT FALSE"),
    ("invitaciones", "creada_por", "INTEGER REFERENCES usuarios(id)"),
    ("invitaciones", "creada_en", "TIMESTAMP"),
    ("invitaciones", "expira_en", "TIMESTAMP"),
    ("invitaciones", "usada_por", "INTEGER REFERENCES usuarios(id)"),
    ("invitaciones", "usada_en", "TIMESTAMP"),
    ("productos", "nivel_alerta", "VARCHAR"),
    ("usuarios", "rol_activo", "VARCHAR"),
    ("usuarios", "tienda_activa_id", "INTEGER"),
    ("tiendas", "cierre_temporal", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("tiendas", "cierre_motivo", "VARCHAR"),
    ("tiendas", "cierre_hasta", "DATE"),
]


def asegurar_columnas(engine: Engine) -> list[str]:
    """Agrega las columnas que falten; devuelve las agregadas (``tabla.columna``)."""
    inspector = inspect(engine)
    tablas = set(inspector.get_table_names())
    existentes = {t: {c["name"] for c in inspector.get_columns(t)} for t in {t for t, _, _ in COLUMNAS} if t in tablas}
    agregadas = []
    with engine.begin() as conn:
        for tabla, columna, definicion in COLUMNAS:
            if tabla in existentes and columna not in existentes[tabla]:
                conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}"))
                agregadas.append(f"{tabla}.{columna}")
    if agregadas:
        logger.info("Columnas agregadas: %s", ", ".join(agregadas))
    return agregadas
