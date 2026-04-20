"""Open-Meteo API client for free current weather and forecasts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from briefing_cli.models.weather import CurrentWeather, ForecastHour, ForecastResponse


class OpenMeteoError(RuntimeError):
    """Raised when the Open-Meteo API cannot fulfill a request."""


class OpenMeteoClient:
    """Async weather client backed by the no-key Open-Meteo APIs."""

    GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self._timeout_seconds = timeout_seconds

    async def get_current_weather(self, city: str, units: str = "metric") -> CurrentWeather:
        """Return normalized current weather data for a city."""

        if units == "standard":
            raise OpenMeteoError("Open-Meteo supports metric and imperial units only.")

        location = await self._resolve_city(city)
        payload = await self._get_json(
            self.FORECAST_URL,
            {
                "latitude": location["lat"],
                "longitude": location["lon"],
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
                "timezone": "auto",
                "temperature_unit": "fahrenheit" if units == "imperial" else "celsius",
                "wind_speed_unit": "mph" if units == "imperial" else "kmh",
            },
        )

        current = payload.get("current", {})
        utc_offset_seconds = int(payload.get("utc_offset_seconds", 0))
        observed_at_utc = self._to_utc_iso(str(current.get("time", "")), utc_offset_seconds)
        condition, description = self._weather_label(int(current.get("weather_code", -1)))

        return CurrentWeather(
            city=location["name"],
            country=location.get("country"),
            timezone_offset_seconds=utc_offset_seconds,
            observed_at_utc=observed_at_utc,
            condition=condition,
            description=description,
            temperature=float(current.get("temperature_2m", 0.0)),
            feels_like=float(current.get("apparent_temperature", 0.0)),
            humidity_percent=int(current.get("relative_humidity_2m", 0)),
            wind_speed=float(current.get("wind_speed_10m", 0.0)),
            units=units,
        )

    async def get_forecast(
        self,
        city: str,
        hours_ahead: int = 24,
        units: str = "metric",
    ) -> ForecastResponse:
        """Return normalized forecast data for the next N hours."""

        if units == "standard":
            raise OpenMeteoError("Open-Meteo supports metric and imperial units only.")
        if hours_ahead <= 0:
            raise OpenMeteoError("hours_ahead must be greater than zero.")

        location = await self._resolve_city(city)
        payload = await self._get_json(
            self.FORECAST_URL,
            {
                "latitude": location["lat"],
                "longitude": location["lon"],
                "hourly": "temperature_2m,precipitation_probability,weather_code",
                "forecast_days": 2,
                "timezone": "auto",
                "temperature_unit": "fahrenheit" if units == "imperial" else "celsius",
            },
        )

        utc_offset_seconds = int(payload.get("utc_offset_seconds", 0))
        hourly_payload = payload.get("hourly", {})
        times = hourly_payload.get("time", [])
        temperatures = hourly_payload.get("temperature_2m", [])
        precipitation_probabilities = hourly_payload.get("precipitation_probability", [])
        weather_codes = hourly_payload.get("weather_code", [])

        now_utc = datetime.now(tz=timezone.utc)
        cutoff_utc = now_utc + timedelta(hours=hours_ahead)

        hourly: list[ForecastHour] = []
        for index, local_time_raw in enumerate(times):
            local_time = datetime.fromisoformat(str(local_time_raw))
            utc_time = local_time - timedelta(seconds=utc_offset_seconds)
            utc_time = utc_time.replace(tzinfo=timezone.utc)
            if utc_time > cutoff_utc:
                continue

            code = int(weather_codes[index]) if index < len(weather_codes) else -1
            condition, description = self._weather_label(code)
            precipitation = (
                float(precipitation_probabilities[index]) / 100.0
                if index < len(precipitation_probabilities)
                else 0.0
            )
            temperature = float(temperatures[index]) if index < len(temperatures) else 0.0

            hourly.append(
                ForecastHour(
                    timestamp_utc=utc_time.isoformat(),
                    timestamp_local=local_time.isoformat(),
                    condition=condition,
                    description=description,
                    temperature=temperature,
                    precipitation_probability=max(0.0, min(1.0, precipitation)),
                )
            )

        if not hourly:
            raise OpenMeteoError("No forecast data returned for the requested period.")

        temperature_values = [point.temperature for point in hourly]
        peak_pop = max(point.precipitation_probability for point in hourly)

        return ForecastResponse(
            city=location["name"],
            country=location.get("country"),
            timezone_offset_seconds=utc_offset_seconds,
            generated_at_utc=now_utc.isoformat(),
            hours_ahead=hours_ahead,
            units=units,
            hourly=hourly,
            min_temperature=min(temperature_values),
            max_temperature=max(temperature_values),
            peak_precipitation_probability=peak_pop,
        )

    async def _resolve_city(self, city: str) -> dict[str, Any]:
        payload = await self._get_json(
            self.GEOCODING_URL,
            {
                "name": city,
                "count": 1,
                "language": "en",
                "format": "json",
            },
        )
        results = payload.get("results", [])
        if not results:
            raise OpenMeteoError(f"City not found: {city}")

        result = results[0]
        return {
            "name": result.get("name", city),
            "country": result.get("country"),
            "lat": result["latitude"],
            "lon": result["longitude"],
        }

    async def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        timeout = httpx.Timeout(self._timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, params=params)

        if response.status_code >= 400:
            raise OpenMeteoError(f"Open-Meteo API error {response.status_code}: {response.text}")

        return response.json()

    @staticmethod
    def _to_utc_iso(local_iso: str, utc_offset_seconds: int) -> str:
        if not local_iso:
            return datetime.now(tz=timezone.utc).isoformat()
        local_dt = datetime.fromisoformat(local_iso)
        utc_dt = (local_dt - timedelta(seconds=utc_offset_seconds)).replace(tzinfo=timezone.utc)
        return utc_dt.isoformat()

    @staticmethod
    def _weather_label(code: int) -> tuple[str, str]:
        mapping: dict[int, tuple[str, str]] = {
            0: ("Clear", "clear sky"),
            1: ("Mainly Clear", "mainly clear"),
            2: ("Partly Cloudy", "partly cloudy"),
            3: ("Cloudy", "overcast"),
            45: ("Fog", "fog"),
            48: ("Fog", "depositing rime fog"),
            51: ("Drizzle", "light drizzle"),
            53: ("Drizzle", "moderate drizzle"),
            55: ("Drizzle", "dense drizzle"),
            56: ("Freezing Drizzle", "light freezing drizzle"),
            57: ("Freezing Drizzle", "dense freezing drizzle"),
            61: ("Rain", "slight rain"),
            63: ("Rain", "moderate rain"),
            65: ("Rain", "heavy rain"),
            66: ("Freezing Rain", "light freezing rain"),
            67: ("Freezing Rain", "heavy freezing rain"),
            71: ("Snow", "slight snowfall"),
            73: ("Snow", "moderate snowfall"),
            75: ("Snow", "heavy snowfall"),
            77: ("Snow", "snow grains"),
            80: ("Rain Showers", "slight rain showers"),
            81: ("Rain Showers", "moderate rain showers"),
            82: ("Rain Showers", "violent rain showers"),
            85: ("Snow Showers", "slight snow showers"),
            86: ("Snow Showers", "heavy snow showers"),
            95: ("Thunderstorm", "thunderstorm"),
            96: ("Thunderstorm", "thunderstorm with slight hail"),
            99: ("Thunderstorm", "thunderstorm with heavy hail"),
        }
        return mapping.get(code, ("Unknown", "unknown conditions"))
