"""MCP server exposing the transit route planner as tools for LLM clients."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .network import OBJECTIVES, Objective, Route, StopNotFoundError, TransitNetwork

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def load_network() -> TransitNetwork:
    data_dir = os.environ.get("TRANSIT_DATA_DIR", str(DEFAULT_DATA_DIR))
    return TransitNetwork.from_csv_dir(data_dir)


def route_to_dict(net: TransitNetwork, route: Route | None) -> dict[str, Any]:
    if route is None:
        return {"found": False, "message": "No route connects these stops."}
    return {
        "found": True,
        "objective": route.objective,
        "origin": net.stops[route.origin],
        "destination": net.stops[route.destination],
        "total_minutes": route.total_minutes,
        "total_fare": route.total_fare,
        "transfers": route.transfers,
        "legs": [
            {
                "line": leg.line_id,
                "line_name": leg.line_name,
                "board_at": net.stops[leg.board],
                "alight_at": net.stops[leg.alight],
                "stops": [net.stops[s] for s in leg.stops],
                "ride_minutes": leg.ride_minutes,
                "expected_wait_minutes": leg.wait_minutes,
                "fare": leg.fare,
            }
            for leg in route.legs
        ],
    }


def build_server(net: TransitNetwork | None = None) -> MCPServer:
    net = net or load_network()
    mcp = MCPServer(
        name="transit-route-planner",
        instructions=(
            "Plan public-transport trips. Use list_stops to discover stop names, "
            "then find_route or compare_routes. Stops accept ids or names."
        ),
    )

    @mcp.tool()
    def list_stops(line: str | None = None) -> list[dict[str, Any]]:
        """List stops (optionally only those served by one line) with the lines at each stop."""
        ids = net.stops_on_line(line.upper()) if line else sorted(net.stops)
        return [{"id": s, "name": net.stops[s], "lines": net.lines_at(s)} for s in ids]

    @mcp.tool()
    def find_route(
        origin: str,
        destination: str,
        optimize: Objective = "time",
        transfer_penalty_min: float = 5.0,
    ) -> dict[str, Any]:
        """Best trip between two stops. optimize: 'time', 'cost' or 'transfers'."""
        try:
            return route_to_dict(
                net, net.find_route(origin, destination, optimize, transfer_penalty_min)
            )
        except StopNotFoundError as exc:
            return {"found": False, "message": str(exc), "suggestions": exc.suggestions}

    @mcp.tool()
    def compare_routes(
        origin: str, destination: str, transfer_penalty_min: float = 5.0
    ) -> dict[str, Any]:
        """Fastest, cheapest and fewest-transfer options side by side."""
        try:
            routes = net.compare_routes(origin, destination, transfer_penalty_min)
        except StopNotFoundError as exc:
            return {"found": False, "message": str(exc), "suggestions": exc.suggestions}
        return {obj: route_to_dict(net, routes[obj]) for obj in OBJECTIVES}

    @mcp.tool()
    def network_summary() -> dict[str, Any]:
        """Lines, modes, fares and headways of the loaded network."""
        return {
            "stops": len(net.stops),
            "lines": [
                {
                    "id": ln.id,
                    "name": ln.name,
                    "mode": ln.mode,
                    "fare": ln.fare,
                    "headway_min": ln.headway_min,
                    "stops": len(net.stops_on_line(ln.id)),
                }
                for ln in net.lines.values()
            ],
        }

    return mcp


def main() -> None:
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    build_server().run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
