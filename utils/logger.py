import io
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from config.settings import (
    LOG_DATE_FORMAT,
    LOG_FORMAT,
    LOG_LEVEL_CONSOLE,
    LOG_LEVEL_FILE,
    LOGS_DIR,
)

# Module-level: the logger created for the current run session.
# All modules import get_logger() to get a child of this root logger.
_session_logger: Optional[logging.Logger] = None
_log_file_path: Optional[Path] = None


def _level(name: str) -> int:
    return getattr(logging, name.upper(), logging.DEBUG)


def init_session_logger(label: str = "kite1") -> logging.Logger:
    """
    Creates a new timestamped log file for this run.
    Call once at startup — all subsequent get_logger() calls return children
    of this root logger, so everything lands in the same log file.
    """
    global _session_logger, _log_file_path

    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    timestamp   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    log_file    = LOGS_DIR / f"{label}_{timestamp}.log"
    _log_file_path = log_file

    logger = logging.getLogger("kite1")
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        logger.handlers.clear()

    fmt = logging.Formatter(fmt=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(_level(LOG_LEVEL_FILE))
    fh.setFormatter(fmt)

    # wrap stdout in UTF-8 so ₹ and other Unicode chars render on Windows
    utf8_stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True)
    ch = logging.StreamHandler(utf8_stdout)
    ch.setLevel(_level(LOG_LEVEL_CONSOLE))
    ch.setFormatter(fmt)

    logger.addHandler(fh)
    logger.addHandler(ch)
    logger.propagate = False

    logger.info("=" * 70)
    logger.info("Session started  |  log file: %s", log_file)
    logger.info("=" * 70)

    _session_logger = logger
    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Returns a named child logger under the session root.
    Automatically initialises the session logger if not yet done.
    """
    if _session_logger is None:
        init_session_logger()
    return logging.getLogger(f"kite1.{name}")


def get_log_file() -> Optional[Path]:
    return _log_file_path
