"""
main.py — Entry point for the Excel/CSV → SQL table generator engine.

Usage:
    python main.py                          # start watcher with default config
    python main.py --process-existing       # also process files already in the folder
    python main.py --dry-run                # parse & infer schema only (no DB writes)
    python main.py --watch-dir "C:/path"    # override watch directory at runtime
    python main.py --db-type mysql          # override DB type at runtime
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from logger_setup import setup_logging

setup_logging()
logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Excel/CSV → SQL table generator engine"
    )
    parser.add_argument(
        "--process-existing",
        action="store_true",
        help="Process all supported files already present in the watch directory on startup.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Infer and print schema without writing to the database.",
    )
    parser.add_argument(
        "--watch-dir",
        type=str,
        default=None,
        help="Override the watch directory from config.",
    )
    parser.add_argument(
        "--db-type",
        choices=["postgresql", "mysql", "mssql"],
        default=None,
        help="Override the database engine type from config.",
    )
    return parser.parse_args()


def dry_run_file(file_path: str) -> None:
    """Print inferred schema without touching the database."""
    from config import DATABASE_CONFIG, TABLE_CONFIG, WATCH_CONFIG
    from file_processor import process_file

    db_type = DATABASE_CONFIG["db_type"]
    results = process_file(file_path, db_type, TABLE_CONFIG, WATCH_CONFIG)

    for table_name, df, col_types, pk_cols in results:
        print(f"\n{'─'*60}")
        print(f"  File      : {file_path}")
        print(f"  Table     : {table_name}")
        print(f"  Rows      : {len(df)}")
        print(f"  PK cols   : {pk_cols}")
        print(f"  Columns   :")
        for col, sql_type in col_types.items():
            pk_marker = " [PK]" if col in pk_cols else ""
            print(f"    {col:<40} {sql_type}{pk_marker}")
    print(f"{'─'*60}\n")


def process_existing(watch_dir: str, dry_run: bool = False) -> None:
    """Process all supported files that are already in the watch directory."""
    from config import WATCH_CONFIG, DATABASE_CONFIG, TABLE_CONFIG
    from db_connector import (
        get_engine, table_exists, sync_schema,
        execute_dml_batch, execute_truncate, execute_ddl, df_to_records,
    )
    from file_processor import process_file
    from sql_generator import generate_create_table, generate_insert, generate_upsert

    extensions = {ext.lower() for ext in WATCH_CONFIG.get("supported_extensions", [])}
    files = [
        str(p) for p in Path(watch_dir).iterdir()
        if p.is_file() and p.suffix.lower() in extensions
    ]

    if not files:
        logger.info("No existing files found in '%s'.", watch_dir)
        return

    logger.info("Processing %d existing file(s) in '%s'.", len(files), watch_dir)

    if dry_run:
        for f in files:
            dry_run_file(f)
        return

    db_type = DATABASE_CONFIG["db_type"]
    schema  = DATABASE_CONFIG.get("schema") if TABLE_CONFIG.get("use_schema_prefix") else None
    engine  = get_engine()

    for file_path in files:
        logger.info("Processing existing file: %s", file_path)
        try:
            results = process_file(file_path, db_type, TABLE_CONFIG, WATCH_CONFIG)
            for table_name, df, col_types, pk_cols in results:
                exists = table_exists(table_name, db_type, schema, engine)

                if not exists:
                    ddl = generate_create_table(table_name, col_types, pk_cols, db_type, schema)
                    execute_ddl(ddl, engine)
                    logger.info("Created table '%s'.", table_name)
                else:
                    sync_schema(table_name, col_types, db_type, schema, engine)

                records = df_to_records(df)
                columns = list(df.columns)
                # Always UPSERT — handles both new tables (where source data may have
                # duplicate PK values) and existing tables (incremental refresh).
                sql   = generate_upsert(table_name, columns, pk_cols, db_type, schema)
                count = execute_dml_batch(sql, records, engine)
                logger.info("Loaded %d rows → '%s'.", count, table_name)

        except Exception as exc:
            logger.exception("Failed to process '%s': %s", file_path, exc)


def main() -> None:
    args = parse_args()

    # Apply runtime overrides
    if args.db_type:
        import config
        config.DATABASE_CONFIG["db_type"] = args.db_type
        logger.info("DB type overridden to: %s", args.db_type)

    from config import WATCH_CONFIG, DATABASE_CONFIG
    watch_dir = args.watch_dir or WATCH_CONFIG["watch_directory"]

    # Validate watch directory
    if not Path(watch_dir).is_dir():
        logger.error("Watch directory does not exist: '%s'", watch_dir)
        sys.exit(1)

    # Dry-run mode
    if args.dry_run:
        logger.info("DRY-RUN mode — no database writes.")
        process_existing(watch_dir, dry_run=True)
        return

    # Test DB connectivity
    from db_connector import test_connection
    if not test_connection():
        logger.error("Cannot reach the database. Check config.py / .env and retry.")
        sys.exit(1)

    logger.info(
        "Engine starting  |  DB: %s @ %s/%s  |  Watch: %s",
        DATABASE_CONFIG["db_type"],
        DATABASE_CONFIG["host"],
        DATABASE_CONFIG["database"],
        watch_dir,
    )

    # Optionally process files already in the folder
    if args.process_existing or WATCH_CONFIG.get("process_existing_on_start"):
        process_existing(watch_dir)

    # Start the file watcher
    from watcher import start_watcher
    observer = start_watcher(watch_dir)

    print("\n  SQL Table Generator Engine is running.")
    print(f"  Watching : {watch_dir}")
    print(f"  Database : {DATABASE_CONFIG['db_type']} @ {DATABASE_CONFIG['host']}/{DATABASE_CONFIG['database']}")
    print("  Press Ctrl+C to stop.\n")

    try:
        while observer.is_alive():
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutdown requested.")
    finally:
        observer.stop()
        observer.join()
        logger.info("Watcher stopped. Goodbye.")


if __name__ == "__main__":
    main()
