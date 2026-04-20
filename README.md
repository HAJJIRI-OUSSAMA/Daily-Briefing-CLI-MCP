# Daily Briefing CLI

Daily Briefing CLI is a hands-on MCP project that generates a daily summary by combining weather + calendar context.

It is built to be **free by default**:

- `BRIEFING_MODE=offline` (no AI key required)
- `WEATHER_PROVIDER=open-meteo` (no weather API key required)
- calendar comes from local `.ics` file

You can still enable Gemini mode later if you want model-generated wording.

## What To Say If Someone Asks "How Does MCP Work In This App?"

Use this short answer:

"This app is an MCP client that connects to two MCP servers over stdio. One server exposes weather tools, the other exposes calendar tools. The client discovers tools via MCP, calls them with structured inputs, gets structured outputs, then produces the final daily briefing either with Gemini or an offline summarizer fallback."

## Architecture At A Glance

```
User CLI command
   |
   v
MCP Client / Orchestrator (briefing_client.py)
   |                              |
   | stdio MCP session            | stdio MCP session
   v                              v
Weather MCP Server            Calendar MCP Server
(weather_server.py)           (calendar_server.py)
   |                              |
   | provider call                | provider call
   v                              v
Open-Meteo or OpenWeather      Local .ics parser

Then:
- offline mode: rule-based summary
- gemini mode: model tool-calling loop + auto fallback if quota/key fails
```

## Step-By-Step Runtime Flow

1. CLI starts in `src/briefing_cli/main.py`.
2. Settings load from `.env` in `src/briefing_cli/config.py`.
3. Orchestrator creates two MCP stdio sessions in `src/briefing_cli/client/briefing_client.py`.
4. Client calls MCP `list_tools` on both servers (capability discovery).
5. Client calls tools:
   - weather: `get_current_weather`, `get_forecast`
   - calendar: `get_today_events_safe`
6. MCP servers execute provider logic and return JSON payloads.
7. Client combines results:
   - in `offline` mode -> deterministic summary builder
   - in `gemini` mode -> model-generated summary, with fallback on error
8. CLI prints final briefing panel.

## MCP Concepts Mapped To Real Files

### 1) Server

Servers are standalone MCP processes exposing capabilities.

- `src/briefing_cli/mcp_servers/weather_server.py`
- `src/briefing_cli/mcp_servers/calendar_server.py`

### 2) Client

The MCP host/client process manages server sessions and tool invocation.

- `src/briefing_cli/client/briefing_client.py`

### 3) Tool

Tools are callable RPC-like operations with typed inputs/outputs.

- weather tools: `get_current_weather`, `get_forecast`
- calendar tools: `get_today_events`, `get_today_events_safe`

### 4) Transport

This app uses MCP stdio transport (local subprocess communication).

- setup in `StdioServerParameters` + `stdio_client`
- implementation in `src/briefing_cli/client/briefing_client.py`

### 5) Tool-Call Handler

Model/offline decisions are translated into MCP tool calls and dispatched.

- `_execute_tool_call` in `src/briefing_cli/client/briefing_client.py`

## Free Mode (Recommended)

With `.env`:

```
BRIEFING_MODE=offline
WEATHER_PROVIDER=open-meteo
```

Run:

```powershell
python -m briefing_cli.main --date 2026-04-20 --ics "./data/calendar.ics" --show-meta
```

No paid service required.

## Optional Gemini Mode

If you want model-generated writing and your free-tier quota is available:

1. Set:
   - `BRIEFING_MODE=gemini`
   - `GEMINI_API_KEY=...`
   - `GEMINI_MODEL=gemini-2.0-flash`
2. Run the same command.

If Gemini fails (quota/key), the app automatically falls back to offline mode.

## Install

### Option A: uv

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
Set-Location "c:\Users\dell\Desktop\Desktop Files\ProProject\MCP_projects\Daily Briefing CLI"
uv venv
uv sync
Copy-Item .env.example .env
```

### Option B: pip

```powershell
Set-Location "c:\Users\dell\Desktop\Desktop Files\ProProject\MCP_projects\Daily Briefing CLI"
python -m pip install -e .
Copy-Item .env.example .env
```

## Test Servers Individually

### Weather server

```powershell
python -m mcp dev src/briefing_cli/mcp_servers/weather_server.py
```

Try tools:

- `get_current_weather`
- `get_forecast`

### Calendar server

```powershell
python -m mcp dev src/briefing_cli/mcp_servers/calendar_server.py
```

Try tools:

- `get_today_events`
- `get_today_events_safe`

## Troubleshooting

1. `Invalid timezone`
   - Use valid IANA names like `Africa/Casablanca`.

2. `City not found`
   - Use a more specific city value like `Casablanca,MA`.

3. Gemini quota/key errors
   - Keep `BRIEFING_MODE=offline` for fully free usage.

4. OpenWeather key errors
   - Use `WEATHER_PROVIDER=open-meteo` to avoid key dependency.
