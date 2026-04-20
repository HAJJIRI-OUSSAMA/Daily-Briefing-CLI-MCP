from __future__ import annotations

from datetime import date
from pathlib import Path

from briefing_cli.providers.ics_calendar import IcsCalendarProvider


def test_get_events_for_day_reads_expected_events(tmp_path: Path) -> None:
    ics_content = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Daily Briefing CLI Test//EN
BEGIN:VEVENT
UID:test-event-1@example.com
DTSTAMP:20260420T100000Z
DTSTART:20260420T153000Z
DTEND:20260420T160000Z
SUMMARY:Standup
LOCATION:Zoom
DESCRIPTION:Team sync.
END:VEVENT
BEGIN:VEVENT
UID:test-event-2@example.com
DTSTAMP:20260420T100000Z
DTSTART:20260421T153000Z
DTEND:20260421T160000Z
SUMMARY:Next Day Event
END:VEVENT
END:VCALENDAR
"""

    calendar_path = tmp_path / "calendar.ics"
    calendar_path.write_text(ics_content, encoding="utf-8")

    provider = IcsCalendarProvider(calendar_path)
    day_events = provider.get_events_for_day(date(2026, 4, 20), "UTC")

    assert day_events.total_events == 1
    assert day_events.events[0].title == "Standup"
    assert day_events.events[0].location == "Zoom"
