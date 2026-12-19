"""Settings from environment variables; secrets live in the data folder, never in git."""
import os
import secrets

DATABASE_URL = os.environ.get("MILESTONE_DB", "postgresql:///milestone")
HOST = os.environ.get("MILESTONE_HOST", "0.0.0.0")
DATA = os.path.expanduser(os.environ.get("MILESTONE_DATA", "~/Developer/Milestone-Data"))
SETTINGS = os.path.join(DATA, "settings.json")


def local():
    """Settings saved by the panel (data/settings.json): port, panel language."""
    import json
    try:
        with open(SETTINGS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def set_local(**kw):
    import json
    d = {**local(), **kw}
    os.makedirs(DATA, exist_ok=True)
    with open(SETTINGS, "w") as f:
        json.dump(d, f, indent=1)


PORT = int(os.environ.get("MILESTONE_PORT") or local().get("port") or 8444)
SECURE_COOKIE = os.environ.get("MILESTONE_INSECURE") != "1"  # set 1 only for local HTTP tests
SESSION_HOURS = int(os.environ.get("MILESTONE_SESSION_HOURS", "12"))
POOL_MAX = int(os.environ.get("MILESTONE_POOL_MAX", "20"))


def _private(path, make):
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(make())
    with open(path) as f:
        return f.read().strip()


def secret_key():
    """HMAC key for session cookies (data/secret.key, created on first run)."""
    if os.environ.get("MILESTONE_SECRET"):
        return os.environ["MILESTONE_SECRET"]
    return _private(os.path.join(DATA, "secret.key"), lambda: secrets.token_hex(32))


def read_token():
    """Read-only token for the LabtechDashboard plugin (data/read_token.txt); empty = plugin API off."""
    if os.environ.get("MILESTONE_READ_TOKEN") is not None:
        return os.environ["MILESTONE_READ_TOKEN"]
    p = os.path.join(DATA, "read_token.txt")
    return open(p).read().strip() if os.path.exists(p) else ""
