# SPDX-License-Identifier: EUPL-1.2
import io

import pytest
from PIL import Image

from myrun_training.photo_map import position_at_distance, render_photo_map


def test_position_interpolates_absolute_distances_and_does_not_invent_positions():
    track = {"points": [[10, 20], [20, 40], [30, 50]], "distances_m": [100, 200, 300]}
    assert position_at_distance(track, 150) == [15, 30]
    assert position_at_distance(track, 300) == [30, 50]
    assert position_at_distance(track, 99) is None
    assert position_at_distance(track, float("nan")) is None
    assert position_at_distance({"points": [[0, 0]], "distances_m": []}, 0) is None
    assert position_at_distance({"points": [[0, 0], [1, 1]], "distances_m": [0, 0]}, 0) is None


def test_photo_map_renders_local_archipelago_and_missing_positions():
    track = {"coords": "local", "name": "Inseln", "points": [[0, 0], [50, 20], [200, 0]],
             "distances_m": [0, 10, 20], "outlines": [[[0, 0], [30, 0], [30, 30], [0, 0]],
                                                         [[180, 0], [210, 0], [210, 30], [180, 0]]]}
    png = render_photo_map(track, [{"label": "Start", "distance_m": 0},
                                   {"label": "Fähre", "distance_m": 5},
                                   {"label": "Unbekannt"}])
    im = Image.open(io.BytesIO(png))
    assert im.format == "PNG"
    assert im.size == (1280, 900)
    assert im.getpixel((640, 400)) != im.getpixel((50, 140))


def test_photo_map_handles_gps_and_absent_track():
    gps = {"points": [[41.0, 8.0], [41.001, 8.002]], "distances_m": [0, 100]}
    assert position_at_distance(gps, 50) == pytest.approx([41.0005, 8.001])
    for track in (gps, None, {"points": [[float("nan"), 2], [1, 2]]}):
        image = Image.open(io.BytesIO(render_photo_map(track, [{"label": "Ziel", "distance_m": 50}])))
        image.verify()
