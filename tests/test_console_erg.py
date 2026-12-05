# SPDX-License-Identifier: EUPL-1.2
"""Rückmeldungen 29.11.2026: Konsoleneingaben werden zum Versatz, ERG an/aus (docs/auftraege/FEEDBACK_2911.md)."""

import asyncio
import time

import pytest
from conftest import Rig, wait_until
from test_engine import ERig, S, seg, workout
from test_web import client  # noqa: F401  (Fixture)

from myrun_training.ble import protocol as P
from myrun_training.engine import EngineError

CONTROL = (P.OP_SET_SPEED, P.OP_SET_INCLINE)


def ctl(sim, start=0):
    return [w for w in sim.ftms_writes[start:] if w[0] in CONTROL]


@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


@pytest.fixture
async def er_cap(tmp_path):
    r = ERig(tmp_path, cap=True)
    yield r
    await r.close()


async def quiet():
    """Länger als die Quittungsfrist (CONSOLE_WINDOW_MIN_S) warten."""
    await asyncio.sleep(0.3)


# --------------------------------------------------------------------------- Laufband-Schicht
@pytest.mark.parametrize("reports", [("status", "data"), ("status",), ("data",)])
async def test_console_event_from_every_report_path(reports):
    r = Rig(cap=False)
    try:
        r.sim.console_reports = reports
        await r.running()
        await r.tm.set_speed(5.0)
        await quiet()
        assert r.sim.console_set_speed(5.6)
        await wait_until(lambda: "console_setpoint" in r.kinds(), what="console_setpoint")
        await asyncio.sleep(0.2)
        evs = [e for e in r.events if e.kind == "console_setpoint"]
        assert len(evs) == 1 and evs[0].data["what"] == "speed" and evs[0].data["value"] == 5.6
        assert evs[0].data["own"] == 5.0
    finally:
        await r.close()


async def test_own_commands_and_acks_never_count_as_console():
    """Eigene Befehle melden 0x2ADA `05 ...` und 0x2ACD (1 Hz): nie eine Konsoleneingabe, auch bei dichten Befehlen."""
    r = Rig(cap=False)
    try:
        await r.running()
        for i in range(25):
            await r.tm.set_speed(4.0 + 0.1 * i)
            await r.tm.set_incline(0.5 * (i % 4))
        await asyncio.sleep(0.4)
        await r.tm.stop()
        await asyncio.sleep(0.3)
        assert "console_setpoint" not in r.kinds()
    finally:
        await r.close()


async def test_small_difference_below_threshold_is_not_console():
    r = Rig(cap=False)
    try:
        await r.running()
        await r.tm.set_speed(5.0)
        await quiet()
        r.sim.console_set_speed(5.04)           # < 0,05 km/h
        await asyncio.sleep(0.2)
        assert "console_setpoint" not in r.kinds()
    finally:
        await r.close()


# --------------------------------------------------------------------------- Engine
async def test_console_speed_becomes_offset_until_end_and_is_not_fought_back(er):
    await er.go(workout(seg("a", dur=60, v0=5, i0=1.0), seg("b", dur=60, v0=6, i0=0.0)))
    await er.settled(5.0)
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Steigung 1")
    await quiet()
    n = len(ctl(er.sim))
    er.sim.console_set_speed(5.6)
    await wait_until(lambda: er.engine.snapshot()["manual_offsets"]["speed_kmh"] == pytest.approx(0.6), what="Versatz 0,6")
    await asyncio.sleep(0.6)                                       # mehrere Ticks: nichts wird zurückgesendet
    assert len(ctl(er.sim)) == n and er.sim.speed_set == pytest.approx(5.6)
    snap = er.engine.snapshot()
    assert snap["current_step"]["target_speed"]["kmh"] == pytest.approx(5.6)
    assert any("Konsole: Tempo 5,60 km/h" in h and "+0,60 km/h bis Trainingsende" in h for h in snap["hints"])
    await er.engine.skip()                                         # gilt im nächsten Schritt weiter
    await wait_until(lambda: abs(er.sim.speed_set - 6.6) < 1e-9, what="Plan 6 + Versatz 0,6")
    ev = [e["message"] for e in er.engine.recorder.events if e["kind"] == "offset"]
    assert any("Quelle: Konsole" in m for m in ev)
    er.assert_whitelist()


async def test_console_incline_becomes_offset(er):
    await er.go(workout(seg("a", dur=60, v0=5, i0=1.0)))
    await er.settled(5.0)
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Steigung 1")
    await quiet()
    n = len(ctl(er.sim))
    er.sim.console_set_incline(2.5)
    await wait_until(lambda: er.engine.snapshot()["manual_offsets"]["incline_pct"] == pytest.approx(1.5), what="Versatz 1,5")
    await asyncio.sleep(0.5)
    assert len(ctl(er.sim)) == n and er.sim.incline_set == 2.5


async def test_ramp_with_many_commands_creates_no_false_offset(er):
    await er.go(workout(seg("rampe", dur=20, v0=3, v1=9, i0=0, i1=4)))
    await er.until_step(1)
    await er.until(S.finished, S.aborted, timeout=20)
    assert er.engine.state == S.finished
    assert len(ctl(er.sim)) > 6                                    # viele eigene Befehle
    assert "console_setpoint" not in er.rig.kinds()
    assert er.engine.snapshot()["manual_offsets"] == {"speed_kmh": 0.0, "speed_pct": 0.0, "incline_pct": 0.0}


async def test_console_over_limit_is_capped_with_notice(er_cap):
    await er_cap.go(workout(seg("a", dur=60, v0=2.5)))
    await er_cap.settled(2.5)
    await quiet()
    er_cap.sim.console_set_speed(8.0)                             # globale Grenze 3,0 (Fixture cap)
    await wait_until(lambda: abs(er_cap.sim.speed_set - 3.0) < 1e-9, what="auf 3,0 begrenzt")
    snap = er_cap.engine.snapshot()
    assert snap["manual_offsets"]["speed_kmh"] == pytest.approx(0.5)
    assert any("über der Grenze" in h for h in snap["hints"])
    assert max(er_cap.speeds()) <= 3.0


async def test_console_during_erg_off_gives_no_offset(er):
    await er.go(workout(seg("a", dur=60, v0=5)))
    await er.settled(5.0)
    await er.engine.set_erg(False)
    await quiet()
    er.sim.console_set_speed(7.0)
    await asyncio.sleep(0.5)
    assert er.engine.snapshot()["manual_offsets"]["speed_kmh"] == 0.0 and er.sim.speed_set == 7.0


# --------------------------------------------------------------------------- ERG
async def test_erg_off_sends_nothing_steps_continue_and_recording_runs(er):
    await er.go(workout(seg("a", dur=4, v0=5, i0=1.0), seg("b", dur=4, v0=7, i0=2.0)))
    await er.settled(5.0)
    await wait_until(lambda: er.sim.incline_set == 1.0, what="Steigung")
    await er.engine.set_erg(False)
    n = len(ctl(er.sim))
    assert er.engine.snapshot()["erg_enabled"] is False
    await er.until(S.finished, timeout=20)
    stop_at = er.sim.ftms_writes.index(P.stop_payload())
    before = [w for w in er.sim.ftms_writes[:stop_at] if w[0] in CONTROL]
    assert before[:-1] == ctl(er.sim)[:n] and len(before) == n + 1       # nichts mehr vor STOP ...
    assert before[-1] == P.incline_payload(0.0)                           # ... außer Steigung 0 unmittelbar davor
    sm = er.history_summary()
    assert [lap["index"] for lap in sm["laps"]] == [1, 2] and sm["outcome"] == "finished"
    assert len(sm["samples"]) > 3
    assert sm["erg_off_periods"] and sm["erg_off_periods"][0]["from_s"] >= 0
    assert any(e["kind"] == "erg" and e["message"] == "ERG aus" for e in sm["events"])


async def test_erg_on_needs_confirm_and_sends_plan_plus_offset(er):
    await er.go(workout(seg("a", dur=60, v0=5, i0=1.0)))
    await er.settled(5.0)
    await er.engine.adjust_speed(0.4)
    await er.engine.set_erg(False)
    er.sim.console_set_speed(9.0)
    await quiet()
    snap = er.engine.snapshot()
    assert snap["erg_enabled"] is False and snap["erg_resume"]["speed"]["kmh"] == pytest.approx(5.4)
    with pytest.raises(EngineError):
        await er.engine.set_erg(True)                              # ohne Bestätigung
    assert er.sim.speed_set == 9.0
    await er.engine.set_erg(True, confirm=True)
    await wait_until(lambda: abs(er.sim.speed_set - 5.4) < 1e-9 and er.sim.incline_set == 1.0, what="Plan + Versatz gesendet")
    assert er.engine.snapshot()["erg_enabled"] is True


async def test_adjust_refused_while_erg_off(er):
    await er.go(workout(seg("a", dur=60, v0=5)))
    await er.settled(5.0)
    await er.engine.set_erg(False)
    with pytest.raises(EngineError):
        await er.engine.adjust_speed(0.1)
    with pytest.raises(EngineError):
        await er.engine.adjust_incline(0.5)


async def test_erg_stays_off_after_short_reconnect(er):
    await er.go(workout(seg("a", dur=60, v0=5, i0=1.0)))
    await er.settled(5.0)
    await er.engine.set_erg(False)
    n = len(er.sim.ftms_writes)
    er.sim.inject_disconnect()
    await wait_until(lambda: any(e["message"].startswith("Verbindung nach") for e in er.engine.recorder.events)
                     and er.engine.state == S.running, timeout=8, what="Training läuft nach Wiederverbindung weiter")
    await asyncio.sleep(0.4)
    assert ctl(er.sim, n) == [] and er.engine.snapshot()["erg_enabled"] is False


async def test_take_control_switches_erg_on(er):
    await er.go(workout(seg("a", dur=60, v0=5)))
    await er.settled(5.0)
    await er.engine.set_erg(False)
    er.sim.allow_reconnect = False
    er.sim.inject_disconnect()
    await er.until(S.connection_lost, timeout=5)
    await asyncio.sleep(0.8)
    er.sim.allow_reconnect = True
    await er.until(S.listen_only, timeout=8)
    await er.engine.take_control()
    assert er.engine.snapshot()["erg_enabled"] is True
    await wait_until(lambda: abs(er.sim.speed_set - 5.0) < 1e-9, what="Soll gesendet")


async def test_pause_resume_with_erg_off_sends_no_targets(er):
    await er.go(workout(seg("a", dur=60, v0=5, i0=1.0)))
    await er.settled(5.0)
    await er.engine.set_erg(False)
    await er.engine.pause()
    n = len(ctl(er.sim))
    await er.engine.resume()
    await asyncio.sleep(0.4)
    assert len(ctl(er.sim)) == n and er.engine.state == S.running


async def test_summary_contains_ascent_and_descent(er):
    await er.go(workout(seg("a", dur=30, v0=10, i0=5.0)))
    await er.until(S.finished, timeout=20)
    t = er.history_summary()["totals"]
    assert t["ascent_m"] > 0 and t["descent_m"] == 0
    assert abs(er.engine.snapshot()["ascent_m"] - t["ascent_m"]) <= 1


# --------------------------------------------------------------------------- Web-API
def test_api_offset_reset_erg_and_sim_console(client):
    from test_web import start_running, training, wait, wk
    start_running(client, workout=wk("lang", dur=3000, v=2.0))
    sim = client.app_state.sim_device
    wait(lambda: abs(sim.speed_set - 2.0) < 1e-6, what="Tempo 2,0")
    assert client.post("/api/training/adjust", json={"speed_delta_kmh": 0.4}).status_code == 200
    wait(lambda: abs(sim.speed_set - 2.4) < 1e-6, what="Tempo 2,4")
    r = client.post("/api/training/adjust", json={"reset": "speed"})
    assert r.status_code == 200 and r.json()["manual_offsets"]["speed_kmh"] == 0.0
    wait(lambda: abs(sim.speed_set - 2.0) < 1e-6, what="Tempo nach Reset")
    assert client.post("/api/training/adjust", json={"reset": "alles"}).status_code == 400
    # Konsole (nur Sim)
    time.sleep(0.3)
    assert client.post("/api/sim/console", json={"speed_kmh": 2.6}).status_code == 200
    wait(lambda: training(client)["manual_offsets"]["speed_kmh"] == 0.6, what="Versatz Konsole")
    # ERG
    assert client.post("/api/training/erg", json={"enabled": "ja"}).status_code == 400
    r = client.post("/api/training/erg", json={"enabled": False})
    assert r.status_code == 200 and r.json()["erg_enabled"] is False and r.json()["erg_resume"]
    assert client.post("/api/training/adjust", json={"speed_delta_kmh": 0.1}).status_code == 409
    assert client.post("/api/training/erg", json={"enabled": True}).status_code == 400      # Bestätigung fehlt
    r = client.post("/api/training/erg", json={"enabled": True, "confirm": True})
    assert r.status_code == 200 and r.json()["erg_enabled"] is True
    client.post("/api/stop")

