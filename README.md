# 🌤️ AI Weather Agent

An interactive, AI-powered weather chatbot built with **Python**, **Google Gemini (`google-genai`)**, **Model Context Protocol (MCP / FastMCP)**, **Streamlit**, and the **OpenWeatherMap REST API**.

The agent understands natural language weather questions, dynamically discovers weather tools exposed by a FastMCP server over `stdio`, lets Gemini choose and invoke the right tools via function calling, and responds with clear, conversational answers and live weather metric cards.

---

## ✨ Features

- **Natural Language Understanding**: Ask questions like *"Will it rain tomorrow in Bangalore?"* or *"Should I carry an umbrella in Delhi?"*
- **Real MCP Architecture**: Genuine `stdio` client-server communication between `mcp_client.py` and `weather_server.py` using `ClientSession`, `list_tools()`, and `call_tool()`.
- **Dynamic Tool Discovery**: Gemini receives tool schemas discovered at runtime—no hardcoded `if-else` routing or keyword matching.
- **Multi-Turn Context**: Handles follow-up questions like *"What about tomorrow?"* using session-based chat history.
- **Clean Streamlit UI**: Blue-and-white weather-themed chat interface with metric cards, example questions, a Clear Chat button, and an expandable MCP tool inspector.
- **Robust Error Handling**: Gracefully handles invalid cities, missing/invalid API keys, timeouts, rate limits, and network issues without ever leaking secrets.

---

## 🛠️ Technology Stack

- **Python 3.11+**
- **Google Gemini API** (`google-genai` SDK, configurable Flash model)
- **Model Context Protocol (`mcp`)** & **FastMCP** (`mcp.server.fastmcp`)
- **Streamlit** (Chat UI & session state)
- **HTTPX** (Async HTTP requests to OpenWeatherMap)
- **Python-dotenv** (Environment variable management)
- **Pytest** (Automated unit & integration tests)

---

## 🏗️ Architecture

```mermaid
flowchart TD
    U[User] --> S[Streamlit Chat Interface - app.py]
    S --> G[Google Gemini LLM - mcp_client.py]
    G <-->|list_tools & call_tool via stdio| M[MCP ClientSession]
    M <-->|JSON-RPC over stdio| F[FastMCP Server - weather_server.py]
    F --> W[OpenWeatherMap Client - weather_api.py]
    W -->|HTTPS GET| O[OpenWeatherMap REST API]
    O -->|JSON Response| W
    W --> F
    F --> M
    M --> G
    G -->|Conversational Answer + Metrics| S
    S --> U
```

---

## 🔌 What Is MCP (Model Context Protocol)?

**Model Context Protocol (MCP)** is an open standard that lets AI applications connect to external tools and data sources in a standardized way.

Instead of hardcoding API functions directly inside the LLM app:
1. A **Server** (`weather_server.py`) exposes capabilities as MCP tools using `@mcp.tool()`.
2. A **Client** (`mcp_client.py`) connects to the server over a transport (here, `stdio`), calls `list_tools()` to discover what tools exist and what arguments they accept, and calls `call_tool(name, args)` when a tool needs to run.

---

## 🤖 How LLM Tool Calling Works

1. The MCP client converts each discovered MCP tool's JSON schema into a Gemini `FunctionDeclaration`.
2. When you ask *"Compare the weather in Chennai and Mumbai"*, Gemini reads the available tool descriptions and decides to call `compare_weather(city1="Chennai", city2="Mumbai")` (or `get_current_weather` twice).
3. The MCP client executes that tool on the FastMCP server, receives the structured JSON result, and sends it back to Gemini.
4. Gemini reads the real weather data and writes a natural, human-readable response.

---

## 📁 Project Structure

```text
ai-weather-agent/
├── app.py               # Streamlit chat UI, metric cards, and session state
├── mcp_client.py        # Gemini integration, MCP stdio client, and tool-calling loop
├── weather_server.py    # FastMCP server exposing weather tools
├── weather_api.py       # OpenWeatherMap HTTPX requests, JSON parsing, error handling
├── requirements.txt     # Project dependencies
├── .env.example         # Template for required environment variables
├── .gitignore           # Excludes .env, venv, and cache files
├── README.md            # Project documentation
└── tests/
    └── test_weather.py  # Automated tests with mocked API responses & real MCP stdio tests
```

---

## 🚀 Installation & Setup

### 1. Clone the Repository
```bash
git clone <your-repo-url>
cd ai-weather-agent
```

### 2. Create a Virtual Environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Obtain API Keys
1. **Google Gemini API Key**:
   - Visit [Google AI Studio](https://aistudio.google.com/apikey) and sign in with your Google account.
   - Click **Create API key** and copy the generated key.
2. **OpenWeatherMap API Key**:
   - Sign up for a free account at [OpenWeatherMap](https://openweathermap.org/api).
   - Go to **My API keys** in your profile and copy your API key (note: new keys can take a few minutes to activate).

### 5. Configure Environment Variables
Copy `.env.example` to `.env` and add your keys:

```bash
cp .env.example .env
```

Edit `.env`:
```env
GEMINI_API_KEY=your_gemini_api_key
WEATHER_API_KEY=your_openweathermap_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

---

## ▶️ Running the Application

```bash
streamlit run app.py
```

Open the local URL shown in your terminal (typically `http://localhost:8501`).

---

## 💬 Example Queries

- *"What is the weather in Hyderabad?"*
- *"Will it rain tomorrow in Bangalore?"*
- *"Compare the weather in Chennai and Mumbai."*
- *"Should I carry an umbrella in Delhi tomorrow?"*
- *"What is the weather forecast for Pune for the next 5 days?"*
- *"What should I wear in London today?"*
- *"Which city is colder, Hyderabad or Bangalore?"*
- *"Is tomorrow suitable for playing cricket in Hyderabad?"*
- *"What about tomorrow?"* *(follow-up question)*

---

## 🧪 Running Tests

```bash
pytest -v
```

---

## 🛠️ Troubleshooting

- **`Invalid OpenWeatherMap API key` (401)**: Newly created OpenWeatherMap free-tier keys can take 10–30 minutes to activate. Double-check `.env` has no extra spaces.
- **`Gemini API authentication failed`**: Verify `GEMINI_API_KEY` in `.env` and ensure `GEMINI_MODEL` is a supported model such as `gemini-3.5-flash-lite`.
- **Streamlit `ModuleNotFoundError`**: Make sure your virtual environment is activated and you ran `pip install -r requirements.txt`.

---

## 🔮 Future Enhancements

- Add 5-day temperature trend charts in Streamlit using the forecast data.
- Support air quality index (AQI) and UV index MCP tools.
- Add voice input/output or multi-language weather summaries.
