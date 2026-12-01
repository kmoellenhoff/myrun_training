# SPDX-License-Identifier: EUPL-1.2
import io
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from myrun_training.photos import PhotoError, PhotoSession, activity_photo_paths, photo_path, read_manifest, validate_image


def image_bytes(fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", (5, 5), "red").save(out, fmt)
    return out.getvalue()


def test_image_validation():
    blob = image_bytes()
    assert validate_image(blob, "image/png")[1] == ".png"
    with pytest.raises(PhotoError):
        validate_image(blob, "image/jpeg")
    with pytest.raises(PhotoError):
        validate_image(blob[:20], "image/png")
    with pytest.raises(PhotoError):
        validate_image(b"a" * (4 * 1024 * 1024 + 1), "image/png")


def test_concurrent_attach_and_add(tmp_path):
    session = PhotoSession(6)
    blob = image_bytes()
    session.add(blob, "image/png", "start", "", 0, 0)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(session.attach, tmp_path)
        b = pool.submit(session.add, blob, "image/png", "finish", "", 500, 300)
        a.result()
        finish = b.result()
    manifest = read_manifest(tmp_path)
    assert len(manifest["photos"]) == 2
    assert photo_path(tmp_path, finish["id"]).read_bytes() == blob
    assert [p.name for p in activity_photo_paths(tmp_path)] == [p["filename"] for p in manifest["photos"]]
    with pytest.raises(PhotoError):
        photo_path(tmp_path, "../../summary.json")
    session.close()
    with pytest.raises(PhotoError):
        session.add(blob, "image/png", "poi", "Ort", 1, 1)


def test_manifest_cannot_escape_photos(tmp_path):
    outside = tmp_path / "summary.json"
    outside.write_text("secret")
    (tmp_path / "photos.json").write_text(json.dumps({"photos": [{"id": "a" * 32, "kind": "poi", "filename": "../summary.json"}]}))
    assert activity_photo_paths(tmp_path) == []
    with pytest.raises(PhotoError):
        photo_path(tmp_path, "a" * 32)


def test_photo_endpoint_validation_and_run_identity(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from myrun_training.config import Config, PathsConfig, TreadmillConfig
    from myrun_training.engine.runner import EngineState
    from myrun_training.web.app import create_app

    cfg = Config(paths=PathsConfig(data_dir=str(tmp_path / 'data')),
                 treadmill=TreadmillConfig(connect_on_start=False))
    app = create_app(cfg, sim=True)
    with TestClient(app) as client:
        st = app.state.app_state
        engine = SimpleNamespace(state=EngineState.ready, run_id=None,
                                 snapshot=lambda: {'elapsed_s': 0, 'distance_m': 0, 'outcome': None})
        session = PhotoSession(3)
        session.engine = engine
        session.terminal_at = None
        st.engine, st.photo_session, st.load_id = engine, session, 'load-a'
        params = {'load_id': 'load-a', 'kind': 'overview', 'distance_m': 0, 'elapsed_s': 0}
        def post(p=params, body=None, content_type='image/png'):
            return client.post('/api/training/photo', params=p,
                               content=image_bytes() if body is None else body,
                               headers={'content-type': content_type})
        assert post({**params, 'load_id': 'wrong'}).status_code == 409
        assert post({**params, 'run_id': 'wrong'}).status_code == 409
        assert post({**params, 'distance_m': -1}).status_code == 400
        assert post({**params, 'distance_m': 6}).status_code == 400
        assert post({**params, 'label': 'illegal'}).status_code == 400
        assert post(content_type='image/gif').status_code == 400
        assert post(body=b'x' * (4 * 1024 * 1024 + 1)).status_code == 413
        assert post(body=b'bad').status_code == 400
        assert post().status_code == 200
        assert post().status_code == 409
        st.engine = st.photo_session = None


def test_finish_waits_for_first_photo_and_unblocks_on_finish(tmp_path):
    import asyncio
    from types import SimpleNamespace
    from myrun_training.engine.runner import EngineState
    from myrun_training.web.state import AppState

    async def run():
        session = PhotoSession(3)
        session.engine = SimpleNamespace(state=EngineState.finished, run_id='run')
        session.profile = SimpleNamespace(id='user')
        session.saved = True
        session.finish_event, session.done = asyncio.Event(), asyncio.Event()
        sent = []
        st = SimpleNamespace(history=SimpleNamespace(run_dir=lambda *_: tmp_path),
                             garmin=SimpleNamespace(on_run_saved=lambda *a: sent.append(a)),
                             _photo_sessions={session}, _photo_map=lambda *_: None)
        task = asyncio.create_task(AppState._finish_photos(st, session))
        await asyncio.sleep(.05)
        assert not task.done() and not sent
        await asyncio.to_thread(session.add, image_bytes(), 'image/png', 'finish', '', 0, 0)
        session.finish_event.set()
        await asyncio.wait_for(task, 1)
        assert session.done.is_set() and session.closed and len(sent) == 1
        assert read_manifest(tmp_path)['photos'][0]['kind'] == 'finish'
    asyncio.run(run())


def test_map_persists_gps_and_handles_missing_track(tmp_path):
    from types import SimpleNamespace
    from myrun_training.web.state import AppState

    session = PhotoSession(3)
    session.profile = SimpleNamespace(id='user')
    session.add(image_bytes(), 'image/png', 'start', '', 0, 0)
    session.attach(tmp_path)
    track = {'coords': 'local', 'points': [[1, 2], [11, 12]], 'distances_m': [1, 10]}
    geo = SimpleNamespace(local_to_geo=lambda x, y: (x + 40, y - 70))
    history = SimpleNamespace(run_dir=lambda *_: tmp_path, track=lambda *a, **k: track,
                              get=lambda *_: {}, _course3d_geo=lambda _: geo)
    st = SimpleNamespace(history=history)
    AppState._photo_map(st, session, 'run')
    manifest = read_manifest(tmp_path)
    assert manifest['photos'][0]['position'] == [1, 2]
    assert manifest['photos'][0]['gps'] == [41, -68]
    assert photo_path(tmp_path, 'map').read_bytes().startswith(b'\x89PNG')
    history.track = lambda *a, **k: None
    AppState._photo_map(st, session, 'run')
    assert photo_path(tmp_path, 'map').is_file()
