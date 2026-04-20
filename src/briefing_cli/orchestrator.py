"""High-level orchestration helpers for Daily Briefing."""

from __future__ import annotations

from pathlib import Path

from briefing_cli.client.briefing_client import DailyBriefingClient
from briefing_cli.models.briefing import BriefingResult


async def run_daily_briefing(
    city: str | None = None,
    target_date: str | None = None,
    timezone_name: str | None = None,
    ics_path: Path | None = None,
) -> BriefingResult:
    client = DailyBriefingClient()
    return await client.generate_briefing(
        city=city,
        target_date=target_date,
        timezone_name=timezone_name,
        ics_path=ics_path,
    )
