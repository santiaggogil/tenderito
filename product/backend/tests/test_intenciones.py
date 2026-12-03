"""Mensajes de texto sueltos por palabras clave (intenciones.py): sin IA y sin cambiar reglas de negocio."""
import pytest

from app.bot.intenciones import NO_ENTENDI, detectar_intencion, normalizar
from app.models.tienda import Horario
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto, ultimo

CLIENTE_TG = {"id": 900, "is_bot": False, "first_name": "Ana"}


@pytest.mark.parametrize("texto, intencion", [
    ("hola", "inicio"), ("Buenas tardes", "inicio"), ("menú", "inicio"), ("empezar", "inicio"),
    ("mis pedidos", "pedidos"), ("¿Cuál es el estado de mi pedido?", "pedidos"),
    ("quiero comprar", "catalogo"), ("ver productos", "catalogo"), ("tiendas", "catalogo"),
    ("ayuda", "ayuda"), ("¿Cómo funciona?", "ayuda"), ("no entiendo nada", "ayuda"),
    ("¡BUENOS DÍAS!", "inicio"), ("CATÁLOGO", "catalogo"), ("Mi PEDIDO", "pedidos"),   # tildes y mayúsculas
    ("asdf qwerty", None), ("", None), ("pedidosya", None),                             # sin coincidencia
])
def test_detectar_intencion(texto, intencion):
    assert detectar_intencion(texto) == intencion


def test_normalizar():
    assert normalizar("¡Buenos DÍAS, veci!") == "buenos dias veci"


# ================================================================ en el bot (dispatch real)

def test_inicio_responde_como_start(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_texto("Hola!"))
    texto, botones = ultimo(api)
    assert texto.startswith("🏪 Administrador · T") and botones[0] == "conf_pedidos_7"   # el mismo menú de /start


def test_inicio_para_usuario_nuevo_muestra_bienvenida(bot_env, db_session):
    app, process, api = bot_env
    process(_texto("buenas", {"id": 777, "is_bot": False, "first_name": "Lucía"}))
    assert ultimo(api)[0].startswith("¡Hola, veci! 👋 Soy Tenderito")


def test_pedidos_como_cliente_muestra_sus_pedidos(bot_env, tienda_cliente):
    from tests.test_ciclo_pedido import crear_pedido
    pid = crear_pedido(tienda_cliente)
    app, process, api = bot_env
    process(_texto("estado de mi pedido", CLIENTE_TG))
    texto, botones = ultimo(api)
    assert "Tus pedidos" in texto and f"cli_ped_{pid}" in botones                       # como /mis_pedidos


def test_pedidos_como_administrador_abre_pedidos_de_su_tienda(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_texto("PEDIDOS"))
    texto, botones = ultimo(api)
    assert "Pedidos activos" in texto or "No hay pedidos activos" in texto
    assert "conf_pedidos_7" in botones                                                 # 🔄 Actualizar


def test_pedidos_empleado_sin_permiso_no_tiene_acceso(bot_env, agregar_empleado):
    agregar_empleado(catalogo=True)                                                    # sin perm_pedidos
    app, process, api = bot_env
    process(_texto("mis pedidos", TG_EMPLEADO))
    assert "No tiene permisos" in ultimo(api)[0]                                       # verificar_acceso


def test_catalogo_responde_como_catalogo(bot_env, tienda_cliente, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://demo.trycloudflare.com/app/")
    app, process, api = bot_env
    process(_texto("quiero comprar", CLIENTE_TG))
    boton = api["log"][-1]["reply_markup"].inline_keyboard[0][0]
    assert boton.web_app.url == "https://demo.trycloudflare.com/app/"


def test_ayuda_responde_como_ayuda(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_texto("¿cómo funciona?"))
    assert ultimo(api)[0].startswith("❓ Ayuda · 🏪 Administrador · T")


def test_sin_coincidencia_no_te_entendi_con_menu(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_texto("asdf qwerty"))
    texto, botones = ultimo(api)
    assert texto == NO_ENTENDI and botones == ["menu_inicio"]


def test_en_un_flujo_activo_el_texto_lo_atiende_el_flujo(bot_env, tienda_admin):
    """'hola' como nombre de tienda, 'ayuda' como horario inválido: el flujo lo recibe, no las intenciones."""
    app, process, api = bot_env
    process(_callback("reg_start"))
    process(_texto("Hola"))                                       # nombre de la tienda en el registro
    assert ultimo(api)[0].startswith("2/4")                      # siguió el registro (no el menú de /start)
    process(_callback("conf_horarios_7"))
    process(_texto("0 08:00-18:00"))
    textos = [k.get("text", "") for k in api["log"]]
    assert "Horarios guardados" in textos[-1] and NO_ENTENDI not in textos
    assert tienda_admin.query(Horario).filter(Horario.tienda_id == 7).count() == 1


def test_texto_invalido_en_flujo_no_dispara_no_te_entendi(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback("conf_zonas_7"))
    process(_texto("pedidos"))                                    # zona mal escrita: la valida el flujo
    textos = [k.get("text", "") for k in api["log"]]
    assert NO_ENTENDI not in textos and not any("Pedidos activos" in t for t in textos)
