import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.session import Base
from app.models.tienda import Usuario, Tienda, RolTienda, EventoSeguridad
from app.services.auth_service import verificar_acceso

@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_verificar_acceso_admin(db):
    u = Usuario(id=1, telegram_id="1", nombre="U")
    t = Tienda(id=1, nombre="T", direccion="D", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True)
    db.add_all([u, t, r])
    db.commit()
    assert verificar_acceso(db, 1, 1, "pedidos") is True

def test_verificar_acceso_empleado_con_permiso(db):
    u = Usuario(id=1, telegram_id="1", nombre="U")
    t = Tienda(id=1, nombre="T", direccion="D", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="empleado", perm_pedidos=True, activo=True)
    db.add_all([u, t, r])
    db.commit()
    assert verificar_acceso(db, 1, 1, "pedidos") is True

def test_verificar_acceso_empleado_sin_permiso(db):
    u = Usuario(id=1, telegram_id="1", nombre="U")
    t = Tienda(id=1, nombre="T", direccion="D", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="empleado", perm_pedidos=False, activo=True)
    db.add_all([u, t, r])
    db.commit()
    with pytest.raises(HTTPException) as exc:
        verificar_acceso(db, 1, 1, "pedidos")
    assert exc.value.status_code == 403

def test_verificar_acceso_rol_inactivo(db):
    u = Usuario(id=1, telegram_id="1", nombre="U")
    t = Tienda(id=1, nombre="T", direccion="D", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=False)
    db.add_all([u, t, r])
    db.commit()
    with pytest.raises(HTTPException):
        verificar_acceso(db, 1, 1, "admin")

def test_restriccion_unica_tienda(db):
    t1 = Tienda(nombre="A", direccion="B", telefono="1", categoria="C")
    t2 = Tienda(nombre="A", direccion="B", telefono="2", categoria="C")
    db.add(t1)
    db.commit()
    db.add(t2)
    with pytest.raises(Exception):
        db.commit()