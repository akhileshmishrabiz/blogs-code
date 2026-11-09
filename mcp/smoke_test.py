"""Verify the server end to end with a real MCP client.

Usage (mock service must be running):
  python smoke_test.py stdio stages/stage4_write_tools.py
  python smoke_test.py http            # needs: python server.py --http
"""
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client


async def run(session):
    async def tool(name, **args):
        res = await session.call_tool(name, args)
        text = res.content[0].text if res.content else ""
        out = json.loads(text) if text.startswith("{") else {"raw": text, "isError": res.isError}
        print(f"{name}({args}) -> {out}")
        return out

    await session.initialize()
    print("tools:", [t.name for t in (await session.list_tools()).tools])
    await tool("get_status", service="api")
    await tool("get_status", service="db")  # rejected by the schema
    await tool("get_recent_errors", service="api", lines=100000)
    return tool


async def stdio(path):
    params = StdioServerParameters(command=sys.executable, args=[path])
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        tool = await run(s)
        names = [t.name for t in (await s.list_tools()).tools]
        if "restart_service" in names:
            await tool("restart_service", service="worker")
            preview = await tool("restart_service", service="api")
            ok = await tool("restart_service", service="api", approval_token=preview["approval_token"])
            await tool("restart_service", service="api", approval_token=preview["approval_token"])  # replay
            await tool("get_status", service="api")
            await tool("restart_service", service="api")  # healthy now
            await tool("escalate_to_human", summary="test", evidence=["ERROR x token=abc"])


async def http():
    for token in ("reader-dev", "ops-dev", "bad"):
        print(f"--- token: {token}")
        try:
            async with streamablehttp_client("http://127.0.0.1:8000/mcp", headers={"Authorization": f"Bearer {token}"}) as (r, w, _), ClientSession(r, w) as s:
                tool = await run(s)
                await tool("restart_service", service="api")
                await tool("escalate_to_human", summary="hi", evidence=[])
        except BaseException as e:  # a 401 surfaces as an exception group
            print("connection failed:", type(e).__name__)


if __name__ == "__main__":
    asyncio.run(http() if sys.argv[1] == "http" else stdio(sys.argv[2]))
