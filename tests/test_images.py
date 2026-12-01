# SPDX-License-Identifier: EUPL-1.2
"""Übersichts- und Diagrammbild (Pillow), Übersichtsdaten und Web-API der Bilder."""

import io

import pytest
from fastapi.testclient import TestClient
from fitdata import START, synthetic_run
from PIL import Image
from test_web import USER, make_config, wait, wk

from myrun_training.history import HistoryError, HistoryStore
from myrun_training.images import render_charts, render_overview
from myrun_training.overview import build_overview
from myrun_training.virtual_course import load_course
from myrun_training.web.app import create_app


def png_size(blob):
    im = Image.open(io.BytesIO(blob))
    im.load()
    assert im.format == "PNG"
    return im.size


def test_overview_data_texts_laps_and_zones():
    summary, samples = synthetic_run()
    d = build_overview(summary, samples, "Läufer A", 150)
    st = {s["key"]: s["value"] for s in d["stats"]}
    assert st["elapsed"] == "02:00" and st["max_speed"] == "3,0" and st["avg_hr"] == "115"
    assert d["user_name"] == "Läufer A" and d["outcome_text"] == "Beendet"
    assert [lap["label"] for lap in d["laps"]] == ["A", "B"] and d["laps"][1]["incline"] == "2,0 %"
    assert d["laps"][0]["pace"] == "24:00" and d["lap_marks_s"] == [60.0]
    assert abs(sum(z["percent"] for z in d["zones"]) - 100) < 0.5 and d["has_hr"]
    # ohne Maximalpuls keine Zonen, ohne HF keine HF-Werte
    assert build_overview(summary, samples, "x", None)["zones"] == []
    s2, smp2 = synthetic_run(with_hr=False)
    s2["totals"].update(avg_hr_bpm=None, max_hr_bpm=None)
    d2 = build_overview(s2, smp2, "x", 150)
    assert not d2["has_hr"] and d2["zones"] == [] and "avg_hr" not in {s["key"] for s in d2["stats"]}


@pytest.mark.parametrize("hr_max,with_hr", [(190, True), (None, True), (190, False)])
def test_images_render_with_and_without_hr(hr_max, with_hr):
    summary, samples = synthetic_run(with_hr=with_hr)
    d = build_overview(summary, samples, "Läufer A", hr_max)
    w, h = png_size(render_overview(d))
    assert w == 1080 and h >= 1350
    assert png_size(render_charts(d)) == (1600, 900)


def test_images_with_course_aborted_and_many_laps():
    summary, samples = synthetic_run()
    summary.update(outcome="aborted", reason="Abbruch durch Nutzer", virtual_course={"course": "klaus_island"})
    summary["laps"] = summary["laps"] * 20                              # 40 Runden: Tabelle wird gekürzt
    d = build_overview(summary, samples, "Läufer A", 190)
    course = load_course("klaus_island")
    track = {"points": [list(course.position_at(x)) for x in range(0, 2000, 50)]}
    w, h = png_size(render_overview(d, course, track))
    assert w == 1080 and h > 1350 and d["outcome_text"] == "Abgebrochen"
    empty = build_overview(summary, [], "x", None)                      # ohne Messwerte bricht nichts
    assert png_size(render_charts(empty)) == (1600, 900) and png_size(render_overview(empty))[0] == 1080


def test_history_make_images_status_and_errors(tmp_path, monkeypatch):
    hs = HistoryStore(tmp_path)
    summary, samples = synthetic_run()
    rid = hs.save("anna", "test", START, summary, samples)
    info = hs.make_images("anna", rid, "Anna", 190)
    assert info["state"] == "ok" and hs.get("anna", rid)["images"]["state"] == "ok"
    f = hs.files("anna", rid)
    assert f["overview_png"] and f["charts_png"]
    assert png_size(hs.image_path("anna", rid, "overview").read_bytes())[0] == 1080
    assert not list((tmp_path / "history/anna" / rid).glob(".*.tmp"))
    with pytest.raises(HistoryError):
        hs.image_path("anna", rid, "../x")
    import myrun_training.images as I
    monkeypatch.setattr(I, "render_charts", lambda d: (_ for _ in ()).throw(RuntimeError("kaputt")))
    with pytest.raises(HistoryError):
        hs.make_images("anna", rid, "Anna", 190)
    assert hs.get("anna", rid)["images"]["state"] == "failed"
    assert (tmp_path / "history/anna" / rid / "summary.json").is_file()   # Lauf bleibt gespeichert


@pytest.fixture
def client(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=30.0)
    with TestClient(app) as c:
        assert c.post("/api/users", json=dict(USER, hr_max=190)).status_code == 201
        yield c


def test_images_created_at_training_end_and_served(client):
    assert client.post("/api/workouts", json=wk("img30", dur=30)).status_code in (201, 409)
    assert client.post("/api/training/load", json={"user": "anna", "workout": "img30"}).status_code == 200
    assert client.post("/api/training/start", json={"confirm": True}).status_code == 200
    wait(lambda: client.get("/api/training").json()["state"] in ("finished", "aborted"), timeout=60, what="Ende")
    run = client.get("/api/training").json()["run_id"]
    wait(lambda: client.get(f"/api/history/anna/{run}").json().get("images"), timeout=30, what="Bilder")
    s = client.get(f"/api/history/anna/{run}").json()
    assert s["images"]["state"] == "ok" and s["files"]["overview_png"] and s["files"]["charts_png"]
    r = client.get(f"/api/history/anna/{run}/overview.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and png_size(r.content)[0] == 1080
    assert r.headers["cache-control"] == "no-store" and r.headers["content-disposition"].startswith("inline")
    assert png_size(client.get(f"/api/history/anna/{run}/charts.png").content) == (1600, 900)
    ov = client.get(f"/api/history/anna/{run}/overview").json()
    assert ov["user_name"] == USER["name"] and ov["stats"] and ov["laps"]
    # neu erzeugen, unbekannter Lauf
    (client.app.state.app_state.history.image_path("anna", run, "overview")).unlink()
    assert client.get(f"/api/history/anna/{run}/overview.png").status_code == 404
    r = client.post(f"/api/history/anna/{run}/images")
    assert r.status_code == 200 and r.json()["files"]["overview_png"]
    assert client.get("/api/history/anna/20260101_000000_x/overview").status_code == 404
    assert client.post("/api/history/anna/20260101_000000_x/images").status_code == 404
    assert client.post(f"/api/history/anna/{run}/garmin_images").status_code in (409, 503)   # nicht angemeldet / kein Paket


def test_overview_badges_location_and_legacy():
    summary, samples = synthetic_run()
    summary["course3d"] = {"id": "klaus_island", "name": "Klaus Island", "route_id": "dorfrunde"}
    summary["badges_earned"] = ["dist_1k", "goldene_truhe", "dist_1k", "unbekannt"]
    d = build_overview(summary, samples, "Läufer A")
    assert [b["name"] for b in d["badges_earned"]] == ["Erster Kilometer", "Goldene Truhe"]
    assert d["course3d"] == {"name": "Klaus Island", "route_name": "Dorfrunde"}
    assert "gummiente" not in [b["id"] for b in d["badges_earned"]]
    with_badges = png_size(render_overview(d))
    without_badges = png_size(render_overview({**d, "badges_earned": []}))
    assert with_badges[0] == 1080 and with_badges[1] > without_badges[1]
    summary["badges_earned"] = ["gummiente"]
    assert build_overview(summary, samples, "x")["badges_earned"][0]["name"] == "Gummiente gefunden"
    summary["course3d"] = {"id": "fehlender_kurs"}
    summary.pop("badges_earned")
    d = build_overview(summary, [], "x")
    assert d["badges_earned"] == [] and d["course3d"] is None
    assert png_size(render_overview(d))[0] == 1080


def test_overview_default_and_archipelago_routes():
    summary, samples = synthetic_run()
    summary["course3d"] = {"id": "klaus_island"}
    d = build_overview(summary, samples, "x")
    assert d["course3d"]["name"] and d["course3d"]["route_name"]
    summary["course3d"].update(archipelago=True, route_id="faehre_vulkaninsel")
    assert build_overview(summary, samples, "x")["course3d"]["route_name"] == "Fähre zur Vulkaninsel"
