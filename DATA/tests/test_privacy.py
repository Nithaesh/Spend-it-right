"""Offline tests for hashing, the private ID map, refresh and deletion."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

import collect
import manage_ids
import privacy

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


def to_api_time(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def make_posts(creator_rows):
    """Build made-up posts. creator_rows maps creator_id -> (dates, followers, title)."""
    rows = []
    for creator_id, (dates, followers, title) in creator_rows.items():
        for date in dates:
            rows.append(
                {
                    "platform": "youtube",
                    "creator_id": creator_id,
                    "date": date,
                    "text": title,
                    "views": 10,
                    "likes": pd.NA,
                    "followers": followers,
                    "collected_at": NOW,
                }
            )
    return collect.rows_to_frame(rows)


def make_entry(channel_id, uploads_id, refreshed_at, channel_name="", description=""):
    return {
        "channel_id": channel_id,
        "channel_name": channel_name,
        "description": description,
        "uploads_playlist_id": uploads_id,
        "last_refreshed_at": privacy.to_iso_utc(refreshed_at),
    }


def test_hash_channel_id_is_stable_salted_and_hides_raw_id():
    raw_id = "UC_RAW_CHANNEL_ID"
    first = privacy.hash_channel_id(raw_id, "salt-one")
    second = privacy.hash_channel_id(raw_id, "salt-one")
    other_salt = privacy.hash_channel_id(raw_id, "salt-two")

    assert first == second
    assert first != other_salt
    assert len(first) == 64
    assert raw_id not in first
    assert first == first.lower()
    assert privacy.hash_channel_id("UC_OTHER_ID", "salt-one") != first

    with pytest.raises(ValueError):
        privacy.hash_channel_id(raw_id, "")


def test_id_map_roundtrip_allows_1875_channels(tmp_path):
    id_path = tmp_path / "private" / "channel_ids.json"
    assert privacy.load_id_map(id_path) == {}

    data = {
        privacy.hash_channel_id(f"UC-{index}", "fake-salt"): make_entry(
            f"UC-{index}", f"UU-{index}", NOW, channel_name=f"Name {index}"
        )
        for index in range(1875)
    }
    privacy.save_id_map(data, id_path)
    loaded = privacy.load_id_map(id_path)
    assert len(loaded) == 1875
    assert loaded == data
    assert collect.MAX_CHANNELS == 1875


def test_id_map_rejects_bad_format(tmp_path):
    id_path = tmp_path / "channel_ids.json"
    id_path.write_text("[]", encoding="utf-8")
    with pytest.raises(RuntimeError):
        privacy.load_id_map(id_path)

    id_path.write_text('{"creator": {"uploads_playlist_id": "UU"}}', encoding="utf-8")
    with pytest.raises(RuntimeError):
        privacy.load_id_map(id_path)


def test_expired_creator_ids_uses_30_day_boundary():
    old_time = privacy.to_iso_utc(NOW - timedelta(days=30))
    fresh_time = privacy.to_iso_utc(NOW - timedelta(days=30) + timedelta(seconds=1))
    id_map = {
        "expired-exactly": {"last_refreshed_at": old_time},
        "still-fresh": {"last_refreshed_at": fresh_time},
        "invalid-date": {"last_refreshed_at": "not-a-date"},
        "missing-date": {},
    }

    assert set(privacy.expired_creator_ids(id_map, NOW)) == {
        "expired-exactly",
        "invalid-date",
        "missing-date",
    }


def test_refresh_with_empty_id_map_needs_no_keys_or_network(tmp_path, monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("No API call should be made")

    monkeypatch.setattr(collect, "api_get", fail_if_called)
    result = manage_ids.refresh_command(
        data_file=tmp_path / "posts.parquet",
        id_file=tmp_path / "missing_ids.json",
        now=NOW,
    )

    assert result == {
        "refreshed": 0,
        "removed": 0,
        "videos": 0,
        "errors": 0,
        "quota_reached": False,
        "api_errors": {},
    }


def test_refresh_updates_titles_keeps_zero_video_progress_and_removes_missing(tmp_path, monkeypatch):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    salt = "fake-salt"
    keep_creator = privacy.hash_channel_id("UC-KEEP", salt)
    empty_creator = privacy.hash_channel_id("UC-EMPTY", salt)
    gone_creator = privacy.hash_channel_id("UC-GONE", salt)
    old_time = NOW - timedelta(days=31)

    old_posts = make_posts(
        {
            keep_creator: ([NOW - timedelta(days=5)], 10, "Old keep title"),
            empty_creator: ([NOW - timedelta(days=6)], 20, "Old empty title"),
            gone_creator: ([NOW - timedelta(days=7)], 30, "Old gone title"),
        }
    )
    old_map = {
        keep_creator: make_entry("UC-KEEP", "UU-KEEP", old_time),
        empty_creator: make_entry("UC-EMPTY", "UU-EMPTY", old_time),
        gone_creator: make_entry("UC-GONE", "UU-GONE", old_time),
    }
    collect.save_posts(old_posts, data_path)
    privacy.save_id_map(old_map, id_path)

    calls = []

    def fake_api_get(endpoint, params, api_key, error_counts=None):
        calls.append(endpoint)
        assert api_key == "fake-api-key"
        if endpoint == "channels":
            return {
                "items": [
                    {
                        "id": "UC-KEEP",
                        "snippet": {"title": "Keep Name", "description": "Keep description"},
                        "contentDetails": {"relatedPlaylists": {"uploads": "UU-KEEP-NEW"}},
                        "statistics": {"subscriberCount": "250000"},
                    },
                    {
                        "id": "UC-EMPTY",
                        "snippet": {"title": "Empty Name", "description": "Empty description"},
                        "contentDetails": {"relatedPlaylists": {"uploads": "UU-EMPTY"}},
                        "statistics": {"subscriberCount": "20"},
                    },
                ]
            }
        if endpoint == "playlistItems":
            if params["playlistId"] == "UU-KEEP-NEW":
                return {
                    "items": [
                        {
                            "contentDetails": {
                                "videoId": "v-new",
                                "videoPublishedAt": to_api_time(NOW - timedelta(days=2)),
                            }
                        }
                    ]
                }
            if params["playlistId"] == "UU-EMPTY":
                return {
                    "items": [
                        {
                            "contentDetails": {
                                "videoId": "v-ancient",
                                "videoPublishedAt": to_api_time(NOW - timedelta(days=451)),
                            }
                        }
                    ]
                }
            raise AssertionError(f"Unexpected playlist: {params['playlistId']}")
        if endpoint == "videos":
            return {
                "items": [
                    {
                        "id": "v-new",
                        "snippet": {"title": "Refreshed title", "publishedAt": to_api_time(NOW - timedelta(days=2))},
                        "statistics": {"viewCount": "55"},
                    }
                ]
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(collect, "api_get", fake_api_get)
    result = manage_ids.refresh_command(
        data_file=data_path,
        id_file=id_path,
        api_key="fake-api-key",
        salt=salt,
        now=NOW,
    )

    assert result == {
        "refreshed": 2,
        "removed": 1,
        "videos": 1,
        "errors": 0,
        "quota_reached": False,
        "api_errors": {},
    }
    assert calls.count("channels") == 1
    assert calls.count("playlistItems") == 2
    assert calls.count("videos") == 1

    posts = collect.load_posts(data_path)
    assert posts["creator_id"].tolist() == [keep_creator]
    assert posts["text"].tolist() == ["Refreshed title"]
    assert posts["views"].tolist() == [55]
    assert pd.isna(posts["likes"].iloc[0])
    assert posts["followers"].tolist() == [250000]
    assert posts["collected_at"].iloc[0] == pd.Timestamp(NOW)

    new_map = privacy.load_id_map(id_path)
    assert set(new_map) == {keep_creator, empty_creator}
    assert new_map[keep_creator] == make_entry(
        "UC-KEEP", "UU-KEEP-NEW", NOW, "Keep Name", "Keep description"
    )
    assert new_map[empty_creator] == make_entry(
        "UC-EMPTY", "UU-EMPTY", NOW, "Empty Name", "Empty description"
    )
    assert gone_creator not in new_map


def test_refresh_rejects_wrong_salt_before_calling_api(tmp_path, monkeypatch):
    data_path = tmp_path / "posts.parquet"
    id_path = tmp_path / "channel_ids.json"
    creator_id = privacy.hash_channel_id("UC-KEEP", "right-salt")
    privacy.save_id_map(
        {creator_id: make_entry("UC-KEEP", "UU-KEEP", NOW - timedelta(days=1))},
        id_path,
    )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("No API call should be made with the wrong salt")

    monkeypatch.setattr(collect, "api_get", fail_if_called)
    with pytest.raises(RuntimeError, match="ID_SALT"):
        manage_ids.refresh_command(
            data_file=data_path,
            id_file=id_path,
            api_key="fake-api-key",
            salt="wrong-salt",
            now=NOW,
        )


def test_refresh_processes_only_oldest_channels_up_to_cap(tmp_path, monkeypatch):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    salt = "fake-salt"
    monkeypatch.setattr(collect, "MAX_CHANNELS", 5)
    old_entries = {}
    for index in range(8):
        channel_id = f"UC-{index:03d}"
        creator_id = privacy.hash_channel_id(channel_id, salt)
        timestamp = NOW - timedelta(days=200) + timedelta(days=index)
        old_entries[creator_id] = make_entry(channel_id, f"UU-{index:03d}", timestamp)
    privacy.save_id_map(old_entries, id_path)

    requested = []

    def fake_get_channels(channel_ids, api_key, error_counts=None):
        requested.extend(channel_ids)
        return {
            channel_id: {
                "channel_name": f"Name {channel_id}",
                "uploads_playlist_id": f"UU-{channel_id}",
                "followers": 10,
            }
            for channel_id in channel_ids
        }

    monkeypatch.setattr(collect, "get_channels", fake_get_channels)
    monkeypatch.setattr(collect, "collect_channel_rows", lambda *args, **kwargs: [])

    result = manage_ids.refresh_command(
        data_file=data_path,
        id_file=id_path,
        api_key="fake-api-key",
        salt=salt,
        now=NOW,
    )

    assert result == {
        "refreshed": 5,
        "removed": 0,
        "videos": 0,
        "errors": 0,
        "quota_reached": False,
        "api_errors": {},
    }
    assert len(requested) == 5
    assert set(requested) == {f"UC-{index:03d}" for index in range(5)}

    new_map = privacy.load_id_map(id_path)
    refreshed_at = privacy.to_iso_utc(NOW)
    for index in range(5):
        creator_id = privacy.hash_channel_id(f"UC-{index:03d}", salt)
        assert new_map[creator_id]["last_refreshed_at"] == refreshed_at
    for index in range(5, 8):
        creator_id = privacy.hash_channel_id(f"UC-{index:03d}", salt)
        assert new_map[creator_id] == old_entries[creator_id]


def test_refresh_stops_cleanly_on_quota(tmp_path, monkeypatch):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    salt = "fake-salt"
    first_creator = privacy.hash_channel_id("UC-FIRST", salt)
    second_creator = privacy.hash_channel_id("UC-SECOND", salt)
    first_time = NOW - timedelta(days=40)
    second_time = NOW - timedelta(days=35)

    posts = make_posts(
        {
            first_creator: ([NOW - timedelta(days=5)], 10, "First old title"),
            second_creator: ([NOW - timedelta(days=6)], 20, "Second old title"),
        }
    )
    id_map = {
        first_creator: make_entry("UC-FIRST", "UU-FIRST", first_time),
        second_creator: make_entry("UC-SECOND", "UU-SECOND", second_time),
    }
    collect.save_posts(posts, data_path)
    privacy.save_id_map(id_map, id_path)

    def fake_get_channels(channel_ids, api_key, error_counts=None):
        return {
            "UC-FIRST": {"channel_name": "First Name", "uploads_playlist_id": "UU-FIRST", "followers": 10},
            "UC-SECOND": {"channel_name": "Second Name", "uploads_playlist_id": "UU-SECOND", "followers": 20},
        }

    def fake_collect_channel_rows(
        creator_id,
        followers,
        uploads_playlist_id,
        cutoff,
        run_time,
        api_key,
        error_counts=None,
    ):
        if uploads_playlist_id == "UU-FIRST":
            return []
        raise RuntimeError(f"{collect.QUOTA_ERROR_PREFIX}playlistItems")

    monkeypatch.setattr(collect, "get_channels", fake_get_channels)
    monkeypatch.setattr(collect, "collect_channel_rows", fake_collect_channel_rows)

    result = manage_ids.refresh_command(
        data_file=data_path,
        id_file=id_path,
        api_key="fake-api-key",
        salt=salt,
        now=NOW,
    )

    assert result == {
        "refreshed": 1,
        "removed": 0,
        "videos": 1,
        "errors": 0,
        "quota_reached": True,
        "api_errors": {},
    }
    new_map = privacy.load_id_map(id_path)
    assert new_map[first_creator] == make_entry("UC-FIRST", "UU-FIRST", NOW, "First Name")
    assert new_map[second_creator] == id_map[second_creator]
    remaining_posts = collect.load_posts(data_path)
    assert remaining_posts["creator_id"].tolist() == [second_creator]


def test_delete_command_removes_one_creator(tmp_path):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    posts = make_posts(
        {
            "creator-keep": ([NOW - timedelta(days=2)], 100, "Keep title"),
            "creator-drop": ([NOW - timedelta(days=1), NOW - timedelta(days=30)], 200, "Drop title"),
        }
    )
    id_map = {
        "creator-keep": make_entry("UC-KEEP", "UU-KEEP", NOW),
        "creator-drop": make_entry("UC-DROP", "UU-DROP", NOW),
    }
    collect.save_posts(posts, data_path)
    privacy.save_id_map(id_map, id_path)

    result = manage_ids.delete_command("creator-drop", data_file=data_path, id_file=id_path)

    assert result == {"deleted_channels": 1, "removed_rows": 2}
    remaining_posts = collect.load_posts(data_path)
    assert remaining_posts["creator_id"].tolist() == ["creator-keep"]
    assert set(privacy.load_id_map(id_path)) == {"creator-keep"}
    assert "Drop title" not in remaining_posts["text"].tolist()

    again = manage_ids.delete_command("creator-drop", data_file=data_path, id_file=id_path)
    assert again == {"deleted_channels": 0, "removed_rows": 0}


def test_purge_expired_command_removes_old_and_invalid_entries(tmp_path):
    data_path = tmp_path / "data" / "posts.parquet"
    id_path = tmp_path / "private" / "channel_ids.json"
    old_time = NOW - timedelta(days=31)
    fresh_time = NOW - timedelta(days=10)
    old_creator = privacy.hash_channel_id("UC-OLD", "fake-salt")
    fresh_creator = privacy.hash_channel_id("UC-FRESH", "fake-salt")
    invalid_creator = privacy.hash_channel_id("UC-INVALID", "fake-salt")
    id_map = {
        old_creator: make_entry("UC-OLD", "UU-OLD", old_time),
        fresh_creator: make_entry("UC-FRESH", "UU-FRESH", fresh_time),
        invalid_creator: {
            "channel_id": "UC-INVALID",
            "uploads_playlist_id": "UU-INVALID",
            "last_refreshed_at": "bad-date",
        },
    }
    posts = make_posts(
        {
            old_creator: ([NOW - timedelta(days=2)], 100, "Old title"),
            fresh_creator: ([NOW - timedelta(days=2)], 200, "Fresh title"),
            invalid_creator: ([NOW - timedelta(days=2)], 300, "Invalid title"),
        }
    )
    collect.save_posts(posts, data_path)
    privacy.save_id_map(id_map, id_path)

    result = manage_ids.purge_expired_command(data_file=data_path, id_file=id_path, now=NOW)

    assert result == {"purged_channels": 2, "removed_rows": 2}
    remaining_posts = collect.load_posts(data_path)
    assert remaining_posts["creator_id"].tolist() == [fresh_creator]
    assert set(privacy.load_id_map(id_path)) == {fresh_creator}


def test_gitignore_contains_secrets_and_data_paths():
    root = Path(__file__).resolve().parents[1]
    lines = {line.strip() for line in (root / ".gitignore").read_text(encoding="utf-8").splitlines()}
    for pattern in [".env", "data/", "private/", "*.parquet"]:
        assert pattern in lines
