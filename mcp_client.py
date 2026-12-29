"""MCP client and Google Gemini integration for dynamic tool discovery and function calling."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

SERVER_SCRIPT = Path(__file__).with_name("weather_server.py")
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
MAX_TOOL_ROUNDS = 5

SYSTEM_INSTRUCTION = """You are AI Weather Agent, a helpful, concise, and accurate weather assistant.

Guidelines:
1. Always use the available MCP weather tools to fetch real-time weather or forecast data.
2. Never invent, guess, or fabricate weather numbers, temperatures, or forecasts.
3. If the user does not specify a city and the city is not clear from recent conversation history, politely ask which city they mean.
4. Use conversation context for follow-up questions (for example, "What about tomorrow?" after discussing a city).
5. You may call multiple tools in one turn or across turns if needed to answer complex questions.
6. Present temperatures in Celsius (°C), wind speed in m/s, and give practical, friendly advice when asked (e.g., whether to carry an umbrella, what to wear, or outdoor activity suitability).
7. If a tool returns an error (such as city not found or API issue), explain it clearly and politely without exposing technical secrets.
"""


def _sanitize_text(text: str) -> str:
    """Remove any accidental API key occurrences from logs or error messages."""
    sanitized = str(text)
    for env_var in ("GEMINI_API_KEY", "WEATHER_API_KEY"):
        secret = os.getenv(env_var, "").strip()
        if secret and secret in sanitized:
            sanitized = sanitized.replace(secret, "***")
    return sanitized


def _unwrap_exception(exc: BaseException) -> BaseException:
    """Recursively unwrap ExceptionGroup / BaseExceptionGroup to get the root cause."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _get_server_params() -> StdioServerParameters:
    """Build stdio server parameters to launch the FastMCP weather server subprocess."""
    return StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_SCRIPT)],
        env=os.environ.copy(),
    )


def _mcp_tools_to_gemini_tool(mcp_tools: list[Any]) -> types.Tool:
    """Convert dynamically discovered MCP tool schemas into a Gemini Tool declaration."""
    declarations: list[types.FunctionDeclaration] = []
    for tool in mcp_tools:
        input_schema = getattr(tool, "inputSchema", None) or {
            "type": "object",
            "properties": {},
        }
        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description or "",
                parameters_json_schema=input_schema,
            )
        )
    return types.Tool(function_declarations=declarations)


def _parse_mcp_tool_result(result: Any) -> Any:
    """Extract JSON or plain text from an MCP CallToolResult."""
    if not getattr(result, "content", None):
        return {"message": "Tool returned no content."}

    text_chunks: list[str] = []
    for block in result.content:
        text = getattr(block, "text", None)
        if text is not None:
            text_chunks.append(text)

    combined = "\n".join(text_chunks).strip()
    if not combined:
        return {"message": "Tool returned empty content."}

    try:
        return json.loads(combined)
    except json.JSONDecodeError:
        return {"text": combined}


def _extract_weather_metrics(tool_response: Any) -> list[dict[str, Any]]:
    """Extract current weather metric dictionaries from a tool response for UI cards."""
    metrics: list[dict[str, Any]] = []
    if not isinstance(tool_response, dict) or "error" in tool_response:
        return metrics

    # Direct get_current_weather result
    if "temperature_c" in tool_response and "humidity_percent" in tool_response:
        metrics.append(tool_response)
        return metrics

    # compare_weather result contains city1 and city2 weather dicts
    for key in ("city1", "city2"):
        city_data = tool_response.get(key)
        if isinstance(city_data, dict) and "temperature_c" in city_data:
            metrics.append(city_data)

    return metrics


def _build_gemini_contents(
    chat_history: list[dict[str, Any]],
    user_message: str,
) -> list[types.Content]:
    """Convert Streamlit chat history and the new user message into Gemini Content objects."""
    contents: list[types.Content] = []
    for msg in chat_history:
        role = msg.get("role", "user")
        text = (msg.get("content") or "").strip()
        if not text:
            continue
        gemini_role = "model" if role == "assistant" else "user"
        contents.append(
            types.Content(
                role=gemini_role,
                parts=[types.Part.from_text(text=text)],
            )
        )

    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
    )
    return contents


async def discover_mcp_tools() -> list[dict[str, str]]:
    """Connect to the FastMCP server via stdio and list all available tools."""
    server_params = _get_server_params()
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_response = await session.list_tools()
            return [
                {
                    "name": tool.name,
                    "description": (tool.description or "").strip(),
                }
                for tool in tools_response.tools
            ]


async def run_weather_query(
    user_message: str,
    chat_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Process a user query using Gemini function calling and real MCP tool execution."""
    clean_message = (user_message or "").strip()
    if not clean_message:
        return {
            "reply": "Please enter a weather question so I can help you.",
            "tool_calls": [],
            "weather_metrics": [],
            "error": None,
        }

    load_dotenv(override=True)
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_api_key or gemini_api_key == "your_gemini_api_key":
        return {
            "reply": "Gemini API key is missing. Please set `GEMINI_API_KEY` in your `.env` file.",
            "tool_calls": [],
            "weather_metrics": [],
            "error": "Missing GEMINI_API_KEY",
        }

    model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    history = chat_history or []
    tool_calls_log: list[dict[str, Any]] = []
    weather_metrics: list[dict[str, Any]] = []

    try:
        server_params = _get_server_params()
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # Dynamically discover tools exposed by the FastMCP server
                tools_response = await session.list_tools()
                gemini_tool = _mcp_tools_to_gemini_tool(tools_response.tools)

                client = genai.Client(api_key=gemini_api_key)
                contents = _build_gemini_contents(history, clean_message)
                config = types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    tools=[gemini_tool],
                    temperature=0.2,
                )

                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model=model_name,
                    contents=contents,
                    config=config,
                )

                # Execute any function calls requested by Gemini via MCP
                for _ in range(MAX_TOOL_ROUNDS):
                    if not response.function_calls:
                        break

                    if response.candidates and response.candidates[0].content:
                        contents.append(response.candidates[0].content)

                    function_response_parts: list[types.Part] = []
                    for fc in response.function_calls:
                        tool_name = fc.name
                        tool_args = dict(fc.args or {})

                        mcp_result = await session.call_tool(tool_name, tool_args)
                        parsed_result = _parse_mcp_tool_result(mcp_result)

                        tool_calls_log.append(
                            {
                                "name": tool_name,
                                "arguments": tool_args,
                                "response": parsed_result,
                            }
                        )
                        weather_metrics.extend(_extract_weather_metrics(parsed_result))

                        function_response_parts.append(
                            types.Part.from_function_response(
                                name=tool_name,
                                response={"result": parsed_result},
                            )
                        )

                    contents.append(
                        types.Content(role="user", parts=function_response_parts)
                    )

                    response = await asyncio.to_thread(
                        client.models.generate_content,
                        model=model_name,
                        contents=contents,
                        config=config,
                    )

                final_text = (response.text or "").strip()
                if not final_text:
                    final_text = "I checked the weather tools, but I could not generate a response. Please try again."

                return {
                    "reply": final_text,
                    "tool_calls": tool_calls_log,
                    "weather_metrics": weather_metrics,
                    "error": None,
                }

    except Exception as exc:
        root_exc = _unwrap_exception(exc)
        safe_error = _sanitize_text(str(root_exc))
        lower_err = safe_error.lower()
        if "connection" in lower_err or "stdio" in lower_err:
            friendly = "Could not connect to the weather MCP server. Please try again."
        elif "api_key" in lower_err or "401" in safe_error or "403" in safe_error:
            friendly = "Gemini API authentication failed. Please verify your `GEMINI_API_KEY` in `.env`."
        elif "404" in safe_error and "model" in lower_err:
            friendly = (
                f"Gemini model `{model_name}` was not found or is no longer supported. "
                "Please update `GEMINI_MODEL` in your `.env` file (e.g., `gemini-3.5-flash-lite`)."
            )
        elif "429" in safe_error or "quota" in lower_err:
            friendly = "Gemini API rate limit or quota exceeded. Please wait a moment and try again."
        else:
            friendly = f"Something went wrong while processing your request: {safe_error}"

        return {
            "reply": friendly,
            "tool_calls": tool_calls_log,
            "weather_metrics": weather_metrics,
            "error": safe_error,
        }


def get_available_tools() -> list[dict[str, str]]:
    """Synchronous wrapper to discover MCP tools for the Streamlit UI."""
    try:
        return asyncio.run(discover_mcp_tools())
    except Exception:
        return []


def ask_weather_agent(
    user_message: str,
    chat_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper to run a weather query from Streamlit."""
    return asyncio.run(run_weather_query(user_message, chat_history))
