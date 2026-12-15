"""Accès à PostgreSQL (psycopg 3)."""
from __future__ import annotations

import logging
import time
from importlib import resources

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import reglages

log = logging.getLogger(__name__)
_pool: ConnectionPool | None = None


def connecter(**kw) -> psycopg.Connection:
    return psycopg.connect(reglages().database_url, row_factory=dict_row, **kw)


def attendre_base(essais: int = 60) -> None:
    for i in range(essais):
        try:
            with connecter() as c:
                c.execute("SELECT 1")
            return
        except psycopg.OperationalError:
            if i == essais - 1:
                raise
            time.sleep(1)


def appliquer_schema() -> None:
    sql = resources.files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")
    with connecter() as c:
        # un seul processus à la fois applique le schéma
        c.execute("SELECT pg_advisory_lock(424242)")
        try:
            c.execute(sql)
            c.commit()
        finally:
            c.execute("SELECT pg_advisory_unlock(424242)")


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(reglages().database_url, min_size=1, max_size=10,
                               kwargs={"row_factory": dict_row}, open=True)
    return _pool


def fermer() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
