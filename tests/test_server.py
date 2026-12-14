"""End-to-end: drive the MCP server through a real in-memory client session."""

import json

import pytest

from transit_route_mcp.server import build_server

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def call(tool: str, args: dict):
    server = build_server()
    result = await server.call_tool(tool, args)
    # call_tool may return content blocks, (content, structured) or a dict
    if isinstance(result, tuple):
        result = result[1] if result[1] is not None else result[0]
    if isinstance(result, dict):
        return result.get("result", result)
    if isinstance(result, list) and result and hasattr(result[0], "text"):
        return json.loads(result[0].text)
    if hasattr(result, "structured_content") and result.structured_content is not None:
        sc = result.structured_content
        return sc.get("result", sc)
    if hasattr(result, "content"):
        return json.loads(result.content[0].text)
    return result


async def test_tools_registered():
    tools = await build_server().list_tools()
    names = {t.name for t in tools}
    assert {"list_stops", "find_route", "compare_routes", "network_summary"} <= names


async def test_find_route_tool():
    out = await call("find_route", {"origin": "Terminal de Oriente", "destination": "Aeropuerto"})
    assert out["found"] is True
    assert out["legs"][0]["board_at"] == "Terminal de Oriente"
    assert out["legs"][-1]["alight_at"] == "Aeropuerto"


async def test_find_route_unknown_stop_is_friendly():
    out = await call("find_route", {"origin": "Aeropurto", "destination": "CEN"})
    assert out["found"] is False
    assert "Aeropuerto" in out["suggestions"]


async def test_compare_routes_tool():
    out = await call("compare_routes", {"origin": "HOS", "destination": "LAG"})
    assert set(out) == {"time", "cost", "transfers"}
