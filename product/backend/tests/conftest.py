import os
os.environ["BOT_TOKEN"] = "test_token"
os.environ["TELEGRAM_WEBHOOK_SECRET"] = "secret"
os.environ["MINIAPP_URL"] = "http://localhost"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ENVIRONMENT"] = "test"
os.environ["GEMINI_API_KEY"] = ""  # las pruebas nunca llaman a Gemini (aunque el .env local tenga clave)

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from main import app
from app.core.security import get_current_user
from app.db.session import Base, SessionLocal, engine
from app import models as _models  # noqa: F401  (registra los modelos; "import app.models" taparía `app`)


@pytest.fixture(autouse=True)
def mock_bot():
    # El webhook importa su propia referencia a bot_app, así que se parchean ambas.
    with patch("app.bot.bot_app", autospec=True) as mock, patch("app.api.telegram.bot_app", mock):
        mock.initialize = AsyncMock()
        mock.start = AsyncMock()
        mock.stop = AsyncMock()
        mock.shutdown = AsyncMock()
        mock.process_update = AsyncMock()
        mock.bot = None  # Update.de_json acepta bot=None; evita tocar el ExtBot real sin inicializar
        yield mock


@pytest.fixture
def db_session():
    """BD en memoria limpia por prueba (StaticPool: la comparten app, bot y prueba)."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth_client(client):
    """Cliente autenticado como el usuario de Telegram 123 (sin firmar initData)."""
    app.dependency_overrides[get_current_user] = lambda: {"id": 123, "first_name": "Test", "username": None}
    try:
        yield client
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def bot_env():
    """Application real (dispatch real) con la API de Telegram simulada.

    ``api["log"]`` guarda, en orden, los kwargs de cada mensaje enviado o editado por el bot.
    """
    import asyncio
    from telegram import Update, User
    from telegram.ext import ExtBot
    from app.bot.bot import create_bot_app

    me = User(id=1, is_bot=True, first_name="Bot", username="test_bot")
    log: list[dict] = []

    async def fake_get_me(self, *args, **kwargs):
        self._bot_user = me  # lo mismo que cachea Bot.get_me real
        return me

    def registrar(resultado):
        async def _f(*args, **kwargs):
            log.append(kwargs)
            return resultado
        return _f

    with patch.object(ExtBot, "get_me", fake_get_me), \
         patch.object(ExtBot, "answer_callback_query", AsyncMock(return_value=True)) as answer, \
         patch.object(ExtBot, "edit_message_text", AsyncMock(side_effect=registrar(True))) as edit, \
         patch.object(ExtBot, "send_message", AsyncMock(side_effect=registrar(None))) as send,          patch.object(ExtBot, "send_photo", AsyncMock(return_value=None)) as foto,          patch.object(ExtBot, "send_document", AsyncMock(return_value=None)) as documento:
        app = create_bot_app()
        loop = asyncio.new_event_loop()
        loop.run_until_complete(app.initialize())

        def process(payload):
            loop.run_until_complete(app.process_update(Update.de_json(payload, app.bot)))

        def esperar():
            """Deja terminar las tareas en segundo plano (p. ej. la consulta a la IA, RNF-006)."""
            pendientes = [t for t in asyncio.all_tasks(loop) if not t.done()]
            if pendientes:
                loop.run_until_complete(asyncio.wait(pendientes, timeout=5))

        yield app, process, {"answer": answer, "edit": edit, "send": send, "log": log, "foto": foto, "documento": documento,
                                 "esperar": esperar}
        loop.run_until_complete(app.shutdown())
        loop.close()


@pytest.fixture
def tienda_admin(db_session):
    """Tienda 7 con el usuario de Telegram 123 como administrador (usuario interno 1)."""
    from app.models.tienda import RolTienda, Tienda, Usuario
    db_session.add_all([
        Usuario(id=1, telegram_id="123", nombre="Admin"),
        Tienda(id=7, nombre="T", direccion="D", telefono="1234567", categoria="C"),
        RolTienda(usuario_id=1, tienda_id=7, rol="admin", activo=True),
    ])
    db_session.commit()
    return db_session


@pytest.fixture
def agregar_empleado(tienda_admin):
    """Crea el empleado de Telegram 456 (usuario interno 2) en la tienda 7 con los permisos dados."""
    from app.models.tienda import RolTienda, Usuario

    def _crear(disponibilidad=False, catalogo=False, pedidos=False):
        tienda_admin.add_all([
            Usuario(id=2, telegram_id="456", nombre="Empleado"),
            RolTienda(usuario_id=2, tienda_id=7, rol="empleado", activo=True, perm_disponibilidad=disponibilidad,
                      perm_catalogo=catalogo, perm_pedidos=pedidos),
        ])
        tienda_admin.commit()
        return 2
    return _crear


# ---------------------------------------------------------------- flujo del cliente (lote 3)

LUNES_10AM = __import__("datetime").datetime(2026, 11, 30, 10, 0)  # lunes, hora de Colombia


@pytest.fixture
def reloj(monkeypatch):
    """Fija la hora local de Colombia (por defecto lunes 10:00). ``reloj(dt)`` la cambia."""
    from app.services import horario_service
    estado = {"ahora": LUNES_10AM}
    monkeypatch.setattr(horario_service, "ahora_local", lambda: estado["ahora"])

    def _fijar(dt):
        estado["ahora"] = dt
    return _fijar


@pytest.fixture
def tienda_cliente(tienda_admin, reloj):
    """Tienda 7 lista para vender y tienda 8 ajena.

    Tienda 7: lunes a sábado 08:00-18:00; recogida y domicilio; pedido mínimo 20.000;
    zona "Norte" ($5.000). Productos: Arroz (EXISTENCIAS 10, $4.500), Pan (SIMPLE disponible, $500),
    Leche (SIMPLE agotada, $3.200), Queso (inactivo). Tienda 8: Café ($9.000).
    """
    from datetime import time
    from app.models.catalogo import Producto
    from app.models.tienda import Categoria, Horario, Tienda, ZonaEnvio

    db = tienda_admin
    t = db.get(Tienda, 7)
    t.nombre, t.recogida_tienda, t.domicilio, t.pedido_minimo = "Tienda Doña Rosa", True, True, 20000
    db.add_all([Horario(tienda_id=7, dia_semana=d, apertura=time(8), cierre=time(18)) for d in range(6)])
    db.add_all([
        Tienda(id=8, nombre="Otra Tienda", direccion="X", telefono="1234567", categoria="C"),
        Categoria(id=1, tienda_id=7, nombre="Granos", orden=1),
        Categoria(id=2, tienda_id=7, nombre="Lácteos", orden=2),
        Categoria(id=3, tienda_id=7, nombre="Aseo", orden=3),
        Categoria(id=9, tienda_id=8, nombre="Bebidas", orden=1),
        ZonaEnvio(id=1, tienda_id=7, nombre="Norte", tarifa=5000),
        ZonaEnvio(id=9, tienda_id=8, nombre="Sur", tarifa=1000),
    ])
    db.add_all([Horario(tienda_id=8, dia_semana=d, apertura=time(0), cierre=time(23, 59)) for d in range(7)])
    comunes = dict(foto_file_id="F", descripcion="desc")
    db.add_all([
        Producto(id=1, tienda_id=7, categoria_id=1, nombre="Arroz", unidad="kg", precio=4500,
                 modo_inventario="EXISTENCIAS", existencias=10, umbral_bajo=2, disponible=True, **comunes),
        Producto(id=2, tienda_id=7, categoria_id=1, nombre="Pan", unidad="unidad", precio=500,
                 modo_inventario="SIMPLE", disponible=True, **comunes),
        Producto(id=3, tienda_id=7, categoria_id=2, nombre="Leche", unidad="litro", precio=3200,
                 modo_inventario="SIMPLE", disponible=False, **comunes),
        Producto(id=4, tienda_id=7, categoria_id=2, nombre="Queso", unidad="bloque", precio=9000,
                 modo_inventario="SIMPLE", disponible=True, activo=False, **comunes),
        Producto(id=5, tienda_id=8, categoria_id=9, nombre="Café", unidad="libra", precio=9000,
                 modo_inventario="SIMPLE", disponible=True, **comunes),
    ])
    db.commit()
    return db


@pytest.fixture
def como(client):
    """``como(telegram_id)`` autentica las siguientes peticiones como ese usuario de Telegram."""
    def _como(telegram_id, nombre="Ana"):
        app.dependency_overrides[get_current_user] = lambda: {"id": telegram_id, "first_name": nombre, "username": None}
        return client
    try:
        yield _como
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def notificaciones(monkeypatch):
    """Captura los mensajes que el backend enviaría por Telegram: lista de (chat_id, texto)."""
    from app.services import notificaciones_service
    enviados = []

    async def falso_enviar(chat_id, texto, bot=None, **kwargs):
        enviados.append((str(chat_id), texto))
        return True
    monkeypatch.setattr(notificaciones_service, "enviar", falso_enviar)
    return enviados
