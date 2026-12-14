from pathlib import Path

import pytest

from transit_route_mcp.network import Line, Segment, StopNotFoundError, TransitNetwork

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def net() -> TransitNetwork:
    return TransitNetwork.from_csv_dir(DATA)


@pytest.fixture
def tiny() -> TransitNetwork:
    """A -> C either via a fast expensive express, or a slow cheap local with a transfer."""
    stops = {"A": "Alpha", "B": "Bravo", "C": "Charlie"}
    lines = {
        "X": Line("X", "Express", "bus", fare=2.0, headway_min=2),
        "L1": Line("L1", "Local 1", "bus", fare=0.5, headway_min=2),
        "L2": Line("L2", "Local 2", "bus", fare=0.5, headway_min=2),
    }
    segs = [
        Segment("X", "A", "C", 10),
        Segment("L1", "A", "B", 8),
        Segment("L2", "B", "C", 8),
    ]
    return TransitNetwork(stops, lines, segs)


# ---------------------------------------------------------------- objectives
def test_time_prefers_express(tiny):
    r = tiny.find_route("A", "C", "time")
    assert [leg.line_id for leg in r.legs] == ["X"]
    assert r.total_minutes == 11  # 10 ride + 1 expected wait
    assert r.total_fare == 2.0


def test_cost_prefers_locals(tiny):
    r = tiny.find_route("A", "C", "cost")
    assert [leg.line_id for leg in r.legs] == ["L1", "L2"]
    assert r.total_fare == 1.0
    assert r.transfers == 1
    # 8 + 8 ride, 1 + 1 wait, 5 transfer penalty
    assert r.total_minutes == 23


def test_transfers_objective(tiny):
    assert tiny.find_route("A", "C", "transfers").transfers == 0


def test_transfer_penalty_changes_choice():
    stops = {"A": "A", "B": "B", "C": "C"}
    lines = {
        "S": Line("S", "Slow direct", "bus", 1, 0),
        "F1": Line("F1", "Fast 1", "bus", 1, 0),
        "F2": Line("F2", "Fast 2", "bus", 1, 0),
    }
    segs = [Segment("S", "A", "C", 20), Segment("F1", "A", "B", 5), Segment("F2", "B", "C", 5)]
    net = TransitNetwork(stops, lines, segs)
    assert net.find_route("A", "C", "time", transfer_penalty_min=0).transfers == 1
    assert net.find_route("A", "C", "time", transfer_penalty_min=15).transfers == 0


# ---------------------------------------------------------------- legs
def test_staying_on_line_is_one_leg(net):
    r = net.find_route("TER", "IND", "time")
    assert len(r.legs) == 1
    assert r.legs[0].line_id == "M1"
    assert r.legs[0].stops == ["TER", "PAR", "CEN", "MER", "EST", "IND"]
    assert r.legs[0].fare == 0.5  # fare charged once per boarding


def test_routes_are_bidirectional(net):
    there = net.find_route("CEN", "AER")
    back = net.find_route("AER", "CEN")
    assert there.total_minutes == back.total_minutes


def test_same_stop_is_empty_route(net):
    r = net.find_route("CEN", "Plaza Central")
    assert r.legs == [] and r.total_minutes == 0 and r.total_fare == 0


def test_unreachable_returns_none():
    stops = {"A": "A", "B": "B", "Z": "Z"}
    lines = {"L": Line("L", "L", "bus", 1, 2)}
    net = TransitNetwork(stops, lines, [Segment("L", "A", "B", 3)])
    assert net.find_route("A", "Z") is None


def test_compare_routes_keys(net):
    out = net.compare_routes("Hospital", "La Laguna")
    assert set(out) == {"time", "cost", "transfers"}
    assert out["cost"].total_fare <= out["time"].total_fare
    assert out["time"].total_minutes <= out["cost"].total_minutes


# ---------------------------------------------------------------- stop lookup
@pytest.mark.parametrize("query", ["cen", "CEN", "plaza central", "Plaza Central", "central"])
def test_resolve_stop_variants(net, query):
    assert net.resolve_stop(query) == "CEN"


def test_unknown_stop_suggests(net):
    with pytest.raises(StopNotFoundError) as exc:
        net.resolve_stop("Aeropurto")
    assert "Aeropuerto" in exc.value.suggestions


# ---------------------------------------------------------------- validation
def test_rejects_unknown_line():
    with pytest.raises(ValueError, match="unknown line"):
        TransitNetwork({"A": "A", "B": "B"}, {}, [Segment("Q", "A", "B", 1)])


def test_rejects_non_positive_minutes():
    lines = {"L": Line("L", "L", "bus", 1, 1)}
    with pytest.raises(ValueError, match="positive"):
        TransitNetwork({"A": "A", "B": "B"}, lines, [Segment("L", "A", "B", 0)])


def test_invalid_objective(net):
    with pytest.raises(ValueError):
        net.find_route("CEN", "UNI", "fastest")  # type: ignore[arg-type]


def test_unique_partial_name_resolves(net):
    assert net.resolve_stop("Aeropuert") == "AER"
