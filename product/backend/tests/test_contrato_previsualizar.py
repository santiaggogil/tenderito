"""Contrato de POST /pedidos/previsualizar entre el backend y la Mini App (Resumen.tsx).

El ejemplo compartido vive en ``product/frontend/src/contrato/previsualizar.ejemplo.json`` y lo valida
también vitest (``validarPrevisualizacion``). Aquí se comprueba que la respuesta real del backend tenga
exactamente la misma forma (claves y tipos JSON). Para regenerar el ejemplo:
    ACTUALIZAR_CONTRATO=1 python -m pytest tests/test_contrato_previsualizar.py
"""
import json
import os
from datetime import date
from pathlib import Path

import pytest

from app.services.promociones_service import crear_promocion

EJEMPLO = Path(__file__).resolve().parents[2] / "frontend" / "src" / "contrato" / "previsualizar.ejemplo.json"
API = "/api/v1/tiendas/7"
DOMICILIO = dict(modalidad="DOMICILIO", zona_id=1, direccion="Calle 1 # 2-3", nombre="Ana", telefono="3001234567",
                 medio_pago="EFECTIVO")

# Claves que lee Resumen.tsx (interfaces Previsualizacion / Resumen / LineaResumen en api.ts).
CLAVES = {"resumen", "problemas", "cambios", "puede_confirmar", "carrito_expirado", "requiere_autorizacion",
          "texto_autorizacion", "version_autorizacion", "requiere_comprobante", "datos_cliente"}
CLAVES_RESUMEN = {"items", "subtotal", "descuento", "costo_domicilio", "total", "modalidad", "medio_pago", "zona"}
CLAVES_ITEM = {"producto_id", "nombre", "unidad", "cantidad", "precio_unitario", "descuento", "promocion", "subtotal", "problema"}


def _tipo(v):
    return "null" if v is None else {bool: "bool", int: "number", float: "number", str: "string",
                                    list: "array", dict: "object"}[type(v)]


def _forma(v):
    """Forma JSON: tipos y claves; en listas, la forma del primer elemento."""
    if isinstance(v, dict):
        return {k: _forma(x) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [_forma(v[0])] if v else []
    return _tipo(v)


def _compatible(real, ejemplo, ruta="$"):
    """``real`` cumple la forma de ``ejemplo``; un campo puede ser null en uno de los dos (zona, promoción…)."""
    if real == "null" or ejemplo == "null":
        return
    assert type(real) is type(ejemplo), f"{ruta}: {real} ≠ {ejemplo}"
    if isinstance(ejemplo, dict):
        assert set(real) == set(ejemplo), f"{ruta}: claves {sorted(set(real) ^ set(ejemplo))}"
        for k in ejemplo:
            _compatible(real[k], ejemplo[k], f"{ruta}.{k}")
    elif isinstance(ejemplo, list):
        if real and ejemplo:  # una lista vacía es compatible con cualquier forma de elemento
            _compatible(real[0], ejemplo[0], f"{ruta}[0]")
    else:
        assert real == ejemplo, f"{ruta}: {real} ≠ {ejemplo}"


@pytest.fixture
def con_promocion(tienda_cliente):
    crear_promocion(tienda_cliente, 7, 1, "PORCENTAJE", 10, date(2026, 11, 30), date(2026, 12, 31), producto_id=1)
    return tienda_cliente


def test_previsualizar_domicilio_con_zona_cumple_el_contrato(como, con_promocion):
    """El flujo del reporte: domicilio, zona, datos, efectivo → 'Ver resumen'."""
    c = como(900)
    c.post(f"{API}/carrito/items", json={"producto_id": 1, "cantidad": 5})
    c.post(f"{API}/carrito/items", json={"producto_id": 2, "cantidad": 2})
    r = c.post(f"{API}/pedidos/previsualizar", json=DOMICILIO)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    v = r.json()
    assert set(v) == CLAVES and set(v["resumen"]) == CLAVES_RESUMEN and set(v["resumen"]["items"][0]) == CLAVES_ITEM
    resumen = v["resumen"]
    assert resumen["zona"] == {"id": 1, "nombre": "Norte", "tarifa": 5000}
    assert all(isinstance(resumen[k], int) for k in ("subtotal", "descuento", "costo_domicilio", "total"))
    assert (resumen["subtotal"], resumen["descuento"], resumen["costo_domicilio"], resumen["total"]) == (23500, 2250, 5000, 26250)
    assert v["puede_confirmar"] is True and v["problemas"] == []

    if os.environ.get("ACTUALIZAR_CONTRATO"):
        EJEMPLO.parent.mkdir(parents=True, exist_ok=True)
        EJEMPLO.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    _compatible(_forma(v), _forma(json.loads(EJEMPLO.read_text(encoding="utf-8"))))


def test_previsualizar_recogida_sin_zona_ni_descuento(como, tienda_cliente):
    """Nulos y ceros: zona null, descuento 0, promoción null; la forma sigue siendo la del ejemplo."""
    c = como(900)
    c.post(f"{API}/carrito/items", json={"producto_id": 2, "cantidad": 2})
    v = c.post(f"{API}/pedidos/previsualizar", json={**DOMICILIO, "modalidad": "RECOGIDA", "zona_id": None}).json()
    assert v["resumen"]["zona"] is None and v["resumen"]["descuento"] == 0 and v["resumen"]["costo_domicilio"] == 0
    assert v["resumen"]["items"][0]["promocion"] is None
    _compatible(_forma(v), _forma(json.loads(EJEMPLO.read_text(encoding="utf-8"))))


def test_previsualizar_con_problemas_responde_200_con_la_misma_forma(como, tienda_cliente):
    """Un pedido que no se puede confirmar (mínimo de domicilio) no es un error HTTP: 200 con 'problemas'."""
    c = como(900)
    c.post(f"{API}/carrito/items", json={"producto_id": 2, "cantidad": 1})       # $500 < mínimo $20.000
    r = c.post(f"{API}/pedidos/previsualizar", json=DOMICILIO)
    assert r.status_code == 200
    v = r.json()
    assert v["puede_confirmar"] is False and v["problemas"][0]["code"] == "PEDIDO_MINIMO"
    assert set(v["problemas"][0]) == {"code", "message"}            # interfaz Aviso de api.ts
    _compatible(_forma(v), _forma(json.loads(EJEMPLO.read_text(encoding="utf-8"))))


def test_cuerpo_invalido_devuelve_message_legible(como, tienda_cliente):
    """Antes el 422 traía la lista cruda de Pydantic y la Mini App mostraba un mensaje genérico."""
    r = como(900).post(f"{API}/pedidos/previsualizar", json={**DOMICILIO, "zona_id": "centro"})
    assert r.status_code == 422
    cuerpo = r.json()
    assert cuerpo["code"] == "VALIDATION_ERROR" and cuerpo["message"].startswith("Datos inválidos: zona_id:")
    assert not cuerpo["message"].startswith("[") and cuerpo["errores"][0]["campo"] == "body.zona_id"


def test_diagnostico_del_cliente_queda_en_los_logs(client, db_session, caplog):
    import logging
    with caplog.at_level(logging.WARNING, logger="miniapp"):
        r = client.post("/api/v1/diagnostico/cliente", json={
            "tipo": "SIN_CONEXION", "metodo": "POST", "ruta": "/tiendas/7/pedidos/previsualizar",
            "estado": None, "detalle": "TypeError: Failed to fetch (intento 2/2)", "agente": "TelegramWebView"})
    assert r.status_code == 204
    assert any("SIN_CONEXION" in m and "previsualizar" in m and "Failed to fetch" in m for m in caplog.messages)
    assert client.post("/api/v1/diagnostico/cliente", json={"tipo": "X" * 100, "ruta": "/x"}).status_code == 422
