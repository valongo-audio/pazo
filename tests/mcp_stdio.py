"""A real MCP client over stdio against `pazo-mcp`: the process is spawned, nothing is mocked."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import sys
import threading
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import pytest

mcp = pytest.importorskip("mcp", reason="the MCP SDK (pazo[mcp]) is not installed")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402


@asynccontextmanager
async def open_session(profile: str = "trado", env: dict[str, str] | None = None) -> AsyncIterator[tuple[ClientSession, Any]]:
    """Spawn `python -m pazo.mcp_server --profile <profile>`, do the `initialize` handshake, yield `(session, init)`."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "pazo.mcp_server", "--profile", profile],
        env={**os.environ, **(env or {})},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await asyncio.wait_for(session.initialize(), timeout=60)
            yield session, init


def field(obj: Any, snake: str, camel: str) -> Any:
    """An attribute of an MCP model: snake_case in mcp 2.x, camelCase in 1.x."""
    return getattr(obj, snake) if hasattr(obj, snake) else getattr(obj, camel)


def result_value(result: Any) -> Any:
    """The JSON a tool returned: its structured content, else the text of its first content block."""
    assert not field(result, "is_error", "isError"), result
    structured = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if isinstance(structured, dict) and set(structured) != {"result"}:
        return structured
    for block in result.content:
        text = getattr(block, "text", None)
        if text is not None:
            try:
                return json.loads(text)
            except ValueError:
                return text
    return structured


class McpClient:
    """Synchronous facade over one stdio session: each `call` is one real `tools/call`. Use as a context manager.

    The session lives in one task of a private event loop thread (anyio wants the whole context in one task);
    calls from the test thread are scheduled onto that loop.
    """

    def __init__(self, profile: str = "trado", env: dict[str, str] | None = None) -> None:
        self._profile, self._env = profile, env
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True, name="mcp-stdio-client")
        self._ready: concurrent.futures.Future[Any] = concurrent.futures.Future()
        self._stop: asyncio.Event | None = None
        self._owner: concurrent.futures.Future[None] | None = None
        self.session: ClientSession | None = None
        self.init: Any = None

    async def _own(self) -> None:
        self._stop = asyncio.Event()
        try:
            async with open_session(self._profile, self._env) as (session, init):
                self.session, self.init = session, init
                self._ready.set_result(True)
                await self._stop.wait()
        except BaseException as exc:  # reported to __enter__ when the handshake failed
            if not self._ready.done():
                self._ready.set_exception(exc)
            else:
                raise

    def __enter__(self) -> "McpClient":
        self._thread.start()
        self._owner = asyncio.run_coroutine_threadsafe(self._own(), self._loop)
        self._ready.result(timeout=90)
        return self

    def __exit__(self, *exc: object) -> None:
        try:
            if self._stop is not None:
                self._loop.call_soon_threadsafe(self._stop.set)
            if self._owner is not None:
                self._owner.result(timeout=30)
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=10)

    def _run(self, coroutine: Any, timeout: float) -> Any:
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result(timeout=timeout)

    def tools(self) -> list[Any]:
        assert self.session is not None
        return self._run(self.session.list_tools(), 60).tools

    def call(self, name: str, arguments: dict[str, Any] | None = None, timeout: float = 120) -> Any:
        assert self.session is not None
        return result_value(self._run(self.session.call_tool(name, arguments or {}), timeout))
