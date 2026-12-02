"""QR de la tienda para imprimir (HU-38, RF-038).

AC-115: PNG con el QR, el nombre de la tienda y "Escanéame para pedir".
AC-116: el QR apunta al deep link ``https://t.me/<bot>?start=tienda_<id>``; el bot responde con un
botón que abre la Mini App directamente en el catálogo de esa tienda.
"""
import io
import re
import unicodedata
from functools import lru_cache

import qrcode
from PIL import Image, ImageDraw, ImageFont

PREFIJO_TIENDA = "tienda_"
LEMA = "Escanéame para pedir"
ANCHO = 900
MARGEN = 60
_FUENTES = ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf")


def enlace_tienda(bot_username: str, tienda_id: int) -> str:
    return f"https://t.me/{bot_username}?start={PREFIJO_TIENDA}{tienda_id}"


def tienda_del_parametro(parametro: str | None) -> int | None:
    """'tienda_7' → 7; cualquier otra cosa → None."""
    m = re.fullmatch(rf"{PREFIJO_TIENDA}(\d{{1,9}})", (parametro or "").strip().lower())
    return int(m.group(1)) if m else None


@lru_cache(maxsize=8)
def _fuente(tamano: int) -> ImageFont.ImageFont:
    for nombre in _FUENTES:
        try:
            return ImageFont.truetype(nombre, tamano)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tamano)  # Pillow >= 10.1 (FreeType)
    except TypeError:
        return ImageFont.load_default()


def _lineas(draw: ImageDraw.ImageDraw, texto: str, fuente, ancho_max: int) -> list[str]:
    """Parte el nombre en líneas que quepan en el ancho (nombres largos)."""
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if draw.textlength(prueba, font=fuente) <= ancho_max or not actual:
            actual = prueba
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas[:3]


def png_tienda(nombre: str, enlace: str) -> bytes:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=20, border=2)
    qr.add_data(enlace)
    qr.make(fit=True)
    imagen_qr = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    lado = ANCHO - 2 * MARGEN
    imagen_qr = imagen_qr.resize((lado, lado), Image.NEAREST)

    titulo, lema, pie = _fuente(64), _fuente(48), _fuente(30)
    medida = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lineas = _lineas(medida, nombre.strip() or "Mi tienda", titulo, ANCHO - 2 * MARGEN)
    alto_titulo = 80 * len(lineas)
    alto = MARGEN + alto_titulo + 30 + lado + 40 + 60 + 50 + MARGEN
    lienzo = Image.new("RGB", (ANCHO, alto), "white")
    draw = ImageDraw.Draw(lienzo)

    y = MARGEN
    for linea in lineas:
        draw.text((ANCHO / 2, y), linea, font=titulo, fill="black", anchor="mt")
        y += 80
    y += 30
    lienzo.paste(imagen_qr, (MARGEN, y))
    y += lado + 40
    draw.text((ANCHO / 2, y), LEMA, font=lema, fill="black", anchor="mt")
    y += 60
    draw.text((ANCHO / 2, y), "Tenderito · pedidos por Telegram", font=pie, fill="#555555", anchor="mt")

    salida = io.BytesIO()
    lienzo.save(salida, format="PNG", dpi=(300, 300))
    return salida.getvalue()


def nombre_archivo(nombre: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c))
    base = re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-") or "tienda"
    return f"qr-{base}.png"
