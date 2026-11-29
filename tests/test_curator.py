import io
import json
from collections import Counter

from mutagen.mp3 import EasyMP3

from cadenza import catalog, hotness, rpc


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


def test_two_seed_is_deterministic_explained_and_respects_artist_cap(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    params = {
        "mode": "two_seed", "seed_paths": [paths[0], paths[4]], "length": 8,
        "familiarity": 0.6, "adventure": 0.4, "hotness": 0.2,
        "constraints": {"max_per_artist": 3},
    }
    first = call({"id": 3, "method": "curate_playlist", "params": params},
                 monkeypatch, tmp_path)[3]
    assert first["ok"], first.get("error")
    data = first["result"]
    assert data["mode"] == "two_seed"
    assert data["items"][0]["path"] == paths[0]
    assert data["items"][1]["path"] == paths[4]
    assert len(data["items"]) == 8
    assert len({item["path"] for item in data["items"]}) == 8
    assert all(item["chips"] for item in data["items"])
    assert all(0 <= item["score"] <= 1 for item in data["items"])
    counts = Counter(item["artist"] for item in data["items"])
    assert max(counts.values()) <= 3
    assert data["hotness_source"] == hotness.SOURCE

    again = call({"id": 4, "method": "curate_playlist", "params": params},
                 monkeypatch, tmp_path)[4]["result"]
    assert [item["path"] for item in again["items"]] == [item["path"] for item in data["items"]]


def test_hotness_policy_is_frozen_and_chart_sources_are_rejected(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    policy = call({"id": 20, "method": "curator_hotness_policy", "params": {}},
                  monkeypatch, tmp_path)[20]
    assert policy["ok"], policy.get("error")
    data = policy["result"]
    assert data["version"] == 1
    assert data["source"] == hotness.SOURCE == "local recent plays"
    assert data["external_charts_enabled"] is False
    assert data["network_calls"] is False
    assert data["scraping_allowed"] is False
    assert data["tag_writes_allowed"] is False
    assert data["opt_in_required"] is True
    assert data["cache_required"] is True
    assert data["attribution_required"] is True
    assert "chart" in " ".join(data["rules"]).lower()

    rejected = call({"id": 21, "method": "curate_playlist", "params": {
        "mode": "two_seed", "seed_paths": [paths[0], paths[4]], "length": 3,
        "hotness_source": "weekly-chart",
    }}, monkeypatch, tmp_path)[21]
    assert not rejected["ok"]
    assert rejected["error"]["code"] == "bad"
    assert "disabled" in rejected["error"]["message"]


def test_artist_cap_also_applies_to_seeds(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    params = {"mode": "two_seed", "seed_paths": [paths[0], paths[1]], "length": 5,
              "constraints": {"max_per_artist": 1}}
    result = call({"id": 6, "method": "curate_playlist", "params": params},
                  monkeypatch, tmp_path)[6]["result"]
    counts = Counter(item["artist"] for item in result["items"])
    assert max(counts.values()) <= 1
    assert any("artist cap" in warning for warning in result["warnings"])
    assert paths[0] in {item["path"] for item in result["items"]}


def test_hard_constraints_filter_live_covers_and_years(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    live = paths[2]
    audio = EasyMP3(live)
    audio["title"] = "Song 003 (Live)"
    audio.save()
    cover = paths[6]
    audio = EasyMP3(cover)
    audio["album"] = "Album 02 (Cover Version)"
    audio.save()
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    catalog.Catalog().refresh_paths([live, cover])

    params = {"mode": "two_seed", "seed_paths": [paths[0], paths[4]], "length": 10,
              "constraints": {"exclude_live": True, "exclude_covers": True,
                              "year_min": 1990, "year_max": 1991, "max_per_artist": 4}}
    result = call({"id": 5, "method": "curate_playlist", "params": params},
                  monkeypatch, tmp_path)[5]["result"]
    chosen = [item["path"] for item in result["items"]]
    assert live not in chosen and cover not in chosen
    assert all(item["year"] == 1990 or item["year"] == 1991 for item in result["items"])
    assert result["items"][0]["path"] == paths[0]


def test_disliked_tracks_are_excluded_from_curation(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    params = {"mode": "two_seed", "seed_paths": [paths[0], paths[4]], "length": 8}
    first = call({"id": 30, "method": "curate_playlist", "params": params},
                 monkeypatch, tmp_path)[30]["result"]
    candidate = next(item["path"] for item in first["items"]
                     if item["path"] not in (paths[0], paths[4]))
    monkeypatch.setenv("CADENZA_HOME", str(tmp_path / "data"))
    catalog.Catalog().feedback(candidate, liked=False)

    again = call({"id": 31, "method": "curate_playlist", "params": params},
                 monkeypatch, tmp_path)[31]["result"]
    assert candidate not in {item["path"] for item in again["items"]}


def test_all_modes_return_explained_drafts(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    for index, mode in enumerate(("artist_radio", "deep_cuts", "forgotten_favorites",
                                  "genre_bridge", "era_map", "less_like_this")):
        params = {"mode": mode, "seed_paths": [paths[0], paths[4]], "length": 6}
        reply = call({"id": 10 + index, "method": "curate_playlist", "params": params},
                     monkeypatch, tmp_path)[10 + index]
        assert reply["ok"], (mode, reply.get("error"))
        assert reply["result"]["mode"] == mode
        assert 0 < len(reply["result"]["items"]) <= 6
        assert all(item["chips"] for item in reply["result"]["items"])


def test_pin_swap_exclusions_and_bad_input(monkeypatch, tmp_path, library):
    paths = prepare(monkeypatch, tmp_path, library)
    base = {"mode": "two_seed", "seed_paths": [paths[0], paths[4]], "length": 6}
    first = call({"id": 20, "method": "curate_playlist", "params": base},
                 monkeypatch, tmp_path)[20]["result"]
    swapped = first["items"][2]["path"]
    params = {**base, "pinned": [first["items"][0]["path"]], "excluded": [swapped]}
    second = call({"id": 21, "method": "curate_playlist", "params": params},
                  monkeypatch, tmp_path)[21]["result"]
    chosen = [item["path"] for item in second["items"]]
    assert swapped not in chosen
    assert chosen[0] == first["items"][0]["path"]

    bad = call({"id": 22, "method": "curate_playlist",
                "params": {"mode": "guess", "seed_paths": [paths[0]]}}, monkeypatch, tmp_path)[22]
    assert not bad["ok"] and bad["error"]["code"] == "bad"
    missing = call({"id": 23, "method": "curate_playlist",
                    "params": {"seed_paths": ["/not/in/catalog.mp3"]}}, monkeypatch, tmp_path)[23]
    assert not missing["ok"] and missing["error"]["code"] == "bad"


def test_prompt_parser_proposes_constraints_only(monkeypatch, tmp_path, library):
    reply = call({"id": 30, "method": "curator_parse_prompt",
                  "params": {"prompt": "Moody 70s rock, no live or covers, at most 2 per artist, 15 tracks"}},
                 monkeypatch, tmp_path)[30]
    assert reply["ok"]
    data = reply["result"]
    assert data["source"] == "local"
    assert data["constraints"]["year_min"] == 1970
    assert data["constraints"]["year_max"] == 1979
    assert data["constraints"]["exclude_live"] is True
    assert data["constraints"]["exclude_covers"] is True
    assert data["constraints"]["max_per_artist"] == 2
    assert data["constraints"]["genre"] == "rock"
    assert data["constraints"]["mood"] == "moody"
    assert data["length"] == 15
    assert data["name"]
    assert len(data["notes"]) == len(set(data["notes"]))
    assert not any(key in data for key in ("items", "tracks", "seed_files", "order"))

    modes = call({"id": 31, "method": "curator_modes", "params": {}},
                 monkeypatch, tmp_path)[31]["result"]
    assert {item["id"] for item in modes["items"]} >= {"two_seed", "genre_bridge", "era_map"}
