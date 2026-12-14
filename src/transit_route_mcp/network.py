"""Transit network model and multi-criteria route search.

The search runs Dijkstra over an expanded state space ``(stop, line)`` so that
boarding costs (fare + expected wait) and transfer penalties are modelled
exactly, instead of being approximated on a plain stop graph.
"""

from __future__ import annotations

import csv
import difflib
import heapq
import itertools
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Objective = Literal["time", "cost", "transfers"]
OBJECTIVES: tuple[Objective, ...] = ("time", "cost", "transfers")


class StopNotFoundError(ValueError):
    """Raised when a stop id or name cannot be resolved."""

    def __init__(self, query: str, suggestions: list[str]):
        self.query = query
        self.suggestions = suggestions
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        super().__init__(f"Unknown stop '{query}'.{hint}")


@dataclass(frozen=True)
class Line:
    id: str
    name: str
    mode: str
    fare: float
    headway_min: float

    @property
    def expected_wait_min(self) -> float:
        # With random arrivals, the expected wait is half the headway.
        return self.headway_min / 2


@dataclass(frozen=True)
class Segment:
    line_id: str
    origin: str
    dest: str
    minutes: float


@dataclass
class Leg:
    line_id: str
    line_name: str
    stops: list[str]
    ride_minutes: float
    wait_minutes: float
    fare: float

    @property
    def board(self) -> str:
        return self.stops[0]

    @property
    def alight(self) -> str:
        return self.stops[-1]


@dataclass
class Route:
    origin: str
    destination: str
    objective: Objective
    legs: list[Leg] = field(default_factory=list)
    transfer_penalty_min: float = 0.0

    @property
    def transfers(self) -> int:
        return max(len(self.legs) - 1, 0)

    @property
    def total_fare(self) -> float:
        return round(sum(leg.fare for leg in self.legs), 2)

    @property
    def total_minutes(self) -> float:
        ride_and_wait = sum(leg.ride_minutes + leg.wait_minutes for leg in self.legs)
        return round(ride_and_wait + self.transfers * self.transfer_penalty_min, 1)


class TransitNetwork:
    def __init__(
        self,
        stops: dict[str, str],
        lines: dict[str, Line],
        segments: list[Segment],
        bidirectional: bool = True,
    ):
        self.stops = stops
        self.lines = lines
        self._adj: dict[str, list[Segment]] = defaultdict(list)
        for seg in segments:
            self._validate_segment(seg)
            self._adj[seg.origin].append(seg)
            if bidirectional:
                self._adj[seg.dest].append(Segment(seg.line_id, seg.dest, seg.origin, seg.minutes))

    # ------------------------------------------------------------------ loading
    @classmethod
    def from_csv_dir(cls, directory: str | Path) -> "TransitNetwork":
        d = Path(directory)
        stops = {row["stop_id"]: row["name"] for row in _read_csv(d / "stops.csv")}
        lines = {
            row["line_id"]: Line(
                id=row["line_id"],
                name=row["name"],
                mode=row["mode"],
                fare=float(row["fare"]),
                headway_min=float(row["headway_min"]),
            )
            for row in _read_csv(d / "lines.csv")
        }
        segments = [
            Segment(row["line_id"], row["from_stop"], row["to_stop"], float(row["minutes"]))
            for row in _read_csv(d / "segments.csv")
        ]
        return cls(stops, lines, segments)

    def _validate_segment(self, seg: Segment) -> None:
        if seg.line_id not in self.lines:
            raise ValueError(f"Segment references unknown line '{seg.line_id}'")
        for stop in (seg.origin, seg.dest):
            if stop not in self.stops:
                raise ValueError(f"Segment references unknown stop '{stop}'")
        if seg.minutes <= 0:
            raise ValueError(f"Segment {seg.origin}->{seg.dest} must have positive minutes")

    # ------------------------------------------------------------------ lookup
    def resolve_stop(self, query: str) -> str:
        """Accept a stop id or a (case-insensitive, partial) stop name."""
        q = query.strip()
        if q.upper() in self.stops:
            return q.upper()
        by_name = {name.lower(): sid for sid, name in self.stops.items()}
        if q.lower() in by_name:
            return by_name[q.lower()]
        partial = [sid for name, sid in by_name.items() if q.lower() in name]
        if len(partial) == 1:
            return partial[0]
        candidates = list(self.stops.values())
        suggestions = difflib.get_close_matches(q, candidates, n=3, cutoff=0.4)
        if not suggestions and partial:
            suggestions = [self.stops[sid] for sid in partial]
        raise StopNotFoundError(query, suggestions)

    def lines_at(self, stop_id: str) -> list[str]:
        return sorted({seg.line_id for seg in self._adj.get(stop_id, [])})

    def stops_on_line(self, line_id: str) -> list[str]:
        seen = {seg.origin for segs in self._adj.values() for seg in segs if seg.line_id == line_id}
        return sorted(seen)

    # ------------------------------------------------------------------ search
    def find_route(
        self,
        origin: str,
        destination: str,
        objective: Objective = "time",
        transfer_penalty_min: float = 5.0,
    ) -> Route | None:
        """Best route under ``objective``; ties broken by the other criteria.

        Cost vector per objective (lexicographic):
          time      -> (minutes, fare, boardings)
          cost      -> (fare, minutes, boardings)
          transfers -> (boardings, minutes, fare)
        """
        if objective not in OBJECTIVES:
            raise ValueError(f"objective must be one of {OBJECTIVES}")
        src, dst = self.resolve_stop(origin), self.resolve_stop(destination)
        if src == dst:
            return Route(src, dst, objective, [], transfer_penalty_min)

        def key(minutes: float, fare: float, boardings: int) -> tuple:
            if objective == "time":
                return (round(minutes, 6), round(fare, 6), boardings)
            if objective == "cost":
                return (round(fare, 6), round(minutes, 6), boardings)
            return (boardings, round(minutes, 6), round(fare, 6))

        State = tuple[str, str | None]  # (stop, line currently riding)
        start: State = (src, None)
        best: dict[State, tuple] = {start: key(0, 0, 0)}
        prev: dict[State, tuple[State, Segment]] = {}
        counter = itertools.count()  # tie-breaker so heap never compares states
        heap = [(best[start], next(counter), start, 0.0, 0.0, 0)]

        goal: State | None = None
        while heap:
            k, _, state, minutes, fare, boardings = heapq.heappop(heap)
            if k > best.get(state, k):
                continue
            stop, riding = state
            if stop == dst:
                goal = state
                break
            for seg in self._adj.get(stop, []):
                line = self.lines[seg.line_id]
                n_min, n_fare, n_board = minutes + seg.minutes, fare, boardings
                if seg.line_id != riding:
                    n_min += line.expected_wait_min
                    n_fare += line.fare
                    n_board += 1
                    if riding is not None:
                        n_min += transfer_penalty_min
                nxt: State = (seg.dest, seg.line_id)
                nk = key(n_min, n_fare, n_board)
                if nk < best.get(nxt, (float("inf"),)):
                    best[nxt] = nk
                    prev[nxt] = (state, seg)
                    heapq.heappush(heap, (nk, next(counter), nxt, n_min, n_fare, n_board))

        if goal is None:
            return None
        segments: list[Segment] = []
        cur = goal
        while cur in prev:
            cur, seg = prev[cur]
            segments.append(seg)
        segments.reverse()
        return Route(src, dst, objective, self._group_legs(segments), transfer_penalty_min)

    def compare_routes(
        self, origin: str, destination: str, transfer_penalty_min: float = 5.0
    ) -> dict[Objective, Route | None]:
        return {
            obj: self.find_route(origin, destination, obj, transfer_penalty_min)
            for obj in OBJECTIVES
        }

    def _group_legs(self, segments: list[Segment]) -> list[Leg]:
        legs: list[Leg] = []
        for seg in segments:
            line = self.lines[seg.line_id]
            if legs and legs[-1].line_id == seg.line_id:
                legs[-1].stops.append(seg.dest)
                legs[-1].ride_minutes += seg.minutes
            else:
                legs.append(
                    Leg(
                        line_id=line.id,
                        line_name=line.name,
                        stops=[seg.origin, seg.dest],
                        ride_minutes=seg.minutes,
                        wait_minutes=line.expected_wait_min,
                        fare=line.fare,
                    )
                )
        return legs


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))
