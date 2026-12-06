import os
from . import config  # Load local settings before constructing the engine.
from sqlalchemy.engine import URL
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
DATABASE_URL=os.getenv('DATABASE_URL') or URL.create('postgresql+psycopg',
    username=os.getenv('POSTGRES_USER', 'episteme'), password=os.getenv('POSTGRES_PASSWORD', 'episteme'),
    host=os.getenv('POSTGRES_HOST', '127.0.0.1'), port=int(os.getenv('POSTGRES_PORT', '5432')),
    database=os.getenv('POSTGRES_DB', 'episteme')).render_as_string(hide_password=False)
engine=create_engine(DATABASE_URL,pool_pre_ping=True)
SessionLocal=sessionmaker(bind=engine,expire_on_commit=False)
class Base(DeclarativeBase): pass
def get_db():
    db=SessionLocal()
    try: yield db
    finally: db.close()
