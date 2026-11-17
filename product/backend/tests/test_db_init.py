from sqlalchemy import inspect
from app.db.session import engine, Base
import app.models

def test_tables_creation():
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    assert "usuarios" in tables
    assert "tiendas" in tables