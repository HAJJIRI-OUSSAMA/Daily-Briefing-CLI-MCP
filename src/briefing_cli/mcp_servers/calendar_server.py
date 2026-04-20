"""MCP calendar server exposing local-ICS event tools for Daily Briefing."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from briefing_cli.config import load_settings
from briefing_cli.providers.ics_calendar import CalendarProviderError, IcsCalendarProvider
from mcp.server.fastmcp import FastMCP


# MCP Concept: Server
# This creates an MCP server that exposes calendar capabilities to MCP clients.
# In protocol terms, this process responds to JSON-RPC style MCP calls over the chosen transport.
calendar_server = FastMCP("daily-briefing-calendar-server")


def _resolve_target_date(date_iso: str | None, timezone_name: str) -> datetime.date:
    if date_iso:
        return datetime.fromisoformat(date_iso).date()
    now = datetime.now(ZoneInfo(timezone_name))
    return now.date()


def _resolve_ics_path(ics_path: str | None) -> Path:
    settings = load_settings()
    if ics_path:
        return Path(ics_path)
    return settings.ics_file_path


def _resolve_timezone(timezone_name: str | None) -> str:
    settings = load_settings()
    return timezone_name or settings.timezone


# MCP Concept: Tool Registration
# This function is exposed as a tool so the MCP client can fetch agenda data on demand.
# It fits MCP's tool pattern: deterministic inputs, structured output, external side-effect free read.
@calendar_server.tool()
async def get_today_events(
    date_iso: str | None = None,
    timezone_name: str | None = None,
    ics_path: str | None = None,
) -> dict:
    """Return all events for the target day from a local ICS file."""

    resolved_timezone = _resolve_timezone(timezone_name)
    target_date = _resolve_target_date(date_iso=date_iso, timezone_name=resolved_timezone)
    provider = IcsCalendarProvider(_resolve_ics_path(ics_path))

    day_events = provider.get_events_for_day(target_day=target_date, timezone_name=resolved_timezone)
    return day_events.model_dump()


# MCP Concept: Tool Error Signaling
# MCP tools should return explicit, protocol-safe errors so the client can recover gracefully.
# This wrapper provides a stable error shape for calendar parsing and file access issues.
@calendar_server.tool()
async def get_today_events_safe(
    date_iso: str | None = None,
    timezone_name: str | None = None,
    ics_path: str | None = None,
) -> dict:
    """Return events or an error payload without raising provider exceptions."""

    try:
        return await get_today_events(date_iso=date_iso, timezone_name=timezone_name, ics_path=ics_path)
    except CalendarProviderError as exc:
        return {
            "error": str(exc),
            "date": date_iso,
            "timezone": _resolve_timezone(timezone_name),
            "events": [],
            "total_events": 0,
        }


# MCP Concept: Transport Runtime
# Running this module launches the MCP server loop over stdio transport.
# Stdio is the standard local-process transport used by most CLI MCP clients.
if __name__ == "__main__":
    calendar_server.run()
