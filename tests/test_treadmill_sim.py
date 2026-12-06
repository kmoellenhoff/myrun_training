# SPDX-License-Identifier: EUPL-1.2
"""MyRunTreadmill gegen den GATT-Simulator (Zeitraffer, byte_delay 0)."""

import asyncio
import time

import pytest
from bleak.exc import BleakError
from conftest import Rig, wait_until

from myrun_training.ble import protocol as P
from myrun_training.errors import (CommandNotAllowed, InclineNotAllowed, NotConnected, StartNotAllowed)

STOP = P.stop_payload()


async def test_full_flow(rig_free):
    r, tm, sim = rig_free, rig_free.tm, rig_free.sim
    rep = await r.ready()
    assert rep.ready and rep.firmware == "SIM_FW" and rep.state == "QSWaitForStartRC"
    assert [c for c, _ in rep.errorlog] == ["902", "904"]
    assert tm.telemetry.connected and tm.telemetry.state == "QSWaitForStartRC"

    await tm.start()
    await wait_until(lambda: (tm.telemetry.speed_meas_kmh or 0) > 0.3, what="Ist-Tempo > 0")
    g = await tm.set_speed(2.5)
    assert g.value == 2.5 and not g.clamped
    await wait_until(lambda: abs(sim.meas_speed - 2.5) < 0.01, what="Sollwert erreicht")
    g = await tm.set_incline(1.5)
    assert g.value == 1.5 and tm.telemetry.incline_set_pct == 1.5
    assert sim.incline_set == 1.5
    await wait_until(lambda: (tm.telemetry.speed_meas_kmh or 0) > 2.4, what="Ist-Tempo in Telemetrie")
    assert tm.telemetry.speed_set_kmh == 2.5
    await wait_until(lambda: (tm.telemetry.distance_m or 0) >= 1, timeout=8, what="Distanz")

    assert await tm.stop() is True
    await wait_until(lambda: sim.state == "QSWaitForStartRC", what="Band steht")
    await wait_until(lambda: tm.telemetry.state == "QSWaitForStartRC", what="Telemetrie Zustand")
    assert sim.meas_speed == 0.0


async def test_start_not_allowed_in_wrong_state(rig):
    await rig.running()
    with pytest.raises(StartNotAllowed):
        await rig.tm.start()
    assert rig.sim.ftms_writes.count(P.start_payload()) == 1


async def test_incline_before_belt_runs_is_refused(rig):
    await rig.ready()
    with pytest.raises(InclineNotAllowed):
        await rig.tm.set_incline(0)
    with pytest.raises(InclineNotAllowed):
        await rig.tm.set_incline(2.0)
    assert not any(w[0] == 3 for w in rig.sim.ftms_writes)


async def test_global_limit_clamps_speed(rig):
    await rig.running()
    g = await rig.tm.set_speed(10)
    assert g.clamped and g.value == 3.0
    assert P.speed_payload(3.0) in rig.sim.ftms_writes
    assert all(P.decode_speed_payload(w) <= 3.0 for w in rig.sim.ftms_writes if w[0] == 2 and len(w) == 3)
    assert "limited" in rig.kinds()
    await wait_until(lambda: abs(rig.sim.speed_set - 3.0) < 1e-9)


async def test_set_speed_invalid_values_not_sent(rig):
    from myrun_training.errors import LimitViolation
    await rig.running()
    n = len(rig.sim.ftms_writes)
    for v in (float("nan"), -1, 0, 0.5):
        with pytest.raises(LimitViolation):
            await rig.tm.set_speed(v)
    assert len(rig.sim.ftms_writes) == n


async def test_stop_keeps_incline(rig_free):
    r = rig_free
    await r.running()
    await r.tm.set_incline(2.0)
    n = len(r.sim.ftms_writes)
    assert await r.tm.stop() is True
    # Nutzer-STOP bei gesetzter Steigung: kein Steigungsbefehl zwischen letztem Sollwert und STOP
    assert r.sim.ftms_writes[n:] == [STOP]
    assert r.sim.ftms_writes[n - 1] == P.incline_payload(2.0)
    assert r.sim.incline_set == 2.0


async def test_stop_without_incline_sends_only_stop(rig):
    await rig.running()
    assert await rig.tm.stop() is True
    assert rig.sim.ftms_writes[-1] == STOP and P.incline_payload(0.0) not in rig.sim.ftms_writes


async def test_hardware_fault(rig_free):
    r, tm, sim = rig_free, rig_free.tm, rig_free.sim
    await r.running()
    sim.inject_hardware_fault()
    await wait_until(lambda: "fault" in r.kinds(), what="fault-Ereignis")
    assert tm.telemetry.fault and tm.fault
    n = len(sim.ftms_writes)
    with pytest.raises(CommandNotAllowed):
        await tm.set_speed(2.0)
    with pytest.raises(CommandNotAllowed):
        await tm.set_incline(1.0)
    with pytest.raises(CommandNotAllowed):
        await tm.start()
    assert len(sim.ftms_writes) == n
    assert await tm.stop() is True
    assert sim.ftms_writes[-1] == STOP
    entries = await tm.read_errorlog()
    assert tm.new_errorlog_entries(entries) == [("904", "2026/01/02,12:00")]


async def test_rejected_stop_triggers_init_and_second_stop(rig):
    await rig.running()
    rig.sim.reject_next_stop = True
    assert await rig.tm.stop() is True
    assert rig.sim.ftms_writes[-3:] == [STOP, P.QZ_INIT, STOP]


async def test_stop_failing_twice_returns_false(rig):
    await rig.running()
    rig.sim.reject_next_stop = True
    orig = rig.sim._handle_ftms

    def always_reject(d):
        if d == STOP:
            rig.sim.reject_next_stop = True
        orig(d)
    rig.sim._handle_ftms = always_reject
    assert await rig.tm.stop() is False


async def test_connection_loss_while_running_reconnects_and_stops():
    """Richtlinie on_reconnect = "stop" (altes Verhalten)."""
    r = Rig(tm_cfg={"on_reconnect": "stop"})
    try:
        await _loss_reconnects_and_stops(r)
    finally:
        await r.close()


async def _loss_reconnects_and_stops(r):
    sim = r.sim
    await r.running()
    n = len(sim.ftms_writes)
    sim.inject_disconnect()
    await wait_until(lambda: "connection_lost" in r.kinds(), what="connection_lost")
    assert not r.tm.telemetry.connected
    with pytest.raises(NotConnected):
        await r.tm.set_speed(2.0)
    await wait_until(lambda: "reconnected" in r.kinds(), what="reconnected")
    await wait_until(lambda: STOP in sim.ftms_writes[n:], what="STOP nach Wiederverbindung")
    assert r.kinds()[:3] == ["connection_lost", "reconnected", "auto_stop"]
    assert r.tm.telemetry.connected
    await wait_until(lambda: sim.state == "QSWaitForStartRC", what="Band steht")
    # nach der Wiederverbindung wurde erneut initialisiert, bevor irgendetwas anderes geschrieben wurde
    assert sim.ftms_writes[n] == P.QZ_INIT


async def test_connection_loss_idle_no_stop(rig):
    await rig.ready()
    n = len(rig.sim.ftms_writes)
    rig.sim.inject_disconnect()
    await wait_until(lambda: "reconnected" in rig.kinds(), what="reconnected")
    assert STOP not in rig.sim.ftms_writes[n:]
    assert "auto_stop" not in rig.kinds()


async def test_reconnect_alarm_then_keeps_trying_and_stops_belt():
    """Ein während der Trennung angeforderter STOP wird unabhängig von der Richtlinie nachgeholt."""
    r = Rig()
    try:
        await _reconnect_alarm_stops_belt(r)
    finally:
        await r.close()


async def _reconnect_alarm_stops_belt(r):
    sim = r.sim
    sim.allow_reconnect = False
    await r.running()
    n = len(sim.ftms_writes)
    sim.inject_disconnect()
    await wait_until(lambda: "reconnect_failed" in r.kinds(), timeout=6, what="reconnect_failed")
    assert "reconnected" not in r.kinds() and not r.tm.telemetry.connected
    assert await r.tm.stop() is False          # ohne Verbindung kein STOP möglich (wird gemeldet)
    await asyncio.sleep(0.5)                   # es wird im Hintergrund weiter versucht
    assert r.kinds().count("reconnect_failed") == 1
    sim.allow_reconnect = True
    await wait_until(lambda: "reconnected" in r.kinds(), timeout=6, what="reconnected")
    await wait_until(lambda: STOP in sim.ftms_writes[n:], what="STOP nach später Wiederverbindung")
    ev = [e for e in r.events if e.kind == "reconnected"][0]
    assert ev.data["stop_pending_sent"] is True and ev.data["belt_running"] is True
    await wait_until(lambda: sim.state == "QSWaitForStartRC", what="Band steht")


async def test_status_stale_and_ok(rig, monkeypatch):
    from myrun_training.ble import treadmill as T
    monkeypatch.setattr(T, "TEXT_TIMEOUT_S", 0.4)
    r, tm, sim = rig, rig.tm, rig.sim
    await r.running()
    assert tm.status_age_s is not None and tm.telemetry.status_age_s is not None
    sim.inject_text_silence(True)
    await wait_until(lambda: "status_stale" in r.kinds(), what="status_stale")
    assert tm.telemetry.connected
    assert await tm.stop() is True              # FTMS ist vom Textkanal unabhängig
    assert sim.ftms_writes[-1] == STOP
    await asyncio.sleep(0.5)
    assert r.kinds().count("status_stale") == 1          # einmal je Episode
    sim.inject_text_silence(False)
    await wait_until(lambda: "status_ok" in r.kinds(), what="status_ok")
    assert r.kinds().index("status_ok") > r.kinds().index("status_stale")


async def test_status_age_none_before_first_status(rig):
    assert rig.tm.status_age_s is None and rig.tm.telemetry.status_age_s is None


async def test_stop_does_not_wait_for_text_channel(rig):
    r, tm, sim = rig, rig.tm, rig.sim
    await r.running()
    tm.config.byte_delay = 0.25                 # Textbefehle werden jetzt langsam (12 Zeichen = 3 s)
    slow = asyncio.create_task(tm.read_errorlog())
    await wait_until(tm._text_lock.locked, what="Textkanal belegt")
    t0 = time.monotonic()
    assert await tm.stop() is True
    dt = time.monotonic() - t0
    assert dt < 0.8, f"STOP dauerte {dt:.2f} s"
    assert not slow.done()
    assert sim.ftms_writes[-1] == STOP
    slow.cancel()
    tm.config.byte_delay = 0.0
    with pytest.raises(asyncio.CancelledError):
        await slow


async def test_only_whitelisted_writes_reach_device(rig_free):
    r, tm, sim = rig_free, rig_free.tm, rig_free.sim
    await r.running()
    await tm.set_speed(3.0)
    await tm.set_incline(2.0)
    await tm.read_errorlog()
    await tm.stop()
    n = len(sim.writes)
    for bad in ("@SETDATE#", "@RESET#", "@RPWM#"):
        with pytest.raises(CommandNotAllowed):
            await tm._text_cmd(bad)
    for bad in (bytes([4]), bytes([0x11, 0, 0]), bytes([8, 2]), bytes.fromhex("00 93")):
        with pytest.raises(CommandNotAllowed):
            await tm._ftms(bad)
    assert len(sim.writes) == n
    # Gesamtprotokoll: nur erlaubte Payloads/Befehle, nur erlaubte Characteristics
    for w in sim.ftms_writes:
        assert P.check_ftms_payload(w) == w
    assert set(sim.text_commands) <= P.ALLOWED_TEXT_COMMANDS
    assert {u for u, _ in sim.writes} <= {P.FTMS_CP, P.TG_WRITE}


async def test_lowest_layer_enforces_guard(rig):
    """Auch wer den Guard der oberen Schicht umgeht, kommt nicht über die Grenzen."""
    await rig.ready()
    n = len(rig.sim.writes)
    with pytest.raises(CommandNotAllowed):
        await rig.tm._ftms(P.speed_payload(10.0))          # globale Grenze 3,0
    with pytest.raises(CommandNotAllowed):
        await rig.tm._ftms(P.speed_payload(0.3))           # unter Mindesttempo
    with pytest.raises(CommandNotAllowed):
        await rig.tm._ftms(P.incline_payload(50.0))
    assert len(rig.sim.writes) == n


async def test_telemetry_subscription_and_to_dict(rig):
    q = rig.tm.subscribe()
    await rig.running()
    seen = []
    while not q.empty():
        seen.append(q.get_nowait())
    assert seen and seen[-1].connected
    d = seen[-1].to_dict()
    assert {"t", "wallclock", "connected", "state", "speed_set_kmh", "speed_meas_kmh", "incline_set_pct",
            "distance_m", "device_seconds", "fault", "last_message"} <= set(d)
    rig.tm.unsubscribe(q)


async def test_ftms_speed_is_setpoint_not_measurement(rig):
    await rig.running()
    await rig.tm.set_speed(3.0)
    # kurz nach dem Befehl: Soll sofort 3,0, Ist (aus MeasSpeed) noch darunter
    t = rig.tm.telemetry
    assert t.speed_set_kmh == 3.0 and (t.speed_meas_kmh or 0) < 3.0


async def test_disconnect_is_clean(rig):
    await rig.ready()
    await rig.tm.disconnect()
    assert not rig.tm.connected and "connection_lost" not in rig.kinds()
    with pytest.raises(NotConnected):
        await rig.tm.set_speed(2.0)


async def test_prepare_twice_sends_init_only_once_per_connection(rig):
    """Am echten MyRun (29.11.2026): zweites FTMS-Init auf derselben Verbindung -> 80 00 04. prepare() initialisiert
    deshalb nur einmal je Verbindung; ein dennoch gesendetes zweites Init wird toleriert."""
    r, tm, sim = rig, rig.tm, rig.sim
    await r.ready()
    rep = await tm.prepare()                     # z. B. Dienststart-Prüfung und danach „Training laden“
    assert rep.ready
    assert sim.ftms_writes.count(P.QZ_INIT) == 1
    await tm._init_device()                      # erzwungenes zweites Init: Gerät antwortet OPERATION_FAILED
    assert sim.ftms_writes.count(P.QZ_INIT) == 2
    await tm.start()                             # Steuerung funktioniert weiterhin
    await wait_until(lambda: (tm.telemetry.speed_meas_kmh or 0) > 0.3, what="Band läuft")
    assert await tm.stop()


async def test_new_connection_initialises_again(rig):
    r, tm, sim = rig, rig.tm, rig.sim
    await r.ready()
    await tm.disconnect()
    await tm.connect()
    await tm.prepare()
    assert sim.ftms_writes.count(P.QZ_INIT) == 2  # neue Verbindung -> erneut Init (Antwort SUCCESS)


# ----------------------------------------------------------------------------- Prüfsumme der Textantworten
@pytest.fixture
async def rig_quiet():
    """Statusschleife praktisch aus (deterministische Zählung der Textantworten), ohne niedrige Grenze."""
    r = Rig(cap=False)
    r.cfg.status_interval_s = 3600
    yield r
    await r.close()


async def test_sim_replies_have_valid_checksums(rig_quiet):
    await rig_quiet.ready()
    for cmd in ("@FWVER#", "@RERRORLOG#", "@STATUS#", "@RENC#", "@DUMPIO#"):
        assert P.frame_checksum_ok(await rig_quiet.tm._text_cmd(cmd)) is True, cmd
    assert rig_quiet.tm.telemetry.corrupt_replies == 0


async def test_corrupt_status_is_discarded_and_recovers(rig_quiet):
    from myrun_training.errors import CorruptReply
    r, tm, sim = rig_quiet, rig_quiet.tm, rig_quiet.sim
    await r.ready()
    await tm.start()
    await wait_until(lambda: sim.meas_speed > 0.3, what="Band läuft an")
    await tm._poll_status()
    await tm.set_incline(4.9)
    await wait_until(lambda: abs(sim.incline_meas - 4.9) < 0.05, what="Steigung erreicht")
    await tm._poll_status()
    assert tm.telemetry.incline_meas_pct == 4.9
    age = tm.status_age_s
    sim.inject_corrupt_replies(2)
    for n in (1, 2):
        with pytest.raises(CorruptReply):
            await tm._poll_status()
        assert tm.telemetry.corrupt_replies == n
        assert tm.telemetry.incline_meas_pct == 4.9              # keine 49.0 in der Telemetrie
    assert tm.status_age_s >= age                               # Alter springt nicht zurück
    info = await tm._poll_status()                              # beschädigte Antworten aufgebraucht
    assert info.last_adc_gradient == 4.9 and tm.telemetry.incline_meas_pct == 4.9
    assert tm.telemetry.corrupt_replies == 2


async def test_retry_once_then_error(rig_quiet):
    from myrun_training.errors import CorruptReply
    tm, sim = rig_quiet.tm, rig_quiet.sim
    await rig_quiet.ready()
    sim.inject_corrupt_replies(1)
    info = await tm.refresh_status()                            # einmal sofort erneut gelesen
    assert info.state == "QSWaitForStartRC" and tm.telemetry.corrupt_replies == 1
    sim.inject_corrupt_replies(2)
    with pytest.raises(CorruptReply):
        await tm.refresh_status()
    assert tm.telemetry.corrupt_replies == 3


async def test_start_retries_corrupt_status(rig_quiet):
    await rig_quiet.ready()
    rig_quiet.sim.inject_corrupt_replies(1)
    await rig_quiet.tm.start()
    await wait_until(lambda: rig_quiet.sim.meas_speed > 0.3, what="Band läuft")
    assert rig_quiet.tm.telemetry.corrupt_replies == 1


async def test_poll_loop_survives_corrupt_replies(rig, caplog):
    await rig.running()
    tm, sim = rig.tm, rig.sim
    with caplog.at_level("WARNING", logger="myrun_training.ble"):
        sim.inject_corrupt_replies(3)
        await wait_until(lambda: tm.telemetry.corrupt_replies >= 3, what="3 verworfene Antworten")
    assert sum("falscher Prüfsumme" in r.message for r in caplog.records) == 1     # Rate-Limit (1 WARN)
    await wait_until(lambda: sim.corrupt_replies_left == 0 and tm.status_age_s < 1.0, what="wieder normal")
    assert (tm.telemetry.incline_meas_pct or 0) < 10 and (tm.telemetry.speed_meas_kmh or 0) < 10
    assert not tm.status_is_stale or "status_stale" in rig.kinds()     # drei Zyklen in Folge können stale melden
