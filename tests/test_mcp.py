import asyncio
import json

import pytest
from mcp import ClientSession
from mcp.shared.memory import create_client_server_memory_streams
from mcp.types import Implementation

from cadenza import catalog, editor, graph, mcp_server, pristine

from make_test_library import build


def tools(monkeypatch, tmp_path, library):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    store.add_root(library, "MCP library")
    store.scan()
    return store


def call_tools(requests):
    """Run real MCP requests through an in-memory client/server pair."""
    async def run():
        server = mcp_server.build_server()
        options = server._lowlevel_server.create_initialization_options()
        answers = []
        async with create_client_server_memory_streams() as (client, server_streams):
            task = asyncio.create_task(server._lowlevel_server.run(
                server_streams[0], server_streams[1], options, raise_exceptions=True))
            async with ClientSession(client[0], client[1],
                                     client_info=Implementation(name="test-host", version="1")) as session:
                await session.initialize()
                for name, arguments in requests:
                    answers.append(await session.call_tool(name, arguments))
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return answers
    return asyncio.run(run())


def text(result):
    return json.loads(result.content[0].text)


def test_tool_surface_is_read_only_until_approved():
    server = mcp_server.build_server()
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert set(mcp_server.READ_TOOLS) <= names
    assert set(mcp_server.WRITE_TOOLS) <= names
    assert "catalog_remove_root" not in names
    assert "raw_sql" not in names


def test_read_tools_audit_calls_with_host(monkeypatch, tmp_path, library):
    store = tools(monkeypatch, tmp_path, library)
    answers = call_tools([("catalog_stats", {}), ("catalog_search", {"text": "Track"})])
    assert all(not answer.is_error for answer in answers)
    assert text(answers[0])["tracks"] == 12
    rows = store.mcp_audit_list()
    assert [row["tool"] for row in rows] == ["catalog_search", "catalog_stats"]
    assert all(row["host"] == "test-host" for row in rows)


def test_write_tool_only_queues_an_approval(monkeypatch, tmp_path, library):
    store = tools(monkeypatch, tmp_path, library)
    first = next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))
    answer = call_tools([("pristine_apply_preview", {
        "root_id": 1, "items": [{"path": first, "frame": "TXXX:SOURCE"}]})])[0]
    assert not answer.is_error
    pending = text(answer)
    assert pending["status"] == "pending"
    record = store.mcp_approval_get(pending["approval_id"])
    assert record["status"] == "pending"
    assert json.loads(record["plan_json"])["items"][0]["path"] == first
    assert library.joinpath(first).exists()


def test_rejected_plan_cannot_execute(monkeypatch, tmp_path, library):
    store = tools(monkeypatch, tmp_path, library)
    answer = call_tools([("hygiene_apply_preview", {"root_id": 1, "paths": ["../escape.mp3"]})])[0]
    approval_id = text(answer)["approval_id"]
    with pytest.raises(editor.EditError, match="not active"):
        mcp_server.execute_approval(approval_id)
    assert store.mcp_approval_decide(approval_id, False)
    with pytest.raises(editor.EditError, match="not active"):
        mcp_server.execute_approval(approval_id)
    assert store.mcp_approval_decide(approval_id, False) is False  # no longer pending


def test_graph_read_tools_and_approval_gated_writes(monkeypatch, tmp_path, library):
    store = tools(monkeypatch, tmp_path, library)
    graph.rebuild(store, emit=None, external=False)
    answers = call_tools([("graph_degrees", {"node": "Alice Ash", "depth": 2}),
                          ("graph_neighbors", {"node": "Alice Ash", "depth": 2})])
    assert all(not answer.is_error for answer in answers)
    assert text(answers[0])["total"] > 0
    assert text(answers[1])["total"] > 0

    answer = call_tools([("graph_add_user_edge", {
        "from_node": "Alice Ash", "to_node": "Carl Clay",
        "relation": "user_linked", "evidence": "MCP proposal"})])[0]
    assert not answer.is_error
    pending = text(answer)
    approval_id = pending["approval_id"]
    record = store.mcp_approval_get(approval_id)
    assert record["status"] == "pending"
    assert json.loads(record["plan_json"])["relation"] == "user_linked"
    with pytest.raises(editor.EditError, match="not active"):
        mcp_server.execute_approval(approval_id)
    assert store.mcp_approval_decide(approval_id, True)
    result = mcp_server.execute_approval(approval_id)
    assert result["source"] == "user"
    assert store.mcp_approval_get(approval_id)["status"] == "applied"

    explained = call_tools([("graph_explain", {
        "nodes": [result["from_id"], result["to_id"]]})])[0]
    assert not explained.is_error
    assert text(explained)["sources"] == ["user"]


def test_approved_pristine_plan_changes_only_listed_frames(monkeypatch, tmp_path, library):
    store = tools(monkeypatch, tmp_path, library)
    first = next(p.relative_to(library).as_posix() for p in library.rglob("*.mp3"))
    from mutagen.id3 import ID3, TXXX
    tags = ID3(library / first)
    tags.add(TXXX(encoding=3, desc="SOURCE", text=["Deezer"]))
    tags.add(TXXX(encoding=3, desc="KEEPME", text=["important"]))
    tags.save()
    original = (library / first).read_bytes()

    items = [item for item in pristine.scan(library) if item["path"] == first]
    assert len(items) == 1
    approval_id = store.mcp_approval_create(
        "pristine_apply_preview", {"root_id": 1}, "host",
        {"root_id": 1, "items": [{"path": item["path"], "frame": item["frame"]} for item in items]})
    assert store.mcp_approval_decide(approval_id, True)
    result = mcp_server.execute_approval(approval_id)
    assert result["changed"] == [first]
    assert "TXXX:SOURCE" not in ID3(library / first)
    assert "TXXX:KEEPME" in ID3(library / first)
    assert store.mcp_approval_get(approval_id)["status"] == "applied"
    assert editor.undo(result["operation"]) == 1
    assert (library / first).read_bytes() == original
