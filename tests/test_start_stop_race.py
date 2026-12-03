# SPDX-License-Identifier: EUPL-1.2
"""Wettlauf START/STOP: nach einem STOP darf nie ein START das Band anlaufen lassen."""

import asyncio
import threading
import time

from conftest import wait_until
from fastapi.testclient import TestClient
from test_engine import ERig, S, seg, workout
from test_web import TIME_SCALE, make_config, setup_training, wk

from myrun_training.ble import protocol as P
from myrun_training.web.app import create_app

START, STOP = bytes(P.start_payload()), bytes(P.stop_payload())


def assert_stopped_after_race(writes):
    """Nach jedem START folgt noch ein STOP; das letzte Protokoll-Element ist STOP."""
    idx = [i for i, w in enumerate(writes) if w in (START, STOP)]
    seq = [writes[i] for i in idx]
    assert seq and seq[-1] == STOP, seq
    last_stop = max(i for i, w in enumerate(writes) if w == STOP)
    assert START not in writes[last_stop + 1:]


async def test_start_then_stop_race(tmp_path):
    r = ERig(tmp_path)
    try:
        r.engine.load(workout(seg("a", dur=600)), __import__("test_engine").USER)
        await r.tm.connect()
        assert (await r.engine.prepare()).ready
        r.sim.text_latency_s = 0.5          # @STATUS# in start() braucht Zeit
        task = asyncio.create_task(r.engine.start())
        await asyncio.sleep(0.15)
        await r.engine.stop()
        await task                          # kein Fehler nach oben
        await asyncio.sleep(0.5)
        assert r.engine.state == S.aborted
        assert START not in r.sim.ftms_writes
        assert_stopped_after_race(r.sim.ftms_writes)
        assert r.sim.meas_speed < 0.3 and not r.sim.state.startswith("QSRunning")
        assert r.engine._loop_task is None
    finally:
        await r.engine.close()
        await r.rig.close()


async def test_stop_between_write_and_ack_sends_stop_again(tmp_path):
    r = ERig(tmp_path)
    try:
        await r.tm.connect()
        await r.tm.prepare()
        r.sim.ftms_latency_s = 0.4          # Quittung braucht Zeit
        task = asyncio.create_task(r.tm.start())
        await wait_until(lambda: START in r.sim.ftms_writes, what="START geschrieben")
        await r.tm.stop()
        try:
            await task
        except Exception as e:      # noqa: BLE001
            assert type(e).__name__ == "StartNotAllowed"
        else:
            raise AssertionError("START hätte abgelehnt werden müssen")
        assert_stopped_after_race(r.sim.ftms_writes)
        assert sum(w == STOP for w in r.sim.ftms_writes) >= 2
    finally:
        await r.rig.close()


async def test_resume_then_stop_race(tmp_path):
    r = ERig(tmp_path)
    try:
        await r.go(workout(seg("a", dur=600)))
        await r.settled()
        await r.engine.pause()
        await wait_until(lambda: r.sim.meas_speed < 0.3, what="Band steht")
        await wait_until(lambda: (r.tm.telemetry.speed_meas_kmh or 0) < 0.3, what="Telemetrie steht")
        r.sim.text_latency_s = 0.5
        n_starts = sum(w == START for w in r.sim.ftms_writes)
        task = asyncio.create_task(r.engine.resume())
        await asyncio.sleep(0.2)
        await r.engine.stop()
        try:
            await task
        except Exception:       # noqa: BLE001 - Meldung egal, wichtig ist: das Band steht
            pass
        await asyncio.sleep(0.5)
        assert r.engine.state == S.paused           # STOP / Pause beim Fortsetzen: Pause statt Abbruch
        assert sum(w == START for w in r.sim.ftms_writes) >= n_starts
        assert_stopped_after_race(r.sim.ftms_writes)
        assert r.sim.meas_speed < 0.3
    finally:
        await r.engine.close()
        await r.rig.close()


def test_rest_start_parallel_to_stop(tmp_path):
    """START/STOP-Rennen mit schon verbundenem Band (altes Verhalten `connect_on_start = true`; der Ablauf mit Verbindung
    beim Start steht in test_connect_on_demand.py)."""
    cfg = make_config(tmp_path)
    cfg.treadmill.connect_on_start = True
    app = create_app(cfg, sim=True, time_scale=TIME_SCALE)
    with TestClient(app) as c:
        deadline = time.monotonic() + 10
        while not app.state.app_state.safe_start_done and time.monotonic() < deadline:
            time.sleep(0.03)
        setup_training(c, workout=wk("lang", dur=3000))
        sim = app.state.app_state.sim_device
        sim.text_latency_s = 0.5
        res = {}
        t = threading.Thread(target=lambda: res.update(r=c.post("/api/training/start", json={"confirm": True})))
        t.start()
        time.sleep(0.15)
        stop = c.post("/api/stop")
        t.join(10)
        assert stop.status_code == 200
        time.sleep(0.6)
        assert c.get("/api/training").json()["state"] in ("aborted", "finished")
        assert_stopped_after_race(sim.ftms_writes)
        assert sim.meas_speed < 0.3
