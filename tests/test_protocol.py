# SPDX-License-Identifier: EUPL-1.2
"""Parser und Payloads mit echten Antworten aus myrun_diagnostics (Beispiel-Logs)."""

import pytest

from myrun_training.ble import protocol as P
from myrun_training.errors import CommandNotAllowed

STATUS_STOPPING = ("!STATUS:SpeedSet: 00.0, Gradient: 00.0\r\nMeasSpeed: 00.2, LastADCMeasGradient: -0.1\r\n"
                   "ElevON: 0, MotON:1\r\nActive: 0, Distance: 00168\r\nSeconds: 286\r\nKcal: 12\r\n"
                   "ElevGain: 0\r\nStatus: QSStoppingRC\r\nSensDOWN:0, SensUP:0\r\nSPM:000, Info:000018\r\n#")
STATUS_FAULT = ("!STATUS:SpeedSet: 01.2, Gradient: 00.0\r\nMeasSpeed: 00.0, LastADCMeasGradient: -0.0\r\n"
                "ElevON: 0, MotON:0\r\nActive: 0, Distance: 00000\r\nSeconds: 005\r\nKcal: 0\r\nElevGain: 0\r\n"
                "Status: QSHardwareFault\r\nSensDOWN:0, SensUP:0\r\nSPM:000, Info:000005\r\n#")
STATUS_WAIT = ("!STATUS:SpeedSet: 00.0, Gradient: 06.8\r\nMeasSpeed: 00.0, LastADCMeasGradient: 06.8\r\n"
               "ElevON: 0, MotON:0\r\nActive: 0, Distance: 00000\r\nSeconds: 000\r\nKcal: 0\r\nElevGain: 0\r\n"
               "Status: QSWaitForStartRC\r\nSensDOWN:0, SensUP:0\r\nSPM:000, Info:000081\r\n#")
ERRORLOG = ("!RERRORLOG:\r\n0 901 2026/11/23,21:06\r\n1 1004 2026/11/23,20:58\r\n2 1004 2026/11/23,20:58\r\n"
            "3 902 2026/11/21,12:12\r\n4 902 2026/11/21,11:20\r\n180\r\n#")
ERRORLOG2 = ("!RERRORLOG:\r\n0 902 2026/11/21,12:12\r\n1 902 2026/11/21,11:20\r\n2 904 2026/11/21,09:44\r\n"
             "3 904 2026/11/19,22:02\r\n4 904 2026/11/19,21:53\r\n106\r\n#")
DUMPIO = ("!DUMPIO:OUT EM_ENGAGE = 0\r\nOUT EM_POWENA = 1\r\nOUT EM_WATCHD = 1\r\nOUT LK_SL_WRK = 1\r\n"
          "OUT ELEVAT_UP = 0\r\nOUT ELEV_DOWN = 0\r\nIN  EM_STATUS = 1\r\nIN  LK_PW_ENABLE = 1\r\n"
          "IN  ACC_WK_SENSOR = 1\r\nIN  UNFOLD_NC = 1\r\nIN  LOWKITENA = 1\r\nIN  LOWKITENB = 1\r\n"
          "IN  DSENSOR_B = 1\r\nIN  LK_ENABLE = 1\r\nPWM PWM_MOTOR = 0\r\n032\r\n#")
REAL_REPLIES = [STATUS_STOPPING, STATUS_FAULT, STATUS_WAIT, ERRORLOG, ERRORLOG2, DUMPIO,
                "!DISABLE_PACE:PACE OFF020\r\n#", "!SSIUNITS:SI UNITS079\r\n#", "!RJSK_EN:OK154\r\n#",
                "!LJSK_EN:OK154\r\n#", "!FWVER:WFW0699_BA30.35167\r\n#",
                "!RENC:240 Hz -> 0.942478 km/h082\r\n#", "!RENC:300 Hz -> 1.178097 km/h078\r\n#"]


def test_parse_status_stopping():
    s = P.parse_status(STATUS_STOPPING)
    assert s.state == "QSStoppingRC"
    assert s.speed_set == 0.0 and s.meas_speed == 0.2
    assert s.last_adc_gradient == -0.1
    assert s.mot_on is True and s.elev_on is False and s.active is False
    assert s.distance_m == 168 and s.seconds == 286 and s.kcal == 12
    assert not s.running and not s.fault


def test_parse_status_fault_and_wait():
    f = P.parse_status(STATUS_FAULT)
    assert f.fault and f.state in P.FAULT_STATES and f.speed_set == 1.2
    w = P.parse_status(STATUS_WAIT)
    assert w.state in P.SAFE_START_STATES and w.gradient == 6.8 and w.distance_m == 0


def test_parse_status_garbage():
    s = P.parse_status("!STATUS:kaputt")
    assert s.state is None and s.meas_speed is None


def test_running_state():
    assert P.parse_status(STATUS_STOPPING.replace("QSStoppingRC", "QSRunningRC")).running


def test_parse_errorlog_and_new_entries():
    log = P.parse_errorlog(ERRORLOG)
    assert log[0] == ("901", "2026/11/23,21:06") and len(log) == 5
    after = [("904", "2026/11/24,10:00")] + log
    assert P.new_errorlog_entries(log, after) == [("904", "2026/11/24,10:00")]
    assert P.new_errorlog_entries(log, log) == []


def test_parse_fwver_renc_dumpio():
    assert P.parse_fwver("!FWVER:WFW0699_BA30.35167\r\n#") == "WFW0699_BA30.35"   # 167 = Prüfsumme
    assert P.parse_renc("!RENC:300 Hz -> 1.178097 km/h078\r\n#") == (300.0, pytest.approx(1.178097))
    assert P.parse_renc("nix") == (None, None)
    d = P.parse_dumpio(DUMPIO)
    assert d["EM_POWENA"] == 1 and d["PWM_MOTOR"] == 0 and d["LK_ENABLE"] == 1


def test_payloads():
    assert P.speed_payload(2.0) == bytes.fromhex("02 c8 00")
    assert P.speed_payload(2.9) == bytes.fromhex("02 22 01")
    assert P.incline_payload(2.0) == bytes.fromhex("03 14 00")
    assert P.incline_payload(-1.0) == bytes.fromhex("03 f6 ff")
    assert P.incline_payload(0) == bytes.fromhex("03 00 00")
    assert P.stop_payload() == bytes.fromhex("08 01")
    assert P.start_payload() == bytes([0x07])
    assert P.decode_speed_payload(P.speed_payload(2.5)) == 2.5
    assert P.decode_incline_payload(P.incline_payload(-1.0)) == -1.0
    with pytest.raises(ValueError):
        P.speed_payload(float("nan"))


@pytest.mark.parametrize("payload", [
    P.QZ_INIT, bytes([7]), bytes([8, 1]), bytes.fromhex("02 c8 00"), bytes.fromhex("03 14 00")])
def test_ftms_whitelist_accepts(payload):
    assert P.check_ftms_payload(payload) == payload


@pytest.mark.parametrize("payload", [
    bytes([4]), bytes([5, 0, 0]), bytes([8]), bytes([8, 2]), bytes([7, 0]), bytes([2, 1]), b"",
    bytes.fromhex("00 93 f0"), bytes([0x11, 0, 0])])
def test_ftms_whitelist_rejects(payload):
    with pytest.raises(CommandNotAllowed):
        P.check_ftms_payload(payload)


def test_text_whitelist():
    for c in P.SETUP + P.READ_COMMANDS:
        assert P.check_text_command(c) == c
    for bad in ("@SETDATE#", "@RESET#", "@STATUS", "@status#", "@STATUS# ", "@RPWM#", "@SETDATE 2026#"):
        with pytest.raises(CommandNotAllowed):
            P.check_text_command(bad)
    assert P.ALLOWED_TEXT_COMMANDS == set(P.SETUP) | set(P.READ_COMMANDS)


def test_frame_assembler_chunks_and_error():
    a = P.FrameAssembler()
    text = STATUS_WAIT.encode()
    frames = []
    for i in range(0, len(text), 7):
        frames += a.feed(text[i:i + 7])
    assert frames == [text]
    assert a.feed(b"!SETDATE:ERR") == []
    assert a.feed(b"OR") == [b"!SETDATE:ERROR"]
    assert a.feed(b"xx!FWVER:A\r\n#") == [b"!FWVER:A\r\n#"]      # Müll vor '!' wird verworfen
    a.feed(b"!ABC")
    a.reset()
    assert a.partial() == ""


def test_parse_ftms_response():
    assert P.parse_ftms_response(bytes.fromhex("80 08 04")) == (8, 4)
    assert P.parse_ftms_response(bytes.fromhex("80 07 01")) == (7, 1)
    assert P.parse_ftms_response(bytes.fromhex("05 c8 00")) is None
    assert P.ftms_result_name(None) == "KEIN_ACK" and P.ftms_result_name(1) == "SUCCESS"


def test_decode_treadmill_data_and_machine_status():
    # Flags 0x000C: Tempo, Strecke (uint24), Steigung + Rampenwinkel
    p = bytes.fromhex("0c 00 c8 00 10 00 00 14 00 00 00")
    assert P.decode_treadmill_data(p) == {"speed_kmh": 2.0, "incline_pct": 2.0}
    assert P.decode_treadmill_data(b"") == {}
    assert P.decode_machine_status(bytes.fromhex("05 c8 00")) == {
        "opcode": 5, "name": "Target speed changed", "speed_kmh": 2.0}
    assert P.decode_machine_status(bytes.fromhex("06 14 00"))["incline_pct"] == 2.0
    assert P.decode_machine_status(bytes.fromhex("02 01"))["name"].startswith("Stopped")


# ----------------------------------------------------------------------------- Prüfsumme
@pytest.mark.parametrize("reply", REAL_REPLIES)
def test_checksum_real_replies_ok(reply):
    assert P.frame_checksum_ok(reply) is True
    assert P.frame_checksum_ok(reply.encode("latin-1")) is True


@pytest.mark.parametrize("reply", REAL_REPLIES)
def test_checksum_damaged_replies_fail(reply):
    i = reply.index(":") + 1
    assert P.frame_checksum_ok(reply[:i] + reply[i + 1:]) is False           # erstes Nutzdatenbyte fehlt
    j = reply.index(".") if "." in reply else i
    assert P.frame_checksum_ok(reply[:j] + reply[j + 1:]) is False           # (ersten) Punkt entfernt
    k = i + 2
    assert P.frame_checksum_ok(reply[:k] + chr(ord(reply[k]) ^ 1) + reply[k + 1:]) is False   # Byte verändert


def test_checksum_missing_decimal_point_in_gradient():
    bad = STATUS_STOPPING.replace("LastADCMeasGradient: -0.1", "LastADCMeasGradient: -01")
    assert P.frame_checksum_ok(bad) is False
    assert P.frame_checksum_ok(STATUS_WAIT.replace("MeasSpeed: 00.0", "MeasSpeed: 000")) is False


def test_checksum_none_without_checksum():
    assert P.frame_checksum_ok("!FOO:ERROR") is None
    assert P.frame_checksum_ok(b"!FOO:ERROR") is None
    assert P.frame_checksum_ok("") is None
    assert P.frame_checksum_ok("kein Frame#") is None
    assert P.frame_checksum_ok("!STATUS:abc") is None            # ohne Abschluss '#'


def test_checksum_lost_digit_is_damaged():
    assert P.frame_checksum_ok("!RJSK_EN:OK15\r\n#") is False


def test_parse_status_implausible_values_become_none(caplog):
    bad = STATUS_WAIT.replace("LastADCMeasGradient: 06.8", "LastADCMeasGradient: 68.0").replace(
        "MeasSpeed: 00.0", "MeasSpeed: 120.0").replace("SpeedSet: 00.0", "SpeedSet: 99.0").replace(
        "Gradient: 06.8\r\nMeas", "Gradient: 49.0\r\nMeas")
    with caplog.at_level("WARNING"):
        s = P.parse_status(bad)
    assert s.last_adc_gradient is None and s.meas_speed is None and s.speed_set is None and s.gradient is None
    assert s.state == "QSWaitForStartRC" and s.distance_m == 0
    assert "außerhalb" in caplog.text
    ok = P.parse_status(STATUS_STOPPING)
    assert ok.last_adc_gradient == -0.1 and ok.meas_speed == 0.2
    assert P.parse_status(STATUS_WAIT.replace("Gradient: 06.8\r\nMeas", "Gradient: 20.0\r\nMeas")).gradient == 20.0
