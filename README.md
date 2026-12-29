# transit-route-mcp

An [MCP](https://modelcontextprotocol.io) server that gives Claude (or any MCP client) a real public-transport route planner. Ask *"what's the cheapest way from the Hospital to La Laguna?"* and the model calls a proper graph search instead of guessing.

It extends my undergraduate thesis on route optimization with graph algorithms (Honors, UNIMET 2025) into a tool an LLM can use.

## What it does

| Tool | Description |
|---|---|
| `find_route` | Best trip between two stops, optimizing for `time`, `cost` or `transfers` |
| `compare_routes` | Fastest, cheapest and fewest-transfer options side by side |
| `list_stops` | All stops (or the stops on one line) with the lines serving each |
| `network_summary` | Lines, modes, fares and headways |

Stops can be given by id (`CEN`), by name (`Plaza Central`) or by a unique partial name (`central`). Typos come back with suggestions (`Aeropurto` → *Did you mean: Aeropuerto?*), so the model can correct itself.

## How the routing works

A plain shortest path on a stop graph can't price a trip correctly: the fare is paid **per boarding**, waiting depends on **which line** you board, and changing lines costs extra time. So the search runs Dijkstra on an expanded state space `(stop, line currently riding)`:

- **Boarding a line** adds its fare plus the expected wait (half the headway).
- **Changing lines** also adds a configurable transfer penalty (default 5 min).
- **Staying on the same line** adds only the ride time.

Each objective is a lexicographic cost vector, so ties are broken sensibly:

| Objective | Ordering |
|---|---|
| `time` | minutes → fare → boardings |
| `cost` | fare → minutes → boardings |
| `transfers` | boardings → minutes → fare |

Example on the bundled sample network (a fictional city):

```
time       31.0 min  $0.70  B10 (Hospital General → Ciudad Universitaria) → T5 (→ La Laguna)
cost       42.0 min  $0.60  B10 (Hospital General → Parque Tecnológico) → B35 (→ La Laguna)
```

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                     # 23 tests: algorithm unit tests + end-to-end MCP tool calls
transit-route-mcp             # runs over stdio
```

### Use it from Claude Code

```bash
claude mcp add transit -- /absolute/path/to/.venv/bin/transit-route-mcp
```

### Use it from Claude Desktop

```json
{
  "mcpServers": {
    "transit": { "command": "/absolute/path/to/.venv/bin/transit-route-mcp" }
  }
}
```

### Docker

```bash
docker build -t transit-route-mcp .
docker run -i --rm transit-route-mcp                                      # stdio
docker run --rm -p 8000:8000 -e MCP_TRANSPORT=streamable-http transit-route-mcp   # HTTP
```

## Bring your own network

Point `TRANSIT_DATA_DIR` at a folder with three CSV files:

- `stops.csv`: `stop_id,name`
- `lines.csv`: `line_id,name,mode,fare,headway_min`
- `segments.csv`: `line_id,from_stop,to_stop,minutes` (segments are bidirectional)

The loader checks references and rejects segments with unknown stops or lines and non-positive times.

## Project layout

```
src/transit_route_mcp/
  network.py   # data model, loader, state-space Dijkstra (no MCP dependency)
  server.py    # thin MCP layer: tools + JSON shaping
tests/
  test_network.py   # objectives, transfer penalty, legs, lookup, validation
  test_server.py    # tools called through the MCP server
agent-skill/        # the same engine packaged as a SKILL.md agent skill
```

The routing core has no MCP dependency, so it can be tested and reused on its own.

## Use it as an agent skill

The routing engine is also packaged as an agent skill in [`agent-skill/`](agent-skill/), for agents that read `SKILL.md` instead of connecting to an MCP server. `scripts/plan_route.py` bundles the same state-space Dijkstra from `network.py` behind a small CLI (Python 3.10+, standard library only, no network).

- `validate` checks the three CSV files; `route FROM TO --objective time|cost|transfers|all` plans trips; `stops` and `summary` describe the network.
- The `SKILL.md` explains the CSV format so the agent can build the files from a plain description of a network.
- The fictional sample city from [`data/`](data/) is included.

To install it, copy the folder into your agent's skills directory, for example `~/.claude/skills/transit-route-planner/` for Claude Code. It is also listed on [Agensi](https://www.agensi.io/creators/christian-cusato).

## Roadmap

- GTFS import (`stops.txt`, `routes.txt`, `stop_times.txt`)
- Timetable-aware search (departure time instead of average waits)
- Pareto front: return every non-dominated time/cost trade-off, not just three optima

## License

MIT
