"""MCP weather server exposing weather tools for Daily Briefing."""

from __future__ import annotations

from typing import Any

from briefing_cli.config import load_settings
from briefing_cli.providers.open_meteo_client import OpenMeteoClient, OpenMeteoError
from briefing_cli.providers.openweather_client import OpenWeatherClient, OpenWeatherError
from mcp.server.fastmcp import FastMCP


# MCP Concept: Server
# This creates an MCP server instance that advertises capabilities to any MCP client.
# In the MCP protocol, the server is the component that exposes tools/resources over a transport.
weather_server = FastMCP("daily-briefing-weather-server")


def _resolve_units(units: str | None) -> str:
    settings = load_settings()
    if units is None:
        return settings.weather_units
    lowered = units.strip().lower()
    return lowered if lowered in {"metric", "imperial", "standard"} else settings.weather_units


def _build_client() -> Any:
    settings = load_settings()
    if settings.weather_provider == "open-meteo":
        return OpenMeteoClient()

    if not settings.openweathermap_api_key:
        raise OpenWeatherError(
            "OPENWEATHERMAP_API_KEY is not configured. Set it in your environment or .env file."
        )
    return OpenWeatherClient(settings.openweathermap_api_key)


# MCP Concept: Tool Registration
# This function is registered as an MCP tool so clients can invoke it by name.
# Tools are request/response RPC-style actions in MCP used for dynamic data retrieval.
@weather_server.tool()
async def get_current_weather(city: str, units: str | None = None) -> dict:
    """Return current weather for the given city."""

    try:
        client = _build_client()
        current = await client.get_current_weather(city=city, units=_resolve_units(units))
    except (OpenWeatherError, OpenMeteoError) as exc:
        return {"error": str(exc)}
    return current.model_dump()


# MCP Concept: Tool Registration
# This tool provides forecast context in structured JSON so an MCP client can reason over time windows.
# It fits MCP by exposing deterministic external data access behind a typed tool contract.
@weather_server.tool()
async def get_forecast(
    city: str,
    hours_ahead: int = 24,
    units: str | None = None,
) -> dict:
    """Return weather forecast for the next N hours for the given city."""

    try:
        client = _build_client()
        forecast = await client.get_forecast(
            city=city,
            hours_ahead=hours_ahead,
            units=_resolve_units(units),
        )
    except (OpenWeatherError, OpenMeteoError) as exc:
        return {"error": str(exc)}
    return forecast.model_dump()


# MCP Concept: Transport Runtime
# Running the server starts MCP message handling over stdio by default.
# This is how the client process and server process exchange protocol messages in local CLI setups.
if __name__ == "__main__":
    weather_server.run()
