"""Bloque 2 de la SPEC v1.2 (tienda): checklist de configuración (HU-34, AC-111 a AC-114),
QR de la tienda (HU-38, AC-115 a AC-117) y cierre temporal (HU-40, AC-118 a AC-120, BR-033)."""
import io
from datetime import date, datetime, time

import pytest
from PIL import Image

from app.models.catalogo import Producto
from app.models.tienda import Categoria, Horario, Tienda
from app.services import checklist_service, cierre_service, exploracion_service, qr_service
from tests.bot_helpers import TG_EMPLEADO, TG_USER, _callback, _texto, ultimo
from tests.test_pedidos import RECOGIDA, _carrito, _confirmar, _preview

T = 7
API = "/api/v1"
CLIENTE = 900
NUEVO = {"id": 777, "is_bot": False, "first_name": "Lucía"}


def _comando(texto, user=TG_USER):
    upd = _texto(texto, user)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]
    return upd


def _textos(api) -> list[str]:
    return [k.get("text", "") for k in api["log"]]


@pytest.fixture
def https(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://demo.trycloudflare.com/app/")


@pytest.fixture
def casi_lista(tienda_admin):
    """Tienda 7 con todo menos horarios: recogida, una categoría y un producto activo."""
    db = tienda_admin
    t = db.get(Tienda, T)
    t.recogida_tienda = True
    db.add(Categoria(id=1, tienda_id=T, nombre="Granos", orden=1))
    db.add(Producto(id=1, tienda_id=T, categoria_id=1, nombre="Arroz", unidad="kg", precio=4500,
                    modo_inventario="SIMPLE", disponible=True, foto_file_id="F", descripcion="d"))
    db.commit()
    return db


# ================================================================ HU-34 checklist

def test_ac_111_admin_ve_porcentaje_y_lista_al_abrir_su_tienda(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    texto, botones = ultimo(api)
    assert texto.startswith("🏪 Administrador · T")
    assert "📋 Tu tienda va en 20 % (1 de 5)" in texto
    for linea in ("✅ Datos básicos", "⬜ Horarios de atención", "⬜ Modalidades de entrega",
                  "⬜ Al menos una categoría", "⬜ Al menos un producto activo"):
        assert linea in texto
    assert "Zonas" not in texto                                         # sin domicilio no aplica
    tienda_admin.get(Tienda, T).domicilio = True
    tienda_admin.commit()
    process(_comando("/start"))
    assert "⬜ Zonas y tarifas de domicilio" in ultimo(api)[0] and "(2 de 6)" in ultimo(api)[0]


def test_ac_111_empleado_no_ve_el_checklist(bot_env, agregar_empleado):
    agregar_empleado(catalogo=True)
    app, process, api = bot_env
    process(_comando("/start", TG_EMPLEADO))
    assert "📋" not in ultimo(api)[0] and "qr_7" not in ultimo(api)[1]


def test_ac_112_cada_pendiente_tiene_boton_a_su_configuracion(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    botones = ultimo(api)[1]
    for destino in ("conf_horarios_7", "conf_modalidades_7", "cat_nueva_7", "prod_nuevo_7"):
        assert destino in botones
    etiquetas = [b.text for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    assert "⬜ 🕒 Configurar horarios" in etiquetas
    assert botones[-2:] == ["rol_ver", "ayuda_inicio"]


def test_ac_112_al_completar_un_paso_el_porcentaje_se_actualiza(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    process(_callback(f"conf_horarios_{T}"))
    process(_texto("0 08:00-18:00"))
    texto = ultimo(api)[0]
    assert "Horarios guardados" in texto and "📋 Avance de tu tienda: 40 %" in texto
    assert "horarios de atención" not in texto.split("Te falta:")[1]
    process(_callback(f"tienda_{T}"))
    texto, botones = ultimo(api)
    assert "✅ Horarios de atención" in texto and "(2 de 5)" in texto
    assert botones.count("conf_horarios_7") == 1                        # ya no aparece como pendiente


def test_ac_113_al_llegar_al_100_tienda_lista_y_envia_qr(bot_env, casi_lista):
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))                                   # 80 %: lo recuerda
    assert "80 %" in ultimo(api)[0]
    process(_callback(f"conf_horarios_{T}"))
    process(_texto("0 08:00-18:00"))
    assert "🎉 ¡Tu tienda está lista!" in ultimo(api)[0] and "QR" in ultimo(api)[0]
    api["foto"].assert_awaited_once()                                   # el QR llega solo
    api["documento"].assert_awaited_once()
    process(_callback(f"tienda_{T}"))
    texto, botones = ultimo(api)
    assert "Tu tienda está lista" in texto and "📋" not in texto and "qr_7" in botones


def test_ac_113_si_ya_estaba_lista_no_reenvia_el_qr(bot_env, casi_lista):
    casi_lista.add(Horario(tienda_id=T, dia_semana=0, apertura=time(8), cierre=time(18)))
    casi_lista.commit()
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    process(_callback(f"conf_horarios_{T}"))
    process(_texto("1 08:00-18:00"))
    assert "Tu tienda está lista" in ultimo(api)[0]
    api["foto"].assert_not_awaited()


def test_ac_114_sin_horario_ni_productos_activos_no_aparece_en_la_busqueda(como, tienda_cliente):
    db = tienda_cliente
    db.add(Tienda(id=10, nombre="Tienda Nueva", direccion="D", telefono="1234567", categoria="C"))
    db.commit()
    nombres = lambda: [t["nombre"] for t in como(CLIENTE).get(f"{API}/tiendas", params={"q": "tienda"}).json()]  # noqa: E731
    assert "Tienda Nueva" not in nombres() and "Tienda Doña Rosa" in nombres()
    db.add(Horario(tienda_id=10, dia_semana=0, apertura=time(8), cierre=time(18)))
    db.commit()
    assert "Tienda Nueva" not in nombres()                              # solo horario: aún no
    db.add(Categoria(id=20, tienda_id=10, nombre="Varios", orden=1))
    db.add(Producto(id=20, tienda_id=10, categoria_id=20, nombre="Pan", unidad="u", precio=500, activo=False,
                    modo_inventario="SIMPLE", disponible=True, foto_file_id="F", descripcion="d"))
    db.commit()
    assert "Tienda Nueva" not in nombres()                              # producto inactivo: aún no
    db.get(Producto, 20).activo = True
    db.commit()
    assert "Tienda Nueva" in nombres()


def test_checklist_se_calcula_de_los_datos_reales(tienda_cliente):
    chk = checklist_service.checklist(tienda_cliente, T)
    assert chk.lista and chk.porcentaje == 100 and [p.clave for p in chk.pasos] == [
        "datos", "horarios", "modalidades", "zonas", "categoria", "producto"]
    assert checklist_service.checklist(tienda_cliente, 999) is None


# ================================================================ HU-38 QR

def test_ac_115_png_con_qr_nombre_y_lema_listo_para_imprimir():
    enlace = qr_service.enlace_tienda("tenderito_bot", 7)
    assert enlace == "https://t.me/tenderito_bot?start=tienda_7"
    png = qr_service.png_tienda("Tienda Doña Rosa", enlace)
    imagen = Image.open(io.BytesIO(png))
    assert imagen.format == "PNG" and imagen.height > imagen.width >= 800
    assert imagen.info.get("dpi", (0, 0))[0] >= 299                     # resolución de impresión
    assert qr_service.LEMA == "Escanéame para pedir"
    assert qr_service.nombre_archivo("Tienda Doña Rosa") == "qr-tienda-dona-rosa.png"


def test_ac_115_el_qr_codifica_el_deep_link(monkeypatch):
    import qrcode
    datos = []
    original = qrcode.QRCode.add_data
    monkeypatch.setattr(qrcode.QRCode, "add_data", lambda self, d, *a, **k: (datos.append(d), original(self, d, *a, **k)))
    qr_service.png_tienda("X", "https://t.me/b?start=tienda_3")
    assert datos == ["https://t.me/b?start=tienda_3"]


def test_ac_115_bot_envia_qr_como_foto_y_archivo(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_callback(f"qr_{T}"))
    foto = api["foto"].await_args.kwargs
    assert foto["photo"][:8] == b"\x89PNG\r\n\x1a\n"
    assert "https://t.me/test_bot?start=tienda_7" in foto["caption"] and "Tienda Doña Rosa" in foto["caption"]
    documento = api["documento"].await_args.kwargs["document"]
    assert documento.filename == "qr-tienda-dona-rosa.png"


def test_ac_115_solo_el_administrador_obtiene_el_qr(bot_env, agregar_empleado):
    agregar_empleado(catalogo=True, pedidos=True, disponibilidad=True)
    app, process, api = bot_env
    process(_callback(f"qr_{T}", TG_EMPLEADO))
    assert "No tiene permisos" in ultimo(api)[0] and "👉" in ultimo(api)[0]
    api["foto"].assert_not_awaited()


def test_ac_116_deep_link_abre_la_mini_app_en_el_catalogo(bot_env, tienda_cliente, https):
    app, process, api = bot_env
    process(_comando("/start tienda_7", NUEVO))
    texto = ultimo(api)[0]
    boton = api["log"][-1]["reply_markup"].inline_keyboard[0][0]
    assert "¡Bienvenido a «Tienda Doña Rosa»!" in texto
    assert boton.web_app.url == "https://demo.trycloudflare.com/app/?tienda=7"
    from app.services import contexto_service
    assert not contexto_service.es_usuario_nuevo(tienda_cliente, 777)  # su próximo /start va a su menú


def test_ac_116_url_de_la_mini_app_con_tienda(monkeypatch):
    from app.bot import cliente
    from app.core.config import settings
    monkeypatch.setattr(settings, "MINIAPP_URL", "https://x.dev/app/?v=2")
    assert cliente.url_miniapp(7) == "https://x.dev/app/?v=2&tienda=7"
    assert cliente.url_miniapp() == "https://x.dev/app/?v=2"
    assert qr_service.tienda_del_parametro("tienda_12") == 12
    assert qr_service.tienda_del_parametro("tienda_x") is None and qr_service.tienda_del_parametro("inv_ABC") is None


@pytest.mark.parametrize("parametro", ["tienda_999", "tienda_10", "tienda_abc"])
def test_ac_117_enlace_inexistente_o_inactivo_muestra_mensaje_y_busqueda(bot_env, tienda_cliente, https, parametro):
    tienda_cliente.add(Tienda(id=10, nombre="Sin productos", direccion="D", telefono="1234567", categoria="C"))
    tienda_cliente.commit()
    app, process, api = bot_env
    process(_comando(f"/start {parametro}", NUEVO))
    texto = ultimo(api)[0]
    assert "no existe o que todavía no está disponible" in texto and "👉 Busca otra tienda" in texto
    boton = api["log"][-1]["reply_markup"].inline_keyboard[0][0]
    assert boton.web_app.url == "https://demo.trycloudflare.com/app/"      # la búsqueda de tiendas


def test_ac_117_la_api_informa_si_la_tienda_esta_publicada(como, tienda_cliente):
    tienda_cliente.add(Tienda(id=10, nombre="Sin productos", direccion="D", telefono="1234567", categoria="C"))
    tienda_cliente.commit()
    c = como(CLIENTE)
    assert c.get(f"{API}/tiendas/7").json()["publicada"] is True
    assert c.get(f"{API}/tiendas/10").json()["publicada"] is False
    r = c.get(f"{API}/tiendas/999")
    assert r.status_code == 404 and r.json()["code"] == "TIENDA_NO_ENCONTRADA"


# ================================================================ HU-40 cierre temporal

def test_ac_118_cierre_con_motivo_fecha_y_confirmacion(bot_env, tienda_cliente):
    db = tienda_cliente
    app, process, api = bot_env
    process(_callback(f"cierre_{T}"))
    assert "1/2 ¿Cuál es el motivo?" in ultimo(api)[0]
    process(_texto("   "))
    assert "Escribe el motivo del cierre" in ultimo(api)[0]
    process(_texto("Vacaciones de fin de año"))
    assert "2/2" in ultimo(api)[0] and "cierre_sinfecha" in ultimo(api)[1]
    process(_texto("30/11/2026"))                                       # hoy: no vale
    assert "posterior a hoy" in ultimo(api)[0]
    process(_texto("15/12/2026"))
    texto, botones = ultimo(api)
    assert "📝 Revisa el cierre temporal" in texto and "Vacaciones de fin de año" in texto
    assert "martes 15/12/2026" in texto and botones == ["cierre_ok", "cierre_no"]
    db.expire_all()
    assert db.get(Tienda, T).cierre_temporal is False                   # sin confirmar no cambia nada
    process(_callback("cierre_ok"))
    db.expire_all()
    t = db.get(Tienda, T)
    assert (t.cierre_temporal, t.cierre_motivo, t.cierre_hasta) == (True, "Vacaciones de fin de año", date(2026, 12, 15))
    assert "quedó cerrada temporalmente" in ultimo(api)[0]
    process(_callback(f"tienda_{T}"))
    texto, botones = ultimo(api)
    assert "🔒 Cerrada temporalmente: Vacaciones de fin de año" in texto and "reabrir_7" in botones


def test_ac_118_sin_fecha_y_cancelar(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_callback(f"cierre_{T}"))
    process(_texto("Inventario"))
    process(_callback("cierre_sinfecha"))
    assert "Sin fecha: la reabres tú" in ultimo(api)[0]
    process(_callback("cierre_no"))
    tienda_cliente.expire_all()
    assert tienda_cliente.get(Tienda, T).cierre_temporal is False and "no cerré la tienda" in ultimo(api)[0]


def test_ac_118_solo_el_administrador_cierra(bot_env, tienda_cliente, agregar_empleado):
    agregar_empleado(catalogo=True, pedidos=True, disponibilidad=True)
    app, process, api = bot_env
    process(_callback(f"cierre_{T}", TG_EMPLEADO))
    assert "No tiene permisos" in ultimo(api)[0]
    with pytest.raises(Exception):
        cierre_service.activar_cierre(tienda_cliente, T, 2, "x", None)


def test_ac_118_lectura_de_fechas():
    hoy = date(2026, 11, 30)
    assert cierre_service.leer_fecha("15/12/2026", hoy) == date(2026, 12, 15)
    assert cierre_service.leer_fecha("15-12-26", hoy) == date(2026, 12, 15)
    assert cierre_service.leer_fecha("10/01", hoy) == date(2027, 1, 10)  # sin año: la próxima
    for malo in ("mañana", "31/02/2027", "29/11/2026"):
        with pytest.raises(Exception):
            cierre_service.leer_fecha(malo, hoy)


def test_ac_119_br_033_se_explora_pero_no_se_pide(como, tienda_cliente, notificaciones):
    cierre_service.activar_cierre(tienda_cliente, T, 1, "Vacaciones", date(2026, 12, 15))
    c = como(CLIENTE)
    info = c.get(f"{API}/tiendas/7").json()
    assert info["abierta"] is False and info["cerrada_temporalmente"] is True and info["motivo_cierre"] == "Vacaciones"
    assert info["mensaje_horario"].startswith("Cerrada temporalmente: Vacaciones.") and "15/12/2026" in info["mensaje_horario"]
    assert info["reapertura"] == "martes 15/12/2026"
    lista = c.get(f"{API}/tiendas", params={"q": "rosa"}).json()
    assert lista[0]["cerrada_temporalmente"] is True                    # sigue apareciendo en la búsqueda
    assert c.get(f"{API}/tiendas/7/productos").status_code == 200       # se puede explorar
    _carrito(c, (1, 5))                                                 # y armar el carrito
    pv = _preview(c, **RECOGIDA)
    assert pv["puede_confirmar"] is False
    problema = next(p for p in pv["problemas"] if p["code"] == "TIENDA_CERRADA")
    assert "Vacaciones" in problema["message"]
    r = _confirmar(c, **RECOGIDA)
    assert r.status_code == 409 and "Cerrada temporalmente" in r.json()["message"]


def test_ac_120_reabre_sola_al_llegar_la_fecha(como, tienda_cliente, reloj, notificaciones):
    cierre_service.activar_cierre(tienda_cliente, T, 1, "Vacaciones", date(2026, 12, 1))
    c = como(CLIENTE)
    assert c.get(f"{API}/tiendas/7").json()["cerrada_temporalmente"] is True
    reloj(datetime(2026, 12, 1, 10, 0))                                 # martes: día de reapertura
    info = c.get(f"{API}/tiendas/7").json()
    assert info["cerrada_temporalmente"] is False and info["abierta"] is True
    _carrito(c, (1, 5))
    assert _confirmar(c, **RECOGIDA).status_code == 201


def test_ac_120_reabrir_manual_con_confirmacion(bot_env, tienda_cliente):
    cierre_service.activar_cierre(tienda_cliente, T, 1, "Inventario", None)
    app, process, api = bot_env
    process(_callback(f"reabrir_{T}"))
    texto, botones = ultimo(api)
    assert "¿Reabrir «Tienda Doña Rosa»?" in texto and botones[0] == "reabrirok_7"
    tienda_cliente.expire_all()
    assert tienda_cliente.get(Tienda, T).cierre_temporal is True        # aún no confirma
    process(_callback("reabrirok_7"))
    tienda_cliente.expire_all()
    t = tienda_cliente.get(Tienda, T)
    assert (t.cierre_temporal, t.cierre_motivo, t.cierre_hasta) == (False, None, None)
    assert "está abierta de nuevo" in ultimo(api)[0]
    info = exploracion_service.info_tienda(tienda_cliente, T)
    assert info["abierta"] is True and info["cerrada_temporalmente"] is False


def test_ayuda_de_qr_y_cierre(bot_env, tienda_cliente):
    app, process, api = bot_env
    process(_callback(f"cierre_{T}"))
    process(_comando("/ayuda"))
    assert "Cierra la tienda por vacaciones" in ultimo(api)[0] and "Puedes seguir donde ibas" in ultimo(api)[0]
    process(_texto("Vacaciones"))                                       # el flujo sigue
    assert "2/2" in ultimo(api)[0]


def test_migracion_agrega_columnas_de_cierre(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from app.db.migraciones import asegurar_columnas
    engine = create_engine(f"sqlite:///{tmp_path / 'vieja.db'}")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE tiendas (id INTEGER PRIMARY KEY, nombre VARCHAR)"))
        c.execute(text("INSERT INTO tiendas (id, nombre) VALUES (1, 'Vieja')"))
    agregadas = set(asegurar_columnas(engine))
    assert {"tiendas.cierre_temporal", "tiendas.cierre_motivo", "tiendas.cierre_hasta"} <= agregadas
    with engine.begin() as c:
        assert c.execute(text("SELECT cierre_temporal FROM tiendas")).scalar() in (0, False)
    assert {"cierre_temporal", "cierre_hasta"} <= {c["name"] for c in inspect(engine).get_columns("tiendas")}


def test_ac_115_sin_fuentes_del_sistema_usa_la_de_pillow(monkeypatch):
    """En Render (Linux) puede no haber Arial ni DejaVu: el PNG se genera con la fuente incluida en Pillow."""
    from PIL import ImageFont

    truetype = ImageFont.truetype

    def sin_fuente(fuente, *args, **kwargs):
        if isinstance(fuente, str):                                     # fuentes del sistema por nombre
            raise OSError("no hay fuente")
        return truetype(fuente, *args, **kwargs)                        # la incluida en Pillow
    monkeypatch.setattr(ImageFont, "truetype", sin_fuente)
    qr_service._fuente.cache_clear()
    try:
        png = qr_service.png_tienda("Tienda Doña Rosa", "https://t.me/b?start=tienda_7")
        assert Image.open(io.BytesIO(png)).format == "PNG"
    finally:
        qr_service._fuente.cache_clear()
