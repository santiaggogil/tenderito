from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.core.config import settings

_engine_kwargs = {}
if "sqlite" in settings.DATABASE_URL:
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
    if ":memory:" in settings.DATABASE_URL:
        # Una sola conexión compartida: si no, cada hilo/sesión vería una BD vacía distinta.
        _engine_kwargs["poolclass"] = StaticPool
else:
    # PostgreSQL (Neon): el cómputo gratuito se suspende y cierra conexiones inactivas.
    # pre_ping descarta conexiones muertas y recycle las renueva antes de que Neon las corte.
    _engine_kwargs.update(pool_pre_ping=True, pool_recycle=300, pool_size=5, max_overflow=5)
engine = create_engine(settings.DATABASE_URL, **_engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
