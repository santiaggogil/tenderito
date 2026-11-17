import pytest
from fastapi import status
from app.models.tienda import Tienda

def test_registrar_tienda_exitoso(client, db_session):
    auth = "tma user=%7B%22id%22%3A123%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=d807664426543452654345265434526543452654345265434526543452654345"
    response = client.post("/api/v1/tiendas/", 
        json={"nombre": "T1", "direccion": "D1", "telefono": "1234567", "categoria": "C1"},
        headers={"Authorization": f"tma {auth}"}
    )
    assert response.status_code == 201

def test_registrar_tienda_duplicada(client, db_session):
    db_session.add(Tienda(nombre="T1", direccion="D1", telefono="1", categoria="C"))
    db_session.commit()
    auth = "tma user=%7B%22id%22%3A123%2C%22first_name%22%3A%22Test%22%7D&auth_date=1700000000&hash=d807664426543452654345265434526543452654345265434526543452654345"
    response = client.post("/api/v1/tiendas/", 
        json={"nombre": "T1", "direccion": "D1", "telefono": "2", "categoria": "C"},
        headers={"Authorization": f"tma {auth}"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "TIENDA_DUPLICADA"