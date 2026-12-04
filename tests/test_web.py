# SPDX-License-Identifier: EUPL-1.2
"""Web-Backend (REST, WebSocket, Lebenszyklus) gegen den Simulator im Zeitraffer."""

import time
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from myrun_training.ble import protocol as P
from myrun_training.config import Config, LimitsConfig, PathsConfig, TreadmillConfig
from myrun_training.web.app import create_app

TIME_SCALE = 30.0
USER = {"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}}


def seg(label, dur, v=2.0, i=0.0):
    return {"label": label, "duration_s": dur, "speed_mode": "absolute", "speed_kmh_start": v,
            "speed_kmh_end": v, "incline_pct_start": i, "incline_pct_end": i}


def wk(wid="kurz", dur=600, v=2.0):
    return {"id": wid, "name": "Kurz", "blocks": [seg("A", dur, v), seg("B", dur, v)]}


def make_config(tmp_path, cap=True):
    return Config(paths=PathsConfig(data_dir=str(tmp_path / "data")),
                  limits=LimitsConfig(max_speed_kmh=3.0 if cap else 20.0),
                  treadmill=TreadmillConfig(status_interval_s=2.0, reconnect_timeout_s=1.0, connect_timeout_s=5,
                                            connect_on_start=False))


@pytest.fixture
def client(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        c.app_state = app.state.app_state
        yield c


def wait(cond, timeout=10.0, what="Bedingung"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.03)
    raise AssertionError(f"Zeitüberschreitung: {what}")


def training(c):
    return c.get("/api/training").json()


def setup_training(c, workout=None, user=USER):
    assert c.post("/api/users", json=user).status_code in (201, 409)
    w = workout or wk()
    assert c.post("/api/workouts", json=w).status_code in (201, 409)
    r = c.post("/api/training/load", json={"user": user["id"], "workout": w["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["prepare"]["ready"] is True
    return r.json()


def start_running(c, **kw):
    setup_training(c, **kw)
    r = c.post("/api/training/start", json={"confirm": True})
    assert r.status_code == 200, r.text
    wait(lambda: training(c)["state"] == "running", what="running")


# --------------------------------------------------------------------------- Info, Nutzer, Workouts
def test_info(client):
    d = client.get("/api/info").json()
    assert d["sim"] is True
    assert d["limits"]["max_speed_kmh"] == 3.0 and d["limits"]["speed_limit_source"] == "global"
    assert "phase0_locked" not in d["limits"] and "phase0_lock" not in d["config_limits"]
    assert "Not-Stopp" in d["safety_notice"]
    assert client.get("/").status_code == 200


def test_users_crud(client):
    assert client.get("/api/users").json() == []
    r = client.post("/api/users", json=USER)
    assert r.status_code == 201
    d = r.json()
    assert d["ref_paces"]["10k"] == "6:00" and d["ref_paces_s_per_km"]["10k"] == 360.0
    assert client.post("/api/users", json=USER).status_code == 409
    assert client.get("/api/users").json()[0]["id"] == "anna"
    r = client.put("/api/users/anna", json={"name": "Anna B", "ref_paces": {"10k": "5:30"}, "max_speed_kmh": 12})
    assert r.status_code == 200 and r.json()["ref_paces_s_per_km"]["10k"] == 330.0
    assert client.get("/api/users/anna").json()["name"] == "Anna B"
    assert client.put("/api/users/anna", json={"id": "x", "name": "A", "ref_paces": {"10k": "5:30"}}).status_code == 400
    assert client.post("/api/users", json={"id": "bob", "name": "B", "ref_paces": {"10k": "xx"}}).status_code == 400
    assert client.post("/api/users", json={"id": "bob", "name": "B"}).status_code == 400   # 10k Pflicht
    assert client.get("/api/users/nobody").status_code == 404
    assert client.delete("/api/users/anna").status_code == 200
    assert client.delete("/api/users/anna").status_code == 404


def test_avatar_profile_and_loaded_user_snapshot(client):
    default = client.post("/api/users", json=USER)
    assert default.status_code == 201 and default.json()["avatar"] == "classic"
    runner = {**USER, "id": "laeufer-a", "name": "Läufer A", "avatar": "classic"}
    selected = client.post("/api/users", json=runner)
    assert selected.status_code == 201 and selected.json()["avatar"] == "classic"
    url = f"/api/users/{runner['id']}"

    for avatar in (None, "unknown"):
        created = client.post("/api/users", json={**runner, "id": "ungueltig", "avatar": avatar})
        updated = client.put(url, json={**runner, "avatar": avatar})
        assert created.status_code == updated.status_code == 400
        assert "avatar" in created.json()["detail"] and "avatar" in updated.json()["detail"]
    assert client.get(url).json()["avatar"] == "classic"

    updated = client.put(url, json={**runner, "avatar": "runner"})
    assert updated.status_code == 200 and updated.json()["avatar"] == "runner"
    updated = client.put(url, json=runner)
    assert updated.status_code == 200 and updated.json()["avatar"] == "classic"
    old_request = {k: v for k, v in runner.items() if k != "avatar"}
    updated = client.put(url, json={**old_request, "ref_paces": {"10k": "5:30"}})
    assert updated.status_code == 200 and updated.json()["avatar"] == "classic"
    assert updated.json()["ref_paces"]["10k"] == "5:30"
    assert {u["id"]: u["avatar"] for u in client.get("/api/users").json()}[runner["id"]] == "classic"

    loaded = setup_training(client, user=runner)
    expected = {"id": runner["id"], "name": runner["name"], "avatar": "classic", "auto_3d_on_start": False, "bots": "off"}
    assert loaded["snapshot"]["user"] == training(client)["user"] == expected
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["data"]["user"] == expected
    assert setup_training(client)["snapshot"]["user"]["avatar"] == "classic"      # Standardfigur


def test_auto_3d_setting_applies_to_loaded_training(client):
    """Schalter im Profil nach dem Laden eines Trainings: wirkt sofort im Snapshot (nicht erst beim nächsten Laden)."""
    runner = client.post("/api/users", json={**USER, "id": "auto3d", "name": "Auto"}).json()
    setup_training(client, user=runner)
    assert training(client)["user"]["auto_3d_on_start"] is False
    r = client.put(f"/api/users/{runner['id']}", json={**USER, "id": "auto3d", "name": "Auto", "auto_3d_on_start": True})
    assert r.status_code == 200
    assert training(client)["user"]["auto_3d_on_start"] is True


def test_auto_3d_on_start_profile_field(client):
    assert client.post("/api/users", json=USER).json()["auto_3d_on_start"] is False        # Standard: aus
    url = f"/api/users/{USER['id']}"
    r = client.put(url, json={**USER, "auto_3d_on_start": True})
    assert r.status_code == 200 and r.json()["auto_3d_on_start"] is True
    assert client.get(url).json()["auto_3d_on_start"] is True
    # ältere Clients senden das Feld nicht: der gespeicherte Wert bleibt
    r = client.put(url, json={k: v for k, v in USER.items() if k != "auto_3d_on_start"})
    assert r.status_code == 200 and r.json()["auto_3d_on_start"] is True
    for bad in ("ja", 1, None):
        assert client.put(url, json={**USER, "auto_3d_on_start": bad}).status_code == 400
    assert client.put(url, json={**USER, "auto_3d_on_start": False}).json()["auto_3d_on_start"] is False
    r = client.put(url, json={**USER, "auto_3d_on_start": True})
    loaded = setup_training(client, user={**USER, "auto_3d_on_start": True})
    assert loaded["snapshot"]["user"]["auto_3d_on_start"] is True


def test_json_content_type_required(client):
    r = client.post("/api/users", content=b'{"id":"a"}', headers={"content-type": "text/plain"})
    assert r.status_code == 400 and "application/json" in r.json()["detail"]
    r = client.post("/api/users", content=b'[1]', headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_workouts_crud_resolved_validate(client):
    client.post("/api/users", json=USER)
    assert any(w["id"] for w in client.get("/api/workouts").json())     # Beispiele angelegt
    r = client.post("/api/workouts", json=wk("meins"))
    assert r.status_code == 201 and r.json()["id"] == "meins"
    assert client.post("/api/workouts", json=wk("meins")).status_code == 409
    lst = client.get("/api/workouts", params={"user": "anna"}).json()
    mine = next(w for w in lst if w["id"] == "meins")
    assert mine["est_duration_s"] == 1200 and mine["tags"] == []
    assert client.get("/api/workouts", params={"user": "nobody"}).status_code == 404
    r = client.get("/api/workouts/meins/resolved", params={"user": "anna"}).json()
    assert len(r["steps"]) == 2 and r["summary"]["total_est_duration_s"] == 1200 and len(r["profile_points"]) == 2
    assert client.get("/api/workouts/meins/resolved").status_code == 400
    w2 = wk("meins", dur=60)
    assert client.put("/api/workouts/meins", json=w2).status_code == 200
    assert client.get("/api/workouts/meins").json()["blocks"][0]["duration_s"] == 60
    assert client.put("/api/workouts/meins", json={**w2, "id": "anders"}).status_code == 400
    assert client.put("/api/workouts/gibtsnicht", json=w2).status_code == 404
    # validate ohne Speichern
    v = client.post("/api/workouts/validate", params={"user": "anna"}, json={"name": "Entwurf", "blocks": [seg("x", 90)]})
    assert v.json()["valid"] is True and v.json()["summary"]["total_est_duration_s"] == 90
    bad = client.post("/api/workouts/validate", params={"user": "anna"},
                      json={"blocks": [seg("x", 90), {"label": "y", "duration_s": -5}]})
    assert bad.status_code == 200 and bad.json()["valid"] is False and "Block 2" in bad.json()["error"]
    assert client.get("/api/workouts/entwurf").status_code == 404
    assert client.delete("/api/workouts/meins").status_code == 200
    assert client.delete("/api/workouts/meins").status_code == 404


def test_zwo_import_export(client):
    client.post("/api/users", json=USER)
    zwo = (b'<workout_file><name>Test ZWO</name><workout>'
           b'<SteadyState Duration="300" Power="0.8"/><SteadyState Duration="120" Power="0.6"/></workout></workout_file>')
    r = client.post("/api/workouts/import", files={"file": ("test_zwo.zwo", zwo, "application/xml")})
    assert r.status_code == 201, r.text
    wid = r.json()["workout"]["id"]
    assert isinstance(r.json()["warnings"], list)
    assert client.post("/api/workouts/import", files={"file": ("test_zwo.zwo", zwo)}).status_code == 409
    assert client.post("/api/workouts/import", params={"overwrite": "true"},
                       files={"file": ("test_zwo.zwo", zwo)}).status_code == 201
    r = client.get(f"/api/workouts/{wid}/export.zwo", params={"user": "anna"})
    assert r.status_code == 200 and b"<workout_file" in r.content
    assert "attachment" in r.headers["content-disposition"]
    assert isinstance(unquote(r.headers["x-warnings"]), str)
    assert client.post("/api/workouts/import", files={"file": ("x.zwo", b"<kaputt")}).status_code == 400
    big = b"<a>" + b"x" * 1_100_000
    assert client.post("/api/workouts/import", files={"file": ("big.zwo", big)}).status_code == 413


def test_path_attacks(client):
    for url in ("/api/users/..%2f..%2fetc", "/api/users/../x", "/api/workouts/..%2fusers%2fanna",
                "/api/workouts/%2e%2e", "/api/workouts/A.B", "/api/history/..%2f/x",
                "/api/history/anna/..%2f..%2fusers", "/api/history/anna/%2e%2e/summary.json",
                "/api/history/anna/20260101_000000_x%2f..%2f..%2f..%2fusers/samples.csv"):
        r = client.get(url)
        assert r.status_code in (400, 404), (url, r.status_code)
    assert client.get("/api/history/anna/..%2f..%2fx").status_code in (400, 404)
    assert client.get("/api/history/A!/20260101_000000_x").status_code == 400
    assert client.get("/api/history/anna/20260101_000000_x").status_code == 404
    assert client.delete("/api/history/anna/..%2fx").status_code in (400, 404, 405)
    assert client.post("/api/training/load", json={"user": "../x", "workout": "y"}).status_code == 400


# --------------------------------------------------------------------------- Laufband
def test_treadmill_connect_errorlog_disconnect(client):
    assert client.get("/api/treadmill").json()["connected"] is False
    assert client.get("/api/treadmill/errorlog").status_code == 409
    assert client.post("/api/treadmill/connect").json()["connected"] is True
    log = client.get("/api/treadmill/errorlog").json()
    assert log and set(log[0]) == {"code", "time"}
    assert client.post("/api/treadmill/disconnect").json()["connected"] is False


# --------------------------------------------------------------------------- Training
def test_training_flow(client):
    assert training(client)["state"] == "idle"
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 409     # nichts geladen
    assert client.post("/api/training/pause").status_code == 409
    d = setup_training(client)
    assert d["snapshot"]["state"] == "ready" and d["snapshot"]["limits"]["max_speed_kmh"] == 3.0
    assert client.post("/api/training/start", json={}).status_code == 400
    assert client.post("/api/training/start", json={"confirm": "true"}).status_code == 400
    assert client.post("/api/training/start").status_code == 400
    assert training(client)["state"] == "ready"
    sim = client.app_state.sim_device
    assert not sim.ftms_writes or all(w[0] != P.OP_START for w in sim.ftms_writes)
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running")
    assert training(client)["current_step"]["label"] == "A"
    assert client.post("/api/training/load", json={"user": "anna", "workout": "kurz"}).status_code == 409
    assert client.post("/api/treadmill/disconnect").status_code == 409
    assert client.post("/api/training/pause").status_code == 200
    wait(lambda: training(client)["state"] == "paused", what="paused")
    assert client.post("/api/training/resume").status_code == 200
    wait(lambda: training(client)["state"] == "running", what="running nach resume")
    assert client.post("/api/training/skip").status_code == 200
    wait(lambda: training(client)["step_index"] == 2, what="Schritt 2")
    r = client.post("/api/training/adjust", json={"speed_delta_kmh": 0.5})
    assert r.status_code == 200 and r.json()["manual_offsets"]["speed_kmh"] == 0.5
    wait(lambda: abs(sim.speed_set - 2.5) < 1e-6, what="Tempo 2,5")
    assert client.post("/api/training/adjust", json={}).status_code == 400
    assert client.post("/api/training/adjust", json={"speed_delta_kmh": "schnell"}).status_code == 400
    assert client.post("/api/training/adjust", json={"speed_delta_kmh": 1e9}).status_code == 400
    r = client.post("/api/training/adjust", json={"incline_delta_pct": 1.0})
    assert r.status_code == 200
    r = client.post("/api/training/stop")
    assert r.status_code == 200 and r.json()["stop_confirmed"] is True
    assert training(client)["state"] == "paused"                       # STOP / Pause: Band hält, Training bleibt
    assert client.post("/api/training/finish", json={}).status_code == 400          # Bestätigung Pflicht
    wait(lambda: client.get("/api/training").json()["can_finish"], what="Band steht")
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 200
    assert training(client)["state"] == "aborted" and training(client)["run_id"]
    hist = client.get("/api/history/anna").json()
    assert hist and hist[0]["run_id"] == training(client)["run_id"] and hist[0]["outcome"] == "aborted"
    run = hist[0]["run_id"]
    assert client.get(f"/api/history/anna/{run}").json()["user_id"] == "anna"
    csv = client.get(f"/api/history/anna/{run}/samples.csv")
    assert csv.status_code == 200 and csv.text.startswith("elapsed_s") or "elapsed_s" in csv.text.splitlines()[0]
    assert client.delete(f"/api/history/anna/{run}").status_code == 200
    assert client.get(f"/api/history/anna/{run}").status_code == 404
    assert client.post("/api/training/stop").status_code == 200       # erneut: kein Fehler
    for w in sim.ftms_writes:
        P.check_ftms_payload(w)
    # nach Ende: neues Training laden möglich
    assert client.post("/api/training/load", json={"user": "anna", "workout": "kurz"}).status_code == 200


def test_global_limit_applies_to_adjust(client):
    start_running(client, workout=wk("lang", dur=3000, v=2.8))
    sim = client.app_state.sim_device
    wait(lambda: abs(sim.speed_set - 2.8) < 1e-6, what="Tempo 2,8")
    r = client.post("/api/training/adjust", json={"speed_delta_kmh": 5.0})
    assert r.status_code == 200
    wait(lambda: abs(sim.speed_set - 3.0) < 1e-6, what="begrenzt auf 3,0")
    assert max(P.decode_speed_payload(w) for w in sim.ftms_writes if w[0] == P.OP_SET_SPEED and len(w) == 3) <= 3.0
    assert any("begrenzt" in h.lower() or "3,0" in h for h in training(client)["hints"])
    client.post("/api/stop")


def test_incline_only_when_belt_runs(client):
    setup_training(client)
    # Band steht (bereit): Steigung ändern ist nicht möglich
    assert client.post("/api/training/adjust", json={"incline_delta_pct": 2.0}).status_code == 409


def test_emergency_stop_without_training(client):
    """STOP ohne Verbindung verbindet bei Bedarf und sendet STOP (bewusste Nutzeraktion, 03.12.2026); nie 409."""
    dev = client.app_state.sim_device
    dev.allow_reconnect = False
    dev._unreachable = True                                                   # Band nicht erreichbar
    r = client.post("/api/stop")
    assert r.status_code == 200 and r.json()["stop_confirmed"] is False       # keine Verbindung: nie 409
    assert "Not-Stopp" in r.json()["message"]
    dev._unreachable = False
    dev.allow_reconnect = True
    r = client.post("/api/stop")                                              # verbindet selbst
    assert r.status_code == 200 and r.json()["stop_confirmed"] is True
    assert bytes(P.stop_payload()) in dev.ftms_writes
    client.post("/api/treadmill/connect")
    r = client.post("/api/stop")
    assert r.status_code == 200 and r.json()["stop_confirmed"] is True


def test_emergency_stop_during_training_ignores_lock(client):
    start_running(client)
    sim = client.app_state.sim_device
    st = client.app_state
    # Lebenszyklus-Sperre künstlich halten: /api/stop darf trotzdem nicht warten

    async def hold():
        await st.lock.acquire()
    fut = client.portal.start_task_soon(hold)
    fut.result(5)
    try:
        t0 = time.monotonic()
        r = client.post("/api/stop")
        assert time.monotonic() - t0 < 5
        assert r.status_code == 200 and r.json()["stop_confirmed"] is True
    finally:
        client.portal.call(st.lock.release)
    wait(lambda: training(client)["state"] == "paused", what="paused")      # STOP / Pause statt Abbruch
    assert bytes(P.stop_payload()) in sim.ftms_writes


def test_emergency_stop_never_errors_when_unconfirmed(client):
    start_running(client)
    client.app_state.sim_device.reject_next_stop = True
    r = client.post("/api/stop")
    assert r.status_code == 200      # nie 409 / Fehler, auch bei abgelehntem STOP


# --------------------------------------------------------------------------- Herkunftsprüfung
def test_cross_origin_blocked_but_stop_allowed(client):
    r = client.post("/api/treadmill/connect", headers={"origin": "http://boese.example"})
    assert r.status_code == 403
    r = client.post("/api/treadmill/connect", headers={"origin": "http://testserver"})
    assert r.status_code == 200
    r = client.post("/api/stop", headers={"origin": "http://boese.example"})
    assert r.status_code == 200
    with pytest.raises(Exception):
        with client.websocket_connect("/ws", headers={"origin": "http://boese.example"}) as ws:
            ws.receive_json()


def _origin_client(tmp_path, origins):
    cfg = make_config(tmp_path)
    cfg.web.allowed_origins = origins
    return TestClient(create_app(cfg, sim=True, time_scale=TIME_SCALE))


def test_allowed_origin_accepted_rest_and_ws(tmp_path):
    with _origin_client(tmp_path, ["https://demo-8080.app.github.dev"]) as c:
        r = c.post("/api/treadmill/connect", headers={"origin": "https://demo-8080.app.github.dev"})
        assert r.status_code == 200
        r = c.post("/api/treadmill/connect", headers={"origin": "https://boese.example"})
        assert r.status_code == 403
        r = c.post("/api/treadmill/connect", headers={"origin": "https://demo-8080.app.github.dev.boese.example"})
        assert r.status_code == 403
        with c.websocket_connect("/ws", headers={"origin": "https://demo-8080.app.github.dev"}) as ws:
            assert ws.receive_json()
        with pytest.raises(Exception):
            with c.websocket_connect("/ws", headers={"origin": "https://boese.example"}) as ws:
                ws.receive_json()


def test_allowed_origin_normalized(tmp_path):
    with _origin_client(tmp_path, ["HTTPS://Demo.Example:443"]) as c:
        for o in ("https://demo.example", "https://DEMO.example:443"):
            assert c.post("/api/treadmill/connect", headers={"origin": o}).status_code == 200
        assert c.post("/api/treadmill/connect", headers={"origin": "http://demo.example"}).status_code == 403


def test_default_has_no_extra_origins(client):
    assert client.post("/api/treadmill/connect", headers={"origin": "https://demo.example"}).status_code == 403


@pytest.mark.parametrize("bad", ["*", "https://*.example.com", "ftp://x.example", "https://x.example/pfad",
                                 "x.example", "", "https://x.example?a=1", "https://u:p@x.example"])
def test_invalid_allowed_origins_rejected(bad):
    from myrun_training.config import validate
    from myrun_training.errors import ConfigError
    cfg = Config()
    cfg.web.allowed_origins = [bad]
    with pytest.raises(ConfigError):
        validate(cfg)


def test_too_many_allowed_origins_rejected():
    from myrun_training.config import validate
    from myrun_training.errors import ConfigError
    cfg = Config()
    cfg.web.allowed_origins = [f"https://h{i}.example" for i in range(11)]
    with pytest.raises(ConfigError):
        validate(cfg)


def test_allowed_origins_from_toml(tmp_path):
    from myrun_training.config import load_config
    p = tmp_path / "c.toml"
    p.write_text('[web]\nallowed_origins = ["https://a.example"]\n', encoding="utf-8")
    assert load_config(p).web.allowed_origins == ["https://a.example"]
    p.write_text('[web]\nallowed_origins = "https://a.example"\n', encoding="utf-8")
    from myrun_training.errors import ConfigError
    with pytest.raises(ConfigError):
        load_config(p)


# --------------------------------------------------------------------------- WebSocket
def test_websocket_snapshots_and_clients(client):
    with client.websocket_connect("/ws") as ws1:
        m = ws1.receive_json()
        assert m["type"] == "snapshot" and m["data"]["state"] == "idle" and m["data"]["connected"] is False
        ws1.send_json({"type": "ping"})
        types = set()
        for _ in range(6):
            types.add(ws1.receive_json()["type"])
            if "pong" in types:
                break
        assert "pong" in types
        start_running(client)
        with client.websocket_connect("/ws") as ws2:
            m2 = ws2.receive_json()
            assert m2["type"] == "snapshot" and m2["data"]["state"] == "running"
        # ws2 getrennt: ws1 und das Training laufen weiter
        seen = []
        for _ in range(8):
            m = ws1.receive_json()
            if m["type"] == "snapshot":
                seen.append(m["data"]["state"])
            if len(seen) >= 2 and "running" in seen:
                break
        assert "running" in seen
        client.app_state.sim_device.inject_hardware_fault()
        kinds = []
        for _ in range(40):
            m = ws1.receive_json()
            if m["type"] == "event":
                kinds.append(m["data"]["kind"])
                assert set(m["data"]) == {"kind", "message", "t"}
                break
        assert kinds
    # alle Clients weg: Training läuft (oder wurde wegen Fehler beendet) ohne Clients weiter
    assert training(client)["state"] in ("running", "aborted", "finishing")


def test_websocket_training_continues_without_clients(client):
    start_running(client, workout=wk("lang", dur=3000))
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
    e0 = training(client)["elapsed_s"]
    wait(lambda: training(client)["elapsed_s"] > e0 + 5, what="Training läuft ohne Client weiter")
    client.post("/api/stop")


# --------------------------------------------------------------------------- Lifespan
def test_lifespan_end_stops_running_training(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        start_running(c, workout=wk("lang", dur=3000))
        st = app.state.app_state
        sim = st.sim_device
        writes = sim.ftms_writes      # Protokoll bleibt nach dem Ende erhalten
    assert bytes(P.stop_payload()) in writes
    runs = list((tmp_path / "data" / "history" / "anna").iterdir())
    assert len(runs) == 1 and (runs[0] / "summary.json").is_file()
    import json
    s = json.loads((runs[0] / "summary.json").read_text(encoding="utf-8"))
    assert s["outcome"] == "aborted" and s["stop_confirmed"] is True
    assert not app.state.app_state.tm.connected


def test_lifespan_end_waits_for_reconnect(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        start_running(c, workout=wk("lang", dur=3000))
        sim = app.state.app_state.sim_device
        n_before = sum(w == bytes(P.stop_payload()) for w in sim.ftms_writes)
        c.portal.call(sim.inject_disconnect)
        writes = sim.ftms_writes
    assert sum(w == bytes(P.stop_payload()) for w in writes) > n_before
    assert not app.state.app_state.tm.connected


def test_photo_settings_api_and_legacy_put(client):
    url = '/api/users/anna'
    default = {'enabled': True, 'max_count': 12, 'upload_garmin': True}
    assert client.post('/api/users', json=USER).json()['photos'] == default
    photos = {'enabled': False, 'max_count': 30, 'upload_garmin': False}
    assert client.put(url, json={**USER, 'photos': photos}).json()['photos'] == photos
    assert client.put(url, json=USER).json()['photos'] == photos
    for bad in ({'max_count': 2}, {'max_count': True}, {'enabled': 1}, None):
        assert client.put(url, json={**USER, 'photos': bad}).status_code == 400
    assert client.get(url).json()['photos'] == photos


def test_adjust_speed_delta_pct_validation_and_effect(client):
    start_running(client, workout=wk("lang", dur=3000, v=2.0))
    sim = client.app_state.sim_device
    wait(lambda: abs(sim.speed_set - 2.0) < 1e-6, what="Tempo 2,0")
    for bad in ("schnell", 25, -20.5, True):
        assert client.post("/api/training/adjust", json={"speed_delta_pct": bad}).status_code == 400
    assert client.post("/api/training/adjust", json={}).status_code == 400
    r = client.post("/api/training/adjust", json={"speed_delta_pct": 5})
    assert r.status_code == 200
    mo = r.json()["manual_offsets"]
    assert mo["speed_pct"] == 5.0 and mo["speed_kmh"] == 0.0
    wait(lambda: abs(sim.speed_set - 2.1) < 1e-6, what="Tempo 2,1")
    client.post("/api/stop")
