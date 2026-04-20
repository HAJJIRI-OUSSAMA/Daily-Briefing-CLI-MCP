"""Gemini + MCP client orchestration for the Daily Briefing CLI."""

from __future__ import annotations

import json
import os
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from briefing_cli.config import Settings, load_settings
from briefing_cli.models.briefing import BriefingResult
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from openai import AsyncOpenAI, OpenAIError

SYSTEM_PROMPT = (
    "You are a daily briefing assistant. "
    "Always gather weather and calendar context using available tools before finalizing. "
    "Then produce a short briefing that combines weather timing with schedule timing and ends with one practical recommendation."
)

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


@dataclass(slots=True)
class _ConnectedServers:
    weather: ClientSession
    calendar: ClientSession


class DailyBriefingClient:
    """Coordinates MCP servers and Gemini to produce one morning briefing."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or load_settings()
        self.llm: AsyncOpenAI | None = None
        if self.settings.gemini_api_key:
            self.llm = AsyncOpenAI(
                api_key=self.settings.gemini_api_key,
                base_url=GEMINI_OPENAI_BASE_URL,
            )

    async def generate_briefing(
        self,
        city: str | None = None,
        target_date: str | None = None,
        timezone_name: str | None = None,
        ics_path: Path | None = None,
    ) -> BriefingResult:
        resolved_city = city or self.settings.city
        resolved_date = target_date or date.today().isoformat()
        resolved_timezone = timezone_name or self.settings.timezone
        resolved_ics = str(ics_path or self.settings.ics_file_path)
        result_model = self.settings.gemini_model

        user_prompt = self._build_user_prompt(
            city=resolved_city,
            target_date=resolved_date,
            timezone_name=resolved_timezone,
            ics_path=resolved_ics,
        )

        async with AsyncExitStack() as stack:
            servers = await self._connect_servers(stack)
            tool_specs, tool_router = await self._discover_tools(servers)
            if self.settings.briefing_mode == "offline":
                summary, tool_calls = await self._run_fallback_summary(
                    city=resolved_city,
                    target_date=resolved_date,
                    timezone_name=resolved_timezone,
                    ics_path=resolved_ics,
                    tool_router=tool_router,
                    llm_error="Offline mode is enabled by BRIEFING_MODE.",
                )
                result_model = "offline-rule-based"
            elif self.llm is None:
                summary, tool_calls = await self._run_fallback_summary(
                    city=resolved_city,
                    target_date=resolved_date,
                    timezone_name=resolved_timezone,
                    ics_path=resolved_ics,
                    tool_router=tool_router,
                    llm_error="GEMINI_API_KEY is not configured.",
                )
                result_model = f"{self.settings.gemini_model} (fallback)"
            else:
                try:
                    summary, tool_calls = await self._run_tool_loop(
                        user_prompt=user_prompt,
                        tool_specs=tool_specs,
                        tool_router=tool_router,
                    )
                except OpenAIError as exc:
                    summary, tool_calls = await self._run_fallback_summary(
                        city=resolved_city,
                        target_date=resolved_date,
                        timezone_name=resolved_timezone,
                        ics_path=resolved_ics,
                        tool_router=tool_router,
                        llm_error=str(exc),
                    )
                    result_model = f"{self.settings.gemini_model} (fallback)"

        return BriefingResult(
            city=resolved_city,
            date=resolved_date,
            timezone=resolved_timezone,
            model=result_model,
            tool_calls=tool_calls,
            summary=summary,
        )

    # MCP Concept: Transport Setup
    # MCP servers are separate processes, and stdio is the local transport that carries MCP messages.
    # This setup creates one stdio transport per server so the client can open protocol sessions.
    async def _connect_servers(self, stack: AsyncExitStack) -> _ConnectedServers:
        env = os.environ.copy()

        weather_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "briefing_cli.mcp_servers.weather_server"],
            env=env,
        )
        calendar_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "briefing_cli.mcp_servers.calendar_server"],
            env=env,
        )

        weather_read, weather_write = await stack.enter_async_context(stdio_client(weather_params))
        calendar_read, calendar_write = await stack.enter_async_context(stdio_client(calendar_params))

        # MCP Concept: Client Session Initialization
        # A ClientSession is the protocol state machine on the client side.
        # Initialization performs the MCP handshake so tools/resources become discoverable.
        weather_session = await stack.enter_async_context(ClientSession(weather_read, weather_write))
        calendar_session = await stack.enter_async_context(ClientSession(calendar_read, calendar_write))
        await weather_session.initialize()
        await calendar_session.initialize()

        return _ConnectedServers(weather=weather_session, calendar=calendar_session)

    # MCP Concept: Capability Discovery
    # list_tools is an MCP capability discovery call; it tells the client what each server can do.
    # The discovered schemas are translated into OpenAI-compatible tool schemas so Gemini can invoke them.
    async def _discover_tools(
        self,
        servers: _ConnectedServers,
    ) -> tuple[list[dict[str, Any]], dict[str, ClientSession]]:
        tool_specs: list[dict[str, Any]] = []
        tool_router: dict[str, ClientSession] = {}

        for server_name, session in (
            ("weather", servers.weather),
            ("calendar", servers.calendar),
        ):
            listed = await session.list_tools()
            for tool in listed.tools:
                input_schema = getattr(tool, "inputSchema", None) or getattr(
                    tool,
                    "input_schema",
                    {"type": "object", "properties": {}},
                )
                tool_specs.append(
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": f"{server_name} server: {tool.description or ''}".strip(),
                            "parameters": input_schema,
                        },
                    }
                )
                tool_router[tool.name] = session

        return tool_specs, tool_router

    async def _run_tool_loop(
        self,
        user_prompt: str,
        tool_specs: list[dict[str, Any]],
        tool_router: dict[str, ClientSession],
    ) -> tuple[str, int]:
        if self.llm is None:
            raise RuntimeError("Gemini client is not configured.")

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
        tool_calls = 0

        for _ in range(8):
            response = await self.llm.chat.completions.create(
                model=self.settings.gemini_model,
                max_tokens=900,
                temperature=0.2,
                tools=tool_specs,
                tool_choice="auto",
                messages=messages,
            )

            choice = response.choices[0].message
            assistant_message: dict[str, Any] = {
                "role": "assistant",
                "content": choice.content or "",
            }
            if choice.tool_calls:
                assistant_message["tool_calls"] = [
                    {
                        "id": tool_call.id,
                        "type": tool_call.type,
                        "function": {
                            "name": tool_call.function.name,
                            "arguments": tool_call.function.arguments,
                        },
                    }
                    for tool_call in choice.tool_calls
                ]
            messages.append(assistant_message)

            if not choice.tool_calls:
                summary = (choice.content or "").strip()
                if not summary:
                    raise RuntimeError("Gemini returned an empty response.")
                return summary, tool_calls

            for tool_call in choice.tool_calls:
                tool_calls += 1
                try:
                    tool_input = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError:
                    tool_input = {}
                    payload = {
                        "error": (
                            "Model produced invalid JSON tool arguments "
                            f"for {tool_call.function.name}."
                        )
                    }
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "name": tool_call.function.name,
                            "content": json.dumps(payload, ensure_ascii=True),
                        }
                    )
                    continue

                payload, is_error = await self._execute_tool_call(
                    tool_name=tool_call.function.name,
                    tool_input=tool_input,
                    tool_router=tool_router,
                )
                if is_error and "error" not in payload:
                    payload["error"] = "Tool call failed."
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": tool_call.function.name,
                        "content": json.dumps(payload, ensure_ascii=True),
                    }
                )

        raise RuntimeError("Tool loop exceeded maximum turns without a final answer.")

    async def _run_fallback_summary(
        self,
        city: str,
        target_date: str,
        timezone_name: str,
        ics_path: str,
        tool_router: dict[str, ClientSession],
        llm_error: str,
    ) -> tuple[str, int]:
        tool_calls = 0

        current_payload, current_is_error = await self._execute_tool_call(
            tool_name="get_current_weather",
            tool_input={"city": city},
            tool_router=tool_router,
        )
        tool_calls += 1

        forecast_payload, forecast_is_error = await self._execute_tool_call(
            tool_name="get_forecast",
            tool_input={"city": city, "hours_ahead": 24},
            tool_router=tool_router,
        )
        tool_calls += 1

        events_payload, events_is_error = await self._execute_tool_call(
            tool_name="get_today_events_safe",
            tool_input={
                "date_iso": target_date,
                "timezone_name": timezone_name,
                "ics_path": ics_path,
            },
            tool_router=tool_router,
        )
        tool_calls += 1

        current_data = self._decode_tool_json(current_payload)
        forecast_data = self._decode_tool_json(forecast_payload)
        events_data = self._decode_tool_json(events_payload)

        summary = self._compose_fallback_summary(
            city=city,
            target_date=target_date,
            llm_error=llm_error,
            current_data=current_data,
            current_is_error=current_is_error,
            forecast_data=forecast_data,
            forecast_is_error=forecast_is_error,
            events_data=events_data,
            events_is_error=events_is_error,
        )
        return summary, tool_calls

    @staticmethod
    def _decode_tool_json(payload: dict[str, Any]) -> dict[str, Any]:
        structured = payload.get("structuredContent")
        if isinstance(structured, dict):
            return structured

        content = payload.get("content")
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and "text" in item:
                    text = str(item["text"]).strip()
                    try:
                        decoded = json.loads(text)
                        if isinstance(decoded, dict):
                            return decoded
                    except json.JSONDecodeError:
                        return {"message": text}

        return payload if isinstance(payload, dict) else {"message": str(payload)}

    @staticmethod
    def _temperature_unit(units: str) -> str:
        return {"metric": "C", "imperial": "F", "standard": "K"}.get(units, "")

    @staticmethod
    def _short_error(message: str) -> str:
        lowered = message.lower()
        if "offline mode" in lowered:
            return "offline briefing mode is enabled"
        if "429" in message or "quota" in lowered:
            return "Gemini free-tier quota is exceeded or not enabled for this project"
        if "401" in message or "invalid api key" in lowered:
            return "API key is invalid or not active yet"
        first_line = message.splitlines()[0].strip() if message else "Unknown error"
        return first_line[:140]

    def _compose_fallback_summary(
        self,
        city: str,
        target_date: str,
        llm_error: str,
        current_data: dict[str, Any],
        current_is_error: bool,
        forecast_data: dict[str, Any],
        forecast_is_error: bool,
        events_data: dict[str, Any],
        events_is_error: bool,
    ) -> str:
        lines: list[str] = []

        normalized_llm_error = self._short_error(llm_error)
        lines.append(
            "AI fallback mode is active because the Gemini request failed "
            f"({normalized_llm_error})."
        )
        lines.append(f"Daily briefing for {city} on {target_date}:")

        if current_is_error:
            weather_error = current_data.get("error") or current_data.get("message") or "Unknown error"
            lines.append(
                "Current weather is unavailable right now "
                f"({self._short_error(str(weather_error))})."
            )
        else:
            units = self._temperature_unit(str(current_data.get("units", "metric")))
            temp = current_data.get("temperature", "?")
            desc = current_data.get("description", "weather conditions")
            lines.append(f"Current weather is {desc} at {temp} degrees {units}.")

        rain_warning = ""
        if forecast_is_error:
            forecast_error = forecast_data.get("error") or forecast_data.get("message") or "Unknown error"
            lines.append(
                f"Forecast data is unavailable ({self._short_error(str(forecast_error))})."
            )
        else:
            hourly = forecast_data.get("hourly", [])
            if isinstance(hourly, list) and hourly:
                peak = max(hourly, key=lambda point: float(point.get("precipitation_probability", 0.0)))
                peak_pop = float(peak.get("precipitation_probability", 0.0))
                peak_time = str(peak.get("timestamp_local", ""))[11:16] if peak.get("timestamp_local") else "later"
                min_temp = forecast_data.get("min_temperature", "?")
                max_temp = forecast_data.get("max_temperature", "?")
                lines.append(
                    f"Temperatures should range from {min_temp} to {max_temp} today, "
                    f"with peak rain chance around {peak_time} at {int(peak_pop * 100)}%."
                )
                if peak_pop >= 0.5:
                    rain_warning = "Rain is likely."
            else:
                lines.append("No hourly forecast points were available for the requested window.")

        event_count = 0
        first_event_time = ""
        if events_is_error:
            schedule_error = events_data.get("error") or events_data.get("message") or "Unknown error"
            lines.append(
                "Calendar events are unavailable right now "
                f"({self._short_error(str(schedule_error))})."
            )
        else:
            events = events_data.get("events", [])
            if isinstance(events, list):
                event_count = len(events)
                if event_count:
                    first_event = events[0]
                    first_event_time = str(first_event.get("start_local", ""))[11:16]
                    lines.append(
                        f"You have {event_count} event(s) today; first is "
                        f"{first_event.get('title', 'Untitled event')} at {first_event_time}."
                    )
                else:
                    lines.append("No events are scheduled in the local ICS file for today.")

        if rain_warning and event_count:
            lines.append(
                f"Recommendation: {rain_warning} Since you have meetings today, bring an umbrella when heading out."
            )
        elif event_count:
            lines.append("Recommendation: keep your calendar open and add a 10-minute buffer before your first meeting.")
        else:
            lines.append("Recommendation: use the open schedule to plan one focused work block while weather is favorable.")

        return " ".join(lines)

    # MCP Concept: Tool Call Handler
    # This is the MCP invocation bridge that receives model tool requests and dispatches them to MCP servers.
    # It enforces the protocol pattern: tool name + arguments -> call_tool -> structured tool_result payload.
    async def _execute_tool_call(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        tool_router: dict[str, ClientSession],
    ) -> tuple[dict[str, Any], bool]:
        session = tool_router.get(tool_name)
        if session is None:
            return {"error": f"Unknown tool requested by model: {tool_name}"}, True

        try:
            result = await session.call_tool(tool_name, tool_input)
        except Exception as exc:  # pragma: no cover - network/process failures
            return {"error": f"Tool call failed: {exc}"}, True

        payload = self._serialize_tool_result(result)
        decoded_payload = self._decode_tool_json(payload)
        is_error = bool(
            payload.get("isError", False)
            or payload.get("is_error", False)
            or decoded_payload.get("error")
        )
        return payload, is_error

    @staticmethod
    def _serialize_tool_result(result: Any) -> dict[str, Any]:
        if hasattr(result, "model_dump"):
            payload = result.model_dump()
        elif isinstance(result, dict):
            payload = result
        else:
            payload = {"value": str(result)}

        if "content" in payload and isinstance(payload["content"], list):
            normalized_content: list[Any] = []
            for item in payload["content"]:
                if hasattr(item, "model_dump"):
                    dumped = item.model_dump()
                    if dumped.get("type") == "text" and "text" in dumped:
                        normalized_content.append(dumped["text"])
                    else:
                        normalized_content.append(dumped)
                else:
                    normalized_content.append(item)
            payload["content"] = normalized_content

        return payload

    @staticmethod
    def _build_user_prompt(
        city: str,
        target_date: str,
        timezone_name: str,
        ics_path: str,
    ) -> str:
        return (
            "Create a daily briefing using tools before answering.\n"
            f"Date: {target_date}\n"
            f"City: {city}\n"
            f"Timezone: {timezone_name}\n"
            f"ICS path: {ics_path}\n"
            "Required behavior:\n"
            "1) Call get_current_weather and get_forecast for the city.\n"
            "2) Call get_today_events_safe for the date/timezone/ics path.\n"
            "3) Write 3-5 sentences that connect weather timing with event timing.\n"
            "4) Include one concrete recommendation.\n"
        )
