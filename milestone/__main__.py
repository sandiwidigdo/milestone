"""Run the server or manage accounts.

  python -m milestone                    start the server (HTTPS on MILESTONE_PORT, default 8444)
  python -m milestone create-admin NAME  create an admin account (asks for the password)
  python -m milestone desktop           open the desktop control panel (Milestone Panel.app / .bat)
  python -m milestone panel-web         the same panel in the browser (127.0.0.1 only)
  python -m milestone read-token         create the read-only token for the LabtechDashboard plugin
"""
import getpass
import os
import secrets
import subprocess
import sys

from . import auth, config, db


def cert():
    """Self-signed TLS certificate in the data folder (created once with openssl)."""
    c, k = os.path.join(config.DATA, "tls.crt"), os.path.join(config.DATA, "tls.key")
    if not (os.path.exists(c) and os.path.exists(k)):
        os.makedirs(config.DATA, exist_ok=True)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1095", "-subj", "/CN=milestone",
                        "-keyout", k, "-out", c], check=True, capture_output=True)
        os.chmod(k, 0o600)
    return c, k


def main(argv):
    if argv[:1] == ["create-admin"] and len(argv) == 2:
        pw = getpass.getpass("Password (min 8): ")
        if pw != getpass.getpass("Ulangi password: "):
            sys.exit("Password tidak sama")
        db.open_pool()
        with db.pool.connection() as c:
            c.execute("insert into users(username, name, pw, is_admin) values (%s,%s,%s,true) "
                      "on conflict (username) do update set pw=excluded.pw, is_admin=true, active=true",
                      (argv[1].lower(), argv[1], auth.hash_pw(pw)))
        print(f"Admin {argv[1].lower()} siap.")
    elif argv[:1] == ["desktop"]:
        from . import desktop
        desktop.main()
    elif argv[:1] == ["panel-web"]:
        from . import panel
        panel.main()
    elif argv[:1] == ["read-token"]:
        p = os.path.join(config.DATA, "read_token.txt")
        os.makedirs(config.DATA, exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32))
        print(f"Token plugin disimpan di {p}")
    elif not argv:
        import uvicorn
        c, k = cert()
        uvicorn.run("milestone.main:get_app", factory=True, host=config.HOST, port=config.PORT, ssl_certfile=c, ssl_keyfile=k,
                    workers=int(os.environ.get("MILESTONE_WORKERS", "1")), proxy_headers=False, log_level="info")
    else:
        print(__doc__)


main(sys.argv[1:])
