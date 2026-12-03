# SPDX-License-Identifier: EUPL-1.2
"""Rad-Kennzahlen aus echten Recorder-Samples und alte Historieneinträge."""
import csv
import math
import time
from statistics import mean

import pytest
from fastapi.testclient import TestClient

from fitdata import START, synthetic_run
from myrun_training.config import Config, PathsConfig, TrainerConfig
from myrun_training.engine.bike import BikeTrainingEngine
from myrun_training.engine.recorder import Recorder
from myrun_training.web.app import create_app
from myrun_training.web.trainer_state import TrainerService


METRICS = {'avg_power_w', 'max_power_w', 'avg_cadence_rpm'}


def test_summary_uses_finite_recorded_values_and_zero(tmp_path):
    engine = BikeTrainingEngine(TrainerService(tmp_path, sim=True), TrainerConfig())
    engine.recorder = Recorder(sport='bike')
    for power, cadence in [(0, 0), (100, 80), (200, 100), (None, None),
                           (float('nan'), float('inf')), (float('-inf'), '90'), (True, False), (-10, -5)]:
        engine.recorder.add_sample(state='running', power_w=power, cadence_rpm=cadence)
    engine.recorder.add_sample(state='paused', power_w=9999, cadence_rpm=9999)
    engine.recorder.add_sample(state='finishing', power_w=9999, cadence_rpm=9999)
    totals = engine.build_summary()['totals']
    assert totals['avg_power_w'] == 100
    assert totals['max_power_w'] == 200
    assert totals['avg_cadence_rpm'] == 60
    engine.recorder.samples.clear()
    engine.recorder.add_sample(state='running', power_w=float('nan'), cadence_rpm=None)
    assert {key: engine.build_summary()['totals'][key] for key in METRICS} == dict.fromkeys(METRICS)
    engine.recorder.samples.clear()
    engine.recorder.add_sample(state='running', power_w=0, cadence_rpm=0)
    assert {key: engine.build_summary()['totals'][key] for key in METRICS} == dict.fromkeys(METRICS, 0)


def test_simulator_saved_summary_and_history_projection(tmp_path):
    app = create_app(Config(paths=PathsConfig(data_dir=str(tmp_path / 'data'))), sim=True, time_scale=10)
    with TestClient(app) as client:
        history = app.state.app_state.history
        old_summary, old_samples = synthetic_run()
        old_id = history.save('rider', 'test', START, old_summary, old_samples)
        old_bytes = (history.run_dir('rider', old_id) / 'summary.json').read_bytes()
        legacy_bike_id = history.save('rider', 'test', START, {**old_summary, 'sport': 'bike'}, old_samples)
        assert client.post('/api/users', json={'id': 'rider', 'name': 'Rider', 'ref_paces': {'10k': '6:00'}}).status_code == 201
        workout = {'id': 'bike', 'name': 'Bike', 'sport': 'bike', 'blocks': [{'label': 'ride', 'duration_s': 600, 'speed_mode': 'hold'}]}
        assert client.post('/api/workouts', json=workout).status_code == 201
        assert client.put('/api/trainer/known', json={'address': 'SIM-BIKE-00-01', 'name': 'Simulator'}).status_code == 200
        assert client.post('/api/training/load', json={'user': 'rider', 'workout': 'bike', 'sport': 'bike'}).status_code == 200
        assert client.post('/api/training/connect', json={}).status_code == 200
        assert client.post('/api/training/start', json={'confirm': True}).status_code == 200
        # Auf ein reguläres Sample des Simulators warten, auch bei hoher Systemlast.
        deadline = time.monotonic() + 5
        recorder = app.state.app_state.engine.recorder
        while time.monotonic() < deadline:
            if any(row['state'] == 'running' and row['power_w'] is not None
                   and row['cadence_rpm'] is not None for row in recorder.samples):
                break
            time.sleep(0.02)
        else:
            pytest.fail('Simulator hat kein reguläres Rad-Sample aufgezeichnet')
        assert client.post('/api/training/stop').status_code == 200
        assert client.post('/api/training/finish', json={'confirm': True}).status_code == 200
        rows = {r['run_id']: r for r in client.get('/api/history/rider').json()}
        assert METRICS.isdisjoint(rows[old_id])
        assert {k: rows[legacy_bike_id][k] for k in METRICS} == dict.fromkeys(METRICS)
        assert (history.run_dir('rider', old_id) / 'summary.json').read_bytes() == old_bytes
        bike = next(row for key, row in rows.items() if key not in (old_id, legacy_bike_id))
        saved = history.get('rider', bike['run_id'])
        with history.samples_path('rider', bike['run_id']).open(newline='') as fh:
            samples = list(csv.DictReader(fh))
        for column, avg_key in [('power_w', 'avg_power_w'), ('cadence_rpm', 'avg_cadence_rpm')]:
            values = [float(row[column]) for row in samples if row['state'] == 'running' and row[column] and math.isfinite(float(row[column])) and float(row[column]) >= 0]
            assert values
            assert saved['totals'][avg_key] == pytest.approx(mean(values))
            assert bike[avg_key] == saved['totals'][avg_key]
        powers = [float(row['power_w']) for row in samples if row['state'] == 'running' and row['power_w'] and math.isfinite(float(row['power_w'])) and float(row['power_w']) >= 0]
        assert saved['totals']['max_power_w'] == (max(powers) if powers else None)
        assert bike['max_power_w'] == saved['totals']['max_power_w']
