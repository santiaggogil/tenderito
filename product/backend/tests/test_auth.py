import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.session import Base
from app.models.tienda import Usuario, Tienda, RolTienda
from app.services.auth_service import verificar_acceso

@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_verificar_acceso_exitoso(db):
    u = Usuario(id=1, telegram_id="123")
    t = Tienda(id=1, nombre="T1")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="admin")
    db.add_all([u, t, r])
    db.commit()
    assert verificar_acceso(db, 1, 1, "admin") is True

def test_verificar_acceso_denegado(db):
    u = Usuario(id=1, telegram_id="123")
    t = Tienda(id=1, nombre="T1")
    db.add_all([u, t])
    db.commit()
    assert verificar_acceso(db, 1, 1, "admin") is False