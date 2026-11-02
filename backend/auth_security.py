
from pwdlib import PasswordHash
from itsdangerous import (
    URLSafeTimedSerializer,
    BadSignature,
    SignatureExpired,
)

import secrets

password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return password_hasher.verify(password, stored_hash)
    except (ValueError, TypeError):
        return False



def create_session(user_id: str, secret_key: str) -> str:
    serializer = URLSafeTimedSerializer(
        secret_key,
        salt="recalltech-login-v1"
    )

    return serializer.dumps({
        "user_id": user_id,
        "nonce": secrets.token_urlsafe(24)
    })



def verify_session(
    token: str,
    secret_key: str,
    max_age: int = 28800
) -> str | None:
    serializer = URLSafeTimedSerializer(
        secret_key,
        salt="recalltech-login-v1"
    )

    try:
        data = serializer.loads(
            token,
            max_age=max_age
        )

        if isinstance(data, dict):
            user_id = data.get("user_id")
            if isinstance(user_id, str) and user_id:
                return user_id

        return None

    except (BadSignature, SignatureExpired):
        return None
