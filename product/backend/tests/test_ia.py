"""Bloque 5 de la SPEC v1.2 (IA con Gemini simulada: nunca hay llamadas reales).

Reglas críticas: BR-034 (solo propone; ids y categorías de la lista; nada se guarda sin confirmar; el
precio lo pone el Administrador), BR-035 (sin clave o con fallas: se informa y sigue lo manual),
RNF-006 (timeout de 15 s, no bloquea) y RNF-007 (una consulta cada pocos segundos)."""
import json

import httpx
import pytest

from app.core.config import settings
from app.models.catalogo import Producto
from app.services import ia_service
from tests.bot_helpers import _callback, _foto, _texto, ultimo

T = 7
API = f"/api/v1/tiendas/{T}/asistente"
CLIENTE = 900


def _respuesta(datos) -> httpx.Response:
    texto = datos if isinstance(datos, str) else json.dumps(datos)
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": texto}]}}]})


@pytest.fixture
def gemini(monkeypatch):
    """Activa la IA con una clave falsa y simula la API: ``gemini.responder(fn)`` define la respuesta."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "clave-de-prueba")
    estado = {"fn": lambda req: _respuesta({}), "peticiones": []}
    real = httpx.AsyncClient

    def cliente(*args, **kwargs):
        def manejar(request):
            estado["peticiones"].append(request)
            return estado["fn"](request)
        assert kwargs.get("timeout") == 15.0                              # RNF-006
        return real(transport=httpx.MockTransport(manejar), timeout=kwargs.get("timeout"))
    monkeypatch.setattr(ia_service.httpx, "AsyncClient", cliente)
    ia_service._ultimas.clear()

    class Control:
        peticiones = estado["peticiones"]

        @staticmethod
        def responder(fn):
            estado["fn"] = fn
    return Control


# ================================================================ HU-44 asistente (API)

def test_ac_141_sugerencias_solo_de_productos_activos_y_disponibles(como, tienda_cliente, gemini):
    gemini.responder(lambda req: _respuesta({"ids": [2, 1], "explicacion": "Pan y arroz para tu desayuno."}))
    r = como(CLIENTE).post(API, json={"consulta": "algo para un desayuno"})
    assert r.status_code == 200
    d = r.json()
    assert [p["nombre"] for p in d["productos"]] == ["Pan", "Arroz"] and d["sin_coincidencias"] is False
    assert d["explicacion"] == "Pan y arroz para tu desayuno."
    cuerpo = json.loads(gemini.peticiones[0].content)
    enviado = cuerpo["contents"][0]["parts"][0]["text"]
    assert '"Pan"' in enviado and '"Arroz"' in enviado
    assert "Leche" not in enviado and "Queso" not in enviado and "Café" not in enviado   # agotada, inactivo, otra tienda
    assert "precio" not in enviado.split("Productos:")[1]                                # solo id, nombre, categoría y unidad
    assert gemini.peticiones[0].headers["x-goog-api-key"] == "clave-de-prueba"
    assert "clave-de-prueba" not in str(gemini.peticiones[0].url)                        # la clave no va en la URL


def test_br_034_ids_inventados_o_de_otra_tienda_se_descartan(como, tienda_cliente, gemini):
    gemini.responder(lambda req: _respuesta({"ids": [999, 3, 4, 5, "2", 2, True, None], "explicacion": "Esto te sirve"}))
    d = como(CLIENTE).post(API, json={"consulta": "pan"}).json()
    assert [p["id"] for p in d["productos"]] == [2]      # 999 no existe, 3 agotado, 4 inactivo, 5 de otra tienda; sin repetidos


def test_ac_143_sin_coincidencias_lo_dice(como, tienda_cliente, gemini):
    gemini.responder(lambda req: _respuesta({"ids": [], "explicacion": ""}))
    d = como(CLIENTE).post(API, json={"consulta": "un taladro"}).json()
    assert d["productos"] == [] and d["sin_coincidencias"] is True and "No encontré productos" in d["explicacion"]


@pytest.mark.parametrize("respuesta, code", [
    (lambda req: _respuesta("esto no es json"), "IA_RESPUESTA_INVALIDA"),
    (lambda req: httpx.Response(200, json={"candidates": []}), "IA_RESPUESTA_INVALIDA"),
    (lambda req: httpx.Response(500, text="error"), "IA_NO_DISPONIBLE"),
    (lambda req: httpx.Response(429, text="cuota"), "IA_LIMITE"),
])
def test_ac_143_br_035_fallas_de_la_ia_se_informan(como, tienda_cliente, gemini, respuesta, code):
    gemini.responder(respuesta)
    r = como(CLIENTE).post(API, json={"consulta": "desayuno"})
    assert r.status_code == 503 and r.json()["code"] == code
    assert "Busca en el catálogo como siempre" in r.json()["message"]
    assert como(CLIENTE).get(f"/api/v1/tiendas/{T}/productos").status_code == 200   # el catálogo sigue


def test_rnf_006_timeout(como, tienda_cliente, gemini):
    def lento(req):
        raise httpx.ReadTimeout("timeout", request=req)
    gemini.responder(lento)
    r = como(CLIENTE).post(API, json={"consulta": "desayuno"})
    assert r.status_code == 503 and r.json()["code"] == "IA_TIEMPO_AGOTADO"


def test_br_035_sin_clave_no_hay_asistente(como, tienda_cliente):
    assert settings.GEMINI_API_KEY == ""
    assert como(CLIENTE).get(f"/api/v1/tiendas/{T}").json()["asistente"] is False      # la Mini App lo oculta
    r = como(CLIENTE).post(API, json={"consulta": "desayuno"})
    assert r.status_code == 503 and r.json()["code"] == "IA_NO_DISPONIBLE"


def test_rnf_007_una_consulta_cada_pocos_segundos(como, tienda_cliente, gemini):
    gemini.responder(lambda req: _respuesta({"ids": [2], "explicacion": "Pan"}))
    assert como(CLIENTE).post(API, json={"consulta": "pan"}).status_code == 200
    r = como(CLIENTE).post(API, json={"consulta": "arroz"})
    assert r.status_code == 429 and r.json()["code"] == "ESPERA_UN_MOMENTO"
    assert como(901).post(API, json={"consulta": "pan"}).status_code == 200            # el límite es por usuario
    assert len(gemini.peticiones) == 2


def test_consulta_valida(como, tienda_cliente, gemini):
    assert como(CLIENTE).post(API, json={"consulta": "a"}).status_code == 422
    assert como(CLIENTE).post(API, json={"consulta": "x" * 201}).status_code == 422


# ================================================================ HU-43 ficha desde la foto (servicio)

async def _ficha(gemini, datos, categorias=("Granos", "Lácteos")):
    gemini.responder(lambda req: _respuesta(datos))
    return await ia_service.sugerir_ficha(b"\xff\xd8jpeg", "image/jpeg", list(categorias))


def test_ficha_valida_con_categoria_existente(gemini):
    import asyncio
    sug = asyncio.run(_ficha(gemini, {"nombre": "Leche entera Alpina", "descripcion": "x" * 300, "unidad": "litro",
                                      "categoria": "lacteos", "precio": 99999}))
    assert sug == {"nombre": "Leche entera Alpina", "descripcion": "x" * 150, "unidad": "litro", "categoria": "Lácteos"}
    partes = json.loads(gemini.peticiones[0].content)["contents"][0]["parts"]
    assert partes[1]["inline_data"]["mime_type"] == "image/jpeg" and '"Granos"' in partes[0]["text"]


def test_br_034_categoria_inventada_queda_vacia(gemini):
    import asyncio
    sug = asyncio.run(_ficha(gemini, {"nombre": "Martillo", "descripcion": "", "unidad": "unidad", "categoria": "Ferretería"}))
    assert sug["categoria"] is None


def test_ficha_sin_nombre_es_invalida(gemini):
    import asyncio
    with pytest.raises(ia_service.IAError) as e:
        asyncio.run(_ficha(gemini, {"nombre": "", "descripcion": "", "unidad": ""}))
    assert e.value.code == "IA_RESPUESTA_INVALIDA"


# ================================================================ HU-43 en el bot

@pytest.fixture
def foto_telegram(monkeypatch):
    """get_file del bot simulado: la foto se 'descarga' sin red."""
    from unittest.mock import AsyncMock
    from telegram.ext import ExtBot

    archivo = AsyncMock()
    archivo.file_path = "photos/f.jpg"
    archivo.download_as_bytearray = AsyncMock(return_value=bytearray(b"\xff\xd8jpeg"))
    monkeypatch.setattr(ExtBot, "get_file", AsyncMock(return_value=archivo))


def _hasta_sugerencia(process, api, datos, gemini):
    gemini.responder(lambda req: _respuesta(datos))
    process(_callback(f"prod_nuevo_{T}"))
    assert "Envíala primero" in ultimo(api)[0]
    process(_foto("FOTO_ARROZ"))
    assert ultimo(api)[1][:2] == ["prod_ia", "prod_iaman"]              # AC-138: ofrece "✨ Sugerir con IA"
    process(_callback("prod_ia"))
    api["esperar"]()
    assert any("Mirando la foto" in k.get("text", "") for k in api["log"])  # el bot responde ya; la IA va aparte


def test_ac_138_139_usar_todo_pide_precio_y_confirmacion(bot_env, tienda_cliente, gemini, foto_telegram):
    db = tienda_cliente
    app, process, api = bot_env
    _hasta_sugerencia(process, api, {"nombre": "Arroz Diana", "descripcion": "Arroz blanco de grano largo",
                                     "unidad": "libra", "categoria": "Granos"}, gemini)
    texto, botones = ultimo(api)
    assert "Nombre: Arroz Diana" in texto and "Categoría: Granos" in texto and "El precio lo pones tú" in texto
    assert botones[:3] == ["prod_iausar", "prod_iaed", "prod_iades"]
    antes = db.query(Producto).count()
    process(_callback("prod_iausar"))
    assert "El precio lo pones tú" in ultimo(api)[0]                     # BR-034: el precio siempre lo escribe él
    process(_texto("2800"))
    texto, botones = ultimo(api)
    assert "Resumen del nuevo producto" in texto and "Arroz Diana" in texto and "$2.800" in texto
    assert botones == ["prod_confirmar", "prod_cancelar"]
    assert db.query(Producto).count() == antes                           # nada se guardó sin confirmar
    process(_callback("prod_confirmar"))
    p = db.query(Producto).filter_by(nombre="Arroz Diana").one()
    assert (p.unidad, p.precio, p.categoria_id, p.foto_file_id) == ("libra", 2800, 1, "FOTO_ARROZ")


def test_ac_139_editar_campo_por_campo(bot_env, tienda_cliente, gemini, foto_telegram):
    app, process, api = bot_env
    _hasta_sugerencia(process, api, {"nombre": "Leche", "descripcion": "Leche entera", "unidad": "litro",
                                     "categoria": None}, gemini)
    process(_callback("prod_iaed"))
    assert "Nombre sugerido: «Leche»" in ultimo(api)[0]
    process(_texto("Leche deslactosada"))                                # cambia el nombre
    process(_callback("prod_iamant"))                                    # mantiene la unidad
    process(_callback("prod_iamant"))                                    # mantiene la descripción
    assert "la IA no encontró una que encaje" in ultimo(api)[0]
    process(_callback("prod_iacat_2"))                                   # elige Lácteos
    assert "El precio lo pones tú" in ultimo(api)[0]
    process(_texto("4200"))
    texto = ultimo(api)[0]
    assert "Leche deslactosada" in texto and "Lácteos" in texto and "$4.200" in texto


def test_ac_139_descartar_sigue_a_mano_con_la_foto(bot_env, tienda_cliente, gemini, foto_telegram):
    app, process, api = bot_env
    _hasta_sugerencia(process, api, {"nombre": "X", "descripcion": "", "unidad": "unidad"}, gemini)
    process(_callback("prod_iades"))
    assert "Descarté la sugerencia" in ultimo(api)[0]
    process(_texto("Panela"))
    assert "Paso 2 de 6" in ultimo(api)[0]                              # el registro manual de siempre


def test_ac_140_si_la_ia_falla_se_informa_y_sigue_manual(bot_env, tienda_cliente, gemini, foto_telegram):
    app, process, api = bot_env
    gemini.responder(lambda req: httpx.Response(500, text="error"))
    process(_callback(f"prod_nuevo_{T}"))
    process(_foto("FOTO_X"))
    process(_callback("prod_ia"))
    api["esperar"]()
    assert "No pudimos hablar con la IA" in ultimo(api)[0] and "Sigamos a mano" in ultimo(api)[0]
    process(_texto("Panela"))
    assert "Paso 2 de 6" in ultimo(api)[0]
    process(_callback("prod_ia"))                                        # RNF-007: no se repite la consulta
    assert len(gemini.peticiones) == 1


def test_ac_140_sin_clave_la_foto_queda_y_sigue_manual(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_callback(f"prod_nuevo_{T}"))
    assert "Envíala primero" not in ultimo(api)[0]                       # sin clave no se ofrece la IA
    process(_foto("FOTO_X"))
    assert "La sugerencia con IA no está activada" in ultimo(api)[0]
    process(_texto("Panela"))
    process(_callback("prod_uni_0"))
    process(_texto("Panela de caña"))
    process(_callback("prod_cat_1"))
    process(_texto("1800"))
    assert "Resumen del nuevo producto" in ultimo(api)[0]                # no vuelve a pedir la foto
