"""
logger_setup.py — Configures the root logger for both console and rolling file output.
"""

import logging
import os
from logging.handlers import RotatingFileHandler
from config import OPERATION_CONFIG


def setup_logging(level: int = logging.INFO) -> None:
    """Call once at startup to configure console + file logging."""
    log_dir = OPERATION_CONFIG.get("log_directory", "logs")
    os.makedirs(log_dir, exist_ok=True)

    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)

    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(level)
    ch.setFormatter(fmt)
    root.addHandler(ch)

    # Rotating file handler (10 MB × 5 files)
    fh = RotatingFileHandler(
        os.path.join(log_dir, "sql_engine.log"),
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    fh.setLevel(logging.DEBUG)  # always capture debug-level SQL in the file
    fh.setFormatter(fmt)
    root.addHandler(fh)

    # Quieten noisy third-party loggers
    logging.getLogger("watchdog").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
