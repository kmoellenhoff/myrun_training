# SPDX-License-Identifier: EUPL-1.2
import json

import pytest

from myrun_training.users import (AVATAR_IDS, UserError, UserProfile, UserStore, format_pace, pace_to_speed_kmh, parse_pace,
                                  speed_to_pace)


def make(uid="anna", pace=300.0, **kw):
    return UserProfile(id=uid, name=uid.title(), ref_paces_s_per_km={"10k": pace}, **kw)


def test_pace_helpers():
    assert parse_pace("4:30") == 270.0
    assert parse_pace(" 4:30 min/km ") == 270.0
    assert format_pace(270) == "4:30" and format_pace(305.4) == "5:05"
    assert pace_to_speed_kmh(300) == pytest.approx(12.0)
    assert speed_to_pace(12) == pytest.approx(300)
    for bad in ("4,30", "abc", "4:75", ""):
        with pytest.raises(UserError, match="nicht lesbar"):
            parse_pace(bad)


def test_reference_speed():
    u = make(pace=300)
    assert u.reference_speed_kmh() == pytest.approx(12.0)
    with pytest.raises(UserError):
        u.reference_speed_kmh("5k")


@pytest.mark.parametrize("kw", [
    {"uid": "Bad Id"}, {"uid": ""}, {"uid": "x" * 33}, {"pace": 100}, {"pace": 1000},
    {"max_speed_kmh": 0.5}, {"max_speed_kmh": 26}, {"max_incline_pct": 16}, {"max_incline_pct": -1},
    {"hr_max": 99}, {"hr_max": 231}])
def test_validation(kw):
    with pytest.raises(UserError):
        make(**kw).validate()


def test_10k_required():
    with pytest.raises(UserError, match="10-km"):
        UserProfile(id="a", name="A", ref_paces_s_per_km={"5k": 280}).validate()


def test_store_roundtrip_multiple_users(tmp_path):
    st = UserStore(tmp_path)
    assert st.list() == []
    st.save(make("anna", hr_max=185))
    st.save(make("ben", pace=330, max_speed_kmh=14))
    assert [u.id for u in st.list()] == ["anna", "ben"]
    assert st.get("ben").max_speed_kmh == 14 and st.exists("anna")
    assert not list((tmp_path / "users").glob("*.tmp"))
    data = json.loads((tmp_path / "users" / "anna.json").read_text(encoding="utf-8"))
    assert set(data) == {"id", "name", "ref_paces_s_per_km", "max_speed_kmh", "max_incline_pct", "hr_max",
                         "garmin", "hr_sensor", "virtual_course", "avatar", "photos", "auto_3d_on_start", "bots", "strava", "auto_lap",
                         "ftp_w", "weight_kg"}
    assert data["avatar"] == "classic"
    st.delete("anna")
    assert [u.id for u in st.list()] == ["ben"]
    with pytest.raises(UserError):
        st.get("anna")


def test_cycling_profile_roundtrip_and_legacy(tmp_path):
    store = UserStore(tmp_path)
    legacy = {"id": "anna", "name": "Anna", "ref_paces_s_per_km": {"10k": 300}}
    profile = UserProfile.from_dict(legacy)
    assert (profile.ftp_w, profile.weight_kg) == (None, None)
    profile.ftp_w, profile.weight_kg = 220, 72.5
    store.save(profile)
    loaded = store.get("anna")
    assert (loaded.ftp_w, loaded.weight_kg) == (220, 72.5)


def test_legacy_profile_with_max_power_w_loads_and_drops_it(tmp_path):
    store = UserStore(tmp_path)
    p = UserProfile.from_dict({"id": "anna", "name": "Anna", "ref_paces_s_per_km": {"10k": 300}, "max_power_w": 350})
    assert p.ftp_w is None and not hasattr(p, "max_power_w")
    store.save(p)
    data = json.loads((tmp_path / "users" / "anna.json").read_text(encoding="utf-8"))
    assert "max_power_w" not in data


@pytest.mark.parametrize("field,value", [("ftp_w", 0), ("ftp_w", True), ("ftp_w", float("nan")),
                                          ("weight_kg", 19), ("weight_kg", 301)])
def test_cycling_profile_invalid(field, value):
    with pytest.raises(UserError):
        make(**{field: value}).validate()


def test_avatar_roundtrip_and_legacy_profile(tmp_path):
    store = UserStore(tmp_path)
    profile = make()
    assert profile.avatar == "classic"
    for avatar in AVATAR_IDS:
        profile.avatar = avatar
        store.save(profile)
        assert store.get(profile.id).avatar == avatar

    legacy = profile.to_dict()
    del legacy["avatar"]
    (store.dir / f"{profile.id}.json").write_text(json.dumps(legacy), encoding="utf-8")
    assert store.get(profile.id).avatar == "classic"


@pytest.mark.parametrize("avatar", [None, 1, False, {}, [], "", "../runner", "unknown"])
def test_invalid_avatar(avatar):
    with pytest.raises(UserError, match="avatar"):
        UserProfile.from_dict({**make().to_dict(), "avatar": avatar})


def test_store_rejects_path_traversal(tmp_path):
    with pytest.raises(UserError):
        UserStore(tmp_path).get("../x")


def test_photo_settings_defaults_roundtrip_and_legacy(tmp_path):
    store = UserStore(tmp_path)
    profile = make()
    assert profile.to_dict()["photos"] == {"enabled": True, "max_count": 12, "upload_garmin": True}
    data = profile.to_dict()
    del data["photos"]
    assert UserProfile.from_dict(data).to_dict()["photos"] == profile.to_dict()["photos"]
    data["photos"] = {"enabled": False, "max_count": 3, "upload_garmin": False}
    store.save(UserProfile.from_dict(data))
    assert store.get(profile.id).to_dict()["photos"] == data["photos"]


@pytest.mark.parametrize("photos", [None, [], {"enabled": 1}, {"upload_garmin": "false"},
                                    {"max_count": True}, {"max_count": 2}, {"max_count": 31},
                                    {"max_count": 12.0}])
def test_invalid_photo_settings(photos):
    with pytest.raises(UserError, match="photos"):
        UserProfile.from_dict({**make().to_dict(), "photos": photos})


def test_auto_3d_on_start_default_off_roundtrip_and_legacy(tmp_path):
    store = UserStore(tmp_path)
    profile = make()
    assert profile.auto_3d_on_start is False and profile.to_dict()["auto_3d_on_start"] is False
    profile.auto_3d_on_start = True
    store.save(profile)
    assert store.get(profile.id).auto_3d_on_start is True
    legacy = profile.to_dict()
    del legacy["auto_3d_on_start"]
    (store.dir / f"{profile.id}.json").write_text(json.dumps(legacy), encoding="utf-8")
    assert store.get(profile.id).auto_3d_on_start is False          # fehlend (altes Profil) = aus


@pytest.mark.parametrize("value", [None, 1, "true", [], {}])
def test_invalid_auto_3d_on_start(value):
    with pytest.raises(UserError, match="auto_3d_on_start"):
        UserProfile.from_dict({**make().to_dict(), "auto_3d_on_start": value})
