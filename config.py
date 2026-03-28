"""
config.py — Central configuration for the Excel/CSV → SQL engine.
All database, watch, table, and operation settings live here.
Override any value by setting the corresponding environment variable (python-dotenv supported).
"""

import os
from dotenv import load_dotenv

load_dotenv()  # load from .env if present

# ─── Database Configuration ───────────────────────────────────────────────────
#
# ── To switch databases, either:
#    (A) Edit the defaults below directly, OR
#    (B) Copy .env.example → .env and set the env vars there (no code change needed).
#
# ┌─────────────────────────────────────────────────────────────────────────────┐
# │  PROFILE — SQL Server (current)                                             │
# │    db_type  = mssql                                                         │
# │    host     = localhost\SQLEXPRESS   (named instance; omit port)            │
# │    schema   = dbo                                                           │
# │    trusted_connection = true         (Windows Auth — no user/pass needed)   │
# ├─────────────────────────────────────────────────────────────────────────────┤
# │  PROFILE — PostgreSQL                                                       │
# │    db_type  = postgresql                                                    │
# │    host     = localhost                                                     │
# │    port     = 5432                                                          │
# │    schema   = public                                                        │
# │    username = postgres  /  password = <your_password>                       │
# ├─────────────────────────────────────────────────────────────────────────────┤
# │  PROFILE — MySQL / MariaDB                                                  │
# │    db_type  = mysql                                                         │
# │    host     = localhost                                                     │
# │    port     = 3306                                                          │
# │    schema   = (leave blank — MySQL uses the database name as schema)        │
# │    username = root  /  password = <your_password>                           │
# └─────────────────────────────────────────────────────────────────────────────┘

DATABASE_CONFIG = {
    # ── Core (required for all engines) ──────────────────────────────────────
    "db_type":  os.getenv("DB_TYPE",  "mssql"),          # postgresql | mysql | mssql
    "host":     os.getenv("DB_HOST",  r"localhost\SQLEXPRESS"),
    "port":     os.getenv("DB_PORT",  None),              # None = use engine default
    "database": os.getenv("DB_NAME",  "sql engine"),
    "username": os.getenv("DB_USER",  ""),
    "password": os.getenv("DB_PASSWORD", ""),

    # ── Schema ───────────────────────────────────────────────────────────────
    # PostgreSQL default: "public"  |  SQL Server default: "dbo"  |  MySQL: leave ""
    "schema":   os.getenv("DB_SCHEMA", "dbo"),

    # ── SQL Server only ───────────────────────────────────────────────────────
    # Windows Auth (trusted_connection = true) requires no username / password.
    # Set to false and supply DB_USER / DB_PASSWORD to use SQL Server Auth instead.
    "trusted_connection": os.getenv("DB_TRUSTED_CONNECTION", "true").lower() == "true",
    # Check installed drivers: run  python -c "import pyodbc; print(pyodbc.drivers())"
    "mssql_driver": os.getenv("MSSQL_DRIVER", "ODBC Driver 17 for SQL Server"),

    # ── Pool / timeout ────────────────────────────────────────────────────────
    "connection_pool_size": int(os.getenv("DB_POOL_SIZE", "5")),
    "connection_timeout":   int(os.getenv("DB_TIMEOUT",   "30")),
}

# ─── File Watch Configuration ─────────────────────────────────────────────────
WATCH_CONFIG = {
    "watch_directory": os.getenv(
        "WATCH_DIR",
        r"C:\Users\aviru\OneDrive\Desktop\excel files"
    ),

    # File extensions to process
    "supported_extensions": [".xlsx", ".xls", ".csv"],

    # Watch sub-folders too?
    "recursive": False,

    # Process files already present in the folder when the app starts
    "process_existing_on_start": os.getenv("PROCESS_EXISTING", "false").lower() == "true",

    # Excel sheet selection:
    #   None  → auto: multiple sheets → one table per sheet (<file>_<sheet>);
    #                  single sheet   → one table named after the file
    #   "all" → always one table per sheet, even for single-sheet workbooks
    #   str   → exact sheet name (single sheet only)
    #   int   → sheet index, 0-based (single sheet only)
    "excel_sheet": None,

    # Seconds to wait after an event fires before processing
    # (guards against partial writes / burst events)
    "debounce_seconds": 2,
}

# ─── Table Configuration ──────────────────────────────────────────────────────
TABLE_CONFIG = {
    # Explicit primary key columns per table.
    # Key = sanitised table name, value = list of PK column names (sanitised).
    # If a table is not listed here, the FIRST column is used as PK.
    "primary_keys": {
        # "sales_data": ["order_id"],
        # "employees":  ["emp_id", "dept_id"],   # composite PK example
    },

    # Automatically add / maintain a last-update column
    "add_timestamp_column":  True,
    "timestamp_column_name": "last_updated_timestamp",

    # VARCHAR / NVARCHAR length for text columns
    "varchar_max_length": 500,

    # Prefix table names with schema (not applicable for MySQL)
    "use_schema_prefix": True,
}

# ─── Operation Configuration ──────────────────────────────────────────────────
OPERATION_CONFIG = {
    # What to do when a brand-new file appears
    "on_new_file": "create_and_insert",   # currently the only option

    # What to do when an existing file is modified
    # "upsert"            → insert-or-update per PK (recommended)
    # "truncate_reload"   → delete all rows then re-insert
    "on_file_update": "upsert",

    # Rows per batch for large files
    "batch_size": 1000,

    # Write every generated SQL statement to the log
    "log_generated_sql": True,

    # Log directory (relative to this file's directory)
    "log_directory": "logs",
}


# ─── Derived helper ───────────────────────────────────────────────────────────
def get_connection_url(cfg: dict | None = None) -> str:
    """Build a SQLAlchemy connection URL from DATABASE_CONFIG (or *cfg* override)."""
    c = cfg or DATABASE_CONFIG
    db_type  = c["db_type"]
    host     = c["host"]
    port     = c.get("port")       # may be None for named SQL Server instances
    database = c["database"]

    if db_type == "postgresql":
        user, pw = c["username"], c["password"]
        return f"postgresql+psycopg2://{user}:{pw}@{host}:{port}/{database}"

    elif db_type == "mysql":
        user, pw = c["username"], c["password"]
        return f"mysql+mysqlconnector://{user}:{pw}@{host}:{port}/{database}"

    elif db_type == "mssql":
        # Named instances use SQL Server Browser for port resolution — omit port.
        # pyodbc connection string is passed via the 'odbc_connect' query param so
        # special characters (backslash, spaces) are handled correctly.
        trusted = c.get("trusted_connection", True)

        driver = c.get("mssql_driver", "ODBC Driver 17 for SQL Server")
        # TrustServerCertificate=yes — required for ODBC Driver 17/18 against
        # SQL Server 2019/2022 which enforces encryption by default.
        if trusted:
            odbc = (
                f"DRIVER={{{driver}}};"
                f"SERVER={host};"
                f"DATABASE={database};"
                f"Trusted_Connection=yes;"
                f"TrustServerCertificate=yes;"
            )
        else:
            user, pw = c["username"], c["password"]
            odbc = (
                f"DRIVER={{{driver}}};"
                f"SERVER={host};"
                f"DATABASE={database};"
                f"UID={user};PWD={pw};"
                f"TrustServerCertificate=yes;"
            )

        import urllib.parse
        return f"mssql+pyodbc:///?odbc_connect={urllib.parse.quote_plus(odbc)}"

    raise ValueError(f"Unsupported db_type: '{db_type}'. Use postgresql | mysql | mssql")
