from myrun_training.history import ghost_course_key


def test_ghost_key_keeps_legacy_and_distinguishes_turns_and_islands():
    course = {"kind": "island_fixed", "id": "archipel", "route_id": "runde"}
    forward = {"edges": [{"edge_id": "weg", "start_m": 0, "length_m": 400}]}
    turn = {"edges": [*forward["edges"], {"edge_id": "weg~r", "start_m": 150,
                                              "length_m": 150, "edge_offset_m": 250, "island": "vulkan"}]}
    legacy = ghost_course_key(course, "w")
    assert ghost_course_key(course, "w", forward) == legacy
    key = ghost_course_key(course, "w", turn)
    assert key != legacy
    assert key == ghost_course_key({**course, "route": turn}, "w")
    other = {"edges": [*turn["edges"][:-1], {**turn["edges"][-1], "start_m": 160}]}
    assert ghost_course_key(course, "w", other) != key
    other["edges"][-1] = {**turn["edges"][-1], "island": "klaus"}
    assert ghost_course_key(course, "w", other) != key


def test_variants_are_explicit_and_never_automatically_selected(tmp_path):
    import json
    from myrun_training.history import HistoryStore
    store = HistoryStore(tmp_path)
    course = {"kind": "island_fixed", "id": "insel", "route_id": "runde"}
    forward = [{"edge_id": "a", "start_m": 0, "length_m": 600}]
    reverse = [{"edge_id": "a", "start_m": 0, "length_m": 300},
               {"edge_id": "a~r", "start_m": 300, "length_m": 300, "edge_offset_m": 300}]
    for run_id, edges in [("20260101_120000_w", forward), ("20260102_120000_w", reverse)]:
        path = tmp_path / "history" / "test" / run_id
        path.mkdir(parents=True)
        (path / "samples.csv").write_text("state,elapsed_s,distance_m\n")
        (path / "summary.json").write_text(json.dumps({"course3d": {**course, "route": {"edges": edges}},
            "workout": {"id": "w"}, "totals": {"distance_m": 600, "elapsed_s": 300}}))
    key = ghost_course_key(course, "w")
    assert [r['run_id'] for r in store.ghost_candidates('test', key)] == ['20260101_120000_w']
    variants = store.ghost_variants('test', key)
    assert [r['run_id'] for r in variants] == ['20260102_120000_w']
    assert variants[0]['route_segments'] == reverse
    assert store.ghost_variants('test', ghost_course_key({**course, 'id': 'andere'}, 'w')) == []
