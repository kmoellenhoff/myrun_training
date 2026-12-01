# SPDX-License-Identifier: EUPL-1.2
"""Strava-Nachbearbeitung ohne Netzwerk: httpx.MockTransport ersetzt www.strava.com, nur Platzhalter-Zugangsdaten."""

import json
import logging
import os
import stat
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from fitdata import START, synthetic_run
from test_web import USER, make_config

import myrun_training.strava as SV
from myrun_training.config import StravaConfig
from myrun_training.fit.garmin import GarminService, redact
from myrun_training.history import HistoryStore
from myrun_training.strava import (MARKER, StravaError, StravaNotConfigured, StravaNotLinked, StravaRateLimited,
                                   StravaReconnect, StravaService, build_text, merge_description)
from myrun_training.users import UserProfile, UserStore
from myrun_training.web.app import create_app

CLIENT_ID = "12345"
CLIENT_SECRET = "platzhalter-secret-0123456789abcdef"
ACCESS = "platzhalter-access-AAAAAAAAAAAA"
REFRESH = "platzhalter-refresh-BBBBBBBBBBBB"
NEW_ACCESS = "platzhalter-access-NEU-CCCCCCCC"
NEW_REFRESH = "platzhalter-refresh-NEU-DDDDDDDD"
CODE = "platzhalter-code-EEEEEEEE"
FAR = 4_000_000_000
ACT = {"id": 777, "start_date": "2026-11-28T10:00:03Z", "elapsed_time": 120, "moving_time": 120, "distance": 92.0,
       "name": "Laufband-Lauf", "type": "Run"}


class FakeStrava:
    """Verhalten über Attribute steuerbar; jede Anfrage wird protokolliert (Methode, Pfad, Kopf, Daten)."""

    def __init__(self):
        self.calls = []
        self.activities = [ACT]
        self.detail = {"id": 777, "description": ""}
        self.list_status = 200
        self.put_status = 200
        self.token_status = 200
        self.refresh_status = 200
        self.list_401_once = False
        self.list_calls = 0
        self.expires_at = FAR

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "www.strava.com" and request.url.scheme == "https"
        path = request.url.path
        form = parse_qs(request.content.decode()) if request.headers.get("content-type", "").startswith(
            "application/x-www-form-urlencoded") else {}
        body = json.loads(request.content) if request.headers.get("content-type", "").startswith("application/json") \
            and request.content else None
        self.calls.append(SimpleNamespace(method=request.method, path=path, query=dict(request.url.params), form=form,
                                          body=body, auth=request.headers.get("authorization")))
        if path == "/oauth/token":
            grant = form.get("grant_type", [""])[0]
            status = self.token_status if grant == "authorization_code" else self.refresh_status
            if status != 200:
                return httpx.Response(status, json={"message": "Bad Request"})
            acc, ref = (ACCESS, REFRESH) if grant == "authorization_code" else (NEW_ACCESS, NEW_REFRESH)
            return httpx.Response(200, json={"token_type": "Bearer", "access_token": acc, "refresh_token": ref,
                                             "expires_at": self.expires_at, "athlete": {"id": 1}})
        if path == "/oauth/deauthorize":
            return httpx.Response(200, json={})
        if path == "/api/v3/athlete/activities":
            self.list_calls += 1
            if self.list_401_once and self.list_calls == 1:
                return httpx.Response(401, json={"message": "Authorization Error"})
            if self.list_status != 200:
                return httpx.Response(self.list_status, json=getattr(self, "list_body", {"message": "x"}))
            return httpx.Response(200, json=self.activities)
        if path.startswith("/api/v3/activities/") and request.method == "GET":
            return httpx.Response(200, json=self.detail)
        if path.startswith("/api/v3/activities/") and request.method == "PUT":
            return httpx.Response(self.put_status, json={"id": 777})
        return httpx.Response(404, json={})

    def puts(self):
        return [c for c in self.calls if c.method == "PUT"]


def mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


def tree_text(root):
    out = []
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            out.append(open(os.path.join(dp, fn), "rb").read().decode("utf-8", "replace"))
    return "\n".join(out)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(SV, "LOOKUP_INTERVAL_S", 0.0)
    monkeypatch.setattr(SV, "LOOKUP_ATTEMPTS", 3)
    data = tmp_path / "data"
    users, hist = UserStore(data), HistoryStore(data)
    users.save(UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}))
    fake = FakeStrava()
    svc = StravaService(data, hist, users, transport=httpx.MockTransport(fake))
    summary, samples = synthetic_run()
    summary["course3d"] = {"kind": "island_fixed", "id": "gibt_es_nicht", "name": "Platzhalter-Insel"}
    summary["totals"]["ascent_m"] = 12
    rid = hist.save("anna", "test", START, summary, samples)
    hist.update_summary("anna", rid, {"badges_earned": ["dist_1k"]})      # (save wertet die Abzeichen selbst aus)
    return SimpleNamespace(data=data, users=users, hist=hist, svc=svc, fake=fake, run=rid)


def link(env, scope="activity:read_all,activity:write", expires_at=FAR):
    env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    env.svc._write_secret(env.svc._token_dir("anna"), "tokens.json",
                          {"access_token": ACCESS, "refresh_token": REFRESH, "expires_at": expires_at,
                           "scope": scope, "connected_at": "2026-11-30T10:00:00+00:00"})


def enable(env):
    u = env.users.get("anna")
    u.strava.post_enabled = True
    env.users.save(u)


# --------------------------------------------------------------------------- App-Zugangsdaten
def test_app_credentials_stored_600_and_masked(env, caplog):
    caplog.set_level(logging.DEBUG)
    assert env.svc.app_status() == {"configured": False, "source": None}
    st = env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    assert st == {"configured": True, "source": "ui"}
    d, f = env.data / "secrets" / ".strava_app", env.data / "secrets" / ".strava_app" / "app.json"
    assert mode(env.data / "secrets") == 0o700 and mode(d) == 0o700 and mode(f) == 0o600
    assert json.loads(f.read_text()) == {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
    assert not (d / "app.json.tmp").exists()
    assert CLIENT_SECRET not in json.dumps(env.svc.app_status()) and CLIENT_SECRET not in caplog.text
    assert redact(f"zeile {CLIENT_SECRET} ende") == "zeile *** ende"       # dauerhaft für den Log-Schutz registriert
    assert env.svc.delete_app() == {"configured": False, "source": None}
    assert not f.exists()


def test_app_credentials_validation_does_not_echo(env):
    for cid, sec in (("abc", CLIENT_SECRET), ("", CLIENT_SECRET), (CLIENT_ID, "kurz"), (CLIENT_ID, None), (None, None),
                     (CLIENT_ID, "mit leerzeichen und so 123456")):
        with pytest.raises(StravaError) as ei:
            env.svc.save_app(cid, sec)
        assert str(sec) not in str(ei.value) or not sec
    assert not (env.data / "secrets" / ".strava_app" / "app.json").exists()


def test_app_credentials_symlink_rejected(env, tmp_path):
    (env.data / "secrets").mkdir(mode=0o700)
    target = tmp_path / "fremd"
    target.mkdir()
    (env.data / "secrets" / ".strava_app").symlink_to(target)
    with pytest.raises(StravaError, match="Symlink"):
        env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    assert list(target.iterdir()) == []
    (env.data / "secrets" / ".strava_app").unlink()
    (env.data / "secrets" / ".strava_app").mkdir(mode=0o700)
    (env.data / "secrets" / ".strava_app" / "app.json").symlink_to(target / "x.json")
    with pytest.raises(StravaError, match="Symlink"):
        env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    assert list(target.iterdir()) == []


def test_config_toml_fallback_and_ui_precedence(env):
    svc = StravaService(env.data, env.hist, env.users, config=StravaConfig("999", "config-secret-123456"))
    assert svc.app_status() == {"configured": True, "source": "config"}
    svc.save_app(CLIENT_ID, CLIENT_SECRET)
    assert svc.app_status()["source"] == "ui" and svc._creds()[:2] == (CLIENT_ID, CLIENT_SECRET)
    assert "config-secret" not in repr(StravaConfig("1", "config-secret-123456"))


# --------------------------------------------------------------------------- OAuth
def test_connect_flow_stores_tokens_600(env):
    with pytest.raises(StravaNotConfigured):
        env.svc.begin_connect("anna", "http://192.168.1.33:8080")
    env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    r = env.svc.begin_connect("anna", "http://192.168.1.33:8080")
    u = urlsplit(r["authorize_url"])
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert (u.scheme, u.netloc, u.path) == ("https", "www.strava.com", "/oauth/authorize")
    assert q["client_id"] == CLIENT_ID and q["response_type"] == "code" and q["approval_prompt"] == "auto"
    assert q["scope"] == "activity:read_all,activity:write"
    assert q["redirect_uri"] == "http://192.168.1.33:8080/api/strava/callback" == r["redirect_uri"]
    assert len(q["state"]) >= 40 and CLIENT_SECRET not in r["authorize_url"]
    assert env.svc.finish_connect(q["state"], CODE, "read,activity:read_all,activity:write") == "anna"
    ex = env.fake.calls[-1]
    assert ex.path == "/oauth/token" and ex.form["grant_type"] == ["authorization_code"] and ex.form["code"] == [CODE]
    f = env.data / "secrets" / "anna" / "strava" / "tokens.json"
    assert mode(f) == 0o600 and mode(f.parent) == 0o700
    assert json.loads(f.read_text())["access_token"] == ACCESS
    st = env.svc.status("anna")
    assert st["connected"] and st["scope_ok"] and not st["needs_reconnect"] and st["post_enabled"] is False
    assert ACCESS not in json.dumps(st) and REFRESH not in json.dumps(st)
    assert not any(t in tree_text(env.data / "users") for t in (ACCESS, REFRESH, CLIENT_SECRET))


def test_state_wrong_expired_reused_and_bound(env):
    env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    for bad in (None, "", "falsch", 123, "x" * 500):
        with pytest.raises(StravaError) as ei:
            env.svc.finish_connect(bad, CODE, "")
        assert ei.value.http_status == 400
    state = parse_qs(urlsplit(env.svc.begin_connect("anna", "http://h")["authorize_url"]).query)["state"][0]
    env.svc.finish_connect(state, CODE, "activity:read_all,activity:write")
    with pytest.raises(StravaError):                                    # einmalig
        env.svc.finish_connect(state, CODE, "")
    state = parse_qs(urlsplit(env.svc.begin_connect("anna", "http://h")["authorize_url"]).query)["state"][0]
    user, t, ru = env.svc._states[state]
    env.svc._states[state] = (user, t - SV.STATE_TTL_S - 1, ru)          # abgelaufen
    n = len(env.fake.calls)
    with pytest.raises(StravaError):
        env.svc.finish_connect(state, CODE, "")
    assert len(env.fake.calls) == n and state not in env.svc._states      # kein Tausch ohne gültigen state
    s1 = parse_qs(urlsplit(env.svc.begin_connect("anna", "http://h")["authorize_url"]).query)["state"][0]
    s2 = parse_qs(urlsplit(env.svc.begin_connect("anna", "http://h")["authorize_url"]).query)["state"][0]
    with pytest.raises(StravaError):                                    # neuer Vorgang macht den alten ungültig
        env.svc.finish_connect(s1, CODE, "")
    assert env.svc.finish_connect(s2, CODE, "activity:read_all,activity:write") == "anna"


def test_bad_code_and_rejected_exchange(env):
    env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    state = parse_qs(urlsplit(env.svc.begin_connect("anna", "http://h")["authorize_url"]).query)["state"][0]
    with pytest.raises(StravaError):
        env.svc.finish_connect(state, "böse code mit leerzeichen", "")
    state = parse_qs(urlsplit(env.svc.begin_connect("anna", "http://h")["authorize_url"]).query)["state"][0]
    env.fake.token_status = 400
    with pytest.raises(StravaError):
        env.svc.finish_connect(state, CODE, "")
    assert not env.svc.linked("anna")


def test_missing_scope_flagged(env):
    link(env, scope="read,activity:read_all")
    assert env.svc.status("anna")["scope_ok"] is False
    link(env, scope="activity:write")
    assert env.svc.status("anna")["scope_ok"] is False


def test_token_refresh_stores_new_tokens(env):
    link(env, expires_at=100)                                           # längst abgelaufen
    assert env.svc._valid_token("anna") == NEW_ACCESS
    c = env.fake.calls[-1]
    assert c.path == "/oauth/token" and c.form["grant_type"] == ["refresh_token"] and c.form["refresh_token"] == [REFRESH]
    f = env.data / "secrets" / "anna" / "strava" / "tokens.json"
    d = json.loads(f.read_text())
    assert d["access_token"] == NEW_ACCESS and d["refresh_token"] == NEW_REFRESH and d["expires_at"] == FAR
    assert d["scope"] == "activity:read_all,activity:write" and mode(f) == 0o600
    n = len(env.fake.calls)
    assert env.svc._valid_token("anna") == NEW_ACCESS and len(env.fake.calls) == n      # noch gültig: kein Aufruf


def test_refresh_rejected_marks_reconnect(env):
    link(env, expires_at=100)
    env.fake.refresh_status = 400
    with pytest.raises(StravaReconnect):
        env.svc._valid_token("anna")
    assert env.svc.status("anna")["needs_reconnect"] is True
    with pytest.raises(StravaReconnect):
        env.svc._valid_token("anna")


def test_api_401_triggers_one_refresh_and_retry(env):
    link(env)
    env.fake.list_401_once = True
    assert env.svc._api("anna", "GET", "/athlete/activities") == [ACT]
    auths = [c.auth for c in env.fake.calls if c.path == "/api/v3/athlete/activities"]
    assert auths == [f"Bearer {ACCESS}", f"Bearer {NEW_ACCESS}"]


def test_disconnect_deletes_tokens_and_deauthorizes(env):
    link(env)
    env.svc.disconnect("anna")
    assert not (env.data / "secrets" / "anna").exists() and not env.svc.linked("anna")
    assert env.fake.calls[-1].path == "/oauth/deauthorize"
    env.svc.disconnect("anna")                                          # idempotent


# --------------------------------------------------------------------------- Zuordnung
def summary_of(env):
    return env.hist.get("anna", env.run)


def test_match_hit_ambiguous_none(env):
    s = summary_of(env)
    assert StravaService.match_activity([ACT], s) == (777, False)
    assert StravaService.match_activity([ACT, {**ACT, "id": 778, "start_date": "2026-11-28T10:00:04Z"}], s) == (None, True)
    far = {**ACT, "start_date": "2026-11-28T11:00:00Z"}
    assert StravaService.match_activity([far], s) == (None, False)
    wrong = {**ACT, "elapsed_time": 3600, "distance": 9000.0}
    assert StravaService.match_activity([wrong], s) == (None, False)
    assert StravaService.match_activity([], s) == (None, False) and StravaService.match_activity(None, s) == (None, False)
    best = StravaService.match_activity([{**ACT, "id": 5, "start_date": "2026-11-28T10:01:30Z"}, ACT], s)
    assert best == (777, False)


# --------------------------------------------------------------------------- Texte
def test_build_text_and_merge(env):
    name, block = build_text(summary_of(env))
    assert name.startswith("Test") and "Platzhalter-Insel" in name
    assert block.splitlines()[0] == MARKER
    for part in ("Laufband, virtuelle Strecke", "Insel: Platzhalter-Insel", "Distanz: 0,09 km", "Höhenmeter: 12 m",
                 "Neue Abzeichen: Erster Kilometer"):
        assert part in block, part
    assert "Anna" not in block and "anna" not in block
    assert merge_description("", block) == block and merge_description(None, block) == block
    assert merge_description("Mein Text", block) == f"Mein Text\n\n{block}"
    again = merge_description(f"Mein Text\n\n{block}", block + "\nzweite Zeile")
    assert again.count(MARKER) == 1 and again.startswith("Mein Text\n\n") and again.endswith("zweite Zeile")
    plain = {k: v for k, v in summary_of(env).items() if k not in ("course3d", "badges_earned")}
    name2, block2 = build_text(plain)
    assert name2 == "Test" and block2.splitlines()[1] == "Laufband" and "Abzeichen" not in block2


# --------------------------------------------------------------------------- Nachbearbeitung
def test_post_run_puts_expected_content(env):
    link(env)
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "ok" and info["activity_id"] == 777
    listing = next(c for c in env.fake.calls if c.path == "/api/v3/athlete/activities")
    start = 1795860000      # 2026-11-28T10:00:00Z
    assert int(listing.query["after"]) == start - 600 and int(listing.query["before"]) == start + 600
    (put,) = env.fake.puts()
    assert put.path == "/api/v3/activities/777" and put.auth == f"Bearer {ACCESS}"
    assert put.body["sport_type"] == "VirtualRun" and put.body["trainer"] is True
    assert put.body["name"].startswith("Test") and MARKER in put.body["description"]
    assert "Neue Abzeichen: Erster Kilometer" in put.body["description"]
    assert set(put.body) == {"name", "description", "sport_type", "trainer"}
    s = summary_of(env)["strava"]
    assert s["state"] == "ok" and s["activity_id"] == 777 and s["t"] and s["message"]
    assert ACCESS not in json.dumps(summary_of(env))


def test_post_run_keeps_existing_description_and_is_repeatable(env):
    link(env)
    env.fake.detail = {"id": 777, "description": "Mein eigener Text"}
    env.svc.post_run("anna", env.run)
    first = env.fake.puts()[-1].body["description"]
    assert first.startswith("Mein eigener Text\n\n" + MARKER)
    env.fake.detail = {"id": 777, "description": first}
    env.svc.post_run("anna", env.run)
    second = env.fake.puts()[-1].body["description"]
    assert second == first and second.count(MARKER) == 1


def test_post_run_retries_until_found(env):
    link(env)
    seq = [[], [], [ACT]]
    orig = env.fake.__call__

    def handler(request):
        if request.url.path == "/api/v3/athlete/activities":
            env.fake.activities = seq[min(env.fake.list_calls, len(seq) - 1)]
        return orig(request)
    env.svc.transport = httpx.MockTransport(handler)
    assert env.svc.post_run("anna", env.run)["state"] == "ok"
    assert env.fake.list_calls == 3


def test_post_run_not_found_ambiguous_and_errors(env):
    link(env)
    env.fake.activities = []
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "nicht gefunden" in info["message"] and env.fake.list_calls == 3
    assert not env.fake.puts()
    env.fake.activities = [ACT, {**ACT, "id": 778, "start_date": "2026-11-28T10:00:04Z"}]
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "skipped" and "nicht eindeutig" in info["message"] and not env.fake.puts()
    env.fake.activities = [ACT]
    env.fake.put_status = 500
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "500" in info["message"] and info["activity_id"] == 777
    env.fake.put_status = 403
    assert env.svc.post_run("anna", env.run)["state"] == "failed"


def test_rate_limit_is_later_again_and_stops(env):
    link(env)
    env.fake.list_status = 429
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "429" in info["message"] and "später" in info["message"]
    assert env.fake.list_calls == 1 and not env.fake.puts()             # keine weiteren Versuche
    env.fake.list_status = 200
    env.fake.put_status = 429
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "später" in info["message"]
    with pytest.raises(StravaRateLimited):
        env.svc._check(httpx.Response(429), "x")


def test_network_error_is_failed_not_exception(env):
    link(env)

    def boom(request):
        raise httpx.ConnectError("kein Netz")
    env.svc.transport = httpx.MockTransport(boom)
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "nicht gefunden" in info["message"] and "erreichbar" in info["message"]


def test_only_strava_host_allowed(env):
    with pytest.raises(StravaError):
        env.svc._request("GET", "https://example.invalid/x")
    with pytest.raises(StravaError):
        env.svc._request("GET", "http://www.strava.com/x")


# --------------------------------------------------------------------------- Schalter und Hook
def test_switch_off_does_nothing(env):
    link(env)
    assert env.svc.schedule_post("anna", env.run, auto=True) is None
    env.svc.on_garmin_uploaded("anna", env.run)
    assert env.svc.wait(2) and not env.fake.calls
    assert "strava" not in summary_of(env)


def test_auto_enabled_runs_in_background(env):
    link(env)
    enable(env)
    info = env.svc.schedule_post("anna", env.run, auto=True)
    assert info["state"] == "pending"
    assert env.svc.wait(5)
    assert summary_of(env)["strava"]["state"] == "ok" and len(env.fake.puts()) == 1


def test_auto_without_connection_or_app_is_skipped(env):
    enable(env)
    assert env.svc.schedule_post("anna", env.run, auto=True)["message"] == "Strava-App nicht eingerichtet"
    env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    assert env.svc.schedule_post("anna", env.run, auto=True)["message"] == "Strava nicht verbunden"
    assert summary_of(env)["strava"]["state"] == "skipped" and not env.fake.calls


def test_manual_errors_and_busy(env):
    with pytest.raises(StravaNotConfigured):
        env.svc.schedule_post("anna", env.run)
    env.svc.save_app(CLIENT_ID, CLIENT_SECRET)
    with pytest.raises(StravaNotLinked):
        env.svc.schedule_post("anna", env.run)
    link(env)
    env.svc.schedule_post("anna", env.run)                              # Schalter aus gilt nur für automatisch
    assert env.svc.wait(5) and summary_of(env)["strava"]["state"] == "ok"


def test_garmin_hook_only_after_ok(env, monkeypatch):
    garmin = GarminService(env.data, env.hist, env.users)
    calls = []
    garmin.on_uploaded = lambda u, r: calls.append((u, r))
    for state, expect in (("ok", 1), ("failed", 1), ("duplicate", 1), ("skipped", 1)):
        monkeypatch.setattr(garmin, "upload_run", lambda *a, _s=state, **k: {"state": _s})
        garmin._run_job("anna", env.run, True)
        assert len(calls) == expect, state
    assert calls == [("anna", env.run)]
    garmin.on_uploaded = lambda u, r: 1 / 0
    monkeypatch.setattr(garmin, "upload_run", lambda *a, **k: {"state": "ok"})
    garmin._run_job("anna", env.run, True)                              # Hook-Fehler stört nicht


def test_callback_query_masked_in_logs():
    line = 'GET /api/strava/callback?state=abcDEF123&code=geheimerCode987&scope=read HTTP/1.1" 302'
    out = redact(line)
    assert "geheimerCode987" not in out and "abcDEF123" not in out and "/strava/callback?***" in out


# --------------------------------------------------------------------------- Web-API
@pytest.fixture
def web(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=30.0)
    with TestClient(app, follow_redirects=False) as c:
        st = c.app_state = app.state.app_state
        c.data = tmp_path / "data"
        c.fake = FakeStrava()
        st.strava.transport = httpx.MockTransport(c.fake)
        monkey = pytest.MonkeyPatch()
        monkey.setattr(SV, "LOOKUP_INTERVAL_S", 0.0)
        monkey.setattr(SV, "LOOKUP_ATTEMPTS", 2)
        assert c.post("/api/users", json=USER).status_code == 201
        summary, samples = synthetic_run()
        c.run = st.history.save("anna", "test", START, summary, samples)
        yield c
        monkey.undo()


def web_connect(c):
    r = c.post("/api/users/anna/strava/connect", json={"origin": "http://testserver"})
    assert r.status_code == 200, r.text
    state = parse_qs(urlsplit(r.json()["authorize_url"]).query)["state"][0]
    return c.get("/api/strava/callback", params={"state": state, "code": CODE,
                                                 "scope": "read,activity:read_all,activity:write"})


def test_web_app_credentials_only_hinterlegt(web, caplog):
    caplog.set_level(logging.DEBUG)
    assert web.get("/api/strava/app").json() == {"configured": False, "source": None}
    r = web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    assert r.status_code == 200 and r.json() == {"configured": True, "source": "ui"}
    assert r.headers["cache-control"] == "no-store"
    assert CLIENT_SECRET not in r.text and CLIENT_ID not in r.text
    assert CLIENT_SECRET not in web.get("/api/strava/app").text
    f = web.data / "secrets" / ".strava_app" / "app.json"
    assert mode(f) == 0o600 and mode(f.parent) == 0o700
    assert CLIENT_SECRET not in caplog.text
    assert web.put("/api/strava/app", json={"client_id": "x", "client_secret": CLIENT_SECRET}).status_code == 400
    assert web.put("/api/strava/app", json={"client_id": CLIENT_ID}).status_code == 400
    r = web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": "kurz"})
    assert r.status_code == 400 and "kurz" not in r.text
    assert web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET},
                   headers={"Origin": "https://fremd.example"}).status_code == 403
    assert web.delete("/api/strava/app").json() == {"configured": False, "source": None}
    assert not f.exists()


def test_web_oauth_flow_and_state_checks(web):
    r = web.post("/api/users/anna/strava/connect", json={"origin": "http://testserver"})
    assert r.status_code == 409                                         # App nicht eingerichtet
    web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    assert web.post("/api/users/anna/strava/connect", json={"origin": "http://fremd.example"}).status_code == 400
    assert web.post("/api/users/anna/strava/connect", json={}).status_code == 400
    assert web.post("/api/users/nobody/strava/connect", json={"origin": "http://testserver"}).status_code == 404
    r = web.post("/api/users/anna/strava/connect", json={"origin": "http://testserver"})
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["authorize_url"]).query).items()}
    assert q["redirect_uri"] == "http://testserver/api/strava/callback" and CLIENT_SECRET not in r.text
    state = q["state"]
    for bad in ({"code": CODE}, {"code": CODE, "state": "falsch"}, {"state": state}):
        r = web.get("/api/strava/callback", params=bad)
        assert r.status_code == 400 and CODE not in r.text, bad
    # (der fehlerhafte Aufruf ohne Code hat den gültigen state verbraucht)
    r = web_connect(web)
    assert r.status_code == 302 and r.headers["location"] == "/?strava=ok#/nutzer"
    st = web.get("/api/users/anna/strava").json()
    assert st["connected"] and st["scope_ok"] and st["app"]["configured"] and st["post_enabled"] is False
    assert ACCESS not in json.dumps(st) and web.get("/api/users/anna/strava").headers["cache-control"] == "no-store"
    f = web.data / "secrets" / "anna" / "strava" / "tokens.json"
    assert mode(f) == 0o600
    # state wiederverwenden
    r2 = web.post("/api/users/anna/strava/connect", json={"origin": "http://testserver"})
    state2 = parse_qs(urlsplit(r2.json()["authorize_url"]).query)["state"][0]
    assert web.get("/api/strava/callback", params={"state": state2, "code": CODE}).status_code == 302
    assert web.get("/api/strava/callback", params={"state": state2, "code": CODE}).status_code == 400


def test_web_callback_denied_and_rejected_exchange(web):
    web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    r = web.post("/api/users/anna/strava/connect", json={"origin": "http://testserver"})
    state = parse_qs(urlsplit(r.json()["authorize_url"]).query)["state"][0]
    r = web.get("/api/strava/callback", params={"state": state, "error": "access_denied"})
    assert r.status_code == 302 and r.headers["location"] == "/?strava=denied#/nutzer"
    assert web.get("/api/strava/callback", params={"state": state, "error": "access_denied"}).status_code == 400
    assert not web.get("/api/users/anna/strava").json()["connected"]
    web.fake.token_status = 400
    assert web_connect(web).status_code == 400
    assert not web.get("/api/users/anna/strava").json()["connected"]


def test_web_switch_history_button_and_disconnect(web):
    assert web.post(f"/api/history/anna/{web.run}/strava").status_code == 409        # nicht eingerichtet
    web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    assert web.post(f"/api/history/anna/{web.run}/strava").status_code == 409        # nicht verbunden
    assert web_connect(web).status_code == 302
    assert web.put("/api/users/anna/strava", json={"post_enabled": "ja"}).status_code == 400
    r = web.put("/api/users/anna/strava", json={"post_enabled": True})
    assert r.status_code == 200 and r.json()["post_enabled"] is True
    assert web.get("/api/users/anna").json()["strava"] == {"post_enabled": True}
    u = web.get("/api/users/anna").json()
    del u["strava"]
    assert web.put("/api/users/anna", json=u).status_code == 200                      # ältere Clients: Schalter bleibt
    assert web.get("/api/users/anna").json()["strava"] == {"post_enabled": True}
    r = web.post(f"/api/history/anna/{web.run}/strava")
    assert r.status_code == 202 and r.json()["strava"]["state"] == "pending"
    assert web.app_state.strava.wait(5)
    run = web.get(f"/api/history/anna/{web.run}").json()
    assert run["strava"]["state"] == "ok" and run["strava"]["activity_id"] == 777
    assert [x["strava"] for x in web.get("/api/history/anna").json()] == ["ok"]
    assert web.post("/api/history/anna/20990101_000000_nix/strava").status_code == 404
    r = web.delete("/api/users/anna/strava")
    assert r.status_code == 200 and r.json()["connected"] is False
    assert not (web.data / "secrets" / "anna").exists()
    assert web.fake.calls[-1].path == "/oauth/deauthorize"
    assert web.post(f"/api/history/anna/{web.run}/strava").status_code == 409


def test_web_switch_off_means_no_background_work(web):
    web.put("/api/strava/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    web_connect(web)
    n = len(web.fake.calls)
    web.app_state.strava.on_garmin_uploaded("anna", web.run)
    assert web.app_state.strava.wait(2) and len(web.fake.calls) == n
    assert "strava" not in web.get(f"/api/history/anna/{web.run}").json()


def test_forbidden_shows_strava_reason(env):
    """403 mit Begründung von Strava: Grund erscheint im Status (ohne Geheimnisse), kein weiterer Versuch."""
    link(env)
    env.fake.list_status = 403
    env.fake.list_body = {"message": "Forbidden", "errors": [{"resource": "Application", "field": "", "code": "limited"}]}
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "403" in info["message"]
    assert "Strava: Forbidden; Application//limited" in info["message"]


def test_inactive_application_is_named_and_needs_no_reconnect(env):
    link(env)
    env.fake.list_status = 403
    env.fake.list_body = {"message": "Forbidden", "errors": [{"resource": "Application", "field": "Status",
                                                              "code": "Inactive"}]}
    info = env.svc.post_run("anna", env.run)
    assert info["state"] == "failed" and "inaktiv" in info["message"] and "neu verbinden hilft nicht" in info["message"]
    assert env.svc.status("anna")["needs_reconnect"] is False
