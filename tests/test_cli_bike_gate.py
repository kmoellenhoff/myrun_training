from types import SimpleNamespace

import pytest
from myrun_training import cli
from myrun_training.config import Config
from myrun_training.workouts.model import Workout, Segment


@pytest.mark.asyncio
async def test_train_rejects_bike_before_treadmill_session(monkeypatch, capsys):
    workout = Workout(id='bike', name='Bike', sport='bike', blocks=[Segment(duration_s=60, speed_mode='hold')])
    user_store = SimpleNamespace(get=lambda _: object())
    library = SimpleNamespace(ensure_examples=lambda _: None, get=lambda _: workout)
    monkeypatch.setattr(cli, '_stores', lambda cfg: (user_store, library))
    def forbidden(*args, **kwargs):
        pytest.fail('Laufband-Session oder Auflösung darf nicht aufgerufen werden')
    monkeypatch.setattr(cli, 'Session', forbidden)
    monkeypatch.setattr(cli, 'resolve', forbidden)
    assert await cli.cmd_train(SimpleNamespace(user='test', workout='bike'), Config()) == cli.RC_ARGS
    assert 'trainer ride' in capsys.readouterr().out
