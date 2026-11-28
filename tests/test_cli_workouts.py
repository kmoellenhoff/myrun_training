# SPDX-License-Identifier: EUPL-1.2
from pathlib import Path

import pytest

from myrun_training.cli import main
from myrun_training.workouts.library import default_examples_dir

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg(tmp_path):
    c = tmp_path / "config.toml"
    c.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    return ["--config", str(c)]


def run(cfg, capsys, *args):
    rc = main(cfg + list(args))
    return rc, capsys.readouterr().out


def test_users_flow(cfg, capsys):
    assert run(cfg, capsys, "users", "list") == (0, "Keine Nutzer angelegt.\n")
    assert run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "5:00",
               "--pace-5k", "4:45", "--hr-max", "185")[0] == 0
    assert run(cfg, capsys, "users", "add", "--id", "ben", "--name", "Ben", "--pace-10k", "6:00")[0] == 0
    rc, o = run(cfg, capsys, "users", "list")
    assert "anna" in o and "ben" in o and "10 km 5:00" in o
    rc, o = run(cfg, capsys, "users", "show", "anna")
    assert rc == 0 and "Maximalpuls: 185" in o
    assert run(cfg, capsys, "users", "add", "--id", "anna", "--name", "A", "--pace-10k", "5:00")[0] == 2
    assert run(cfg, capsys, "users", "add", "--id", "x", "--name", "X", "--pace-10k", "1:00")[0] == 2
    assert run(cfg, capsys, "users", "delete", "ben", "--yes")[0] == 0
    assert run(cfg, capsys, "users", "show", "ben")[0] == 2


def test_users_delete_confirmation(cfg, capsys, monkeypatch):
    run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "5:00")
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert run(cfg, capsys, "users", "delete", "anna")[0] == 1
    monkeypatch.setattr("builtins.input", lambda _: "j")
    assert run(cfg, capsys, "users", "delete", "anna")[0] == 0


def test_workouts_flow(cfg, capsys, tmp_path):
    run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "5:00")
    rc, o = run(cfg, capsys, "workouts", "list", "--user", "anna")
    assert rc == 0 and "intervalle-5x3min" in o and "min," in o
    rc, o = run(cfg, capsys, "workouts", "show", "intervalle-5x3min", "--user", "anna")
    assert rc == 0 and "12,6" in o and "Steigung" in o and "Gesamt" in o
    zwo = default_examples_dir() / "zwo" / "beispiel_intervalle.zwo"
    rc, o = run(cfg, capsys, "workouts", "import", str(zwo))
    assert rc == 0 and "beispiel_intervalle" in o
    assert run(cfg, capsys, "workouts", "import", str(zwo))[0] == 2
    out_file = tmp_path / "out.zwo"
    rc, o = run(cfg, capsys, "workouts", "export", "intervalle-5x3min", "--user", "anna", "-o", str(out_file))
    assert rc == 0 and "keine Steigung" in o and "IntervalsT" in out_file.read_text(encoding="utf-8")
    assert run(cfg, capsys, "workouts", "export", "distanz-test-3km")[0] == 2
    assert run(cfg, capsys, "workouts", "show", "gibts-nicht", "--user", "anna")[0] == 2
