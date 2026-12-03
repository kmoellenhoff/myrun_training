import struct

import pytest

from myrun_training.ble import trainer_protocol as p
from myrun_training.errors import CommandNotAllowed


def test_indoor_bike_all_fields_and_signed_values():
    packet = struct.pack('<HHHHH', 0x1ffe, 3210, 3000, 175, 160)
    packet += bytes.fromhex('56 34 12') + struct.pack('<hhhHHBBBHH', -4, -123, 245, 100, 200, 3, 150, 15, 1200, 90)
    result = p.parse_indoor_bike_data(packet)
    assert (result.speed_kmh, result.average_speed_kmh, result.cadence_rpm) == (32.1, 30, 87.5)
    assert (result.distance_m, result.resistance_level, result.power_w, result.average_power_w) == (0x123456, -4, -123, 245)
    assert (result.total_energy_kcal, result.energy_per_hour_kcal, result.energy_per_minute_kcal) == (100, 200, 3)
    assert (result.heart_rate_bpm, result.metabolic_equivalent, result.elapsed_time_s, result.remaining_time_s) == (150, 1.5, 1200, 90)
    for i in range(len(packet)):
        with pytest.raises(ValueError):
            p.parse_indoor_bike_data(packet[:i])


def test_more_data_omits_speed_and_fields_are_aligned():
    data = p.parse_indoor_bike_data(bytes.fromhex('45 00 b4 00 96 00'))
    assert data.speed_kmh is None
    assert data.cadence_rpm == 90
    assert data.power_w == 150
    with pytest.raises(ValueError):
        p.parse_indoor_bike_data(bytes.fromhex('00 00 00'))


def test_features_and_ranges():
    feature = p.parse_feature(struct.pack('<II', 4, (1 << 3) | (1 << 13)))
    assert feature.machine_features == 4 and feature.target_power_supported and feature.simulation_supported
    assert p.parse_power_range(struct.pack('<hhH', -20, 2000, 5)) == p.SupportedRange(-20, 2000, 5)
    assert p.parse_inclination_range(struct.pack('<hhH', -100, 150, 5)) == p.SupportedRange(-10, 15, .5)
    with pytest.raises(ValueError):
        p.parse_power_range(struct.pack('<hhH', 3, 2, 1))
    with pytest.raises(ValueError):
        p.parse_feature(b'\x00')


def test_commands_and_whitelist():
    assert p.request_control_payload() == b'\x00'
    assert p.start_payload() == b'\x07'
    assert p.pause_payload() == b'\x08\x02'
    assert p.target_power_payload(250) == bytes.fromhex('05 fa 00')
    assert p.simulation_payload(-1, -2.5, .004, .51) == bytes.fromhex('11 18 fc 06 ff 28 33')
    for packet in (p.request_control_payload(), p.start_payload(), p.pause_payload(), p.target_power_payload(250), p.simulation_payload(0, 0, 0, 0)):
        assert p.check_control_point_payload(packet) == packet
    for packet in (b'', b'\x02\x00\x00', b'\x08\x01', b'\x05\xff\xff', b'\x11'):
        with pytest.raises(CommandNotAllowed):
            p.check_control_point_payload(packet)
    with pytest.raises(ValueError):
        p.target_power_payload(-1)
    with pytest.raises(ValueError):
        p.simulation_payload(float('nan'), 0, 0, 0)


def test_control_response_and_machine_status():
    assert p.parse_control_point_response(bytes.fromhex('80 05 01'), 5).success
    assert not p.parse_control_point_response(bytes.fromhex('80 05 04'), 5).success
    for packet in (b'', bytes.fromhex('80 07 01'), bytes.fromhex('80 05 00'), bytes.fromhex('80 05 01 00')):
        with pytest.raises(ValueError):
            p.parse_control_point_response(packet, 5)
    assert p.parse_machine_status(bytes.fromhex('08 fa 00')) == p.MachineStatus(8, bytes.fromhex('fa 00'))
    with pytest.raises(ValueError):
        p.parse_machine_status(b'')
