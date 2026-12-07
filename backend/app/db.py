"""Database URL selection and connection pool setup for local and serverless APIs."""

import os

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config  # Load local settings before resolving the URL.


def _database_url() -> str | None:
    configured = os.getenv("DATABASE_URL", "").strip()
    if configured:
        # Render, Neon, and Supabase commonly provide one of these URL schemes.
        # This project installs psycopg v3, so select its SQLAlchemy dialect
        # explicitly instead of SQLAlchemy's psycopg2 default.
        if configured.startswith("postgres://"):
            return "postgresql+psycopg://" + configured[len("postgres://") :]
        if configured.startswith("postgresql://"):
            return "postgresql+psycopg://" + configured[len("postgresql://") :]
        return configured

    # Never make a hosted function silently try its own localhost. On Vercel
    # that would turn a missing secret into an opaque connection-refused error.
    if os.getenv("VERCEL") == "1":
        return None

    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "episteme"),
        password=os.getenv("POSTGRES_PASSWORD", "episteme"),
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.getenv("POSTGRES_DB", "episteme"),
    ).render_as_string(hide_password=False)


DATABASE_URL = _database_url()
engine = None
SessionLocal = None

if DATABASE_URL:
    engine_options = {"pool_pre_ping": True}
    if os.getenv("VERCEL") == "1":
        # A small per-instance pool prevents each warm function instance from
        # multiplying SQLAlchemy's default five connections plus overflow.
        engine_options.update(
            pool_size=max(1, int(os.getenv("DATABASE_POOL_SIZE", "1"))),
            max_overflow=max(0, int(os.getenv("DATABASE_MAX_OVERFLOW", "0"))),
            pool_timeout=max(1, int(os.getenv("DATABASE_POOL_TIMEOUT", "10"))),
            pool_recycle=max(60, int(os.getenv("DATABASE_POOL_RECYCLE", "300"))),
        )
    engine = create_engine(DATABASE_URL, **engine_options)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    if SessionLocal is None:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable. Configure DATABASE_URL on the API service.",
        )
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
