r"""Emergency: the owner lost the phone with the authenticator app.

Run on the computer/server that has the RecallTech backend:
    .\.venv\Scripts\python.exe reset_owner_2fa.py

Turns off the owner's two-step login and signs the owner out everywhere.
At the next sign-in (with the password) the owner sets up two-step again.
"""
from db import get_connection
from user_accounts import ensure_users_table

ensure_users_table()
answer = input("Type RESET to turn off the OWNER's two-step login: ").strip()
if answer != "RESET":
    raise SystemExit("Cancelled - nothing changed.")

with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE app_users
            SET totp_enabled = FALSE, totp_secret = NULL,
                totp_pending_secret = NULL, totp_last_step = NULL
            WHERE role = 'owner'
            RETURNING username
            """
        )
        owners = [row[0] for row in cur.fetchall()]
        cur.execute(
            "UPDATE login_sessions SET revoked_at = NOW() "
            "WHERE username = ANY(%s) AND revoked_at IS NULL",
            (owners,),
        )

print(f"Done. Two-step login reset for: {', '.join(owners) or 'nobody'}.")
print("Sign in with your password and set up the authenticator app again.")
