from __future__ import annotations

import importlib.util
import json
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_server():
    server_path = ROOT / "server.py"
    spec = importlib.util.spec_from_file_location("emby_library_wall_server", server_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_manifest():
    return json.loads((ROOT / "plugin.json").read_text())


def load_client():
    return (ROOT / "client.js").read_text()


def episode(item_id: str, series_id: str, index: int, *, progress: int = 0):
    return {
        "Id": item_id,
        "Name": f"Episode {index}",
        "Type": "Episode",
        "SeriesId": series_id,
        "SeriesName": f"Series {series_id}",
        "ParentIndexNumber": 2,
        "IndexNumber": index,
        "ProductionYear": 2025,
        "Genres": ["Drama", "Mystery"],
        "OfficialRating": "TV-MA",
        "RunTimeTicks": 31_200_000_000,
        "CommunityRating": 8.7,
        "CriticRating": 96,
        "Studios": [{"Name": "Lumon Television"}],
        "UserData": {"PlayedPercentage": progress, "LastPlayedDate": "2026-07-18T20:00:00Z"},
    }


def movie(
    item_id: str,
    *,
    progress: int = 0,
    play_count: int = 0,
    date_played: str = "2026-07-17T20:00:00Z",
):
    return {
        "Id": item_id,
        "Name": f"Movie {item_id}",
        "Type": "Movie",
        "ProductionYear": 2026,
        "Genres": ["Drama", "Thriller"],
        "OfficialRating": "PG-13",
        "RunTimeTicks": 76_800_000_000,
        "CommunityRating": 8.4,
        "CriticRating": 94,
        "Studios": [{"Name": "North Star Pictures"}],
        "DateCreated": "2026-07-10T12:00:00Z",
        "DatePlayed": date_played,
        "UserData": {
            "PlayedPercentage": progress,
            "LastPlayedDate": date_played,
            "PlayCount": play_count,
        },
    }


def test_manifest_exposes_library_wall_fragments_and_user_picker():
    manifest = load_manifest()
    options = {option["name"]: option for option in manifest["cell_options"]}

    assert manifest["name"] == "Jellyfin / Emby, Library Wall"
    assert [fragment["id"] for fragment in manifest["fragments"]] == [
        "full",
        "compact",
        "recent",
        "queue",
    ]
    assert options["user_id"]["choices_from"] == "users"
    assert options["recent_limit"]["default"] == 6
    assert options["queue_limit"]["default"] == 6
    assert manifest["render"]["dither"] == "floyd-steinberg"
    assert manifest["version"] == "0.4.0"
    assert "settings:plugin/emby_poster" not in manifest["requires"]
    assert (ROOT / "static" / "sample-poster.svg").is_file()
    assert "/plugins/emby_library_wall/static/sample-poster.svg" in load_client()


def test_json_requests_send_api_key_only_in_header(monkeypatch):
    server = load_server()
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return b'{"Items": []}'

    def fake_urlopen(request, *, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(server.urllib.request, "urlopen", fake_urlopen)

    result = server._json_value(
        "https://emby.example/emby/Users", api_key="secret", timeout=7
    )

    assert result == {"Items": []}
    assert captured["timeout"] == 7
    assert captured["request"].get_header("X-emby-token") == "secret"
    assert "secret" not in captured["request"].full_url


def test_completed_query_uses_played_filter_and_date_order(monkeypatch):
    server = load_server()
    requested = []
    monkeypatch.setattr(
        server,
        "_json_value",
        lambda url, *, api_key, jellyfin: requested.append((url, api_key)) or {"Items": []},
    )

    server._fetch_completed("https://emby.example", "secret", "user-1")

    url, api_key = requested[0]
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert "/emby/Users/user-1/Items" in url
    assert api_key == "secret"
    assert "api_key" not in query
    assert query["Filters"] == ["IsPlayed"]
    assert query["SortBy"] == ["DatePlayed"]
    assert query["SortOrder"] == ["Descending"]
    assert query["IncludeItemTypes"] == ["Movie,Episode"]


def test_continue_and_recently_added_query_expected_emby_views(monkeypatch):
    server = load_server()
    requested = []
    monkeypatch.setattr(
        server,
        "_json_value",
        lambda url, *, api_key, jellyfin: requested.append((url, api_key)) or {"Items": []},
    )

    server._fetch_resumable("https://emby.example", "secret", "user-1")
    watched_episode = episode("episode-1", "show-a", 1)
    watched_episode["SeasonId"] = "season-a"
    server._fetch_next_up(
        "https://emby.example", "secret", "user-1", [watched_episode], 6
    )
    server._fetch_latest_media("https://emby.example", "secret", "user-1")

    assert {api_key for _, api_key in requested} == {"secret"}
    assert "Filters=IsResumable" in requested[0][0]
    assert "ParentId=season-a" in requested[1][0]
    assert "SortBy=IndexNumber" in requested[1][0]
    assert "/Items/Latest" in requested[2][0]
    assert "IncludeItemTypes=Movie%2CSeries" in requested[2][0]
    assert "IsPlayed=false" in requested[2][0]


def test_jellyfin_uses_current_user_scoped_routes(monkeypatch):
    server = load_server()
    requested = []

    def load(url, *, api_key, jellyfin):
        requested.append(urllib.parse.urlsplit(url))
        assert jellyfin
        assert api_key == "test-key"
        return {"Items": []}

    monkeypatch.setattr(server, "_json_value", load)
    base_url = "https://jellyfin.example"
    for fetch in (server._fetch_completed, server._fetch_resumable, server._fetch_latest_media):
        fetch(base_url, "test-key", "user-1", jellyfin=True)

    assert [request.path for request in requested] == [
        "/Items", "/UserItems/Resume", "/Items/Latest"
    ]
    for request in requested:
        params = urllib.parse.parse_qs(request.query)
        assert params["UserId"] == ["user-1"]
        assert "api_key" not in params
        assert "DatePlayed" not in params["Fields"][0].split(",")


def test_jellyfin_does_not_fall_back_to_a_different_viewing_account(monkeypatch):
    server = load_server()
    monkeypatch.setattr(server, "_fetch_users", lambda *args, **kwargs: [
        {"Id": "jellyfin-user", "Name": "Viewer"}
    ])
    assert server._resolve_user("https://jellyfin.example", "key", "old-emby-user", jellyfin=True) == ("", "")


def test_episode_metadata_is_inherited_from_series_but_runtime_stays_episode_length():
    server = load_server()
    item = episode("episode-1", "show-a", 1)
    series = {
        "Id": "show-a",
        "Genres": ["Animation", "Comedy"],
        "Studios": [{"Name": "Adult Swim"}],
        "OfficialRating": "TV-14",
        "CommunityRating": 9.1,
        "CriticRating": 91,
        "ProductionYear": 2013,
        "RunTimeTicks": 9_999_999_999,
    }

    server._apply_series_metadata([[item]], {"show-a": series})
    shaped = server.shape_item(item)

    assert shaped["subtitle"] == "Animation · 2013 · TV-14 · 52m"
    assert shaped["studio"] == "Adult Swim"
    assert shaped["ratings"] == [
        {"source": "imdb", "label": "IMDb", "value": "9.1"},
        {"source": "tomato", "label": "Tomato", "value": "91%"},
    ]


def test_episode_poster_prefers_season_primary_then_series_primary():
    server = load_server()
    item = episode("episode-1", "show-a", 1)
    item["SeasonId"] = "season-a"
    metadata = {
        "season-a": {
            "Id": "season-a",
            "ImageTags": {"Primary": "season-tag"},
            "PrimaryImageAspectRatio": 0.667,
        },
        "show-a": {
            "Id": "show-a",
            "ImageTags": {"Primary": "series-tag"},
            "PrimaryImageAspectRatio": 0.667,
        },
    }

    server._apply_series_metadata([[item]], metadata)

    assert server.shape_item(item)["poster_url"] == (
        "/plugins/emby_library_wall/image/season-a?tag=season-tag"
    )


def test_episode_poster_falls_back_to_series_when_season_has_no_primary():
    server = load_server()
    item = episode("episode-1", "show-a", 1)
    item["SeasonId"] = "season-a"
    metadata = {
        "season-a": {"Id": "season-a", "ImageTags": {}},
        "show-a": {
            "Id": "show-a",
            "ImageTags": {"Primary": "series-tag"},
            "PrimaryImageAspectRatio": 0.667,
        },
    }

    server._apply_series_metadata([[item]], metadata)

    assert server.shape_item(item)["poster_url"] == (
        "/plugins/emby_library_wall/image/show-a?tag=series-tag"
    )


def test_episode_poster_rejects_landscape_parent_art():
    server = load_server()
    item = episode("episode-1", "show-a", 1)
    item["SeasonId"] = "season-a"
    metadata = {
        "season-a": {
            "Id": "season-a",
            "ImageTags": {"Primary": "landscape-tag"},
            "PrimaryImageAspectRatio": 1.778,
        },
        "show-a": {
            "Id": "show-a",
            "ImageTags": {"Primary": "series-tag"},
            "PrimaryImageAspectRatio": 0.667,
        },
    }

    server._apply_series_metadata([[item]], metadata)

    assert server.shape_item(item)["poster_url"].endswith(
        "/image/show-a?tag=series-tag"
    )


def test_recently_completed_deduplicates_episodes_by_season():
    server = load_server()

    selected = server.select_recent(
        [episode("ep-4", "show-a", 4), episode("ep-3", "show-a", 3), movie("movie-1")],
        3,
    )

    assert [item["id"] for item in selected] == ["ep-4", "movie-1"]
    assert selected[0]["title"] == "Series show-a"
    assert selected[0]["subtitle"] == "Drama · 2025 · TV-MA · 52m"
    assert selected[0]["ratings"] == [
        {"source": "imdb", "label": "IMDb", "value": "8.7"},
        {"source": "tomato", "label": "Tomato", "value": "96%"},
    ]
    assert selected[0]["studio"] == "Lumon Television"
    assert selected[0]["poster_url"].endswith("/image/show-a")


def test_continue_watching_prioritizes_resume_then_recently_added():
    server = load_server()

    selected = server.build_continue_watching(
        [episode("resume-a", "show-a", 4, progress=42), movie("resume-movie", progress=18)],
        [movie("new-1"), movie("new-2")],
        4,
    )

    assert [item["id"] for item in selected] == [
        "resume-a",
        "resume-movie",
        "new-1",
        "new-2",
    ]
    assert [item["queue_source"] for item in selected] == [
        "continue",
        "continue",
        "recently_added",
        "recently_added",
    ]
    assert selected[0]["queue_label"] == "CONTINUE · 42%"


def test_continue_watching_excludes_titles_already_in_watched_section():
    server = load_server()

    selected = server.build_continue_watching(
        [movie("already-done", progress=20), movie("resume-next", progress=18)],
        [movie("new-1")],
        3,
        exclude_keys={"item:already-done"},
    )

    assert [item["id"] for item in selected] == ["resume-next", "new-1"]


def test_continue_watching_reserves_one_slot_for_recently_added():
    server = load_server()

    selected = server.build_continue_watching(
        [movie("resume-1", progress=30), movie("resume-2", progress=20), movie("resume-3", progress=10)],
        [movie("new-1")],
        3,
    )

    assert [(item["id"], item["queue_source"]) for item in selected] == [
        ("resume-1", "continue"),
        ("resume-2", "continue"),
        ("new-1", "recently_added"),
    ]


def test_active_rewatch_moves_to_watched_column_and_keeps_progress():
    server = load_server()

    watched, keys = server.build_watched(
        [movie("rewatch", progress=44, play_count=1), movie("first-watch", progress=22)],
        [movie("done")],
        3,
    )

    assert [item["id"] for item in watched] == ["rewatch", "done"]
    assert watched[0]["progress"] == 44
    assert watched[0]["was_watched"] is True
    assert keys == {"item:rewatch", "item:done"}


def test_watched_and_replays_share_one_recent_playback_order():
    server = load_server()

    watched, _ = server.build_watched(
        [
            movie(
                "older-rewatch",
                progress=44,
                play_count=1,
                date_played="2026-07-10T20:00:00Z",
            )
        ],
        [movie("newly-watched", date_played="2026-07-18T20:00:00Z")],
        2,
    )

    assert [item["id"] for item in watched] == ["newly-watched", "older-rewatch"]
    assert watched[1]["progress"] == 44


def test_series_with_next_episode_moves_from_watched_to_continue():
    server = load_server()
    finished = episode("s4e9", "rick-morty", 9)
    finished["ParentIndexNumber"] = 4
    next_episode = episode("s4e10", "rick-morty", 10)
    next_episode["ParentIndexNumber"] = 4
    next_episode["UserData"] = {}

    prepared = server.prepare_next_up([next_episode], [finished])
    continue_keys = {server._dedupe_key(item) for item in prepared}
    watched, _ = server.build_watched(
        [], [finished], 6, continue_keys=continue_keys
    )
    queue = server.build_continue_watching(prepared, [], 6)

    assert watched == []
    assert queue[0]["title"] == "Series rick-morty"
    assert queue[0]["subtitle"] == "Drama · 2025 · TV-MA · 52m"
    assert queue[0]["queue_source"] == "continue"


def test_completed_previous_season_can_stay_left_while_current_season_continues_right():
    server = load_server()
    season_three = episode("s3e10", "rick-morty", 10)
    season_three["ParentIndexNumber"] = 3
    season_four = episode("s4e9", "rick-morty", 9)
    season_four["ParentIndexNumber"] = 4
    next_episode = episode("s4e10", "rick-morty", 10)
    next_episode["ParentIndexNumber"] = 4
    next_episode["UserData"] = {}

    prepared = server.prepare_next_up([next_episode], [season_three, season_four])
    continue_keys = {server._dedupe_key(item) for item in prepared}
    watched, _ = server.build_watched(
        [],
        [season_four, season_three],
        6,
        continue_keys=continue_keys,
    )

    assert [item["season_label"] for item in watched] == ["S3"]
    assert server.shape_item(prepared[0], queue_source="continue")["season_label"] == "S4"


def test_activity_completion_dates_are_user_scoped_and_latest_wins():
    server = load_server()
    events = [
        {"Type": "playback.stop", "Name": "Charm finished A", "ItemId": "a", "Date": "2026-07-17T10:00:00Z"},
        {"Type": "playback.stop", "Name": "Charm finished A", "ItemId": "a", "Date": "2026-07-18T10:00:00Z"},
        {"Type": "playback.stop", "Name": "Other finished B", "ItemId": "b", "Date": "2026-07-19T10:00:00Z"},
    ]

    assert server._activity_completion_dates(events, "Charm", {"a", "b"}) == {
        "a": "2026-07-18T10:00:00Z"
    }


def test_fetch_keeps_queue_when_one_automatic_source_fails(monkeypatch):
    server = load_server()
    monkeypatch.setattr(server, "_resolve_user", lambda *args, **kwargs: ("user-1", "Charm"))
    monkeypatch.setattr(server, "_fetch_completed", lambda *args, **kwargs: [movie("done")])
    monkeypatch.setattr(server, "_fetch_resumable", lambda *args, **kwargs: [movie("resume", progress=35)])
    monkeypatch.setattr(server, "_fetch_latest_media", lambda *args, **kwargs: [movie("new")])
    monkeypatch.setattr(server, "_fetch_series_metadata", lambda *args, **kwargs: {})

    data = server.fetch(
        {"user_id": "user-1", "recent_limit": 3, "queue_limit": 3},
        {"emby_base_url": "https://emby.example", "emby_api_key": "secret"},
        ctx={},
    )

    assert data["user_name"] == "Charm"
    assert [item["id"] for item in data["automatic_queue"]] == ["resume", "new"]
    assert data["queue_error"] == ""


def test_client_uses_three_by_two_watched_and_continue_wall():
    client = load_client()

    assert f'<strong>{load_manifest()["name"]}</strong>' in client
    assert "RECENTLY WATCHED" in client
    assert "UP NEXT" in client
    assert 'frag !== "queue"' in client
    assert 'frag !== "recent"' in client
    assert "#148849" in client
    assert "#d7a900" in client
    assert "#d7262e" in client
    assert "object-fit:contain" in client
    assert "width:min(100%,160px)" in client
    assert "state-badge" not in client
    assert "progress-label" not in client
    assert "season_played_episodes" in client
    assert "NOTHING TO CONTINUE" in client
    assert "monthly_watched_count" in client
    assert "monthly_added_count" in client
    assert "grid-template-columns:repeat(3" in client
    assert "grid-template-rows:repeat(2" in client
    assert "data.recent_error" in client
    assert "data.queue_error" in client
    assert "_studio_sample" in client
    assert "STUDIO_SAMPLE" in client
    assert "rotten-tomatoes-brand.svg" in client
    assert "imdb-brand.svg" in client
    assert "poster-ratings" in client
    assert "poster-studio" in client
    assert ".poster-rating.rating-imdb img" in client
    assert client.index("ratings.map(ratingBadge)") < client.index('esc(item.subtitle || "")')
    assert "saturate(2460%)" not in client
    assert "saturate(3618%)" not in client


def test_rating_logos_keep_independent_brand_colours():
    static_dir = ROOT / "static"
    imdb = ET.parse(static_dir / "imdb-brand.svg").getroot()
    tomato = ET.parse(static_dir / "rotten-tomatoes-brand.svg").getroot()
    namespace = {"svg": "http://www.w3.org/2000/svg"}

    assert {path.attrib.get("fill") for path in imdb.findall("svg:path", namespace)} == {
        "#F5C518",
        "#1B1A16",
    }
    assert {path.attrib.get("fill") for path in tomato.findall("svg:path", namespace)} == {
        "#FA320A",
        "#4FA83D",
    }


def test_movie_and_episode_share_the_same_metadata_shape():
    server = load_server()

    shaped_movie = server.shape_item(movie("movie-1"))
    shaped_episode = server.shape_item(episode("episode-1", "show-a", 1))

    assert shaped_movie["subtitle"] == "Drama · 2026 · PG-13 · 2h 8m"
    assert shaped_episode["subtitle"] == "Drama · 2025 · TV-MA · 52m"
    assert shaped_movie["ratings"] == [
        {"source": "imdb", "label": "IMDb", "value": "8.4"},
        {"source": "tomato", "label": "Tomato", "value": "94%"},
    ]
    assert shaped_episode["ratings"] == [
        {"source": "imdb", "label": "IMDb", "value": "8.7"},
        {"source": "tomato", "label": "Tomato", "value": "96%"},
    ]


def test_poster_urls_use_internal_proxy_without_api_key():
    server = load_server()

    shaped = server.shape_item(movie("movie-1"), queue_source="new_movie")

    assert shaped["poster_url"] == "/plugins/emby_library_wall/image/movie-1"
    assert "api_key" not in shaped["poster_url"]


def test_unenriched_episode_posters_prefer_the_series_over_the_season():
    server = load_server()
    item = episode("episode-1", "show-a", 1)
    item["SeasonId"] = "season-a"

    shaped = server.shape_item(item)

    assert shaped["poster_url"] == "/plugins/emby_library_wall/image/show-a"


def test_client_replaces_broken_poster_images_with_the_designed_fallback():
    client = load_client()

    assert "armPosterFallbacks" in client
    assert "img[data-poster]" in client
    assert 'image.addEventListener("error"' in client
    assert "template[data-poster-fallback]" in client
