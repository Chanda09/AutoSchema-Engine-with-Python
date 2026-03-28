"""
sql_generator.py — Generates all DDL, DML, DQL, and TCL statements.

Supports: PostgreSQL, MySQL, SQL Server (mssql)
"""

from __future__ import annotations
from typing import List, Dict


# ─── Identifier quoting ───────────────────────────────────────────────────────

def quote(identifier: str, db_type: str) -> str:
    """Wrap an identifier in the correct quote style for the target DB."""
    if db_type == "postgresql":
        return f'"{identifier}"'
    elif db_type == "mysql":
        return f"`{identifier}`"
    elif db_type == "mssql":
        return f"[{identifier}]"
    raise ValueError(f"Unknown db_type: {db_type}")


def schema_prefix(schema: str | None, db_type: str) -> str:
    """Return 'schema.' prefix (empty string for MySQL where schema == database)."""
    if not schema or db_type == "mysql":
        return ""
    return f"{quote(schema, db_type)}."


def full_table(table_name: str, schema: str | None, db_type: str) -> str:
    return f"{schema_prefix(schema, db_type)}{quote(table_name, db_type)}"


# ─── DQL ─────────────────────────────────────────────────────────────────────

def generate_table_exists(table_name: str, db_type: str, schema: str | None = None) -> str:
    """Return SQL that yields 1 row when the table exists, else 0 rows."""
    if db_type == "postgresql":
        s = schema or "public"
        return (
            f"SELECT 1 FROM information_schema.tables "
            f"WHERE table_schema = '{s}' AND table_name = '{table_name}'"
        )
    elif db_type == "mysql":
        return (
            f"SELECT 1 FROM information_schema.tables "
            f"WHERE table_name = '{table_name}' "
            f"AND table_schema = DATABASE()"
        )
    elif db_type == "mssql":
        s = schema or "dbo"
        return (
            f"SELECT 1 FROM INFORMATION_SCHEMA.TABLES "
            f"WHERE TABLE_SCHEMA = '{s}' AND TABLE_NAME = '{table_name}'"
        )
    raise ValueError(f"Unknown db_type: {db_type}")


def generate_get_columns(table_name: str, db_type: str, schema: str | None = None) -> str:
    """Return SQL to fetch existing column names and types for the table."""
    if db_type == "postgresql":
        s = schema or "public"
        return (
            f"SELECT column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema = '{s}' AND table_name = '{table_name}'"
        )
    elif db_type == "mysql":
        return (
            f"SELECT column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema = DATABASE() AND table_name = '{table_name}'"
        )
    elif db_type == "mssql":
        s = schema or "dbo"
        return (
            f"SELECT column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema = '{s}' AND table_name = '{table_name}'"
        )
    raise ValueError(f"Unknown db_type: {db_type}")


# ─── DDL ─────────────────────────────────────────────────────────────────────

def generate_create_table(
    table_name: str,
    column_types: Dict[str, str],   # {col_name: sql_type}
    pk_columns:   List[str],
    db_type:      str,
    schema:       str | None = None,
) -> str:
    """Generate a CREATE TABLE IF NOT EXISTS statement."""
    q = lambda name: quote(name, db_type)
    ft = full_table(table_name, schema, db_type)

    col_defs = []
    for col, sql_type in column_types.items():
        if db_type == "mssql" and col in pk_columns:
            # SQL Server requires NOT NULL for PK columns
            col_defs.append(f"    {q(col)} {sql_type} NOT NULL")
        else:
            col_defs.append(f"    {q(col)} {sql_type}")

    # Primary key constraint
    pk_str = ", ".join(q(c) for c in pk_columns)
    col_defs.append(f"    CONSTRAINT pk_{table_name} PRIMARY KEY ({pk_str})")

    body = ",\n".join(col_defs)

    if db_type in ("postgresql", "mysql"):
        return f"CREATE TABLE IF NOT EXISTS {ft} (\n{body}\n);"
    elif db_type == "mssql":
        return (
            f"IF NOT EXISTS (\n"
            f"    SELECT 1 FROM INFORMATION_SCHEMA.TABLES\n"
            f"    WHERE TABLE_SCHEMA = '{schema or 'dbo'}'\n"
            f"    AND TABLE_NAME = '{table_name}'\n"
            f")\nCREATE TABLE {ft} (\n{body}\n);"
        )
    raise ValueError(f"Unknown db_type: {db_type}")


def generate_add_column(
    table_name: str,
    col_name:   str,
    sql_type:   str,
    db_type:    str,
    schema:     str | None = None,
) -> str:
    """Generate ALTER TABLE … ADD COLUMN statement."""
    ft = full_table(table_name, schema, db_type)
    q  = lambda name: quote(name, db_type)

    if db_type == "postgresql":
        return f"ALTER TABLE {ft} ADD COLUMN IF NOT EXISTS {q(col_name)} {sql_type};"
    elif db_type == "mysql":
        return f"ALTER TABLE {ft} ADD COLUMN {q(col_name)} {sql_type};"
    elif db_type == "mssql":
        return (
            f"IF NOT EXISTS (\n"
            f"    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS\n"
            f"    WHERE TABLE_NAME = '{table_name}'\n"
            f"    AND COLUMN_NAME = '{col_name}'\n"
            f")\nALTER TABLE {ft} ADD {q(col_name)} {sql_type};"
        )
    raise ValueError(f"Unknown db_type: {db_type}")


# ─── DML — INSERT ─────────────────────────────────────────────────────────────

def generate_insert(
    table_name: str,
    columns:    List[str],
    db_type:    str,
    schema:     str | None = None,
) -> str:
    """Generate a parameterised INSERT statement (SQLAlchemy :param style)."""
    ft  = full_table(table_name, schema, db_type)
    q   = lambda name: quote(name, db_type)
    col_list  = ", ".join(q(c) for c in columns)
    param_list = ", ".join(f":{c}" for c in columns)
    return f"INSERT INTO {ft} ({col_list}) VALUES ({param_list});"


# ─── DML — UPSERT ─────────────────────────────────────────────────────────────

def generate_upsert(
    table_name:     str,
    columns:        List[str],
    pk_columns:     List[str],
    db_type:        str,
    schema:         str | None = None,
) -> str:
    """
    Generate a parameterised UPSERT statement.

    PostgreSQL  → INSERT … ON CONFLICT DO UPDATE
    MySQL       → INSERT … ON DUPLICATE KEY UPDATE
    SQL Server  → MERGE … USING (SELECT …) AS source ON … WHEN MATCHED … WHEN NOT MATCHED …
    """
    ft  = full_table(table_name, schema, db_type)
    q   = lambda name: quote(name, db_type)
    non_pk = [c for c in columns if c not in pk_columns]
    col_list   = ", ".join(q(c) for c in columns)
    param_list = ", ".join(f":{c}" for c in columns)

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    if db_type == "postgresql":
        conflict_cols = ", ".join(q(c) for c in pk_columns)
        if non_pk:
            update_set = ", ".join(f"{q(c)} = EXCLUDED.{q(c)}" for c in non_pk)
            do_clause  = f"DO UPDATE SET {update_set}"
        else:
            do_clause = "DO NOTHING"
        return (
            f"INSERT INTO {ft} ({col_list})\n"
            f"VALUES ({param_list})\n"
            f"ON CONFLICT ({conflict_cols}) {do_clause};"
        )

    # ── MySQL ─────────────────────────────────────────────────────────────────
    elif db_type == "mysql":
        if non_pk:
            update_set = ", ".join(f"{q(c)} = VALUES({q(c)})" for c in non_pk)
            on_dup = f"ON DUPLICATE KEY UPDATE {update_set}"
        else:
            on_dup = "ON DUPLICATE KEY UPDATE id = id"  # no-op
        return (
            f"INSERT INTO {ft} ({col_list})\n"
            f"VALUES ({param_list})\n"
            f"{on_dup};"
        )

    # ── SQL Server (MERGE) ────────────────────────────────────────────────────
    elif db_type == "mssql":
        source_cols   = ", ".join(f":{c} AS {q(c)}" for c in columns)
        on_clause     = " AND ".join(
            f"target.{q(c)} = source.{q(c)}" for c in pk_columns
        )
        insert_cols   = ", ".join(q(c) for c in columns)
        insert_vals   = ", ".join(f"source.{q(c)}" for c in columns)

        if non_pk:
            update_set = ", ".join(f"target.{q(c)} = source.{q(c)}" for c in non_pk)
            when_matched = f"WHEN MATCHED THEN\n    UPDATE SET {update_set}"
        else:
            when_matched = ""

        merge = (
            f"MERGE {ft} AS target\n"
            f"USING (SELECT {source_cols}) AS source\n"
            f"ON ({on_clause})\n"
        )
        if when_matched:
            merge += f"{when_matched}\n"
        merge += (
            f"WHEN NOT MATCHED THEN\n"
            f"    INSERT ({insert_cols})\n"
            f"    VALUES ({insert_vals});"
        )
        return merge

    raise ValueError(f"Unknown db_type: {db_type}")


# ─── DML — DELETE (truncate) ─────────────────────────────────────────────────

def generate_truncate(table_name: str, db_type: str, schema: str | None = None) -> str:
    ft = full_table(table_name, schema, db_type)
    return f"TRUNCATE TABLE {ft};"


# ─── TCL ─────────────────────────────────────────────────────────────────────

BEGIN_TRANSACTION    = "BEGIN;"          # or handled by SQLAlchemy connection
COMMIT_TRANSACTION   = "COMMIT;"
ROLLBACK_TRANSACTION = "ROLLBACK;"
