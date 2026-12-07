from collections.abc import Iterator

import psycopg
from psycopg.rows import dict_row

from app.core.config import settings


def get_db() -> Iterator[psycopg.Connection]:
    """One short connection per request (autocommit). Fine at this scale."""
    conn = psycopg.connect(settings.database_url, autocommit=True, row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()
