from sqlalchemy import Column, Date, Integer, String, ForeignKey, Time, Boolean, DateTime, func, UniqueConstraint, Float, CheckConstraint
from app.db.session import Base

# Roles por tienda (D-03: un usuario puede tener roles en varias tiendas).
ADMIN = "admin"
EMPLEADO = "empleado"
DOMICILIARIO = "domiciliario"

class Usuario(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True, index=True)
    telegram_id = Column(String, unique=True, index=True, nullable=False)
    nombre = Column(String, nullable=False)
    # Contexto activo en el bot (HU-33): rol y tienda elegidos con "Cambiar de rol"; null = el predeterminado.
    rol_activo = Column(String, nullable=True)
    tienda_activa_id = Column(Integer, nullable=True)

class Tienda(Base):
    __tablename__ = "tiendas"
    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, index=True, nullable=False)
    direccion = Column(String, nullable=False)
    telefono = Column(String, nullable=False)
    categoria = Column(String, nullable=False)
    recogida_tienda = Column(Boolean, default=False, nullable=False)
    domicilio = Column(Boolean, default=False, nullable=False)
    pedido_minimo = Column(Float, default=0.0, nullable=False)
    # D-22: si está habilitada, la tienda asigna domiciliario y él marca Despachado/Entregado.
    asignacion_domiciliario = Column(Boolean, default=False, nullable=False)
    # HU-40 / BR-033: cierre temporal con motivo y fecha opcional de reapertura (ese día vuelve a abrir).
    cierre_temporal = Column(Boolean, default=False, nullable=False)
    cierre_motivo = Column(String, nullable=True)
    cierre_hasta = Column(Date, nullable=True)
    __table_args__ = (UniqueConstraint('nombre', 'direccion', name='_nombre_direccion_uc'),)

class Horario(Base):
    __tablename__ = "horarios"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    dia_semana = Column(Integer, nullable=False)
    apertura = Column(Time, nullable=False)
    cierre = Column(Time, nullable=False)

class Categoria(Base):
    __tablename__ = "categorias"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    nombre = Column(String, nullable=False)
    orden = Column(Integer, default=0, nullable=False)
    __table_args__ = (
        UniqueConstraint('tienda_id', 'nombre', name='_categoria_tienda_nombre_uc'),
    )

class ZonaEnvio(Base):
    __tablename__ = "zonas_envio"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    nombre = Column(String, nullable=False)
    tarifa = Column(Float, nullable=False)
    __table_args__ = (
        UniqueConstraint('tienda_id', 'nombre', name='_zona_tienda_nombre_uc'),
        CheckConstraint('tarifa >= 0', name='_zona_tarifa_no_negativa'),
    )

class RolTienda(Base):
    __tablename__ = "roles_tienda"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    rol = Column(String, nullable=False)
    perm_disponibilidad = Column(Boolean, default=False, nullable=False)
    perm_pedidos = Column(Boolean, default=False, nullable=False)
    perm_catalogo = Column(Boolean, default=False, nullable=False)
    activo = Column(Boolean, default=True, nullable=False)
    __table_args__ = (UniqueConstraint('usuario_id', 'tienda_id', 'rol', name='_usuario_tienda_rol_uc'),)

class Invitacion(Base):
    """Invitación de un solo uso que vence a las 24 h (D-02); fija rol y permisos al generarla."""
    __tablename__ = "invitaciones"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    codigo = Column(String, unique=True, nullable=False)
    rol = Column(String, nullable=True)
    perm_disponibilidad = Column(Boolean, default=False, nullable=True)
    perm_pedidos = Column(Boolean, default=False, nullable=True)
    perm_catalogo = Column(Boolean, default=False, nullable=True)
    creada_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    creada_en = Column(DateTime, nullable=True)
    expira_en = Column(DateTime, nullable=True)
    usada_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    usada_en = Column(DateTime, nullable=True)

class EventoSeguridad(Base):
    __tablename__ = "eventos_seguridad"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    accion = Column(String, nullable=False)
    resultado = Column(String, nullable=False)
    fecha = Column(DateTime, default=func.now(), nullable=False)
