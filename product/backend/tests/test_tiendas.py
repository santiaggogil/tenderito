import pytest
from fastapi import status
from app.models.tienda import Tienda, RolTienda, Usuario

def test_registrar_tienda_exitoso(auth_client, db_session):
    auth = "tma user=%7B%22id%22%3A123%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=d807664426543452654345265434526543452654345265434526543452654345"
    response = auth_client.post("/api/v1/tiendas/", 
        json={"nombre": "T1", "direccion": "D1", "telefono": "1234567", "categoria": "C1"},
        headers={"Authorization": f"tma {auth}"}
    )
    assert response.status_code == 201

def test_configurar_horarios_exitoso(auth_client, db_session):
    u = Usuario(id=1, telegram_id="123", nombre="Test")
    t = Tienda(id=1, nombre="T1", direccion="D1", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True)
    db_session.add_all([u, t, r])
    db_session.commit()
    auth = "tma user=%7B%22id%22%3A123%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=d807664426543452654345265434526543452654345265434526543452654345"
    response = auth_client.post("/api/v1/tiendas/1/horarios", 
        json={"horarios": [{"dia_semana": 0, "apertura": "08:00:00", "cierre": "18:00:00"}]},
        headers={"Authorization": f"tma {auth}"}
    )
    assert response.status_code == 200

def test_configurar_modalidades_exitoso(auth_client, db_session):
    u = Usuario(id=1, telegram_id="123", nombre="Test")
    t = Tienda(id=1, nombre="T1", direccion="D1", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True)
    db_session.add_all([u, t, r])
    db_session.commit()
    auth = "tma user=%7B%22id%22%3A123%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=d807664426543452654345265434526543452654345265434526543452654345"
    response = auth_client.post("/api/v1/tiendas/1/modalidades", 
        json={"recogida_tienda": True, "domicilio": False, "pedido_minimo": 10.5},
        headers={"Authorization": f"tma {auth}"}
    )
    assert response.status_code == 200
    db_session.refresh(t)
    assert t.pedido_minimo == 10.5

def test_registrar_zona_exitoso(auth_client, db_session):
    u = Usuario(id=1, telegram_id="123", nombre="Test")
    t = Tienda(id=1, nombre="T1", direccion="D1", telefono="1", categoria="C")
    r = RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True)
    db_session.add_all([u, t, r])
    db_session.commit()
    auth = "tma user=%7B%22id%22%3A123%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=d807664426543452654345265434526543452654345265434526543452654345"
    response = auth_client.post("/api/v1/tiendas/1/zonas", 
        json={"nombre": "Zona Norte", "tarifa": 5.0},
        headers={"Authorization": f"tma {auth}"}
    )
    assert response.status_code == 201