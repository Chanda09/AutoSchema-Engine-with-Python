"""
file_processor.py — Reads Excel / CSV files, sanitises column names,
infers SQL types, and prepares DataFrames for database loading.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Tuple

import pandas as pd

from type_mapper import get_sql_type


# ─── Name sanitisation ───────────────────────────────────────────────────────

def sanitize_name(name: str) -> str:
    """Convert any string to a safe SQL identifier (lowercase, underscores)."""
    name = str(name).strip().lower()
    name = re.sub(r"[^\w]", "_", name)    # non-alphanumeric → _
    name = re.sub(r"_+", "_", name)       # collapse runs of _
    name = name.strip("_")
    if not name:
        name = "col"
    if name[0].isdigit():
        name = f"col_{name}"
    return name


def get_table_name(file_path: str) -> str:
    """Derive a SQL-safe table name from a file path (stem only)."""
    return sanitize_name(Path(file_path).stem)


# ─── File reading ─────────────────────────────────────────────────────────────

def _read_excel(
    file_path: str,
    sheet_selector,           # None | "all" | str | int
) -> Dict[str, pd.DataFrame]:
    """Return {sheet_label: DataFrame} for the selected sheet(s)."""
    xl = pd.ExcelFile(file_path)

    if sheet_selector == "all":
        # Explicit: one table per sheet, always suffixed with the sheet name
        return {
            sanitize_name(sheet): pd.read_excel(xl, sheet_name=sheet)
            for sheet in xl.sheet_names
        }

    if sheet_selector is None:
        # Auto-detect: multiple sheets → one table per sheet (suffixed);
        #              single sheet  → one table named after the file (no suffix).
        if len(xl.sheet_names) > 1:
            import logging
            logging.getLogger(__name__).info(
                "'%s' has %d sheets — creating one table per sheet.",
                Path(file_path).name, len(xl.sheet_names),
            )
            return {
                sanitize_name(sheet): pd.read_excel(xl, sheet_name=sheet)
                for sheet in xl.sheet_names
            }
        # Single sheet — no suffix so table name == filename
        return {"": pd.read_excel(xl, sheet_name=xl.sheet_names[0])}

    # Specific sheet by index or exact name
    if isinstance(sheet_selector, int):
        sheet = xl.sheet_names[sheet_selector]
    else:
        sheet = sheet_selector
    return {"": pd.read_excel(xl, sheet_name=sheet)}


def read_file(
    file_path: str,
    sheet_selector=None,
) -> Dict[str, pd.DataFrame]:
    """
    Return a dict mapping a sheet-suffix → DataFrame.
    For CSV files the dict always has one entry with key "".
    For Excel the key is the sanitised sheet name (or "" for single-sheet mode).
    """
    suffix = Path(file_path).suffix.lower()

    if suffix == ".csv":
        # Try encodings in order: UTF-8 with BOM, then Windows-1252 (covers latin-1 / 0xa0)
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                df = pd.read_csv(file_path, encoding=enc)
                return {"": df}
            except UnicodeDecodeError:
                continue
        raise ValueError(f"Could not decode '{file_path}' with any supported encoding.")

    if suffix in (".xlsx", ".xls"):
        return _read_excel(file_path, sheet_selector)

    raise ValueError(f"Unsupported file extension: '{suffix}'")


# ─── DataFrame preparation ────────────────────────────────────────────────────

def _sanitize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rename all DataFrame columns to SQL-safe names; deduplicate if needed."""
    new_cols: List[str] = []
    seen: Dict[str, int] = {}
    for col in df.columns:
        safe = sanitize_name(str(col))
        if safe in seen:
            seen[safe] += 1
            safe = f"{safe}_{seen[safe]}"
        else:
            seen[safe] = 0
        new_cols.append(safe)
    df = df.copy()
    df.columns = new_cols
    return df


def _coerce_types(df: pd.DataFrame) -> pd.DataFrame:
    """Best-effort type inference: try int → float → datetime → string."""
    df = df.copy()
    for col in df.columns:
        # Skip if already a non-object dtype
        if str(df[col].dtype) != "object":
            continue
        # Try numeric
        try:
            converted = pd.to_numeric(df[col], errors="raise")
            df[col] = converted
            continue
        except (ValueError, TypeError):
            pass
        # Try datetime (suppress the "could not infer format" UserWarning)
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                converted = pd.to_datetime(df[col], errors="raise")
            df[col] = converted
            continue
        except (ValueError, TypeError):
            pass
        # Keep as string (object)
        df[col] = df[col].astype(str).where(df[col].notna(), other=None)
    return df


def prepare_dataframe(
    df: pd.DataFrame,
    timestamp_col: str = "last_updated_timestamp",
) -> pd.DataFrame:
    """
    Sanitise column names, coerce types, drop empty rows,
    and add / refresh the last_updated_timestamp column.
    """
    df = _sanitize_columns(df)
    df = df.dropna(how="all")
    df = _coerce_types(df)
    df[timestamp_col] = datetime.now(timezone.utc).replace(tzinfo=None)
    return df.reset_index(drop=True)


# ─── Schema inference ─────────────────────────────────────────────────────────

def infer_column_types(
    df: pd.DataFrame,
    db_type: str,
    varchar_length: int = 500,
) -> Dict[str, str]:
    """Return {col_name: sql_type_string} for all DataFrame columns."""
    return {
        col: get_sql_type(str(df[col].dtype), db_type, varchar_length)
        for col in df.columns
    }


# ─── Determine primary key ────────────────────────────────────────────────────

def resolve_primary_keys(
    table_name: str,
    columns: List[str],
    pk_config: Dict[str, List[str]],
) -> List[str]:
    """
    Return the PK column list for *table_name*.
    Falls back to the first column when not configured.
    """
    if table_name in pk_config:
        configured = pk_config[table_name]
        # Validate configured PK columns exist in the DataFrame
        missing = [c for c in configured if c not in columns]
        if missing:
            raise ValueError(
                f"PK column(s) {missing} not found in table '{table_name}'. "
                f"Available columns: {columns}"
            )
        return configured
    # Default: first column
    return [columns[0]]


# ─── Public entry point ───────────────────────────────────────────────────────

def process_file(
    file_path: str,
    db_type: str,
    table_config: dict,
    watch_config: dict,
) -> List[Tuple[str, pd.DataFrame, Dict[str, str], List[str]]]:
    """
    Read a file and return a list of (table_name, df, column_types, pk_columns).

    For single-sheet Excel / CSV this list has exactly one entry.
    For multi-sheet Excel it has one entry per sheet.
    """
    base_table = get_table_name(file_path)
    timestamp_col = table_config.get("timestamp_column_name", "last_updated_timestamp")
    varchar_len   = table_config.get("varchar_max_length", 500)
    pk_config     = table_config.get("primary_keys", {})
    sheet_sel     = watch_config.get("excel_sheet", None)

    sheets = read_file(file_path, sheet_selector=sheet_sel)

    results = []
    for suffix, raw_df in sheets.items():
        table_name  = f"{base_table}_{suffix}" if suffix else base_table
        df          = prepare_dataframe(raw_df, timestamp_col)
        col_types   = infer_column_types(df, db_type, varchar_len)
        pk_cols     = resolve_primary_keys(table_name, list(df.columns), pk_config)

        # Deduplicate on PK columns: keep the last occurrence so UPSERT semantics
        # are consistent even when the source file itself has duplicate keys.
        before = len(df)
        df = df.drop_duplicates(subset=pk_cols, keep="last").reset_index(drop=True)
        dropped = before - len(df)
        if dropped:
            import logging
            logging.getLogger(__name__).warning(
                "Table '%s': dropped %d duplicate row(s) on PK %s (kept last occurrence).",
                table_name, dropped, pk_cols,
            )

        results.append((table_name, df, col_types, pk_cols))

    return results
