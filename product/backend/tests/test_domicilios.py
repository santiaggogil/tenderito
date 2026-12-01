"""Lote 5 · D-22 (asignación), HU-25 / RF-025 (AC-051, AC-052, AC-093, AC-058) y HU-26 / RF-026 (AC-053 a AC-055, AC-094)."""
import pytest
from fastapi import HTTPException

from app.models.pedido import (
    DESPACHADO, DOMICILIO, ENTREGADO, LISTO, RECOGIDA, HistorialEstado, NovedadEntrega, Pedido,
)
from app.models.tienda import DOMICILIARIO as ROL_DOM
from app.models.tienda import RolTienda, Tienda, Usuario
from app.schemas.tienda import ModalidadEntregaConfig
from app.services import pedido_service as ps
from app.services.pedido_service import DOMICILIARIO, TIENDA, cambiar_estado
from app.services.tienda_service import configurar_modalidades
from tests.bot_helpers import _callback, _texto
from tests.test_ciclo_pedido import crear_pedido

T, ADMIN = 7, 1
DOM_A = {"id": 600, "is_bot": False, "first_name": "Andrés"}
DOM_B = {"id": 601, "is_bot": False, "first_name": "Beatriz"}


def agregar_domiciliario(db, uid, tg, nombre, tienda=T, activo=True):
    db.add_all([Usuario(id=uid, telegram_id=tg, nombre=nombre),
                RolTienda(usuario_id=uid, tienda_id=tienda, rol=ROL_DOM, activo=activo)])
    db.commit()
    return uid


@pytest.fixture
def con_asignacion(tienda_cliente):
    """Tienda 7 con asignación habilitada; domiciliarios: Andrés (60, activo), Beatriz (61, activo),
    Carlos (62, desactivado) y Diana (63, de la tienda 8)."""
    db = tienda_cliente
    db.get(Tienda, 7).asignacion_domiciliario = True
    db.commit()
    agregar_domiciliario(db, 60, "600", "Andrés")
    agregar_domiciliario(db, 61, "601", "Beatriz")
    agregar_domiciliario(db, 62, "602", "Carlos", activo=False)
    agregar_domiciliario(db, 63, "603", "Diana", tienda=8)
    return db


def _estado(db, pid):
    db.expire_all()
    return db.get(Pedido, pid)


def _code(e):
    return e.value.detail["code"]


# ================================================================ configuración (D-22)

def test_modalidades_habilitan_la_asignacion(tienda_admin):
    db = tienda_admin
    configurar_modalidades(db, T, ADMIN, ModalidadEntregaConfig(recogida_tienda=True, domicilio=True, pedido_minimo=0,
                                                               asignacion_domiciliario=True))
    assert db.get(Tienda, T).asignacion_domiciliario is True
    configurar_modalidades(db, T, ADMIN, ModalidadEntregaConfig(recogida_tienda=True, domicilio=False, pedido_minimo=0,
                                                               asignacion_domiciliario=True))
    db.expire_all()
    assert db.get(Tienda, T).asignacion_domiciliario is False  # sin domicilio no hay asignación


def test_bot_modalidades_pregunta_por_la_asignacion(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback(f"conf_modalidades_{T}"))
    process(_callback("mod_recogida_si"))
    process(_callback("mod_domicilio_si"))
    assert "¿Asignas un domiciliario" in api["log"][-1]["text"]
    process(_callback("mod_asignacion_si"))
    process(_texto("15000"))
    assert "Asignación de domiciliario: Sí" in api["log"][-1]["text"]
    tienda_admin.expire_all()
    assert tienda_admin.get(Tienda, T).asignacion_domiciliario is True


# ================================================================ HU-25 asignación

def test_ac_093_solo_domiciliarios_activos_de_la_tienda(con_asignacion):
    nombres = [d["nombre"] for d in ps.domiciliarios_disponibles(con_asignacion, T, ADMIN)]
    assert nombres == ["Andrés", "Beatriz"]                             # ni Carlos (inactivo) ni Diana (otra tienda)


def test_ac_051_asignar_no_cambia_el_estado(con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    info = ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    p = _estado(db, pid)
    assert (p.estado, p.domiciliario_id) == (LISTO, 60)
    assert db.query(HistorialEstado).filter_by(pedido_id=pid).count() == 1   # asignar no es un estado
    assert info["domiciliario_telegram_id"] == "600"
    # Reasignar mientras sigue Listo
    info = ps.asignar_domiciliario(db, T, ADMIN, pid, 61)
    assert _estado(db, pid).domiciliario_id == 61 and info["anterior_telegram_id"] == "600"


@pytest.mark.parametrize("domiciliario,code", [(62, "DOMICILIARIO_NO_DISPONIBLE"), (63, "DOMICILIARIO_NO_DISPONIBLE"),
                                               (ADMIN, "DOMICILIARIO_NO_DISPONIBLE")])
def test_ac_093_no_se_asigna_inactivo_ni_ajeno(con_asignacion, domiciliario, code):
    pid = crear_pedido(con_asignacion, estado=LISTO, modalidad=DOMICILIO)
    with pytest.raises(HTTPException) as e:
        ps.asignar_domiciliario(con_asignacion, T, ADMIN, pid, domiciliario)
    assert _code(e) == code and _estado(con_asignacion, pid).domiciliario_id is None


@pytest.mark.parametrize("estado,modalidad,code", [
    ("CONFIRMADO", DOMICILIO, "ESTADO_NO_PERMITE_ASIGNAR"),
    (DESPACHADO, DOMICILIO, "ESTADO_NO_PERMITE_ASIGNAR"),
    (LISTO, RECOGIDA, "NO_ES_DOMICILIO"),
])
def test_asignar_solo_en_listo_a_domicilio(con_asignacion, estado, modalidad, code):
    pid = crear_pedido(con_asignacion, estado=estado, modalidad=modalidad)
    with pytest.raises(HTTPException) as e:
        ps.asignar_domiciliario(con_asignacion, T, ADMIN, pid, 60)
    assert _code(e) == code


def test_asignar_requiere_asignacion_habilitada_y_permiso(tienda_cliente, agregar_empleado):
    db = tienda_cliente
    agregar_empleado(disponibilidad=True)                                # sin perm_pedidos
    agregar_domiciliario(db, 60, "600", "Andrés")
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    with pytest.raises(HTTPException) as e:
        ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    assert _code(e) == "ASIGNACION_DESHABILITADA"
    db.get(Tienda, T).asignacion_domiciliario = True
    db.commit()
    with pytest.raises(HTTPException) as e:
        ps.asignar_domiciliario(db, T, 2, pid, 60)
    assert e.value.status_code == 403


def test_con_asignacion_la_tienda_no_despacha(con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    with pytest.raises(HTTPException) as e:
        cambiar_estado(db, pid, DESPACHADO, TIENDA, ADMIN)
    assert _code(e) == "ASIGNACION_HABILITADA" and "asigna un domiciliario" in e.value.detail["message"]
    assert DESPACHADO not in ps.detalle_para_tienda(db, T, ADMIN, pid)["transiciones"]


def test_ac_052_sin_asignacion_la_tienda_marca_despachado_y_entregado(tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    assert DESPACHADO in ps.detalle_para_tienda(db, T, ADMIN, pid)["transiciones"]
    cambiar_estado(db, pid, DESPACHADO, TIENDA, ADMIN)
    cambiar_estado(db, pid, ENTREGADO, TIENDA, ADMIN)
    assert _estado(db, pid).estado == ENTREGADO


# ================================================================ HU-26 domiciliario

def test_ac_054_domiciliario_despacha_y_entrega_con_trazabilidad(con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    info = cambiar_estado(db, pid, DESPACHADO, DOMICILIARIO, 60)
    assert info["domiciliario"] == "Andrés"
    cambiar_estado(db, pid, ENTREGADO, DOMICILIARIO, 60)
    historial = db.query(HistorialEstado).filter_by(pedido_id=pid).order_by(HistorialEstado.id).all()
    assert [(h.estado_nuevo, h.usuario_id) for h in historial[1:]] == [(DESPACHADO, 60), (ENTREGADO, 60)]


def test_ac_094_aislamiento_del_domiciliario(con_asignacion):
    db = con_asignacion
    mio = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ajeno = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    sin_asignar = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, mio, 60)
    ps.asignar_domiciliario(db, T, ADMIN, ajeno, 61)
    assert [e["id"] for e in ps.entregas_de_domiciliario(db, "600")] == [mio]          # AC-053
    for pid in (ajeno, sin_asignar):
        with pytest.raises(HTTPException) as e:
            ps.detalle_entrega(db, "600", pid)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException):
            cambiar_estado(db, pid, DESPACHADO, DOMICILIARIO, 60)
    assert _estado(db, ajeno).estado == LISTO
    # Tras finalizar la entrega ya no ve el pedido ni los datos del cliente.
    cambiar_estado(db, mio, DESPACHADO, DOMICILIARIO, 60)
    cambiar_estado(db, mio, ENTREGADO, DOMICILIARIO, 60)
    assert ps.entregas_de_domiciliario(db, "600") == []
    with pytest.raises(HTTPException):
        ps.detalle_entrega(db, "600", mio)


def test_ac_053_lista_con_direccion_y_contacto(con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    e = ps.entregas_de_domiciliario(db, "600")[0]
    assert (e["direccion"], e["cliente"], e["telefono"]) == ("Calle 1", "Ana Pérez", "3001234567")
    d = ps.detalle_entrega(db, "600", pid)
    assert d["transiciones"] == [DESPACHADO]


def test_domiciliario_desactivado_pierde_acceso_y_la_tienda_cierra(con_asignacion):
    db = con_asignacion
    from app.services import personal_service
    listo = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    en_camino = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, listo, 60)
    ps.asignar_domiciliario(db, T, ADMIN, en_camino, 60)
    cambiar_estado(db, en_camino, DESPACHADO, DOMICILIARIO, 60)
    rol_id = db.query(RolTienda).filter_by(usuario_id=60).one().id
    info = personal_service.desactivar(db, T, ADMIN, rol_id)
    assert info["pedidos_liberados"] == 1 and _estado(db, listo).domiciliario_id is None
    assert ps.entregas_de_domiciliario(db, "600") == []
    with pytest.raises(HTTPException):
        cambiar_estado(db, en_camino, ENTREGADO, DOMICILIARIO, 60)
    cambiar_estado(db, en_camino, ENTREGADO, TIENDA, ADMIN)                 # la tienda cierra la entrega
    assert _estado(db, en_camino).estado == ENTREGADO
    assert _estado(db, en_camino).domiciliario_id == 60                      # historial conservado


def test_ac_055_novedad_se_registra(con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    with pytest.raises(HTTPException) as e:
        ps.reportar_novedad(db, "600", pid, "  ")
    assert _code(e) == "NOVEDAD_VACIA"
    info = ps.reportar_novedad(db, "600", pid, "El cliente no contesta")
    n = db.query(NovedadEntrega).one()
    assert (n.pedido_id, n.domiciliario_id, n.descripcion) == (pid, 60, "El cliente no contesta")
    assert info["destinatarios_tienda"] == ["123"]
    with pytest.raises(HTTPException):
        ps.reportar_novedad(db, "601", pid, "No es mío")


# ================================================================ bot

def _enviados(api, chat_id):
    return [m["text"] for m in api["log"] if str(m.get("chat_id")) == str(chat_id) and "text" in m]


def _botones(api):
    return [b.callback_data for f in api["edit"].await_args.kwargs["reply_markup"].inline_keyboard for b in f]


def test_bot_tienda_asigna_y_domiciliario_entrega(bot_env, con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    app, process, api = bot_env
    process(_callback(f"ped_ver_{T}_{pid}"))
    botones = _botones(api)
    assert botones[0] == f"ped_asig_{T}_{pid}" and f"ped_set_{T}_{pid}_DESPACHADO" not in botones
    process(_callback(f"ped_asig_{T}_{pid}"))
    assert _botones(api)[:2] == [f"ped_asigd_{T}_{pid}_60", f"ped_asigd_{T}_{pid}_61"]   # AC-093
    process(_callback(f"ped_asigd_{T}_{pid}_60"))
    assert "Sigue en estado Listo" in api["edit"].await_args.kwargs["text"]
    aviso = _enviados(api, 600)[-1]                                                        # AC-058
    assert f"Te asignaron el pedido #{pid}" in aviso and "Calle 1" in aviso and "3001234567" in aviso
    assert "Cobrar en efectivo" in aviso

    # El domiciliario ve su entrega y la gestiona.
    upd = _texto("/entregas", DOM_A)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": 9}]
    process(upd)
    assert [b.callback_data for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f][0] == f"ent_ver_{pid}"
    process(_callback(f"ent_ver_{pid}", DOM_A))
    assert _botones(api)[0] == f"ent_set_{pid}_DESPACHADO"
    process(_callback(f"ent_set_{pid}_DESPACHADO", DOM_A))
    assert any("ahora está: Despachado" in t for t in _enviados(api, 900))                 # cliente
    assert any("Andrés marcó el pedido" in t for t in _enviados(api, 123))                 # tienda
    process(_callback(f"ent_set_{pid}_ENTREGADO", DOM_A))
    assert _estado(db, pid).estado == ENTREGADO
    assert any("ahora está: Entregado" in t for t in _enviados(api, 900))
    process(_callback(f"ent_ver_{pid}", DOM_A))                                            # AC-094
    assert "no está asignado a ti" in api["edit"].await_args.kwargs["text"]


def test_bot_otro_domiciliario_no_ve_ni_gestiona(bot_env, con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    app, process, api = bot_env
    process(_callback(f"ent_ver_{pid}", DOM_B))
    assert "no está asignado a ti" in api["edit"].await_args.kwargs["text"]
    process(_callback(f"ent_set_{pid}_DESPACHADO", DOM_B))
    assert _estado(db, pid).estado == LISTO


def test_bot_novedad_notifica_a_la_tienda(bot_env, con_asignacion):
    db = con_asignacion
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    ps.asignar_domiciliario(db, T, ADMIN, pid, 60)
    app, process, api = bot_env
    process(_callback(f"ent_nov_{pid}", DOM_A))
    process(_texto("La dirección no existe", DOM_A))
    assert db.query(NovedadEntrega).count() == 1
    assert any("Novedad en la entrega" in t and "La dirección no existe" in t for t in _enviados(api, 123))


def test_bot_sin_asignacion_la_tienda_despacha(bot_env, tienda_cliente):
    db = tienda_cliente
    pid = crear_pedido(db, estado=LISTO, modalidad=DOMICILIO)
    app, process, api = bot_env
    process(_callback(f"ped_ver_{T}_{pid}"))
    assert f"ped_set_{T}_{pid}_DESPACHADO" in _botones(api) and f"ped_asig_{T}_{pid}" not in _botones(api)
    process(_callback(f"ped_set_{T}_{pid}_DESPACHADO"))
    process(_callback(f"ped_ver_{T}_{pid}"))
    assert f"ped_set_{T}_{pid}_ENTREGADO" in _botones(api)
    process(_callback(f"ped_set_{T}_{pid}_ENTREGADO"))
    assert _estado(db, pid).estado == ENTREGADO


def test_bot_start_muestra_mis_entregas_al_domiciliario(bot_env, con_asignacion):
    app, process, api = bot_env
    upd = _texto("/start", DOM_A)
    upd["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": 6}]
    process(upd)
    botones = [b.callback_data for f in api["log"][-1]["reply_markup"].inline_keyboard for b in f]
    assert botones[0] == "ent_lista"
