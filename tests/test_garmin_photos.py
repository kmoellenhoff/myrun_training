"""Garmin-Bildbudget und Auswahl der gespeicherten Aktivitätsfotos."""
from types import SimpleNamespace

from test_garmin import env  # noqa: F401 - gemeinsames Test-Fixture


class ImageClient:
    def __init__(self, existing):
        self.existing = existing
        self.uploaded = []

    def get_activity_images(self, activity_id):
        if isinstance(self.existing, Exception):
            raise self.existing
        return self.existing

    def upload_activity_image(self, activity_id, path):
        self.uploaded.append(path)
        return {"imageId": f"new-{len(self.uploaded)}"}


def profile(standard=True, photos=True):
    return SimpleNamespace(name="Anna", hr_max=None, garmin=SimpleNamespace(upload_images=standard),
                           photos=SimpleNamespace(upload_garmin=photos))


def test_budget_includes_foreign_images_and_prioritizes_photos(env, monkeypatch):
    run_dir = env.hist.run_dir("anna", env.run)
    env.hist.make_images("anna", env.run, "Anna", None)
    photos = [run_dir / f"foto-{n}.png" for n in range(6)]
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: photos)
    client = ImageClient([{"imageId": str(n)} for n in range(5)])
    result = env.svc._attach_images(client, profile(), "anna", env.run, 1)
    assert [p.rsplit("/", 1)[-1] for p in client.uploaded] == [
        "overview.png", "charts.png", "foto-0.png", "foto-1.png", "foto-2.png"]
    assert result["count"] == 5 and "Bildlimit" in result["message"]


def test_separate_photo_preference_and_full_budget(env, monkeypatch):
    run_dir = env.hist.run_dir("anna", env.run)
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: [run_dir / "foto.png"])
    client = ImageClient([])
    result = env.svc._attach_images(client, profile(False, True), "anna", env.run, 1)
    assert result["count"] == 1 and client.uploaded[0].endswith("foto.png")
    client = ImageClient([{}] * 10)
    result = env.svc._attach_images(client, profile(False, True), "anna", env.run, 1)
    assert result["count"] == 0 and not client.uploaded
    client = ImageClient([])
    result = env.svc._attach_images(client, profile(False, False), "anna", env.run, 1)
    assert result["count"] == 0 and not client.uploaded


def test_query_failure_keeps_known_ids_and_uploads_nothing(env, monkeypatch):
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: [])
    client = ImageClient(ConnectionError("nicht verfügbar"))
    result = env.svc._attach_images(client, profile(False), "anna", env.run, 1, ["old"])
    assert result["state"] == "failed" and result["ids"] == ["old"] and not client.uploaded


def test_retained_ids_count_when_legacy_client_cannot_query(env, monkeypatch):
    run_dir = env.hist.run_dir("anna", env.run)
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: [run_dir / "foto.png"])
    client = SimpleNamespace(upload_activity_image=lambda *a: {"imageId": "new"})
    result = env.svc._attach_images(client, profile(False), "anna", env.run, 1, [str(n) for n in range(10)])
    assert result["count"] == 0 and len(result["ids"]) == 10


def test_reattach_preserves_failed_deletion_and_foreign_images(env, monkeypatch):
    env.hist.make_images("anna", env.run, "Anna", None)
    env.hist.update_summary("anna", env.run, {"upload": {"state": "ok", "activity_id": 1,
                                                    "images": {"ids": ["old", "gone"]}}})
    run_dir = env.hist.run_dir("anna", env.run)
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: [run_dir / "foto.png"])
    monkeypatch.setattr(env.users, "get", lambda _: profile())

    class ReattachClient(ImageClient):
        def delete_activity_image(self, activity_id, image_id):
            if image_id == "old":
                raise ConnectionError("nicht entfernt")

    client = ReattachClient([{"imageId": "old"}] + [{"imageId": f"foreign-{n}"} for n in range(7)])
    monkeypatch.setattr(env.svc, "_token_client", lambda _: client)
    result = env.svc.attach_images_run("anna", env.run)
    assert result["count"] == 2 and result["ids"][0] == "old"
    assert [p.rsplit("/", 1)[-1] for p in client.uploaded] == ["overview.png", "charts.png"]
    assert env.hist.get("anna", env.run)["upload"]["images"]["ids"] == result["ids"]


def test_render_failure_still_attaches_photos(env, monkeypatch):
    run_dir = env.hist.run_dir("anna", env.run)
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: [run_dir / "foto.png"])
    def fail(*args):
        raise OSError("kein Speicherplatz")
    monkeypatch.setattr(env.hist, "make_images", fail)
    client = ImageClient([])
    result = env.svc._attach_images(client, profile(), "anna", env.run, 1)
    assert result["state"] == "failed" and result["count"] == 1
    assert client.uploaded[0].endswith("foto.png")


def test_photo_failure_still_attaches_standard_images(env, monkeypatch):
    env.hist.make_images("anna", env.run, "Anna", None)
    def fail(_):
        raise OSError("Fotos nicht lesbar")
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", fail)
    client = ImageClient([])
    result = env.svc._attach_images(client, profile(), "anna", env.run, 1)
    assert result["state"] == "failed" and result["count"] == 2
    assert [p.rsplit("/", 1)[-1] for p in client.uploaded] == ["overview.png", "charts.png"]


def test_manual_reattach_includes_standard_images_when_auto_disabled(env, monkeypatch):
    env.hist.make_images("anna", env.run, "Anna", None)
    monkeypatch.setattr("myrun_training.photos.activity_photo_paths", lambda _: [])
    client = ImageClient([])
    result = env.svc._attach_images(client, profile(False, False), "anna", env.run, 1, regenerate=True)
    assert result["count"] == 2
