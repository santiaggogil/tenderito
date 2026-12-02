"""Bloque 1 de usabilidad Tenderito: bienvenida por perfil (HU-32), indicador y cambio de rol (HU-33),
ayuda contextual (HU-35) e identidad/tono (HU-45)."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.bot import inicio
from app.models.tienda import RolTienda, Tienda, Usuario
from app.services import contexto_service, notificaciones_service
from tests.bot_helpers import TG_EMPLEADO, TG_USER, _callback, _texto, ultimo

NUEVO = {"id": 777, "is_bot": False, "first_name": "Lucía"}


def _comando(texto, user=TG_USER):
    upd = _texto(texto, user)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]
    return upd


@pytest.fixture
def varios_roles(tienda_admin):
    """Usuario 123: Administrador de «T» (7), Empleado de «MercaTodo» (8) con pedidos y catálogo,
    y Domiciliario de «Surtimax» (9)."""
    db = tienda_admin
    db.add_all([
        Tienda(id=8, nombre="MercaTodo", direccion="D", telefono="1234567", categoria="C"),
        Tienda(id=9, nombre="Surtimax", direccion="D", telefono="1234567", categoria="C"),
    ])
    db.flush()
    db.add_all([
        RolTienda(usuario_id=1, tienda_id=8, rol="empleado", activo=True, perm_pedidos=True, perm_catalogo=True),
        RolTienda(usuario_id=1, tienda_id=9, rol="domiciliario", activo=True),
    ])
    db.commit()
    return db


# ================================================================ HU-32: bienvenida por perfil

def test_usuario_nuevo_ve_bienvenida_con_tres_perfiles(bot_env, db_session):
    app, process, api = bot_env
    process(_comando("/start", NUEVO))
    texto, botones = ultimo(api)
    assert texto.startswith("¡Hola, veci! 👋 Soy Tenderito") and "¿Qué quieres hacer?" in texto
    assert botones[:3] == ["bv_comprar", "bv_tienda", "bv_trabajo"]
    etiquetas = [b.text for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    assert etiquetas[:3] == ["🛒 Quiero comprar", "🏪 Tengo una tienda", "🛵 Trabajo en una tienda"]
    assert contexto_service.es_usuario_nuevo(db_session, 777)  # mirar la bienvenida no lo registra


@pytest.mark.parametrize("opcion, destino", [("bv_comprar", "menu_inicio"), ("bv_tienda", "reg_start"),
                                             ("bv_trabajo", "inv_codigo")])
def test_cada_perfil_muestra_tutorial_de_3_pasos_y_lleva_a_su_flujo(bot_env, db_session, opcion, destino):
    app, process, api = bot_env
    process(_comando("/start", NUEVO))
    process(_callback(opcion, NUEVO))
    texto, botones = ultimo(api)
    assert all(paso in texto for paso in ("1️⃣", "2️⃣", "3️⃣"))
    assert botones[0] == destino
    if opcion == "bv_trabajo":
        assert "código de invitación" in texto
    if opcion != "bv_comprar":
        assert "bv_inicio" in botones                                   # puede volver a elegir perfil


def test_quiero_comprar_registra_al_usuario_como_cliente_y_luego_va_a_su_menu(bot_env, db_session):
    app, process, api = bot_env
    process(_comando("/start", NUEVO))
    process(_callback("bv_comprar", NUEVO))
    assert not contexto_service.es_usuario_nuevo(db_session, 777)
    process(_comando("/start", NUEVO))                                  # ya es existente: directo a su menú
    texto, botones = ultimo(api)
    assert texto.startswith("🛒 Cliente") and "Hola, veci" not in texto
    assert botones == ["cli_peds", "md_ver", "reg_start", "inv_codigo", "ayuda_inicio"]  # un solo rol: sin "Cambiar"


def test_tengo_una_tienda_lleva_al_registro_y_queda_como_administrador(bot_env, db_session):
    app, process, api = bot_env
    process(_comando("/start", NUEVO))
    process(_callback("bv_tienda", NUEVO))
    process(_callback("reg_start", NUEVO))
    for dato in ("MercaTodo", "Calle 5 # 6-7", "3001234567", "Tienda de barrio"):
        process(_texto(dato, NUEVO))
    process(_callback("reg_confirmar", NUEVO))
    texto, botones = ultimo(api)
    assert "«MercaTodo» quedó registrada" in texto and "👉" in texto
    tienda = db_session.query(Tienda).filter_by(nombre="MercaTodo").one()
    assert botones == [f"tienda_{tienda.id}"]
    assert contexto_service.contexto_actual(db_session, 777).etiqueta == "🏪 Administrador · MercaTodo"


def test_invitacion_aceptada_deja_el_nuevo_rol_como_contexto(bot_env, tienda_admin):
    from app.services import personal_service
    db = tienda_admin
    codigo = personal_service.crear_invitacion(db, 7, 1, rol="domiciliario").codigo
    app, process, api = bot_env
    process(_comando(f"/start inv_{codigo}", NUEVO))
    textos = [k.get("text", "") for k in api["log"]]
    assert any("Ahora eres Domiciliario" in t for t in textos)
    assert any(t.startswith("📣 Para: 🏪 Administrador · «T»") and "Lucía se unió" in t for t in textos)
    assert contexto_service.contexto_actual(db, 777).etiqueta == "🛵 Domiciliario · T"


# ================================================================ HU-33: indicador, menú por rol y cambio de rol

def test_usuario_con_varios_roles_ve_indicador_y_boton_cambiar(bot_env, varios_roles):
    app, process, api = bot_env
    process(_comando("/start"))
    texto, botones = ultimo(api)
    assert texto.startswith("🏪 Administrador · T")                     # predeterminado: Administrador
    assert "rol_ver" in botones and botones[-1] == "ayuda_inicio"
    process(_callback("rol_ver"))
    texto, botones = ultimo(api)
    assert "Ahora estás como: 🏪 Administrador · T" in texto
    assert botones[:4] == ["rol_set_admin_7", "rol_set_empleado_8", "rol_set_domiciliario_9", "rol_set_cliente_0"]
    etiquetas = [b.text for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f][:4]
    assert etiquetas == ["✅ 🏪 Administrador · T", "👷 Empleado · MercaTodo (pedidos, catálogo)",
                         "🛵 Domiciliario · Surtimax", "🛒 Cliente"]


def test_cambio_de_rol_se_guarda_y_persiste(bot_env, varios_roles):
    app, process, api = bot_env
    process(_callback("rol_set_empleado_8"))
    texto, botones = ultimo(api)
    assert "✅ Listo, cambiaste de rol" in texto and "👷 Empleado · MercaTodo (pedidos, catálogo)" in texto
    varios_roles.expire_all()
    u = varios_roles.query(Usuario).filter_by(telegram_id="123").one()
    assert (u.rol_activo, u.tienda_activa_id) == ("empleado", 8)       # guardado en la BD, no en la sesión
    app.drop_user_data(123)                                             # otra sesión del bot
    process(_comando("/start"))
    assert ultimo(api)[0].startswith("👷 Empleado · MercaTodo")


def test_menu_filtrado_por_rol(bot_env, varios_roles):
    app, process, api = bot_env
    process(_callback("rol_set_empleado_8"))
    botones = ultimo(api)[1]
    assert {"conf_pedidos_8", "conf_categorias_8", "conf_productos_8"} <= set(botones)
    assert not any(b.startswith(("conf_personal", "conf_disponibilidad", "conf_zonas", "conf_promos")) for b in botones)
    assert not any(b.endswith("_7") for b in botones)                    # nada de la tienda del otro rol
    process(_callback("rol_set_domiciliario_9"))
    assert ultimo(api)[1] == ["ent_lista", "rol_ver", "ayuda_inicio"]
    process(_callback("rol_set_cliente_0"))
    texto, botones = ultimo(api)
    assert "🛒 Cliente" in texto and not any(b.startswith(("conf_", "ent_")) for b in botones)
    process(_callback("rol_set_admin_7"))
    assert {"conf_personal_7", "conf_zonas_7", "conf_pedidos_7"} <= set(ultimo(api)[1])


def test_no_se_puede_elegir_un_rol_ajeno(bot_env, varios_roles):
    app, process, api = bot_env
    process(_callback("rol_set_admin_8"))                               # es empleado de 8, no administrador
    texto, botones = ultimo(api)
    assert "Ese rol ya no está activo para ti" in texto and "👉" in texto and botones == ["rol_ver"]
    assert contexto_service.contexto_actual(varios_roles, 123).rol == "admin"


def test_rol_guardado_desactivado_vuelve_al_predeterminado(varios_roles):
    db = varios_roles
    contexto_service.elegir_contexto(db, 123, "empleado", 8)
    db.query(RolTienda).filter_by(usuario_id=1, tienda_id=8).one().activo = False
    db.commit()
    assert contexto_service.contexto_actual(db, 123).etiqueta == "🏪 Administrador · T"


def test_empleado_sin_permisos_lo_sabe_y_sabe_que_hacer(bot_env, agregar_empleado):
    agregar_empleado()
    app, process, api = bot_env
    process(_comando("/start", TG_EMPLEADO))
    texto, botones = ultimo(api)
    assert texto.startswith("👷 Empleado · T (sin permisos aún)") and "Pídele al administrador" in texto
    assert botones == ["rol_ver", "ayuda_inicio"]


def test_elegir_tienda_desde_mis_tiendas_fija_el_contexto(bot_env, varios_roles):
    app, process, api = bot_env
    process(_callback("tienda_8"))
    assert ultimo(api)[0].startswith("👷 Empleado · MercaTodo")
    assert contexto_service.contexto_actual(varios_roles, 123).tienda_id == 8


def test_avisos_indican_rol_y_tienda():
    bot = AsyncMock()
    alerta = {"nivel": "AGOTADO", "producto": "Arroz", "unidad": "kg", "tienda": "MercaTodo", "destinatarios": ["5"]}
    asyncio.run(notificaciones_service.notificar_alertas([alerta], bot=bot))
    assert bot.send_message.await_args.kwargs["text"].startswith("📣 Para: 🏪 Equipo de «MercaTodo»")
    asignacion = {"id": 3, "tienda": "MercaTodo", "domiciliario_telegram_id": "6", "items": [], "medio_pago": "EFECTIVO",
                  "total": 1000, "cliente": {"nombre": "Ana", "telefono": "1"}, "direccion": "Calle 1", "zona": "Norte"}
    asyncio.run(notificaciones_service.notificar_asignacion(asignacion, bot=bot))
    assert bot.send_message.await_args.kwargs["text"].startswith("📣 Para: 🛵 Domiciliario · «MercaTodo»")
    cambio = {"actor": "TIENDA", "estado": "CONFIRMADO", "pedido_id": 3, "tienda": "MercaTodo", "cliente_telegram_id": "7",
              "modalidad": "RECOGIDA"}
    asyncio.run(notificaciones_service.notificar_cambio_estado(cambio, bot=bot))
    texto = bot.send_message.await_args.kwargs["text"]
    assert texto.startswith("📣 Para: 🛒 Cliente · «MercaTodo»") and "«MercaTodo»" in texto.split("\n", 1)[1]


# ================================================================ HU-35: ayuda contextual

def test_ayuda_por_pantalla_y_por_rol(bot_env, varios_roles):
    app, process, api = bot_env
    process(_comando("/start"))
    process(_callback("ayuda_inicio"))
    texto, botones = ultimo(api)
    assert texto.startswith("❓ Ayuda · 🏪 Administrador · T") and "pedidos" in texto and botones == ["menu_inicio"]
    process(_callback("conf_pedidos_7"))                                # la pantalla actual pasa a "pedidos"
    process(_comando("/ayuda"))
    assert "confírmalos o recházalos" in ultimo(api)[0]
    process(_callback("rol_set_domiciliario_9"))
    process(_comando("/ayuda"))
    texto = ultimo(api)[0]
    assert texto.startswith("❓ Ayuda · 🛵 Domiciliario · Surtimax") and "Mis entregas" in texto
    process(_callback("menu_inicio"))                                   # "Volver al menú"
    assert ultimo(api)[0].startswith("🛵 Domiciliario · Surtimax")


def test_ayuda_para_usuario_nuevo_y_en_cambio_de_rol(bot_env, db_session, varios_roles):
    app, process, api = bot_env
    process(_comando("/ayuda", NUEVO))
    texto, botones = ultimo(api)
    assert "Nuevo en Tenderito" in texto and "código" in texto and botones == ["bv_inicio"]
    process(_comando("/rol"))
    process(_comando("/ayuda"))
    assert "el menú solo muestra las opciones de ese rol" in ultimo(api)[0]


def test_ayuda_en_medio_de_un_flujo_no_lo_interrumpe(bot_env, db_session):
    app, process, api = bot_env
    process(_callback("reg_start", NUEVO))
    process(_comando("/ayuda", NUEVO))
    texto = ultimo(api)[0]
    assert "nombre, dirección, teléfono y categoría" in texto and "Puedes seguir donde ibas" in texto
    process(_texto("MercaTodo", NUEVO))                                 # el registro sigue esperando el nombre
    assert ultimo(api)[0].startswith("2/4")


def test_comandos_registrados_con_descripcion():
    import main
    bot = AsyncMock()
    asyncio.run(main.configurar_bot_telegram(bot))
    comandos = {c.command: c.description for c in bot.set_my_commands.await_args.args[0]}
    assert {"start", "ayuda", "rol", "catalogo", "mis_pedidos", "entregas"} <= set(comandos)
    assert all(d.strip() for d in comandos.values())


def test_pantalla_se_deduce_del_callback_y_del_comando():
    from telegram import Update
    casos = {"conf_personal_7": "personal", "inv_set_SIMPLE": "disponibilidad", "inv_codigo": "unirse",
             "promo_ver_7_1": "promociones", "hist_e_7": "reportes", "ent_ver_3": "entregas", "md_ver": "misdatos",
             "ayuda_inicio": None}
    for data, pantalla in casos.items():
        assert inicio.pantalla_de(Update.de_json(_callback(data), None)) == pantalla, data
    assert inicio.pantalla_de(Update.de_json(_comando("/mis_pedidos"), None)) == "mis_pedidos"


# ================================================================ HU-45: tono y errores con siguiente paso

def test_errores_dicen_que_hacer_despues():
    from fastapi import HTTPException
    from app.bot.comun import texto_error
    negocio = texto_error(HTTPException(status_code=409, detail={"code": "X", "message": "La zona ya existe"}))
    assert negocio.startswith("❌ La zona ya existe") and "👉" in negocio and "/ayuda" in negocio
    inesperado = texto_error(RuntimeError("boom"))
    assert "boom" not in inesperado and "👉" in inesperado and "/start" in inesperado


def test_opcion_vencida_explica_como_volver(bot_env):
    app, process, api = bot_env
    process(_callback("algo_raro"))
    assert "/start para volver a tu menú" in str(api["answer"].await_args)


def test_migracion_agrega_columnas_de_contexto(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from app.db.migraciones import asegurar_columnas
    engine = create_engine(f"sqlite:///{tmp_path / 'vieja.db'}")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE usuarios (id INTEGER PRIMARY KEY, telegram_id VARCHAR, nombre VARCHAR)"))
    assert {"usuarios.rol_activo", "usuarios.tienda_activa_id"} <= set(asegurar_columnas(engine))
    assert {"rol_activo", "tienda_activa_id"} <= {c["name"] for c in inspect(engine).get_columns("usuarios")}
    assert asegurar_columnas(engine) == []                              # idempotente
