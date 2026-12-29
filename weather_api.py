"""OpenWeatherMap REST API client, JSON parser, and error handler."""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

CURRENT_WEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
FORECAST_WEATHER_URL = "https://api.openweathermap.org/data/2.5/forecast"
REQUEST_TIMEOUT_SECONDS = 10.0


def _get_api_key() -> str:
    """Return the OpenWeatherMap API key from the environment."""
    return os.getenv("WEATHER_API_KEY", "").strip()


def _format_local_datetime(unix_ts: int, tz_offset_seconds: int) -> tuple[str, str]:
    """Convert a UTC Unix timestamp and timezone offset into local datetime and date strings."""
    local_tz = timezone(timedelta(seconds=tz_offset_seconds))
    local_dt = datetime.fromtimestamp(unix_ts, tz=local_tz)
    offset_hours = tz_offset_seconds / 3600
    sign = "+" if offset_hours >= 0 else "-"
    abs_hours = abs(offset_hours)
    hours_int = int(abs_hours)
    minutes_int = int(round((abs_hours - hours_int) * 60))
    tz_label = f"UTC{sign}{hours_int:02d}:{minutes_int:02d}"
    return f"{local_dt.strftime('%Y-%m-%d %H:%M')} ({tz_label})", local_dt.strftime("%Y-%m-%d")


async def _make_weather_request(url: str, city: str) -> dict[str, Any]:
    """Perform an async HTTP GET request to OpenWeatherMap and validate the response."""
    clean_city = (city or "").strip()
    if not clean_city:
        return {"error": "Please provide a valid city name."}

    api_key = _get_api_key()
    if not api_key or api_key == "your_openweathermap_api_key":
        return {
            "error": (
                "OpenWeatherMap API key is missing. "
                "Please set WEATHER_API_KEY in your .env file."
            )
        }

    params = {
        "q": clean_city,
        "appid": api_key,
        "units": "metric",
    }

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.get(url, params=params)
    except httpx.TimeoutException:
        return {"error": f"Request timed out while fetching weather for '{clean_city}'. Please try again."}
    except httpx.RequestError:
        return {"error": "Network error while contacting the weather service. Please check your internet connection."}

    # Validate HTTP status codes without ever exposing the API key
    if response.status_code == 401:
        return {"error": "Invalid OpenWeatherMap API key. Please check WEATHER_API_KEY in your .env file."}
    if response.status_code == 404:
        return {"error": f"City '{clean_city}' was not found. Please check the spelling and try again."}
    if response.status_code == 429:
        return {"error": "OpenWeatherMap API rate limit exceeded. Please wait a moment and try again."}
    if response.status_code >= 400:
        return {"error": f"Weather service returned an error (HTTP {response.status_code}). Please try again later."}

    try:
        data = response.json()
    except ValueError:
        return {"error": "Received an invalid JSON response from the weather service."}

    if not isinstance(data, dict):
        return {"error": "Received an unexpected response format from the weather service."}

    return data


def parse_current_weather(data: dict[str, Any]) -> dict[str, Any]:
    """Parse OpenWeatherMap current weather JSON into a clean, structured dictionary."""
    if "error" in data:
        return data

    try:
        main = data["main"]
        weather_list = data.get("weather") or []
        weather_info = weather_list[0] if weather_list else {}
        wind = data.get("wind") or {}
        sys_info = data.get("sys") or {}

        tz_offset = int(data.get("timezone", 0))
        timestamp = int(data.get("dt", 0))
        local_time, local_date = _format_local_datetime(timestamp, tz_offset)

        return {
            "city": data.get("name", "Unknown"),
            "country": sys_info.get("country", ""),
            "local_time": local_time,
            "local_date": local_date,
            "temperature_c": round(float(main["temp"]), 1),
            "feels_like_c": round(float(main["feels_like"]), 1),
            "temp_min_c": round(float(main.get("temp_min", main["temp"])), 1),
            "temp_max_c": round(float(main.get("temp_max", main["temp"])), 1),
            "humidity_percent": int(main["humidity"]),
            "wind_speed_mps": round(float(wind.get("speed", 0.0)), 1),
            "condition": weather_info.get("main", "Unknown"),
            "description": weather_info.get("description", "No description available").capitalize(),
        }
    except (KeyError, TypeError, ValueError):
        return {"error": "Could not parse current weather data from the API response."}


def parse_weather_forecast(data: dict[str, Any]) -> dict[str, Any]:
    """Parse OpenWeatherMap 5-day/3-hour forecast JSON into daily summaries and 3-hour entries."""
    if "error" in data:
        return data

    try:
        city_info = data.get("city") or {}
        tz_offset = int(city_info.get("timezone", 0))
        raw_entries = data.get("list")
        if not isinstance(raw_entries, list) or not raw_entries:
            return {"error": "No forecast entries were returned by the weather service."}

        parsed_entries: list[dict[str, Any]] = []
        grouped_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for item in raw_entries:
            main = item["main"]
            weather_list = item.get("weather") or []
            weather_info = weather_list[0] if weather_list else {}
            wind = item.get("wind") or {}

            local_datetime, local_date = _format_local_datetime(int(item["dt"]), tz_offset)
            pop_percent = round(float(item.get("pop", 0.0)) * 100)

            entry = {
                "local_datetime": local_datetime,
                "local_date": local_date,
                "temperature_c": round(float(main["temp"]), 1),
                "feels_like_c": round(float(main["feels_like"]), 1),
                "humidity_percent": int(main["humidity"]),
                "wind_speed_mps": round(float(wind.get("speed", 0.0)), 1),
                "precipitation_probability_percent": pop_percent,
                "condition": weather_info.get("main", "Unknown"),
                "description": weather_info.get("description", "").capitalize(),
            }
            parsed_entries.append(entry)
            grouped_by_date[local_date].append(entry)

        # Build concise daily summaries so the LLM can answer multi-day questions accurately
        daily_summary: list[dict[str, Any]] = []
        for date_str, day_items in grouped_by_date.items():
            temps = [e["temperature_c"] for e in day_items]
            pops = [e["precipitation_probability_percent"] for e in day_items]
            humidities = [e["humidity_percent"] for e in day_items]
            conditions = list(dict.fromkeys(e["description"] for e in day_items if e["description"]))

            daily_summary.append(
                {
                    "date": date_str,
                    "min_temp_c": min(temps),
                    "max_temp_c": max(temps),
                    "max_precipitation_probability_percent": max(pops),
                    "avg_humidity_percent": round(sum(humidities) / len(humidities)),
                    "conditions": conditions[:3],
                }
            )

        return {
            "city": city_info.get("name", "Unknown"),
            "country": city_info.get("country", ""),
            "daily_summary": daily_summary,
            "three_hour_forecast": parsed_entries,
        }
    except (KeyError, TypeError, ValueError):
        return {"error": "Could not parse forecast data from the API response."}


async def fetch_current_weather(city: str) -> dict[str, Any]:
    """Fetch and parse current weather for the given city in metric units (Celsius)."""
    raw_data = await _make_weather_request(CURRENT_WEATHER_URL, city)
    return parse_current_weather(raw_data)


async def fetch_weather_forecast(city: str) -> dict[str, Any]:
    """Fetch and parse the 5-day / 3-hour weather forecast for the given city in Celsius."""
    raw_data = await _make_weather_request(FORECAST_WEATHER_URL, city)
    return parse_weather_forecast(raw_data)
