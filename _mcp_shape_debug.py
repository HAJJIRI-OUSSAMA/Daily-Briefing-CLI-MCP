import asyncio
import os
import sys
from contextlib import AsyncExitStack
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

async def main():
    env = os.environ.copy()
    weather_params = StdioServerParameters(command=sys.executable, args=["-m", "briefing_cli.mcp_servers.weather_server"], env=env)
    calendar_params = StdioServerParameters(command=sys.executable, args=["-m", "briefing_cli.mcp_servers.calendar_server"], env=env)

    async with AsyncExitStack() as stack:
        wr, ww = await stack.enter_async_context(stdio_client(weather_params))
        cr, cw = await stack.enter_async_context(stdio_client(calendar_params))
        ws = await stack.enter_async_context(ClientSession(wr, ww))
        cs = await stack.enter_async_context(ClientSession(cr, cw))
        await ws.initialize(); await cs.initialize()
        w = await ws.call_tool("get_current_weather", {"city": "New York"})
        f = await ws.call_tool("get_forecast", {"city": "New York", "hours_ahead": 12})
        e = await cs.call_tool("get_today_events_safe", {"date_iso": "2026-04-20", "timezone_name": "America/New_York", "ics_path": "./data/calendar.ics"})
        print("weather_result=", w.model_dump())
        print("forecast_result=", f.model_dump())
        print("events_result=", e.model_dump())

asyncio.run(main())
