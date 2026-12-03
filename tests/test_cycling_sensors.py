# SPDX-License-Identifier: EUPL-1.2
import asyncio
import struct

import pytest

from myrun_training.ble.cycling_sensors import (
    CSC_MEASUREMENT, CYCLING_POWER_MEASUREMENT, CyclingSensorDecoder,
    CyclingSensorSubscriber,
)


def test_power_flags_signed_and_crank_rollover():
    decoder = CyclingSensorDecoder()
    # Pedal balance and accumulated torque precede the crank fields.
    first = struct.pack('<HhBHHH', 0x25, -12, 42, 100, 65535, 65024)
    second = struct.pack('<HhBHHH', 0x25, 210, 42, 100, 0, 512)
    assert decoder.feed_power(first).power_w == -12
    sample = decoder.feed_power(second)
    assert sample.power_w == 210
    assert sample.cadence_rpm == pytest.approx(60)


def test_csc_wheel_and_crank_rollover_and_zero_elapsed():
    decoder = CyclingSensorDecoder(wheel_circumference_m=2.0)
    first = struct.pack('<BIHHH', 3, 0xffffffff, 65024, 65535, 65024)
    second = struct.pack('<BIHHH', 3, 0, 512, 0, 512)
    assert decoder.feed_csc(first).speed_kmh is None
    sample = decoder.feed_csc(second)
    assert sample.cadence_rpm == pytest.approx(60)
    assert sample.speed_kmh == pytest.approx(7.2)
    assert decoder.feed_csc(second).cadence_rpm is None


def test_power_wheel_uses_2048_hz_and_source_state_is_separate():
    decoder = CyclingSensorDecoder(wheel_circumference_m=2)
    decoder.feed_power(struct.pack('<HhIH', 0x10, 100, 10, 100))
    sample = decoder.feed_power(struct.pack('<HhIH', 0x10, 110, 11, 2148))
    assert sample.speed_kmh == pytest.approx(7.2)
    assert decoder.feed_csc(struct.pack('<BIH', 1, 11, 2148)).speed_kmh is None
    decoder.reset()
    assert decoder.feed_power(struct.pack('<HhIH', 0x10, 110, 12, 4196)).speed_kmh is None


def test_truncated_packets_do_not_advance_counters():
    decoder = CyclingSensorDecoder()
    assert decoder.feed_power(b'\x25\x00\x01\x00') is None
    assert decoder.feed_csc(b'\x02\x01') is None
    decoder.feed_csc(struct.pack('<BHH', 2, 1, 1024))
    assert decoder.feed_csc(b'\x03\x00') is None
    assert decoder.feed_csc(struct.pack('<BHH', 2, 2, 2048)).cadence_rpm == pytest.approx(60)


def test_subscriber_receives_and_unsubscribes_without_writes():
    class Client:
        def __init__(self):
            self.callbacks = {}
        async def start_notify(self, char, callback):
            self.callbacks[char] = callback
        async def stop_notify(self, char):
            del self.callbacks[char]

    async def run():
        client, samples = Client(), []
        subscriber = CyclingSensorSubscriber(client, samples.append)
        await subscriber.start()
        assert set(client.callbacks) == {CYCLING_POWER_MEASUREMENT, CSC_MEASUREMENT}
        client.callbacks[CYCLING_POWER_MEASUREMENT](None, struct.pack('<Hh', 0, 200))
        assert samples[0].power_w == 200
        await subscriber.stop()
        assert not client.callbacks

    asyncio.run(run())


def test_subscriber_rolls_back_partial_start():
    class Client:
        def __init__(self):
            self.subscribed = []
        async def start_notify(self, char, callback):
            if char == CSC_MEASUREMENT:
                raise RuntimeError('unavailable')
            self.subscribed.append(char)
        async def stop_notify(self, char):
            self.subscribed.remove(char)

    async def run():
        client = Client()
        subscriber = CyclingSensorSubscriber(client, lambda sample: None)
        with pytest.raises(RuntimeError):
            await subscriber.start()
        assert client.subscribed == []

    asyncio.run(run())
