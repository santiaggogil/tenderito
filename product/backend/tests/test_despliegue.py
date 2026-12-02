"""Despliegue en Render + Neon: URL de la base, URLs públicas derivadas y datos de demostración."""
import pytest

from app.core.config import Settings, normalizar_database_url, settings
from app.models.catalogo import Producto
from app.models.promocion import Promocion
from app.models.tienda import Categoria, Horario, RolTienda, Tienda, ZonaEnvio
from app.services.demo_service import NOMBRE_DEMO

NEON = "postgresql://usuario:clave@ep-ejemplo-123456.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"


@pytest.mark.parametrize("entrada,salida", [
    (NEON, NEON.replace("postgresql://", "postgresql+psycopg://")),
    ("postgres://u:c@host:5432/db?sslmode=require", "postgresql+psycopg://u:c@host:5432/db?sslmode=require"),
    ("postgresql+psycopg://u@h/db", "postgresql+psycopg://u@h/db"),
    ("sqlite:///./local.db", "sqlite:///./local.db"),
    ("  postgresql://u@h/db  ", "postgresql+psycopg://u@h/db"),
])
def test_database_url_de_neon_usa_psycopg(entrada, salida):
    assert normalizar_database_url(entrada) == salida


def _settings(**env):
    base = dict(BOT_TOKEN="t", TELEGRAM_WEBHOOK_SECRET="s", MINIAPP_URL="", WEBHOOK_URL="", RENDER_EXTERNAL_URL="",
                DATABASE_URL="sqlite:///:memory:")
    return Settings(_env_file=None, **{**base, **env})


def test_urls_publicas_derivadas_de_render():
    s = _settings(RENDER_EXTERNAL_URL="https://mi-tienda-express.onrender.com/", DATABASE_URL=NEON)
    assert s.MINIAPP_URL == "https://mi-tienda-express.onrender.com/app/"
    assert s.WEBHOOK_URL == "https://mi-tienda-express.onrender.com/api/v1/telegram/webhook"
    assert s.DATABASE_URL.startswith("postgresql+psycopg://")


def test_urls_explicitas_tienen_prioridad():
    s = _settings(RENDER_EXTERNAL_URL="https://x.onrender.com", MINIAPP_URL="https://otra.com/app/",
                  WEBHOOK_URL="https://otra.com/api/v1/telegram/webhook")
    assert (s.MINIAPP_URL, s.WEBHOOK_URL) == ("https://otra.com/app/", "https://otra.com/api/v1/telegram/webhook")
    sin_render = _settings()
    assert (sin_render.MINIAPP_URL, sin_render.WEBHOOK_URL) == ("", "")


@pytest.fixture
def token_demo(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_SEED_TOKEN", "token-demo")
    return {"X-Demo-Token": "token-demo"}


def test_demo_deshabilitado_sin_token(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_SEED_TOKEN", "")
    assert client.post("/api/v1/demo/cargar").status_code == 404


def test_demo_exige_token(client, db_session, token_demo):
    assert client.post("/api/v1/demo/cargar").status_code == 403
    assert client.post("/api/v1/demo/cargar", headers={"X-Demo-Token": "otro"}).status_code == 403


def test_demo_carga_una_sola_vez(client, db_session, token_demo):
    r = client.post("/api/v1/demo/cargar", headers=token_demo, json={"admin_telegram_id": "777"})
    assert r.status_code == 201, r.json()
    t = db_session.query(Tienda).filter_by(nombre=NOMBRE_DEMO).one()
    assert (t.recogida_tienda, t.domicilio, t.pedido_minimo) == (True, True, 15000)
    assert db_session.query(Horario).filter_by(tienda_id=t.id).count() == 7
    assert db_session.query(ZonaEnvio).filter_by(tienda_id=t.id).count() == 3
    assert db_session.query(Categoria).filter_by(tienda_id=t.id).count() == 4
    assert db_session.query(Producto).filter_by(tienda_id=t.id).count() == 10
    assert db_session.query(Promocion).filter_by(tienda_id=t.id, activa=True).count() == 1
    assert db_session.query(RolTienda).filter_by(tienda_id=t.id, rol="admin").count() == 1
    r = client.post("/api/v1/demo/cargar", headers=token_demo, json={})
    assert r.status_code == 409 and r.json()["code"] == "DEMO_YA_CARGADA"
    assert db_session.query(Tienda).filter_by(nombre=NOMBRE_DEMO).count() == 1


def test_demo_queda_vendible_con_promocion(client, db_session, token_demo, como):
    tienda_id = client.post("/api/v1/demo/cargar", headers=token_demo).json()["tienda_id"]
    c = como(555)
    assert c.get("/api/v1/tiendas", params={"q": "demo"}).json()[0]["abierta"] is True
    productos = {p["nombre"]: p for p in c.get(f"/api/v1/tiendas/{tienda_id}/productos").json()}
    assert productos["Leche entera"]["precio_final"] == 3780          # -10 % en Lácteos, vigente hoy
    assert productos["Arroz"]["precio_final"] == 4500
    r = c.get(f"/api/v1/productos/{productos['Arroz']['id']}/foto")
    assert r.status_code == 404                                        # foto demo: la Mini App muestra un ícono
