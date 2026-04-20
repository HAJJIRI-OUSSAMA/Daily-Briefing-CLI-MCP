"""ICS calendar provider used by the calendar MCP server."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from icalendar import Calendar

from briefing_cli.models.calendar import CalendarEvent, DayEvents


class CalendarProviderError(RuntimeError):
    """Raised when local calendar data cannot be loaded or parsed."""


@dataclass(slots=True)
class IcsCalendarProvider:
    """Reads a local ICS file and extracts events for a target day."""

    ics_path: Path

    def get_events_for_day(self, target_day: date, timezone_name: str) -> DayEvents:
        if not self.ics_path.exists():
            raise CalendarProviderError(f"ICS file does not exist: {self.ics_path}")

        try:
            timezone = ZoneInfo(timezone_name)
        except Exception as exc:  # pragma: no cover - defensive error path
            raise CalendarProviderError(f"Invalid timezone: {timezone_name}") from exc

        with self.ics_path.open("rb") as file_handle:
            calendar = Calendar.from_ical(file_handle.read())

        day_start = datetime.combine(target_day, time.min, tzinfo=timezone)
        day_end = day_start + timedelta(days=1)
        events: list[CalendarEvent] = []

        for component in calendar.walk("VEVENT"):
            dtstart = self._coerce_to_datetime(component.get("DTSTART"), timezone)
            dtend = self._coerce_to_datetime(component.get("DTEND"), timezone)

            if dtstart is None:
                continue
            if dtend is None:
                dtend = dtstart + timedelta(hours=1)

            if not self._overlaps(day_start, day_end, dtstart, dtend):
                continue

            summary = str(component.get("SUMMARY", "Untitled event"))
            location = component.get("LOCATION")
            description = component.get("DESCRIPTION")
            is_all_day = isinstance(component.decoded("DTSTART"), date) and not isinstance(
                component.decoded("DTSTART"), datetime
            )

            events.append(
                CalendarEvent(
                    title=summary,
                    start_local=dtstart.isoformat(),
                    end_local=dtend.isoformat(),
                    is_all_day=is_all_day,
                    location=str(location) if location else None,
                    description=str(description) if description else None,
                )
            )

        events.sort(key=lambda event: event.start_local)
        return DayEvents(
            date=target_day.isoformat(),
            timezone=timezone_name,
            source=str(self.ics_path),
            total_events=len(events),
            events=events,
        )

    @staticmethod
    def _coerce_to_datetime(value: Any, timezone: ZoneInfo) -> datetime | None:
        if value is None:
            return None

        decoded = value.dt if hasattr(value, "dt") else value

        if isinstance(decoded, datetime):
            if decoded.tzinfo is None:
                return decoded.replace(tzinfo=timezone)
            return decoded.astimezone(timezone)

        if isinstance(decoded, date):
            return datetime.combine(decoded, time.min, tzinfo=timezone)

        return None

    @staticmethod
    def _overlaps(
        range_start: datetime,
        range_end: datetime,
        event_start: datetime,
        event_end: datetime,
    ) -> bool:
        return event_end > range_start and event_start < range_end
