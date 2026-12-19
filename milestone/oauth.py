"""Microsoft 365 OAuth 2.0 for SMTP (XOAUTH2), standard library only.

Two ways, both need an app registration in Microsoft Entra ID (tenant ID + client ID):
- "device" (delegated): the sender account signs in once with a code at microsoft.com/devicelogin; Milestone keeps the
  refresh token (data folder, mode 0600) and renews it itself. API permission: SMTP.Send (delegated) + offline_access,
  and "Allow public client flows" on. Works with MFA.
- "app" (client credentials): no sign-in; a client secret (data folder, mode 0600). API permission: SMTP.SendAsApp
  (application, admin consent), plus the Exchange service principal given access to the mailbox.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

LOGIN = "https://login.microsoftonline.com"
DELEGATED = "https://outlook.office.com/SMTP.Send offline_access"
APP_SCOPE = "https://outlook.office365.com/.default"
REFRESH_FILE = os.path.join(config.DATA, "oauth_refresh_token")
SECRET_FILE = os.path.join(config.DATA, "oauth_client_secret")
_cache = {"token": None, "exp": 0, "key": None}
_device = {}
_lock = threading.Lock()


def _write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value)


def _read(path):
    return open(path).read().strip() if os.path.exists(path) else ""


def save_secret(value):
    _write(SECRET_FILE, str(value))
    forget_cache()


def forget_cache():
    _cache.update(token=None, exp=0, key=None)


def _post(url, data):
    """POST a form; returns (status, json). Microsoft returns errors as JSON with error / error_description."""
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"error": f"HTTP {e.code}"}


def _err(j):
    d = (j.get("error_description") or j.get("error") or "unknown error").split("\r\n")[0].split(" Trace ID:")[0]
    return RuntimeError(f"Microsoft: {d}")


def _need(s):
    if not s.get("tenant") or not s.get("client_id"):
        raise ValueError("Isi Tenant ID dan Client ID dulu")


def status(s):
    return {"refresh_set": bool(_read(REFRESH_FILE)), "secret_set": bool(_read(SECRET_FILE)),
            "device_pending": bool(_device.get("device_code"))}


def device_start(s):
    """Ask Microsoft for a sign-in code. The admin opens verification_uri and types user_code as the sender account."""
    _need(s)
    st, j = _post(f"{LOGIN}/{s['tenant']}/oauth2/v2.0/devicecode", {"client_id": s["client_id"], "scope": DELEGATED})
    if st != 200:
        raise _err(j)
    _device.clear()
    _device.update(device_code=j["device_code"], interval=int(j.get("interval", 5)), until=time.time() + int(j.get("expires_in", 900)),
                   tenant=s["tenant"], client_id=s["client_id"])
    return {"user_code": j["user_code"], "verification_uri": j["verification_uri"], "expires_in": j.get("expires_in", 900),
            "interval": _device["interval"]}


def device_poll():
    """One check: 'pending', 'ok' (refresh token saved) or raises."""
    d = dict(_device)
    if not d:
        raise ValueError("Mulai login Microsoft dulu")
    if time.time() > d["until"]:
        _device.clear()
        raise ValueError("Kode login kedaluwarsa; mulai lagi")
    st, j = _post(f"{LOGIN}/{d['tenant']}/oauth2/v2.0/token", {"grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                                                              "client_id": d["client_id"], "device_code": d["device_code"]})
    if st == 200:
        _device.clear()
        _keep(j, ("device", d["tenant"], d["client_id"]))
        return "ok"
    if j.get("error") in ("authorization_pending", "slow_down"):
        return "pending"
    _device.clear()
    raise _err(j)


def disconnect():
    if os.path.exists(REFRESH_FILE):
        os.remove(REFRESH_FILE)
    forget_cache()


def _keep(j, key):
    if j.get("refresh_token"):
        _write(REFRESH_FILE, j["refresh_token"])  # Microsoft rotates it: always keep the newest
    _cache.update(token=j["access_token"], exp=time.time() + int(j.get("expires_in", 3600)) - 120, key=key)


def token(s):
    """A valid access token for SMTP, renewed when it is about to expire."""
    _need(s)
    flow = s.get("oauth_flow") or "device"
    key = (flow, s["tenant"], s["client_id"])
    with _lock:
        if _cache["token"] and _cache["key"] == key and time.time() < _cache["exp"]:
            return _cache["token"]
        url = f"{LOGIN}/{s['tenant']}/oauth2/v2.0/token"
        if flow == "app":
            secret = _read(SECRET_FILE)
            if not secret:
                raise ValueError("Client secret belum diisi")
            st, j = _post(url, {"grant_type": "client_credentials", "client_id": s["client_id"], "client_secret": secret,
                                "scope": APP_SCOPE})
        else:
            rt = _read(REFRESH_FILE)
            if not rt:
                raise ValueError("Akun pengirim belum login Microsoft (tombol Hubungkan akun Microsoft)")
            st, j = _post(url, {"grant_type": "refresh_token", "client_id": s["client_id"], "refresh_token": rt,
                                "scope": DELEGATED})
        if st != 200:
            raise _err(j)
        _keep(j, key)
        return _cache["token"]


def xoauth2(user, access_token):
    """The SASL XOAUTH2 initial response (smtplib base64-encodes it)."""
    return f"user={user}\x01auth=Bearer {access_token}\x01\x01"
