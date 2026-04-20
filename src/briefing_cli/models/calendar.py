"""Calendar data models."""

from __future__ import annotations

from pydantic import BaseModel


class CalendarEvent(BaseModel):
    title: str
    start_local: str
    end_local: str
    is_all_day: bool
    location: str | None = None
    description: str | None = None


class DayEvents(BaseModel):
    date: str
    timezone: str
    source: str
    total_events: int
    events: list[CalendarEvent]
