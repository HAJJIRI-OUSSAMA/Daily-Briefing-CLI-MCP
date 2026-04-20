"""CLI entrypoint for Daily Briefing."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from briefing_cli.config import load_settings
from briefing_cli.orchestrator import run_daily_briefing

console = Console()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daily-briefing",
        description="Generate one daily briefing by combining weather and calendar context.",
    )
    parser.add_argument("--city", "-c", help="City name used by the weather server.")
    parser.add_argument(
        "--date",
        "-d",
        dest="date_iso",
        help="Target date in YYYY-MM-DD format. Defaults to today.",
    )
    parser.add_argument(
        "--timezone",
        "-t",
        dest="timezone_name",
        help="IANA timezone for schedule and weather interpretation.",
    )
    parser.add_argument("--ics", dest="ics_path", help="Path to local ICS calendar file.")
    parser.add_argument(
        "--show-meta",
        action="store_true",
        help="Print model and tool-call metadata after the briefing.",
    )
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.date_iso:
        try:
            date.fromisoformat(args.date_iso)
        except ValueError:
            console.print("[bold red]Error:[/bold red] --date must use YYYY-MM-DD format.")
            raise SystemExit(2)

    settings = load_settings()
    resolved_ics = Path(args.ics_path) if args.ics_path else settings.ics_file_path

    try:
        result = asyncio.run(
            run_daily_briefing(
                city=args.city,
                target_date=args.date_iso,
                timezone_name=args.timezone_name,
                ics_path=resolved_ics,
            )
        )
    except Exception as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise SystemExit(1) from exc

    title = f"Daily Briefing for {result.date} ({result.city})"
    console.print(Panel(result.summary, title=title, expand=False, border_style="cyan"))

    if args.show_meta:
        console.print(
            f"Model: {result.model} | Tool calls: {result.tool_calls} | Timezone: {result.timezone}"
        )


if __name__ == "__main__":
    main()
