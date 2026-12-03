# SPDX-License-Identifier: EUPL-1.2
"""Herzfrequenz: Parser, Monitor gegen den Simulator, Koordinator, Engine, Web-API, Stabilitätstest, CLI."""

import asyncio
import json
import struct
import time

import pytest
from conftest import TIME_SCALE, Rig, wait_until
from fastapi.testclient import TestClient
from test_engine import USER, ERig, seg, workout
from test_web import TIME_SCALE as WEB_SCALE
from test_web import make_config, setup_training, start_running, wait, wk

from myrun_training.ble import heartrate as H
from myrun_training.ble.coordinator import BleCoordinator, OperationPreempted, get_coordinator
from myrun_training.ble.sim_hr import SIM_HR_ADDRESS, SimulatedHrDevice, hr_payload, sim_hr_client_factory
from myrun_training.cli import main
from myrun_training.errors import NotConnected as NotConnectedError
from myrun_training.engine import EngineState
from myrun_training.engine.runner import hr_zone
from myrun_training.stability import StabilityTest, percentile, verdict
from myrun_training.web.app import create_app

S = EngineState


# --------------------------------------------------------------------------- Parser
def test_parse_uint8_basic():
    s = H.parse_hr_measurement(bytes([0x00, 72]))
    assert s.bpm == 72 and s.contact is None and s.energy_kj is None and s.rr_ms == []


def test_parse_uint16():
    s = H.parse_hr_measurement(bytes([0x01]) + struct.pack("<H", 180))
    assert s.bpm == 180


def test_parse_contact_supported_detected_or_not():
    assert H.parse_hr_measurement(bytes([0x06, 80])).contact is True        # unterstützt + erkannt
    assert H.parse_hr_measurement(bytes([0x04, 80])).contact is False       # unterstützt, nicht erkannt
    assert H.parse_hr_measurement(bytes([0x02, 80])).contact is None        # nicht unterstützt


def test_parse_energy_and_multiple_rr():
    data = bytes([0x18, 100]) + struct.pack("<H", 12) + struct.pack("<HH", 1024, 512)
    s = H.parse_hr_measurement(data)
    assert s.bpm == 100 and s.energy_kj == 12 and s.rr_ms == [1000.0, 500.0]


def test_parse_all_fields_uint16():
    data = bytes([0x1F]) + struct.pack("<H", 150) + struct.pack("<H", 7) + struct.pack("<HHH", 800, 810, 790)
    s = H.parse_hr_measurement(data)
    assert (s.bpm, s.contact, s.energy_kj, len(s.rr_ms)) == (150, True, 7, 3)


@pytest.mark.parametrize("data", [b"", b"\x00", b"\x01\x50", None, 5, "x"])
def test_parse_broken_data_never_raises(data):
    assert H.parse_hr_measurement(data).bpm is None


def test_parse_truncated_optional_fields():
    s = H.parse_hr_measurement(bytes([0x18, 90, 0x05]))            # Energy abgeschnitten, RR fehlt
    assert s.bpm == 90 and s.energy_kj is None
    s = H.parse_hr_measurement(bytes([0x10, 90, 0x00, 0x04, 0x01]))  # ein ganzes RR + ein halbes
    assert len(s.rr_ms) == 1


@pytest.mark.parametrize("bpm", [0, 251, 255])
def test_parse_invalid_bpm(bpm):
    assert H.parse_hr_measurement(bytes([0x00, bpm])).bpm is None
    assert H.parse_hr_measurement(bytes([0x01]) + struct.pack("<H", bpm + 1000)).bpm is None


def test_payload_roundtrip():
    s = H.parse_hr_measurement(hr_payload(133, True, [900.0]))
    assert s.bpm == 133 and s.contact is True and abs(s.rr_ms[0] - 900.0) < 1.0


def test_zones():
    assert hr_zone(None, 190) is None and hr_zone(120, None) is None
    assert [hr_zone(b, 200) for b in (100, 119, 120, 140, 160, 180, 199)] == [1, 1, 2, 3, 4, 5, 5]


# --------------------------------------------------------------------------- Monitor
class HrRig:
    def __init__(self, speed=0.0, **kw):
        self.speed = speed
        self.dev = SimulatedHrDevice(speed_source=lambda: self.speed, time_scale=TIME_SCALE, **kw)
        self.mon = H.HeartRateMonitor(self.dev.address, "Sim", client_factory=sim_hr_client_factory(self.dev),
                                      time_scale=TIME_SCALE, connect_timeout_s=2.0, coordinator=BleCoordinator())
        self.events = []
        self.mon.add_listener(self.events.append)

    async def close(self):
        await self.mon.stop()
        await self.dev.close()


@pytest.fixture
async def hrrig():
    r = HrRig()
    yield r
    await r.close()


async def test_monitor_connects_and_follows_speed(hrrig):
    hrrig.mon.start()
    await wait_until(lambda: hrrig.mon.bpm is not None, what="erster Wert")
    assert hrrig.mon.connected and hrrig.mon.state == "connected"
    assert [e.kind for e in hrrig.events] == ["hr_connected"]
    low = hrrig.mon.bpm
    hrrig.speed = 10.0
    await wait_until(lambda: (hrrig.mon.bpm or 0) > low + 40, timeout=8, what="HF steigt mit dem Tempo")
    assert hrrig.mon.status()["contact"] is True


async def test_monitor_reconnects_after_loss(hrrig):
    hrrig.mon.start()
    await wait_until(lambda: hrrig.mon.bpm is not None, what="erster Wert")
    hrrig.dev.inject_disconnect()
    await wait_until(lambda: "hr_lost" in [e.kind for e in hrrig.events], what="hr_lost")
    assert hrrig.mon.bpm is None and not hrrig.mon.connected
    await wait_until(lambda: [e.kind for e in hrrig.events].count("hr_connected") == 2, timeout=8, what="Wiederverbindung")
    await wait_until(lambda: hrrig.mon.bpm is not None, what="Wert nach Wiederverbindung")


async def test_monitor_never_gives_up_when_device_missing():
    r = HrRig(allow_reconnect=False)
    r.mon.start()
    await wait_until(lambda: r.mon.bpm is not None, what="erster Wert")
    r.dev.inject_disconnect()
    await asyncio.sleep(0.8)            # mehrere Versuche (Pause 5 s Simulationszeit = 0,17 s)
    assert r.mon.running and not r.mon.connected and r.mon.last_error
    await r.close()


async def test_bpm_expires_after_5_seconds(hrrig):
    hrrig.mon.start()
    await wait_until(lambda: hrrig.mon.bpm is not None, what="erster Wert")
    await hrrig.dev.close()             # Gurt bleibt verbunden, sendet aber nichts mehr
    assert hrrig.mon.connected
    await wait_until(lambda: hrrig.mon.bpm is None, timeout=3, what="Wert verfallen")
    assert hrrig.mon.age_s() > 5.0 and hrrig.mon.connected


async def test_contact_lost_gives_no_bpm(hrrig):
    hrrig.mon.start()
    await wait_until(lambda: hrrig.mon.bpm is not None, what="erster Wert")
    hrrig.dev.inject_contact_lost()
    await wait_until(lambda: hrrig.mon.bpm is None, what="Kontakt verloren")
    hrrig.dev.inject_contact_lost(False)
    await wait_until(lambda: hrrig.mon.bpm is not None, what="Kontakt wieder da")


async def test_listener_exception_does_not_disturb(hrrig):
    def bad(_ev):
        raise RuntimeError("kaputt")
    hrrig.mon.add_listener(bad)
    hrrig.mon.add_sample_listener(lambda *_: 1 / 0)
    hrrig.mon.start()
    await wait_until(lambda: hrrig.mon.bpm is not None, what="Wert trotz Listener-Fehler")


async def test_wrong_address_not_found_keeps_trying():
    r = HrRig()
    r.mon.address = "XX-OTHER"
    r.mon.start()
    await asyncio.sleep(0.5)
    assert r.mon.bpm is None and not r.mon.connected and "nicht gefunden" in (r.mon.last_error or "")
    await r.close()


def test_monitor_needs_address():
    with pytest.raises(ValueError):
        H.HeartRateMonitor("").start()


# --------------------------------------------------------------------------- Koordinator
async def test_coordinator_serializes_operations():
    c = BleCoordinator()
    order = []

    async def op(name, hold):
        async with c.operation(name):
            order.append(f"{name}+")
            await asyncio.sleep(hold)
            order.append(f"{name}-")
    a = asyncio.create_task(op("verbinden", 0.15))
    await asyncio.sleep(0.02)
    assert c.busy and c.current == "verbinden"
    b = asyncio.create_task(op("scan", 0.01))
    await asyncio.sleep(0.05)
    assert c.waiting == 1 and order == ["verbinden+"]           # Scan wartet auf den Verbindungsaufbau
    await asyncio.gather(a, b)
    assert order == ["verbinden+", "verbinden-", "scan+", "scan-"] and not c.busy


async def test_coordinator_releases_on_error_and_cancel():
    c = BleCoordinator()
    with pytest.raises(RuntimeError):
        async with c.operation("x"):
            raise RuntimeError()
    assert not c.busy

    async def hold():
        async with c.operation("y"):
            await asyncio.sleep(10)
    t = asyncio.create_task(hold())
    await asyncio.sleep(0.02)
    assert c.busy
    t.cancel()
    await asyncio.gather(t, return_exceptions=True)
    async with asyncio.timeout(1):
        async with c.operation("z"):
            pass


async def test_treadmill_connect_waits_for_other_priority_operation():
    coord = BleCoordinator()
    rig = Rig()
    rig.tm._coordinator = coord

    async def holder():
        async with coord.operation("anderer Vorrang", priority=True):
            await asyncio.sleep(0.3)
    h = asyncio.create_task(holder())
    await asyncio.sleep(0.05)
    task = asyncio.create_task(rig.tm.connect())
    await asyncio.sleep(0.1)
    assert not rig.tm.connected and not task.done()         # Vorrang-Vorgänge nacheinander
    await asyncio.wait_for(task, 3)
    await h
    assert rig.tm.connected
    await rig.close()


async def test_priority_preempts_running_and_blocks_new_normal_operations():
    c = BleCoordinator()
    log = []

    async def normal(name, hold=5.0):
        try:
            async with c.operation(name):
                log.append(f"{name}+")
                await asyncio.sleep(hold)
                log.append(f"{name}-")
        except OperationPreempted:
            log.append(f"{name} verdrängt")
    n1 = asyncio.create_task(normal("scan"))
    await asyncio.sleep(0.05)

    async def prio():
        async with c.operation("laufband", priority=True):
            log.append("prio+")
            await asyncio.sleep(0.2)
            log.append("prio-")
    p = asyncio.create_task(prio())
    await asyncio.sleep(0.05)
    n2 = asyncio.create_task(normal("scan2", hold=0.01))        # neu: wartet auf den Vorrang
    await asyncio.sleep(0.05)
    assert log[:3] == ["scan+", "scan verdrängt", "prio+"] and "scan2+" not in log
    await asyncio.gather(n1, p, n2)
    assert log[-3:] == ["prio-", "scan2+", "scan2-"] and not c.busy


async def test_priority_does_not_swallow_real_cancellation():
    c = BleCoordinator()

    async def normal():
        async with c.operation("scan"):
            await asyncio.sleep(5)
    t = asyncio.create_task(normal())
    await asyncio.sleep(0.02)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    assert not c.busy


def test_default_coordinator_is_global():
    assert get_coordinator() is get_coordinator()


async def test_monitor_connect_waits_for_coordinator():
    r = HrRig()
    coord = r.mon._coordinator
    async with coord.operation("Laufband verbinden"):
        r.mon.start()
        await asyncio.sleep(0.2)
        assert not r.mon.connected
    await wait_until(lambda: r.mon.connected, what="verbunden nach Freigabe")
    await r.close()


# --------------------------------------------------------------------------- Vorrang des Laufbands
class SlowScanHr:
    """HF-Fabrik, deren Suche lange dauert und den Gurt nicht findet (nicht getragen/Batterie leer)."""
    def __init__(self, scan_s=3.0):
        self.scan_s = scan_s
        self.started = 0

    async def __call__(self, address, cb):
        self.started += 1
        await asyncio.sleep(self.scan_s)
        raise NotConnectedError("HF-Gurt nicht gefunden")


async def test_unreachable_hr_belt_never_delays_treadmill_reconnect_and_stop():
    coord = BleCoordinator()
    rig = Rig(tm_cfg={"on_reconnect": "stop"})
    rig.tm._coordinator = coord
    await rig.running()
    fac = SlowScanHr(scan_s=3.0)
    mon = H.HeartRateMonitor("AA:BB", client_factory=fac, coordinator=coord, connect_timeout_s=10.0)
    mon.start()
    await wait_until(lambda: coord.current == "HF-Gurt verbinden", what="HF-Suche läuft")
    t0 = time.monotonic()
    rig.sim.inject_disconnect()
    await wait_until(lambda: "auto_stop" in rig.kinds() and rig.sim.ftms_writes[-1][:1] == b"\x08", timeout=2.5,
                     what="Wiederverbindung und STOP")
    assert time.monotonic() - t0 < 1.5, "Laufband musste auf die HF-Suche warten"
    assert rig.sim.state in ("QSStoppingRC", "QSWaitForStartRC")
    await mon.stop()
    await rig.close()


async def test_hr_makes_no_attempts_while_treadmill_is_disconnected():
    coord = BleCoordinator()
    rig = Rig(allow_reconnect=False)
    rig.tm._coordinator = coord
    await rig.ready()
    rig.sim.inject_disconnect()
    await wait_until(lambda: coord.priority_offline, what="Laufband getrennt")
    dev = SimulatedHrDevice(time_scale=TIME_SCALE)
    mon = H.HeartRateMonitor(dev.address, client_factory=sim_hr_client_factory(dev), time_scale=TIME_SCALE,
                             coordinator=coord)
    mon.start()
    await asyncio.sleep(0.6)
    assert mon.attempts == 0 and not mon.connected
    rig.sim.allow_reconnect = True              # Laufband kommt wieder
    await wait_until(lambda: "reconnected" in rig.kinds(), timeout=5, what="Laufband wieder da")
    assert not coord.priority_offline
    await wait_until(lambda: mon.connected, timeout=5, what="HF verbindet danach")
    assert mon.attempts >= 1
    await mon.stop()
    await dev.close()
    await rig.close()


class SlowConnectDevice(SimulatedHrDevice):
    delay = 5.0

    async def connect(self, **kw):
        await super().connect(**kw)             # verbunden, aber die Dienste-Erkennung dauert
        await asyncio.sleep(self.delay)
        return True


async def test_preempted_hr_attempt_leaves_no_dangling_connection_and_hr_recovers():
    coord = BleCoordinator()
    dev = SlowConnectDevice(time_scale=TIME_SCALE)
    mon = H.HeartRateMonitor(dev.address, client_factory=sim_hr_client_factory(dev), time_scale=TIME_SCALE,
                             coordinator=coord, connect_timeout_s=20.0)
    mon.start()
    await wait_until(lambda: dev.is_connected, what="HF-Versuch hängt im Verbindungsaufbau")
    async with coord.operation("Laufband verbinden", priority=True):
        pass
    await wait_until(lambda: not dev.is_connected, what="Versuch sauber getrennt")
    assert not mon.connected and mon.running
    dev.delay = 0.0
    await wait_until(lambda: mon.bpm is not None, timeout=8, what="HF verbindet später normal")
    assert mon.connected and dev.is_connected
    await mon.stop()
    await dev.close()


def test_hr_backoff_constants():
    assert H.RECONNECT_PAUSE_S == 5.0 and H.RECONNECT_PAUSE_MAX_S == 30.0 and H.SCAN_TIMEOUT_S <= 5.0


async def test_hr_pause_grows_with_failures_up_to_30s():
    coord = BleCoordinator()
    pauses = []
    fac = SlowScanHr(scan_s=0.0)
    mon = H.HeartRateMonitor("AA:BB", client_factory=fac, coordinator=coord, time_scale=1000.0)

    async def rec(sec):
        pauses.append(round(sec * 1000.0 / 1000.0, 3))
    mon._sleep = lambda sec: rec(sec) if sec > 1.0 else asyncio.sleep(0)
    mon.start()
    await wait_until(lambda: len(pauses) >= 6, what="mehrere Versuche")
    await mon.stop()
    assert pauses[:6] == [5.0, 10.0, 20.0, 30.0, 30.0, 30.0]


# --------------------------------------------------------------------------- Engine
class FakeHr:
    def __init__(self):
        self.bpm = 120
        self.fail = False

    def __call__(self):
        if self.fail:
            raise RuntimeError("Quelle kaputt")
        return self.bpm


def hr_user(hr_max=200):
    return USER.__class__(id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, hr_max=hr_max)


@pytest.fixture
async def erh(tmp_path):
    r = ERig(tmp_path)
    r.src = FakeHr()
    r.engine.hr_source = r.src
    r.engine.hr_status = lambda: {"connected": True, "state": "connected"}
    yield r
    await r.close()


async def test_engine_records_hr_laps_summary_and_zone(erh):
    erh.engine.load(workout(seg("A", dur=40, v0=4.0), seg("B", dur=40, v0=4.0)), hr_user())
    await erh.rig.tm.connect()
    await erh.engine.prepare()
    await erh.engine.start()
    await erh.until_step(1)
    erh.src.bpm = 130
    await erh.until_step(2, timeout=20)
    erh.src.bpm = 170
    snap = erh.engine.snapshot()
    assert snap["hr"]["bpm"] == 170 and snap["hr"]["zone"] == 4 and snap["hr"]["connected"] is True
    assert snap["hr"]["hr_max"] == 200
    json.dumps(snap)
    await erh.until(*(S.finished, S.aborted), timeout=30)
    sm = erh.history_summary()
    assert sm["outcome"] == "finished"
    laps = sm["laps"]
    assert laps[0]["avg_hr_bpm"] is not None and laps[0]["max_hr_bpm"] >= 130
    assert laps[1]["max_hr_bpm"] == 170 and laps[1]["avg_hr_bpm"] > laps[0]["avg_hr_bpm"]
    assert sm["totals"]["max_hr_bpm"] == 170 and 120 <= sm["totals"]["avg_hr_bpm"] <= 170
    bpms = [r["hr_bpm"] for r in sm["samples"] if r["hr_bpm"]]
    assert bpms and set(bpms) <= {"120", "130", "170"}
    erh.assert_whitelist()


async def test_engine_without_hr_source_has_no_hr(tmp_path):
    r = ERig(tmp_path)
    r.engine.load(workout(seg("A", dur=4, v0=4.0)), USER)
    assert r.engine.snapshot()["hr"] is None
    await r.close()


async def test_engine_hr_loss_is_only_a_hint(erh):
    erh.engine.load(workout(seg("A", dur=60, v0=4.0)), hr_user(hr_max=None))
    await erh.rig.tm.connect()
    await erh.engine.prepare()
    await erh.engine.start()
    await erh.until_step(1)
    await wait_until(lambda: erh.engine.snapshot()["elapsed_s"] > 3, what="läuft")
    assert erh.engine.snapshot()["hr"]["zone"] is None          # ohne HFmax keine Zone
    erh.src.bpm = None
    await wait_until(lambda: any("Herzfrequenz" in h for h in erh.engine.hints), timeout=15, what="Hinweis")
    assert erh.engine.state == S.running and not [a for a in erh.engine.alarms if a["active"]]
    erh.src.bpm = 100
    await wait_until(lambda: any("Signal wieder da" in e["message"] for e in erh.engine.recorder.events), what="wieder da")
    assert erh.engine.state == S.running
    await erh.engine.stop()


async def test_engine_survives_failing_hr_source(erh):
    erh.engine.load(workout(seg("A", dur=6, v0=4.0)), hr_user())
    await erh.rig.tm.connect()
    await erh.engine.prepare()
    await erh.engine.start()
    erh.src.fail = True
    await erh.until(S.finished, S.aborted, timeout=20)
    assert erh.engine.state == S.finished
    assert erh.engine.snapshot()["hr"]["bpm"] is None
    erh.assert_whitelist()


# --------------------------------------------------------------------------- Web-API
@pytest.fixture
def client(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=WEB_SCALE)
    with TestClient(app) as c:
        c.app_state = app.state.app_state
        yield c


def pair(c, user="anna"):
    r = c.get("/api/hr/scan")
    assert r.status_code == 200, r.text
    dev = r.json()[0]
    r = c.put(f"/api/users/{user}/hr_sensor", json={"address": dev["address"], "name": dev["name"]})
    assert r.status_code == 200, r.text
    return dev


def test_api_scan_pair_and_remove(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}, "hr_max": 190})
    dev = pair(client)
    assert dev["address"] == SIM_HR_ADDRESS and "rssi" in dev
    u = client.get("/api/users/anna").json()
    assert u["hr_sensor"] == {"address": SIM_HR_ADDRESS, "name": dev["name"]}
    assert client.get("/api/users").json()[0]["hr_sensor"] == {"paired": True, "name": dev["name"]}
    r = client.delete("/api/users/anna/hr_sensor")
    assert r.status_code == 200 and r.json()["hr_sensor"] == {"address": "", "name": ""}
    assert client.get("/api/users").json()[0]["hr_sensor"]["paired"] is False


def test_api_pair_validation(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}})
    for body in ({}, {"address": ""}, {"address": "a b"}, {"address": 5}, {"address": "AA:BB", "name": "x" * 80},
                 {"address": "AA:BB", "name": 3}):
        assert client.put("/api/users/anna/hr_sensor", json=body).status_code == 400, body
    assert client.put("/api/users/nobody/hr_sensor", json={"address": "AA:BB"}).status_code == 404
    assert client.delete("/api/users/nobody/hr_sensor").status_code == 404


def test_api_hr_status_idle_and_connect(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}, "hr_max": 190})
    d = client.get("/api/hr").json()
    assert d["state"] == "none" and d["connected"] is False and d["scanning"] is False and d["simulated"] is True
    assert "address" not in d
    assert client.post("/api/hr/connect", json={"user": "anna"}).status_code == 409      # nichts gekoppelt
    assert client.post("/api/hr/connect", json={}).status_code == 400
    assert client.post("/api/hr/connect", json={"user": "x"}).status_code == 404
    pair(client)
    assert client.post("/api/hr/connect", json={"user": "anna"}).status_code == 200
    wait(lambda: client.get("/api/hr").json()["bpm"] is not None, what="HF-Wert")
    d = client.get("/api/hr").json()
    assert d["connected"] and d["user"] == "anna" and d["state"] == "connected"
    snap = client.get("/api/training").json()
    assert snap["hr"]["connected"] and snap["hr"]["bpm"] and snap["hr"]["zone"] in (1, 2, 3, 4, 5)
    assert client.post("/api/hr/disconnect", json={}).json()["state"] == "none"
    assert client.get("/api/training").json()["hr"]["bpm"] is None


def test_api_removing_sensor_stops_monitor(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}})
    pair(client)
    client.post("/api/hr/connect", json={"user": "anna"})
    wait(lambda: client.get("/api/hr").json()["connected"], what="verbunden")
    client.delete("/api/users/anna/hr_sensor")
    assert client.get("/api/hr").json()["state"] == "none"


def test_api_scan_conflicts_during_training(client):
    start_running(client)
    r = client.get("/api/hr/scan")
    assert r.status_code == 409 and "Training" in r.json()["detail"]
    assert client.get("/api/hr").status_code == 200
    client.post("/api/stop")
    wait(lambda: client.get("/api/training").json()["state"] == "paused", what="Pause")
    wait(lambda: client.get("/api/training").json()["can_finish"], what="Band steht")
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 200
    wait(lambda: client.get("/api/training").json()["state"] in ("aborted", "finished"), what="Ende")
    assert client.get("/api/hr/scan").status_code == 200


def test_api_pairing_blocked_while_user_trains(client):
    start_running(client)
    r = client.put("/api/users/anna/hr_sensor", json={"address": "AA:BB:CC"})
    assert r.status_code == 409
    assert client.delete("/api/users/anna/hr_sensor").status_code == 409
    client.post("/api/stop")


def test_api_training_with_paired_sensor_shows_hr_and_saves_it(client):
    client.post("/api/users", json={"id": "anna", "name": "Anna", "ref_paces": {"10k": "6:00"}, "hr_max": 190})
    pair(client)
    start_running(client, workout=wk(dur=600, v=2.0))
    wait(lambda: (client.get("/api/training").json()["hr"] or {}).get("bpm"), what="HF im Snapshot")
    snap = client.get("/api/training").json()
    assert snap["hr"]["connected"] and snap["hr"]["hr_max"] == 190
    assert client.post("/api/treadmill/disconnect", json={}).status_code == 409         # unverändert
    client.post("/api/stop")
    wait(lambda: client.get("/api/training").json()["state"] == "paused", what="Pause")
    wait(lambda: client.get("/api/training").json()["can_finish"], what="Band steht")
    assert client.post("/api/training/finish", json={"confirm": True}).status_code == 200
    wait(lambda: client.get("/api/training").json()["state"] == "aborted", what="abgebrochen")
    run_id = client.get("/api/history/anna").json()[0]["run_id"]
    sm = client.get(f"/api/history/anna/{run_id}").json()
    assert sm["totals"]["max_hr_bpm"] is not None
    assert "hr_bpm" in client.get(f"/api/history/anna/{run_id}/samples.csv").text.splitlines()[0]
    assert any(r["hr_bpm"] for r in client.app_state.engine.recorder.samples)


def test_api_user_switch_switches_monitor(client):
    for uid in ("anna", "bert"):
        client.post("/api/users", json={"id": uid, "name": uid.title(), "ref_paces": {"10k": "6:00"}})
    pair(client, "anna")
    client.post("/api/hr/connect", json={"user": "anna"})
    wait(lambda: client.get("/api/hr").json()["connected"], what="verbunden")
    assert client.get("/api/hr").json()["user"] == "anna"
    r = client.post("/api/workouts", json=wk())
    assert r.status_code in (201, 409)
    assert client.post("/api/training/load", json={"user": "bert", "workout": "kurz"}).status_code == 200
    assert client.get("/api/hr").json()["state"] == "none"          # bert hat keinen Gurt


# --------------------------------------------------------------------------- Stabilitätstest
async def test_stability_test_sim_never_starts_belt():
    rig = Rig()
    dev = SimulatedHrDevice(speed_source=lambda: 0.0, time_scale=TIME_SCALE)
    mon = H.HeartRateMonitor(dev.address, client_factory=sim_hr_client_factory(dev), time_scale=TIME_SCALE,
                             connect_timeout_s=2.0, coordinator=BleCoordinator())
    await rig.ready()
    mon.start()
    test = StabilityTest(rig.tm, mon, minutes=1.0, time_scale=TIME_SCALE)
    sm = await test.run()
    await mon.stop()
    await dev.close()
    assert sm["status"]["polls"] >= 25 and sm["status"]["failures"] == 0 and sm["status"]["p95_ms"] is not None
    assert sm["treadmill"]["disconnects"] == 0 and sm["hr"]["values"] > 40
    assert sm["hr"]["disconnects"] == 0 and sm["hr"]["gaps_over_5s"] == []
    assert all("PROBLEM" not in v for v in sm["verdict"])
    # kein START, kein Tempo-/Steigungsbefehl: nie 0x07 / 0x02 / 0x03
    assert rig.sim.ftms_writes, "Init wurde gesendet"
    assert not [w for w in rig.sim.ftms_writes if w[0] in (0x07, 0x02, 0x03)], rig.sim.ftms_writes
    assert rig.sim.state == "QSWaitForStartRC" and rig.sim.meas_speed == 0.0
    await rig.close()


async def test_stability_records_disconnects_and_gaps():
    rig = Rig()
    dev = SimulatedHrDevice(speed_source=lambda: 0.0, time_scale=TIME_SCALE)
    mon = H.HeartRateMonitor(dev.address, client_factory=sim_hr_client_factory(dev), time_scale=TIME_SCALE,
                             connect_timeout_s=2.0, coordinator=BleCoordinator(), reconnect_pause_s=8.0)
    await rig.ready()
    mon.start()
    test = StabilityTest(rig.tm, mon, minutes=1.0, time_scale=TIME_SCALE)
    task = asyncio.create_task(test.run())
    await wait_until(lambda: len(test.hr_times) > 5, what="HF läuft")
    dev.inject_disconnect()                 # HF-Abbruch (Pause 8 s -> Lücke > 5 s)
    await asyncio.sleep(0.15)
    rig.sim.inject_disconnect()             # Laufband-Abbruch
    sm = await task
    await mon.stop()
    await dev.close()
    assert sm["hr"]["disconnects"] == 1 and len(sm["hr"]["gaps_over_5s"]) >= 1
    assert sm["treadmill"]["disconnects"] == 1 and sm["treadmill"]["reconnects"] == 1
    assert any("PROBLEM" in v for v in sm["verdict"])
    assert {e["device"] for e in sm["events"]} == {"hf", "laufband"}
    await rig.close()


def test_percentile_and_verdict_without_hr():
    assert percentile([], 0.95) is None and percentile([5, 1, 3, 2, 4], 0.95) == 5 and percentile([1, 2, 3, 4], 0.5) == 2
    v = verdict({"treadmill": {"disconnects": 0, "reconnect_failed": 0}, "status": {"p95_ms": 3500, "failures": 2},
                 "hr": None})
    assert any("PROBLEM (>= 3 s)" in x for x in v) and any("nicht getestet" in x for x in v)


# --------------------------------------------------------------------------- CLI
@pytest.fixture
def cfg(tmp_path):
    c = tmp_path / "config.toml"
    c.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    return ["--config", str(c)]


def test_cli_hr_scan_and_monitor_sim(cfg, capsys):
    assert main(cfg + ["--sim", "hr", "scan"]) == 0
    o = capsys.readouterr().out
    assert "SIM-HR-00-01" in o and "1 Gerät(e)" in o
    assert main(cfg + ["--sim", "--time-scale", "20", "hr", "monitor", "--seconds", "4"]) == 0
    o = capsys.readouterr().out
    assert " bpm" in o and "HR_CONNECTED" in o


def test_cli_hr_monitor_requires_address_without_sim(cfg, capsys):
    assert main(cfg + ["hr", "monitor", "--seconds", "1"]) == 2
    assert "--address" in capsys.readouterr().out


def test_cli_stability_sim_writes_results(cfg, capsys, tmp_path):
    out_dir = tmp_path / "stab"
    rc = main(cfg + ["--sim", "--time-scale", "30", "stability", "--minutes", "1", "--output-dir", str(out_dir)])
    o = capsys.readouterr().out
    assert rc == 0, o
    assert "kein START" in o and "Bewertung:" in o and "95-%-Wert" in o
    files = sorted(p.suffix for p in out_dir.iterdir())
    assert files == [".csv", ".json", ".txt"]
    js = json.loads(next(out_dir.glob("*.json")).read_text(encoding="utf-8"))
    assert js["format"] == "myrun_training.stability" and js["hr"]["values"] > 0
    header = next(out_dir.glob("*.csv")).read_text(encoding="utf-8").splitlines()[0]
    assert header.startswith("t_s,wallclock,tm_connected,status_ok,status_ms,hr_connected,hr_bpm")


def test_cli_train_uses_paired_sensor(cfg, capsys, tmp_path):
    from myrun_training.users import HrSensorSettings, UserStore, UserProfile
    from myrun_training.workouts.library import WorkoutLibrary
    from myrun_training.workouts.model import Segment, Workout
    UserStore(tmp_path / "data").save(UserProfile(
        id="anna", name="Anna", ref_paces_s_per_km={"10k": 360.0}, hr_max=190,
        hr_sensor=HrSensorSettings(SIM_HR_ADDRESS, "Sim")))
    WorkoutLibrary(tmp_path / "data" / "workouts").save(Workout(id="kurz", name="Kurz", blocks=[
        Segment(label="A", duration_s=6, speed_mode="absolute", speed_kmh_start=2, speed_kmh_end=2)]))
    rc = main(cfg + ["--sim", "--time-scale", "30", "train", "--user", "anna", "--workout", "kurz", "--yes"])
    o = capsys.readouterr().out
    assert rc == 0, o
    assert "HF-Gurt" in o


async def test_hr_offline_predicate_allows_trainer_while_preserving_coordination():
    coord = BleCoordinator()
    coord.set_priority_offline(True)
    dev = SimulatedHrDevice(time_scale=TIME_SCALE)
    bike = False
    mon = H.HeartRateMonitor(dev.address, client_factory=sim_hr_client_factory(dev), time_scale=TIME_SCALE,
                             coordinator=coord, priority_offline=lambda: coord.priority_offline and not bike)
    try:
        mon.start()
        await asyncio.sleep(0.1)
        assert mon.attempts == 0
        bike = True
        await wait_until(lambda: mon.connected, timeout=5, what="HF am Rad verbunden")
        assert coord.priority_offline
    finally:
        await mon.stop()
        await dev.close()
