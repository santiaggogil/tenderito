"""AC del lote 1 que no tenían prueba explícita: AC-002, AC-003 (HU-01), AC-004, AC-006 (HU-02), AC-007, AC-009 (HU-03)."""
from datetime import time

import pytest
from fastapi import HTTPException

from app.models.tienda import Horario, Tienda
from app.schemas.tienda import HorarioConfig
from app.services.tienda_service import configurar_horarios

TIENDA = {"nombre": "Tienda Nueva", "direccion": "Cra 1 # 2-3", "telefono": "3001234567", "categoria": "Minimercado"}


def test_ac_001_002_registro_y_duplicado_por_nombre_y_direccion(auth_client, db_session):
    assert auth_client.post("/api/v1/tiendas/", json=TIENDA).status_code == 201
    r = auth_client.post("/api/v1/tiendas/", json=TIENDA)
    assert r.status_code == 400 and r.json()["code"] == "TIENDA_DUPLICADA" and "Ya existe una tienda" in r.json()["message"]
    # Mismo nombre en otra dirección sí se permite.
    assert auth_client.post("/api/v1/tiendas/", json={**TIENDA, "direccion": "Otra"}).status_code == 201


@pytest.mark.parametrize("campo", ["nombre", "direccion", "telefono", "categoria"])
def test_ac_003_campo_requerido_faltante(auth_client, db_session, campo):
    r = auth_client.post("/api/v1/tiendas/", json={**TIENDA, campo: ""})
    assert r.status_code == 422
    assert db_session.query(Tienda).count() == 0


def test_ac_004_006_horario_inconsistente_conserva_el_anterior(tienda_admin):
    db = tienda_admin
    configurar_horarios(db, 7, 1, HorarioConfig(horarios=[{"dia_semana": 0, "apertura": time(8), "cierre": time(18)}]))
    with pytest.raises(HTTPException) as e:
        configurar_horarios(db, 7, 1, HorarioConfig(horarios=[{"dia_semana": 1, "apertura": time(18), "cierre": time(8)}]))
    assert e.value.detail["code"] == "HORARIO_INVALIDO"
    db.rollback()
    assert [(h.dia_semana, h.apertura, h.cierre) for h in db.query(Horario).all()] == [(0, time(8), time(18))]


def test_ac_007_009_solo_se_ofrecen_las_modalidades_activas(auth_client, tienda_admin):
    r = auth_client.post("/api/v1/tiendas/7/modalidades", json={"recogida_tienda": False, "domicilio": True, "pedido_minimo": 15000})
    assert r.status_code == 200
    info = auth_client.get("/api/v1/tiendas/7").json()
    assert (info["recogida"], info["domicilio"], info["pedido_minimo"]) == (False, True, 15000)
