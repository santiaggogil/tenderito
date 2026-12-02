"""Datos de demostración: una tienda lista para vender (se carga una sola vez).

- Tienda con horario amplio (todos los días 00:00-23:59), recogida y domicilio, pedido mínimo,
  3 zonas, 4 categorías, 10 productos (con existencias y simplificados) y una promoción vigente.
- Idempotente: si la tienda demo ya existe responde 409 y no duplica nada.
- No fija ids: en PostgreSQL las secuencias siguen funcionando.
- Las fotos son marcadores ``demo:...`` (no son file_id de Telegram): la Mini App muestra un ícono
  y el administrador puede cambiarlas desde el bot (Productos > producto > 📷 Foto).
"""
from datetime import time, timedelta

from sqlalchemy.orm import Session

from app.models.catalogo import Producto
from app.models.promocion import PORCENTAJE, Promocion
from app.models.tienda import Categoria, Horario, RolTienda, Tienda, Usuario, ZonaEnvio
from app.services import horario_service
from app.services.catalogo_service import error

NOMBRE_DEMO = "Tienda Demo Mi Tienda Express"
DIRECCION_DEMO = "Calle 10 # 20-30, Barrio Centro"
PREFIJO_FOTO_DEMO = "demo:"
ADMIN_SISTEMA = "demo-admin"

CATEGORIAS = ["Granos y despensa", "Lácteos", "Bebidas", "Aseo"]
# (categoría, nombre, unidad, precio, existencias o None = simplificado, umbral)
PRODUCTOS = [
    ("Granos y despensa", "Arroz", "kg", 4500, 40, 5),
    ("Granos y despensa", "Frijol cargamanto", "lb", 6200, 25, 5),
    ("Granos y despensa", "Aceite de girasol", "litro", 12900, 15, 3),
    ("Lácteos", "Leche entera", "litro", 4200, 30, 6),
    ("Lácteos", "Queso campesino", "bloque 500 g", 11500, 10, 2),
    ("Lácteos", "Yogur de fresa", "unidad", 2800, None, None),
    ("Bebidas", "Gaseosa cola", "1,5 litros", 6500, 24, 4),
    ("Bebidas", "Agua sin gas", "600 ml", 2000, None, None),
    ("Aseo", "Jabón de loza", "unidad", 3900, 20, 3),
    ("Aseo", "Papel higiénico", "paquete x4", 8900, None, None),
]
ZONAS = [("Centro", 3000), ("Norte", 5000), ("Sur", 6000)]


def cargar_demo(db: Session, admin_telegram_id: str | None = None) -> dict:
    if db.query(Tienda).filter(Tienda.nombre == NOMBRE_DEMO, Tienda.direccion == DIRECCION_DEMO).first():
        raise error(409, "DEMO_YA_CARGADA", "Los datos de demostración ya se cargaron")

    telegram_id = str(admin_telegram_id).strip() if admin_telegram_id else ADMIN_SISTEMA
    admin = db.query(Usuario).filter(Usuario.telegram_id == telegram_id).first()
    if admin is None:
        admin = Usuario(telegram_id=telegram_id, nombre="Administrador demo")
        db.add(admin)
        db.flush()

    tienda = Tienda(nombre=NOMBRE_DEMO, direccion=DIRECCION_DEMO, telefono="6015550000", categoria="Minimercado",
                    recogida_tienda=True, domicilio=True, pedido_minimo=15000, asignacion_domiciliario=False)
    db.add(tienda)
    db.flush()
    db.add(RolTienda(usuario_id=admin.id, tienda_id=tienda.id, rol="admin", activo=True))
    db.add_all([Horario(tienda_id=tienda.id, dia_semana=d, apertura=time(0, 0), cierre=time(23, 59)) for d in range(7)])
    db.add_all([ZonaEnvio(tienda_id=tienda.id, nombre=n, tarifa=t) for n, t in ZONAS])

    categorias = {}
    for orden, nombre in enumerate(CATEGORIAS, start=1):
        categorias[nombre] = Categoria(tienda_id=tienda.id, nombre=nombre, orden=orden)
        db.add(categorias[nombre])
    db.flush()

    for i, (cat, nombre, unidad, precio, existencias, umbral) in enumerate(PRODUCTOS, start=1):
        simple = existencias is None
        db.add(Producto(
            tienda_id=tienda.id, categoria_id=categorias[cat].id, nombre=nombre, unidad=unidad, precio=precio,
            descripcion=f"{nombre} ({unidad}) — producto de demostración.", foto_file_id=f"{PREFIJO_FOTO_DEMO}{i}",
            modo_inventario="SIMPLE" if simple else "EXISTENCIAS", existencias=existencias, umbral_bajo=umbral,
            disponible=True, activo=True,
        ))

    hoy = horario_service.ahora_local().date()
    db.add(Promocion(tienda_id=tienda.id, tipo=PORCENTAJE, valor=10, categoria_id=categorias["Lácteos"].id,
                     inicio=hoy, fin=hoy + timedelta(days=30), activa=True, creada_por=admin.id))
    db.commit()
    return {
        "tienda_id": tienda.id, "tienda": tienda.nombre, "administrador_telegram_id": telegram_id,
        "categorias": len(CATEGORIAS), "productos": len(PRODUCTOS), "zonas": len(ZONAS),
        "promocion": f"-10% en Lácteos hasta el {hoy + timedelta(days=30):%d/%m/%Y}",
    }
