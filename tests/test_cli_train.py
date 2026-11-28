# SPDX-License-Identifier: EUPL-1.2
import pytest

from myrun_training.cli import main
from myrun_training.workouts.library import WorkoutLibrary
from myrun_training.workouts.model import Segment, Workout

SIM = ["--sim", "--time-scale", "40"]


@pytest.fixture
def cfg(tmp_path):
    c = tmp_path / "config.toml"
    c.write_text(f'[paths]\ndata_dir = "{tmp_path / "data"}"\n[limits]\nphase0_lock = false\n', encoding="utf-8")
    return ["--config", str(c)]


def run(cfg, capsys, *args):
    rc = main(cfg + list(args))
    return rc, capsys.readouterr().out


def _prepare(cfg, capsys, tmp_path):
    run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "6:00")
    WorkoutLibrary(tmp_path / "data" / "workouts").save(Workout(id="kurz", name="Kurz", blocks=[
        Segment(label="A", duration_s=3, speed_mode="absolute", speed_kmh_start=4, speed_kmh_end=4),
        Segment(label="B", duration_s=3, speed_mode="absolute", speed_kmh_start=5, speed_kmh_end=5,
                incline_pct_start=1, incline_pct_end=1)]))


def test_train_sim_and_history(cfg, capsys, tmp_path):
    _prepare(cfg, capsys, tmp_path)
    rc, o = run(cfg, capsys, *SIM, "train", "--user", "anna", "--workout", "kurz", "--yes")
    assert rc == 0, o
    assert "Schritt 1/2" in o and "Ergebnis: beendet" in o and "Historie:" in o and "SICHERHEITSHINWEIS" in o
    rc, o = run(cfg, capsys, "history", "list", "--user", "anna")
    assert rc == 0 and "Kurz" in o and "beendet" in o
    run_id = o.split(" | ")[0].strip()
    rc, o = run(cfg, capsys, "history", "show", "--user", "anna", run_id)
    assert rc == 0 and "Ergebnis: beendet" in o and "STOP bestätigt: ja" in o and "fertig" in o
    assert run(cfg, capsys, "history", "show", "--user", "anna", "20200101_000000_x")[0] == 2


def test_train_errors(cfg, capsys, tmp_path, monkeypatch):
    assert run(cfg, capsys, *SIM, "train", "--user", "nobody", "--workout", "kurz", "--yes")[0] == 2
    _prepare(cfg, capsys, tmp_path)
    assert run(cfg, capsys, *SIM, "train", "--user", "anna", "--workout", "gibts-nicht", "--yes")[0] == 2
    monkeypatch.setattr("builtins.input", lambda _: "nein")
    rc, o = run(cfg, capsys, *SIM, "train", "--user", "anna", "--workout", "kurz")
    assert rc == 1 and "Nicht bestätigt" in o
    rc, o = run(cfg, capsys, "history", "list", "--user", "anna")
    assert "Keine Trainings" in o
