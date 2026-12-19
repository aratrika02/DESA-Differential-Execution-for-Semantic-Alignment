"""Benzi MCP adapter: call graph and data-flow tools for the Stage 2 agent.

Benzi (pip install benzi; one-time `benzi-login`) runs on the Mac against a local copy of the repository
at the base commit (work/<id>/base). Its MCP server is started once per instance over stdio and kept
open; calls go through a background event loop.

Only tools on the allowlist are exposed to the agent (read-only analysis). Execution and editing tools
(execute_from, check_last_execution, execute_generated_testcase, rollback_edit, upgrade_to_pro, ...)
are never exposed: the tracer in the sandbox is the only way to run code.

Before use, the .py files of the local copy are compared with the sandbox's /testbed (sha256 per file).
If they differ, Benzi is switched off for that run and the reason recorded.

Status (2026-12-11): written against the MCP Python SDK (works with mcp 1.x and 2.x client APIs) and
tested against a stand-in server. NOT yet run against Benzi itself; the launch command, the way the
repository path is passed, and the exact tool names/arguments must be confirmed in the half-day test.
"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Dict, List, Optional


class BenziError(RuntimeError):
    pass


class BenziClient:
    def __init__(self, command: List[str], cwd: Optional[str], allowlist: List[str], timeout: float = 120.0,
                 env: Optional[Dict[str, str]] = None):
        self.command = command
        self.cwd = cwd
        self.allowlist = list(allowlist)
        self.timeout = timeout
        self.env = env
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._session = None
        self._stack = None
        self.tools: Dict[str, dict] = {}       # allowlisted name -> {"description", "input_schema"}
        self.server_tools: List[str] = []       # everything the server offers (for the record)

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self._thread.start()
        fut = asyncio.run_coroutine_threadsafe(self._start(), self._loop)
        fut.result(timeout=max(self.timeout, 600))   # first indexing of a large repo can take minutes

    async def _start(self):
        from contextlib import AsyncExitStack
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        self._stack = AsyncExitStack()
        params = StdioServerParameters(command=self.command[0], args=self.command[1:], cwd=self.cwd, env=self.env)
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        listed = await self._session.list_tools()
        for t in listed.tools:
            self.server_tools.append(t.name)
            if t.name in self.allowlist:
                schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {"type": "object"}
                self.tools[t.name] = {"description": t.description or "", "input_schema": schema}

    def close(self) -> None:
        if self._stack is not None:
            try:
                asyncio.run_coroutine_threadsafe(self._stack.aclose(), self._loop).result(timeout=30)
            except Exception:
                pass
        self._loop.call_soon_threadsafe(self._loop.stop)

    # ------------------------------------------------------------ calls
    def call(self, name: str, args: dict) -> str:
        if name not in self.tools:
            raise BenziError(f"tool {name!r} is not allowed or not offered by the server")
        fut = asyncio.run_coroutine_threadsafe(self._session.call_tool(name, args), self._loop)
        try:
            res = fut.result(timeout=self.timeout)
        except Exception as e:
            raise BenziError(f"{name}: {type(e).__name__}: {e}") from e
        parts = []
        for c in getattr(res, "content", None) or []:
            text = getattr(c, "text", None)
            parts.append(text if text is not None else json.dumps(getattr(c, "model_dump", lambda: str(c))()))
        structured = getattr(res, "structuredContent", None) or getattr(res, "structured_content", None)
        if not parts and structured is not None:
            parts.append(json.dumps(structured, indent=1))
        is_error = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
        text = "\n".join(parts).strip() or "(empty result)"
        return ("ERROR from Benzi: " + text) if is_error else text

    def openai_tools(self) -> List[dict]:
        return [{"type": "function", "function": {
            "name": n, "description": "[Benzi static analysis] " + d["description"][:800],
            "parameters": d["input_schema"]}} for n, d in self.tools.items()]
