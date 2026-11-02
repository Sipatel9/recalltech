
from pathlib import Path
from getpass import getpass
import secrets

from dotenv import dotenv_values, set_key
from auth_security import hash_password


env_path = Path(__file__).with_name(".env")

if not env_path.exists():
    raise SystemExit(
        "Backend .env file not found. "
        "Please check your backend folder."
    )

existing = dotenv_values(env_path)

if any(existing.get(key) for key in (
    "RECALLTECH_AUTH_SECRET",
    "RECALLTECH_PASSWORD_HASH",
)):
    raise SystemExit(
        "Login credentials already exist. "
        "Setup stopped to avoid overwriting them."
    )

print("RecallTech Owner Account Setup")
print("Username: owner")

password = getpass("Create password: ")
confirmation = getpass("Confirm password: ")

if len(password) < 12:
    raise SystemExit(
        "Password must contain at least 12 characters."
    )

if password != confirmation:
    raise SystemExit("Passwords do not match.")

password_hash = hash_password(password)
secret_key = secrets.token_urlsafe(48)

set_key(
    str(env_path),
    "RECALLTECH_LOGIN_USER",
    "owner"
)

set_key(
    str(env_path),
    "RECALLTECH_PASSWORD_HASH",
    password_hash
)

set_key(
    str(env_path),
    "RECALLTECH_AUTH_SECRET",
    secret_key
)

print("SUCCESS: Owner credentials configured.")
print("Password saved as a secure hash.")
print("Session signing secret generated.")
print("Keep your .env file private.")
