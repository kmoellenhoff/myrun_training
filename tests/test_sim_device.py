# SPDX-License-Identifier: EUPL-1.2
"""Verhalten des simulierten Geräts auf GATT-Ebene."""

import asyncio

import pytest
from bleak.exc import BleakError

from myrun_training.ble import protocol as P
from myrun_training.ble.sim_device import SimulatedMyRunDevice


@pytest.fixture
async def dev():
    d = SimulatedMyRunDevice(time_scale=30)
    await d.connect()
    yield d
    await d.close()


async def send_text(d, cmd, replies):
    asm = P.FrameAssembler()
    frames = []
    d._subs[P.TG_NOTIFY] = lambda _s, data: frames.extend(asm.feed(bytes(data)))
    for b in cmd.encode():
        await d.write_gatt_char(P.TG_WRITE, bytes([b]), response=True)
    for _ in range(100):
        if frames:
            break
        await asyncio.sleep(0.01)
    return frames


async def test_ftms_write_without_subscription_fails(dev):
    with pytest.raises(BleakError, match="CCCD"):
        await dev.write_gatt_char(P.FTMS_CP, P.QZ_INIT, response=True)


async def test_unknown_text_command_gives_error_without_terminator(dev):
    frames = await send_text(dev, "@SETDATE#", None)
    assert frames == [b"!SETDATE:ERROR"]


async def test_status_reply_format_and_chunking(dev):
    frames = await send_text(dev, "@STATUS#", None)
    info = P.parse_status(frames[0].decode())
    assert info.state == "QSWaitForStartRC" and info.meas_speed == 0.0 and info.distance_m == 0
    assert frames[0].endswith(b"#")


async def test_commands_need_init_and_running(dev):
    acks = []
    await dev.start_notify(P.FTMS_CP, lambda _s, d: acks.append(bytes(d)))
    await dev.write_gatt_char(P.FTMS_CP, P.start_payload(), response=True)       # ohne Init
    await dev.write_gatt_char(P.FTMS_CP, P.QZ_INIT, response=True)
    await dev.write_gatt_char(P.FTMS_CP, P.speed_payload(2.0), response=True)    # Band steht
    await dev.write_gatt_char(P.FTMS_CP, P.incline_payload(1.0), response=True)  # Band steht
    await dev.write_gatt_char(P.FTMS_CP, P.start_payload(), response=True)
    await asyncio.sleep(0.1)
    assert acks == [bytes.fromhex(x) for x in ("80 07 05", "80 00 01", "80 02 04", "80 03 04", "80 07 01")]
    assert dev.state == "QSRunningRC" and dev.speed_set == 1.2


async def test_disconnect_injection(dev):
    called = []
    dev.disconnected_callback = called.append
    dev.inject_disconnect()
    assert called == [dev] and not dev.is_connected
    with pytest.raises(BleakError):
        await dev.write_gatt_char(P.TG_WRITE, b"@")
    await dev.connect()          # allow_reconnect=True
    assert dev.is_connected
    dev.allow_reconnect = False
    dev.inject_disconnect()
    with pytest.raises(BleakError):
        await dev.connect()
