from sqlalchemy import Column, Integer, String, ForeignKey, Time, Boolean, DateTime, func
from sqlalchemy.orm import relationship
from app.db.session import Base

class Usuario(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True, index=True)
    telegram_id = Column(String, unique=True, index=True)
    nombre = Column(String)

class Tienda(Base):
    __tablename__ = "tiendas"
    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, index=True)
    direccion = Column(String)
    telefono = Column(String)
    categoria = Column(String)

class Horario(Base):
    __tablename__ = "horarios"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"))
    dia_semana = Column(Integer)
    apertura = Column(Time)
    cierre = Column(Time)

class RolTienda(Base):
    __tablename__ = "roles_tienda"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"))
    tienda_id = Column(Integer, ForeignKey("tiendas.id"))
    rol = Column(String) # 'admin', 'empleado'

class Invitacion(Base):
    __tablename__ = "invitaciones"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"))
    codigo = Column(String, unique=True)

class EventoSeguridad(Base):
    __tablename__ = "eventos_seguridad"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"))
    tienda_id = Column(Integer, ForeignKey("tiendas.id"))
    accion = Column(String)
    resultado = Column(String)
    fecha = Column(DateTime, default=func.now())