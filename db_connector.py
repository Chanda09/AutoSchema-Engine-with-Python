"""
db_connector.py — Database connection management and query execution.

Uses SQLAlchemy as the single connectivity layer so the rest of the
codebase stays engine-agnostic.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import create_engine, text, Engine
from sqlalchemy.exc import SQLAlchemyError

from config import get_connection_url, DATABASE_CONFIG, OPERATION_CONFIG

logger = logging.getLogger(__name__)


# ─── Engine factory ───────────────────────────────────────────────────────────

_engine: Optional[Engine] = None


def get_engine(db_config: dict | None = None) -> Engine:
    """Return (and cache) the SQLAlchemy Engine for the configured database."""
    global _engine
    if _engine is None:
        cfg = db_config or DATABASE_CONFIG
        url  = get_connection_url(cfg)
        _engine = create_engine(
            url,
            pool_size=cfg.get("connection_pool_size", 5),
            connect_args={"connect_timeout": cfg.get("connection_timeout", 30)}
            if cfg["db_type"] in ("postgresql", "mysql")
            else {},
        )
        logger.info("Database engine created: %s @ %s:%s/%s",
                    cfg["db_type"], cfg["host"], cfg["port"], cfg["database"])
    return _engine


def reset_engine() -> None:
    """
    Dispose the cached engine and clear it so the next call to get_engine()
    builds a fresh connection from the current DATABASE_CONFIG.

    Call this after changing DATABASE_CONFIG at runtime to switch databases.
    """
    global _engine
    if _engine is not None:
        _engine.dispose()
        logger.info("Database engine disposed and reset.")
    _engine = None


def test_connection(engine: Engine | None = None) -> bool:
    """Return True if the database is reachable."""
    eng = engine or get_engine()
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("Database connection OK.")
        return True
    except SQLAlchemyError as exc:
        logger.error("Database connection failed: %s", exc)
        return False


# ─── Query helpers ────────────────────────────────────────────────────────────

def execute_ddl(sql: str, engine: Engine | None = None) -> None:
    """Execute a DDL statement (CREATE TABLE, ALTER TABLE, etc.)."""
    eng = engine or get_engine()
    if OPERATION_CONFIG.get("log_generated_sql"):
        logger.debug("[DDL]\n%s", sql)
    with eng.connect() as conn:
        conn.execute(text(sql))
        conn.commit()


def execute_query(sql: str, engine: Engine | None = None) -> List[Dict[str, Any]]:
    """Execute a DQL statement and return rows as a list of dicts."""
    eng = engine or get_engine()
    if OPERATION_CONFIG.get("log_generated_sql"):
        logger.debug("[DQL]\n%s", sql)
    with eng.connect() as conn:
        result = conn.execute(text(sql))
        return [dict(row._mapping) for row in result]


def table_exists(
    table_name: str,
    db_type:    str,
    schema:     str | None = None,
    engine:     Engine | None = None,
) -> bool:
    """Return True when the table already exists in the database."""
    from sql_generator import generate_table_exists
    sql = generate_table_exists(table_name, db_type, schema)
    rows = execute_query(sql, engine)
    return len(rows) > 0


def get_existing_columns(
    table_name: str,
    db_type:    str,
    schema:     str | None = None,
    engine:     Engine | None = None,
) -> Dict[str, str]:
    """Return {column_name: data_type} for an existing table."""
    from sql_generator import generate_get_columns
    sql  = generate_get_columns(table_name, db_type, schema)
    rows = execute_query(sql, engine)
    return {r["column_name"]: r["data_type"] for r in rows}


# ─── DML execution ───────────────────────────────────────────────────────────

def execute_dml_batch(
    sql:    str,
    data:   List[Dict[str, Any]],
    engine: Engine | None = None,
) -> int:
    """
    Execute a parameterised DML statement (INSERT / UPSERT) for every row
    in *data*.  Returns the number of rows processed.
    """
    if not data:
        return 0

    eng = engine or get_engine()
    if OPERATION_CONFIG.get("log_generated_sql"):
        logger.debug("[DML]\n%s\n  (batching %d rows)", sql, len(data))

    batch_size = OPERATION_CONFIG.get("batch_size", 1000)
    total = 0

    with eng.connect() as conn:
        for i in range(0, len(data), batch_size):
            batch = data[i : i + batch_size]
            conn.execute(text(sql), batch)
            total += len(batch)
        conn.commit()

    return total


def execute_truncate(sql: str, engine: Engine | None = None) -> None:
    eng = engine or get_engine()
    if OPERATION_CONFIG.get("log_generated_sql"):
        logger.debug("[TCL/DML] %s", sql)
    with eng.connect() as conn:
        conn.execute(text(sql))
        conn.commit()


# ─── Schema evolution ─────────────────────────────────────────────────────────

def sync_schema(
    table_name:  str,
    new_col_types: Dict[str, str],   # {col: sql_type}
    db_type:     str,
    schema:      str | None = None,
    engine:      Engine | None = None,
) -> List[str]:
    """
    Compare *new_col_types* against the live table schema and ALTER TABLE to
    add any missing columns.  Returns a list of ALTER statements executed.
    """
    from sql_generator import generate_add_column

    existing = get_existing_columns(table_name, db_type, schema, engine)
    existing_lower = {k.lower() for k in existing}

    executed = []
    for col, sql_type in new_col_types.items():
        if col.lower() not in existing_lower:
            alter = generate_add_column(table_name, col, sql_type, db_type, schema)
            logger.info("Adding new column '%s' to '%s'.", col, table_name)
            execute_ddl(alter, engine)
            executed.append(alter)

    return executed


# ─── DataFrame → rows dict list ───────────────────────────────────────────────

def df_to_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Convert a DataFrame to a list of plain dicts, handling NaT / NaN → None."""
    records = []
    for row in df.itertuples(index=False):
        record: Dict[str, Any] = {}
        for col, val in zip(df.columns, row):
            if pd.isna(val) if not isinstance(val, str) else False:
                record[col] = None
            else:
                record[col] = val
        records.append(record)
    return records
