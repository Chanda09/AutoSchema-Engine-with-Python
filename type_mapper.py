"""
type_mapper.py — Maps pandas dtypes to SQL column types per database engine.
"""

# pandas dtype string  →  SQL type per engine
_TYPE_MAP = {
    "postgresql": {
        "int64":          "BIGINT",
        "int32":          "INTEGER",
        "int16":          "SMALLINT",
        "int8":           "SMALLINT",
        "float64":        "DOUBLE PRECISION",
        "float32":        "REAL",
        "bool":           "BOOLEAN",
        "datetime64[ns]": "TIMESTAMP",
        "object":         "VARCHAR({length})",
        "default":        "TEXT",
    },
    "mysql": {
        "int64":          "BIGINT",
        "int32":          "INT",
        "int16":          "SMALLINT",
        "int8":           "TINYINT",
        "float64":        "DOUBLE",
        "float32":        "FLOAT",
        "bool":           "TINYINT(1)",
        "datetime64[ns]": "DATETIME",
        "object":         "VARCHAR({length})",
        "default":        "TEXT",
    },
    "mssql": {
        "int64":          "BIGINT",
        "int32":          "INT",
        "int16":          "SMALLINT",
        "int8":           "TINYINT",
        "float64":        "FLOAT",
        "float32":        "REAL",
        "bool":           "BIT",
        "datetime64[ns]": "DATETIME2",
        "object":         "NVARCHAR({length})",
        "default":        "NVARCHAR(MAX)",
    },
}

# Normalise dtype strings like "int64", "float64", "datetime64[ns, UTC]", etc.
def _normalise(dtype_str: str) -> str:
    dtype_str = str(dtype_str).lower()
    if dtype_str.startswith("datetime64"):
        return "datetime64[ns]"
    if dtype_str.startswith("int"):
        # pandas may report Int64 (nullable) — map to int64
        bits = "".join(filter(str.isdigit, dtype_str)) or "64"
        return f"int{bits}"
    if dtype_str.startswith("float"):
        bits = "".join(filter(str.isdigit, dtype_str)) or "64"
        return f"float{bits}"
    return dtype_str


def get_sql_type(pandas_dtype: str, db_type: str, varchar_length: int = 500) -> str:
    """Return the SQL type string for a given pandas dtype and target DB engine."""
    db_type = db_type.lower()
    if db_type not in _TYPE_MAP:
        raise ValueError(f"Unknown db_type: {db_type}")

    mapping = _TYPE_MAP[db_type]
    key = _normalise(pandas_dtype)
    sql_type = mapping.get(key, mapping["default"])
    return sql_type.replace("{length}", str(varchar_length))
