"""Gráfica del reporte del bot como PNG (HU-42, AC-135), dibujada con Pillow (ya es dependencia por el QR).

Arriba: barras de ventas por día del periodo (Entregados). Si el periodo tiene más de 31 días se agrupa
por semana para que las barras se lean. Abajo: productos más solicitados (barras horizontales).
AC-137: sin pedidos no se genera imagen (el bot envía solo el mensaje "No hay datos").
"""
import io
from datetime import date

from PIL import Image, ImageDraw

from app.services.qr_service import _fuente

VERDE = (46, 158, 91)
VERDE_SUAVE = (214, 238, 223)
GRIS = (120, 120, 128)
LINEA = (226, 228, 232)
TEXTO = (28, 28, 30)
ANCHO, MARGEN = 1000, 48
DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def pesos_cortos(valor: float) -> str:
    """$1.250.000 → $1,3M · $45.000 → $45k · $800 → $800."""
    if valor >= 1_000_000:
        return f"${valor / 1_000_000:.1f}M".replace(".0M", "M").replace(".", ",")
    if valor >= 1_000:
        return f"${round(valor / 1000)}k"
    return f"${int(valor)}"


def agrupar(por_dia: list[dict]) -> list[tuple[str, int]]:
    """(etiqueta, ventas): por día si son ≤ 31 días; si no, por semana."""
    if len(por_dia) <= 31:
        return [(f"{DIAS_CORTOS[date.fromisoformat(d['fecha']).weekday()]}\n{date.fromisoformat(d['fecha']):%d/%m}"
                 if len(por_dia) <= 7 else f"{date.fromisoformat(d['fecha']):%d}", d["ventas"]) for d in por_dia]
    grupos: list[tuple[str, int]] = []
    for i in range(0, len(por_dia), 7):
        semana = por_dia[i:i + 7]
        inicio = date.fromisoformat(semana[0]["fecha"])
        grupos.append((f"{inicio:%d/%m}", sum(d["ventas"] for d in semana)))
    return grupos


def png_reporte(tienda: str, etiqueta: str, por_dia: list[dict], mas_pedidos: list[dict]) -> bytes:
    barras = agrupar(por_dia)
    top = mas_pedidos[:5]
    alto_barras, alto_top = 410, 70 + 56 * max(len(top), 1)
    alto = MARGEN + 90 + alto_barras + 70 + alto_top + MARGEN
    img = Image.new("RGB", (ANCHO, alto), "white")
    d = ImageDraw.Draw(img)
    titulo, normal, chica = _fuente(40), _fuente(26), _fuente(20)

    d.text((MARGEN, MARGEN), f"Ventas de «{tienda}»", font=titulo, fill=TEXTO)
    total = sum(v for _, v in barras)
    d.text((MARGEN, MARGEN + 52), f"{etiqueta} · {pesos_cortos(total)} en pedidos entregados", font=normal, fill=GRIS)

    # --- barras verticales: ventas por día (o semana)
    x0, y0 = MARGEN + 20, MARGEN + 140
    ancho_util, alto_util = ANCHO - 2 * MARGEN - 20, alto_barras - 70
    base = y0 + alto_util
    d.line((x0, base, x0 + ancho_util, base), fill=LINEA, width=2)
    maximo = max((v for _, v in barras), default=0) or 1
    paso = ancho_util / max(len(barras), 1)
    ancho_barra = max(4, min(64, paso * 0.62))
    for i, (etq, valor) in enumerate(barras):
        cx = x0 + paso * i + paso / 2
        h = 0 if valor == 0 else max(4, alto_util * valor / maximo)
        d.rounded_rectangle((cx - ancho_barra / 2, base - h, cx + ancho_barra / 2, base), radius=min(8, ancho_barra / 3),
                            fill=VERDE if valor else LINEA)
        if valor and len(barras) <= 14:
            d.text((cx, base - h - 8), pesos_cortos(valor), font=chica, fill=TEXTO, anchor="mb")
        if len(barras) <= 14 or i % max(1, len(barras) // 10) == 0:
            d.multiline_text((cx, base + 10), etq, font=chica, fill=GRIS, anchor="ma", align="center")

    # --- productos más solicitados
    y = MARGEN + 90 + alto_barras + 40
    d.text((MARGEN, y), "Productos más solicitados", font=normal, fill=TEXTO)
    y += 50
    if not top:
        d.text((MARGEN, y), "Sin productos en pedidos válidos del periodo.", font=chica, fill=GRIS)
    maximo_u = max((m["unidades"] for m in top), default=1) or 1
    ancho_nombre, ancho_barras = 360, ANCHO - 2 * MARGEN - 360 - 90
    for m in top:
        nombre = m["producto"] if len(m["producto"]) <= 28 else m["producto"][:27] + "…"
        d.text((MARGEN, y + 6), nombre, font=chica, fill=TEXTO)
        largo = max(6, ancho_barras * m["unidades"] / maximo_u)
        d.rounded_rectangle((MARGEN + ancho_nombre, y, MARGEN + ancho_nombre + ancho_barras, y + 34), radius=10, fill=VERDE_SUAVE)
        d.rounded_rectangle((MARGEN + ancho_nombre, y, MARGEN + ancho_nombre + largo, y + 34), radius=10, fill=VERDE)
        d.text((MARGEN + ancho_nombre + ancho_barras + 12, y + 6), f"{m['unidades']} u.", font=chica, fill=TEXTO)
        y += 56

    salida = io.BytesIO()
    img.save(salida, format="PNG")
    return salida.getvalue()

