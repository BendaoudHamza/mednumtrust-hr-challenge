"""Passwords and database URLs. No password is written in the code, the compose file or any committed file.

In Docker: the one-shot service "secrets" (python -m core.secrets) writes one file per password, once: the value of the
matching variable of .env when it is set, otherwise a random one. Existing files are kept, so the passwords stay the same
from one start to the next. Three volumes: SECRETS_DIR/admin (the postgres password: db, migrate, kb, docs) and
SECRETS_DIR/app (the API's logins): the API never mounts the admin one. SECRETS_DIR/dashboard: the monitoring
dashboard's login only.

On the host (tests, benchmarks): the full URLs come from the environment (ADMIN_DATABASE_URL, API_DATABASE_URL...).
There is no default: a missing value is an error, never a guessed password.
"""
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import quote

# name of the file -> (variable of .env that may give the value, login role)
PASSWORDS = {
    "postgres": ("POSTGRES_PASSWORD", "postgres"),
    "api": ("API_DB_PASSWORD", "mnt_api"),
    "guard_loader": ("GUARD_LOADER_PASSWORD", "mnt_guard_loader"),
    "query_staff": ("QUERY_STAFF_PASSWORD", "mnt_query_staff"),
    "query_hr": ("QUERY_HR_PASSWORD", "mnt_query_hr"),
    "dashboard": ("DASHBOARD_DB_PASSWORD", "mnt_dashboard"),
}
# One volume per group. The dashboard has its own: it never mounts the API's logins.
GROUPS = {"postgres": "admin", "api": "app", "guard_loader": "app", "query_staff": "app", "query_hr": "app",
          "dashboard": "dashboard"}
# The variable that holds a full URL on the host, for each login.
URL_VARIABLES = {"postgres": "ADMIN_DATABASE_URL", "api": "API_DATABASE_URL", "guard_loader": "GUARD_LOADER_DATABASE_URL",
                 "query_staff": "QUERY_STAFF_DATABASE_URL", "query_hr": "QUERY_HR_DATABASE_URL",
                 "dashboard": "DASHBOARD_DATABASE_URL"}


class Missing(RuntimeError):
    pass


def _dir():
    folder = os.getenv("SECRETS_DIR")
    return Path(folder) if folder else None


def password(name):
    """The password of one login: the variable of .env, else the file of the secrets volume."""
    variable, _ = PASSWORDS[name]
    value = os.getenv(variable)
    if value:
        return value
    folder = _dir()
    path = folder / GROUPS[name] / name if folder else None
    if path and path.is_file():
        return path.read_text(encoding="utf-8").strip()
    raise Missing(f"no password for {name}: set {variable} or run the 'secrets' service")


def url(name):
    """The URL of one login: the full URL from the environment, else built from the password file (Docker)."""
    full = os.getenv(URL_VARIABLES[name])
    if full:
        return full
    if not _dir():
        raise Missing(f"set {URL_VARIABLES[name]}")
    _, role = PASSWORDS[name]
    host, port, db = os.getenv("DB_HOST", "db"), os.getenv("DB_PORT_INTERNAL", "5432"), os.getenv("DB_NAME", "mednumtrust")
    return f"postgresql://{role}:{quote(password(name), safe='')}@{host}:{port}/{db}"


def init():
    """Writes the missing password files. Never prints a password."""
    folder = _dir()
    if not folder:
        sys.exit("SECRETS_DIR is not set")
    for name, (variable, _) in PASSWORDS.items():
        (folder / GROUPS[name]).mkdir(parents=True, exist_ok=True)
        path = folder / GROUPS[name] / name
        given = os.getenv(variable)
        if given and name == "postgres" and path.is_file():
            # The database was initialised with the file's value: changing it here would only lock everybody out.
            origin = "kept (POSTGRES_PASSWORD counts only for a new database)"
        elif given:
            path.write_text(given, encoding="utf-8")
            origin = "from .env"
        elif path.is_file() and path.read_text(encoding="utf-8").strip():
            origin = "kept"
        else:
            path.write_text(secrets.token_urlsafe(24), encoding="utf-8")
            origin = "generated"
        # Readable by the services that mount the volume (the database image reads it as user postgres).
        path.chmod(0o444)
        print(f"secret {name}: {origin}")


if __name__ == "__main__":
    init()
