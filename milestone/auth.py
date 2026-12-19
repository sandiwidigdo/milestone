"""Passwords (scrypt), signed session cookies and a login rate limit. Stdlib only."""
import base64
import hashlib
import hmac
import secrets
import threading
import time


def hash_pw(pw):
    if len(pw) < 8:
        raise ValueError("Password minimal 8 karakter")
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_pw(pw, stored):
    try:
        _, s, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(s), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


def sign(uid, key, hours, stamp):
    """Cookie value "uid.expiry.stamp.sig"; stamp changes when the password changes, which ends old sessions."""
    exp = int(time.time() + hours * 3600)
    msg = f"{uid}.{exp}.{stamp}"
    return msg + "." + hmac.new(key.encode(), msg.encode(), "sha256").hexdigest()


def verify(cookie, key):
    """-> (uid, stamp) or None."""
    try:
        uid, exp, stamp, sig = cookie.split(".")
        msg = f"{uid}.{exp}.{stamp}"
        if not hmac.compare_digest(sig, hmac.new(key.encode(), msg.encode(), "sha256").hexdigest()) or int(exp) < time.time():
            return None
        return int(uid), stamp
    except (ValueError, AttributeError):
        return None


def stamp_of(pw_hash):
    return hashlib.sha256(pw_hash.encode()).hexdigest()[:12]


class RateLimit:
    """At most `n` failed logins per key in `window` seconds."""

    def __init__(self, n=8, window=300):
        self.n, self.window, self.hits, self.lock = n, window, {}, threading.Lock()

    def blocked(self, key):
        with self.lock:
            now = time.time()
            self.hits[key] = [t for t in self.hits.get(key, []) if now - t < self.window]
            return len(self.hits[key]) >= self.n

    def fail(self, key):
        with self.lock:
            self.hits.setdefault(key, []).append(time.time())

    def clear(self, key):
        with self.lock:
            self.hits.pop(key, None)
