"""Offline tests for collection, retries, review file and counts."""

import csv
import json
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
import requests

import collect
from privacy import hash_channel_id, load_id_map

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
CUTOFF = NOW - timedelta(days=450)


def api_time(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def make_rows(creator_id, dates, followers=1000, now=NOW):
    return [
        {
            "platform": "youtube",
            "creator_id": creator_id,
            "date": date,
            "text": "Made-up title",
            "views": 10,
            "likes": 2,
            "followers": followers,
            "collected_at": now,
        }
        for date in dates
    ]


def dates_between(count, start_days_ago, end_days_ago):
    if count == 1:
        return [NOW - timedelta(days=start_days_ago)]
    step = (start_days_ago - end_days_ago) / (count - 1)
    return [NOW - timedelta(days=start_days_ago - i * step) for i in range(count)]


def fake_channel(
    uploads,
    videos,
    subscribers=None,
    hidden_subs=False,
    title="Made-up Channel",
    description="",
):
    return {
        "uploads": uploads,
        "videos": videos,
        "subscribers": subscribers,
        "hidden_subs": hidden_subs,
        "title": title,
        "description": description,
    }


def make_fake_api(
    channels,
    search_items,
    calls=None,
    quota_search_after=None,
    quota_playlists=(),
    error_playlists=(),
    search_batches=None,
):
    """Build a fake api_get backed by made-up channels and videos."""
    if calls is None:
        calls = []
    state = {"search_calls": 0}

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append((endpoint, dict(params)))
        if endpoint == "search":
            state["search_calls"] += 1
            if quota_search_after is not None and state["search_calls"] > quota_search_after:
                raise RuntimeError(f"{collect.QUOTA_ERROR_PREFIX}search")
            if search_batches is not None:
                position = state["search_calls"] - 1
                batch = search_batches[position] if position < len(search_batches) else []
            else:
                batch = search_items
            return {"items": [{"id": {"channelId": channel_id}} for channel_id in batch]}

        if endpoint == "channels":
            items = []
            for channel_id in params["id"].split(","):
                channel = channels.get(channel_id)
                if not channel:
                    continue
                stats = {}
                if channel.get("subscribers") is not None:
                    stats["subscriberCount"] = str(channel["subscribers"])
                if channel.get("hidden_subs"):
                    stats["hiddenSubscriberCount"] = True
                items.append(
                    {
                        "id": channel_id,
                        "snippet": {
                            "title": channel.get("title", "Made-up Channel"),
                            "description": channel.get("description", ""),
                        },
                        "contentDetails": {"relatedPlaylists": {"uploads": channel["uploads"]}},
                        "statistics": stats,
                    }
                )
            return {"items": items}

        if endpoint == "playlistItems":
            playlist_id = params["playlistId"]
            if playlist_id in quota_playlists:
                raise RuntimeError(f"{collect.QUOTA_ERROR_PREFIX}playlistItems")
            if playlist_id in error_playlists:
                raise RuntimeError("YouTube API request failed for playlistItems: HTTP 404 (playlistNotFound).")
            for channel in channels.values():
                if channel["uploads"] != playlist_id:
                    continue
                items = []
                for video_id, days_ago, title, views, likes in channel["videos"]:
                    items.append(
                        {
                            "contentDetails": {
                                "videoId": video_id,
                                "videoPublishedAt": api_time(NOW - timedelta(days=days_ago)),
                            }
                        }
                    )
                return {"items": items}
            return {"items": []}

        if endpoint == "videos":
            items = []
            for video_id in params["id"].split(","):
                for channel in channels.values():
                    for saved_id, days_ago, title, views, likes in channel["videos"]:
                        if saved_id != video_id:
                            continue
                        stats = {}
                        if views is not None:
                            stats["viewCount"] = str(views)
                        if likes is not None:
                            stats["likeCount"] = str(likes)
                        items.append(
                            {
                                "id": video_id,
                                "snippet": {
                                    "title": title,
                                    "publishedAt": api_time(NOW - timedelta(days=days_ago)),
                                },
                                "statistics": stats,
                            }
                        )
            return {"items": items}

        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    return fake_api_get


def make_response(status=200, body=None, ok=None):
    if ok is None:
        ok = 200 <= status < 300
    return types.SimpleNamespace(
        ok=ok,
        status_code=status,
        json=lambda: body if body is not None else {},
    )


def test_parse_count_keeps_missing_empty_not_zero():
    assert collect.parse_count("0") == 0
    assert collect.parse_count("123") == 123
    assert pd.isna(collect.parse_count(None))
    assert pd.isna(collect.parse_count(""))
    assert pd.isna(collect.parse_count("not-a-number"))


def test_api_get_network_error_is_retried_then_reported_without_key(monkeypatch):
    calls = []
    sleeps = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        raise requests.ConnectionError("https://example.test/?key=SUPER_SECRET_KEY")

    monkeypatch.setattr(collect.requests, "get", fake_get)
    monkeypatch.setattr(collect.time, "sleep", sleeps.append)
    error_counts = {}

    with pytest.raises(RuntimeError) as error:
        collect.api_get("search", {"q": "skincare"}, "SUPER_SECRET_KEY", error_counts)

    assert len(calls) == collect.MAX_ATTEMPTS
    assert sleeps == [2, 4, 8]
    assert "SUPER_SECRET_KEY" not in str(error.value)
    assert "network error" in str(error.value)
    assert error_counts == {("search", 0, "networkError"): collect.MAX_ATTEMPTS}


def test_api_get_timeout_is_temporary(monkeypatch):
    calls = []
    sleeps = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise requests.Timeout("timed out")
        return make_response(200, {"items": []})

    monkeypatch.setattr(collect.requests, "get", fake_get)
    monkeypatch.setattr(collect.time, "sleep", sleeps.append)
    error_counts = {}

    data = collect.api_get("videos", {"id": "v1"}, "SUPER_SECRET_KEY", error_counts)

    assert data == {"items": []}
    assert len(calls) == 2
    assert sleeps == [2]
    assert error_counts == {("videos", 0, "timeout"): 1}


def test_api_get_http_error_returns_only_reason_and_does_not_retry(monkeypatch):
    calls = []
    response = make_response(
        403,
        {
            "error": {
                "message": "Bad key SUPER_SECRET_KEY",
                "errors": [{"reason": "keyInvalid"}],
            }
        },
    )

    def fake_get(*args, **kwargs):
        calls.append(1)
        return response

    monkeypatch.setattr(collect.requests, "get", fake_get)
    error_counts = {}
    with pytest.raises(RuntimeError) as error:
        collect.api_get("videos", {"id": "v1"}, "SUPER_SECRET_KEY", error_counts)
    message = str(error.value)
    assert len(calls) == 1
    assert "HTTP 403" in message
    assert "keyInvalid" in message
    assert "SUPER_SECRET_KEY" not in message
    assert not collect.is_quota_error(error.value)
    assert not collect.is_temporary_error(error.value)
    assert error_counts == {("videos", 403, "keyInvalid"): 1}


def test_api_get_quota_error_is_not_retried_or_logged_as_error(monkeypatch):
    calls = []
    response = make_response(
        403,
        {
            "error": {
                "message": "Quota exceeded for key SUPER_SECRET_KEY",
                "errors": [{"reason": "quotaExceeded"}],
            }
        },
    )

    def fake_get(*args, **kwargs):
        calls.append(1)
        return response

    monkeypatch.setattr(collect.requests, "get", fake_get)
    error_counts = {}
    with pytest.raises(RuntimeError) as error:
        collect.api_get("playlistItems", {"playlistId": "UU1"}, "SUPER_SECRET_KEY", error_counts)
    assert len(calls) == 1
    assert collect.is_quota_error(error.value)
    assert not collect.is_temporary_error(error.value)
    assert error_counts == {}
    assert "SUPER_SECRET_KEY" not in str(error.value)


def test_api_get_retries_rate_limit_and_temporary_server_errors(monkeypatch):
    responses = [
        make_response(
            403,
            {"error": {"errors": [{"reason": "rateLimitExceeded"}]}},
        ),
        make_response(
            503,
            {"error": {"errors": [{"reason": "backendError"}]}},
        ),
        make_response(200, {"items": [{"id": "ok"}]}),
    ]
    calls = []
    sleeps = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        return responses.pop(0)

    monkeypatch.setattr(collect.requests, "get", fake_get)
    monkeypatch.setattr(collect.time, "sleep", sleeps.append)
    error_counts = {}

    data = collect.api_get("playlistItems", {"playlistId": "UU1"}, "SUPER_SECRET_KEY", error_counts)

    assert data == {"items": [{"id": "ok"}]}
    assert len(calls) == 3
    assert sleeps == [2, 4]
    assert error_counts == {
        ("playlistItems", 403, "rateLimitExceeded"): 1,
        ("playlistItems", 503, "backendError"): 1,
    }


def test_api_get_stops_after_retry_limit(monkeypatch):
    calls = []
    sleeps = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        return make_response(
            429,
            {"error": {"errors": [{"reason": "rateLimitExceeded"}]}},
        )

    monkeypatch.setattr(collect.requests, "get", fake_get)
    monkeypatch.setattr(collect.time, "sleep", sleeps.append)
    error_counts = {}

    with pytest.raises(RuntimeError) as error:
        collect.api_get("videos", {"id": "v1"}, "SUPER_SECRET_KEY", error_counts)

    assert len(calls) == collect.MAX_ATTEMPTS
    assert sleeps == [2, 4, 8]
    assert collect.is_temporary_error(error.value)
    assert error_counts == {("videos", 429, "rateLimitExceeded"): collect.MAX_ATTEMPTS}


def test_api_get_does_not_retry_not_found(monkeypatch):
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        return make_response(
            404,
            {"error": {"errors": [{"reason": "playlistNotFound"}]}},
        )

    monkeypatch.setattr(collect.requests, "get", fake_get)
    error_counts = {}
    with pytest.raises(RuntimeError) as error:
        collect.api_get("playlistItems", {"playlistId": "UU1"}, "SUPER_SECRET_KEY", error_counts)
    assert len(calls) == 1
    assert not collect.is_temporary_error(error.value)
    assert error_counts == {("playlistItems", 404, "playlistNotFound"): 1}


def test_error_summary_roundtrip_merge_and_format(tmp_path):
    path = tmp_path / "private" / "error_log.json"
    first = {
        ("search", 503, "backendError"): 2,
        ("playlistItems", 403, "rateLimitExceeded"): 1,
    }
    collect.save_error_counts(first, path)
    loaded = collect.load_error_counts(path)
    assert loaded == first

    merged = collect.merge_error_counts(loaded, {("playlistItems", 403, "rateLimitExceeded"): 2})
    text = collect.format_error_counts(merged)
    assert text.splitlines() == [
        "Earlier errors:",
        "method=playlistItems status=403 reason=rateLimitExceeded count=3",
        "method=search status=503 reason=backendError count=2",
    ]
    assert collect.format_error_counts({}) == "Earlier errors: 0"


def test_error_summary_rejects_bad_file(tmp_path):
    path = tmp_path / "error_log.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError):
        collect.load_error_counts(path)
    path.write_text('[{"method": "search"}]', encoding="utf-8")
    with pytest.raises(RuntimeError):
        collect.load_error_counts(path)


def test_search_words_cover_all_topics_and_stay_under_search_quota():
    words = collect.SEARCH_WORDS
    assert len(words) > collect.SEARCH_WORDS_PER_RUN
    assert len(set(words)) == len(words)
    assert collect.SEARCH_WORDS_PER_RUN == 96
    assert len(collect.select_search_words(0)) <= 100
    assert set(collect.TOPIC_SEARCH_WORDS) == {
        "skincare",
        "sunscreen",
        "beauty",
        "makeup",
        "outdoor",
        "hiking",
        "travel",
        "wellness",
        "fitness",
        "lifestyle",
        "indian_hinglish",
    }
    for group in collect.TOPIC_SEARCH_WORDS.values():
        assert group
        assert all(word in words for word in group)
    for required in [
        "skincare",
        "sunscreen",
        "SPF",
        "makeup",
        "beauty",
        "outdoor",
        "hiking",
        "travel",
        "wellness",
        "fitness",
        "lifestyle",
        "Indian skincare",
        "desi skincare",
        "gharelu nuskhe",
        "sunscreen kaise lagaye",
        "chehre ki dekhbhal",
        "multani mitti",
        "trekking India",
        "hiking in Hindi",
        "travel kaise kare",
        "fitness kaise kare",
        "yoga in Hindi",
        "sunscreen no white cast",
        "sunscreen under makeup",
        "everyday makeup",
        "makeup for beginners",
        "outdoor activities",
        "hair care tips",
        "garmi mein skincare",
        "monsoon skincare",
        "face pack kaise banaye",
    ]:
        assert required in words


def test_search_rotation_slices_wrap_and_cover_every_topic():
    first = collect.select_search_words(0)
    assert len(first) == collect.SEARCH_WORDS_PER_RUN
    assert first == collect.SEARCH_WORDS[:collect.SEARCH_WORDS_PER_RUN]
    for group in collect.TOPIC_SEARCH_WORDS.values():
        assert any(word in first for word in group)

    wrapped = collect.select_search_words(len(collect.SEARCH_WORDS) - 10)
    assert len(wrapped) == collect.SEARCH_WORDS_PER_RUN
    assert wrapped[:10] == collect.SEARCH_WORDS[-10:]
    assert wrapped[10:] == collect.SEARCH_WORDS[:collect.SEARCH_WORDS_PER_RUN - 10]

    assert collect.next_search_rotation(0, 96) == 96
    assert collect.next_search_rotation(len(collect.SEARCH_WORDS) - 10, 96) == 86


def test_search_rotation_file_roundtrip_and_rejects_bad_file(tmp_path):
    path = tmp_path / "private" / "search_rotation.json"
    assert collect.load_search_rotation(path) == 0
    collect.save_search_rotation(96, path)
    assert collect.load_search_rotation(path) == 96

    path.write_text('{"next_index": -1}', encoding="utf-8")
    with pytest.raises(RuntimeError):
        collect.load_search_rotation(path)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(RuntimeError):
        collect.load_search_rotation(path)


def test_search_uses_only_the_chosen_daily_slice(monkeypatch):
    calls = []
    words = collect.select_search_words(96)

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append((endpoint, params, api_key))
        return {"items": [{"id": {"channelId": f"channel-{params['q']}"}}]}

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    channel_lists, quota_reached, errors = collect.search_channel_lists(
        "fake-api-key",
        search_words=words,
    )

    assert len(calls) == 96
    assert [params["q"] for _, params, _ in calls] == words
    assert all(endpoint == "search" for endpoint, _, _ in calls)
    assert all(params["type"] == "channel" for _, params, _ in calls)
    assert all(key == "fake-api-key" for _, _, key in calls)
    assert len(channel_lists) == len(words)
    assert quota_reached is False
    assert errors == 0


def test_search_stops_cleanly_on_quota_and_keeps_partial_lists(monkeypatch):
    calls = []

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append(params["q"])
        if len(calls) == 3:
            raise RuntimeError(f"{collect.QUOTA_ERROR_PREFIX}search")
        return {"items": [{"id": {"channelId": f"channel-{len(calls)}"}}]}

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    channel_lists, quota_reached, errors = collect.search_channel_lists("fake-api-key")

    assert len(calls) == 3
    assert len(channel_lists) == 2
    assert quota_reached is True
    assert errors == 0


def test_search_skips_keyword_after_temporary_error_limit(monkeypatch):
    calls = []

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append(params["q"])
        if len(calls) == 1:
            error = RuntimeError("temporary failure")
            error.temporary = True
            raise error
        return {"items": [{"id": {"channelId": f"channel-{len(calls)}"}}]}

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    channel_lists, quota_reached, errors = collect.search_channel_lists("fake-api-key")

    assert len(calls) == collect.SEARCH_WORDS_PER_RUN
    assert len(channel_lists) == collect.SEARCH_WORDS_PER_RUN - 1
    assert quota_reached is False
    assert errors == 1


def test_pick_channels_round_robin_dedupes_excludes_and_caps():
    lists = [["a", "b", "c"], ["b", "d"], ["e"]]
    assert collect.pick_channels(lists, limit=0) == []
    assert collect.pick_channels(lists, limit=3) == ["a", "b", "e"]
    assert collect.pick_channels(lists, limit=4) == ["a", "b", "e", "d"]
    assert collect.pick_channels(lists, limit=5) == ["a", "b", "e", "d", "c"]
    assert collect.pick_channels(lists, limit=4, exclude_ids={"b", "e"}) == ["a", "d", "c"]

    many = [[f"channel-{index}" for index in range(2100)]]
    picked = collect.pick_channels(many, limit=5000)
    assert collect.MAX_CHANNELS == 1875
    assert len(picked) == 1875
    assert len(set(picked)) == 1875


def test_get_channels_reads_followers_names_and_keeps_hidden_empty(monkeypatch):
    def fake_api_get(endpoint, params, api_key, error_counts=None):
        assert endpoint == "channels"
        return {
            "items": [
                {
                    "id": "c1",
                    "snippet": {"title": "Name One", "description": "Sunscreen reviews"},
                    "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
                    "statistics": {"subscriberCount": "1234"},
                },
                {
                    "id": "c2",
                    "snippet": {"title": "Name Two", "description": "Beauty and makeup"},
                    "contentDetails": {"relatedPlaylists": {"uploads": "UU2"}},
                    "statistics": {"hiddenSubscriberCount": True, "subscriberCount": "999"},
                },
                {
                    "id": "c3",
                    "contentDetails": {"relatedPlaylists": {"uploads": "UU3"}},
                    "statistics": {},
                },
            ]
        }

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    info = collect.get_channels(["c1", "c2", "c3"], "fake-key")

    assert info["c1"] == {
        "channel_name": "Name One",
        "description": "Sunscreen reviews",
        "uploads_playlist_id": "UU1",
        "followers": 1234,
    }
    assert info["c2"]["channel_name"] == "Name Two"
    assert info["c2"]["description"] == "Beauty and makeup"
    assert pd.isna(info["c2"]["followers"])
    assert info["c3"]["channel_name"] == ""
    assert info["c3"]["description"] == ""
    assert pd.isna(info["c3"]["followers"])


def test_upload_ids_stop_at_cutoff(monkeypatch):
    calls = []

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append(params)
        return {
            "items": [
                {"contentDetails": {"videoId": "new-1", "videoPublishedAt": api_time(CUTOFF + timedelta(days=5))}},
                {"contentDetails": {"videoId": "new-2", "videoPublishedAt": api_time(CUTOFF)}},
                {"snippet": {"publishedAt": api_time(CUTOFF - timedelta(seconds=1))}, "contentDetails": {"videoId": "old-1"}},
                {"snippet": {"publishedAt": api_time(CUTOFF - timedelta(days=10))}, "contentDetails": {"videoId": "old-2"}},
            ],
            "nextPageToken": "next-page",
        }

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    video_ids = collect.get_upload_video_ids("UU1", CUTOFF, "fake-key")

    assert video_ids == ["new-1", "new-2"]
    assert len(calls) == 1
    assert calls[0]["playlistId"] == "UU1"


def test_upload_ids_respect_page_cap(monkeypatch):
    calls = []

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append(params.get("pageToken"))
        page = len(calls)
        items = [
            {"contentDetails": {"videoId": f"v{page}-{index}", "videoPublishedAt": api_time(NOW - timedelta(days=1))}}
            for index in range(2)
        ]
        return {"items": items, "nextPageToken": f"token-{page}"}

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    video_ids = collect.get_upload_video_ids("UU1", CUTOFF, "fake-key", max_pages=2)

    assert calls == [None, "token-1"]
    assert video_ids == ["v1-0", "v1-1", "v2-0", "v2-1"]


def test_get_videos_batches_and_keeps_missing_likes(monkeypatch):
    calls = []

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        assert endpoint == "videos"
        batch = params["id"].split(",")
        calls.append(batch)
        items = []
        for video_id in batch:
            stats = {"viewCount": "0"} if video_id == "v0" else {"viewCount": "10", "likeCount": "3"}
            items.append(
                {
                    "id": video_id,
                    "snippet": {"title": f"Title {video_id}", "publishedAt": api_time(NOW - timedelta(days=2))},
                    "statistics": stats,
                }
            )
        return {"items": items}

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    video_ids = [f"v{index}" for index in range(55)]
    videos = collect.get_videos(video_ids, "fake-key")

    assert [len(batch) for batch in calls] == [50, 5]
    assert len(videos) == 55
    assert videos[0]["views"] == 0
    assert pd.isna(videos[0]["likes"])
    assert videos[1]["likes"] == 3


def test_collect_channel_rows_filters_again_by_publish_date(monkeypatch):
    def fake_upload_ids(playlist_id, cutoff, api_key, max_pages=collect.MAX_UPLOAD_PAGES, error_counts=None):
        return ["recent", "too-old", "no-date"]

    def fake_videos(video_ids, api_key, error_counts=None):
        return [
            {"video_id": "recent", "title": "Recent", "published_at": CUTOFF + timedelta(days=1), "views": 5, "likes": pd.NA},
            {"video_id": "too-old", "title": "Old", "published_at": CUTOFF - timedelta(days=1), "views": 1, "likes": 1},
            {"video_id": "no-date", "title": "Bad date", "published_at": None, "views": pd.NA, "likes": pd.NA},
        ]

    monkeypatch.setattr(collect, "get_upload_video_ids", fake_upload_ids)
    monkeypatch.setattr(collect, "get_videos", fake_videos)
    rows = collect.collect_channel_rows("hashed-creator", 500, "UU1", CUTOFF, NOW, "fake-key")

    assert len(rows) == 1
    assert rows[0]["text"] == "Recent"
    assert rows[0]["creator_id"] == "hashed-creator"
    assert rows[0]["followers"] == 500
    assert rows[0]["collected_at"] == NOW
    assert pd.isna(rows[0]["likes"])


def test_posts_frame_keeps_nulls_and_roundtrips(tmp_path):
    raw_channel_id = "UC_RAW_CHANNEL_ID_SHOULD_NOT_BE_SAVED"
    creator_id = hash_channel_id(raw_channel_id, "fake-salt")
    rows = [
        {
            "platform": "youtube",
            "creator_id": creator_id,
            "date": NOW - timedelta(days=3),
            "text": "Missing stats video",
            "views": pd.NA,
            "likes": 0,
            "followers": pd.NA,
            "collected_at": NOW,
        },
        {
            "platform": "youtube",
            "creator_id": creator_id,
            "date": NOW - timedelta(days=2),
            "text": "Zero views video",
            "views": 0,
            "likes": pd.NA,
            "followers": 1234,
            "collected_at": NOW,
        },
    ]
    frame = collect.rows_to_frame(rows)

    assert list(frame.columns) == collect.POST_COLUMNS
    assert str(frame["views"].dtype) == "Int64"
    assert str(frame["likes"].dtype) == "Int64"
    assert str(frame["followers"].dtype) == "Int64"
    assert str(frame["date"].dtype) in ("datetime64[ns, UTC]", "datetime64[us, UTC]")
    assert pd.isna(frame.loc[0, "views"])
    assert frame.loc[0, "likes"] == 0
    assert frame.loc[1, "views"] == 0
    assert pd.isna(frame.loc[1, "likes"])
    assert raw_channel_id not in set(frame["creator_id"])

    path = tmp_path / "posts.parquet"
    collect.save_posts(frame, path)
    loaded = collect.load_posts(path)

    assert len(loaded) == 2
    assert pd.isna(loaded.loc[0, "views"])
    assert pd.isna(loaded.loc[0, "followers"])
    assert loaded.loc[0, "likes"] == 0
    assert loaded.loc[1, "views"] == 0
    assert pd.isna(loaded.loc[1, "likes"])
    assert raw_channel_id.encode("utf-8") not in path.read_bytes()


def test_append_rows_and_replace_creator_rows_keep_dtypes():
    existing = collect.rows_to_frame(make_rows("creator-a", [NOW - timedelta(days=1)]))
    existing = collect.append_rows(existing, make_rows("creator-b", [NOW - timedelta(days=2)], followers=pd.NA))
    existing = collect.append_rows(existing, make_rows("creator-c", [NOW - timedelta(days=3)]))

    assert len(existing) == 3
    assert str(existing["views"].dtype) == "Int64"
    assert pd.isna(existing.loc[existing["creator_id"] == "creator-b", "followers"].iloc[0])

    fresh_a = [
        {
            "platform": "youtube",
            "creator_id": "creator-a",
            "date": NOW - timedelta(days=4),
            "text": "Fresh A",
            "views": 99,
            "likes": pd.NA,
            "followers": 500,
            "collected_at": NOW,
        }
    ]
    replaced = collect.replace_creator_rows(existing, "creator-a", fresh_a)

    assert len(replaced) == 3
    assert set(replaced["creator_id"]) == {"creator-a", "creator-b", "creator-c"}
    assert replaced.loc[replaced["creator_id"] == "creator-a", "text"].tolist() == ["Fresh A"]
    assert pd.isna(replaced.loc[replaced["creator_id"] == "creator-a", "likes"].iloc[0])
    assert str(replaced["views"].dtype) == "Int64"

    removed = collect.replace_creator_rows(replaced, "creator-b", [])
    assert len(removed) == 2
    assert "creator-b" not in set(removed["creator_id"])


def test_empty_posts_frame_roundtrips(tmp_path):
    frame = collect.empty_posts_frame()
    path = tmp_path / "empty.parquet"
    collect.save_posts(frame, path)
    loaded = collect.load_posts(path)

    assert loaded.empty
    assert list(loaded.columns) == collect.POST_COLUMNS
    assert str(loaded["views"].dtype) == "Int64"


@pytest.mark.parametrize(
    "followers, expected",
    [
        (0, "<10k"),
        (9_999, "<10k"),
        (10_000, "10k-49,999"),
        (49_999, "10k-49,999"),
        (50_000, "50k-249,999"),
        (249_999, "50k-249,999"),
        (250_000, "250k-999,999"),
        (999_999, "250k-999,999"),
        (1_000_000, "1M+"),
        (50_000_000, "1M+"),
        (pd.NA, "unknown"),
    ],
)
def test_subscriber_band_boundaries(followers, expected):
    assert collect.subscriber_band(followers) == expected


def test_calculate_counts_with_qualification_and_band_boundaries():
    rows = []
    rows += make_rows(
        "creator-a",
        dates_between(38, 440, 50) + [NOW - timedelta(days=10), NOW - timedelta(days=5)],
        followers=10_000,
    )
    rows += make_rows(
        "creator-b",
        dates_between(39, 410, 40) + [NOW - timedelta(days=20), NOW - timedelta(days=10), NOW - timedelta(days=1)],
        followers=1_000_000,
    )
    rows += make_rows(
        "creator-c",
        dates_between(34, 400, 30) + [NOW - timedelta(days=20 - index) for index in range(5)],
        followers=5_000,
    )
    rows += make_rows(
        "creator-d",
        dates_between(40, 364, 30) + [NOW - timedelta(days=20 - index) for index in range(5)],
        followers=300_000,
    )
    rows += make_rows(
        "creator-e",
        dates_between(37, 365, 30) + [NOW - timedelta(days=20), NOW - timedelta(days=10), NOW],
        followers=pd.NA,
    )
    rows += make_rows(
        "creator-f",
        dates_between(39, 370, 29) + [NOW - timedelta(days=20), NOW - timedelta(days=10), NOW - timedelta(days=1)],
        followers=49_999,
    )
    posts = collect.rows_to_frame(rows)

    counts = collect.calculate_counts(posts, NOW)

    assert counts["channels"] == 6
    assert counts["qualifying"] == 4
    assert counts["bands"] == {
        "<10k": 0,
        "10k-49,999": 2,
        "50k-249,999": 0,
        "250k-999,999": 0,
        "1M+": 1,
        "unknown": 1,
    }
    assert counts["recent_3_plus"] == 3


def test_calculate_counts_on_empty_posts():
    counts = collect.calculate_counts(collect.empty_posts_frame(), NOW)

    assert counts["channels"] == 0
    assert counts["qualifying"] == 0
    assert counts["recent_3_plus"] == 0
    assert all(value == 0 for value in counts["bands"].values())


def test_format_counts_prints_counts_only():
    counts = {
        "channels": 6,
        "total_videos": 250,
        "missing_views": 7,
        "errors": 2,
        "quota_reached": 1,
        "qualifying": 4,
        "bands": {
            "<10k": 0,
            "10k-49,999": 2,
            "50k-249,999": 0,
            "250k-999,999": 0,
            "1M+": 1,
            "unknown": 1,
        },
        "recent_3_plus": 3,
        "sunscreen_mentions": 5,
    }
    text = collect.format_counts(counts)

    assert text.splitlines() == [
        "Channels collected: 6",
        "Total videos: 250",
        "Missing views: 7",
        "Errors: 2",
        "Quota reached: 1",
        "Usable channels (40+ videos spanning 365+ days): 4",
        "Subscriber bands: <10k=0, 10k-49,999=2, 50k-249,999=0, 250k-999,999=0, 1M+=1, unknown=1",
        "Recently active usable channels (3+ videos in the last 28 days): 3",
        "Sunscreen/SPF mentions: 5",
    ]


def test_count_sunscreen_mentions_matches_all_five_terms_case_insensitively():
    titles = [
        "Best SUNSCREEN",
        "My sun screen review",
        "Sunblock test",
        "sun block haul",
        "SPF 50 routine",
        "Beauty video",
        "Sunny day",
    ]
    rows = []
    for index, title in enumerate(titles):
        row = make_rows("creator-a", [NOW - timedelta(days=index)])[0]
        row["text"] = title
        rows.append(row)
    posts = collect.rows_to_frame(rows)

    assert collect.count_sunscreen_mentions(posts) == 5
    assert collect.count_sunscreen_mentions(collect.empty_posts_frame()) == 0


def test_print_counts_uses_tracked_channel_count(capsys):
    posts = collect.rows_to_frame(make_rows("creator-a", [NOW - timedelta(days=1)]))
    counts = collect.print_counts(posts, now=NOW, errors=1, quota_reached=False, channels=7)
    assert counts["channels"] == 7
    text = capsys.readouterr().out
    assert text.splitlines()[0] == "Channels collected: 7"


def test_save_review_file_builds_schema_suggestions_and_sorts(tmp_path):
    review_path = tmp_path / "private" / "review.csv"
    id_map = {
        "creator-a": {
            "channel_id": "raw-a",
            "channel_name": "Glow, Skin \"Test\"",
            "description": "Daily skincare tips",
        },
        "creator-b": {"channel_id": "raw-b", "channel_name": "Beauty Basics", "description": ""},
        "creator-c": {
            "channel_id": "raw-c",
            "channel_name": "Garden Channel",
            "description": "Home garden videos",
        },
        "creator-d": {"channel_id": "raw-d", "channel_name": "Mystery Channel", "description": ""},
    }
    rows = []
    for index, date in enumerate(dates_between(40, 440, 40)):
        row = make_rows("creator-a", [date])[0]
        row["text"] = f"Skincare video {index}"
        rows.append(row)
    rows[-1]["text"] = "Sunscreen routine"
    rows[-2]["text"] = "SPF review"
    rows += make_rows("creator-b", [NOW - timedelta(days=20), NOW - timedelta(days=10)])
    rows[-2]["text"] = "Beauty test"
    rows[-1]["text"] = "Makeup test"
    posts = collect.rows_to_frame(rows)

    collect.save_review_file(id_map, review_path, posts=posts)

    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == collect.REVIEW_COLUMNS
        saved = list(reader)

    assert [row["creator_id"] for row in saved] == [
        "creator-b",
        "creator-d",
        "creator-c",
        "creator-a",
    ]
    assert saved[0] == {
        "creator_id": "creator-b",
        "channel_name": "Beauty Basics",
        "description": "",
        "title_1": "Makeup test",
        "title_2": "Beauty test",
        "suggested": "unsure",
        "reason": "Topic match but not usable (videos=2, span_days=10).",
        "keep_remove": "",
    }
    assert saved[1] == {
        "creator_id": "creator-d",
        "channel_name": "Mystery Channel",
        "description": "",
        "title_1": "",
        "title_2": "",
        "suggested": "unsure",
        "reason": "Description and titles are too thin to judge.",
        "keep_remove": "",
    }
    assert saved[2] == {
        "creator_id": "creator-c",
        "channel_name": "Garden Channel",
        "description": "Home garden videos",
        "title_1": "",
        "title_2": "",
        "suggested": "remove",
        "reason": "No topic keyword match in name, description, or recent titles.",
        "keep_remove": "",
    }
    assert saved[3] == {
        "creator_id": "creator-a",
        "channel_name": "Glow, Skin \"Test\"",
        "description": "Daily skincare tips",
        "title_1": "Sunscreen routine",
        "title_2": "SPF review",
        "suggested": "keep",
        "reason": "Topic match and usable (40+ videos over 365+ days).",
        "keep_remove": "",
    }
    assert "Glow, Skin" in review_path.read_text(encoding="utf-8-sig")


def test_save_review_file_preserves_old_format_choices_and_expands_columns(tmp_path):
    review_path = tmp_path / "private" / "review.csv"
    review_path.parent.mkdir(parents=True)
    review_path.write_text(
        "creator_id,channel_name,keep_remove\n"
        "creator-a,Old A Name,remove\n"
        "creator-b,Old B Name,keep\n",
        encoding="utf-8-sig",
    )
    new_map = {
        "creator-a": {
            "channel_id": "raw-a",
            "channel_name": "Renamed Channel",
            "description": "Sunscreen reviews",
        },
        "creator-b": {
            "channel_id": "raw-b",
            "channel_name": "Second Name",
            "description": "Makeup tips",
        },
        "creator-c": {"channel_id": "raw-c", "channel_name": "Third Name", "description": ""},
    }
    collect.save_review_file(new_map, review_path, posts=collect.empty_posts_frame())

    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == collect.REVIEW_COLUMNS
        saved = {row["creator_id"]: row for row in reader}

    assert saved["creator-a"]["keep_remove"] == "remove"
    assert saved["creator-a"]["channel_name"] == "Renamed Channel"
    assert saved["creator-a"]["description"] == "Sunscreen reviews"
    assert saved["creator-a"]["suggested"] == "unsure"
    assert saved["creator-b"]["keep_remove"] == "keep"
    assert saved["creator-c"]["keep_remove"] == ""
    assert saved["creator-c"]["suggested"] == "unsure"


def test_review_choice_is_preserved_on_later_saves(tmp_path):
    review_path = tmp_path / "private" / "review.csv"
    first_map = {
        "creator-a": {"channel_id": "raw-a", "channel_name": "First Name", "description": "Skincare"},
        "creator-b": {"channel_id": "raw-b", "channel_name": "Second Name", "description": "Beauty"},
    }
    collect.save_review_file(first_map, review_path, posts=collect.empty_posts_frame())
    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if row["creator_id"] == "creator-a":
            row["keep_remove"] = "keep"
    with review_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=collect.REVIEW_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    second_map = dict(first_map)
    second_map["creator-a"] = {
        "channel_id": "raw-a",
        "channel_name": "Renamed Channel",
        "description": "Skincare",
    }
    second_map["creator-c"] = {"channel_id": "raw-c", "channel_name": "Third Name", "description": "Travel"}
    collect.save_review_file(second_map, review_path, posts=collect.empty_posts_frame())

    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        saved = {row["creator_id"]: row for row in csv.DictReader(handle)}
    assert saved["creator-a"]["keep_remove"] == "keep"
    assert saved["creator-a"]["channel_name"] == "Renamed Channel"
    assert saved["creator-b"]["keep_remove"] == ""
    assert saved["creator-c"]["keep_remove"] == ""


def test_load_review_rows_rejects_bad_format_or_decision(tmp_path):
    review_path = tmp_path / "review.csv"
    review_path.write_text("channel_name\nSome Name\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        collect.load_review_rows(review_path)
    review_path.write_text("creator_id,keep_remove\ncreator-a,maybe\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        collect.load_review_rows(review_path)


def test_review_and_error_files_are_private_and_gitignored():
    root = Path(__file__).resolve().parents[1]
    lines = {line.strip() for line in (root / ".gitignore").read_text(encoding="utf-8").splitlines()}
    assert collect.REVIEW_FILE.parts[0] == "private"
    assert collect.ERROR_LOG_FILE.parts[0] == "private"
    assert "private/" in lines
    assert "*.csv" in lines


def test_backfill_channel_metadata_fetches_only_missing_fields(tmp_path, monkeypatch):
    salt = "fake-salt"
    old_creator = hash_channel_id("raw-old", salt)
    named_creator = hash_channel_id("raw-named", salt)
    described_creator = hash_channel_id("raw-described", salt)
    id_map = {
        old_creator: {
            "channel_id": "raw-old",
            "uploads_playlist_id": "UU-old",
            "last_refreshed_at": api_time(NOW),
        },
        named_creator: {
            "channel_id": "raw-named",
            "channel_name": "Already Named",
            "uploads_playlist_id": "UU-named",
            "last_refreshed_at": api_time(NOW),
        },
        described_creator: {
            "channel_id": "raw-described",
            "channel_name": "Complete",
            "description": "Already described",
            "uploads_playlist_id": "UU-described",
            "last_refreshed_at": api_time(NOW),
        },
    }
    channels = {
        "raw-old": fake_channel("UU-old", [], title="Old Channel Name", description="Old description"),
        "raw-named": fake_channel("UU-named", [], title="Already Named", description="Named description"),
        "raw-described": fake_channel("UU-described", [], title="Complete", description="New description"),
    }
    calls = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, [], calls))

    quota_reached, errors, changed = collect.backfill_channel_metadata(id_map, "fake-key")

    assert quota_reached is False
    assert errors == 0
    assert changed is True
    assert id_map[old_creator]["channel_name"] == "Old Channel Name"
    assert id_map[old_creator]["description"] == "Old description"
    assert id_map[named_creator]["channel_name"] == "Already Named"
    assert id_map[named_creator]["description"] == "Named description"
    assert id_map[described_creator]["description"] == "Already described"
    assert len(calls) == 1
    assert calls[0][0] == "channels"
    assert calls[0][1]["part"] == "snippet"
    assert calls[0][1]["id"] == "raw-old,raw-named"


def test_collect_all_backfills_metadata_without_video_fetch_for_old_channels(tmp_path, monkeypatch):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    salt = "fake-salt"
    old_creator = hash_channel_id("raw-old", salt)
    id_path.parent.mkdir(parents=True)
    id_path.write_text(
        json.dumps(
            {
                old_creator: {
                    "channel_id": "raw-old",
                    "uploads_playlist_id": "UU-old",
                    "last_refreshed_at": api_time(NOW),
                }
            }
        ),
        encoding="utf-8",
    )
    channels = {
        "raw-old": fake_channel(
            "UU-old",
            [("v-old", 5, "Old video", 10, 1)],
            title="Old Channel Name",
            description="Old description",
        ),
        "raw-new": fake_channel(
            "UU-new",
            [("v-new", 6, "New video", 20, 2)],
            title="New Channel Name",
            description="New description",
        ),
    }
    calls = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, ["raw-old", "raw-new"], calls))

    result = collect.collect_all("fake-key", salt, now=NOW, data_file=data_path, id_file=id_path)

    assert result["new_channels"] == 1
    assert len(result["posts"]) == 1
    assert result["searched"] is True
    assert result["next_search_rotation"] == collect.SEARCH_WORDS_PER_RUN
    channels_calls = [params for endpoint, params in calls if endpoint == "channels"]
    assert channels_calls[0]["part"] == "snippet"
    assert channels_calls[0]["id"] == "raw-old"
    assert channels_calls[1]["id"] == "raw-new"
    playlist_calls = [params for endpoint, params in calls if endpoint == "playlistItems"]
    assert [params["playlistId"] for params in playlist_calls] == ["UU-new"]
    video_calls = [params for endpoint, params in calls if endpoint == "videos"]
    assert video_calls[0]["id"] == "v-new"
    saved_map = load_id_map(id_path)
    assert saved_map[old_creator]["channel_name"] == "Old Channel Name"
    assert saved_map[old_creator]["description"] == "Old description"
    new_creator = hash_channel_id("raw-new", salt)
    assert saved_map[new_creator]["description"] == "New description"


def test_main_reports_missing_env_without_printing_secrets(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(collect, "ERROR_LOG_FILE", tmp_path / "private" / "error_log.json")
    monkeypatch.setattr(collect, "REVIEW_FILE", tmp_path / "private" / "review.csv")
    monkeypatch.delenv("YT_API_KEY", raising=False)
    monkeypatch.delenv("ID_SALT", raising=False)

    assert collect.main() == 1
    captured = capsys.readouterr()
    assert captured.out == "Earlier errors: 0\n"
    assert "YT_API_KEY" in captured.err


def test_main_end_to_end_with_fake_api(monkeypatch, capsys, tmp_path):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    review_path = tmp_path / "private" / "review.csv"
    error_log_path = tmp_path / "private" / "error_log.json"
    rotation_path = tmp_path / "private" / "search_rotation.json"
    monkeypatch.setenv("YT_API_KEY", "fake-api-key-value")
    monkeypatch.setenv("ID_SALT", "fake-salt-value")
    monkeypatch.setattr(collect, "DATA_FILE", data_path)
    monkeypatch.setattr(collect, "PRIVATE_FILE", id_path)
    monkeypatch.setattr(collect, "REVIEW_FILE", review_path)
    monkeypatch.setattr(collect, "ERROR_LOG_FILE", error_log_path)
    monkeypatch.setattr(collect, "SEARCH_ROTATION_FILE", rotation_path)
    monkeypatch.setattr(collect, "utc_now", lambda: NOW)

    channels = {
        "raw-channel-1": fake_channel(
            "UU1",
            [
                ("v1", 5, "Sunscreen test", 100, 7),
                ("v2", 10, "SPF test", 0, None),
            ],
            subscribers=1500,
            title="Raw Name One",
            description="Sunscreen and SPF reviews",
        ),
        "raw-channel-2": fake_channel(
            "UU2",
            [
                ("v3", 15, "Beauty test", None, 2),
                ("v-old", 500, "Old video", 9, 9),
            ],
            title="Raw Name Two",
        ),
    }
    calls = []
    monkeypatch.setattr(
        collect,
        "api_get",
        make_fake_api(channels, ["raw-channel-1", "raw-channel-2"], calls),
    )

    assert collect.main() == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "Earlier errors: 0",
        "Channels collected: 2",
        "Total videos: 3",
        "Missing views: 1",
        "Errors: 0",
        "Quota reached: 0",
        "Usable channels (40+ videos spanning 365+ days): 0",
        "Subscriber bands: <10k=0, 10k-49,999=0, 50k-249,999=0, 250k-999,999=0, 1M+=0, unknown=0",
        "Recently active usable channels (3+ videos in the last 28 days): 0",
        "Sunscreen/SPF mentions: 2",
    ]
    assert captured.err == ""
    for secret in [
        "fake-api-key-value",
        "fake-salt-value",
        "raw-channel-1",
        "raw-channel-2",
        "Raw Name One",
        "Raw Name Two",
        "Sunscreen test",
    ]:
        assert secret not in captured.out
        assert secret not in captured.err

    assert [endpoint for endpoint, _ in calls].count("search") == collect.SEARCH_WORDS_PER_RUN
    assert [endpoint for endpoint, _ in calls].count("channels") == 1
    assert [endpoint for endpoint, _ in calls].count("playlistItems") == 2
    assert [endpoint for endpoint, _ in calls].count("videos") == 2
    assert data_path.exists()
    assert id_path.exists()
    assert not error_log_path.exists()
    assert collect.load_search_rotation(rotation_path) == collect.SEARCH_WORDS_PER_RUN

    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        saved_review = list(csv.DictReader(handle))
    assert saved_review == [
        {
            "creator_id": hash_channel_id("raw-channel-1", "fake-salt-value"),
            "channel_name": "Raw Name One",
            "description": "Sunscreen and SPF reviews",
            "title_1": "Sunscreen test",
            "title_2": "SPF test",
            "suggested": "unsure",
            "reason": "Topic match but not usable (videos=2, span_days=5).",
            "keep_remove": "",
        },
        {
            "creator_id": hash_channel_id("raw-channel-2", "fake-salt-value"),
            "channel_name": "Raw Name Two",
            "description": "",
            "title_1": "Beauty test",
            "title_2": "",
            "suggested": "unsure",
            "reason": "Description and titles are too thin to judge.",
            "keep_remove": "",
        },
    ]

    posts = pd.read_parquet(data_path)
    assert len(posts) == 3
    assert "raw-channel-1" not in set(posts["creator_id"])
    assert "raw-channel-2" not in set(posts["creator_id"])
    assert posts["collected_at"].iloc[0] == pd.Timestamp(NOW)
    assert b"raw-channel-1" not in data_path.read_bytes()
    assert b"raw-channel-2" not in data_path.read_bytes()

    by_title = posts.set_index("text")
    assert by_title.loc["Sunscreen test", "views"] == 100
    assert by_title.loc["Sunscreen test", "likes"] == 7
    assert by_title.loc["Sunscreen test", "followers"] == 1500
    assert by_title.loc["SPF test", "views"] == 0
    assert pd.isna(by_title.loc["SPF test", "likes"])
    assert pd.isna(by_title.loc["Beauty test", "views"])
    assert by_title.loc["Beauty test", "likes"] == 2
    assert pd.isna(by_title.loc["Beauty test", "followers"])

    id_map = load_id_map(id_path)
    assert len(id_map) == 2
    assert {entry["channel_id"] for entry in id_map.values()} == {"raw-channel-1", "raw-channel-2"}
    assert all(entry["last_refreshed_at"] == api_time(NOW) for entry in id_map.values())
    assert "fake-api-key-value" not in id_path.read_text(encoding="utf-8")
    assert "fake-salt-value" not in id_path.read_text(encoding="utf-8")


def test_main_prints_earlier_errors_and_preserves_review_choices(monkeypatch, capsys, tmp_path):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    review_path = tmp_path / "private" / "review.csv"
    error_log_path = tmp_path / "private" / "error_log.json"
    rotation_path = tmp_path / "private" / "search_rotation.json"
    error_log_path.parent.mkdir(parents=True)
    collect.save_error_counts(
        {("playlistItems", 403, "rateLimitExceeded"): 2, ("search", 503, "backendError"): 1},
        error_log_path,
    )
    salt = "fake-salt-value"
    collect.save_review_file(
        {hash_channel_id("raw-one", salt): {"channel_id": "raw-one", "channel_name": "Old Name"}},
        review_path,
    )
    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["keep_remove"] = "remove"
    with review_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=collect.REVIEW_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    monkeypatch.setenv("YT_API_KEY", "fake-api-key-value")
    monkeypatch.setenv("ID_SALT", salt)
    monkeypatch.setattr(collect, "DATA_FILE", data_path)
    monkeypatch.setattr(collect, "PRIVATE_FILE", id_path)
    monkeypatch.setattr(collect, "REVIEW_FILE", review_path)
    monkeypatch.setattr(collect, "ERROR_LOG_FILE", error_log_path)
    monkeypatch.setattr(collect, "SEARCH_ROTATION_FILE", rotation_path)
    monkeypatch.setattr(collect, "utc_now", lambda: NOW)
    channels = {
        "raw-one": fake_channel("UU1", [("v1", 5, "Video 1", 10, 1)], title="New Name One"),
        "raw-two": fake_channel("UU2", [("v2", 6, "Video 2", 20, 2)], title="Name Two"),
    }
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, ["raw-one", "raw-two"], []))

    assert collect.main() == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert output.out.splitlines()[:4] == [
        "Earlier errors:",
        "method=playlistItems status=403 reason=rateLimitExceeded count=2",
        "method=search status=503 reason=backendError count=1",
        "Channels collected: 2",
    ]
    assert "Old Name" not in output.out
    assert "New Name One" not in output.out
    assert "raw-one" not in output.out

    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        saved = {row["creator_id"]: row for row in csv.DictReader(handle)}
    assert saved[hash_channel_id("raw-one", salt)] == {
        "creator_id": hash_channel_id("raw-one", salt),
        "channel_name": "New Name One",
        "description": "",
        "title_1": "Video 1",
        "title_2": "",
        "suggested": "unsure",
        "reason": "Description and titles are too thin to judge.",
        "keep_remove": "remove",
    }
    assert saved[hash_channel_id("raw-two", salt)]["keep_remove"] == ""
    assert saved[hash_channel_id("raw-two", salt)]["channel_name"] == "Name Two"


def test_rerun_skips_known_channels_and_accumulates_without_duplicates(tmp_path, monkeypatch):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    salt = "fake-salt"
    channels = {
        "raw-c1": fake_channel("UU-c1", [("v1", 5, "Video 1", 10, 1)], subscribers=100, title="Name c1"),
        "raw-c2": fake_channel("UU-c2", [("v2", 6, "Video 2", 20, 2)], subscribers=200, title="Name c2"),
        "raw-c3": fake_channel("UU-c3", [("v3", 7, "Video 3", 30, 3)], subscribers=300, title="Name c3"),
        "raw-c4": fake_channel("UU-c4", [("v-old", 500, "Ancient", 40, 4)], subscribers=400, title="Name c4"),
        "raw-c5": fake_channel("UU-c5", [("v5", 8, "Video 5", 50, 5)], subscribers=500, title="Name c5"),
    }
    search_items = ["raw-c1", "raw-c2"]
    calls_one = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, search_items, calls_one))
    result_one = collect.collect_all("fake-key", salt, now=NOW, data_file=data_path, id_file=id_path)
    assert result_one["new_channels"] == 2
    assert len(result_one["posts"]) == 2

    search_items[:] = ["raw-c1", "raw-c2", "raw-c3"]
    calls_two = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, search_items, calls_two))
    result_two = collect.collect_all("fake-key", salt, now=NOW, data_file=data_path, id_file=id_path)
    assert result_two["new_channels"] == 1
    assert len(result_two["posts"]) == 3
    channels_calls = [params for endpoint, params in calls_two if endpoint == "channels"]
    assert channels_calls[0]["id"] == "raw-c3"

    search_items[:] = ["raw-c1", "raw-c2", "raw-c3", "raw-c4"]
    calls_three = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, search_items, calls_three))
    result_three = collect.collect_all("fake-key", salt, now=NOW, data_file=data_path, id_file=id_path)
    assert result_three["new_channels"] == 1
    assert result_three["errors"] == 0
    assert len(result_three["posts"]) == 3
    assert len(load_id_map(id_path)) == 4

    search_items[:] = ["raw-c1", "raw-c2", "raw-c3", "raw-c4", "raw-c5"]
    calls_four = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, search_items, calls_four))
    result_four = collect.collect_all("fake-key", salt, now=NOW, data_file=data_path, id_file=id_path)
    assert result_four["new_channels"] == 1
    assert len(result_four["posts"]) == 4
    channels_calls = [params for endpoint, params in calls_four if endpoint == "channels"]
    assert channels_calls[0]["id"] == "raw-c5"

    posts = collect.load_posts(data_path)
    id_map = load_id_map(id_path)
    assert posts["creator_id"].nunique() == 4
    assert len(posts) == 4
    assert posts["text"].is_unique
    assert len(id_map) == 5
    assert {entry["channel_id"] for entry in id_map.values()} == {f"raw-c{i}" for i in range(1, 6)}
    assert {entry["channel_name"] for entry in id_map.values()} == {f"Name c{i}" for i in range(1, 6)}


def test_collect_all_caps_total_channels_and_skips_when_full(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "MAX_CHANNELS", 5)
    channels = {}
    search_items = []
    for index in range(7):
        channel_id = f"raw-{index:03d}"
        search_items.append(channel_id)
        channels[channel_id] = fake_channel(
            f"UU-{index:03d}",
            [(f"v-{index:03d}", 5, f"Video {index}", 10, 1)],
            subscribers=1000 + index,
            title=f"Name {index}",
        )
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "ids.json"
    calls = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, search_items, calls))

    result = collect.collect_all("fake-key", "fake-salt", now=NOW, data_file=data_path, id_file=id_path)

    assert result["new_channels"] == 5
    assert result["errors"] == 0
    assert result["quota_reached"] is False
    assert len(result["posts"]) == 5
    assert result["posts"]["creator_id"].nunique() == 5
    assert len(load_id_map(id_path)) == 5

    calls_again = []
    monkeypatch.setattr(collect, "api_get", make_fake_api(channels, search_items, calls_again))
    result_again = collect.collect_all("fake-key", "fake-salt", now=NOW, data_file=data_path, id_file=id_path)
    assert result_again["new_channels"] == 0
    assert result_again["quota_reached"] is False
    assert calls_again == []


def test_main_stops_cleanly_on_quota_and_resume_skips_saved_channels(monkeypatch, capsys, tmp_path):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    review_path = tmp_path / "private" / "review.csv"
    error_log_path = tmp_path / "private" / "error_log.json"
    rotation_path = tmp_path / "private" / "search_rotation.json"
    monkeypatch.setenv("YT_API_KEY", "fake-api-key-value")
    monkeypatch.setenv("ID_SALT", "fake-salt-value")
    monkeypatch.setattr(collect, "DATA_FILE", data_path)
    monkeypatch.setattr(collect, "PRIVATE_FILE", id_path)
    monkeypatch.setattr(collect, "REVIEW_FILE", review_path)
    monkeypatch.setattr(collect, "ERROR_LOG_FILE", error_log_path)
    monkeypatch.setattr(collect, "SEARCH_ROTATION_FILE", rotation_path)
    monkeypatch.setattr(collect, "utc_now", lambda: NOW)

    channels = {
        "raw-c1": fake_channel("UU-c1", [("v1", 5, "Video 1", 10, 1)], subscribers=100, title="Name One"),
        "raw-c2": fake_channel("UU-c2", [("v2", 6, "Video 2", 20, 2)], subscribers=200, title="Name Two"),
        "raw-c3": fake_channel("UU-c3", [("v3", 7, "Video 3", 30, 3)], subscribers=300, title="Name Three"),
    }
    calls_one = []
    monkeypatch.setattr(
        collect,
        "api_get",
        make_fake_api(channels, ["raw-c1", "raw-c2", "raw-c3"], calls_one, quota_playlists={"UU-c2"}),
    )

    assert collect.main() == 0
    first_output = capsys.readouterr()
    assert first_output.out.splitlines()[:7] == [
        "Earlier errors: 0",
        "Channels collected: 1",
        "Total videos: 1",
        "Missing views: 0",
        "Errors: 0",
        "Quota reached: 1",
        "Usable channels (40+ videos spanning 365+ days): 0",
    ]
    assert first_output.err == ""
    assert first_output.out.count("raw-c") == 0
    assert "Name " not in first_output.out
    assert len(load_id_map(id_path)) == 1
    assert len(collect.load_posts(data_path)) == 1
    with review_path.open("r", encoding="utf-8-sig", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 1

    calls_two = []
    monkeypatch.setattr(
        collect,
        "api_get",
        make_fake_api(channels, ["raw-c1", "raw-c2", "raw-c3"], calls_two),
    )
    assert collect.main() == 0
    second_output = capsys.readouterr()
    assert second_output.out.splitlines()[:7] == [
        "Earlier errors: 0",
        "Channels collected: 3",
        "Total videos: 3",
        "Missing views: 0",
        "Errors: 0",
        "Quota reached: 0",
        "Usable channels (40+ videos spanning 365+ days): 0",
    ]
    channels_calls = [params for endpoint, params in calls_two if endpoint == "channels"]
    assert channels_calls[0]["id"] == "raw-c2,raw-c3"
    assert len(load_id_map(id_path)) == 3
    assert len(collect.load_posts(data_path)) == 3


def test_channel_error_is_counted_skipped_and_retried(tmp_path, monkeypatch):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    channels = {
        "raw-c1": fake_channel("UU-c1", [("v1", 5, "Video 1", 10, 1)], subscribers=100, title="Name One"),
        "raw-c2": fake_channel("UU-c2", [("v2", 6, "Video 2", 20, 2)], subscribers=200, title="Name Two"),
        "raw-c3": fake_channel("UU-c3", [("v3", 7, "Video 3", 30, 3)], subscribers=300, title="Name Three"),
    }
    calls_one = []
    monkeypatch.setattr(
        collect,
        "api_get",
        make_fake_api(channels, ["raw-c1", "raw-c2", "raw-c3"], calls_one, error_playlists={"UU-c2"}),
    )
    first = collect.collect_all("fake-key", "fake-salt", now=NOW, data_file=data_path, id_file=id_path)
    assert first["new_channels"] == 2
    assert first["errors"] == 1
    assert first["quota_reached"] is False
    assert len(first["posts"]) == 2
    assert len(load_id_map(id_path)) == 2
    assert "raw-c2" not in {entry["channel_id"] for entry in load_id_map(id_path).values()}

    calls_two = []
    monkeypatch.setattr(
        collect,
        "api_get",
        make_fake_api(channels, ["raw-c1", "raw-c2", "raw-c3"], calls_two),
    )
    second = collect.collect_all("fake-key", "fake-salt", now=NOW, data_file=data_path, id_file=id_path)
    assert second["new_channels"] == 1
    assert second["errors"] == 0
    assert len(second["posts"]) == 3
    assert len(load_id_map(id_path)) == 3
    channels_calls = [params for endpoint, params in calls_two if endpoint == "channels"]
    assert channels_calls[0]["id"] == "raw-c2"


def test_search_quota_uses_partial_results_then_stops(tmp_path, monkeypatch):
    channels = {
        "raw-c1": fake_channel("UU-c1", [("v1", 5, "Video 1", 10, 1)], subscribers=100, title="Name One"),
        "raw-c2": fake_channel("UU-c2", [("v2", 6, "Video 2", 20, 2)], subscribers=200, title="Name Two"),
        "raw-c3": fake_channel("UU-c3", [("v3", 7, "Video 3", 30, 3)], subscribers=300, title="Name Three"),
    }
    calls = []
    fake_api = make_fake_api(
        channels,
        ["raw-c1", "raw-c2", "raw-c3"],
        calls,
        quota_search_after=2,
        search_batches=[["raw-c1"], ["raw-c2"], ["raw-c3"]],
    )
    monkeypatch.setattr(collect, "api_get", fake_api)
    result = collect.collect_all(
        "fake-key",
        "fake-salt",
        now=NOW,
        data_file=tmp_path / "data" / "posts.parquet",
        id_file=tmp_path / "private" / "ids.json",
    )

    assert result["new_channels"] == 2
    assert result["errors"] == 0
    assert result["quota_reached"] is True
    assert [endpoint for endpoint, _ in calls].count("search") == 3
    assert len(result["posts"]) == 2
    assert len(load_id_map(tmp_path / "private" / "ids.json")) == 2
