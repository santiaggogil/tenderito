"""Carga los datos de demostración una sola vez (alternativa al endpoint POST /api/v1/demo/cargar).

Uso (desde product/backend, con DATABASE_URL apuntando a la base, p. ej. la de Neon):
    python -m scripts.cargar_demo [ID_TELEGRAM_DEL_ADMIN]
"""
import sys

from app.db.migraciones import asegurar_columnas
from app.db.session import Base, SessionLocal, engine
import app.models  # noqa: F401  (registra los modelos)
from app.services.demo_service import cargar_demo


def main() -> int:
    Base.metadata.create_all(bind=engine)
    asegurar_columnas(engine)
    db = SessionLocal()
    try:
        resultado = cargar_demo(db, sys.argv[1] if len(sys.argv) > 1 else None)
    except Exception as e:  # noqa: BLE001
        detalle = getattr(e, "detail", None)
        print(f"No se cargaron datos: {detalle['message'] if isinstance(detalle, dict) else e}")
        return 1
    finally:
        db.close()
    for clave, valor in resultado.items():
        print(f"{clave}: {valor}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
