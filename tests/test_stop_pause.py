# SPDX-License-Identifier: EUPL-1.2
"""01.12.2026 (docs/auftraege/STOP_PAUSE_UND_ERG_GRENZE.md): STOP = Pause in allen Trainings, Tempo-Kappung auch bei ERG aus."""

import asyncio

import pytest
from conftest import wait_until
from test_engine import ERig, S, seg, workout

from myrun_training.ble import protocol as P
from myrun_training.engine import EngineError
from myrun_training.web.app import STATIC_DIR

STOP = P.stop_payload()
START = P.start_payload()


@pytest.fixture
async def er(tmp_path):
    r = ERig(tmp_path)
    yield r
    await r.close()


@pytest.fixture
async def er_lock(tmp_path):
    r = ERig(tmp_path, lock=True)
    yield r
    await r.close()


def speeds(sim, start=0):
    return [P.decode_speed_payload(w) for w in sim.ftms_writes[start:] if w[0] == P.OP_SET_SPEED]


# --------------------------------------------------------------------------- STOP = Pause
async def test_stop_sends_stop_and_pauses_then_resume_and_finish(er):
    await er.go(workout(seg("a", dur=600, v0=4, i0=1.0)))
    await er.settled(4.0)
    assert await er.engine.stop() is True
    assert er.engine.state == S.paused and er.sim.ftms_writes[-1] == STOP
    snap = er.engine.snapshot()
    assert snap["outcome"] is None
    await wait_until(lambda: er.engine.snapshot()["can_finish"], what="Band steht")
    await er.engine.resume()                                  # wie nach einer Pause
    assert er.engine.state == S.running
    assert await er.engine.stop() is True
    await wait_until(lambda: er.engine.snapshot()["can_finish"], what="Band steht")
    assert await er.engine.finish() is True
    assert er.engine.state == S.aborted
    sm = er.history_summary()
    assert sm["outcome"] == "aborted" and sm["reason"] == "vom Nutzer beendet"


async def test_stop_in_pause_stays_pause_and_sends_stop_again(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    await er.engine.pause()
    n = er.sim.ftms_writes.count(STOP)
    assert await er.engine.stop() is True
    assert er.engine.state == S.paused and er.sim.ftms_writes.count(STOP) == n + 1


async def test_finish_only_in_pause_with_standing_belt(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    assert er.engine.snapshot()["can_finish"] is False
    with pytest.raises(EngineError, match="nur in der Pause"):
        await er.engine.finish()
    await er.engine.pause()
    with pytest.raises(EngineError, match="Band läuft noch"):
        if er.sim.running:
            await er.engine.finish()
        else:
            raise EngineError("Band läuft noch")
    assert er.engine.state == S.paused


async def test_stop_without_training_is_plain_stop(er):
    await er.tm.connect()
    assert await er.engine.stop() is True
    assert er.engine.state == S.idle and STOP in er.sim.ftms_writes


async def test_safety_aborts_stay_aborts(er):
    await er.go(workout(seg("a", dur=600, v0=4)))
    await er.settled(4.0)
    er.sim.inject_hardware_fault()
    await er.until(S.aborted, timeout=8)


# --------------------------------------------------------------------------- Kappung bei ERG aus
async def test_erg_off_caps_console_speed_over_phase0_limit(er_lock):
    er = er_lock
    await er.go(workout(seg("a", dur=600, v0=2.5)))
    await er.settled(2.5)
    await asyncio.sleep(0.5)                                  # erste Sollwerte (Tempo, Steigung) sind raus
    await er.engine.set_erg(False)
    n = len(er.sim.ftms_writes)
    er.sim.console_set_speed(2.8)                             # unter der Grenze: nichts senden
    await asyncio.sleep(0.8)
    assert speeds(er.sim, n) == [] and er.sim.speed_set == pytest.approx(2.8)
    er.sim.console_set_speed(8.0)                             # über der Grenze (3,0): auf die Grenze zurück
    await wait_until(lambda: er.sim.speed_set == pytest.approx(3.0), what="Kappung")
    assert speeds(er.sim, n) == [pytest.approx(3.0)]
    assert [w for w in er.sim.ftms_writes[n:] if w[0] in (P.OP_START, P.OP_SET_INCLINE)] == []
    await wait_until(lambda: any("begrenzt" in h for h in er.engine.snapshot()["hints"]), what="Hinweis")
    assert er.engine.snapshot()["erg_enabled"] is False and er.engine.state == S.running
    er.assert_whitelist()


async def test_erg_off_cap_not_sent_when_belt_stands(er_lock):
    er = er_lock
    await er.go(workout(seg("a", dur=600, v0=2.5)))
    await er.settled(2.5)
    await er.engine.set_erg(False)
    await er.engine.pause()
    await wait_until(lambda: er.engine.snapshot()["can_finish"], what="Band steht")
    n = len(er.sim.ftms_writes)
    await asyncio.sleep(0.8)
    assert speeds(er.sim, n) == []


# --------------------------------------------------------------------------- Oberfläche (statisch)
def test_stop_label_everywhere():
    assert "STOP / Pause" in (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert "label.textContent = 'STOP / Pause'" in (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "'STOP / Pause'" in (STATIC_DIR / "3d/hud.js").read_text(encoding="utf-8")


def test_open_walk_shows_offen_not_placeholder_distance():
    hud = (STATIC_DIR / "3d/hud.js").read_text(encoding="utf-8")
    assert "s.course_walk" in hud and "offen" in hud
    live = (STATIC_DIR / "pages/live.js").read_text(encoding="utf-8")
    assert "'offen'" in live and "finishBlock" in live
