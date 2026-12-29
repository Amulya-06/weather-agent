"""Streamlit web interface for the AI Weather Agent chatbot."""

from __future__ import annotations

from typing import Any

import streamlit as st

from mcp_client import ask_weather_agent, get_available_tools

EXAMPLE_QUERIES = [
    "What is the weather in Hyderabad?",
    "Will it rain tomorrow in Bangalore?",
    "Compare the weather in Chennai and Mumbai.",
    "Should I carry an umbrella in Delhi tomorrow?",
    "What is the weather forecast for Pune for the next 5 days?",
    "What should I wear in London today?",
    "Which city is colder, Hyderabad or Bangalore?",
    "Is tomorrow suitable for playing cricket in Hyderabad?",
]

st.set_page_config(
    page_title="AI Weather Agent",
    page_icon="🌤️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Professional blue-and-white weather-themed styling
st.markdown(
    """
    <style>
    .stApp {
        background-color: #f8fbff;
        color: #0f172a;
    }
    .weather-header {
        background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%);
        color: #ffffff;
        padding: 1.25rem 1.5rem;
        border-radius: 14px;
        margin-bottom: 1.25rem;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.15);
    }
    .weather-header h1 {
        margin: 0;
        font-size: 1.9rem;
        font-weight: 700;
        color: #ffffff;
    }
    .weather-header p {
        margin: 0.35rem 0 0 0;
        font-size: 1.05rem;
        color: #e0f2fe;
    }
    div[data-testid="stChatMessage"] {
        background-color: #ffffff;
        border: 1px solid #dbeafe;
        border-radius: 12px;
        padding: 0.95rem 1.15rem;
        margin-bottom: 0.65rem;
        color: #0f172a;
        box-shadow: 0 1px 4px rgba(37, 99, 235, 0.05);
    }
    div[data-testid="stChatMessage"] p,
    div[data-testid="stChatMessage"] li,
    div[data-testid="stChatMessage"] span,
    div[data-testid="stChatMessage"] div[data-testid="stMarkdownContainer"] {
        color: #0f172a !important;
        font-size: 1.08rem !important;
        line-height: 1.6 !important;
    }
    div[data-testid="stCaptionContainer"] p {
        color: #334155 !important;
        font-size: 0.98rem !important;
    }
    div[data-testid="stMetric"] {
        background-color: #f0f9ff;
        border: 1px solid #bae6fd;
        border-radius: 10px;
        padding: 0.75rem 1rem;
        box-shadow: 0 1px 4px rgba(37, 99, 235, 0.06);
    }
    div[data-testid="stMetric"] label,
    div[data-testid="stMetricValue"] {
        color: #0f172a !important;
    }
    div[data-testid="stChatInput"] {
        background-color: #1e3a8a !important;
        border: 1px solid #3b82f6 !important;
        border-radius: 12px !important;
    }
    div[data-testid="stChatInput"] textarea {
        color: #ffffff !important;
        font-weight: 700 !important;
        font-size: 1.08rem !important;
        caret-color: #ffffff !important;
    }
    div[data-testid="stChatInput"] textarea::placeholder {
        color: #e0f2fe !important;
        font-weight: 600 !important;
        font-size: 1.05rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_session_state() -> None:
    """Initialize Streamlit session state variables."""
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": (
                    "Hello! I'm **AI Weather Agent** 🌤️. Ask me about current weather, "
                    "5-day forecasts, rain chances, or compare weather between cities!"
                ),
                "tool_calls": [],
                "weather_metrics": [],
            }
        ]
    if "mcp_tools" not in st.session_state:
        st.session_state.mcp_tools = get_available_tools()
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = None


def _render_weather_metrics(metrics_list: list[dict[str, Any]]) -> None:
    """Render clean metric cards for current weather data."""
    if not metrics_list:
        return

    for city_weather in metrics_list:
        city_name = city_weather.get("city", "Unknown")
        country = city_weather.get("country", "")
        label = f"{city_name}, {country}".strip(", ")
        condition = city_weather.get("description", "")
        local_time = city_weather.get("local_time", "")

        st.caption(f"📍 **{label}** — {condition} | 🕒 {local_time}")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("🌡️ Temperature", f"{city_weather.get('temperature_c', '--')} °C")
        col2.metric("🤔 Feels Like", f"{city_weather.get('feels_like_c', '--')} °C")
        col3.metric("💧 Humidity", f"{city_weather.get('humidity_percent', '--')}%")
        col4.metric("💨 Wind Speed", f"{city_weather.get('wind_speed_mps', '--')} m/s")


def _render_tool_calls(tool_calls: list[dict[str, Any]]) -> None:
    """Render an expandable inspector showing MCP tools called and their sanitized responses."""
    if not tool_calls:
        return

    with st.expander("🔍 MCP Tool Call Details", expanded=False):
        for idx, call in enumerate(tool_calls, start=1):
            st.markdown(f"**{idx}. Tool:** `{call.get('name', 'unknown')}`")
            st.markdown("**Arguments:**")
            st.json(call.get("arguments", {}))
            st.markdown("**Sanitized Response:**")
            st.json(call.get("response", {}))


def _render_sidebar() -> bool:
    """Render the sidebar with controls, discovered MCP tools, and example queries."""
    with st.sidebar:
        st.header("⚙️ Controls")
        if st.button("🗑️ Clear Chat", use_container_width=True):
            st.session_state.messages = [
                {
                    "role": "assistant",
                    "content": "Chat cleared! Ask me anything about the weather 🌤️.",
                    "tool_calls": [],
                    "weather_metrics": [],
                }
            ]
            st.rerun()

        show_mcp_details = st.toggle("Show MCP tool details", value=True)

        st.divider()
        st.subheader("🧰 Available MCP Tools")
        tools = st.session_state.mcp_tools
        if tools:
            for tool in tools:
                first_line = tool["description"].splitlines()[0] if tool["description"] else ""
                st.markdown(f"- **`{tool['name']}`**: {first_line}")
        else:
            st.info("MCP tools will be discovered automatically when you send a query.")

        st.divider()
        st.subheader("💡 Example Questions")
        for query in EXAMPLE_QUERIES:
            if st.button(query, key=f"example_{query}", use_container_width=True):
                st.session_state.pending_prompt = query

    return show_mcp_details


def _handle_user_prompt(prompt: str, show_mcp_details: bool) -> None:
    """Send the user prompt to the MCP + Gemini agent and display the response."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        st.warning("Please type a weather question before sending.")
        return

    # Build lightweight conversation history from prior messages
    history = [
        {"role": msg["role"], "content": msg["content"]}
        for msg in st.session_state.messages
    ]

    st.session_state.messages.append(
        {
            "role": "user",
            "content": clean_prompt,
            "tool_calls": [],
            "weather_metrics": [],
        }
    )

    with st.chat_message("user", avatar="🧑"):
        st.markdown(clean_prompt)

    with st.chat_message("assistant", avatar="🌤️"):
        with st.spinner("Fetching live weather via MCP & Gemini..."):
            result = ask_weather_agent(clean_prompt, chat_history=history)

        reply = result.get("reply", "")
        tool_calls = result.get("tool_calls", [])
        weather_metrics = result.get("weather_metrics", [])
        error = result.get("error")

        if error:
            st.error(reply)
        else:
            _render_weather_metrics(weather_metrics)
            st.markdown(reply)

        if show_mcp_details and tool_calls:
            _render_tool_calls(tool_calls)

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": reply,
            "tool_calls": tool_calls,
            "weather_metrics": weather_metrics,
        }
    )


def main() -> None:
    """Main entry point for the Streamlit AI Weather Agent app."""
    _init_session_state()
    show_mcp_details = _render_sidebar()

    st.markdown(
        """
        <div class="weather-header">
            <h1>🌤️ AI Weather Agent</h1>
            <p>Powered by Google Gemini, Model Context Protocol (FastMCP), and OpenWeatherMap</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Display existing chat history
    for msg in st.session_state.messages:
        avatar = "🧑" if msg["role"] == "user" else "🌤️"
        with st.chat_message(msg["role"], avatar=avatar):
            if msg["role"] == "assistant":
                _render_weather_metrics(msg.get("weather_metrics", []))
            st.markdown(msg["content"])
            if msg["role"] == "assistant" and show_mcp_details:
                _render_tool_calls(msg.get("tool_calls", []))

    # Handle example button click or chat input
    user_input = st.chat_input("Ask about current weather, forecasts, or compare cities...")
    prompt_to_run = st.session_state.pending_prompt or user_input
    if st.session_state.pending_prompt:
        st.session_state.pending_prompt = None

    if prompt_to_run is not None:
        _handle_user_prompt(prompt_to_run, show_mcp_details)


if __name__ == "__main__":
    main()
