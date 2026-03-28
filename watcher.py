"""
watcher.py — File-system watcher that triggers SQL operations when
Excel / CSV files are created or modified in the watched directory.

Uses the watchdog library (pip install watchdog).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from threading import Lock
from typing import Dict, Optional

from watchdog.events import FileSystemEventHandler, FileSystemEvent
from watchdog.observers import Observer

from config import DATABASE_CONFIG, TABLE_CONFIG, WATCH_CONFIG, OPERATION_CONFIG
from db_connector import (
    get_engine,
    table_exists,
    sync_schema,
    execute_dml_batch,
    execute_truncate,
    execute_ddl,
    df_to_records,
)
from file_processor import process_file
from sql_generator import (
    generate_create_table,
    generate_insert,
    generate_upsert,
    generate_truncate,
)

logger = logging.getLogger(__name__)


class ExcelCSVHandler(FileSystemEventHandler):
    """
    Handles file-system events for Excel / CSV files.

    • on_created  → create table (if absent) + INSERT all rows
    • on_modified → upsert all rows (or truncate+reload per config)
    """

    def __init__(self):
        super().__init__()
        self._engine    = get_engine()
        self._lock      = Lock()                    # prevent concurrent processing
        self._last_seen: Dict[str, float] = {}      # path → last-event epoch time
        self._debounce  = WATCH_CONFIG.get("debounce_seconds", 2)
        self._extensions = {
            ext.lower() for ext in WATCH_CONFIG.get("supported_extensions", [".xlsx", ".xls", ".csv"])
        }

    # ─── watchdog callbacks ───────────────────────────────────────────────

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        path = event.src_path
        if self._is_supported(path) and self._debounce_ok(path):
            logger.info("[CREATED] %s", path)
            self._safe_handle(path, is_new=True)

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        path = event.src_path
        if self._is_supported(path) and self._debounce_ok(path):
            logger.info("[MODIFIED] %s", path)
            self._safe_handle(path, is_new=False)

    def on_moved(self, event: FileSystemEvent) -> None:
        """Treat a rename/move-in as a new file."""
        if event.is_directory:
            return
        dest = event.dest_path
        if self._is_supported(dest) and self._debounce_ok(dest):
            logger.info("[MOVED → %s]", dest)
            self._safe_handle(dest, is_new=True)

    # ─── helpers ─────────────────────────────────────────────────────────

    def _is_supported(self, path: str) -> bool:
        return Path(path).suffix.lower() in self._extensions

    def _debounce_ok(self, path: str) -> bool:
        """Return True if enough time has passed since the last event for this path."""
        now = time.time()
        last = self._last_seen.get(path, 0)
        if now - last < self._debounce:
            return False
        self._last_seen[path] = now
        return True

    def _safe_handle(self, path: str, is_new: bool) -> None:
        """Wrap _handle_file with a lock and top-level exception handler."""
        # Brief sleep so the OS finishes writing the file
        time.sleep(self._debounce)
        with self._lock:
            try:
                self._handle_file(path, is_new)
            except Exception as exc:
                logger.exception("Error processing '%s': %s", path, exc)

    def _handle_file(self, file_path: str, is_new: bool) -> None:
        db_type = DATABASE_CONFIG["db_type"]
        schema  = DATABASE_CONFIG.get("schema") if TABLE_CONFIG.get("use_schema_prefix") else None

        results = process_file(
            file_path,
            db_type=db_type,
            table_config=TABLE_CONFIG,
            watch_config=WATCH_CONFIG,
        )

        for table_name, df, col_types, pk_cols in results:
            logger.info(
                "Processing table='%s'  rows=%d  columns=%d  is_new=%s",
                table_name, len(df), len(df.columns), is_new,
            )
            exists = table_exists(table_name, db_type, schema, self._engine)

            # ── Create table if it does not exist ─────────────────────────
            if not exists:
                ddl = generate_create_table(table_name, col_types, pk_cols, db_type, schema)
                logger.info("Creating table '%s'.", table_name)
                logger.debug("[DDL]\n%s", ddl)
                execute_ddl(ddl, self._engine)

            else:
                # ── Schema evolution: add any new columns ─────────────────
                altered = sync_schema(table_name, col_types, db_type, schema, self._engine)
                if altered:
                    logger.info("Schema updated for '%s': %d column(s) added.", table_name, len(altered))

            records = df_to_records(df)
            columns = list(df.columns)

            # ── Decide operation ──────────────────────────────────────────
            strategy = OPERATION_CONFIG.get("on_file_update", "upsert")

            if strategy == "truncate_reload":
                if exists:
                    trunc = generate_truncate(table_name, db_type, schema)
                    execute_truncate(trunc, self._engine)
                sql  = generate_insert(table_name, columns, db_type, schema)
                rows = execute_dml_batch(sql, records, self._engine)
                logger.info("TRUNCATE+RELOAD complete: %d rows → '%s'.", rows, table_name)

            else:
                # Always UPSERT (new or existing table) — handles source data with
                # duplicate PK values and incremental refresh equally safely.
                sql  = generate_upsert(table_name, columns, pk_cols, db_type, schema)
                rows = execute_dml_batch(sql, records, self._engine)
                logger.info("UPSERT complete: %d rows → '%s'.", rows, table_name)


# ─── Public starter ──────────────────────────────────────────────────────────

def start_watcher(watch_dir: Optional[str] = None) -> Observer:
    """Create, start, and return a watchdog Observer."""
    directory = watch_dir or WATCH_CONFIG["watch_directory"]
    recursive = WATCH_CONFIG.get("recursive", False)

    handler  = ExcelCSVHandler()
    observer = Observer()
    observer.schedule(handler, path=directory, recursive=recursive)
    observer.start()
    logger.info("Watching '%s' (recursive=%s).", directory, recursive)
    return observer
