from __future__ import annotations

from briefing_cli.models.weather import CurrentWeather, ForecastHour, ForecastResponse


def test_weather_models_hold_expected_fields() -> None:
    current = CurrentWeather(
        city="New York",
        country="US",
        timezone_offset_seconds=-14400,
        observed_at_utc="2026-04-20T10:00:00+00:00",
        condition="Clouds",
        description="broken clouds",
        temperature=15.0,
        feels_like=14.1,
        humidity_percent=70,
        wind_speed=4.2,
        units="metric",
    )

    hour = ForecastHour(
        timestamp_utc="2026-04-20T12:00:00+00:00",
        timestamp_local="2026-04-20T08:00:00-04:00",
        condition="Rain",
        description="light rain",
        temperature=12.3,
        precipitation_probability=0.8,
    )

    forecast = ForecastResponse(
        city="New York",
        country="US",
        timezone_offset_seconds=-14400,
        generated_at_utc="2026-04-20T10:00:00+00:00",
        hours_ahead=24,
        units="metric",
        hourly=[hour],
        min_temperature=12.3,
        max_temperature=12.3,
        peak_precipitation_probability=0.8,
    )

    assert current.city == "New York"
    assert forecast.hourly[0].condition == "Rain"
