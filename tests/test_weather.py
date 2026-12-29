"""Automated unit and integration tests for AI Weather Agent."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import mcp_client
import weather_api


SAMPLE_CURRENT_WEATHER_JSON = {
    "name": "Hyderabad",
    "dt": 1735455600,
    "timezone": 19800,  # UTC+05:30
    "sys": {"country": "IN"},
    "main": {
        "temp": 28.5,
        "feels_like": 29.8,
        "temp_min": 27.0,
        "temp_max": 30.0,
        "humidity": 55,
    },
    "wind": {"speed": 3.4},
    "weather": [{"main": "Clear", "description": "clear sky"}],
}

SAMPLE_FORECAST_JSON = {
    "city": {"name": "Pune", "country": "IN", "timezone": 19800},
    "list": [
        {
            "dt": 1735455600,
            "main": {"temp": 24.0, "feels_like": 24.2, "humidity": 60},
            "wind": {"speed": 2.5},
            "pop": 0.2,
            "weather": [{"main": "Clouds", "description": "scattered clouds"}],
        },
        {
            "dt": 1735466400,
            "main": {"temp": 27.0, "feels_like": 27.5, "humidity": 50},
            "wind": {"speed": 3.1},
            "pop": 0.65,
            "weather": [{"main": "Rain", "description": "light rain"}],
        },
    ],
}


def _mock_async_client(status_code: int, json_data: dict | None = None, side_effect=None):
    """Create a mocked httpx.AsyncClient context manager."""
    mock_response = MagicMock()
    mock_response.status_code = status_code
    if json_data is not None:
        mock_response.json.return_value = json_data
    else:
        mock_response.json.side_effect = ValueError("Invalid JSON")

    mock_client = AsyncMock()
    if side_effect is not None:
        mock_client.get.side_effect = side_effect
    else:
        mock_client.get.return_value = mock_response

    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_client)
    mock_cm.__aexit__ = AsyncMock(return_value=None)
    return mock_cm


def test_parse_current_weather_valid():
    parsed = weather_api.parse_current_weather(SAMPLE_CURRENT_WEATHER_JSON)
    assert "error" not in parsed
    assert parsed["city"] == "Hyderabad"
    assert parsed["country"] == "IN"
    assert parsed["temperature_c"] == 28.5
    assert parsed["feels_like_c"] == 29.8
    assert parsed["humidity_percent"] == 55
    assert parsed["wind_speed_mps"] == 3.4
    assert parsed["description"] == "Clear sky"
    assert "UTC+05:30" in parsed["local_time"]


def test_parse_weather_forecast_valid():
    parsed = weather_api.parse_weather_forecast(SAMPLE_FORECAST_JSON)
    assert "error" not in parsed
    assert parsed["city"] == "Pune"
    assert len(parsed["three_hour_forecast"]) == 2
    assert parsed["three_hour_forecast"][1]["precipitation_probability_percent"] == 65
    assert len(parsed["daily_summary"]) >= 1
    assert parsed["daily_summary"][0]["max_precipitation_probability_percent"] == 65


def test_parse_malformed_json():
    parsed = weather_api.parse_current_weather({"unexpected": "shape"})
    assert "error" in parsed


def test_fetch_current_weather_valid_city(monkeypatch):
    monkeypatch.setenv("WEATHER_API_KEY", "test_secret_key")
    mock_cm = _mock_async_client(200, SAMPLE_CURRENT_WEATHER_JSON)

    with patch("weather_api.httpx.AsyncClient", return_value=mock_cm):
        result = asyncio.run(weather_api.fetch_current_weather("Hyderabad"))

    assert result["city"] == "Hyderabad"
    assert result["temperature_c"] == 28.5


def test_fetch_current_weather_invalid_city(monkeypatch):
    monkeypatch.setenv("WEATHER_API_KEY", "test_secret_key")
    mock_cm = _mock_async_client(404, {"message": "city not found"})

    with patch("weather_api.httpx.AsyncClient", return_value=mock_cm):
        result = asyncio.run(weather_api.fetch_current_weather("AtlantisXYZ"))

    assert "error" in result
    assert "not found" in result["error"].lower()
    assert "test_secret_key" not in result["error"]


@pytest.mark.parametrize(
    "status_code,expected_fragment",
    [
        (401, "invalid openweathermap api key"),
        (429, "rate limit"),
        (500, "http 500"),
    ],
)
def test_fetch_weather_http_errors(monkeypatch, status_code, expected_fragment):
    monkeypatch.setenv("WEATHER_API_KEY", "test_secret_key")
    mock_cm = _mock_async_client(status_code, {})

    with patch("weather_api.httpx.AsyncClient", return_value=mock_cm):
        result = asyncio.run(weather_api.fetch_current_weather("Delhi"))

    assert "error" in result
    assert expected_fragment in result["error"].lower()
    assert "test_secret_key" not in result["error"]


def test_fetch_weather_missing_api_key(monkeypatch):
    monkeypatch.delenv("WEATHER_API_KEY", raising=False)
    result = asyncio.run(weather_api.fetch_current_weather("Mumbai"))
    assert "error" in result
    assert "missing" in result["error"].lower()


def test_fetch_weather_empty_city(monkeypatch):
    monkeypatch.setenv("WEATHER_API_KEY", "test_secret_key")
    result = asyncio.run(weather_api.fetch_current_weather("   "))
    assert "error" in result
    assert "valid city name" in result["error"].lower()


def test_fetch_weather_timeout(monkeypatch):
    monkeypatch.setenv("WEATHER_API_KEY", "test_secret_key")
    mock_cm = _mock_async_client(200, side_effect=httpx.TimeoutException("Timed out"))

    with patch("weather_api.httpx.AsyncClient", return_value=mock_cm):
        result = asyncio.run(weather_api.fetch_current_weather("London"))

    assert "error" in result
    assert "timed out" in result["error"].lower()


def test_mcp_tool_discovery_and_execution():
    """Verify real stdio MCP server startup, tool discovery, and tool execution."""
    tools = asyncio.run(mcp_client.discover_mcp_tools())
    tool_names = {tool["name"] for tool in tools}
    assert {"get_current_weather", "get_weather_forecast", "compare_weather"}.issubset(tool_names)

    async def _call_tool_missing_city():
        params: StdioServerParameters = mcp_client._get_server_params()
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("get_current_weather", {"city": ""})
                return json.loads(result.content[0].text)

    tool_output = asyncio.run(_call_tool_missing_city())
    assert "error" in tool_output


def test_run_weather_query_empty_input():
    result = asyncio.run(mcp_client.run_weather_query("   "))
    assert result["error"] is None
    assert "enter a weather question" in result["reply"].lower()


def test_gemini_mcp_function_calling_mocked(monkeypatch):
    """Verify Gemini tool schema conversion and MCP tool execution loop with mocked Gemini."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake_gemini_key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    mock_fc = MagicMock()
    mock_fc.name = "get_current_weather"
    mock_fc.args = {"city": ""}

    first_response = MagicMock()
    first_response.function_calls = [mock_fc]
    first_candidate = MagicMock()
    first_candidate.content = mcp_client.types.Content(
        role="model",
        parts=[mcp_client.types.Part.from_text(text="Calling weather tool...")],
    )
    first_response.candidates = [first_candidate]

    second_response = MagicMock()
    second_response.function_calls = []
    second_response.text = "Please provide a valid city name."

    mock_models = MagicMock()
    mock_models.generate_content.side_effect = [first_response, second_response]
    mock_genai_client = MagicMock()
    mock_genai_client.models = mock_models

    with patch("mcp_client.genai.Client", return_value=mock_genai_client):
        result = asyncio.run(mcp_client.run_weather_query("What is the weather?"))

    assert result["error"] is None
    assert "valid city name" in result["reply"].lower()
    assert len(result["tool_calls"]) == 1
    assert result["tool_calls"][0]["name"] == "get_current_weather"
    assert "error" in result["tool_calls"][0]["response"]

