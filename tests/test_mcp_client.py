import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from mcp import ClientSession
from mcp.shared.memory import create_client_server_memory_streams
from mcp.types import Implementation

from cadenza import catalog, mcp_client, mcp_server


def memory_server(monkeypatch):
    """Use Cadenza's own MCP server as a fake external server, with zero network."""
    @asynccontextmanager
    async def session(config):
        server = mcp_server.build_server()
        options = server._lowlevel_server.create_initialization_options()
        async with create_client_server_memory_streams() as (client, streams):
            task = asyncio.create_task(server._lowlevel_server.run(
                streams[0], streams[1], options, raise_exceptions=True))
            async with ClientSession(client[0], client[1],
                                     client_info=Implementation(name="fake-external", version="1")) as client_session:
                await client_session.initialize()
                yield client_session
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    monkeypatch.setattr(mcp_client, "_session", session)


def store_for(monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    return catalog.Catalog()


def test_config_normalisation_and_secret_export(monkeypatch, tmp_path):
    store = store_for(monkeypatch, tmp_path)
    with pytest.raises(mcp_client.ClientError, match="literal secret"):
        mcp_client.normalise_config({"command": ["python", "--token=abc123"]})
    config = mcp_client.normalise_config({
        "transport": "stdio", "command": ["python", "-m", "server"],
        "env": {"API_TOKEN": "{env:MCP_TOKEN}", "HOME_DIR": "/tmp/plain"},
    })
    server = store.mcp_server_add("external", config)
    exported = mcp_client.export_configs(store)
    assert exported[0]["config"]["env"]["API_TOKEN"] == "{env:MCP_TOKEN}"
    assert exported[0]["config"]["env"]["HOME_DIR"] == "/tmp/plain"
    raw = {"env": {"token": "abc123"}, "command": ["python", "--api-key=xyz"]}
    safe = mcp_client.sanitise_config(json.dumps(raw))
    assert safe["env"]["token"] == "***"
    assert safe["command"] == ["python", "***"]
    assert "abc123" not in json.dumps(safe) and "xyz" not in json.dumps(safe)
    assert server["enabled"] == 1


def test_env_placeholders_resolve_only_when_needed(monkeypatch, tmp_path):
    store_for(monkeypatch, tmp_path)
    config = mcp_client.normalise_config({
        "transport": "http", "url": "https://example.test/mcp",
        "headers": {"Authorization": "{env:MCP_TEST_TOKEN}"},
        "auth": {"mode": "oauth", "token_env": "MCP_TEST_TOKEN"},
    })
    monkeypatch.delenv("MCP_TEST_TOKEN", raising=False)
    with pytest.raises(mcp_client.ClientError, match="MCP_TEST_TOKEN"):
        mcp_client._connection_settings(config)
    monkeypatch.setenv("MCP_TEST_TOKEN", "secret-token")
    settings = mcp_client._connection_settings(config)
    assert settings["headers"]["Authorization"] == "Bearer secret-token"


def test_refresh_tools_and_disabling_removes_them(monkeypatch, tmp_path):
    memory_server(monkeypatch)
    store = store_for(monkeypatch, tmp_path)
    server = store.mcp_server_add("external", {
        "command": ["python", "-m", "fake"], "allow_tools": ["catalog_stats"],
    })
    tools = mcp_client.refresh_tools(store, server["id"])
    names = [item["name"] for item in tools]
    assert "catalog_stats" in names
    allowed = [item for item in tools if item["allowed"]]
    assert [item["name"] for item in allowed] == ["catalog_stats"]
    assert any(item["name"] == "catalog_stats"
               for item in store.mcp_tools_list(enabled_only=True))
    store.mcp_server_update(server["id"], enabled=False)
    assert store.mcp_tools_list(enabled_only=True) == []
    with pytest.raises(mcp_client.ClientError, match="disabled"):
        mcp_client.server_config(store, server["id"])


def test_call_tool_is_allow_listed_redacted_and_audited(monkeypatch, tmp_path):
    memory_server(monkeypatch)
    store = store_for(monkeypatch, tmp_path)
    server = store.mcp_server_add("external", {
        "command": ["python", "-m", "fake"], "allow_tools": ["catalog_stats"],
    })
    answer = mcp_client.call_tool(store, server["id"], "catalog_stats",
                                  {"api_key": "abc123"}, "agent-x")
    assert answer["is_error"] is False
    assert any("tracks" in json.dumps(item) for item in answer["content"])
    rows = store.mcp_audit_list()
    assert rows[0]["tool"] == "tools/call:catalog_stats"
    assert "agent-x" in rows[0]["result_summary"]
    assert "abc123" not in rows[0]["args_json"]
    with pytest.raises(mcp_client.ClientError, match="denied"):
        mcp_client.call_tool(store, server["id"], "catalog_query", {})

    store.mcp_audit("another-host", "catalog_query", {"token": "abc123", "q": "safe"}, "")
    redacted = store.mcp_audit_list()[0]
    assert "abc123" not in redacted["args_json"]
    assert json.loads(redacted["args_json"])["q"] == "safe"
