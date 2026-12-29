"""Log only allowlisted database diagnostics, never exception text or SQL."""

import logging
import re

from sqlalchemy.exc import DBAPIError

logger = logging.getLogger("uvicorn.error")


def log_database_error(operation: str, error: Exception) -> None:
    # Callers supply fixed operation names, never request data.
    state = getattr(error.orig, "sqlstate", None) if isinstance(error, DBAPIError) else None
    if not isinstance(state, str) or not re.fullmatch(r"[0-9A-Z]{5}", state):
        state = "unknown"
    logger.error("Database failure operation=%s type=%s sqlstate=%s",
                 operation, type(error).__name__, state)
