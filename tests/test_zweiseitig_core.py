import pytest

from myrun_training.courses.catalog import get_course
from myrun_training.courses.network import Network, RouteGeometry, RouteTracker
from myrun_training.courses.terrain_incline import raw_slope_pct
from myrun_training.courses.archipelago import build_run


@pytest.mark.parametrize('name', ['klaus_island', 'vulkaninsel', 'lagunen_atoll', 'nebelinsel'])
def test_island_reverse_and_turn(name):
    course = get_course(name)
    net = Network(course['network'])
    tracker = RouteTracker(net)
    edge, offset = tracker.position(50)
    reverse = net.edges[edge + '~r']
    assert reverse['path'] == list(reversed(net.edges[edge]['path']))
    result = tracker.turn(50)
    assert result['edge_id'] == edge + '~r'
    assert result['edge_offset_m'] == pytest.approx(net.length(edge) - offset)
    assert tracker.position(60)[1] == pytest.approx(result['edge_offset_m'] + 10)
    geom = RouteGeometry(course['network'], [(edge, 0), (result['edge_id'], 50, result['edge_offset_m'])])
    assert geom.local_at(50) == pytest.approx(geom.local_at(50 - 0.00001), abs=0.001)
    assert tracker.summary(60)['edges'][-1]['edge_offset_m'] == pytest.approx(result['edge_offset_m'], abs=.001)


def test_terrain_reverse_slope():
    edge = {'id': 'e', 'from': 'a', 'to': 'b', 'name': 'Weg', 'path': [[0, 0], [100, 0]], 'length_m': 100,
            'elevation': [[0, 0], [100, 10]]}
    from myrun_training.courses.network import bidirectional_network
    data = bidirectional_network({'nodes': [{'id': 'a'}, {'id': 'b'}], 'edges': [edge], 'default_route': ['e']})
    tracker = RouteTracker(Network(data))
    assert raw_slope_pct(tracker, 20, 10) == pytest.approx(10)
    tracker.turn(20)
    assert raw_slope_pct(tracker, 20, 10) == pytest.approx(-10)


def test_archipelago_turn_mapping():
    course = get_course('klaus_island_archipel')
    tracker = build_run(course, None, 'scenery', get_course).tracker
    result = tracker.turn(50)
    assert result['island'] == 'klaus_island'
    assert tracker.locate(60)['edge_id'] == result['edge_id']
    assert tracker.summary(60)['edges'][-1]['edge_offset_m'] == pytest.approx(result['edge_offset_m'], abs=.001)


def test_archipelago_crossing_after_two_turns():
    tracker = build_run(get_course('klaus_island_archipel'), 'faehre_vulkaninsel', 'scenery', get_course).tracker
    tracker.turn(20)
    tracker.turn(30)
    assert any(tracker.locate(d)['island'] == 'vulkaninsel' for d in range(40, 1000, 5))


def test_pier_turn_and_no_return_option():
    tracker = build_run(get_course('klaus_island_archipel'), 'faehre_vulkaninsel', 'scenery', get_course).tracker
    pier = next(e for e in tracker.net.edges.values() if e['id'] == 'klaus_island/steg_ab')
    junction = pier['from']
    assert 'klaus_island/steg_an~r' not in tracker.net.outgoing(junction, 'klaus_island/kueste_1b')
    distance = sum(tracker.net.length(e) for e in tracker._seq[:tracker._seq.index('klaus_island/steg_ab')]) + 5
    assert tracker.can_turn(distance)
    assert tracker.turn(distance)['edge_id'] == 'steg_ab~r'


def test_turn_inbound_pier_returns_across_transfer():
    tracker = build_run(get_course('klaus_island_archipel'), 'faehre_vulkaninsel', 'scenery', get_course).tracker
    tracker.advance(250)
    pier = next(s for s in tracker.segments if s.edge_id == 'vulkaninsel/steg_an')
    d = pier.start_m + 2
    assert tracker.turn(d)['edge_id'] == 'steg_an~r'
    assert tracker.net.edges[tracker.segments[-1].edge_id]['to'] == 'vulkaninsel/n_anleger'
    assert any(tracker.locate(x)['island'] == 'klaus_island' for x in range(int(d + 4), int(d + 100)))


def test_exact_node_turn_continues_and_reverse_route_defaults():
    net = Network(get_course('klaus_island')['network'])
    tracker = RouteTracker(net)
    boundary = net.length('kueste_1')
    tracker.turn(boundary)
    assert tracker.position(boundary + 1)[0] == 'kueste_1~r'
    stadium = RouteTracker(net, 'stadion')
    stadium.turn(100)
    assert stadium.position(401)[0] == 'stadion_runde~r'


def test_reverse_option_names_use_destination():
    net = Network(get_course('klaus_island')['network'])
    tracker = RouteTracker(net)
    junction = tracker.next_junction(150)
    reverse = next(o for o in junction['options'] if o['edge_id'] == 'stadion_zurueck~r')
    assert reverse['name'] == 'Richtung ' + net.nodes['n_stadion']['name']
    assert net.option_name('stadion_runde~r').endswith('(Gegenrichtung)')


def test_turn_exact_node_returns_effective_edge():
    net = Network(get_course('klaus_island')['network'])
    tracker = RouteTracker(net)
    distance = net.length('kueste_1')
    result = tracker.turn(distance)
    assert (result['edge_id'], result['edge_offset_m']) == tracker.position(distance)


def test_exact_node_turn_http(client, monkeypatch):
    from myrun_training.engine import EngineState
    from test_scene3d import load_with
    assert load_with(client, {'kind': 'island_fixed'}).status_code == 200
    eng = client.app_state.engine
    monkeypatch.setattr(eng, '_state', EngineState.running)
    eng._distance = eng._route.net.length('kueste_1')
    response = client.post('/api/training/turn_around')
    assert response.status_code == 200
    result = response.json()['turn']
    assert (result['edge_id'], result['edge_offset_m']) == eng._route.position(eng._distance)
    eng._state = EngineState.idle


from test_web import client  # noqa: E402,F401
