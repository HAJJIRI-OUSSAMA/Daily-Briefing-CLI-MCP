"""Weather data models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CurrentWeather(BaseModel):
    city: str
    country: str | None = None
    timezone_offset_seconds: int
    observed_at_utc: str
    condition: str
    description: str
    temperature: float
    feels_like: float
    humidity_percent: int
    wind_speed: float
    units: str


class ForecastHour(BaseModel):
    timestamp_utc: str
    timestamp_local: str
    condition: str
    description: str
    temperature: float
    precipitation_probability: float = Field(ge=0.0, le=1.0)


class ForecastResponse(BaseModel):
    city: str
    country: str | None = None
    timezone_offset_seconds: int
    generated_at_utc: str
    hours_ahead: int
    units: str
    hourly: list[ForecastHour]
    min_temperature: float
    max_temperature: float
    peak_precipitation_probability: float = Field(ge=0.0, le=1.0)
