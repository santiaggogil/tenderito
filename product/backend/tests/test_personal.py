"""Lote 5 · HU-04 / RF-004 (AC-010, AC-011, AC-012, AC-065, AC-066, AC-067) y HU-05 / RF-005 (AC-013 a AC-015)."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import inspect, text

from app.db.migraciones import asegurar_columnas
from app.db.session import engine
from app.models.pedido import utc_ahora
from app.models.tienda import DOMICILIARIO, EMPLEADO, EventoSeguridad, Invitacion, RolTienda, Tienda, Usuario
from app.services import personal_service as ps
from app.services.auth_service import verificar_acceso
from tests.bot_helpers import TG_EMPLEADO, _callback, _texto

T, ADMIN = 7, 1
NUEVO = {"id": 456, "first_name": "Luis"}


def _puede(db, usuario_id, tienda_id, permiso) -> bool:
    try:
        return verificar_acceso(db, usuario_id, tienda_id, permiso)
    except HTTPException:
        return False


def _uid(db, tg="456") -> int:
    return db.query(Usuario).filter_by(telegram_id=tg).one().id


@pytest.fixture
def otra_tienda(tienda_admin):
    """Tienda 8 con su propio administrador (usuario 80, Telegram 880)."""
    tienda_admin.add_all([Tienda(id=8, nombre="Otra", direccion="X", telefono="1234567", categoria="C"),
                          Usuario(id=80, telegram_id="880", nombre="Admin8"),
                          RolTienda(usuario_id=80, tienda_id=8, rol="admin", activo=True)])
    tienda_admin.commit()
    return tienda_admin


# ================================================================ invitaciones

def test_ac_010_invitacion_de_empleado_con_permisos(tienda_admin):
    db = tienda_admin
    inv = ps.crear_invitacion(db, T, ADMIN, EMPLEADO, perm_pedidos=True, perm_catalogo=True)
    assert len(inv.codigo) == 8 and set(inv.codigo) <= set(ps.ALFABETO)
    assert inv.expira_en - inv.creada_en == timedelta(hours=24)
    info = ps.aceptar_invitacion(db, inv.codigo, NUEVO)
    assert (info["tienda_id"], info["rol"]) == (T, EMPLEADO)
    rol = db.query(RolTienda).filter_by(usuario_id=_uid(db), tienda_id=T).one()
    assert (rol.rol, rol.activo, rol.perm_pedidos, rol.perm_catalogo, rol.perm_disponibilidad) == (EMPLEADO, True, True, True, False)
    assert _puede(db, rol.usuario_id, T, "pedidos") and not _puede(db, rol.usuario_id, T, "disponibilidad")


def test_ac_010_invitacion_de_domiciliario_sin_permisos_de_gestion(tienda_admin):
    db = tienda_admin
    inv = ps.crear_invitacion(db, T, ADMIN, DOMICILIARIO, perm_pedidos=True)  # se ignoran permisos
    ps.aceptar_invitacion(db, f"inv_{inv.codigo.lower()}", NUEVO)           # formato del enlace, minúsculas
    rol = db.query(RolTienda).filter_by(usuario_id=_uid(db)).one()
    assert rol.rol == DOMICILIARIO and not rol.perm_pedidos
    assert not _puede(db, rol.usuario_id, T, "pedidos")


@pytest.mark.parametrize("codigo", ["NOEXISTE", "", "   ", "inv_"])
def test_ac_012_codigo_invalido(tienda_admin, codigo):
    with pytest.raises(HTTPException) as e:
        ps.aceptar_invitacion(tienda_admin, codigo, NUEVO)
    assert e.value.detail["code"] == "INVITACION_INVALIDA" and "no es válido" in e.value.detail["message"]


def test_ac_065_codigo_reutilizado(tienda_admin):
    db = tienda_admin
    inv = ps.crear_invitacion(db, T, ADMIN, EMPLEADO)
    ps.aceptar_invitacion(db, inv.codigo, NUEVO)
    with pytest.raises(HTTPException) as e:
        ps.aceptar_invitacion(db, inv.codigo, {"id": 457, "first_name": "Otro"})
    assert e.value.detail["code"] == "INVITACION_INVALIDA"
    assert db.query(RolTienda).filter_by(tienda_id=T, rol=EMPLEADO).count() == 1


@pytest.mark.parametrize("horas", [24, 25])
def test_ac_065_codigo_vencido(tienda_admin, horas):
    db = tienda_admin
    inv = ps.crear_invitacion(db, T, ADMIN, EMPLEADO)
    inv.creada_en = utc_ahora() - timedelta(hours=horas)
    inv.expira_en = inv.creada_en + timedelta(hours=24)
    db.commit()
    with pytest.raises(HTTPException) as e:
        ps.aceptar_invitacion(db, inv.codigo, NUEVO)
    assert e.value.detail["code"] == "INVITACION_INVALIDA"
    assert db.query(Usuario).filter_by(telegram_id="456").count() == 0


def test_ac_066_roles_en_varias_tiendas_con_permisos_por_tienda(otra_tienda):
    db = otra_tienda
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, 8, 80, EMPLEADO, perm_catalogo=True).codigo, NUEVO)
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, EMPLEADO, perm_pedidos=True).codigo, NUEVO)
    uid = _uid(db)
    assert db.query(RolTienda).filter_by(usuario_id=uid).count() == 2
    assert _puede(db, uid, T, "pedidos") and not _puede(db, uid, T, "catalogo")
    assert _puede(db, uid, 8, "catalogo") and not _puede(db, uid, 8, "pedidos")


def test_mismo_usuario_puede_ser_empleado_y_domiciliario(tienda_admin):
    db = tienda_admin
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, EMPLEADO).codigo, NUEVO)
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, DOMICILIARIO).codigo, NUEVO)
    assert {r.rol for r in db.query(RolTienda).filter_by(usuario_id=_uid(db))} == {EMPLEADO, DOMICILIARIO}


def test_rol_ya_activo_no_consume_el_codigo(tienda_admin):
    db = tienda_admin
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, EMPLEADO).codigo, NUEVO)
    segunda = ps.crear_invitacion(db, T, ADMIN, EMPLEADO)
    with pytest.raises(HTTPException) as e:
        ps.aceptar_invitacion(db, segunda.codigo, NUEVO)
    assert e.value.detail["code"] == "ROL_EXISTENTE"
    db.refresh(segunda)
    assert segunda.usada_por is None
    with pytest.raises(HTTPException) as e:  # el propio administrador
        ps.aceptar_invitacion(db, segunda.codigo, {"id": 123, "first_name": "Admin"})
    assert e.value.detail["code"] == "YA_ES_ADMIN"


def test_solo_el_administrador_invita(tienda_admin, agregar_empleado):
    agregar_empleado(disponibilidad=True, pedidos=True, catalogo=True)
    with pytest.raises(HTTPException) as e:
        ps.crear_invitacion(tienda_admin, T, 2, EMPLEADO)
    assert e.value.status_code == 403


# ================================================================ lista, desactivación y permisos

def test_ac_011_desactivar_revoca_acceso_de_inmediato_y_conserva_historial(tienda_admin):
    db = tienda_admin
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, EMPLEADO, perm_pedidos=True).codigo, NUEVO)
    uid = _uid(db)
    rol_id = db.query(RolTienda).filter_by(usuario_id=uid).one().id
    assert _puede(db, uid, T, "pedidos")
    ps.desactivar(db, T, ADMIN, rol_id)
    assert not _puede(db, uid, T, "pedidos")                            # D-04: de inmediato
    rol = db.get(RolTienda, rol_id)
    assert rol is not None and rol.activo is False                      # historial conservado
    assert [p["activo"] for p in ps.listar_personal(db, T, ADMIN)] == [False]
    with pytest.raises(HTTPException) as e:
        ps.desactivar(db, T, ADMIN, rol_id)
    assert e.value.detail["code"] == "YA_INACTIVO"


def test_nueva_invitacion_reactiva_al_desactivado(tienda_admin):
    db = tienda_admin
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, EMPLEADO, perm_pedidos=True).codigo, NUEVO)
    rol_id = db.query(RolTienda).filter_by(usuario_id=_uid(db)).one().id
    ps.desactivar(db, T, ADMIN, rol_id)
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, EMPLEADO, perm_catalogo=True).codigo, NUEVO)
    rol = db.get(RolTienda, rol_id)
    db.refresh(rol)
    assert rol.activo and rol.perm_catalogo and not rol.perm_pedidos


def test_no_se_desactiva_un_administrador(tienda_admin):
    admin_rol = tienda_admin.query(RolTienda).filter_by(usuario_id=ADMIN).one()
    with pytest.raises(HTTPException) as e:
        ps.desactivar(tienda_admin, T, ADMIN, admin_rol.id)
    assert e.value.detail["code"] == "NO_PERMITIDO"


def test_ac_013_permisos_se_aplican_de_inmediato(tienda_admin, agregar_empleado):
    db = tienda_admin
    agregar_empleado(disponibilidad=True)
    rol_id = db.query(RolTienda).filter_by(usuario_id=2).one().id
    assert not _puede(db, 2, T, "pedidos")
    ps.actualizar_permisos(db, T, ADMIN, rol_id, {"perm_pedidos": True, "perm_disponibilidad": False})
    assert _puede(db, 2, T, "pedidos") and not _puede(db, 2, T, "disponibilidad")


def test_ac_014_empleado_sin_permiso_es_denegado(tienda_admin, agregar_empleado):
    agregar_empleado(catalogo=True)
    with pytest.raises(HTTPException) as e:
        verificar_acceso(tienda_admin, 2, T, "pedidos")
    assert e.value.status_code == 403 and e.value.detail["message"] == "No tiene permisos"


def test_ac_015_admin_de_otra_tienda_no_modifica_y_se_registra(otra_tienda, agregar_empleado):
    db = otra_tienda
    agregar_empleado(pedidos=True)
    rol_id = db.query(RolTienda).filter_by(usuario_id=2, tienda_id=T).one().id
    # (a) desde su propia tienda, apuntando a un rol de la tienda 7
    with pytest.raises(HTTPException) as e:
        ps.actualizar_permisos(db, 8, 80, rol_id, {"perm_pedidos": False})
    assert e.value.status_code == 403
    assert db.query(EventoSeguridad).filter_by(usuario_id=80, tienda_id=8, accion="gestionar_personal_ajeno",
                                               resultado="denegado").count() == 1
    # (b) directamente sobre la tienda 7
    with pytest.raises(HTTPException) as e:
        ps.actualizar_permisos(db, T, 80, rol_id, {"perm_pedidos": False})
    assert e.value.status_code == 403
    assert db.query(EventoSeguridad).filter_by(usuario_id=80, tienda_id=T, resultado="denegado").count() == 1
    db.expire_all()
    assert db.get(RolTienda, rol_id).perm_pedidos is True              # sin cambios


def test_solo_empleados_tienen_permisos_configurables(tienda_admin):
    db = tienda_admin
    ps.aceptar_invitacion(db, ps.crear_invitacion(db, T, ADMIN, DOMICILIARIO).codigo, NUEVO)
    rol_id = db.query(RolTienda).filter_by(usuario_id=_uid(db)).one().id
    with pytest.raises(HTTPException) as e:
        ps.actualizar_permisos(db, T, ADMIN, rol_id, {"perm_pedidos": True})
    assert e.value.detail["code"] == "NO_PERMITIDO"


# ================================================================ migración de una base existente

def test_migracion_agrega_columnas_a_tablas_viejas(db_session):
    db_session.execute(text("DROP TABLE invitaciones"))
    db_session.execute(text("CREATE TABLE invitaciones (id INTEGER PRIMARY KEY, tienda_id INTEGER NOT NULL, codigo VARCHAR NOT NULL UNIQUE)"))
    db_session.commit()
    agregadas = asegurar_columnas(engine)
    assert "invitaciones.expira_en" in agregadas and "invitaciones.rol" in agregadas
    assert {"rol", "expira_en", "usada_por"} <= {c["name"] for c in inspect(engine).get_columns("invitaciones")}
    assert asegurar_columnas(engine) == []                              # idempotente


# ================================================================ bot

def test_bot_menu_personal_solo_para_admin(bot_env, tienda_admin, agregar_empleado):
    agregar_empleado(pedidos=True, catalogo=True, disponibilidad=True)
    app, process, api = bot_env
    process(_callback(f"tienda_{T}"))
    assert f"conf_personal_{T}" in [b.callback_data for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    process(_callback(f"tienda_{T}", TG_EMPLEADO))
    assert f"conf_personal_{T}" not in [b.callback_data for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    process(_callback(f"conf_personal_{T}", TG_EMPLEADO))
    assert "No tiene permisos" in api["log"][-1]["text"]


def _generar_invitacion_bot(process, api, tipo="emp", toggles=("perm_pedidos",)) -> str:
    process(_callback(f"conf_personal_{T}"))
    process(_callback(f"inv_{tipo}_{T}"))
    for p in toggles:
        process(_callback(f"inv_tog_{p}"))
    process(_callback("inv_gen"))
    texto = api["log"][-1]["text"]
    assert "https://t.me/test_bot?start=inv_" in texto
    return texto.split("Código: ")[1].split()[0]


def _comando(texto, user):
    upd = _texto(texto, user)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]
    return upd


def test_bot_invitar_y_aceptar_por_enlace(bot_env, tienda_admin):
    db = tienda_admin
    app, process, api = bot_env
    codigo = _generar_invitacion_bot(process, api)
    assert "Gestionar pedidos" in api["log"][-1]["text"] and "Sirve una sola vez" in api["log"][-1]["text"]
    inv = db.query(Invitacion).filter_by(codigo=codigo).one()
    assert (inv.rol, inv.perm_pedidos, inv.perm_catalogo) == (EMPLEADO, True, False)
    process(_comando(f"/start inv_{codigo}", TG_EMPLEADO))             # t.me/<bot>?start=inv_<codigo>
    textos = [m.get("text", "") for m in api["log"][-3:]]
    assert any("Ahora eres Empleado de «T»" in t for t in textos)
    assert any("se unió" in m.get("text", "") and str(m.get("chat_id")) == "123" for m in api["log"][-3:])
    db.expire_all()
    assert db.query(RolTienda).filter_by(usuario_id=_uid(db), tienda_id=T, rol=EMPLEADO, activo=True).count() == 1
    process(_comando(f"/start inv_{codigo}", {"id": 999, "is_bot": False, "first_name": "Z"}))  # reutilizado
    assert "no es válido" in api["log"][-1]["text"]


def test_bot_aceptar_escribiendo_el_codigo(bot_env, tienda_admin):
    app, process, api = bot_env
    codigo = _generar_invitacion_bot(process, api, tipo="dom", toggles=())
    process(_callback("inv_codigo", TG_EMPLEADO))
    assert "Escribe el código" in api["log"][-1]["text"]
    process(_texto("ZZZZZZZZ", TG_EMPLEADO))
    assert "no es válido" in api["log"][-2]["text"] and "escríbelo de nuevo" in api["log"][-1]["text"]
    process(_texto(codigo.lower(), TG_EMPLEADO))
    assert any("Ahora eres Domiciliario" in m.get("text", "") for m in api["log"][-3:])


def test_bot_unirme_con_codigo(bot_env, tienda_admin):
    app, process, api = bot_env
    codigo = _generar_invitacion_bot(process, api)
    process(_comando(f"/unirme {codigo}", TG_EMPLEADO))
    assert any("Ahora eres Empleado" in m.get("text", "") for m in api["log"][-3:])


def test_ac_067_desactivar_con_resumen_y_confirmacion(bot_env, tienda_admin, agregar_empleado):
    db = tienda_admin
    agregar_empleado(pedidos=True)
    rid = db.query(RolTienda).filter_by(usuario_id=2).one().id
    app, process, api = bot_env
    process(_callback(f"per_ver_{T}_{rid}"))
    process(_callback(f"per_des_{T}_{rid}"))
    texto = api["log"][-1]["text"]
    assert "pierde el acceso" in texto and "historial se conserva" in texto
    process(_callback(f"per_ver_{T}_{rid}"))                             # Cancelar: sin cambios
    db.expire_all()
    assert db.get(RolTienda, rid).activo is True
    process(_callback(f"per_des_{T}_{rid}"))
    process(_callback(f"per_desok_{T}_{rid}"))
    db.expire_all()
    assert db.get(RolTienda, rid).activo is False and "desactivado" in api["log"][-1]["text"]
    process(_callback(f"tienda_{T}", TG_EMPLEADO))                       # pierde el acceso de inmediato
    assert "No tiene permisos" in api["log"][-1]["text"]


def test_ac_013_bot_editar_permisos_con_resumen(bot_env, tienda_admin, agregar_empleado):
    db = tienda_admin
    agregar_empleado(disponibilidad=True)
    rid = db.query(RolTienda).filter_by(usuario_id=2).one().id
    app, process, api = bot_env
    process(_callback(f"per_perm_{T}_{rid}"))
    process(_callback("perm_tog_perm_pedidos"))
    process(_callback("perm_tog_perm_disponibilidad"))
    process(_callback("perm_guardar"))
    texto = api["log"][-1]["text"]
    assert "Gestionar pedidos: No → Sí" in texto and "Gestionar disponibilidad: Sí → No" in texto
    db.expire_all()
    assert db.get(RolTienda, rid).perm_pedidos is False                  # aún sin confirmar
    process(_callback("perm_ok"))
    db.expire_all()
    rol = db.get(RolTienda, rid)
    assert (rol.perm_pedidos, rol.perm_disponibilidad) == (True, False)
