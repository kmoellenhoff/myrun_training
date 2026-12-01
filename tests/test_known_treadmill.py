# SPDX-License-Identifier: EUPL-1.2
"""Gemerkte Laufband-Adresse: Suchreihenfolge, Speichern/Vergessen, API und CLI (ohne echtes BLE)."""

import json
import os
import stat
import sys
import types
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from myrun_training.ble import known_device as KD
from myrun_training.ble import treadmill as T
from myrun_training.ble.factory import build_treadmill
from myrun_training.cli import main as cli_main
from myrun_training.config import Config, PathsConfig, TreadmillConfig
from myrun_training.engine.runner import ACTIVE
from myrun_training.safety import SafetyGuard
from myrun_training.web.app import create_app

ADDR_A = "AA:BB:CC:DD:EE:FF"
ADDR_B = "11:22:33:44:55:66"
ADDR_CFG = "AA:AA:AA:AA:AA:AA"


class FakeScanner:
    """Gefälschter BleakScanner: `present` = Adressen in Reichweite; `calls` protokolliert (Art, Wert, Timeout)."""
    present: dict[str, str] = {}
    calls: list[tuple] = []

    @classmethod
    async def find_device_by_address(cls, address, timeout=10.0):
        cls.calls.append(("addr", address, timeout))
        return SimpleNamespace(address=address, name=cls.present[address]) if address in cls.present else None

    @classmethod
    async def find_device_by_filter(cls, flt, timeout=10.0):
        cls.calls.append(("name", None, timeout))
        for a, n in cls.present.items():
            if flt(SimpleNamespace(name=n), SimpleNamespace(local_name=n)):
                return SimpleNamespace(address=a, name=n)
        return None


class FakeClient:
    def __init__(self, dev, disconnected_callback=None, timeout=None):
        self.dev = dev


@pytest.fixture
def ble(monkeypatch):
    FakeScanner.present, FakeScanner.calls = {}, []
    monkeypatch.setitem(sys.modules, "bleak", types.SimpleNamespace(BleakClient=FakeClient, BleakScanner=FakeScanner))
    return FakeScanner


def cfg_tm(address=""):
    return TreadmillConfig(address=address, name="MyRun", connect_timeout_s=20)


async def connect(tmp_path, address=""):
    c = await T.default_client_factory(cfg_tm(address), None, store=KD.KnownTreadmillStore(tmp_path))
    return c.dev.address


def stored(tmp_path):
    return json.loads((tmp_path / "treadmill.json").read_text())


async def test_name_find_remembers_address_with_mode_600(tmp_path, ble):
    ble.present = {ADDR_A: "MyRun 1234"}
    assert await connect(tmp_path) == ADDR_A
    d = stored(tmp_path)
    assert (d["format"], d["version"], d["address"], d["name"]) == ("myrun_training.treadmill", 1, ADDR_A, "MyRun 1234")
    assert d["learned_at"]
    assert stat.S_IMODE(os.stat(tmp_path / "treadmill.json").st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["treadmill.json"]       # keine Temp-Reste


async def test_next_connect_uses_known_address_with_short_timeout(tmp_path, ble):
    ble.present = {ADDR_A: "MyRun"}
    await connect(tmp_path)
    ble.calls.clear()
    assert await connect(tmp_path) == ADDR_A
    assert ble.calls == [("addr", ADDR_A, KD_T())]       # keine Namenssuche


def KD_T():
    return min(T.KNOWN_ADDRESS_TIMEOUT_S, 20 / 2)


async def test_known_not_found_falls_back_to_name_and_updates(tmp_path, ble):
    KD.KnownTreadmillStore(tmp_path).save(ADDR_A, "MyRun")
    ble.present = {ADDR_B: "MyRun"}
    assert await connect(tmp_path) == ADDR_B
    assert [c[0] for c in ble.calls] == ["addr", "name"]
    assert ble.calls[0][2] + ble.calls[1][2] == 20           # Gesamtdauer bleibt connect_timeout_s
    assert stored(tmp_path)["address"] == ADDR_B


async def test_known_found_means_no_rewrite_and_no_name_search(tmp_path, ble):
    KD.KnownTreadmillStore(tmp_path).save(ADDR_A, "MyRun")
    mt = (tmp_path / "treadmill.json").stat().st_mtime_ns
    ble.present = {ADDR_A: "MyRun"}
    await connect(tmp_path)
    assert [c[0] for c in ble.calls] == ["addr"]
    assert (tmp_path / "treadmill.json").stat().st_mtime_ns == mt


async def test_config_address_wins_and_remembers_nothing(tmp_path, ble):
    KD.KnownTreadmillStore(tmp_path).save(ADDR_A, "MyRun")
    ble.present = {ADDR_CFG: "MyRun", ADDR_A: "MyRun"}
    assert await connect(tmp_path, ADDR_CFG) == ADDR_CFG
    assert ble.calls == [("addr", ADDR_CFG, 20)]
    assert stored(tmp_path)["address"] == ADDR_A             # unverändert
    # Adresse aus config.toml nicht gefunden: Namenssuche wie bisher, aber nichts merken
    ble.present = {ADDR_B: "MyRun"}
    assert await connect(tmp_path, ADDR_CFG) == ADDR_B
    assert stored(tmp_path)["address"] == ADDR_A


async def test_broken_file_ignored_with_warning(tmp_path, ble, caplog):
    (tmp_path / "treadmill.json").write_text("{kaputt")
    ble.present = {ADDR_A: "MyRun"}
    with caplog.at_level("WARNING"):
        assert await connect(tmp_path) == ADDR_A
    assert "unbrauchbar" in caplog.text
    assert stored(tmp_path)["address"] == ADDR_A             # durch gültige Datei ersetzt


@pytest.mark.parametrize("content", ['{"format": "x", "version": 1, "address": "A"}', '[]',
                                     '{"format": "myrun_training.treadmill", "version": 1, "address": ""}'])
def test_invalid_content_ignored(tmp_path, content):
    (tmp_path / "treadmill.json").write_text(content)
    assert KD.KnownTreadmillStore(tmp_path).load() is None


async def test_not_found_raises(tmp_path, ble):
    with pytest.raises(T.NotConnected):
        await connect(tmp_path)
    assert not (tmp_path / "treadmill.json").exists()


async def test_save_failure_does_not_break_connect(tmp_path, ble):
    blocker = tmp_path / "datei"
    blocker.write_text("x")
    ble.present = {ADDR_A: "MyRun"}
    c = await T.default_client_factory(cfg_tm(), None, store=KD.KnownTreadmillStore(blocker / "sub"))
    assert c.dev.address == ADDR_A


def test_sim_remembers_nothing(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path)))
    tm, dev, _ = build_treadmill(cfg, SafetyGuard(cfg.limits), sim=True, time_scale=30.0)
    assert dev is not None and getattr(tm._factory, "func", None) is not T.default_client_factory
    app = create_app(cfg, sim=True, time_scale=30.0)
    assert app.state.app_state.known_treadmill is None
    assert not (tmp_path / "treadmill.json").exists()


def test_real_build_uses_store(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path)))
    tm, dev, _ = build_treadmill(cfg, SafetyGuard(cfg.limits), sim=False)
    assert dev is None and tm._factory.func is T.default_client_factory
    assert tm._factory.keywords["store"].path == tmp_path / "treadmill.json"


# --------------------------------------------------------------------------- API
def real_client(tmp_path, address=""):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path)),
                 treadmill=TreadmillConfig(address=address, connect_on_start=False))
    return TestClient(create_app(cfg, sim=False))


def test_api_info_and_forget(tmp_path):
    with real_client(tmp_path) as c:
        r = c.get("/api/treadmill/known").json()
        assert r["remembered"] is False and r["address"] is None and r["config_address"] is False
        KD.KnownTreadmillStore(tmp_path).save(ADDR_A, "MyRun")
        r = c.get("/api/treadmill/known").json()
        assert r["remembered"] and r["address"] == ADDR_A and r["name"] == "MyRun" and r["learned_at"]
        assert c.delete("/api/treadmill/known", headers={"origin": "http://boese.example"}).status_code == 403
        assert (tmp_path / "treadmill.json").exists()
        r = c.delete("/api/treadmill/known", headers={"origin": "http://testserver"})
        assert r.status_code == 200 and r.json()["remembered"] is False
        assert not (tmp_path / "treadmill.json").exists()
        assert c.delete("/api/treadmill/known").status_code == 200      # idempotent


def test_api_config_address_hint(tmp_path):
    with real_client(tmp_path, ADDR_CFG) as c:
        r = c.get("/api/treadmill/known").json()
        assert r["config_address"] is True and ADDR_CFG not in json.dumps(r)


def test_api_forget_409_during_training(tmp_path):
    with real_client(tmp_path) as c:
        KD.KnownTreadmillStore(tmp_path).save(ADDR_A, "MyRun")
        c.app.state.app_state.engine = SimpleNamespace(state=next(iter(ACTIVE)))
        r = c.delete("/api/treadmill/known")
        assert r.status_code == 409
        assert (tmp_path / "treadmill.json").exists()
        c.app.state.app_state.engine = None


def test_api_sim(tmp_path):
    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path)))
    with TestClient(create_app(cfg, sim=True, time_scale=30.0)) as c:
        r = c.get("/api/treadmill/known").json()
        assert r["sim"] is True and r["remembered"] is False
        assert c.delete("/api/treadmill/known").status_code == 409


# --------------------------------------------------------------------------- CLI
def test_cli_info_and_forget(tmp_path, capsys, monkeypatch):
    conf = tmp_path / "c.toml"
    conf.write_text(f'[paths]\ndata_dir = "{tmp_path / "d"}"\n')
    run = lambda *a: (cli_main(["--config", str(conf), "treadmill", *a]), capsys.readouterr().out)[1]
    assert "Noch kein" in run("info")
    KD.KnownTreadmillStore(tmp_path / "d").save(ADDR_A, "MyRun")
    assert ADDR_A in run("info")
    assert "vergessen" in run("forget")
    assert "kein Laufband gemerkt" in run("forget")
