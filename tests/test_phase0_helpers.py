# SPDX-License-Identifier: EUPL-1.2
"""Tests der reinen Hilfsfunktionen aus tools/phase0_ble_abbruchtest.py (ohne bleak, ohne Geraet)."""

import asyncio
import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "tools" / "phase0_ble_abbruchtest.py"
_spec = importlib.util.spec_from_file_location("phase0_ble_abbruchtest", _PATH)
p0 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(p0)

# echte Antwort aus myrun_diagnostics (Beispiel-Log 2026-11-23)
STATUS_REPLY = ("!STATUS:SpeedSet: 00.0, Gradient: 00.0\r\nMeasSpeed: 00.2, LastADCMeasGradient: -0.1\r\n"
                "ElevON: 0, MotON:1\r\nActive: 0, Distance: 00168\r\nSeconds: 286\r\nKcal: 12\r\n"
                "ElevGain: 0\r\nStatus: QSStoppingRC\r\nSensDOWN:0, SensUP:0\r\nSPM:000, Info:000018\r\n#")
ERRLOG_A = ("!RERRORLOG:\r\n0 902 2026/11/21,12:12\r\n1 902 2026/11/21,11:20\r\n2 904 2026/11/21,09:44\r\n"
            "3 904 2026/11/19,22:02\r\n4 904 2026/11/19,21:53\r\n106\r\n#")
ERRLOG_B = ("!RERRORLOG:\r\n0 901 2026/11/23,21:06\r\n1 902 2026/11/21,12:12\r\n2 902 2026/11/21,11:20\r\n"
            "3 904 2026/11/21,09:44\r\n4 904 2026/11/19,22:02\r\n180\r\n#")


def feed(rx, *chunks):
    for c in chunks:
        rx.tg(None, bytearray(c))


def test_rx_assembles_chunks_until_hash():
    async def go():
        rx = p0.Rx()
        feed(rx, b"!FW", b"VER:WFW0699", b"\r\n#")
        return rx.frames.get_nowait()
    assert asyncio.run(go()) == b"!FWVER:WFW0699\r\n#"


def test_rx_single_bytes_and_leading_garbage():
    async def go():
        rx = p0.Rx()
        feed(rx, b"zz!A", b"B", b"#")
        return rx.frames.get_nowait()
    assert asyncio.run(go()) == b"!AB#"


def test_rx_error_without_terminator():
    async def go():
        rx = p0.Rx()
        feed(rx, b"!FOO", b":ERROR")
        return rx.frames.get_nowait(), rx.buf
    frame, buf = asyncio.run(go())
    assert frame == b"!FOO:ERROR" and not buf


def test_parse_status_real_reply():
    assert p0.parse_status(STATUS_REPLY) == ("QSStoppingRC", 0.2)
    full = p0.parse_status_full(STATUS_REPLY)
    assert full == {"state": "QSStoppingRC", "meas_speed": 0.2, "speed_set": 0.0}
    assert p0.parse_status("") == (None, None)


def test_parse_renc_and_fw():
    assert p0.parse_renc("!RENC:300 Hz -> 1.178097 km/h078\r\n#") == (300.0, 1.178097)
    assert p0.parse_renc("nix") == (None, None)
    assert p0.parse_fw("!FWVER:WFW0699_BA30.35167\r\n#") == "WFW0699_BA30.35167"


def test_decode_treadmill_data():
    assert p0.decode_treadmill_data(bytes([0x00, 0x00, 0xC8, 0x00])) == {"speed_kmh": 2.0}
    d = p0.decode_treadmill_data(bytes([0x08, 0x00, 0x78, 0x00, 0x0F, 0x00, 0x00, 0x00]))
    assert d == {"speed_kmh": 1.2, "incline_pct": 1.5}
    assert p0.decode_treadmill_data(b"\x00") == {}


def test_speed_limits():
    for ok in (0.8, 2.0, 2.9):
        assert p0.check_speed(ok) == ok
    for bad in (0.79, 3.0, 3.5, float("nan"), -1):
        with pytest.raises(ValueError):
            p0.check_speed(bad)
        with pytest.raises(ValueError):
            p0.speed_payload(bad)


def test_speed_payload():
    assert p0.speed_payload(2.0) == bytes.fromhex("02 c8 00")
    assert p0.speed_payload(2.9) == bytes.fromhex("02 22 01")


def test_command_whitelists():
    for payload in (p0.QZ_INIT, p0.START_PAYLOAD, p0.STOP_PAYLOAD, p0.speed_payload(1.0)):
        p0.check_ftms_payload(payload)
    for bad in (bytes([0x03, 0x14, 0x00]), bytes([0x02, 0x2C, 0x01]), bytes([0x08, 0x02]), b""):
        with pytest.raises(ValueError):
            p0.check_ftms_payload(bad)
    for c in p0.SETUP + p0.READ_CMDS:
        p0.check_tg_command(c)
    for bad in ("@SETDATE#", "@RPWM#", "@FOO#"):
        with pytest.raises(ValueError):
            p0.check_tg_command(bad)


def test_errorlog_compare():
    a, b = p0.parse_errorlog(ERRLOG_A), p0.parse_errorlog(ERRLOG_B)
    assert len(a) == 5 and a[0] == ("902", "2026/11/21,12:12")
    assert p0.new_errorlog_entries(a, a) == []
    assert p0.new_errorlog_entries(a, b) == [("901", "2026/11/23,21:06")]


def test_errorlog_duplicates_counted():
    e = ("1004", "2026/11/23,20:58")
    assert p0.new_errorlog_entries([e], [e, e]) == [e]


def test_belt_state_helpers():
    assert p0.belt_running("QSRunningRC", None, None) is True
    assert p0.belt_running("QSStoppingRC", 0.2, 0.0) is False
    assert p0.belt_running("QSStoppingRC", 0.3, 0.0) is True
    assert p0.belt_running(None, 0.0, 240.0) is True
    assert p0.belt_running(None, None, None) is None
    assert p0.belt_stopped("QSWaitForStartRC", 0.5, None)
    assert p0.belt_stopped("QSStopping", 0.0, 0.0)
    assert not p0.belt_stopped("QSStopping", 0.2, 0.0)


def test_power_commands_and_validation():
    assert p0.power_commands("hci0", False)[0] == ["bluetoothctl", "power", "off"]
    assert p0.power_commands("hci1", True) == [["btmgmt", "--index", "1", "power", "on"]]
    with pytest.raises(ValueError):
        p0.power_commands("eth0", True)
    assert p0.power_result_ok(0, "Changing power off succeeded")
    assert not p0.power_result_ok(0, "Failed to set power off: org.bluez.Error.Failed")
    assert not p0.power_result_ok(1, "")


def test_validate_args_rejects_before_connect():
    ap = p0.build_parser()
    ok = ap.parse_args(["--method", "client"])
    assert p0.validate_args(ok) == []
    assert p0.main(["--method", "client", "--speed", "3.5"]) == p0.RC_ARGS
    assert p0.validate_args(ap.parse_args(["--method", "silent", "--observe", "301"]))
    assert ok.address is None


def test_output_base_name():
    from datetime import datetime
    assert p0.default_output_base("silent", datetime(2026, 11, 28, 9, 5, 7)) == "phase0_silent_20261128_090507"


def test_rfkill_commands():
    assert p0.rfkill_commands(True) == ["rfkill", "block", "bluetooth"]
    assert p0.rfkill_commands(False) == ["rfkill", "unblock", "bluetooth"]
    assert p0.rfkill_commands(True, 3) == ["rfkill", "block", "3"]
    assert p0.rfkill_list_command() == ["rfkill", "list", "bluetooth"]
    assert p0.rfkill_list_command(2) == ["rfkill", "list", "2"]


def test_rfkill_soft_blocked_parsing():
    yes = "0: hci0: Bluetooth\n\tSoft blocked: yes\n\tHard blocked: no\n"
    no = "0: hci0: Bluetooth\n\tSoft blocked: no\n\tHard blocked: no\n"
    assert p0.rfkill_soft_blocked(yes) is True
    assert p0.rfkill_soft_blocked(no) is False
    assert p0.rfkill_soft_blocked(yes + no) is None      # gemischt
    assert p0.rfkill_soft_blocked("") is None


def test_speed_probe_decision():
    assert p0.speed_probe_allowed("QSRunningRC", 2.0) is True
    assert p0.speed_probe_allowed("QSRunning", None) is True
    assert p0.speed_probe_allowed("QSStoppingRC", 1.5) is False     # Gerät stoppt selbst
    assert p0.speed_probe_allowed("QSStopping", 0.0) is False
    assert p0.speed_probe_allowed("QSWaitForStartRC", 0.0) is False
    assert p0.speed_probe_allowed("QSHardwareFault", 1.2) is False
    assert p0.speed_probe_allowed(None, 0.5) is True
    assert p0.speed_probe_allowed(None, 0.2) is False
    assert p0.speed_probe_allowed(None, None) is False


def test_methods_available():
    ap = p0.build_parser()
    assert ap.parse_args(["--method", "rfkill"]).method == "rfkill"
