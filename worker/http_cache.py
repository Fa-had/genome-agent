"""Coordinate annotation HTTP requests across workers using Postgres."""

import hashlib
import json
import time
from urllib.error import HTTPError

from psycopg.types.json import Jsonb

RESERVE = """
INSERT INTO api_cache (key, response, expires_at)
VALUES (%s, '{}'::jsonb, CURRENT_TIMESTAMP + INTERVAL '200 milliseconds')
ON CONFLICT (key) DO UPDATE SET
    expires_at = GREATEST(api_cache.expires_at, CURRENT_TIMESTAMP) + INTERVAL '200 milliseconds'
WHERE api_cache.expires_at <= CURRENT_TIMESTAMP + INTERVAL '5 seconds'
RETURNING EXTRACT(EPOCH FROM expires_at - CURRENT_TIMESTAMP) - 0.2 AS delay
"""


def cached_call(store, provider, ids, build):
    payload = json.dumps([provider.__name__, build, ids], separators=(",", ":"))
    # A new version when the requested fields change, or old answers would lack the new ones.
    key = f"annotation:v2:{hashlib.sha256(payload.encode()).hexdigest()}"
    rate_key = f"annotation:rate:{provider.__name__}"
    with store.connect() as conn:
        # The session lock prevents a second worker from fetching the same batch concurrently.
        conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (key,))
        cached = conn.execute(
            "SELECT response FROM api_cache WHERE key = %s AND expires_at > CURRENT_TIMESTAMP",
            (key,),
        ).fetchone()
        if cached is not None:
            return cached["response"]

        slot = conn.execute(RESERVE, (rate_key,)).fetchone()
        if slot is None:
            raise OSError("annotation provider rate limit")
        if slot["delay"] > 0:
            time.sleep(float(slot["delay"]))
        try:
            result = provider.annotate(ids, build)
        except HTTPError as exc:
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
                seconds = float(retry_after) if retry_after.replace(".", "", 1).isdigit() else 1
                conn.execute(
                    """
                    UPDATE api_cache SET expires_at = GREATEST(
                        expires_at, CURRENT_TIMESTAMP + %s * INTERVAL '1 second') WHERE key = %s
                """,
                    (min(seconds, 3600), rate_key),
                )
            raise
        conn.execute(
            """
            INSERT INTO api_cache (key, response, expires_at)
            VALUES (%s, %s, CURRENT_TIMESTAMP + INTERVAL '1 day')
            ON CONFLICT (key) DO UPDATE SET response = EXCLUDED.response,
                                           expires_at = EXCLUDED.expires_at
        """,
            (key, Jsonb(result)),
        )
        return result
