"""Exercise the stdio MCP bridge against the configured local HTTP API."""
import asyncio
import json
import os
import sys
from uuid import uuid4

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@pytest.mark.skipif(not os.getenv("MEMORY_TEST_URL"), reason="API not configured")
def test_mcp_stdio():
    asyncio.run(check_bridge())


async def check_bridge():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "memory_engine.interfaces.mcp_server"],
        env={
            "MEMORY_API_URL": os.environ["MEMORY_TEST_URL"],
            "MEMORY_API_KEY": os.environ["MEMORY_TEST_KEY"],
            "MEMORY_NAMESPACE": "mcp-" + str(uuid4()),
        },
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert {"memory_store", "context_build", "memory_history", "memory_supersede",
                "memory_feedback", "memory_consolidate"} <= names
        stored = await client.call_tool("memory_store", {"entity": "login", "content": "Example library X"})
        assert not stored.isError
        pack = await client.call_tool("context_build", {"query": "library", "entity": "login"})
        assert not pack.isError
        memories = json.loads(pack.content[0].text)["memories"]
        assert [row["id"] for row in memories] == [json.loads(stored.content[0].text)["id"]]
