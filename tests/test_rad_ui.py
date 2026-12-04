# SPDX-License-Identifier: EUPL-1.2
"""Rad-Oberfläche: Logiktests (Node) und Reinheit von bike-ui-model.js."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src" / "myrun_training" / "web" / "static"


def test_rad_ui_logic_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node nicht vorhanden")
    res = subprocess.run(
        [node, "--test", str(ROOT / "tests" / "rad_ui.test.mjs")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_bike_ui_model_is_pure_es_module():
    src = (STATIC / "bike-ui-model.js").read_text(encoding="utf-8")
    for forbidden in ("window", "document", "fetch", "api.", "innerHTML", "insertAdjacentHTML", "WebSocket"):
        assert forbidden not in src, f"Verbotener Bezeichner in bike-ui-model.js: {forbidden}"
    assert not re.search(r"https?://", src), "Keine externen URLs in bike-ui-model.js erlaubt"


def test_settings_trainer_panel_and_bike_profile_fields_wired():
    treadmill = (STATIC / "pages" / "treadmill.js").read_text(encoding="utf-8")
    assert "mountTrainerPanel" in treadmill and "./trainer_panel.js" in treadmill
    panel = (STATIC / "pages" / "trainer_panel.js").read_text(encoding="utf-8")
    for token in ("api.trainer", "api.trainerScan", "api.trainerSaveKnown", "api.trainerForgetKnown", "api.trainerConnect", "api.trainerDisconnect"):
        assert token in panel, token
    users = (STATIC / "pages" / "users.js").read_text(encoding="utf-8")
    for token in ("user-ftp-w", "user-weight-kg", "ftp_w:", "weight_kg:"):
        assert token in users, token



def test_start_flow_bike_branch_wiring() -> None:
    start = (STATIC / "pages" / "start.js").read_text(encoding="utf-8")
    for token in (
        "Rad sicher in der Rolle eingespannt, Umfeld frei.", "api.trainerScan", "api.trainerSaveKnown", "api.trainer()",
        "Freies Fahren", "api.importWorkout(file, false, 'bike')", "api.user(uid)", "start-trainer-scan", "bikeSummaryRows",
    ):
        assert token in start, token
    assert "kommt bald." not in start
    assert "powerProfileChart" in (STATIC / "workout-launch.js").read_text(encoding="utf-8")
    assert "getSport()" in (STATIC / "course-walk-launch.js").read_text(encoding="utf-8")
    assert "bikeRunChart" in (STATIC / "chart.js").read_text(encoding="utf-8")


def test_bike_controls_hud_live_wiring() -> None:
    ctl = (STATIC / "bike-controls-ui.js").read_text(encoding="utf-8")
    for token in ("api.bikeMode", "FREE_SECTION_HINT"):
        assert token in ctl, token
    for token in ("api.bikeGear", "api.bikeTargetPower", "keydown", "bike-step"):      # Gang/Leistung/Tasten: nur noch im großen +/−
        assert token not in ctl, token
    pm_ui = (STATIC / "plus-minus-ui.js").read_text(encoding="utf-8")
    for token in ("keydown", "e.repeat", "api[req.call]", "busy"):
        assert token in pm_ui, token
    pm_model = (STATIC / "plus-minus-model.js").read_text(encoding="utf-8")
    for token in ("bikeGear", "adjust", "setWalkSpeed", "PageUp", "PageDown", "repeat"):
        assert token in pm_model, token
    assert "Arrow" not in pm_model      # Pfeiltasten gehören der Kreuzungswahl
    scene = (STATIC / "pages" / "scene3d.js").read_text(encoding="utf-8")
    assert "createBikeControls" in scene and "createPlusMinus" in scene and "api.bike" not in scene
    hud = (STATIC / "3d" / "hud.js").read_text(encoding="utf-8")
    for token in ("Leistung", "Trittfrequenz", "Rolle verbunden", "target_power_w", "trainer_connected",
                  "formatOffsetPct", "FREE_SECTION_HINT", "effectiveBikeMode"):
        assert token in hud, token
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    for token in ("createBikeControls", "createPlusMinus", "bikeRunChart", "Freies Fahren", "formatTargetWithOffset", "isFreeSection"):
        assert token in live, token
    erg = (STATIC / "erg-ui.js").read_text(encoding="utf-8")
    assert "Rad sicher in der Rolle eingespannt, Umfeld frei" in erg
    assert "Niemand ungesichert auf dem Band?" in erg


def test_cyclist_figure_wiring() -> None:
    d3 = STATIC / "3d"
    cyc = (d3 / "cyclist.js").read_text(encoding="utf-8")
    for token in ("createCyclistFigure", "solveLeg", "cadenceFromSpeed"):
        assert token in cyc, token
    assert "createCyclistFigure" in (d3 / "avatar.js").read_text(encoding="utf-8")
    assert "cadence_rpm" in (d3 / "motion.js").read_text(encoding="utf-8")
    assert "speed_kmh" in (d3 / "motion.js").read_text(encoding="utf-8")
    for name in ("ghost.js", "bots.js"):
        assert "setSport(" in (d3 / name).read_text(encoding="utf-8"), name


def test_bike_defensive_fields_and_pages_wiring() -> None:
    start = (STATIC / "pages" / "start.js").read_text(encoding="utf-8")
    assert "b.max_power_w" in start and "ftp_w" in start
    hud = (STATIC / "3d" / "hud.js").read_text(encoding="utf-8")
    assert "b.max_power_w" in hud and "power_w_start" in hud and "Freies Fahren" in hud
    ctl = (STATIC / "bike-controls-ui.js").read_text(encoding="utf-8")
    assert "effectiveBikeMaxPower" not in ctl      # Zielleistung ±5 % rechnet und begrenzt der Server (bike/gear)
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "bikeProfileFromSnapshot" in live and "powerProfileChart" in live and "effectiveBikeMaxPower" in live
    hist = (STATIC / "pages" / "history.js").read_text(encoding="utf-8")
    for token in ("history-sport", "avg_power_w", "max_power_w", "avg_cadence_rpm", "computeBikeSampleStats", "bikeRunChart"):
        assert token in hist, token
    lib = (STATIC / "pages" / "library.js").read_text(encoding="utf-8")
    for token in ("lib-sport-filter", "lib-import-sport", "sport=bike", "Fahren"):
        assert token in lib, token
    cal = (STATIC / "pages" / "calendar.js").read_text(encoding="utf-8")
    for token in ("calendar-sport", "ensureFtp", "getSport: sport", "sportShort"):
        assert token in cal, token
    karte = (STATIC / "pages" / "karte.js").read_text(encoding="utf-8")
    for token in ("karte-sport", "treasureSport", "loadTreasure(userId, treasureSport)", "query.get('sport')"):
        assert token in karte, token


def test_training_page_removed_and_checks_migrated_to_start() -> None:
    assert not (STATIC / "pages" / "training.js").exists()
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "training.js" not in app
    start = (STATIC / "pages" / "start.js").read_text(encoding="utf-8")
    for token in (
        "Not-Stopp-Schlüssel",
        "Rad sicher in der Rolle eingespannt, Umfeld frei.",
        "confirmInput.checked",
        "api.start(",
        "workoutLaunch(",
        "courseWalkLaunch(",
        "calendarSelection(",
    ):
        assert token in start, token


def test_review_fixes_wired_cleanly() -> None:
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "island.update(bike ? null : s)" in live
    assert "walkTitle(" in live
    assert "formatUpcomingStep(item, { bike })" in live
    steps = (STATIC / "workout-steps.js").read_text(encoding="utf-8")
    assert "{ bike = false }" in steps
    cc = (STATIC / "course-choice-ui.js").read_text(encoding="utf-8")
    assert "opts.getSport" in cc and "refreshSport" in cc
    wl = (STATIC / "workout-launch.js").read_text(encoding="utf-8")
    assert "{ getSport }" in wl and "Rad sicher in der Rolle eingespannt, Umfeld frei." in wl
    cwl = (STATIC / "course-walk-launch.js").read_text(encoding="utf-8")
    assert "courseWalk: true, getSport" in cwl


def test_bike_header_limits_wiring() -> None:
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "isBikeSnap" in app and "bikeHeaderLimits" in app and "./bike-ui-model.js" in app
    assert "Rolle: " in app
    model = (STATIC / "bike-ui-model.js").read_text(encoding="utf-8")
    assert "export function bikeHeaderLimits(" in model
    assert "export function formatBikeHeaderLimits(" in model


def test_bike_phone_landscape_toolbar_and_layout_wiring() -> None:
    ctl = (STATIC / "bike-controls-ui.js").read_text(encoding="utf-8")
    assert "bike-step-large" not in ctl and "bike-step-small" not in ctl      # ±W-Knöpfe sind durch das große +/− ersetzt
    scene = (STATIC / "pages" / "scene3d.js").read_text(encoding="utf-8")
    for token in ("isCompactBikeToolbar", "s3d-more", "s3d-more-panel", "s3d-bike", "s3d-bike-compact", "Mehr"):
        assert token in scene, token
    hud_css = (STATIC / "3d" / "hud.css").read_text(encoding="utf-8")
    assert ".s3d-box.s3d-bike" in hud_css and ".s3d-box > .s3d-tools > label" in hud_css
    style_css = (STATIC / "style.css").read_text(encoding="utf-8")
    for token in (".s3d-more-panel", ".s3d-tools:has(.bike-ctrl:not([hidden])) > label", "body:has(.view3d)", ".pm-btn", ".s3d-box.pm-col .s3d-minimap"):
        assert token in style_css, token

