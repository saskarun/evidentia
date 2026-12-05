"""MCP client hub: one persistent stdio session per MCP server (official `mcp` SDK), LangChain tool
adapters (`langchain-mcp-adapters`), per-call timeouts, failure accounting for the SRE/RCA agents,
and automatic in-process fallback (same functions, read-only Kuzu) when a server times out/dies."""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
import time
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.config import ROOT, get_settings

SERVERS = {
    "terminology": "src.mcp_servers.terminology_server",
    "graph": "src.mcp_servers.graph_server",
    "telemetry": "src.mcp_servers.telemetry_server",
}


class McpHub:
    def __init__(self, mode: str = "stdio", timeout_s: float = 8.0):
        self.mode = mode  # "stdio" (real MCP) | "inproc" (direct function calls, e.g. load tests)
        self.timeout_s = timeout_s
        self._stack = AsyncExitStack()
        self.sessions: dict[str, ClientSession] = {}
        self.lc_tools: dict[str, list] = {}
        self.stats = {"calls": 0, "failures": 0, "timeouts": 0, "fallbacks": 0}
        self.last_error: dict | None = None
        self._events_path = get_settings().telemetry_dir / "mcp_events.jsonl"

    async def start(self):
        if self.mode != "stdio":
            return self
        from langchain_mcp_adapters.tools import load_mcp_tools

        for name, module in SERVERS.items():
            params = StdioServerParameters(command=sys.executable, args=["-m", module], cwd=str(ROOT))
            read, write = await self._stack.enter_async_context(stdio_client(params))
            sess = await self._stack.enter_async_context(ClientSession(read, write))
            await sess.initialize()
            self.sessions[name] = sess
            self.lc_tools[name] = await load_mcp_tools(sess)
        return self

    async def stop(self):
        await self._stack.aclose()

    async def __aenter__(self):
        return await self.start()

    async def __aexit__(self, *a):
        await self.stop()

    def _event(self, **kw):
        self._events_path.parent.mkdir(parents=True, exist_ok=True)
        with self._events_path.open("a") as f:
            f.write(json.dumps({"ts": time.time(), **kw}) + "\n")

    async def call(self, server: str, tool: str, **args) -> dict:
        self.stats["calls"] += 1
        sess = self.sessions.get(server)
        if sess is not None and self.mode == "stdio":
            try:
                res = await asyncio.wait_for(sess.call_tool(tool, args), self.timeout_s)
                if res.isError:
                    raise RuntimeError(res.content[0].text if res.content else "tool error")
                return json.loads(res.content[0].text)
            except Exception as e:  # timeout, broken pipe, tool error
                kind = "timeout" if isinstance(e, asyncio.TimeoutError) else "error"
                self.stats["timeouts" if kind == "timeout" else "failures"] += 1
                self.last_error = {"server": server, "tool": tool, "kind": kind, "msg": str(e)[:200], "ts": time.time()}
                self._event(server=server, tool=tool, kind=kind, msg=str(e)[:200])
                self.stats["fallbacks"] += 1
        return await asyncio.to_thread(self._inproc, server, tool, args)

    def _inproc(self, server: str, tool: str, args: dict) -> dict:
        mod = importlib.import_module(SERVERS[server])
        return getattr(mod, tool)(**args)
