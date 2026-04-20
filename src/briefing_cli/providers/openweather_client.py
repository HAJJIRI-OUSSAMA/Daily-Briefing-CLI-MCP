"""OpenWeatherMap API client for current weather and forecasts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from briefing_cli.models.weather import CurrentWeather, ForecastHour, ForecastResponse


class OpenWeatherError(RuntimeError):
    """Raised when the OpenWeatherMap API cannot fulfill a request."""


class OpenWeatherClient:
    """Small async client for OpenWeatherMap free-tier endpoints."""

    GEOCODING_URL = "https://api.openweathermap.org/geo/1.0/direct"
    CURRENT_WEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
    FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"

    def __init__(self, api_key: str, timeout_seconds: float = 15.0) -> None:
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds

    async def get_current_weather(self, city: str, units: str = "metric") -> CurrentWeather:
        """Return normalized current weather data for a city."""

        location = await self._resolve_city(city)
        payload = await self._get_json(
            self.CURRENT_WEATHER_URL,
            {
                "lat": location["lat"],
                "lon": location["lon"],
                "appid": self._api_key,
                "units": units,
            },
        )

        weather_main = payload.get("weather", [{}])[0]
        main = payload.get("main", {})
        wind = payload.get("wind", {})

        observed_at_utc = datetime.fromtimestamp(payload["dt"], tz=timezone.utc).isoformat()

        return CurrentWeather(
            city=location["name"],
            country=location.get("country"),
            timezone_offset_seconds=int(payload.get("timezone", 0)),
            observed_at_utc=observed_at_utc,
            condition=str(weather_main.get("main", "Unknown")),
            description=str(weather_main.get("description", "No description")),
            temperature=float(main.get("temp", 0.0)),
            feels_like=float(main.get("feels_like", 0.0)),
            humidity_percent=int(main.get("humidity", 0)),
            wind_speed=float(wind.get("speed", 0.0)),
            units=units,
        )

    async def get_forecast(
        self,
        city: str,
        hours_ahead: int = 24,
        units: str = "metric",
    ) -> ForecastResponse:
        """Return normalized forecast data for the next N hours."""

        if hours_ahead <= 0:
            raise OpenWeatherError("hours_ahead must be greater than zero.")

        location = await self._resolve_city(city)
        payload = await self._get_json(
            self.FORECAST_URL,
            {
                "lat": location["lat"],
                "lon": location["lon"],
                "appid": self._api_key,
                "units": units,
            },
        )

        timezone_offset = int(payload.get("city", {}).get("timezone", 0))
        now_utc = datetime.now(tz=timezone.utc)
        cutoff_utc = now_utc + timedelta(hours=hours_ahead)

        hourly: list[ForecastHour] = []
        for item in payload.get("list", []):
            forecast_time_utc = datetime.fromtimestamp(item["dt"], tz=timezone.utc)
            if forecast_time_utc > cutoff_utc:
                continue

            weather_main = item.get("weather", [{}])[0]
            main = item.get("main", {})
            precipitation_probability = float(item.get("pop", 0.0))
            forecast_time_local = forecast_time_utc + timedelta(seconds=timezone_offset)

            hourly.append(
                ForecastHour(
                    timestamp_utc=forecast_time_utc.isoformat(),
                    timestamp_local=forecast_time_local.isoformat(),
                    condition=str(weather_main.get("main", "Unknown")),
                    description=str(weather_main.get("description", "No description")),
                    temperature=float(main.get("temp", 0.0)),
                    precipitation_probability=precipitation_probability,
                )
            )

        if not hourly:
            raise OpenWeatherError(
                "No forecast data returned. Check city name and API key validity."
            )

        temperatures = [point.temperature for point in hourly]
        peak_pop = max(point.precipitation_probability for point in hourly)

        return ForecastResponse(
            city=location["name"],
            country=location.get("country"),
            timezone_offset_seconds=timezone_offset,
            generated_at_utc=now_utc.isoformat(),
            hours_ahead=hours_ahead,
            units=units,
            hourly=hourly,
            min_temperature=min(temperatures),
            max_temperature=max(temperatures),
            peak_precipitation_probability=peak_pop,
        )

    async def _resolve_city(self, city: str) -> dict[str, Any]:
        payload = await self._get_json(
            self.GEOCODING_URL,
            {
                "q": city,
                "limit": 1,
                "appid": self._api_key,
            },
        )
        if not payload:
            raise OpenWeatherError(f"City not found: {city}")

        result = payload[0]
        return {
            "name": result.get("name", city),
            "country": result.get("country"),
            "lat": result["lat"],
            "lon": result["lon"],
        }

    async def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        timeout = httpx.Timeout(self._timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, params=params)

        if response.status_code >= 400:
            raise OpenWeatherError(
                f"OpenWeatherMap API error {response.status_code}: {response.text}"
            )

        return response.json()
