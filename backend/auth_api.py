"""RecallTech authentication: sign-up, password + authenticator-code login,
owner approval of new accounts.

Flow
  1. POST /auth/signup        -> account created as "pending" (cannot sign in)
  2. Owner approves it        -> POST /auth/users/{id}/approve
  3. POST /auth/login         -> password checked; NO session yet.
                                 Returns a 5-minute challenge and either
                                 step="2fa" (enter code) or step="setup_2fa"
                                 (first time: add RecallTech to the app).
  4. POST /auth/2fa           -> 6-digit code checked; only now the session
                                 cookie is set.
Everyone, including the owner, must use two-step login.
"""

import re
import secrets
from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.util import get_remote_address

from auth_security import create_session, hash_password, verify_password, verify_session
from session_store import is_session_active, revoke_session, save_session
from user_accounts import (
    count_pending_users,
    create_pending_user,
    get_user,
    list_users,
    new_totp_secret,
    normalise_username,
    owner_action,
    set_user_fields_by_username,
    totp_uri,
    verify_totp,
)


limiter = Limiter(key_func=get_remote_address)

router = APIRouter(prefix="/auth", tags=["Authentication"])

COOKIE_NAME = "recalltech_session"
SESSION_SECONDS = 8 * 60 * 60
CHALLENGE_SECONDS = 5 * 60
MAX_PENDING_SIGNUPS = 20

# Used when a username does not exist, so a wrong username takes as long
# as a wrong password (no hint about which usernames exist).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _settings():
    return dotenv_values(Path(__file__).with_name(".env"))


def use_secure_cookies():
    environment = (_settings().get("RECALLTECH_ENV") or "production").strip().lower()
    return environment != "development"


def _secret():
    secret = _settings().get("RECALLTECH_AUTH_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="Authentication is not configured.")
    return secret


def _challenges():
    return URLSafeTimedSerializer(_secret(), salt="recalltech-2fa-v1")


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"


def current_user(request):
    """The signed-in, active user for this request, or None."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    username = verify_session(token, _secret())
    if not username or not is_session_active(token, username):
        return None
    user = get_user(username)
    if not user or user["status"] != "active":
        return None
    return user


# -----------------------------------
# Sign up
# -----------------------------------

class SignupRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=10, max_length=128)


@router.post("/signup")
@limiter.limit("3/minute;10/hour")
def signup(request: Request, data: SignupRequest, response: Response):
    _no_store(response)
    username = normalise_username(data.username)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,29}", username):
        raise HTTPException(
            status_code=400,
            detail="Username: 3-30 characters, letters, numbers, dot, dash or underscore.",
        )
    if username in data.password.lower():
        raise HTTPException(status_code=400, detail="Your password must not contain your username.")
    if not (re.search(r"[A-Za-z]", data.password) and re.search(r"\d", data.password)):
        raise HTTPException(status_code=400, detail="Use at least 10 characters with letters and numbers.")
    if count_pending_users() >= MAX_PENDING_SIGNUPS:
        raise HTTPException(
            status_code=429,
            detail="Too many accounts are waiting for approval. Please ask the owner.",
        )
    if not create_pending_user(username, data.full_name, hash_password(data.password)):
        raise HTTPException(status_code=409, detail="That username is already taken.")
    return {
        "message": "Account created. The owner must approve it before you can sign in.",
        "username": username,
    }


# -----------------------------------
# Step 1: password
# -----------------------------------

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, data: LoginRequest, response: Response):
    _no_store(response)
    user = get_user(data.username)
    valid = verify_password(data.password, user["password_hash"] if user else _DUMMY_HASH)
    if not user or not valid:
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    if user["status"] == "pending":
        raise HTTPException(status_code=403, detail="Your account is waiting for the owner's approval.")
    if user["status"] != "active":
        raise HTTPException(status_code=403, detail="This account has been disabled. Please ask the owner.")

    username = user["username"]
    if user["totp_enabled"] and user["totp_secret"]:
        challenge = _challenges().dumps({"u": username, "setup": False, "n": secrets.token_urlsafe(8)})
        return {"step": "2fa", "challenge": challenge, "username": username}

    # First sign-in since two-step login was switched on: set it up now.
    secret = new_totp_secret()
    set_user_fields_by_username(username, totp_pending_secret=secret)
    challenge = _challenges().dumps({"u": username, "setup": True, "n": secrets.token_urlsafe(8)})
    return {
        "step": "setup_2fa",
        "challenge": challenge,
        "username": username,
        "secret": secret,
        "otpauth_uri": totp_uri(username, secret),
    }


# -----------------------------------
# Step 2: authenticator code
# -----------------------------------

class TwoFactorRequest(BaseModel):
    challenge: str = Field(min_length=10, max_length=600)
    code: str = Field(min_length=6, max_length=12)


@router.post("/2fa")
@limiter.limit("5/minute")
def two_factor(request: Request, data: TwoFactorRequest, response: Response):
    _no_store(response)
    try:
        payload = _challenges().loads(data.challenge, max_age=CHALLENGE_SECONDS)
    except SignatureExpired:
        raise HTTPException(status_code=401, detail="That took too long. Please sign in again.")
    except BadSignature:
        raise HTTPException(status_code=401, detail="Please sign in again.")

    user = get_user(payload.get("u"))
    if not user or user["status"] != "active":
        raise HTTPException(status_code=401, detail="Please sign in again.")

    setup = bool(payload.get("setup"))
    secret = user["totp_pending_secret"] if setup else user["totp_secret"]
    if setup and user["totp_enabled"]:
        raise HTTPException(status_code=401, detail="Please sign in again.")
    step = verify_totp(secret, data.code, last_step=user["totp_last_step"])
    if step is None:
        raise HTTPException(
            status_code=401,
            detail="That code is not right. Check the RecallTech code in your authenticator app and try again.",
        )

    username = user["username"]
    if setup:
        set_user_fields_by_username(
            username, totp_secret=secret, totp_pending_secret=None,
            totp_enabled=True, totp_last_step=step, last_login_at="NOW()",
        )
    else:
        set_user_fields_by_username(username, totp_last_step=step, last_login_at="NOW()")

    token = create_session(username, _secret())
    save_session(token, username, SESSION_SECONDS)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=use_secure_cookies(),
        samesite="lax",
        max_age=SESSION_SECONDS,
        path="/",
    )
    return {"message": "Login successful", "username": username, "role": user["role"]}


# -----------------------------------
# Session
# -----------------------------------

@router.get("/me")
def check_login(request: Request, response: Response):
    _no_store(response)
    user = current_user(request)
    if not user:
        return {"authenticated": False, "username": None}
    return {
        "authenticated": True,
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
    }


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        revoke_session(token)
    response.delete_cookie(
        key=COOKIE_NAME, path="/", samesite="lax", secure=use_secure_cookies(), httponly=True,
    )
    _no_store(response)
    return {"message": "Logged out successfully"}


# -----------------------------------
# Owner: manage accounts
# -----------------------------------

def _require_owner(request):
    user = current_user(request)
    if not user or user["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can manage accounts.")
    return user


@router.get("/users")
def users(request: Request, response: Response):
    _no_store(response)
    _require_owner(request)
    return {
        "users": [
            {
                "user_id": u["user_id"],
                "username": u["username"],
                "full_name": u["full_name"],
                "role": u["role"],
                "status": u["status"],
                "two_step": u["totp_enabled"],
                "created_at": u["created_at"].isoformat() if u["created_at"] else None,
                "last_login_at": u["last_login_at"].isoformat() if u["last_login_at"] else None,
            }
            for u in list_users()
        ]
    }


@router.post("/users/{user_id}/{action}")
@limiter.limit("30/minute")
def manage_user(request: Request, user_id: int, action: str, response: Response):
    _no_store(response)
    _require_owner(request)
    if action not in {"approve", "disable", "reset_2fa", "delete"}:
        raise HTTPException(status_code=400, detail="Unknown action.")
    if not owner_action(action, user_id):
        raise HTTPException(status_code=404, detail="Account not found, or it can't be changed.")
    return {"message": "Done"}
