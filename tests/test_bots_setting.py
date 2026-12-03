"""Profileinstellung „Mitläufer (Bots)“: reine Anzeige-Einstellung für die 3D-Ansicht."""
import json

import pytest

from myrun_training.users import BOT_LEVELS, UserError, UserProfile, UserStore

from test_web import USER, client, setup_training, start_running, training  # noqa: F401


def make() -> UserProfile:
    return UserProfile.from_dict({"id": "anna", "name": "Anna", "ref_paces_s_per_km": {"10k": 360}})


def test_default_off_roundtrip_and_legacy(tmp_path):
    store = UserStore(tmp_path)
    profile = make()
    assert profile.bots == "off" and profile.to_dict()["bots"] == "off"
    for level in BOT_LEVELS:
        profile.bots = level
        store.save(profile)
        assert store.get(profile.id).bots == level
    legacy = profile.to_dict()
    del legacy["bots"]
    (store.dir / f"{profile.id}.json").write_text(json.dumps(legacy), encoding="utf-8")
    assert store.get(profile.id).bots == "off"          # fehlend (altes Profil) = aus


@pytest.mark.parametrize("value", [None, 1, True, "viele", "", [], {}])
def test_invalid_bots(value):
    with pytest.raises(UserError, match="bots"):
        UserProfile.from_dict({**make().to_dict(), "bots": value})


def test_put_bots_during_running_training(client):
    start_running(client)
    assert training(client)["user"]["bots"] == "off"
    r = client.put(f"/api/users/{USER['id']}/bots", json={"level": "few"})
    assert r.status_code == 200 and r.json() == {"id": USER["id"], "bots": "few"}
    assert training(client)["state"] == "running"
    assert training(client)["user"]["bots"] == "few"
    assert client.get(f"/api/users/{USER['id']}").json()["bots"] == "few"
    # Das Profil selbst bleibt während des Trainings gesperrt
    assert client.put(f"/api/users/{USER['id']}", json={**USER, "bots": "many"}).status_code == 409
    assert client.put(f"/api/users/{USER['id']}/bots", json={"level": "many"}).status_code == 200
    assert training(client)["user"]["bots"] == "many"


def test_put_bots_invalid_and_unknown_user(client):
    setup_training(client)
    url = f"/api/users/{USER['id']}/bots"
    for body in ({"level": "viele"}, {"level": 2}, {"level": None}, {}):
        assert client.put(url, json=body).status_code == 400
    assert client.get(f"/api/users/{USER['id']}").json()["bots"] == "off"
    assert client.put("/api/users/gibtsnicht/bots", json={"level": "few"}).status_code == 404


def test_put_user_without_bots_keeps_value(client):
    assert client.post("/api/users", json=USER).json()["bots"] == "off"
    assert client.put(f"/api/users/{USER['id']}/bots", json={"level": "medium"}).status_code == 200
    r = client.put(f"/api/users/{USER['id']}", json={k: v for k, v in USER.items() if k != "bots"})
    assert r.status_code == 200 and r.json()["bots"] == "medium"
    assert client.put(f"/api/users/{USER['id']}", json={**USER, "bots": "viele"}).status_code == 400
    assert client.put(f"/api/users/{USER['id']}", json={**USER, "bots": "off"}).json()["bots"] == "off"
