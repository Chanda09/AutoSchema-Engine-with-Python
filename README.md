# Excel / CSV → SQL Table Generator Engine

> Drop a file. Get a table. That's it.

A Python-based automation engine that watches a folder for Excel and CSV files and **automatically creates, populates, and keeps SQL database tables in sync** — with zero manual SQL writing, zero schema management, and zero data-type guesswork.

---

## Table of Contents

- [Project Objective](#project-objective)
- [How It Works](#how-it-works)
- [Key Benefits](#key-benefits)
  - [For Dashboard & Reporting Developers](#for-dashboard--reporting-developers)
  - [For Data Analysts](#for-data-analysts)
- [No Manual SQL. Ever.](#no-manual-sql-ever)
- [Multi-Sheet Excel Support](#multi-sheet-excel-support)
- [Database Configuration — Switch in Seconds](#database-configuration--switch-in-seconds)
- [Seamless Integration](#seamless-integration)
- [Feature Highlights](#feature-highlights)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Configuration Reference](#configuration-reference)
- [Use Cases](#use-cases)
- [Error Handling & Data Validation](#error-handling--data-validation)
- [Performance Optimization](#performance-optimization)
- [Scalability & Flexibility](#scalability--flexibility)

---

## Project Objective

Most data workflows start the same way: someone exports a report to Excel or CSV, then a developer manually creates a SQL table, imports the data, and repeats this every time the file changes. This is slow, error-prone, and doesn't scale.

**This engine eliminates that entire manual loop.**

Place any Excel or CSV file into the watched folder — the engine automatically:

1. Infers the schema (column names, data types)
2. Creates the SQL table if it doesn't exist
3. Inserts all rows on first load
4. Performs **upsert** (insert-or-update) on every subsequent file change
5. Tracks when each row was last modified via a `last_updated_timestamp` column
6. Evolves the schema automatically when new columns appear in the file

All SQL (DDL, DML, DQL, TCL) is **generated and executed without any human intervention**.

The entire database configuration — including switching between PostgreSQL, MySQL, and SQL Server — is managed through a single file (`config.py`) or a `.env` file, requiring **minimal effort to maintain or migrate**.

---

## How It Works

```
┌─────────────────────────────────┐
│  Watched Folder                 │
│  C:\...\Desktop\excel files\    │
│                                 │
│  📄 sales_report.xlsx  (new)    │──► CREATE TABLE + INSERT all rows
│  📄 sales_report.xlsx  (saved)  │──► UPSERT changed rows + update timestamp
│  📄 customers.csv      (new)    │──► CREATE TABLE + INSERT all rows
│  📄 multi_sheet.xlsx   (new)    │──► CREATE TABLE per sheet + INSERT each
└─────────────────────────────────┘
              │
              ▼
┌─────────────────────────────────┐
│  SQL Database                   │
│  (PostgreSQL / MySQL / MSSQL)   │
│                                 │
│  dbo.sales_report               │
│  dbo.customers                  │
│  dbo.multi_sheet_sales          │
│  dbo.multi_sheet_employees      │
└─────────────────────────────────┘
```

**File event → schema inference → SQL generation → database execution**

The watchdog library monitors the folder in real time. A 2-second debounce prevents double-processing on rapid saves. Every operation is batched (default 1,000 rows/batch) for performance and logged to both console and a rotating log file.

---

## Key Benefits

### For Dashboard & Reporting Developers

| Pain Point (Before) | With This Engine |
|---|---|
| Manually write `CREATE TABLE` for every new data source | Fully automatic — table exists before you finish your coffee |
| Re-import data every time the source file is refreshed | File save triggers an automatic upsert — dashboard always shows live data |
| Schema changes break queries when columns are renamed or added | New columns are added via `ALTER TABLE` automatically; existing queries are unaffected |
| Different connection strings for dev, staging, prod | Switch entire DB engine by changing 4 lines in `.env` |
| Hard to trace when data was last refreshed | Every row carries a `last_updated_timestamp` — query it directly |

**Result:** Connect your BI tool (Power BI, Tableau, Metabase, Grafana, Superset) directly to the SQL tables. Data is always fresh, schema is always correct, and you never touch a migration script.

```sql
-- Your Power BI / Tableau query is always this simple:
SELECT * FROM dbo.sales_report
WHERE last_updated_timestamp >= DATEADD(hour, -24, GETUTCDATE());
```

### For Data Analysts

You have data in Excel. You need it in SQL. Normally that means asking a developer, waiting, and repeating every time the data changes. With this engine:

- **Self-service ingestion** — drop the file, the table appears. No tickets, no waiting.
- **Live analysis** — every time you save the Excel file, your SQL queries reflect the latest data automatically.
- **Type-safe columns** — numeric columns become `BIGINT`/`FLOAT`, dates become `TIMESTAMP`/`DATETIME2`, text becomes `VARCHAR`/`NVARCHAR`. No more string-stored numbers.
- **Upsert, not re-import** — existing rows are updated in place. Historical data written by other processes is never blown away.
- **Duplicate-safe** — if your source file has duplicate key values, the engine deduplicates on load (keeps the last occurrence) and logs a warning so you know.
- **Multi-sheet workbooks** — one Excel file with `Sales`, `Employees`, and `Inventory` sheets creates three independent tables automatically.

---

## No Manual SQL. Ever.

This is the engine's core promise. Here is every SQL operation it generates automatically:

| SQL Category | What the engine does |
|---|---|
| **DDL** | `CREATE TABLE IF NOT EXISTS` with correct column types and primary key constraint |
| **DDL** | `ALTER TABLE ADD COLUMN` when a file gains new columns (schema evolution) |
| **DML** | Bulk `INSERT` for initial table population |
| **DML** | `UPSERT` (insert-or-update) on every file refresh — syntax adapts per engine |
| **DQL** | Introspects `information_schema` to check table/column existence before acting |
| **TCL** | Wraps every batch in a transaction — either all rows commit or none do |

You never write a `CREATE TABLE`. You never write a migration. You never worry about whether a column is `INT` or `BIGINT`. **The engine handles it.**

---

## Multi-Sheet Excel Support

Excel workbooks with multiple sheets are fully supported. Each sheet becomes its own table, independent of the others.

```
quarterly_report.xlsx
  ├── Sheet: Revenue    →  dbo.quarterly_report_revenue
  ├── Sheet: Expenses   →  dbo.quarterly_report_expenses
  └── Sheet: Headcount  →  dbo.quarterly_report_headcount
```

Each table has its own schema, its own primary key, and participates in the same upsert cycle independently. Single-sheet workbooks create a table named after the file (no suffix) for backward compatibility.

---

## Database Configuration — Switch in Seconds

The entire connectivity layer is abstracted in one place. Switching databases requires **no code changes** — only configuration changes.

### Method 1: `.env` file (recommended)

```bash
cp .env.example .env
```

Edit `.env` to activate the target database profile:

```ini
# ── Switch to PostgreSQL ──────────────────────────────────
DB_TYPE=postgresql
DB_HOST=localhost
DB_PORT=5432
DB_NAME=mydb
DB_SCHEMA=public
DB_USER=postgres
DB_PASSWORD=your_password

# ── Switch to MySQL ───────────────────────────────────────
# DB_TYPE=mysql
# DB_HOST=localhost
# DB_PORT=3306
# DB_NAME=mydb
# DB_USER=root
# DB_PASSWORD=your_password

# ── Switch to SQL Server (Windows Auth) ───────────────────
# DB_TYPE=mssql
# DB_HOST=localhost\SQLEXPRESS
# DB_NAME=sql engine
# DB_SCHEMA=dbo
# DB_TRUSTED_CONNECTION=true
```

### Method 2: `config.py` direct edit

Change 4 keys in `DATABASE_CONFIG` and restart. The engine auto-adapts:

| Setting | SQL Server | PostgreSQL | MySQL |
|---|---|---|---|
| `db_type` | `"mssql"` | `"postgresql"` | `"mysql"` |
| `host` | `localhost\SQLEXPRESS` | `localhost` | `localhost` |
| `port` | `None` (named instance) | `5432` | `3306` |
| `schema` | `"dbo"` | `"public"` | `""` |

**Everything downstream adapts automatically** — identifier quoting, upsert syntax, column types, schema prefixes.

| Component | SQL Server | PostgreSQL | MySQL |
|---|---|---|---|
| Identifiers | `[column]` | `"column"` | `` `column` `` |
| Upsert | `MERGE … USING … WHEN MATCHED` | `INSERT … ON CONFLICT DO UPDATE` | `INSERT … ON DUPLICATE KEY UPDATE` |
| Text type | `NVARCHAR(500)` | `VARCHAR(500)` | `VARCHAR(500)` |
| Boolean | `BIT` | `BOOLEAN` | `TINYINT(1)` |
| Timestamp | `DATETIME2` | `TIMESTAMP` | `DATETIME` |

---

## Seamless Integration

The engine creates standard SQL tables in your existing database, making it compatible with **any tool that can connect to a database**:

| Tool Category | Examples |
|---|---|
| **BI & Dashboards** | Power BI, Tableau, Metabase, Grafana, Apache Superset, Looker |
| **Notebooks** | Jupyter, Google Colab, Databricks (via JDBC/ODBC) |
| **ETL & Pipelines** | Apache Airflow, dbt, Prefect, Azure Data Factory |
| **Languages** | Python (pandas, SQLAlchemy), R, Java, .NET, Node.js |
| **Reporting** | SSRS, Crystal Reports, Excel Power Query |
| **REST APIs** | PostgREST, Hasura (auto-generates APIs from tables) |

No proprietary format, no vendor lock-in. Just standard SQL tables in your database of choice.

---

## Feature Highlights

### Automation of Data Ingestion & Transformation

- **Real-time file monitoring** via `watchdog` — events fire within milliseconds of a file save
- **Zero-touch pipeline** — file drop → schema inference → DDL → DML, fully automated
- **Type coercion** — numeric strings become numbers, date strings become timestamps, everything else becomes text
- **Column name sanitisation** — `"Total Revenue ($)"` becomes `total_revenue___` safely
- **Duplicate key deduplication** — source data with repeated PK values is deduplicated before insert (last occurrence wins), with a warning logged

### Error Handling & Data Validation

- **Encoding auto-detection** — tries UTF-8 → Windows-1252 → Latin-1 for CSV files; handles BOM and non-ASCII characters
- **Transactional batches** — every batch of rows is wrapped in a transaction; a failure rolls back only that batch, not the entire load
- **Schema mismatch protection** — checks `information_schema` before every DDL operation; never drops or recreates existing tables
- **Per-file exception isolation** — one bad file doesn't stop the engine; the error is logged and the watcher continues
- **Debounce guard** — ignores repeat events within 2 seconds of each other, preventing partial-write processing
- **Rotating log files** — `logs/sql_engine.log` rotates at 10 MB, keeping 5 historical files; all generated SQL is captured at DEBUG level

### Performance Optimization

- **Batched DML** — rows are sent in configurable batches (default 1,000) rather than one-at-a-time, reducing round-trip overhead significantly
- **Connection pooling** — SQLAlchemy maintains a pool of reusable connections (default size 5), eliminating reconnect overhead on every file event
- **Selective upsert** — only the rows in the current file are processed; the engine never scans or rewrites the full table unnecessarily
- **Lazy engine init** — the database engine is created once and cached for the process lifetime; `reset_engine()` allows clean re-initialisation on config change

### Scalability & Flexibility

- **Any number of files** — the watcher handles as many concurrent file events as the OS delivers
- **Large files** — 10,000+ row Excel files are processed in batches with no memory spike
- **Composite primary keys** — configure multi-column PKs per table in `TABLE_CONFIG["primary_keys"]`
- **Schema evolution** — adding columns to a source file triggers `ALTER TABLE ADD COLUMN` on the live table, with zero downtime
- **Pluggable DB engines** — adding support for a new database requires only a new entry in `type_mapper.py` and `sql_generator.py`
- **Recursive folder watching** — enable `recursive: true` in `WATCH_CONFIG` to monitor sub-folders

---

## Project Structure

```
sql-code-generator/
│
├── main.py              # Entry point — CLI flags, startup, orchestration
├── config.py            # All configuration: DB, watch path, table rules, operations
├── watcher.py           # File-system event handler (watchdog)
├── file_processor.py    # Read Excel/CSV → DataFrame, sanitise, infer schema
├── sql_generator.py     # Generate DDL / DML / DQL / TCL per database engine
├── db_connector.py      # SQLAlchemy engine, connection pool, query execution
├── type_mapper.py       # pandas dtype → SQL type per engine
├── logger_setup.py      # Console + rotating file logging
│
├── .env.example         # Template for environment-based configuration
├── requirements.txt     # Python dependencies
└── logs/                # Auto-created; contains sql_engine.log
```

---

## Getting Started

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure your database

```bash
cp .env.example .env
# Edit .env with your database credentials
```

Or edit `DATABASE_CONFIG` in `config.py` directly.

### 3. Run

```bash
# Start watching (pick up new/changed files going forward)
python main.py

# Also load all files already in the folder right now
python main.py --process-existing

# Preview schema inference without touching the database
python main.py --dry-run

# Override database type at runtime
python main.py --db-type postgresql

# Override watch directory at runtime
python main.py --watch-dir "D:\Reports\Exports"
```

### 4. That's it

Drop any `.xlsx`, `.xls`, or `.csv` file into your configured watch folder. The table appears in your database within seconds.

---

## Configuration Reference

### `DATABASE_CONFIG` — `config.py`

| Key | Description | Default |
|---|---|---|
| `db_type` | Target engine: `postgresql` \| `mysql` \| `mssql` | `mssql` |
| `host` | Server hostname or named instance | `localhost\SQLEXPRESS` |
| `port` | Port number (`None` for SQL Server named instances) | `None` |
| `database` | Database / catalog name | `sql engine` |
| `username` | Login username (not needed for Windows Auth) | `""` |
| `password` | Login password (not needed for Windows Auth) | `""` |
| `schema` | Schema prefix: `public` / `dbo` / blank for MySQL | `dbo` |
| `trusted_connection` | SQL Server Windows Auth (`true` / `false`) | `true` |
| `mssql_driver` | ODBC driver name for SQL Server | `ODBC Driver 17 for SQL Server` |

### `TABLE_CONFIG` — `config.py`

| Key | Description | Default |
|---|---|---|
| `primary_keys` | `{"table": ["col1", "col2"]}` — PK override per table | `{}` (first column) |
| `timestamp_column_name` | Name of the auto-managed update column | `last_updated_timestamp` |
| `varchar_max_length` | Length for VARCHAR / NVARCHAR columns | `500` |

### `OPERATION_CONFIG` — `config.py`

| Key | Description | Default |
|---|---|---|
| `on_file_update` | `upsert` or `truncate_reload` | `upsert` |
| `batch_size` | Rows per DML batch | `1000` |
| `log_generated_sql` | Write generated SQL to log file | `true` |

---

## Use Cases

| Scenario | How This Engine Helps |
|---|---|
| **Weekly sales report** exported from ERP to Excel | Table auto-refreshes every time the export lands; Power BI shows live data |
| **Finance team** maintains budget tracker in Excel | Every save syncs to SQL; reports always show the current figures |
| **HR exports** headcount data monthly | New columns (e.g. `remote_flag`) are added to the table automatically — no schema migration needed |
| **Data analyst** explores CSV dumps from a third-party API | Drop CSVs in the folder, query them in SQL seconds later |
| **Multi-region rollup** with one sheet per region | Each sheet becomes its own table; a SQL `UNION ALL` view gives a consolidated view |
| **Dev → Staging → Prod migration** | Change 4 lines in `.env`; the same engine works against any database |

---

## Requirements

```
Python       >= 3.11
watchdog     >= 3.0
pandas       >= 2.0
openpyxl     >= 3.1
sqlalchemy   >= 2.0
psycopg2     (PostgreSQL)
mysql-connector-python  (MySQL)
pyodbc       (SQL Server)
python-dotenv
```

---

## License

MIT — free to use, modify, and distribute.
