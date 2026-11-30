# SPDX-License-Identifier: EUPL-1.2
"""H15: Klang (Signale, adaptive Musik, Vorlesen): Auslöser, Stimmung, Alarm-Vorrang, „Ton aus“, Lautstärke-Obergrenze, Einbindung."""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "myrun_training" / "web" / "static"
NODE = shutil.which("node")
KLANG = (STATIC / "klang.js").as_uri()

FAKE = """
function fakeAc(state = 'running') {
  const nodes = [];
  const param = () => ({ value: 0, sets: [], targets: [], setValueAtTime(v, t) { this.value = v; this.sets.push([v, t]); },
    exponentialRampToValueAtTime() {}, linearRampToValueAtTime() {}, setTargetAtTime(v, t, k) { this.targets.push([v, t, k]); }, cancelScheduledValues() {} });
  const mk = (kind) => { const n = { kind, gain: param(), frequency: param(), delayTime: param(), Q: param(), type: '', buffer: null, loop: false,
    connect(x) { return x; }, start() {}, stop() {} }; nodes.push(n); return n; };
  return { state, currentTime: 0, sampleRate: 8000, destination: { kind: 'dest' }, nodes,
    createGain: () => mk('gain'), createOscillator: () => mk('osc'), createBufferSource: () => mk('src'), createBiquadFilter: () => mk('filter'),
    createDelay: () => mk('delay'), createBuffer: (c, n) => ({ getChannelData: () => new Float32Array(n) }) };
}
function setup(over = {}) {
  const ac = fakeAc(over.state), flags = { alarm: false, muted: false }, sp = { spoken: [], cancels: 0 };
  const speech = { speak(t, v) { sp.spoken.push([t, v]); return true; }, cancel() { sp.cancels += 1; } };
  const k = createKlang({ audio: () => ac, muted: () => flags.muted, alarm: () => flags.alarm, speech, settings: over.settings || { music: true, speech: true } });
  const master = () => ac.nodes.find((n) => n.kind === 'gain' && n.gain.sets.length && n.gain.sets[0][0] !== undefined && n === ac.nodes[0]);
  return { ac, flags, sp, k, master: () => ac.nodes[0] };
}
const snap = (o) => ({ state: 'running', step_index: 1, step_count: 4, distance_m: 100, outcome: null, profile: [[0, 60, 5, 5], [60, 120, 12, 12]],
  current_step: { target_speed: { kmh: 12 } }, ...o });
"""


def _node(script: str):
    if not NODE:
        pytest.skip("node nicht vorhanden")
    full = f"import {{ createKlang, createTriggers, moodFor, normalizeSettings, MAX_OUT, ALARM_PEAK, DEFAULTS, isStadium, PROGRESSION, MOTIFS }} from '{KLANG}';\n{FAKE}\n{script}"
    res = subprocess.run([NODE, "--input-type=module", "-e", full], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------------ Einstellungen
def test_settings_defaults_and_clamp():
    out = _node("""
console.log(JSON.stringify([normalizeSettings(null), normalizeSettings({ volume: 400, music: 'ja', speech: true, signals: false }),
  normalizeSettings({ volume: -5 }), normalizeSettings({ volume: 'x' }), DEFAULTS]));""")
    d = {"volume": 50, "music": False, "signals": True, "speech": False, "cannonOnInterval": False}
    assert out[0] == d == out[4]                       # Standard: Musik aus, Signale an, Vorlesen aus
    assert out[1] == {"volume": 100, "music": False, "signals": False, "speech": True, "cannonOnInterval": False}
    assert out[2]["volume"] == 0 and out[3]["volume"] == 50


# ------------------------------------------------------------------ Auslöser
def test_triggers_start_interval_km_finish_and_no_catch_up():
    out = _node("""
const t = createTriggers(), seq = [];
const f = (o) => seq.push(t.onSnapshot(snap(o)).map((e) => e.type + (e.n || '')).join(','));
f({ state: 'running', step_index: 3, distance_m: 990 });        // erster Snapshot (Neuladen): nur Stand
f({ state: 'running', step_index: 3, distance_m: 1010 });       // km
f({ state: 'running', step_index: 4, distance_m: 1020 });       // letzter Abschnitt: 3 Schläge
f({ state: 'finishing', step_index: 0, distance_m: 1030 });
f({ state: 'finished', step_index: 0, distance_m: 1030, outcome: 'finished' });
f({ state: 'finished', step_index: 0, distance_m: 1030, outcome: 'finished' });   // nicht doppelt
const u = createTriggers(), s2 = [];
const g = (o) => s2.push(u.onSnapshot(snap(o)).map((e) => e.type + (e.n || '')).join(','));
g({ state: 'ready', step_index: 0, distance_m: 0 });
g({ state: 'starting', step_index: 1, distance_m: 0 });         // Start: Kanone
g({ state: 'running', step_index: 1, distance_m: 5 });
g({ state: 'running', step_index: 2, distance_m: 50 });         // Intervallwechsel: 2 Schläge
g({ state: 'paused', step_index: 2, distance_m: 60 });
g({ state: 'running', step_index: 2, distance_m: 1500 });       // Sprung > 1 km nach Pause: nichts
u.rebase();
g({ state: 'running', step_index: 3, distance_m: 1990 });       // nach rebase: nur Stand
g({ state: 'running', step_index: 3, distance_m: 2001 });
g({ state: 'listen_only', step_index: 1, distance_m: 2100 });
g({ state: 'aborted', step_index: 0, distance_m: 2100, outcome: 'aborted' });
console.log(JSON.stringify([seq, s2, t.onSnapshot(null), t.onSnapshot({})]));""")
    assert out[0] == ["", "km", "bell3", "", "finish", ""]
    assert out[1] == ["", "cannon", "", "bell2", "", "", "", "km", "", ""]
    assert out[2] == [] == out[3]


def test_takeover_mid_run_does_not_fire_cannon():
    out = _node("""
const t = createTriggers();
t.onSnapshot(snap({ state: 'idle', step_index: 0 }));
console.log(JSON.stringify(t.onSnapshot(snap({ state: 'listen_only', step_index: 3 }))));""")
    assert out == []


# ------------------------------------------------------------------ Stimmung
def test_mood_per_section():
    out = _node("""
const m = (o) => { const r = moodFor(snap(o)); return [r.mode, r.bpm, r.high]; };
const k = (kmh) => ({ current_step: { target_speed: { kmh } } });
console.log(JSON.stringify([m(k(5)), m(k(12)), m(k(8)), m(k(10)), m({ ...k(14), state: 'paused' }), m({ state: 'finished' }), m({ state: 'connection_lost' }),
  moodFor(null).mode, moodFor(snap({ current_step: null })).mode, m({ ...k(12), profile: [] }), m({ ...k(3), profile: [] }), m({ ...k(7), profile: [[0, 60, 7, 7]] })]));""")
    calm_low, drive_hi, calm_mid, drive_mid, paused, fin, lost, nul, none, steady, slow, steady7 = out
    assert calm_low[0] == "calm" and calm_mid[0] == "calm"          # Einlaufen/Erholung: Soll deutlich unter dem Höchsttempo
    assert drive_hi[0] == "drive" and drive_hi[1] > drive_mid[1] > 84 - 1 and drive_hi[2] is True
    assert drive_mid[0] == "drive"
    assert paused[0] == fin[0] == lost[0] == "off"                  # Pause, Ende, Verbindungsverlust: Musik aus
    assert nul == "off" and none == "calm"
    assert steady[0] == "drive" and slow[0] == "calm" and steady7[0] == "drive"
    assert calm_low[1] < drive_mid[1]


def test_music_follows_mood_with_soft_transitions():
    out = _node("""
const { ac, k, master } = setup();
k.setSettings({ music: true });
const bus = () => ({ master: ac.nodes[0], sig: ac.nodes[1], mus: ac.nodes.find((n) => n.kind === 'gain' && n !== ac.nodes[0] && n !== ac.nodes[1] && n.gain.targets.length) });
k.onSnapshot(snap({ state: 'running', current_step: { target_speed: { kmh: 5 } } }));
k.tick();
const calm = k.debug();
const musAfterCalm = ac.nodes.filter((n) => n.kind === 'gain').map((n) => n.gain.targets.slice(-1)[0]).filter(Boolean);
ac.currentTime = 2;
k.onSnapshot(snap({ state: 'running', current_step: { target_speed: { kmh: 13 } } }));
k.tick();
const drive = k.debug();
const targets = ac.nodes.filter((n) => n.kind === 'gain').map((n) => n.gain.targets.slice(-1)[0]).filter(Boolean);
ac.currentTime = 4;
k.onSnapshot(snap({ state: 'paused', current_step: { target_speed: { kmh: 13 } } }));
const off = k.debug();
ac.currentTime = 10; k.tick(); const bars = k.debug().stats.music_bars; ac.currentTime = 14; k.tick(); k.tick();
const taus = ac.nodes.filter((n) => n.kind === 'gain').flatMap((n) => n.gain.targets.map((x) => x[2]));
console.log(JSON.stringify([calm.mood, drive.mood, off.mood, calm.stats.music_bars > 0, drive.tempo > calm.tempo, Math.min(...taus) >= 0.6, Math.max(...taus) <= 1.5,
  musAfterCalm.length > 0, targets.some((v) => v[0] === 0.8), ac.nodes.filter((n) => n.kind === 'gain').some((n) => n.gain.targets.some((x) => x[0] === 0)), bars === k.debug().stats.music_bars]));      // nach dem Ausblenden keine neuen Takte""")
    assert out[0]["mode"] == "calm" and out[1]["mode"] == "drive" and out[2]["mode"] == "off"
    assert all(out[3:10]) and out[10] is True


def test_music_is_deterministic_and_not_a_known_tune():
    out = _node("""
const run = () => { const { ac, k } = setup(); k.onSnapshot(snap({})); for (let i = 0; i < 6; i++) { ac.currentTime = i * 2; k.tick(); } return k.debug().stats.music_bars; };
console.log(JSON.stringify([run(), run(), PROGRESSION.length, MOTIFS.length]));""")
    assert out[0] == out[1] and out[0] >= 6 and out[2] == 8 and out[3] >= 6


# ------------------------------------------------------------------ Signale
def test_signals_fire_and_respect_settings():
    out = _node("""
const { ac, k } = setup({ settings: { signals: true } });
k.onSnapshot(snap({ state: 'ready', step_index: 0, distance_m: 0 }));
k.onSnapshot(snap({ state: 'starting', step_index: 1, distance_m: 0 }));
k.onSnapshot(snap({ state: 'running', step_index: 1, distance_m: 900 }));
k.onSnapshot(snap({ state: 'running', step_index: 1, distance_m: 1005 }));
k.onSnapshot(snap({ state: 'running', step_index: 2, distance_m: 1010 }));
k.onSnapshot(snap({ state: 'running', step_index: 4, distance_m: 1020 }));
k.onSnapshot(snap({ state: 'finished', step_index: 0, distance_m: 1020, outcome: 'finished' }));
const a = k.debug().stats;
k.setSettings({ signals: false });
k.onSnapshot(snap({ state: 'running', step_index: 1, distance_m: 0 }));
k.onSnapshot(snap({ state: 'running', step_index: 2, distance_m: 5 }));
const b = k.debug().stats;
console.log(JSON.stringify([a, b]));""")
    a, b = out
    assert (a["cannon"], a["bell"], a["bell_strokes"], a["km"], a["finish"], a["cheer"]) == (1, 2, 5, 1, 1, 0)
    assert b["bell"] == 2 and b["cannon"] == 1                      # Signale aus: nichts weiter


def test_cannon_on_interval_and_cheer_only_in_3d_stadium():
    out = _node("""
const mk = () => setup({ settings: { signals: true, cannonOnInterval: true } });
const a = mk(); a.k.onSnapshot(snap({ distance_m: 990, scene3d: { kind: 'track_400' } })); a.k.onSnapshot(snap({ distance_m: 1001, step_index: 2, scene3d: { kind: 'track_400' } }));
const b = mk(); b.k.setView3d(true);
b.k.onSnapshot(snap({ distance_m: 990, scene3d: { kind: 'track_400' } })); b.k.onSnapshot(snap({ distance_m: 1001, scene3d: { kind: 'track_400' } }));
const c = mk(); c.k.setView3d(true);
c.k.onSnapshot(snap({ distance_m: 990, scene3d: { kind: 'loop', edge_id: 'stadion_bahn' } })); c.k.onSnapshot(snap({ distance_m: 1001, scene3d: { kind: 'loop', edge_id: 'stadion_bahn' } }));
const d = mk(); d.k.setView3d(true);
d.k.onSnapshot(snap({ distance_m: 990, scene3d: { kind: 'loop', edge_id: 'strand' } })); d.k.onSnapshot(snap({ distance_m: 1001, scene3d: { kind: 'loop', edge_id: 'strand' } }));
console.log(JSON.stringify([a.k.debug().stats, b.k.debug().stats, c.k.debug().stats, d.k.debug().stats, isStadium(snap({})), isStadium(null)]));""")
    a, b, c, d, s1, s2 = out
    assert a["cannon"] == 1 and a["bell"] == 1 and a["cheer"] == 0 and a["km"] == 1
    assert b["cheer"] == 1 and c["cheer"] == 1 and d["cheer"] == 0
    assert s1 is False and s2 is False


def test_probe_plays_without_training():
    out = _node("""
const { ac, k } = setup({ settings: { signals: false } });
const before = ac.nodes.length; const ok = k.probe();
console.log(JSON.stringify([ok, ac.nodes.length > before, k.debug().stats.km, k.debug().stats.probe]));""")
    assert out == [True, True, 1, 1]


# ------------------------------------------------------------------ SICHERHEIT: Alarm, „Ton aus“, Lautstärke
def test_alarm_active_silences_everything_immediately():
    out = _node("""
const { ac, flags, sp, k } = setup({ settings: { music: true, speech: true, signals: true, volume: 100 } });
k.onSnapshot(snap({ state: 'running', step_index: 1, distance_m: 0 }));
k.tick();
const master = ac.nodes[0];
const loud = master.gain.value;
k.speak('Land in Sicht');
ac.currentTime = 3; k.tick();                       // Musik läuft, Vorlesen gesprochen
const spokenBefore = sp.spoken.length, barsBefore = k.debug().stats.music_bars, oscBefore = ac.nodes.filter((n) => n.kind === 'osc').length;
flags.alarm = true;                                  // kritischer Alarm (z. B. Verbindungsverlust)
const r = k.signal('cannon');                        // sofort stumm, schon ohne tick()
const gainAfter = master.gain.value, lastSet = master.gain.sets.slice(-1)[0][0];
const oscAfterSignal = ac.nodes.filter((n) => n.kind === 'osc').length;
k.speak('noch ein Spruch');
ac.currentTime = 6; k.tick(); k.tick();
const mid = { cancels: sp.cancels, spoken: sp.spoken.length, bars: k.debug().stats.music_bars, mood: k.debug().mood.mode, osc: ac.nodes.filter((n) => n.kind === 'osc').length };
k.onSnapshot(snap({ state: 'running', step_index: 2, distance_m: 1500 }));   // Bell/km während Alarm: nichts
const during = k.debug().stats;
flags.alarm = false; ac.currentTime = 9; k.tick();
console.log(JSON.stringify([loud, r, gainAfter, lastSet, oscAfterSignal === oscBefore, mid, spokenBefore, barsBefore, during, master.gain.value, k.debug().mood.mode]));""")
    loud, r, gain_after, last_set, no_new_osc, mid, spoken_before, bars_before, during, back, mood_back = out
    assert loud > 0 and r is False and gain_after == 0 and last_set == 0 and no_new_osc
    assert mid["cancels"] >= 1 and mid["spoken"] == spoken_before == 1          # Vorlesen abgebrochen, nichts Neues
    assert mid["bars"] == bars_before and mid["mood"] == "off"                  # Musik angehalten
    assert during["suppressed"] >= 2 and during["bell"] == 0 and during["cannon"] == 0
    assert back > 0 and mood_back == "drive"                                    # nach dem Alarm läuft H15 wieder


def test_global_mute_silences_h15():
    out = _node("""
const { ac, flags, sp, k } = setup({ settings: { music: true, speech: true, volume: 80 } });
k.onSnapshot(snap({})); k.tick();
flags.muted = true;
k.tick();
const g = ac.nodes[0].gain.value, bars = k.debug().stats.music_bars;
const s = k.signal('km'), sp1 = k.speak('x'), p = k.probe();
ac.currentTime = 5; k.tick();
console.log(JSON.stringify([g, s, sp1, p, sp.spoken.length, k.debug().stats.music_bars === bars, k.debug().mood.mode, k.debug().allowed]));""")
    assert out == [0, False, False, False, 0, True, "off", False]


def test_not_unlocked_audio_is_silent():
    out = _node("""
const { ac, k } = setup({ state: 'suspended', settings: { music: true } });
k.onSnapshot(snap({})); k.tick();
console.log(JSON.stringify([k.signal('cannon'), k.debug().stats.music_bars, k.debug().allowed]));""")
    assert out == [False, 0, False]


def test_volume_ceiling_below_alarm():
    out = _node("""
const { ac, k } = setup({ settings: { volume: 100 } });
k.onSnapshot(snap({})); k.tick(); k.signal('cannon');
const hi = ac.nodes[0].gain.value;
k.setSettings({ volume: 1000 });
const clamped = ac.nodes[0].gain.value;
k.setSettings({ volume: 50 }); const half = ac.nodes[0].gain.value;
k.setSettings({ volume: 0 }); const zero = ac.nodes[0].gain.value;
// kein Gain-Knoten darf mit einem Spitzenwert über 1 an den Master angeschlossen werden: Obergrenze steckt im Master
console.log(JSON.stringify([hi, clamped, half, zero, MAX_OUT, ALARM_PEAK]));""")
    hi, clamped, half, zero, max_out, alarm = out
    assert hi == clamped == max_out and zero == 0 and 0 < half < hi
    assert max_out <= alarm / 2                      # deutlich unter dem Alarmton


def test_speech_waits_for_signals_and_is_cancelled_by_alarm():
    out = _node("""
const { ac, flags, sp, k } = setup({ settings: { speech: true, signals: true } });
k.onSnapshot(snap({ step_index: 1, distance_m: 0 })); k.tick();
k.onSnapshot(snap({ step_index: 2, distance_m: 5 }));            // Glocke läuft (~2 s)
const r = k.speak('Spruch eins');
const immediately = sp.spoken.length;
ac.currentTime = 0.5; k.tick();
const stillWaiting = sp.spoken.length;
ac.currentTime = 4; k.tick();
const afterSignal = sp.spoken.length;
// wartendes Vorlesen + Alarm: wird verworfen
k.onSnapshot(snap({ step_index: 3, distance_m: 9 })); k.speak('Spruch zwei');
flags.alarm = true; ac.currentTime = 4.5; k.tick(); flags.alarm = false; ac.currentTime = 12; k.tick();
// ausgeschaltet
k.setSettings({ speech: false }); const off = k.speak('Spruch drei');
console.log(JSON.stringify([r, immediately, stillWaiting, afterSignal, sp.spoken.length, sp.cancels > 0, off, sp.spoken.map((x) => x[1] <= 0.8)]));""")
    r, imm, waiting, after, total, cancelled, off, vols = out
    assert r is True and imm == 0 and waiting == 0 and after == 1 and total == 1 and cancelled and off is False
    assert vols == [True]


def test_speech_only_when_enabled_by_default_off():
    out = _node("""
const { sp, k } = setup({ settings: {} });
k.onSnapshot(snap({})); console.log(JSON.stringify([k.speak('x'), sp.spoken.length, k.settings]));""")
    assert out[0] is False and out[1] == 0 and out[2]["music"] is False and out[2]["speech"] is False and out[2]["signals"] is True


def test_no_ac_is_harmless():
    out = _node("""
const k = createKlang({ audio: () => null, muted: () => false, alarm: () => false });
k.onSnapshot(snap({})); k.tick(); console.log(JSON.stringify([k.signal('km'), k.probe(), k.speak('x'), k.allowed()]));""")
    assert out == [False, False, False, False]


# ------------------------------------------------------------------ statisch
def _h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_alarm_logic_in_sound_js_unchanged():
    s = (STATIC / "sound.js").read_text(encoding="utf-8")
    segs = {
        "beep_loop": s[s.index("function beep()"):s.index("for (const ev of")],
        "update": s[s.index("  update(keys)"):s.index("  // Kurzer Ton")],
        "notice": s[s.index("  notice(keys)"):s.index("  test()")],
        "setMuted": s[s.index("  setMuted"):s.index("  unlock()")],
    }
    # SHA-256 der Alarm-Abschnitte vor H15 (Auslösen, Wiederholen, Lautstärke 0,25, Vibration, Stummschaltung)
    assert _h(segs["beep_loop"]) == "f5376043dfc98e760ad1645d24ef372e7ea2a16df73c78a16ff9be5793953e9f"
    assert _h(segs["update"]) == "ff198a2652ebdb488c6e941ba49d2d8d78b2c2431d054af84a4189934a3a21a4"
    assert _h(segs["notice"]) == "8b3d0c914481e519fc7d9bac3c5b1c4e82d2b313bdb585389237b0bb8a8fb176"
    assert _h(segs["setMuted"]) == "9ec62428e0f1ae9f59be9fb6135a9b564ce5b04cc8d332aa88e0d5b85251804f"
    assert "exponentialRampToValueAtTime(0.25" in s and "setInterval(() => { if (!muted) beep(); }, 2000)" in s
    # nur lesende Ergänzungen
    assert "get alarmActive() { return wantAlarm; }" in s and "get audioContext() { return ac; }" in s
    assert "fetch(" not in s


def test_static_rules_no_files_no_network():
    for name in ("klang.js", "klang-ui.js", "klang.css"):
        text = (STATIC / name).read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "api.js", "innerHTML", "http://", "https://", "new Audio(", "<audio",
                    "decodeAudioData", ".mp3", ".ogg", ".wav", "createMediaElementSource", "@import"):
            assert bad not in text, (name, bad)
    assert "localStorage" not in (STATIC / "klang.js").read_text(encoding="utf-8")
    ui = (STATIC / "klang-ui.js").read_text(encoding="utf-8")
    assert "store(KEY" in ui and "speechSynthesis" in ui and "Probe hören" in ui and "sound.alarmActive" in ui and "sound.muted" in ui
    # kein Sendepfad: reine Ausgabe
    assert not re.search(r"\bapi\.\w+\(", ui)
    assert not list(STATIC.rglob("*.mp3")) and not list(STATIC.rglob("*.ogg")) and not list(STATIC.rglob("*.wav"))


def test_no_known_melody_or_protected_names():
    text = (STATIC / "klang.js").read_text(encoding="utf-8").lower()
    for bad in ("pirates of", "he's a pirate", "monkey", "guybrush", "melee", "scumm", "hans zimmer", "badelt", "sea shanty", "wellerman", "drunken sailor"):
        assert bad not in text, bad


def test_wiring_blocks_and_scope():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "initKlang()" in app and "./klang-ui.js" in app
    assert app.index("ctx.on(() => { renderLimits()") < app.index("initKlang()")        # Alarmstatus wird vor H15 aktualisiert
    # nachgeladen und abgesichert: ein Fehler im Klangmodul darf app.js (STOP, Alarme) nie verhindern
    assert "import('./klang-ui.js')" in app and ".catch(" in app and "from './klang-ui.js'" not in app
    live = (STATIC / "pages" / "live.js").read_text(encoding="utf-8")
    assert "// ===== H15 Anfang" in live and "// ===== H15 Ende =====" in live and "klangMenu()" in live and "klangUi.dispose()" in live
    scene = (STATIC / "pages" / "scene3d.js").read_text(encoding="utf-8")
    assert "// ===== H15 Anfang" in scene and "// ===== H15 Ende =====" in scene and "startKlang(tools)" in scene and "stopKlang()" in scene
    assert "setView3d(true)" in scene and "setView3d(false)" in scene
    # Dateien unter 3d/ bleiben ohne Netz- und Steuerpfad; H15 liegt außerhalb
    assert not (STATIC / "3d" / "klang.js").exists()
    css = (STATIC / "klang.css").read_text(encoding="utf-8")
    assert "klang-panel" in css
