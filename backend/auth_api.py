
from pathlib import Path
import hmac

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from auth_security import (
    verify_password,
    create_session,
    verify_session,
)

from slowapi import Limiter
from slowapi.util import get_remote_address


from session_store import (
    save_session,
    is_session_active,
    revoke_session,
)


limiter = Limiter(key_func=get_remote_address)


router = APIRouter(prefix="/auth", tags=["Authentication"])

COOKIE_NAME = "recalltech_session"
SESSION_SECONDS = 8 * 60 * 60

def use_secure_cookies():
    settings = dotenv_values(
        Path(__file__).with_name(".env")
    )
    environment = (
        settings.get("RECALLTECH_ENV") or "production"
    ).strip().lower()

    return environment != "development"


def get_auth_settings():
    settings = dotenv_values(
        Path(__file__).with_name(".env")
    )

    username = settings.get("RECALLTECH_LOGIN_USER")
    password_hash = settings.get("RECALLTECH_PASSWORD_HASH")
    secret = settings.get("RECALLTECH_AUTH_SECRET")

    if not all([username, password_hash, secret]):
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured."
        )

    return username, password_hash, secret


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)



@router.post("/login")
@limiter.limit("5/minute")
def login(
    request: Request,
    data: LoginRequest,
    response: Response
):

    username, password_hash, secret = get_auth_settings()

    valid_username = hmac.compare_digest(
        data.username.strip().encode(),
        username.encode()
    )

    valid_password = verify_password(
        data.password,
        password_hash
    )

    if not (valid_username and valid_password):
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password."
        )

    token = create_session(username, secret)

    save_session(
        token,
        username,
        SESSION_SECONDS
    )

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=use_secure_cookies(),
        samesite="lax",
        max_age=SESSION_SECONDS,
        path="/",
    )



    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "Login successful",
        "username": username
    }



@router.get("/me")
def check_login(request: Request, response: Response):
    username, _, secret = get_auth_settings()

    token = request.cookies.get(COOKIE_NAME)

    authenticated_user = (
        verify_session(token, secret)
        if token else None
    )

    # Check whether the login session is still active
    authenticated = (
        authenticated_user == username
        and bool(token)
        and is_session_active(token, username)
    )

    response.headers["Cache-Control"] = "no-store"

    return {
        "authenticated": authenticated,
        "username": username if authenticated else None
    }



@router.post("/logout")
def logout(request: Request, response: Response):

    token = request.cookies.get(COOKIE_NAME)

    if token:
        revoke_session(token)

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        samesite="lax",
        secure=use_secure_cookies(),
        httponly=True,
    )

    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "Logged out successfully"
    }
