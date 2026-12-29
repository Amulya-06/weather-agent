"""FastMCP server exposing weather tools over stdio transport."""

from __future__ import annotations

import asyncio
from typing import Any

from mcp.server.fastmcp import FastMCP

from weather_api import fetch_current_weather, fetch_weather_forecast

# Initialize the FastMCP server
mcp = FastMCP("AI Weather Agent")


@mcp.tool()
async def get_current_weather(city: str) -> dict[str, Any]:
    """Get current weather conditions for a city in metric units (Celsius).

    Returns temperature, feels-like temperature, humidity, wind speed,
    local time, and weather condition descriptions.
    """
    return await fetch_current_weather(city)


@mcp.tool()
async def get_weather_forecast(city: str) -> dict[str, Any]:
    """Get a 5-day / 3-hour weather forecast for a city in metric units (Celsius).

    Returns daily summaries and 3-hour interval forecasts including
    temperature, humidity, wind speed, and precipitation probability.
    """
    return await fetch_weather_forecast(city)


@mcp.tool()
async def compare_weather(city1: str, city2: str) -> dict[str, Any]:
    """Retrieve and compare current weather conditions between two cities in Celsius."""
    weather1, weather2 = await asyncio.gather(
        fetch_current_weather(city1),
        fetch_current_weather(city2),
    )

    if "error" in weather1:
        return {"error": f"Could not fetch weather for '{city1}': {weather1['error']}"}
    if "error" in weather2:
        return {"error": f"Could not fetch weather for '{city2}': {weather2['error']}"}

    temp1 = weather1["temperature_c"]
    temp2 = weather2["temperature_c"]
    temp_diff = round(abs(temp1 - temp2), 1)

    if temp1 > temp2:
        warmer_city = weather1["city"]
        colder_city = weather2["city"]
    elif temp2 > temp1:
        warmer_city = weather2["city"]
        colder_city = weather1["city"]
    else:
        warmer_city = "Both cities have the same temperature"
        colder_city = "Both cities have the same temperature"

    return {
        "city1": weather1,
        "city2": weather2,
        "comparison": {
            "temperature_difference_c": temp_diff,
            "warmer_city": warmer_city,
            "colder_city": colder_city,
            "more_humid_city": (
                weather1["city"]
                if weather1["humidity_percent"] >= weather2["humidity_percent"]
                else weather2["city"]
            ),
            "windier_city": (
                weather1["city"]
                if weather1["wind_speed_mps"] >= weather2["wind_speed_mps"]
                else weather2["city"]
            ),
        },
    }


if __name__ == "__main__":
    # Run the MCP server using standard input/output (stdio) transport
    mcp.run(transport="stdio")
