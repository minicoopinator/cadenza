import io
import json
import time

from cadenza import catalog, core, graph, metadata, rpc


def call(request, monkeypatch, tmp_path):
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    stdin = io.StringIO(json.dumps(request) + "\n")
    stdout = io.StringIO()
    rpc.serve(stdin, stdout)
    return {reply.get("id"): reply for reply in
            (json.loads(line) for line in stdout.getvalue().splitlines())}


def prepare(monkeypatch, tmp_path, library, request_id=1):
    added = call({"id": request_id, "method": "catalog_root_add",
                  "params": {"path": str(library), "kind": "music"}}, monkeypatch, tmp_path)
    assert added[request_id]["ok"]
    scanned = call({"id": request_id + 1, "method": "catalog_scan"}, monkeypatch, tmp_path)
    assert scanned[request_id + 1]["result"]["parsed"] == 12
    return [row["path"] for row in catalog.Catalog().query({"page_size": 100})["items"]]


def test_rebuild_local_edges_neighbors_and_hidden_edges(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    core.write_playlist(library, "Shared", [paths[0], paths[4]])
    result = call({"id": 3, "method": "graph_rebuild", "params": {"external": False}},
                  monkeypatch, tmp_path)[3]
    assert result["ok"], result.get("error")
    assert result["result"]["edges"] > 0
    summary = call({"id": 4, "method": "graph_summary", "params": {}}, monkeypatch, tmp_path)[4]["result"]
    assert summary["edges"] > 0
    assert 0 < summary["visible_nodes"] <= summary["nodes"]
    assert 0 < summary["visible_edges"] <= summary["edges"]
    assert any(item["source"] == "local library" for item in summary["sources"])
    assert any(item["source"] == "local playlist" for item in summary["sources"])
    found = call({"id": 17, "method": "graph_search", "params": {"q": "Alice", "kind": "artist"}},
                 monkeypatch, tmp_path)[17]["result"]["items"]
    assert found and all(item["kind"] == "artist" for item in found)

    near = call({"id": 5, "method": "graph_neighbors", "params": {"node": "Alice Ash", "depth": 2}},
                monkeypatch, tmp_path)[5]
    assert near["ok"], near.get("error")
    assert near["result"]["total"] > 0
    assert all(edge["source"] for edge in near["result"]["edges"])
    assert all(edge["relation"] for edge in near["result"]["edges"])

    hidden_id = near["result"]["edges"][0]["id"]
    hidden = call({"id": 6, "method": "graph_update_edge",
                   "params": {"action": "hide", "edge_id": hidden_id}}, monkeypatch, tmp_path)[6]
    assert hidden["ok"] and hidden["result"]["user_hidden"] == 1
    after = call({"id": 7, "method": "graph_neighbors", "params": {"node": "Alice Ash", "depth": 2}},
                 monkeypatch, tmp_path)[7]["result"]
    assert hidden_id not in {edge["id"] for edge in after["edges"]}
    call({"id": 8, "method": "graph_rebuild", "params": {"external": False}}, monkeypatch, tmp_path)
    assert call({"id": 9, "method": "graph_summary", "params": {}}, monkeypatch, tmp_path)[9]["result"]["hidden"] >= 1


def test_disliked_nodes_stay_visible_with_explicit_badges(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    store = catalog.Catalog()
    store.feedback(paths[1], liked=False)
    graph.rebuild(store, emit=None, external=False)

    near = call({"id": 24, "method": "graph_neighbors",
                 "params": {"node": "Alice Ash", "depth": 2}}, monkeypatch, tmp_path)[24]["result"]
    disliked = [item for item in near["nodes"] if item["disliked"]]
    assert disliked, "disliked relationships must remain visible on the map"
    edges = {edge["id"] for edge in near["edges"]}
    assert edges, "visible nodes must keep their connecting edges"
    node_ids = {item["id"] for item in near["nodes"]}
    assert all(edge["from_id"] in node_ids and edge["to_id"] in node_ids
               for edge in near["edges"]), "returned edges must match returned nodes"

    found = call({"id": 25, "method": "graph_path",
                  "params": {"from_node": "Alice Ash", "to_node": disliked[0]["id"],
                             "max_depth": 6}}, monkeypatch, tmp_path)[25]["result"]
    assert found["paths"]
    assert any(True in path["disliked_nodes"] for path in found["paths"])


def test_degrees_and_weighted_paths_respect_modes(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    core.write_playlist(library, "Bridging", [paths[0], paths[4]])
    call({"id": 10, "method": "graph_rebuild", "params": {"external": False}}, monkeypatch, tmp_path)
    degree = call({"id": 11, "method": "graph_degrees",
                   "params": {"node": "Alice Ash", "depth": 2, "mode": "library"}},
                  monkeypatch, tmp_path)[11]
    assert degree["ok"], degree.get("error")
    assert degree["result"]["total"] > 0
    assert sum(degree["result"]["counts"].values()) == degree["result"]["total"]

    params = {"from_node": "Alice Ash", "to_node": "Bea Brook", "mode": "library", "limit": 3}
    found = call({"id": 12, "method": "graph_path", "params": params}, monkeypatch, tmp_path)[12]
    assert found["ok"], found.get("error")
    paths_found = found["result"]["paths"]
    assert paths_found
    assert len(paths_found) <= 3
    assert all(item["hops"] > 0 and item["edges"] and item["chips"] for item in paths_found)
    assert all(item["labels"] and len(item["labels"]) == len(item["nodes"]) for item in paths_found)
    assert paths_found[0]["labels"][0] == "Alice Ash"
    assert paths_found[0]["labels"][-1] == "Bea Brook"
    edge_ids = [edge["id"] for item in paths_found for edge in item["edges"]]
    assert len(edge_ids) == len(set(edge_ids)), "alternatives must be edge-disjoint"

    drafted = call({"id": 16, "method": "graph_path_tracks",
                    "params": {"nodes": paths_found[0]["nodes"]}}, monkeypatch, tmp_path)[16]
    assert drafted["ok"], drafted.get("error")
    assert all(item["path"] in paths for item in drafted["result"]["items"])
    assert all(item["reason"] and item["chips"] for item in drafted["result"]["items"])

    known = call({"id": 13, "method": "graph_path",
                  "params": {**params, "mode": "known"}}, monkeypatch, tmp_path)[13]["result"]
    assert known["paths"] == []

    # One cached MusicBrainz relationship makes the known-graph mode usable.
    store = catalog.Catalog()
    key = metadata._cache_key("Alice Ash", "")
    with store.connection() as db:
        metadata._seed(db)
        db.execute("""
            INSERT INTO metadata_facts(entity_type, entity_key, source_id, fact, value,
                                       source_url, fetched_ns, license, attribution)
            VALUES('artist', ?, ?, 'graph_mb_relations', ?, ?, ?, ?, ?)
            ON CONFLICT(entity_type, entity_key, source_id, fact) DO UPDATE SET value=excluded.value
        """, (key, metadata._source_id(db, "MusicBrainz"),
              json.dumps([{"name": "Bea Brook", "mbid": "mb-2", "type": "collaboration",
                           "direction": "forward"}]),
              "https://musicbrainz.org/artist/mb-1", time.time_ns(), "CC BY-SA", "MusicBrainz"))
        db.commit()
    call({"id": 14, "method": "graph_rebuild", "params": {}}, monkeypatch, tmp_path)
    external = call({"id": 15, "method": "graph_path",
                     "params": {**params, "mode": "known"}}, monkeypatch, tmp_path)[15]["result"]
    assert external["paths"]
    assert any(edge["source"] == "MusicBrainz" for edge in external["paths"][0]["edges"])
    assert any("MusicBrainz" in chip for chip in external["paths"][0]["chips"])


def test_external_refresh_is_opt_in_cached_and_attributed(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    mb_artist = json.dumps({"artists": [{"id": "mb-1", "name": "Alice Ash", "relations": [
        {"type": "collaboration", "direction": "forward",
         "artist": {"name": "Bea Brook", "id": "mb-2"}}]}]}).encode()
    wikidata_search = json.dumps({"search": [{"id": "Q42"}]}).encode()
    claim = {"mainsnak": {"datavalue": {"value": {"id": "Q99"}}}}
    entity = {"entities": {"Q42": {"claims": {"P737": [claim]}}}}
    labels = {"entities": {"Q99": {"labels": {"en": {"value": "Carl Clay"}}}}}
    calls = []

    def fake_fetch(url, accept="application/json", limit=metadata.MAX_JSON_BYTES, timeout=15):
        calls.append(url)
        if "musicbrainz.org/ws/2/artist" in url:
            return mb_artist
        if "wikidata.org/w/api.php" in url and "wbsearchentities" in url:
            return wikidata_search
        if "wikidata.org/w/api.php" in url and "wbgetentities" in url:
            return json.dumps(labels).encode()
        if "Special:EntityData" in url:
            return json.dumps(entity).encode()
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(metadata, "_fetch", fake_fetch)
    monkeypatch.setattr(metadata.time, "sleep", lambda _: None)
    refreshed = call({"id": 20, "method": "graph_external_refresh",
                      "params": {"name": "Alice Ash"}}, monkeypatch, tmp_path)[20]
    assert refreshed["ok"], refreshed.get("error")
    assert refreshed["result"]["cached_facts"] == {"graph_mb_relations": 1,
                                                    "graph_wikidata_influences": 1}
    assert len(calls) == 4
    before = len(calls)
    again = call({"id": 21, "method": "graph_external_refresh",
                  "params": {"name": "Alice Ash"}}, monkeypatch, tmp_path)[21]["result"]
    assert again["cached_facts"], "explicit refresh updates the cache"
    store = catalog.Catalog()
    with store.connection() as db:
        facts = [dict(row) for row in db.execute(
            "SELECT source_url, license, attribution FROM metadata_facts "
            "WHERE fact LIKE 'graph_%' ORDER BY fact")]
    assert len(facts) == 2
    assert all(row["source_url"].startswith("http") and row["license"] and row["attribution"]
               for row in facts)
    assert len(calls) > before
    known = call({"id": 22, "method": "graph_path",
                  "params": {"from_node": "Alice Ash", "to_node": "Bea Brook", "mode": "known"}},
                 monkeypatch, tmp_path)[22]["result"]
    assert known["paths"]
    assert {edge["source"] for edge in known["paths"][0]["edges"]} <= {"MusicBrainz", "Wikidata"}


def test_user_link_and_explain(monkeypatch, tmp_path, library):
    prepare(monkeypatch, tmp_path, library)
    call({"id": 30, "method": "graph_rebuild", "params": {"external": False}}, monkeypatch, tmp_path)
    linked = call({"id": 31, "method": "graph_update_edge", "params": {
        "action": "link", "from_node": "Alice Ash", "to_node": "Carl Clay",
        "relation": "user_linked", "evidence": "I hear a similar texture"}}, monkeypatch, tmp_path)[31]
    assert linked["ok"], linked.get("error")
    assert linked["result"]["source"] == "user"
    explained = call({"id": 32, "method": "graph_explain", "params": {
        "nodes": [linked["result"]["from_id"], linked["result"]["to_id"]]}}, monkeypatch, tmp_path)[32]
    assert explained["ok"], explained.get("error")
    assert explained["result"]["hops"] == 1
    assert explained["result"]["steps"][0]["source"] == "user"
    assert "user" in explained["result"]["sources"]

    bad = call({"id": 33, "method": "graph_path", "params": {
        "from_node": "Alice Ash", "to_node": "Bea Brook", "mode": "nonsense"}}, monkeypatch, tmp_path)[33]
    assert not bad["ok"] and bad["error"]["code"] == "bad"
