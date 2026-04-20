"""Configuration loading for the Daily Briefing app."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

VALID_WEATHER_UNITS = {"metric", "imperial", "standard"}
VALID_BRIEFING_MODES = {"offline", "gemini"}
VALID_WEATHER_PROVIDERS = {"open-meteo", "openweather"}


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    briefing_mode: str
    gemini_api_key: str | None
    gemini_model: str
    weather_provider: str
    openweathermap_api_key: str | None
    city: str
    timezone: str
    ics_file_path: Path
    weather_units: str


@lru_cache(maxsize=1)
def load_settings(env_file: str | None = None) -> Settings:
    """Load environment settings once and cache them for repeated access."""

    default_env_path = Path(__file__).resolve().parents[2] / ".env"
    dotenv_path = Path(env_file) if env_file else default_env_path
    if dotenv_path.exists():
        load_dotenv(dotenv_path=dotenv_path, override=False)
    else:
        load_dotenv(override=False)

    weather_units = os.getenv("WEATHER_UNITS", "metric").strip().lower()
    if weather_units not in VALID_WEATHER_UNITS:
        weather_units = "metric"

    briefing_mode = os.getenv("BRIEFING_MODE", "offline").strip().lower()
    if briefing_mode not in VALID_BRIEFING_MODES:
        briefing_mode = "offline"

    weather_provider = os.getenv("WEATHER_PROVIDER", "open-meteo").strip().lower()
    if weather_provider not in VALID_WEATHER_PROVIDERS:
        weather_provider = "open-meteo"

    return Settings(
        briefing_mode=briefing_mode,
        gemini_api_key=os.getenv("GEMINI_API_KEY"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        weather_provider=weather_provider,
        openweathermap_api_key=os.getenv("OPENWEATHERMAP_API_KEY"),
        city=os.getenv("CITY", "New York"),
        timezone=os.getenv("TIMEZONE", "UTC"),
        ics_file_path=Path(os.getenv("ICS_FILE_PATH", "./data/calendar.ics")),
        weather_units=weather_units,
    )
