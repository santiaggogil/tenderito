"""AC-094: zona única por (tienda_id, nombre), sin distinguir mayúsculas ni espacios; tarifa >= 0."""
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.models.tienda import RolTienda, Tienda, Usuario, ZonaEnvio
from app.schemas.tienda import ZonaEnvioCreate
from app.services.tienda_service import registrar_zona


@pytest.fixture
def dos_tiendas(db_session):
    db_session.add_all([
        Usuario(id=1, telegram_id="123", nombre="Admin"),
        Tienda(id=1, nombre="T1", direccion="D1", telefono="1234567", categoria="C"),
        Tienda(id=2, nombre="T2", direccion="D2", telefono="1234567", categoria="C"),
        RolTienda(usuario_id=1, tienda_id=1, rol="admin", activo=True),
        RolTienda(usuario_id=1, tienda_id=2, rol="admin", activo=True),
    ])
    db_session.commit()
    return db_session


def _zona(db, tienda_id, nombre, tarifa=5.0):
    return registrar_zona(db, tienda_id, 1, ZonaEnvioCreate(nombre=nombre, tarifa=tarifa))


@pytest.mark.parametrize("repetido", ["Zona Norte", "zona norte", "  ZONA NORTE  ", "Zona   Norte"])
def test_zona_duplicada_misma_tienda(dos_tiendas, repetido):
    _zona(dos_tiendas, 1, "Zona Norte")
    with pytest.raises(HTTPException) as exc:
        _zona(dos_tiendas, 1, repetido)
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == "ZONA_DUPLICADA"
    assert isinstance(exc.value.detail["message"], str)
    assert dos_tiendas.query(ZonaEnvio).filter(ZonaEnvio.tienda_id == 1).count() == 1


def test_tarifa_negativa(dos_tiendas):
    with pytest.raises(HTTPException) as exc:
        _zona(dos_tiendas, 1, "Zona Sur", tarifa=-1)
    assert exc.value.status_code == 422
    assert exc.value.detail == {"code": "TARIFA_INVALIDA", "message": "La tarifa no puede ser negativa"}
    assert dos_tiendas.query(ZonaEnvio).count() == 0


def test_tarifa_cero_permitida(dos_tiendas):
    assert _zona(dos_tiendas, 1, "Gratis", tarifa=0).tarifa == 0


def test_misma_zona_en_otra_tienda_permitida(dos_tiendas):
    _zona(dos_tiendas, 1, "Zona Norte")
    _zona(dos_tiendas, 2, "zona norte")
    assert dos_tiendas.query(ZonaEnvio).count() == 2


def test_nombre_se_guarda_sin_espacios_extremos(dos_tiendas):
    assert _zona(dos_tiendas, 1, "  Centro ").nombre == "Centro"


def test_duplicado_detectado_sin_restriccion_en_bd(dos_tiendas):
    """Simula una local.db creada antes de la restricción: tabla zonas_envio sin UNIQUE ni CHECK."""
    dos_tiendas.execute(text("DROP TABLE zonas_envio"))
    dos_tiendas.execute(text(
        "CREATE TABLE zonas_envio (id INTEGER PRIMARY KEY, tienda_id INTEGER NOT NULL REFERENCES tiendas(id), "
        "nombre VARCHAR NOT NULL, tarifa FLOAT NOT NULL)"
    ))
    dos_tiendas.commit()

    _zona(dos_tiendas, 1, "Zona Norte")
    with pytest.raises(HTTPException) as exc:
        _zona(dos_tiendas, 1, "ZONA NORTE")
    assert exc.value.detail["code"] == "ZONA_DUPLICADA"
    with pytest.raises(HTTPException) as exc:
        _zona(dos_tiendas, 1, "Otra", tarifa=-3)
    assert exc.value.detail["code"] == "TARIFA_INVALIDA"


def test_api_zona_duplicada_responde_409_con_message(auth_client, dos_tiendas):
    url = "/api/v1/tiendas/1/zonas"
    assert auth_client.post(url, json={"nombre": "Zona Norte", "tarifa": 5}).status_code == 201
    r = auth_client.post(url, json={"nombre": "zona norte ", "tarifa": 7})
    assert r.status_code == 409
    assert r.json()["code"] == "ZONA_DUPLICADA"
    r = auth_client.post(url, json={"nombre": "Sur", "tarifa": -1})
    assert r.status_code == 422
    assert r.json() == {"code": "TARIFA_INVALIDA", "message": "La tarifa no puede ser negativa"}
