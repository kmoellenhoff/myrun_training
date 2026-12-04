# SPDX-License-Identifier: EUPL-1.2
import asyncio
import stat

import pytest
import httpx
from myrun_training.config import Config, PathsConfig
from myrun_training.web.app import create_app
from myrun_training.web.trainer_state import TrainerService


@pytest.mark.asyncio
async def test_trainer_device_lifecycle(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path)))
    app = create_app(cfg, sim=True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        st0 = (await c.get('/api/trainer')).json()
        assert not st0['connected'] and st0['known']['sim'] is True       # Simulator: ohne Merken die simulierte Rolle
        found = (await c.post('/api/trainer/scan')).json()
        assert len(found) == 1 and found[0]['services']
        assert (await c.put('/api/trainer/known', json=found[0])).status_code == 200
        assert stat.S_IMODE((tmp_path / 'trainer-sim.json').stat().st_mode) == 0o600
        assert not (tmp_path / 'trainer.json').exists()                   # echte gemerkte Rolle bleibt unberührt
        response = await c.post('/api/trainer/connect')
        assert response.status_code == 200, response.text
        assert response.json()['connected']
        assert not app.state.app_state.tm.connected
        assert (await c.post('/api/sim/trainer/console', json={'power_w': 180, 'cadence_rpm': 80})).status_code == 200
        assert (await c.post('/api/sim/trainer/console', json={'power_w': -1})).status_code == 400
        assert (await c.post('/api/trainer/disconnect')).status_code == 200
        assert (await c.delete('/api/trainer/known')).json()['known']['sim'] is True
        await app.state.app_state.trainer_service.close()


@pytest.mark.asyncio
async def test_prestart_timer(tmp_path):
    svc = TrainerService(tmp_path, sim=True, prestart_s=.03)
    row = (await svc.scan(.01))[0]
    svc.store.save(row['address'], row['name'])
    await svc.connect()
    svc.arm_prestart()
    await asyncio.sleep(.1)
    assert not svc.trainer.connected
    await svc.close()


@pytest.mark.asyncio
async def test_training_connect_bike_and_running_precedence(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from myrun_training.engine import EngineState

    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path))), sim=True)
    st = app.state.app_state
    st.trainer_service.prestart_s = .03
    row = (await st.trainer_service.scan(.01))[0]
    st.trainer_service.store.save(row["address"], row["name"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.post("/api/users", json={"id": "rider", "name": "Rider",
                      "ref_paces": {"10k": "6:00"}})).status_code == 201
        loaded = await c.post("/api/training/load_course", json={"user": "rider", "sport": "bike",
                              "course3d": {"kind": "island_terrain"}})
        assert loaded.status_code == 200, loaded.text
        response = await c.post("/api/training/connect", json={})
        assert response.status_code == 200 and response.json()["connected"]
        assert not st.tm.connected
        await asyncio.sleep(.1)
        assert not st.trainer_service.trainer.connected
        bike_engine = st.engine
        st.engine = SimpleNamespace(sport="run", state=EngineState.running)
        assert (await c.post("/api/trainer/connect")).status_code == 409
        assert (await c.post("/api/trainer/scan")).status_code == 409
        st.engine = bike_engine
    await st._stop_pump()
    await bike_engine.close()
    await st.hr.close()
    await st.trainer_service.close()


@pytest.mark.asyncio
async def test_failed_connection_can_be_retried(tmp_path):
    svc = TrainerService(tmp_path, sim=True, time_scale=3)
    row = (await svc.scan(.01))[0]
    svc.store.save(row['address'], row['name'])
    assert svc.sim_device.time_scale == 3
    svc.sim_device.set_available(False)
    with pytest.raises(Exception):
        await svc.connect()
    assert not svc.status()['connected']
    svc.sim_device.set_available(True)
    await svc.connect()
    assert svc.status()['connected']
    await svc.disconnect()
    await svc.connect()
    assert svc.status()['connected']
    await svc.close()


@pytest.mark.asyncio
async def test_sim_connects_without_remembered_trainer_real_store_untouched(tmp_path):
    (tmp_path / 'trainer.json').write_text('{"format": "myrun_training.trainer", "version": 1, '
                                           '"address": "AA:BB:CC:DD:EE:FF", "name": "Echt"}', encoding='utf-8')
    svc = TrainerService(tmp_path, sim=True)
    assert svc.status()['known']['address'] != 'AA:BB:CC:DD:EE:FF'
    await svc.connect()
    assert svc.status()['connected']
    await svc.close()
    real = TrainerService(tmp_path, sim=False)
    assert real.status()['known'] == {'address': 'AA:BB:CC:DD:EE:FF', 'name': 'Echt'}
    assert TrainerService(tmp_path / 'leer', sim=False).status()['known'] is None
