# SPDX-License-Identifier: EUPL-1.2
import logging
from pathlib import Path

import pytest

from myrun_training import config as C
from myrun_training.errors import ConfigError

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.delenv(C.ENV_VAR, raising=False)
    monkeypatch.setattr(C, "SYSTEM_PATH", tmp_path / "nonexistent_etc.toml")
    monkeypatch.setattr(C, "USER_PATH", tmp_path / "nonexistent_user.toml")


def write(tmp_path, text, name="c.toml"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_defaults():
    cfg = C.load_config()
    assert cfg.source is None
    assert cfg.treadmill.address == "" and cfg.treadmill.name == "MyRun" and cfg.treadmill.byte_delay == 0.04
    assert cfg.limits.max_speed_kmh == 20.0 and cfg.limits.max_incline_pct == 12.0
    assert cfg.web.port == 8080 and cfg.simulator.time_scale == 1.0
    assert cfg.workouts_path == cfg.data_path / "workouts"
    assert "~" not in str(cfg.data_path)
    assert cfg.trainer == C.TrainerConfig(-10, 15, 9)


def test_trainer_configuration(tmp_path):
    cfg = C.load_config(write(tmp_path, "[trainer]\nmin_grade_pct = -5\n"
                                        "max_grade_pct = 8\nbike_weight_kg = 11\n"))
    assert cfg.trainer == C.TrainerConfig(-5, 8, 11)


def test_old_config_with_max_power_w_still_loads(tmp_path):
    cfg = C.load_config(write(tmp_path, "[trainer]\nmax_power_w = 250\nmin_grade_pct = -5\n"))
    assert cfg.trainer.min_grade_pct == -5
    assert not hasattr(cfg.trainer, "max_power_w")


@pytest.mark.asyncio
async def test_trainer_service_uses_configured_limits(tmp_path):
    from myrun_training.web.trainer_state import TrainerService

    cfg = C.Config(trainer=C.TrainerConfig(-5, 8, 11))
    service = TrainerService(tmp_path, sim=True, config=cfg)
    row = (await service.scan(.01))[0]
    service.store.save(row["address"], row["name"])
    try:
        await service.connect()
        assert service.config.bike_weight_kg == 11
        assert (service.trainer.min_grade_pct, service.trainer.max_grade_pct) == (-5, 8)
    finally:
        await service.close()


@pytest.mark.parametrize("setting", ["min_grade_pct = -31", "min_grade_pct = 1", "max_grade_pct = 31",
                                      "max_grade_pct = -1", "bike_weight_kg = 0"])
def test_invalid_trainer_configuration(tmp_path, setting):
    with pytest.raises(ConfigError):
        C.load_config(write(tmp_path, "[trainer]\n" + setting + "\n"))


def test_load_from_file(tmp_path):
    p = write(tmp_path, '[treadmill]\naddress = "XX"\nbyte_delay = 0.05\n[limits]\nmax_speed_kmh = 15\n'
                        '[paths]\ndata_dir = "~/x"\nworkouts_dir = "/tmp/w"\n[web]\nport = 9000\n')
    cfg = C.load_config(p)
    assert cfg.source == p
    assert cfg.treadmill.address == "XX" and cfg.treadmill.byte_delay == 0.05
    assert cfg.limits.max_speed_kmh == 15.0 and isinstance(cfg.limits.max_speed_kmh, float)
    assert cfg.web.port == 9000
    assert cfg.data_path == Path("~/x").expanduser() and cfg.workouts_path == Path("/tmp/w")


def test_env_var(tmp_path, monkeypatch):
    p = write(tmp_path, "[web]\nport = 9123\n")
    monkeypatch.setenv(C.ENV_VAR, str(p))
    assert C.load_config().web.port == 9123
    monkeypatch.setenv(C.ENV_VAR, str(tmp_path / "fehlt.toml"))
    with pytest.raises(ConfigError, match="nicht gefunden"):
        C.load_config()


def test_search_order_user_file(tmp_path, monkeypatch):
    p = write(tmp_path, "[web]\nport = 9555\n", "user.toml")
    monkeypatch.setattr(C, "USER_PATH", p)
    assert C.load_config().web.port == 9555
    q = write(tmp_path, "[web]\nport = 9666\n", "explicit.toml")
    assert C.load_config(q).web.port == 9666           # explizit vor Suchpfad


def test_unknown_keys_warn(tmp_path, caplog):
    p = write(tmp_path, "[treadmill]\nfoo = 1\n[unbekannt]\nx = 2\n")
    with caplog.at_level(logging.WARNING, logger="myrun_training.config"):
        cfg = C.load_config(p)
    assert cfg.treadmill.name == "MyRun"
    assert "foo" in caplog.text and "unbekannt" in caplog.text


@pytest.mark.parametrize("text, fragment", [
    ('[limits]\nmax_speed_kmh = "schnell"\n', "erwartet eine Zahl"),
    ('[limits]\nmax_speed_kmh = true\n', "erwartet eine Zahl"),
    ('[treadmill]\naddress = 5\n', "Text"),
    ('[web]\nport = 80.5\n', "ganze Zahl"),
    ('[limits]\nmax_speed_kmh = 30\n', "höchstens 25"),
    ('[limits]\nmax_incline_pct = 20\n', "max_incline_pct"),
    ('[limits]\nmin_speed_kmh = 25\nmax_speed_kmh = 20\n', "min_speed_kmh"),
    ('[limits]\nmin_incline_pct = 13\n', "min_incline_pct"),
    ('[treadmill]\nbyte_delay = -1\n', "byte_delay"),
    ('[web]\nport = 0\n', "port"),
    ('[limits]\nmax_speed_kmh = nan\n', "endlich"),
    ('[limits\n', "kein gültiges TOML"),
    ('limits = 3\n', "Abschnitt"),
])
def test_errors(tmp_path, text, fragment):
    with pytest.raises(ConfigError, match=fragment):
        C.load_config(write(tmp_path, text))


def test_example_config_loads_and_has_no_address():
    cfg = C.load_config(ROOT / "install" / "config.example.toml")
    assert cfg.treadmill.address == ""
    assert cfg.limits.max_speed_kmh == 20.0
    # alle Schlüssel der Dataclasses stehen in der Beispieldatei
    import dataclasses
    text = (ROOT / "install" / "config.example.toml").read_text(encoding="utf-8")
    for sec in ("treadmill", "limits", "paths", "web", "simulator"):
        for f in dataclasses.fields(type(getattr(cfg, sec))):
            assert f.name in text, f"{sec}.{f.name} fehlt in config.example.toml"


def test_removed_phase0_keys_are_ignored_with_hint(tmp_path, caplog):
    p = write(tmp_path, "[limits]\nmax_speed_kmh = 15\nphase0_lock = true\nphase0_max_speed_kmh = 3.0\n")
    with caplog.at_level(logging.WARNING, logger="myrun_training.config"):
        cfg = C.load_config(p)
    assert cfg.limits.max_speed_kmh == 15.0 and not hasattr(cfg.limits, "phase0_lock")
    assert caplog.text.count("Phase-0-Sperre entfernt, Schlüssel") == 1
    assert "phase0_lock" in caplog.text and "phase0_max_speed_kmh" in caplog.text
    assert "unbekannt" not in caplog.text


def test_fit_section_defaults_and_validation(tmp_path):
    import pytest
    from myrun_training.config import ConfigError, load_config
    assert load_config(None).fit.base_altitude_m == 100.0 and load_config(None).fit.sub_sport == "treadmill"
    p = tmp_path / "c.toml"
    p.write_text('[fit]\nbase_altitude_m = 250\nsub_sport = "virtual_activity"\n')
    c = load_config(p)
    assert c.fit.base_altitude_m == 250.0 and c.fit.sub_sport == "virtual_activity"
    p.write_text('[fit]\nsub_sport = "rudern"\n')
    with pytest.raises(ConfigError):
        load_config(p)
    p.write_text('[fit]\nbase_altitude_m = -5\n')
    with pytest.raises(ConfigError):
        load_config(p)
