
import hashlib
from datetime import datetime, timedelta, timezone

from db import get_connection


def hash_session_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def save_session(
    token: str,
    username: str,
    lifetime_seconds: int
):
    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=lifetime_seconds
    )

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO login_sessions (
                    session_id_hash,
                    username,
                    expires_at
                )
                VALUES (%s, %s, %s)
                """,
                (
                    hash_session_token(token),
                    username,
                    expires_at
                )
            )


def is_session_active(token: str, username: str) -> bool:
    if not token:
        return False

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1
                FROM login_sessions
                WHERE session_id_hash = %s
                  AND username = %s
                  AND expires_at > NOW()
                  AND revoked_at IS NULL
                """,
                (
                    hash_session_token(token),
                    username
                )
            )

            return cur.fetchone() is not None


def revoke_session(token: str):
    if not token:
        return

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE login_sessions
                SET revoked_at = NOW()
                WHERE session_id_hash = %s
                  AND revoked_at IS NULL
                """,
                (hash_session_token(token),)
            )
