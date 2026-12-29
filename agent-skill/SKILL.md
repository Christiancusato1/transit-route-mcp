---
name: transit-route-planner
description: Plans public-transport trips on a bus, metro or cable-car network described in three small CSV files. It finds the fastest, cheapest or fewest-transfer route with a real graph search that charges fares per boarding, waits by line headway and a penalty per line change. It also helps build the CSVs from a description of the network. Use when the user wants routes between stops, compares trip options, models a transit or shuttle network, or plans logistics on fixed lines.
---

# Transit route planner

Answer "how do I get from A to B?" on a fixed-line network with an exact search instead of a guess. The search runs Dijkstra over the state `(stop, line currently riding)`, so it prices trips the way riders pay for them:

- **Boarding a line** adds its fare plus the expected wait (half the headway).
- **Changing lines** also adds a transfer penalty (default 5 minutes).
- **Staying on the same line** adds only the ride time.

Ties are broken sensibly: `time` sorts by minutes, then fare, then boardings; `cost` by fare, then minutes, then boardings; `transfers` by boardings, then minutes, then fare.

## 1. Get the network

The network is a folder with three CSV files (UTF-8, with headers):

| File | Columns |
|---|---|
| `stops.csv` | `stop_id,name` |
| `lines.csv` | `line_id,name,mode,fare,headway_min` |
| `segments.csv` | `line_id,from_stop,to_stop,minutes` (one row per hop between consecutive stops) |

Segments work in both directions unless you pass `--one-way`.

- If the user already has these files, use their folder.
- If they describe a network in words ("Bus 10 goes Terminal, Market, Hospital, 4 minutes each, every 10 minutes, fare 0.30"), write the three CSVs for them, show the files, and ask them to confirm before planning.
- To explore first, use the fictional sample city in `assets/sample-network/`. Say it is fictional.

Then check the files:

```bash
python3 scripts/plan_route.py --data <folder> validate
```

Fix anything it reports (unknown stops or lines, non-positive minutes) before planning.

## 2. Plan

Run from the skill folder (Python 3.10+, standard library only):

```bash
python3 scripts/plan_route.py --data <folder> route "<from>" "<to>"                    # fastest, cheapest and fewest transfers
python3 scripts/plan_route.py --data <folder> route "<from>" "<to>" --objective time   # one objective
python3 scripts/plan_route.py --data <folder> stops [--line B10]                       # stop names and their lines
python3 scripts/plan_route.py --data <folder> summary                                  # lines, modes, fares, headways
```

- Stops can be given by id (`CEN`), full name (`Plaza Central`) or a unique part of the name (`central`).
- An unknown stop returns suggestions (`Aeropurto` → `Aeropuerto`). Use the suggestion if it is clearly what the user meant, otherwise ask.
- `--transfer-penalty 8` changes the minutes added per line change (for example for long walks between platforms).

## 3. Answer

The script prints JSON. Turn it into a short answer:

1. Lead with the option that matches what the user asked for (fastest by default).
2. Give total minutes, total fare and number of transfers, then the legs: "Take B10 at Hospital General, ride 6 min to Ciudad Universitaria, change to T5 to La Laguna."
3. If the other objectives give a different route, add one line comparing them ("Cheapest: $0.60 but 11 minutes slower").
4. If no route is found, say the stops are not connected in this network and check the CSVs for a missing segment.

## Limits to state when relevant

- Times are averages: waits are half the headway, not a timetable. It does not know departure times, traffic or service changes.
- Results are only as good as the CSVs. Never invent stops, lines, fares or times the user did not give you; ask instead.
- Walking between nearby stops is not modelled unless it is added as a line (for example a `walk` line with fare 0 and headway 0.01).
