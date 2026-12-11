"""PostgreSQL 연결."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def dsn() -> str:
    return (f"host={os.getenv('POSTGRES_HOST', 'localhost')} port={os.getenv('POSTGRES_PORT', '5432')} "
            f"dbname={os.getenv('POSTGRES_DB', 'manufacturing')} user={os.getenv('POSTGRES_USER', 'ontology')} "
            f"password={os.getenv('POSTGRES_PASSWORD', '')}")


def connect(**kw) -> psycopg.Connection:
    return psycopg.connect(dsn(), **kw)
