# SPDX-License-Identifier: EUPL-1.2
from pathlib import Path

import pytest

from myrun_training.users import UserProfile
from myrun_training.workouts.library import WorkoutLibrary
from myrun_training.workouts.model import Segment, Workout, WorkoutError

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "src" / "myrun_training" / "examples" / "workouts"
USER = UserProfile(id="u", name="U", ref_paces_s_per_km={"10k": 300.0})


def wo(wid="a", name="A"):
    return Workout(id=wid, name=name, tags=["t"], blocks=[Segment(duration_s=600, pace_pct_start=100)])


def test_save_get_list_delete(tmp_path):
    lib = WorkoutLibrary(tmp_path / "w")
    assert lib.list() == []
    lib.save(wo())
    assert lib.get("a").name == "A"
    with pytest.raises(WorkoutError, match="existiert bereits"):
        lib.save(wo())
    lib.save(wo(name="B"), overwrite=True)
    assert lib.get("a").name == "B"
    assert lib.list()[0]["est_duration_s"] is None and lib.list()[0]["segments"] == 1
    e = lib.list(USER)[0]
    assert e["est_duration_s"] == 600 and e["est_distance_m"] == pytest.approx(2000)
    assert not list((tmp_path / "w").glob("*.tmp"))
    lib.delete("a")
    with pytest.raises(WorkoutError):
        lib.get("a")


def test_id_traversal_rejected(tmp_path):
    with pytest.raises(WorkoutError):
        WorkoutLibrary(tmp_path).get("../evil")


def test_examples_and_zwo_import_export(tmp_path):
    lib = WorkoutLibrary(tmp_path / "w")
    assert lib.ensure_examples(EXAMPLES) == 3
    assert lib.ensure_examples(EXAMPLES) == 0          # nicht leer
    ids = {e["id"] for e in lib.list(USER)}
    assert {"einlaufen-20min", "intervalle-5x3min", "distanz-test-3km"} <= ids
    w, warns = lib.import_zwo_file(EXAMPLES / "zwo" / "beispiel_intervalle.zwo")
    assert w.id == "beispiel_intervalle" and warns == []
    with pytest.raises(WorkoutError, match="existiert bereits"):
        lib.import_zwo_file(EXAMPLES / "zwo" / "beispiel_intervalle.zwo")
    xml, _ = lib.export_zwo("intervalle-5x3min", USER)
    assert "IntervalsT" in xml and 'Repeat="5"' in xml
    xml, warns = lib.export_zwo("distanz-test-3km", USER)
    assert "Distanz in Zeit umgerechnet" in warns


def test_import_from_bytes(tmp_path):
    lib = WorkoutLibrary(tmp_path)
    data = b'<workout_file><name>X</name><sportType>run</sportType><workout><SteadyState Duration="60" Power="1"/></workout></workout_file>'
    w, _ = lib.import_zwo_file(data, "x.zwo")
    assert lib.exists(w.id)
