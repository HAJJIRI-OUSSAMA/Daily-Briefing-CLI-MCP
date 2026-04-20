from __future__ import annotations

from pathlib import Path

import pytest

from briefing_cli.mcp_servers.calendar_server import get_today_events_safe


@pytest.mark.asyncio
async def test_get_today_events_safe_returns_error_shape_for_missing_file(tmp_path: Path) -> None:
    result = await get_today_events_safe(
        date_iso="2026-04-20",
        timezone_name="UTC",
        ics_path=str(tmp_path / "missing.ics"),
    )

    assert result["total_events"] == 0
    assert result["events"] == []
    assert "error" in result
