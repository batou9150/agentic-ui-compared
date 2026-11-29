"""A2UI inside MCP Apps (MCP_APPS_UI=a2ui): one view, A2UI messages in results."""

import json
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from a2ui_agent.catalog import WEATHER_CATALOG_ID, validate
from a2ui_agent.surfaces import ATTRIBUTION_TEXT
from mcp import Client
from mcp.server.apps import APP_MIME_TYPE
from mcp_apps_server.a2ui_server import (
    A2UI_MIME_TYPE,
    A2UI_VIEW,
    VIEW_FILE,
    build_a2ui_server,
)
from weather_core import FixtureTransport, OpenMeteoClient, WeatherService

from .conftest import FROZEN_NOW

Connect = Any  # the fixture's factory


@pytest.fixture
def connect(tmp_path: Path) -> Any:
    (tmp_path / VIEW_FILE).write_text("<!doctype html><title>a2ui</title>")

    @asynccontextmanager
    async def _connect() -> AsyncIterator[Client]:
        service = WeatherService(
            OpenMeteoClient(transport=FixtureTransport()), clock=lambda: FROZEN_NOW
        )
        async with Client(build_a2ui_server(service, tmp_path)) as c:
            yield c

    def factory() -> AbstractAsyncContextManager[Client]:
        return _connect()

    return factory


def a2ui(result: Any) -> list[dict[str, Any]]:
    assert not result.is_error, result.content
    resources = [c for c in result.content if c.type == "resource"]
    assert len(resources) == 1
    assert resources[0].resource.mime_type == A2UI_MIME_TYPE
    messages: list[dict[str, Any]] = json.loads(resources[0].resource.text)
    validate(messages)  # what the view's renderer would accept
    return messages


async def test_one_view_for_every_ui_tool(connect: Connect) -> None:
    async with connect() as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == {
            "get_weather",
            "get_forecast",
            "get_world_clock",
            "ui_action",
            "compose_ui",
            "get_hourly",
        }
        for name in ("get_weather", "get_forecast", "get_world_clock", "compose_ui"):
            meta = (tools[name].meta or {})["ui"]
            assert meta["resourceUri"] == A2UI_VIEW
            assert "visibility" not in meta  # model and app
        assert tools["ui_action"].meta["ui"]["visibility"] == ["app"]
        read = await client.read_resource(A2UI_VIEW)
        assert read.contents[0].mime_type == APP_MIME_TYPE


async def test_compose_ui_carries_the_catalog_schema(connect: Connect) -> None:
    async with connect() as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        description = tools["compose_ui"].description or ""
        assert WEATHER_CATALOG_ID in description
        assert "Chart" in description and "Clock" in description
        assert len(description) > 20_000  # paid on every LLM call of the host


async def test_weather_returns_text_and_a_designed_surface(connect: Connect) -> None:
    async with connect() as client:
        result = await client.call_tool("get_weather", {"city": "Paris"})
        assert result.content[0].text.startswith("Paris")
        (message,) = a2ui(result)
        body = message["createSurface"]
        assert body["catalogId"] == WEATHER_CATALOG_ID
        assert body["dataModel"]["place"].startswith("Paris")


async def test_show_ui_false_returns_data_only(connect: Connect) -> None:
    async with connect() as client:
        result = await client.call_tool(
            "get_forecast", {"city": "Paris", "days": 3, "show_ui": False}
        )
        assert not result.is_error
        assert [c.type for c in result.content] == ["text"]
        assert '"temperature_max"' in result.content[0].text


async def test_picker_click_redraws_the_same_surface(connect: Connect) -> None:
    async with connect() as client:
        picker = a2ui(await client.call_tool("get_weather", {"city": "Springfield"}))
        sid = picker[0]["createSurface"]["surfaceId"]
        assert sid.startswith("picker-")
        result = await client.call_tool(
            "ui_action",
            {
                "surface_id": sid,
                "name": "pick_place",
                "context": {"placeId": 4409896, "then": "weather", "units": "metric"},
            },
        )
        assert result.content[0].text.startswith("The user picked Springfield")
        messages = a2ui(result)
        assert {next(k for k in m if k != "version") for m in messages} == {
            "updateComponents",
            "updateDataModel",
        }
        assert {m[k]["surfaceId"] for m in messages for k in m if k != "version"} == {
            sid
        }


async def test_forecast_control_updates_data_only(connect: Connect) -> None:
    async with connect() as client:
        created = a2ui(await client.call_tool("get_forecast", {"city": "Lyon"}))
        sid = created[0]["createSurface"]["surfaceId"]
        result = await client.call_tool(
            "ui_action",
            {
                "surface_id": sid,
                "name": "set_forecast",
                "context": {"placeId": 2996944, "days": 16, "units": "imperial"},
            },
        )
        (message,) = a2ui(result)
        assert message["updateDataModel"]["value"]["days"] == 16
        assert message["updateDataModel"]["value"]["units"] == "imperial"


async def test_compose_ui_validates_the_layout(connect: Connect) -> None:
    layout = [
        {
            "version": "1.0",
            "createSurface": {
                "surfaceId": "composed-1",
                "catalogId": WEATHER_CATALOG_ID,
                "components": [
                    {"id": "root", "component": "Column", "children": ["t", "a"]},
                    {"id": "t", "component": "Text", "text": "## Paris vs Tokyo"},
                    {
                        "id": "a",
                        "component": "Text",
                        "text": ATTRIBUTION_TEXT,
                        "variant": "caption",
                    },
                ],
            },
        }
    ]
    async with connect() as client:
        ok = await client.call_tool("compose_ui", {"a2ui_json": json.dumps(layout)})
        assert a2ui(ok) == layout
        layout[0]["createSurface"]["components"][1]["component"] = "Hologram"
        bad = await client.call_tool("compose_ui", {"a2ui_json": json.dumps(layout)})
        assert bad.is_error
        assert "Invalid layout" in bad.content[0].text
        garbage = await client.call_tool("compose_ui", {"a2ui_json": "not json"})
        assert garbage.is_error
