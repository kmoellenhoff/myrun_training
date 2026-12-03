# SPDX-License-Identifier: EUPL-1.2
"""CLI: train erzeugt activity.fit; fit export; garmin status/login/upload/logout/devices (garminconnect gemockt)."""

import getpass
import json

import importlib.util

import pytest
from fitdata import START, synthetic_run
from test_cli_train import SIM, _prepare, cfg, run  # noqa: F401  (cfg ist eine Fixture)
from test_garmin import EMAIL, FAKE_GC, MFA_CODE, PASSWORD, FakeGarmin, secrets_in_tree

import myrun_training.fit.garmin as G
from myrun_training.history import HistoryStore

fitdecode = pytest.importorskip("fitdecode")
# Ohne Extra `garmin` (pip install -e '.[dev]') werden die Tests, die Fit File Faker/garminconnect brauchen, übersprungen.
needs_garmin_extra = pytest.mark.skipif(
    importlib.util.find_spec("fit_file_faker") is None or importlib.util.find_spec("garminconnect") is None,
    reason="Extra 'garmin' nicht installiert (fit-file-faker, garminconnect)")


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(G, "_gc", lambda: FAKE_GC)
    monkeypatch.delenv("GARMINTOKENS", raising=False)
    FakeGarmin.cfg, FakeGarmin.created = {}, []


def test_train_creates_valid_fit(cfg, capsys, tmp_path):
    _prepare(cfg, capsys, tmp_path)
    rc, o = run(cfg, capsys, *SIM, "train", "--user", "anna", "--workout", "kurz", "--yes")
    assert rc == 0, o
    assert "FIT-Datei:" in o
    runs = list((tmp_path / "data/history/anna").iterdir())
    fit = runs[0] / "activity.fit"
    assert fit.is_file()
    with fitdecode.FitReader(str(fit)) as r:
        names = [f.name for f in r if f.frame_type == fitdecode.FIT_FRAME_DATA]
    assert names.count("record") >= 3 and "session" in names and "lap" in names and "activity" in names
    sdk = pytest.importorskip("garmin_fit_sdk")
    assert sdk.Decoder(sdk.Stream.from_file(str(fit))).check_integrity()
    s = json.loads((runs[0] / "summary.json").read_text(encoding="utf-8"))
    assert s["fit"]["state"] == "ok"


def _saved_run(tmp_path):
    hs = HistoryStore(tmp_path / "data")
    summary, samples = synthetic_run()
    return hs.save("anna", "test", START, summary, samples)


@needs_garmin_extra
def test_fit_export_command(cfg, capsys, tmp_path):
    run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "6:00")
    rid = _saved_run(tmp_path)
    rc, o = run(cfg, capsys, "fit", "export", "--user", "anna", rid)
    assert rc == 0 and "activity.fit" in o
    rc, o = run(cfg, capsys, "fit", "export", "--user", "anna", "--garmin", rid)
    assert rc == 0 and "activity_garmin.fit" in o
    assert (tmp_path / "data/history/anna" / rid / "activity_garmin.fit").is_file()
    assert run(cfg, capsys, "fit", "export", "--user", "anna", "20200101_000000_x")[0] == 2


@needs_garmin_extra
def test_garmin_status_login_upload_logout(cfg, capsys, tmp_path, monkeypatch):
    run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "6:00")
    rid = _saved_run(tmp_path)
    rc, o = run(cfg, capsys, "garmin", "status", "--user", "anna")
    assert rc == 0 and "nicht hinterlegt" in o and "Fit File Faker ja" in o
    assert run(cfg, capsys, "garmin", "upload", "--user", "anna", rid)[0] == 2        # noch nicht angemeldet
    # Anmeldung mit MFA: Passwort nur per getpass, E-Mail per Parameter, Code per Eingabe
    FakeGarmin.cfg = {"mfa": True}
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": PASSWORD)
    codes = iter(["000000", MFA_CODE])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(codes))
    rc, o = run(cfg, capsys, "garmin", "login", "--user", "anna", "--email", EMAIL)
    assert rc == 0 and "nur das Token" in o and PASSWORD not in o and EMAIL not in o
    assert secrets_in_tree(tmp_path / "data", PASSWORD, EMAIL) == []
    rc, o = run(cfg, capsys, "garmin", "status", "--user", "anna")
    assert "Garmin-Konto: hinterlegt" in o and PASSWORD not in o
    rc, o = run(cfg, capsys, "garmin", "upload", "--user", "anna", rid)
    assert rc == 0 and "hochgeladen" in o
    FakeGarmin.cfg = {"upload": "409"}
    rc, o = run(cfg, capsys, "garmin", "upload", "--user", "anna", rid)
    assert rc == 0 and "bereits vorhanden" in o
    FakeGarmin.cfg = {"upload": "net"}
    rc, o = run(cfg, capsys, "garmin", "upload", "--user", "anna", rid)
    assert rc == 3 and "fehlgeschlagen" in o and PASSWORD not in o
    rc, o = run(cfg, capsys, "garmin", "logout", "--user", "anna")
    assert rc == 0
    assert "nicht hinterlegt" in run(cfg, capsys, "garmin", "status", "--user", "anna")[1]


def test_garmin_login_wrong_password(cfg, capsys, tmp_path, monkeypatch):
    run(cfg, capsys, "users", "add", "--id", "anna", "--name", "Anna", "--pace-10k", "6:00")
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "pw-xyz-wrong")
    rc, o = run(cfg, capsys, "garmin", "login", "--user", "anna", "--email", EMAIL)
    assert rc == 2 and "abgelehnt" in o and "pw-xyz-wrong" not in o


@needs_garmin_extra
def test_garmin_devices(cfg, capsys):
    rc, o = run(cfg, capsys, "garmin", "devices")
    assert rc == 0 and "Forerunner 965" in o and "4315" in o


def test_train_with_auto_upload(cfg, capsys, tmp_path, monkeypatch):
    _prepare(cfg, capsys, tmp_path)
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": PASSWORD)
    assert run(cfg, capsys, "garmin", "login", "--user", "anna", "--email", EMAIL)[0] == 0
    from myrun_training.users import UserStore
    store = UserStore(tmp_path / "data")
    u = store.get("anna")
    u.garmin.upload_enabled = True
    store.save(u)
    # VORÜBERGEHEND (Entwicklung): Simulator-Läufe laden nie automatisch hoch (kein Upload-Status im Lauf)
    rc, o = run(cfg, capsys, *SIM, "train", "--user", "anna", "--workout", "kurz", "--yes")
    assert rc == 0 and "Garmin-Upload:" in o and "Garmin-Upload: -" in o, o
    run_id = next(iter(sorted((tmp_path / "data" / "history" / "anna").iterdir()))).name
    s = HistoryStore(tmp_path / "data").get("anna", run_id)
    assert s["simulated"] is True and "upload" not in s
