"""A2UI inside MCP Apps: the same weather tools, rendered by one A2UI view.

The pattern documented at https://a2ui.org/guides/a2ui-in-mcp-apps/: the
server ships the A2UI renderer and the weather catalog as a single `ui://`
resource, and tools return A2UI messages instead of view-specific data.

- `get_weather`, `get_forecast`, `get_world_clock` (model and app): the core
  text summary for the model, plus the designed A2UI surface of the A2UI side
  (a2ui_agent.surfaces) as an embedded `application/a2ui+json` resource.
- `ui_action` (app only): a click in a surface (pick a place, change the
  forecast). Same handling as the A2UI agent's actions, no model involved.
- `compose_ui` (model and app): a layout the host's model writes itself for a
  request no designed surface covers (S5). Its description carries the
  catalog schema, which is what lets a model write valid A2UI; the layout is
  validated here, before it reaches the view.

Run it with MCP_APPS_UI=a2ui. Reuses the A2UI agent's surfaces and catalog
(no ADK import), so both sides render the same A2UI.
"""

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from itertools import count
from pathlib import Path
from typing import Any

from a2ui.inference_formats.direct_json.schema_prompt import schema_to_prompt
from a2ui_agent import surfaces
from a2ui_agent.catalog import (
    MESSAGE_VERSION,
    WEATHER_CATALOG_ID,
    catalog_config,
    validate,
)
from mcp.server.apps import Apps
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import (
    CallToolResult,
    EmbeddedResource,
    TextContent,
    TextResourceContents,
)
from weather_core import (
    MAX_FORECAST_DAYS,
    CityWeather,
    Forecast,
    Resolution,
    Units,
    WeatherError,
    WeatherService,
    create_service,
)

A2UI_VIEW = "ui://weather/a2ui.html"
A2UI_MIME_TYPE = "application/a2ui+json"
VIEW_FILE = "mcp-app.html"
DEFAULT_VIEW_DIR = (
    Path(__file__).resolve().parents[4] / "a2ui" / "client" / "dist-mcp-app"
)

# What the model may use when it composes (same list as the A2UI agent).
COMPOSE_COMPONENTS = ["Text", "Row", "Column", "Card", "Divider", "Chart", "Clock"]
COMPOSE_MESSAGES = [
    "CreateSurfaceMessage",
    "UpdateComponentsMessage",
    "UpdateDataModelMessage",
]

INSTRUCTIONS = (
    "Weather, forecast and local time for cities, from Open-Meteo, shown as "
    "A2UI surfaces. When a city name is ambiguous the surface lets the user "
    "pick one. For a layout no tool shows (several cities on one chart, a "
    "comparison), get the data with show_ui=false and call compose_ui."
)

COMPOSE_HEAD = f"""Show a layout you composed, for a request no other tool's UI covers
(for example several cities on ONE chart, or a side-by-side comparison).
First call the weather tools with show_ui=false to get the numbers, then pass
a JSON array of A2UI messages: ONE createSurface (version "{MESSAGE_VERSION}",
catalogId "{WEATHER_CATALOG_ID}", a new unique surfaceId) carrying the
components and, if they bind to it, the dataModel. Use the Chart component
for series over days. Write headings as Markdown in a Text ("## Title").
End the layout with a caption Text "{surfaces.ATTRIBUTION_TEXT}".
If the tool returns an error, fix the layout and call it again.
"""


@cache
def compose_description() -> str:
    """The tool description: the rules, then the pruned catalog schema."""
    pruned = catalog_config(COMPOSE_COMPONENTS).transformed_catalog
    return f"{COMPOSE_HEAD}\n{schema_to_prompt([pruned], allowed_messages=COMPOSE_MESSAGES)}"


def a2ui_content(messages: list[surfaces.Message]) -> EmbeddedResource:
    surface = next(
        (
            body["surfaceId"]
            for m in messages
            for k, body in m.items()
            if k != "version" and isinstance(body, dict) and "surfaceId" in body
        ),
        "surface",
    )
    return EmbeddedResource(
        type="resource",
        resource=TextResourceContents(
            uri=f"a2ui://surface/{surface}",
            mime_type=A2UI_MIME_TYPE,
            text=json.dumps(messages, ensure_ascii=False, separators=(",", ":")),
        ),
    )


def result(text: str, messages: list[surfaces.Message] | None) -> CallToolResult:
    content: list[Any] = [TextContent(type="text", text=text)]
    if messages:
        content.append(a2ui_content(messages))
    return CallToolResult(content=content)


def data_result(model: Any, text: str) -> CallToolResult:
    """show_ui=false: the numbers for the model, as JSON, and no surface."""
    data = (
        [m.model_dump(mode="json") for m in model]
        if isinstance(model, list)
        else model.model_dump(mode="json")
    )
    return CallToolResult(
        content=[TextContent(type="text", text=f"{text}\n\n{json.dumps(data)}")]
    )


def load_view(view_dir: Path) -> str:
    path = view_dir / VIEW_FILE
    if not path.exists():
        raise FileNotFoundError(
            f"A2UI view not built ({path} is missing). "
            "Run `make mcp-apps-a2ui-view` first."
        )
    return path.read_text()


def build_a2ui_server(
    service: WeatherService | None = None, view_dir: Path | None = None
) -> MCPServer:
    view_dir = view_dir or Path(
        os.environ.get("MCP_APPS_A2UI_VIEW_DIR", DEFAULT_VIEW_DIR)
    )
    html = load_view(view_dir)
    svc = service or create_service()
    # Surface ids only need to be unique within the view; the view is one
    # iframe per tool call, so a server-wide counter is enough.
    ids = count(1)

    def sid(kind: str) -> str:
        return f"{kind}-{next(ids)}"

    @asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        yield
        await svc.client.aclose()

    apps = Apps()
    # Self-contained (inline JS and CSS, no network): the strictest CSP applies.
    apps.add_html_resource(A2UI_VIEW, html, name=VIEW_FILE, prefers_border=True)

    def picker(r: Resolution, then: str, units: Units, days: int = 7) -> list[Any]:
        return surfaces.picker_surface(
            sid("picker"), r, then=then, units=units, days=days
        )

    @apps.tool(
        resource_uri=A2UI_VIEW,
        title="Current weather",
        description=(
            "Current weather and local time for a city. Pass `city` (a name) or "
            "`place_id` (from a previous ambiguous result). Shows a weather card, "
            "or a picker when the name matches several places. Set show_ui=false "
            "only to get the data for compose_ui."
        ),
    )
    async def get_weather(
        city: str | None = None,
        place_id: int | None = None,
        units: Units = Units.METRIC,
        show_ui: bool = True,
    ) -> CallToolResult:
        try:
            w = await svc.city_weather(city, place_id, units)
        except WeatherError as exc:
            raise ToolError(str(exc)) from exc
        if not show_ui:
            return data_result(w, w.summary)
        if isinstance(w, Resolution):
            return result(w.summary, picker(w, "weather", units))
        return result(w.summary, surfaces.weather_surface(sid("weather"), w))

    @apps.tool(
        resource_uri=A2UI_VIEW,
        title="Daily forecast",
        description=(
            f"Daily forecast for one city, 1 to {MAX_FORECAST_DAYS} days (default 7): "
            "min/max temperature chart and precipitation bars, with day and unit "
            "controls. Set show_ui=false only to get the data for compose_ui."
        ),
    )
    async def get_forecast(
        city: str | None = None,
        place_id: int | None = None,
        days: int = 7,
        units: Units = Units.METRIC,
        show_ui: bool = True,
    ) -> CallToolResult:
        try:
            f = await svc.forecast(city, place_id, days, units)
        except WeatherError as exc:
            raise ToolError(str(exc)) from exc
        if not show_ui:
            return data_result(f, f.summary)
        if isinstance(f, Resolution):
            return result(f.summary, picker(f, "forecast", units, days))
        return result(f.summary, surfaces.forecast_surface(sid("forecast"), f))

    @apps.tool(
        resource_uri=A2UI_VIEW,
        title="World clock",
        description=(
            "Local time and current weather for several cities at once (up to 8), "
            "shown as a grid of cards with live clocks."
        ),
    )
    async def get_world_clock(
        cities: list[str] | None = None,
        place_ids: list[int] | None = None,
        units: Units = Units.METRIC,
        show_ui: bool = True,
    ) -> CallToolResult:
        try:
            items = await svc.many_city_weather(cities, place_ids, units)
        except WeatherError as exc:
            raise ToolError(str(exc)) from exc
        text = "\n".join(i.summary for i in items)
        if not show_ui:
            return data_result(items, text)
        return result(text, surfaces.world_clock_surface(sid("clock"), list(items)))

    @apps.tool(
        resource_uri=A2UI_VIEW,
        visibility=["app"],
        title="Surface action",
        description=(
            "A click in a weather surface (pick_place, set_forecast). Called by "
            "the view only; returns the A2UI messages that redraw the surface."
        ),
    )
    async def ui_action(
        surface_id: str, name: str, context: dict[str, Any]
    ) -> CallToolResult:
        try:
            place_id = int(context["placeId"])
            units = Units(context.get("units", "metric"))
            days = int(context.get("days", 7))
        except (KeyError, TypeError, ValueError) as exc:
            raise ToolError(f"Bad action context: {exc}") from exc
        try:
            if name == "set_forecast" or context.get("then") == "forecast":
                res: CityWeather | Forecast | Resolution = await svc.forecast(
                    place_id=place_id, days=days, units=units
                )
            elif name == "pick_place":
                res = await svc.city_weather(place_id=place_id, units=units)
            else:
                raise ToolError(f"Unknown action {name!r}.")
        except WeatherError as exc:
            raise ToolError(str(exc)) from exc
        if isinstance(res, Resolution):  # a place id is never ambiguous
            raise ToolError("Place id is ambiguous.")
        if isinstance(res, CityWeather):
            msgs = surfaces.weather_surface(surface_id, res, create=False)
            note = f"The user picked {res.place.label}. {res.summary}"
        elif surface_id.startswith("picker-"):  # the picker becomes the chart
            msgs = surfaces.forecast_surface(surface_id, res, create=False)
            note = f"The user picked {res.place.label}. {res.summary}"
        else:  # a forecast control: same layout, new data
            msgs = surfaces.forecast_update(surface_id, res)
            note = f"The user changed the forecast view. {res.summary}"
        return result(note, msgs)

    @apps.tool(
        resource_uri=A2UI_VIEW,
        title="Show a composed layout",
        description=compose_description(),
    )
    async def compose_ui(a2ui_json: str) -> CallToolResult:
        try:
            messages = json.loads(a2ui_json)
            if isinstance(messages, dict):
                messages = [messages]
            if not isinstance(messages, list) or not messages:
                raise ValueError("expected a non-empty JSON array of A2UI messages")
            validate(messages)
        except Exception as exc:  # malformed JSON or a layout the view rejects
            raise ToolError(f"Invalid layout: {exc}") from exc
        return result("The layout is shown to the user.", messages)

    server = MCPServer(
        "weather-mcp-apps-a2ui",
        title="Weather (A2UI in MCP Apps)",
        version="0.1.0",
        instructions=INSTRUCTIONS,
        extensions=[apps],
        lifespan=lifespan,
    )

    @server.tool(
        title="Hourly forecast",
        description="Hourly temperature and precipitation chance for the next 1 to 48 hours (text only, no view).",
    )
    async def get_hourly(
        city: str | None = None,
        place_id: int | None = None,
        hours: int = 24,
        units: Units = Units.METRIC,
    ) -> CallToolResult:
        try:
            h = await svc.hourly(city, place_id, hours, units)
        except WeatherError as exc:
            raise ToolError(str(exc)) from exc
        return CallToolResult(content=[TextContent(type="text", text=h.summary)])

    return server
