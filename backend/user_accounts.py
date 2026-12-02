"""RecallTech user accounts and two-factor authentication (TOTP).

* app_users table: one row per person who can sign in.
    role    owner | staff
    status  pending (signed up, waiting for owner approval) | active | disabled
* Two-factor codes follow RFC 6238 (the standard used by Google Authenticator,
  Microsoft Authenticator, 1Password and the iPhone Passwords app):
  6 digits, 30-second steps, SHA-1. Implemented with the standard library.
* The existing owner login from .env (RECALLTECH_LOGIN_USER and
  RECALLTECH_PASSWORD_HASH) is copied into app_users the first time this runs,
  so the current password keeps working.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from pathlib import Path
from urllib.parse import quote

from dotenv import dotenv_values
from psycopg.rows import dict_row

from db import get_connection

ISSUER = "RecallTech"
TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6

_TABLE_READY = False


# -----------------------------------
# Database
# -----------------------------------

def ensure_users_table():
    """Create app_users if needed and copy in the existing .env owner."""
    global _TABLE_READY
    if _TABLE_READY:
        return
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS app_users (
                    user_id            SERIAL PRIMARY KEY,
                    username           VARCHAR(50)  NOT NULL UNIQUE,
                    full_name          VARCHAR(100) NOT NULL DEFAULT '',
                    password_hash      TEXT         NOT NULL,
                    role               VARCHAR(10)  NOT NULL DEFAULT 'staff'
                                       CHECK (role IN ('owner', 'staff')),
                    status             VARCHAR(10)  NOT NULL DEFAULT 'pending'
                                       CHECK (status IN ('pending', 'active', 'disabled')),
                    totp_secret        TEXT,
                    totp_pending_secret TEXT,
                    totp_enabled       BOOLEAN      NOT NULL DEFAULT FALSE,
                    totp_last_step     BIGINT,
                    created_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
                    approved_at        TIMESTAMPTZ,
                    last_login_at      TIMESTAMPTZ
                )
                """
            )
            cur.execute("SELECT 1 FROM app_users WHERE role = 'owner' LIMIT 1")
            if cur.fetchone() is None:
                settings = dotenv_values(Path(__file__).with_name(".env"))
                username = (settings.get("RECALLTECH_LOGIN_USER") or "").strip().lower()
                password_hash = settings.get("RECALLTECH_PASSWORD_HASH")
                if username and password_hash:
                    cur.execute(
                        """
                        INSERT INTO app_users
                            (username, full_name, password_hash, role, status, approved_at)
                        VALUES (%s, %s, %s, 'owner', 'active', NOW())
                        ON CONFLICT (username) DO NOTHING
                        """,
                        (username, "Owner", password_hash),
                    )
    _TABLE_READY = True


def get_user(username):
    ensure_users_table()
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM app_users WHERE username = %s",
                (normalise_username(username),),
            )
            return cur.fetchone()


def is_active_user(username):
    user = get_user(username) if username else None
    return bool(user and user["status"] == "active")


def create_pending_user(username, full_name, password_hash):
    """Returns False if the username is taken."""
    ensure_users_table()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO app_users (username, full_name, password_hash, role, status)
                VALUES (%s, %s, %s, 'staff', 'pending')
                ON CONFLICT (username) DO NOTHING
                RETURNING user_id
                """,
                (normalise_username(username), full_name.strip(), password_hash),
            )
            return cur.fetchone() is not None


def count_pending_users():
    ensure_users_table()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM app_users WHERE status = 'pending'")
            return cur.fetchone()[0]


def list_users():
    ensure_users_table()
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT user_id, username, full_name, role, status, totp_enabled,
                       created_at, approved_at, last_login_at
                FROM app_users
                ORDER BY (status = 'pending') DESC, role, username
                """
            )
            return cur.fetchall()


_OWNER_ACTIONS = {
    # action: SQL. "role <> 'owner'" means the owner can never be locked out
    # or have their own two-step login removed from this screen.
    "approve": "UPDATE app_users SET status = 'active', approved_at = COALESCE(approved_at, NOW()) "
               "WHERE user_id = %s AND role <> 'owner' RETURNING user_id",
    "disable": "UPDATE app_users SET status = 'disabled' "
               "WHERE user_id = %s AND role <> 'owner' RETURNING user_id",
    "reset_2fa": "UPDATE app_users SET totp_enabled = FALSE, totp_secret = NULL, "
                 "totp_pending_secret = NULL, totp_last_step = NULL "
                 "WHERE user_id = %s AND role <> 'owner' RETURNING user_id",
    "delete": "DELETE FROM app_users WHERE user_id = %s AND role <> 'owner' "
              "AND status IN ('pending', 'disabled') RETURNING user_id",
}


def owner_action(action, user_id):
    """approve / disable / reset_2fa / delete a staff account. True if changed."""
    if action not in _OWNER_ACTIONS:
        raise ValueError("Unsupported action")
    ensure_users_table()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(_OWNER_ACTIONS[action], (int(user_id),))
            return cur.fetchone() is not None


def set_user_fields_by_username(username, **fields):
    allowed = {"totp_secret", "totp_pending_secret", "totp_enabled",
               "totp_last_step", "last_login_at", "password_hash"}
    if not fields or not set(fields) <= allowed:
        raise ValueError("Unsupported change")
    ensure_users_table()
    assignments = ", ".join(
        f"{column} = NOW()" if value == "NOW()" else f"{column} = %s"
        for column, value in fields.items()
    )
    values = [v for v in fields.values() if v != "NOW()"]
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE app_users SET {assignments} WHERE username = %s",
                (*values, normalise_username(username)),
            )


def normalise_username(username):
    return str(username or "").strip().lower()


# -----------------------------------
# Two-factor codes (RFC 6238 TOTP)
# -----------------------------------

def new_totp_secret():
    """160-bit random secret, base32 (what authenticator apps expect)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_uri(username, secret):
    label = quote(f"{ISSUER}:{username}")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}"
            f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP_SECONDS}")


def _code_at(secret, step):
    padded = secret.upper() + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % (10 ** TOTP_DIGITS)).zfill(TOTP_DIGITS)


def verify_totp(secret, code, last_step=None, now=None):
    """Return the matched time step, or None.

    Accepts the previous, current and next 30-second code (phone clocks drift)
    and refuses a code that was already used (last_step).
    """
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not secret or len(code) != TOTP_DIGITS:
        return None
    current = int((now if now is not None else time.time()) // TOTP_STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_code_at(secret, step), code):
            return step
    return None
