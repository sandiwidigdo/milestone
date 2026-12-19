"""OAuth 2.0 for SMTP: device-code sign-in, refresh-token rotation, client credentials and the XOAUTH2 login (Microsoft and SMTP faked)."""
from milestone import mailer, oauth
from test_api import H, app, client  # noqa: F401  (fixture)


class FakeSMTP:
    seen = []

    def __init__(self, host, port, timeout=None, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        self.seen.append("starttls")

    def ehlo(self):
        pass

    def login(self, u, p):
        self.seen.append(("login", u))

    def auth(self, mech, obj, initial_response_ok=True):
        self.seen.append((mech, obj()))

    def send_message(self, m):
        self.seen.append(("sent", m["To"]))


def test_oauth(app, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(mailer, "PW_FILE", str(tmp_path / "pw"))
    monkeypatch.setattr(oauth, "REFRESH_FILE", str(tmp_path / "rt"))
    monkeypatch.setattr(oauth, "SECRET_FILE", str(tmp_path / "sec"))
    oauth.forget_cache()
    calls = []
    answers = iter([(200, {"device_code": "DC", "user_code": "ABCD", "verification_uri": "https://microsoft.com/devicelogin", "interval": 1}),
                    (400, {"error": "authorization_pending"}),
                    (200, {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600}),
                    (200, {"access_token": "AT2", "refresh_token": "RT2", "expires_in": 3600}),
                    (200, {"access_token": "APP", "expires_in": 3600}),
                    (400, {"error": "invalid_client", "error_description": "AADSTS7000215: Invalid client secret.\r\nTrace"})])
    monkeypatch.setattr(oauth, "_post", lambda url, data: (calls.append((url, data)), next(answers))[1])
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    admin, ana = client(app, "admin"), client(app, "ana")
    base = {"sender": "kirim@example.com", "auth": "oauth", "tenant": "contoso", "client_id": "CID"}
    assert admin.put("/api/settings/email", json={**base, "auth": "x"}, headers=H).status_code == 400
    d = admin.post("/api/settings/email/oauth/start", json=base, headers=H).json()
    assert d["user_code"] == "ABCD" and "contoso/oauth2/v2.0/devicecode" in calls[0][0]
    assert admin.post("/api/settings/email/oauth/poll", headers=H).json()["status"] == "pending"
    assert admin.post("/api/settings/email/oauth/poll", headers=H).json()["status"] == "ok"
    s = admin.get("/api/settings/email").json()
    assert s["refresh_set"] and "RT1" not in str(s) and open(oauth.REFRESH_FILE).read() == "RT1"
    # XOAUTH2 with the cached token, no extra Microsoft call
    assert admin.post("/api/settings/email/test", json={"to": "x@example.com"}, headers=H).status_code == 200
    assert ("XOAUTH2", "user=kirim@example.com\x01auth=Bearer AT1\x01\x01") in FakeSMTP.seen and len(calls) == 3
    # expired: renewed with the refresh token, the rotated one is kept
    oauth._cache["exp"] = 0
    assert oauth.token(mailer.DEFAULTS | base) == "AT2" and calls[-1][1]["grant_type"] == "refresh_token"
    assert open(oauth.REFRESH_FILE).read() == "RT2"
    # app flow: client secret stored, never returned
    r = admin.put("/api/settings/email", json={**base, "oauth_flow": "app", "client_secret": "S3"}, headers=H).json()
    assert r["secret_set"] and "S3" not in str(r)
    assert oauth.token(mailer.DEFAULTS | base | {"oauth_flow": "app"}) == "APP" and calls[-1][1]["scope"] == oauth.APP_SCOPE
    oauth.forget_cache()
    r = admin.post("/api/settings/email/test", json={"to": "x@example.com"}, headers=H)
    assert r.status_code == 400 and "Invalid client secret." in r.json()["error"] and "Trace" not in r.json()["error"]
    assert admin.post("/api/settings/email/oauth/disconnect", headers=H).json()["ok"] and not admin.get("/api/settings/email").json()["refresh_set"]
    assert ana.post("/api/settings/email/oauth/start", json=base, headers=H).status_code == 403
