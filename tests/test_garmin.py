# SPDX-License-Identifier: EUPL-1.2
"""Garmin-Anbindung ohne Netzwerk: garminconnect ist gemockt, Fit File Faker läuft echt (wenn installiert)."""

import importlib.util
import json
import logging
import os
import stat
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest
from fitdata import START, synthetic_run

import myrun_training.fit.garmin as G
from myrun_training.fit.garmin import (GarminBusy, GarminError, GarminNotLinked, GarminService, GarminUnavailable,
                                       redact, register_secret, unregister_secret)
from myrun_training.history import HistoryStore
from myrun_training.users import UserProfile, UserStore

PASSWORD = "Geheim-Passwort-4711!"
EMAIL = "laeufer.test@example.invalid"
MFA_CODE = "123456"


class AuthErr(Exception):
    pass


class ConnErr(Exception):
    response = None


class TooMany(Exception):
    pass


class FakeClient:
    def __init__(self, owner):
        self.owner = owner

    def dump(self, path):
        """Wie die Bibliothek: Token als garmin_tokens.json; hier bewusst mit lockeren Rechten (der Dienst muss sie korrigieren)."""
        os.makedirs(path, exist_ok=True)
        os.chmod(path, 0o755)
        f = os.path.join(path, "garmin_tokens.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"di_token": "tok-" + "x" * 40, "di_refresh_token": "ref-" + "y" * 40, "di_client_id": "c"}, fh)
        os.chmod(f, 0o644)


class FakeGarmin:
    """Verhalten wird über FakeGarmin.cfg gesteuert."""
    cfg: dict = {}
    created: list = []
    images: list = []
    deleted: list = []
    lookups: int = 0

    def __init__(self, email=None, password=None, is_cn=False, prompt_mfa=None, return_on_mfa=False, **kw):
        self.username, self.password, self.return_on_mfa = email, password, return_on_mfa
        self.client = FakeClient(self)
        self.mfa_ok = False
        FakeGarmin.created.append(self)

    def login(self, tokenstore=None):
        logging.getLogger("garminconnect").warning("login versucht für %s mit Passwort %s", self.username, self.password)
        if self.username is None:                       # Anmeldung mit gespeichertem Token
            f = os.path.join(tokenstore or "", "garmin_tokens.json")
            if FakeGarmin.cfg.get("token_rejected") or not os.path.isfile(f):
                raise AuthErr("Username and password are required")
            return None, None
        if self.password != PASSWORD:
            raise AuthErr(f"401 Unauthorized für {self.username} / {self.password}")
        if FakeGarmin.cfg.get("rate_limit"):
            raise TooMany("429")
        if FakeGarmin.cfg.get("mfa"):
            return "needs_mfa", {"cookies": []}
        return None, None

    def resume_login(self, state, code):
        if code != MFA_CODE:
            raise AuthErr(f"MFA falsch für {self.password}")
        return None, None

    def upload_activity(self, path):
        assert path.endswith("activity_garmin.fit") and os.path.isfile(path)
        if FakeGarmin.cfg.get("block"):
            FakeGarmin.cfg["entered"].set()
            FakeGarmin.cfg["block"].wait(10)
        kind = FakeGarmin.cfg.get("upload", "ok")
        if kind == "409":
            e = ConnErr("API Error 409 - Duplicate Activity")
            e.response = SimpleNamespace(status_code=409)
            raise e
        if kind == "202dup":
            return SimpleNamespace(status_code=202, json=lambda: {"detailedImportResult": {
                "failures": [{"messages": [{"code": 202, "content": "Duplicate Activity."}]}], "successes": []}})
        if kind == "net":
            raise ConnectionError(f"Netzwerk: {self.password} {self.username} nicht erreichbar")
        if kind == "auth":
            raise AuthErr("401")
        if kind == "429":
            raise TooMany("429")
        if kind == "dict":                              # wie garminconnect 0.3.21: geparstes JSON statt Response
            return {"detailedImportResult": {"successes": [{"internalId": 4711, "externalId": "x"}], "failures": []}}
        if kind == "noid":                              # Garmin verarbeitet noch: keine ID in der Antwort
            return {"detailedImportResult": {"uploadId": 5, "successes": [], "failures": []}}
        return SimpleNamespace(status_code=202, json=lambda: {"detailedImportResult": {"successes": [{"internalId": 1}],
                                                                                         "failures": []}})

    def get_activities(self, start=0, limit=20, **kw):
        """Liste der letzten Aktivitäten; cfg["activities"] ist eine Liste je Aufruf (letzte wird wiederholt)."""
        FakeGarmin.lookups += 1
        seq = FakeGarmin.cfg.get("activities") or [[]]
        return seq[min(FakeGarmin.lookups, len(seq)) - 1]

    def upload_activity_image(self, activity_id, path):
        assert os.path.isfile(path) and path.endswith(".png")
        FakeGarmin.images.append((activity_id, os.path.basename(path)))
        if FakeGarmin.cfg.get("image_fail") == "all" or (
                FakeGarmin.cfg.get("image_fail") == "second" and len(FakeGarmin.images) % 2 == 0):
            raise ConnErr(f"Bild abgelehnt {self.password}")
        return {"imageId": f"00000000-0000-0000-0000-{len(FakeGarmin.images):012d}", "url": "x"}

    def delete_activity_image(self, activity_id, image_id):
        FakeGarmin.deleted.append((activity_id, image_id))


FAKE_GC = SimpleNamespace(Garmin=FakeGarmin, GarminConnectAuthenticationError=AuthErr,
                          GarminConnectConnectionError=ConnErr, GarminConnectTooManyRequestsError=TooMany)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "_gc", lambda: FAKE_GC)
    monkeypatch.delenv("GARMINTOKENS", raising=False)
    FakeGarmin.cfg = {}
    FakeGarmin.created = []
    FakeGarmin.images = []
    FakeGarmin.deleted = []
    FakeGarmin.lookups = 0
    monkeypatch.setattr(G, "LOOKUP_INTERVAL_S", 0.0)         # Nachschlagen ohne echtes Warten
    data = tmp_path / "data"
    users, hist = UserStore(data), HistoryStore(data)
    users.save(UserProfile(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}))
    svc = GarminService(data, hist, users, software_version="0.1.0")
    summary, samples = synthetic_run()
    rid = hist.save("anna", "test", START, summary, samples)
    hist.export_fit("anna", rid, None, "0.1.0")
    return SimpleNamespace(data=data, users=users, hist=hist, svc=svc, run=rid)


def mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


def secrets_in_tree(root, *needles):
    """Alle Dateien unter root (binär) nach Zeichenketten durchsuchen; liefert Fundstellen."""
    hits = []
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            raw = open(p, "rb").read()
            for n in needles:
                if n.encode() in raw:
                    hits.append((p, n))
    return hits


def linked(env):
    FakeGarmin.cfg = {}
    assert env.svc.login("anna", EMAIL, PASSWORD) == {"state": "ok"}


# --------------------------------------------------------------------------- Log-Schutz
def test_redact_helpers():
    register_secret("Sehr-Geheim")
    try:
        t = redact("x Sehr-Geheim y password=abc12345 token: eyJhbGciOi.eyJzdWIiOiIx.sig Authorization Bearer ABCDEFGH123")
        assert "Sehr-Geheim" not in t and "abc12345" not in t and "eyJhbGciOi" not in t and "ABCDEFGH123" not in t
        assert redact("Token gespeichert") == "Token gespeichert"
    finally:
        unregister_secret("Sehr-Geheim")
    assert redact("Sehr-Geheim") == "Sehr-Geheim"


# --------------------------------------------------------------------------- Anmeldung
def test_login_stores_only_token_with_strict_permissions(env, caplog):
    caplog.set_level(logging.DEBUG)
    linked(env)
    root = env.data / "secrets"
    d = root / "anna" / "garmin"
    assert (d / "garmin_tokens.json").is_file()
    assert mode(root) == mode(root / "anna") == mode(d) == 0o700
    assert mode(d / "garmin_tokens.json") == 0o600
    assert not any(f.name.endswith(".tmp") for f in d.iterdir())
    st = env.svc.status("anna")
    assert st["linked"] is True and st["needs_relogin"] is False and st["login_at"]
    blob = json.dumps(st)
    assert "tok-" not in blob and EMAIL not in blob and PASSWORD not in blob
    # Passwort und E-Mail stehen nirgends unter data_dir und in keinem Log
    assert secrets_in_tree(env.data, PASSWORD, EMAIL) == []
    assert PASSWORD not in caplog.text and EMAIL not in caplog.text
    assert "login versucht" in caplog.text                  # die Logzeile der Attrappe kam an, aber bereinigt
    assert FakeGarmin.created[-1].password is None          # auch im Client-Objekt entfernt


def test_wrong_password_and_errors_leak_nothing(env, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(GarminError) as ei:
        env.svc.login("anna", EMAIL, "pw-xyz-wrong")
    assert "abgelehnt" in str(ei.value) and "pw-xyz-wrong" not in str(ei.value)
    assert not env.svc.linked("anna")
    FakeGarmin.cfg = {"rate_limit": True}
    with pytest.raises(GarminError) as ei:
        env.svc.login("anna", EMAIL, PASSWORD)
    assert ei.value.http_status == 429
    assert PASSWORD not in str(ei.value) and PASSWORD not in caplog.text and EMAIL not in caplog.text
    for bad in (("", PASSWORD), (EMAIL, ""), (None, "x"), (EMAIL, "a\nb")):
        with pytest.raises(GarminError):
            env.svc.login("anna", *bad)
    with pytest.raises(Exception):
        env.svc.login("nobody", EMAIL, PASSWORD)


def test_garmintokens_env_is_refused(env, monkeypatch):
    monkeypatch.setenv("GARMINTOKENS", "/irgendwo")
    with pytest.raises(GarminError, match="GARMINTOKENS"):
        env.svc.login("anna", EMAIL, PASSWORD)


def test_mfa_flow_wrong_code_then_right(env, caplog):
    caplog.set_level(logging.DEBUG)
    FakeGarmin.cfg = {"mfa": True}
    r = env.svc.login("anna", EMAIL, PASSWORD)
    assert r["state"] == "needs_mfa" and r["mfa_id"]
    assert not env.svc.linked("anna") and env.svc.status("anna")["mfa_pending"]
    with pytest.raises(GarminError):
        env.svc.submit_mfa("anna", r["mfa_id"], "000000")
    # Passwort bleibt im Speicher, aber nie im Log
    assert PASSWORD not in caplog.text
    with pytest.raises(GarminError):                        # falscher Nutzer / falsche ID
        env.svc.submit_mfa("anna", "gibtsnicht", MFA_CODE)
    assert env.svc.submit_mfa("anna", r["mfa_id"], MFA_CODE) == {"state": "ok"}
    assert env.svc.linked("anna") and mode(env.data / "secrets/anna/garmin/garmin_tokens.json") == 0o600
    assert not env.svc.status("anna")["mfa_pending"]
    assert FakeGarmin.created[-1].password is None
    assert secrets_in_tree(env.data, PASSWORD, EMAIL, MFA_CODE) == []
    assert PASSWORD not in caplog.text and EMAIL not in caplog.text
    with pytest.raises(GarminError):                        # Vorgang ist verbraucht
        env.svc.submit_mfa("anna", r["mfa_id"], MFA_CODE)


def test_mfa_expires_after_ten_minutes_and_after_three_attempts(env, monkeypatch):
    FakeGarmin.cfg = {"mfa": True}
    r = env.svc.login("anna", EMAIL, PASSWORD)
    client = FakeGarmin.created[-1]
    now = G.time.monotonic()
    monkeypatch.setattr(G.time, "monotonic", lambda: now + G.MFA_TTL_S + 1)
    with pytest.raises(GarminError, match="Kein offener"):
        env.svc.submit_mfa("anna", r["mfa_id"], MFA_CODE)
    assert client.password is None                          # nach Ablauf verworfen
    monkeypatch.undo()
    monkeypatch.setattr(G, "_gc", lambda: FAKE_GC)
    r = env.svc.login("anna", EMAIL, PASSWORD)
    for _ in range(G.MFA_MAX_ATTEMPTS):
        with pytest.raises(GarminError):
            env.svc.submit_mfa("anna", r["mfa_id"], "999999")
    with pytest.raises(GarminError, match="Kein offener"):
        env.svc.submit_mfa("anna", r["mfa_id"], MFA_CODE)


def test_only_one_pending_login_per_user(env):
    FakeGarmin.cfg = {"mfa": True}
    r1 = env.svc.login("anna", EMAIL, PASSWORD)
    r2 = env.svc.login("anna", EMAIL, PASSWORD)
    assert r1["mfa_id"] != r2["mfa_id"]
    with pytest.raises(GarminError):
        env.svc.submit_mfa("anna", r1["mfa_id"], MFA_CODE)
    assert env.svc.submit_mfa("anna", r2["mfa_id"], MFA_CODE)["state"] == "ok"


def test_logout_deletes_token(env):
    linked(env)
    env.svc.logout("anna")
    assert not env.svc.linked("anna")
    assert not (env.data / "secrets/anna/garmin/garmin_tokens.json").exists()
    assert env.svc.status("anna")["linked"] is False
    env.svc.logout("anna")                                  # zweimal ist unkritisch


def test_symlinks_are_refused(env, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (env.data / "secrets").mkdir(parents=True)
    os.symlink(target, env.data / "secrets" / "anna")
    with pytest.raises(GarminError, match="Symlink"):
        env.svc.login("anna", EMAIL, PASSWORD)
    assert list(target.iterdir()) == []                     # nichts in das Ziel geschrieben
    os.unlink(env.data / "secrets" / "anna")
    linked(env)
    f = env.data / "secrets/anna/garmin/garmin_tokens.json"
    f.unlink()
    os.symlink(tmp_path / "fremd.json", f)
    assert env.svc.linked("anna") is False
    with pytest.raises(GarminError, match="keine normale Datei"):
        env.svc._secure_files("anna")


def test_real_library_writes_700_600_and_service_accepts_it(env, tmp_path):
    gc = pytest.importorskip("garminconnect")
    g = gc.Garmin()
    g.client.di_token, g.client.di_refresh_token, g.client.di_client_id = "t" * 30, "r" * 30, "cid"
    d = env.svc._ensure_dir("anna")
    g.client.dump(str(d))
    env.svc._secure_files("anna")
    assert mode(d) == 0o700 and mode(d / "garmin_tokens.json") == 0o600
    assert env.svc.linked("anna")


# --------------------------------------------------------------------------- Fit File Faker
needs_fff = pytest.mark.skipif(importlib.util.find_spec("fit_file_faker") is None,
                               reason="fit-file-faker nicht installiert (Python >= 3.12, Extra garmin)")


@needs_fff
def test_devices_come_from_fff(env):
    devs = G.list_devices(env.data)
    names = {d["name"] for d in devs}
    assert "Forerunner 965" in names and "Edge 830" in names and "Fenix 7" in names
    assert devs[0]["category"] == "multisport_watch"        # Uhren zuerst
    assert len(G.list_devices(env.data, show_all=True)) > len(devs) or len(devs) >= 40
    d = G.resolve_device(env.data, "")
    assert d["name"] == "Forerunner 965" and d["product_id"] == G.DEFAULT_DEVICE_ID
    assert G.resolve_device(env.data, "3122")["name"] == "Edge 830"
    assert G.resolve_device(env.data, "EDGE_830")["product_id"] == 3122
    with pytest.raises(GarminError):
        G.resolve_device(env.data, "NICHT_VORHANDEN")
    with pytest.raises(GarminError):
        G.resolve_device(env.data, "99999999")


@needs_fff
def test_fff_rewrite_manufacturer_device_and_serial(env):
    import fitdecode
    u = env.users.get("anna")
    u.garmin.device, u.garmin.serial_number = "4315", 3_333_333_333
    env.users.save(u)
    path = env.svc.build_garmin_fit("anna", env.run)
    assert path.name == "activity_garmin.fit"
    seen = {}
    with fitdecode.FitReader(str(path)) as r:
        for f in r:
            if f.frame_type == fitdecode.FIT_FRAME_DATA and f.name in ("file_id", "device_info", "session", "record"):
                seen.setdefault(f.name, []).append({x.name: x.value for x in f.fields})
    fid = seen["file_id"][0]
    assert fid["manufacturer"] == "garmin" and fid["garmin_product"] == "fr965"
    assert fid["serial_number"] == 3_333_333_333
    creator = [d for d in seen["device_info"] if d.get("device_index") in ("creator", 0)][0]
    assert creator["manufacturer"] == "garmin" and creator["serial_number"] == 3_333_333_333
    assert len(seen["record"]) == 120 and seen["session"][0]["sub_sport"] == "treadmill"   # Daten unverändert
    assert env.hist.files("anna", env.run)["garmin_fit"] is True
    # Original bleibt unverändert (development)
    with fitdecode.FitReader(str(env.hist.fit_path("anna", env.run))) as r:
        first = next(f for f in r if f.frame_type == fitdecode.FIT_FRAME_DATA)
        assert first.get_value("manufacturer") == "development"
    # garmin-fit-sdk akzeptiert auch die umgeschriebene Datei
    sdk = pytest.importorskip("garmin_fit_sdk")
    dec = sdk.Decoder(sdk.Stream.from_file(str(path)))
    assert dec.is_fit() and dec.check_integrity()


@needs_fff
def test_fff_creates_missing_activity_fit(env):
    (env.data / "history/anna" / env.run / "activity.fit").unlink()
    env.svc.build_garmin_fit("anna", env.run)
    assert env.hist.files("anna", env.run) == {"fit": True, "garmin_fit": True, "overview_png": False, "charts_png": False}


@needs_fff
def test_fff_import_keeps_home_clean(tmp_path):
    """Der Import legt sein Konfigurationsverzeichnis unter <data_dir>/fff/ an, nicht im Home des Nutzers."""
    home, data = tmp_path / "home", tmp_path / "data"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
    env["HOME"] = str(home)
    code = ("import sys; from myrun_training.fit.garmin import _fff; _fff(sys.argv[1]); "
            "import os; print(os.environ.get('XDG_CONFIG_HOME'))")
    r = subprocess.run([sys.executable, "-I", "-c", code, str(data)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "None"                       # Umgebung zurückgesetzt
    assert list(home.rglob("*")) == []
    assert (data / "fff" / "config").is_dir()
    cfgs = list((data / "fff").rglob(".config.json"))
    assert all(p.read_text() == "" for p in cfgs)           # keine Konfiguration, keine Zugangsdaten


# --------------------------------------------------------------------------- Upload
def upload(env, auto=False):
    env.svc.schedule_upload("anna", env.run, auto=auto)
    assert env.svc.wait(30)
    return env.hist.get("anna", env.run)["upload"]


@needs_fff
def test_upload_ok_records_status(env, caplog):
    caplog.set_level(logging.DEBUG)
    linked(env)
    up = upload(env)
    assert up["state"] == "ok" and up["t"] and "hochgeladen" in up["message"]
    assert env.svc.upload_info("anna", env.run)["state"] == "ok"
    assert env.hist.list("anna")[0]["upload"] == "ok"
    assert env.hist.files("anna", env.run)["garmin_fit"]
    assert PASSWORD not in caplog.text and EMAIL not in caplog.text
    assert secrets_in_tree(env.data, PASSWORD, EMAIL) == []
    assert upload(env)["state"] == "ok"                     # wiederholbar


@pytest.mark.parametrize("kind,state", [("409", "duplicate"), ("202dup", "duplicate"), ("net", "failed"),
                                        ("429", "failed"), ("auth", "failed")])
@needs_fff
def test_upload_outcomes(env, caplog, kind, state):
    caplog.set_level(logging.DEBUG)
    linked(env)
    FakeGarmin.cfg = {"upload": kind}
    up = upload(env)
    assert up["state"] == state
    assert PASSWORD not in json.dumps(up) + caplog.text and EMAIL not in json.dumps(up) + caplog.text
    if kind == "409":
        assert "bereits vorhanden" in up["message"]
    if kind == "net":
        assert "später erneut" in up["message"] and "ConnectionError" in up["message"]
    if kind == "auth":
        assert "neu anmelden" in up["message"]
        assert env.svc.status("anna")["needs_relogin"] is True
    assert env.svc.linked("anna")                           # Token bleibt auch bei Fehlern erhalten
    assert (env.data / "history/anna" / env.run / "activity.fit").is_file()      # FIT bleibt immer lokal


@needs_fff
def test_token_rejected_marks_relogin(env):
    linked(env)
    FakeGarmin.cfg = {"token_rejected": True}
    up = upload(env)
    assert up["state"] == "failed" and "neu anmelden" in up["message"]
    assert env.svc.status("anna")["needs_relogin"] is True
    FakeGarmin.cfg = {}
    linked(env)                                             # Neuanmeldung setzt die Marke zurück
    assert env.svc.status("anna")["needs_relogin"] is False


@needs_fff
def test_manual_upload_preconditions(env):
    with pytest.raises(GarminNotLinked):
        env.svc.schedule_upload("anna", env.run)
    with pytest.raises(Exception):
        env.svc.schedule_upload("anna", "20200101_000000_gibtsnicht")


@needs_fff
def test_auto_upload_rules(env):
    u = env.users.get("anna")
    env.svc.on_run_saved(u, env.run)                        # Auto-Upload aus: nichts passiert
    assert env.svc.wait(5) and "upload" not in env.hist.get("anna", env.run)
    u.garmin.upload_enabled = True
    env.svc.on_run_saved(u, env.run)                        # an, aber nicht angemeldet: übersprungen
    assert env.svc.wait(10)
    up = env.hist.get("anna", env.run)["upload"]
    assert up["state"] == "skipped" and "nicht angemeldet" in up["message"]
    linked(env)
    env.svc.on_run_saved(u, env.run)
    assert env.svc.wait(30)
    assert env.hist.get("anna", env.run)["upload"]["state"] == "ok"
    # zu kurzer Lauf: kein Auto-Upload
    s, smp = synthetic_run(run_a_s=5, pause_s=0, run_b_s=5)
    s["totals"].update(elapsed_s=10, distance_m=8.0)
    rid = env.hist.save("anna", "kurz", START.replace(hour=11), s, smp)
    env.svc.on_run_saved(u, rid)
    assert env.svc.wait(10)
    assert env.hist.get("anna", rid)["upload"]["state"] == "skipped"


@needs_fff
def test_upload_runs_in_background_and_blocks_nothing(env):
    linked(env)
    FakeGarmin.cfg = {"block": threading.Event(), "entered": threading.Event()}
    info = env.svc.schedule_upload("anna", env.run)         # kehrt sofort zurück
    assert info["state"] == "pending"
    assert FakeGarmin.cfg["entered"].wait(15)
    assert env.svc.upload_info("anna", env.run)["state"] == "pending"
    with pytest.raises(GarminBusy):
        env.svc.schedule_upload("anna", env.run)
    assert env.svc.wait(0.2) is False
    FakeGarmin.cfg["block"].set()
    assert env.svc.wait(30)
    assert env.hist.get("anna", env.run)["upload"]["state"] == "ok"


def test_missing_packages_give_clear_message(env, monkeypatch):
    linked(env)
    monkeypatch.setattr(G, "packages_status", lambda: {"fit_file_faker": False, "garminconnect": True,
                                                       "python": "3.11", "python_ok": False})
    with pytest.raises(GarminUnavailable, match="3.12"):
        env.svc.schedule_upload("anna", env.run)
    monkeypatch.undo()
    monkeypatch.setattr(G, "_gc", lambda: FAKE_GC)
    monkeypatch.setattr(G, "_fff_cache", None)
    monkeypatch.setitem(sys.modules, "fit_file_faker.config", None)     # Import schlägt fehl
    with pytest.raises(GarminUnavailable, match="fit-file-faker"):
        env.svc.build_garmin_fit("anna", env.run)


def test_real_garminconnect_missing_message(monkeypatch):
    monkeypatch.setitem(sys.modules, "garminconnect", None)
    with pytest.raises(GarminUnavailable, match="garminconnect"):
        G._gc()


def test_log_factory_keeps_args_untouched_without_secrets():
    """uvicorn wertet die Argumente des Access-Logs selbst aus: ohne Geheimnis dürfen sie nicht verändert werden."""
    G.install_log_redaction()
    rec = logging.getLogger("x").makeRecord("x", 20, "f", 1, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "GET", "/", "1.1", 200), None)
    assert rec.args == ("1.2.3.4:5", "GET", "/", "1.1", 200) and rec.getMessage().endswith("200")
    register_secret("xyz-geheim")
    try:
        rec = logging.getLogger("x").makeRecord("x", 20, "f", 1, "pw %s", ("xyz-geheim",), None)
        assert rec.getMessage() == "pw ***"
    finally:
        unregister_secret("xyz-geheim")


# --------------------------------------------------------------------------- Bilder an der Aktivität
def with_images(env, kind="ok"):
    env.hist.make_images("anna", env.run, "Anna", None)
    FakeGarmin.cfg = {"upload": kind}
    return upload(env)


@pytest.mark.parametrize("kind", ["ok", "dict"])
@needs_fff
def test_upload_attaches_both_images(env, kind):
    linked(env)
    FakeGarmin.cfg = {"upload": kind}
    up = with_images(env, kind)
    aid = 1 if kind == "ok" else 4711
    assert up["state"] == "ok" and up["activity_id"] == aid
    assert up["images"]["state"] == "ok" and up["images"]["count"] == 2 and len(up["images"]["ids"]) == 2
    assert FakeGarmin.images == [(aid, "overview.png"), (aid, "charts.png")]


@needs_fff
def test_images_are_rendered_when_missing(env):
    linked(env)
    up = upload(env)                                         # Bilder lagen noch nicht vor: werden nachträglich erzeugt
    assert up["images"]["state"] == "ok" and env.hist.files("anna", env.run)["overview_png"]


@needs_fff
def test_no_images_on_duplicate_or_missing_id_or_setting_off(env):
    linked(env)
    FakeGarmin.cfg = {"upload": "409"}
    assert upload(env)["state"] == "duplicate" and FakeGarmin.images == []
    FakeGarmin.cfg = {"upload": "202dup"}
    assert "images" not in upload(env) and FakeGarmin.images == []
    FakeGarmin.cfg = {"upload": "noid"}
    up = upload(env)
    assert up["state"] == "ok" and "activity_id" not in up
    assert up["images"]["state"] == "skipped" and "noch nicht bereitgestellt" in up["images"]["message"] and FakeGarmin.images == []
    u = env.users.get("anna")
    u.garmin.upload_images = False
    env.users.save(u)
    FakeGarmin.cfg = {"upload": "ok"}
    up = upload(env)
    assert up["state"] == "ok" and "images" not in up and FakeGarmin.images == []


@pytest.mark.parametrize("fail,count", [("all", 0), ("second", 1)])
@needs_fff
def test_image_failure_keeps_upload_ok(env, caplog, fail, count):
    caplog.set_level(logging.DEBUG)
    linked(env)
    FakeGarmin.cfg = {"upload": "ok", "image_fail": fail}
    up = upload(env)
    assert up["state"] == "ok" and up["images"]["state"] == "failed" and up["images"]["count"] == count
    assert env.hist.list("anna")[0]["upload"] == "ok"
    assert PASSWORD not in json.dumps(up) + caplog.text


@needs_fff
def test_reattach_images_replaces_old_ones(env):
    linked(env)
    with pytest.raises(GarminError, match="keine Garmin-Aktivität"):
        env.svc.schedule_images("anna", env.run)             # noch nie hochgeladen
    FakeGarmin.cfg = {"upload": "dict"}
    first = upload(env)["images"]["ids"]
    FakeGarmin.images.clear()
    FakeGarmin.cfg = {}
    env.svc.schedule_images("anna", env.run)
    assert env.svc.wait(30)
    up = env.hist.get("anna", env.run)["upload"]
    assert up["state"] == "ok" and up["activity_id"] == 4711 and up["images"]["state"] == "ok"
    assert [d[1] for d in FakeGarmin.deleted] == first and len(FakeGarmin.images) == 2


# --------------------------------------------------------------------------- Aktivitäts-ID nachschlagen
def act(aid, start="2026-11-28 10:00:05", duration=118.0, distance=90.0):
    return {"activityId": aid, "startTimeGMT": start, "duration": duration, "distance": distance}


@needs_fff
def test_lookup_finds_id_after_third_attempt(env, caplog):
    caplog.set_level(logging.DEBUG)
    linked(env)
    FakeGarmin.cfg = {"upload": "noid", "activities": [[], [act(1, "2026-11-28 08:00:00")], [act(777)]]}
    up = upload(env)
    assert FakeGarmin.lookups == 3
    assert up["state"] == "ok" and up["activity_id"] == 777 and up["images"]["state"] == "ok"
    assert FakeGarmin.images == [(777, "overview.png"), (777, "charts.png")]
    assert "777" not in caplog.text and PASSWORD not in caplog.text


@needs_fff
def test_lookup_without_match_skips_with_hint(env):
    linked(env)
    FakeGarmin.cfg = {"upload": "noid", "activities": [[act(5, distance=5000.0, duration=3600.0)]]}
    up = upload(env)
    assert FakeGarmin.lookups == G.LOOKUP_ATTEMPTS
    assert up["state"] == "ok" and "activity_id" not in up and FakeGarmin.images == []
    assert up["images"]["state"] == "skipped" and "Bilder erneut anhängen" in up["images"]["message"]


def test_match_rules(env):
    summary = env.hist.get("anna", env.run)
    m = GarminService.match_activity
    assert m([act(1), act(2, "2026-11-28 10:01:30", 119.0, 91.0)], summary) == (1, False)    # beste Startzeit
    assert m([act(2, "2026-11-28 10:01:30"), act(1, "2026-11-28 10:00:02")], summary) == (1, False)
    assert m([act(1, "2026-11-28 10:02:10")], summary) == (None, False)                      # Start > 2 min daneben
    assert m([act(1, "2026-11-28 09:57:50")], summary) == (None, False)
    assert m([act(1, distance=5000.0, duration=3600.0)], summary) == (None, False)          # Größen unplausibel
    assert m([act(1, duration=3600.0)], summary) == (1, False)                               # Distanz allein genügt
    assert m([{"activityId": 1, "startTimeGMT": "2026-11-28 10:00:00"}], summary) == (None, False)
    assert m([act(1), act(2)], summary) == (None, True)                                      # nicht eindeutig
    assert m({"activities": [act(3)]}, summary) == (3, False)
    assert m([act(True), act("x"), "kaputt", {}], summary) == (None, False)
    assert m(None, summary) == (None, False)


@needs_fff
def test_reattach_looks_up_missing_id(env):
    linked(env)
    FakeGarmin.cfg = {"upload": "noid"}
    up = upload(env)
    assert up["state"] == "ok" and "activity_id" not in up and up["images"]["state"] == "skipped"
    FakeGarmin.cfg = {"activities": [[act(4242)]]}
    FakeGarmin.lookups = 0
    env.svc.schedule_images("anna", env.run)                 # früher abgelehnt, jetzt: nachschlagen
    assert env.svc.wait(30)
    up = env.hist.get("anna", env.run)["upload"]
    assert up["activity_id"] == 4242 and up["images"]["state"] == "ok" and up["images"]["count"] == 2
    assert FakeGarmin.images == [(4242, "overview.png"), (4242, "charts.png")]
    # weiterhin nichts gefunden: übersprungen mit Hinweis, Upload bleibt ok
    env.hist.update_summary("anna", env.run, {"upload": {"state": "ok", "message": "x"}})
    env.svc._info.clear()
    FakeGarmin.cfg = {"activities": [[]]}
    env.svc.schedule_images("anna", env.run)
    assert env.svc.wait(30)
    up = env.hist.get("anna", env.run)["upload"]
    assert up["state"] == "ok" and "activity_id" not in up and up["images"]["state"] == "skipped"
