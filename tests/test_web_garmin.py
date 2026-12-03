# SPDX-License-Identifier: EUPL-1.2
"""Web-API für FIT-Export, Garmin-Anmeldung und Upload (garminconnect gemockt, kein Netzwerk)."""

import json
import logging
import os

import pytest
from fastapi.testclient import TestClient
from test_garmin import (EMAIL, FAKE_GC, MFA_CODE, PASSWORD, FakeGarmin, mode, secrets_in_tree)
from test_web import USER, make_config, wait, wk

import myrun_training.fit.garmin as G
from myrun_training.web.app import create_app

pytest.importorskip("fit_file_faker")
fitdecode = pytest.importorskip("fitdecode")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "_gc", lambda: FAKE_GC)
    monkeypatch.delenv("GARMINTOKENS", raising=False)
    FakeGarmin.cfg, FakeGarmin.created = {}, []
    app = create_app(make_config(tmp_path), sim=True, time_scale=30.0)
    with TestClient(app) as c:
        c.app_state = app.state.app_state
        c.data = tmp_path / "data"
        assert c.post("/api/users", json=USER).status_code == 201
        yield c


def login(c, password=PASSWORD):
    return c.post("/api/users/anna/garmin/login", json={"email": EMAIL, "password": password})


def run_training(c, wid="fit30"):
    w = wk(wid, dur=30)
    assert c.post("/api/workouts", json=w).status_code in (201, 409)
    r = c.post("/api/training/load", json={"user": "anna", "workout": wid})
    assert r.status_code == 200, r.text
    assert c.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: c.get("/api/training").json()["state"] in ("finished", "aborted"), timeout=60, what="Ende")
    snap = c.get("/api/training").json()
    assert snap["state"] == "finished" and snap["run_id"]
    return snap["run_id"]


def test_status_settings_and_no_store(client):
    r = client.get("/api/users/anna/garmin")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["linked"] is False and d["upload_enabled"] is False and d["device_name"] == "Forerunner 965"
    assert d["packages"]["python_ok"] is True and d["effective_serial"] >= 1_000_000_000
    r = client.put("/api/users/anna/garmin", json={"upload_enabled": True, "device": "3122", "serial_number": "3000000001"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["upload_enabled"] is True and d["device_name"] == "Edge 830" and d["serial_number"] == 3000000001
    assert client.get("/api/users/anna").json()["garmin"] == {"upload_enabled": True, "device": "3122",
                                                              "serial_number": 3000000001, "upload_images": True}
    for bad in ({"upload_enabled": "ja"}, {"device": "GIBTS_NICHT"}, {"device": "x" * 70},
                {"serial_number": 12}, {"serial_number": 1.5}, {"serial_number": 99999999999}):
        assert client.put("/api/users/anna/garmin", json=bad).status_code == 400, bad
    assert client.put("/api/users/anna/garmin", json={"serial_number": None, "device": ""}).json()["serial_number"] is None
    assert client.get("/api/users/nobody/garmin").status_code == 404
    assert client.put("/api/users/nobody/garmin", json={}).status_code == 404


def test_devices_list(client):
    r = client.get("/api/garmin/devices")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    names = [d["name"] for d in r.json()["devices"]]
    assert "Forerunner 965" in names and r.json()["devices"][0]["category"] == "multisport_watch"
    assert len(client.get("/api/garmin/devices?all=1").json()["devices"]) >= len(names)


def test_login_never_returns_or_stores_password(client, caplog):
    caplog.set_level(logging.DEBUG)
    r = login(client)
    assert r.status_code == 200 and r.json() == {"state": "ok"} and r.headers["cache-control"] == "no-store"
    assert PASSWORD not in r.text and EMAIL not in r.text
    st = client.get("/api/users/anna/garmin")
    assert st.json()["linked"] is True and st.json()["login_at"]
    assert PASSWORD not in st.text and "tok-" not in st.text and EMAIL not in st.text
    assert "email" not in json.dumps(client.get("/api/users/anna").json())
    assert secrets_in_tree(client.data, PASSWORD, EMAIL) == []
    assert PASSWORD not in caplog.text and EMAIL not in caplog.text
    assert mode(client.data / "secrets/anna/garmin/garmin_tokens.json") == 0o600
    assert mode(client.data / "secrets/anna/garmin") == 0o700
    assert client.delete("/api/users/anna/garmin/login").json()["linked"] is False
    assert not (client.data / "secrets/anna/garmin/garmin_tokens.json").exists()


def test_login_errors(client, caplog):
    caplog.set_level(logging.DEBUG)
    r = login(client, "pw-xyz-wrong")
    assert r.status_code == 400 and "pw-xyz-wrong" not in r.text and "abgelehnt" in r.json()["detail"]
    FakeGarmin.cfg = {"rate_limit": True}
    assert login(client).status_code == 429
    FakeGarmin.cfg = {}
    for body in ({}, {"email": EMAIL}, {"email": 1, "password": 2}, {"email": EMAIL, "password": ""}):
        assert client.post("/api/users/anna/garmin/login", json=body).status_code == 400
    assert client.post("/api/users/nobody/garmin/login", json={"email": EMAIL, "password": PASSWORD}).status_code == 404
    assert PASSWORD not in caplog.text and "pw-xyz-wrong" not in caplog.text


def test_mfa_flow(client, caplog):
    caplog.set_level(logging.DEBUG)
    FakeGarmin.cfg = {"mfa": True}
    r = login(client)
    assert r.status_code == 200 and r.json()["state"] == "needs_mfa"
    mid = r.json()["mfa_id"]
    assert client.get("/api/users/anna/garmin").json()["mfa_pending"] is True
    assert client.post("/api/users/anna/garmin/mfa", json={"mfa_id": mid, "code": "000000"}).status_code == 400
    assert client.post("/api/users/anna/garmin/mfa", json={"mfa_id": mid, "code": "x"}).status_code == 400
    r = client.post("/api/users/anna/garmin/mfa", json={"mfa_id": mid, "code": MFA_CODE})
    assert r.status_code == 200 and r.json() == {"state": "ok"}
    assert client.get("/api/users/anna/garmin").json()["linked"] is True
    assert secrets_in_tree(client.data, PASSWORD, EMAIL, MFA_CODE) == []
    assert PASSWORD not in caplog.text and EMAIL not in caplog.text


def test_secrets_not_reachable_via_web(client):
    assert login(client).status_code == 200
    token = "di_refresh_token"
    for url in ("/secrets/anna/garmin/garmin_tokens.json", "/api/secrets/anna/garmin/garmin_tokens.json",
                "/api/users/anna/garmin_tokens.json", "/api/history/anna/..%2f..%2fsecrets%2fanna%2fgarmin%2fgarmin_tokens.json",
                "/api/history/anna/20260101_000000_x/..%2f..%2f..%2f..%2fsecrets%2fanna%2fgarmin%2fgarmin_tokens.json",
                "/../secrets/anna/garmin/garmin_tokens.json", "/%2e%2e/data/secrets/anna/garmin/garmin_tokens.json",
                "/api/users/..%2fsecrets", "/api/users/anna/garmin/garmin_tokens.json"):
        r = client.get(url)
        assert token not in r.text and "tok-" not in r.text, url
        assert r.status_code != 200 or r.headers.get("content-type", "").startswith("text/html"), url


def test_fit_after_training_downloads_and_regenerates(client):
    run = run_training(client)
    s = client.get(f"/api/history/anna/{run}").json()
    assert s["fit"]["state"] == "ok" and s["files"] == {"fit": True, "garmin_fit": False, "overview_png": True, "charts_png": True}
    assert client.get("/api/history/anna").json()[0]["fit"] == "ok"
    r = client.get(f"/api/history/anna/{run}/activity.fit")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].endswith('.fit"')
    path = client.data / "history/anna" / run / "activity.fit"
    path.write_bytes(r.content)
    kinds = {}
    with fitdecode.FitReader(str(path)) as rd:
        for f in rd:
            if f.frame_type == fitdecode.FIT_FRAME_DATA:
                kinds.setdefault(f.name, []).append(f)
    assert len(kinds["record"]) > 20 and kinds["session"][0].get_value("sub_sport") == "treadmill"
    sdk = pytest.importorskip("garmin_fit_sdk")
    assert sdk.Decoder(sdk.Stream.from_file(str(path))).check_integrity()
    # Garmin-Variante wird bei Abruf frisch umgeschrieben
    g = client.get(f"/api/history/anna/{run}/activity_garmin.fit")
    assert g.status_code == 200 and len(g.content) > 100
    assert client.get(f"/api/history/anna/{run}").json()["files"]["garmin_fit"] is True
    # neu erzeugen
    path.unlink()
    assert client.get(f"/api/history/anna/{run}/activity.fit").status_code == 404
    r = client.post(f"/api/history/anna/{run}/fit")
    assert r.status_code == 200 and r.json()["fit"]["state"] == "ok" and r.json()["files"]["fit"] is True
    assert client.get(f"/api/history/anna/{run}/activity.fit").status_code == 200
    assert client.get("/api/history/anna/20260101_000000_x/activity.fit").status_code == 404
    assert client.post("/api/history/anna/20260101_000000_x/fit").status_code == 404


def test_manual_upload_endpoint(client):
    run = run_training(client)
    r = client.post(f"/api/history/anna/{run}/upload")
    assert r.status_code == 409 and "nicht angemeldet" in r.json()["detail"]
    assert login(client).status_code == 200
    r = client.post(f"/api/history/anna/{run}/upload")
    assert r.status_code == 202 and r.json()["upload"]["state"] in ("pending", "ok")
    wait(lambda: client.get(f"/api/history/anna/{run}").json().get("upload", {}).get("state") == "ok", timeout=30,
         what="Upload ok")
    FakeGarmin.cfg = {"upload": "409"}
    assert client.post(f"/api/history/anna/{run}/upload").status_code == 202
    wait(lambda: client.get(f"/api/history/anna/{run}").json()["upload"]["state"] == "duplicate", timeout=30,
         what="Duplikat")
    assert client.get(f"/api/history/anna/{run}").json()["upload"]["message"]
    assert client.post("/api/history/anna/20260101_000000_x/upload").status_code == 404


def test_auto_upload_after_training_in_simulator(client, caplog):
    caplog.set_level(logging.DEBUG)
    assert login(client).status_code == 200
    assert client.put("/api/users/anna/garmin", json={"upload_enabled": True}).status_code == 200
    client.app_state.sim = False        # Läufe gelten als echt (Simulator-Läufe laden nicht automatisch hoch, test_devsim.py)
    run = run_training(client, "auto30")
    wait(lambda: client.get(f"/api/history/anna/{run}").json().get("upload", {}).get("state") == "ok", timeout=60,
         what="Auto-Upload")
    snap = client.get("/api/training").json()
    assert snap["upload"]["state"] == "ok"                  # auch im Live-Schnappschuss (Hinweis am Trainingsende)
    assert client.get("/api/history/anna").json()[0]["upload"] == "ok"
    assert PASSWORD not in caplog.text and EMAIL not in caplog.text
    assert secrets_in_tree(client.data, PASSWORD, EMAIL) == []
    # Treadmill-Befehle wurden vom Upload nicht berührt: nur Whitelist-Befehle
    from myrun_training.ble import protocol as P
    for w in client.app_state.sim_device.ftms_writes:
        P.check_ftms_payload(w)


def test_auto_upload_off_by_default_and_failure_keeps_run(client):
    assert login(client).status_code == 200
    run = run_training(client)
    s = client.get(f"/api/history/anna/{run}").json()
    assert "upload" not in s                                # Standard: aus
    assert client.put("/api/users/anna/garmin", json={"upload_enabled": True}).status_code == 200
    client.app_state.sim = False        # Läufe gelten als echt (siehe test_auto_upload_after_training_in_simulator)
    FakeGarmin.cfg = {"upload": "net"}
    run2 = run_training(client, "fehler30")
    wait(lambda: client.get(f"/api/history/anna/{run2}").json().get("upload", {}).get("state") == "failed", timeout=60,
         what="Upload failed")
    s2 = client.get(f"/api/history/anna/{run2}").json()
    assert s2["outcome"] == "finished" and s2["fit"]["state"] == "ok" and s2["files"]["fit"]


def test_garmin_images_endpoint_looks_up_missing_activity(client, monkeypatch):
    """Upload ok, aber Garmin lieferte keine ID: „Bilder erneut anhängen“ schlägt die Aktivität nach."""
    monkeypatch.setattr(G, "LOOKUP_INTERVAL_S", 0.0)
    run = run_training(client)
    assert login(client).status_code == 200
    FakeGarmin.cfg, FakeGarmin.lookups = {"upload": "noid"}, 0
    assert client.post(f"/api/history/anna/{run}/upload").status_code == 202
    wait(lambda: client.get(f"/api/history/anna/{run}").json().get("upload", {}).get("images", {}).get("state")
         == "skipped", timeout=30, what="Bilder übersprungen")
    s = client.get(f"/api/history/anna/{run}").json()
    assert s["upload"]["state"] == "ok" and "activity_id" not in s["upload"]
    start = G.datetime.fromisoformat(s["start"]).astimezone(G.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    t = s["totals"]
    FakeGarmin.cfg = {"activities": [[{"activityId": 99, "startTimeGMT": start, "duration": t["elapsed_s"],
                                       "distance": t["distance_m"]}]]}
    FakeGarmin.lookups = 0
    assert client.post(f"/api/history/anna/{run}/garmin_images").status_code == 202
    wait(lambda: client.get(f"/api/history/anna/{run}").json()["upload"].get("images", {}).get("state") == "ok",
         timeout=30, what="Bilder angehängt")
    up = client.get(f"/api/history/anna/{run}").json()["upload"]
    assert up["activity_id"] == 99 and up["images"]["count"] == 2
