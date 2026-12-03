from myrun_training import cli
from myrun_training.ble import sim_trainer


def test_trainer_cli_sim_scan_and_passive_monitor(monkeypatch, capsys):
    devices = []
    original = sim_trainer.SimulatedTrainerDevice

    def make_device(*args, **kwargs):
        device = original(*args, **kwargs)
        devices.append(device)
        return device

    monkeypatch.setattr(sim_trainer, 'SimulatedTrainerDevice', make_device)
    assert cli.main(['--sim', '--time-scale', '20', 'trainer', 'scan']) == 0
    assert '1 Gerät(e) gefunden' in capsys.readouterr().out
    assert cli.main(['--sim', '--time-scale', '20', 'trainer', 'status']) == 0
    output = capsys.readouterr().out
    assert '150 W' in output and '90,0 rpm' in output and '25,0 km/h' in output
    assert cli.main(['--sim', '--time-scale', '20', 'trainer', 'monitor', '--seconds', '2']) == 0
    assert capsys.readouterr().out.count('Leistung') == 2
    assert all(not device.writes and not device.is_connected for device in devices)
    assert all(device._task is None for device in devices)


def test_trainer_cli_requires_address_and_valid_duration(capsys):
    assert cli.main(['trainer', 'status']) == 2
    assert '--address' in capsys.readouterr().out
    assert cli.main(['--sim', 'trainer', 'monitor', '--seconds', '0']) == 2
    assert 'positiv' in capsys.readouterr().out
