"""Write backend/.env from the cloud's environment variables (runs at start-up).

Several RecallTech modules read their settings straight from backend/.env.
In the cloud the settings live in the hosting dashboard instead, so this
script copies them into .env each time the server starts. Nothing is ever
printed, so secrets don't appear in the logs.
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from dotenv import set_key

ENV_FILE = Path(__file__).with_name(".env")
PASS_THROUGH_PREFIXES = ("RECALLTECH_", "INVOICE_SELLER_", "OPENAI_")


def main():
    values = {k: v for k, v in os.environ.items() if k.startswith(PASS_THROUGH_PREFIXES)}

    # Database: the host gives one DATABASE_URL; RecallTech uses PG* values.
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        parsed = urlparse(url)
        values.update({
            "PGHOST": parsed.hostname or "",
            "PGPORT": str(parsed.port or 5432),
            "PGDATABASE": (parsed.path or "/").lstrip("/"),
            "PGUSER": unquote(parsed.username or ""),
            "PGPASSWORD": unquote(parsed.password or ""),
        })
        # Hosted databases such as Neon require encrypted connections; the
        # PostgreSQL driver reads these PG* settings automatically.
        query = parse_qs(parsed.query)
        for param, env_name in (("sslmode", "PGSSLMODE"), ("channel_binding", "PGCHANNELBINDING")):
            if query.get(param):
                values[env_name] = query[param][0]

    # Production defaults: secure cookies, and only accept requests from
    # this app's own web address.
    values.setdefault("RECALLTECH_ENV", "production")
    # Render and Koyeb publish the app's public address automatically.
    external = (os.environ.get("RENDER_EXTERNAL_URL")
                or (f"https://{os.environ['KOYEB_PUBLIC_DOMAIN']}" if os.environ.get("KOYEB_PUBLIC_DOMAIN") else "")
                ).strip().rstrip("/")
    if external and not values.get("RECALLTECH_ALLOWED_ORIGINS"):
        values["RECALLTECH_ALLOWED_ORIGINS"] = external

    missing = [k for k in ("RECALLTECH_AUTH_SECRET", "PGHOST") if not values.get(k)]
    if missing:
        raise SystemExit("RecallTech cloud settings missing: " + ", ".join(missing))

    ENV_FILE.write_text("", encoding="utf-8")
    os.chmod(ENV_FILE, 0o600)
    for key in sorted(values):
        set_key(str(ENV_FILE), key, values[key], quote_mode="always")
    print(f"RecallTech: wrote {len(values)} settings to .env (values hidden).")


if __name__ == "__main__":
    main()
