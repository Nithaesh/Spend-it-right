"""Refresh or delete stored YouTube data within the 30-day retention window."""

import argparse
import sys
from datetime import datetime, timedelta, timezone

import collect
from privacy import (
    expired_creator_ids,
    hash_channel_id,
    load_id_map,
    parse_iso_utc,
    require_env,
    save_id_map,
    to_iso_utc,
    utc_now,
)


def remove_creators(posts, id_map, creator_ids):
    """Remove creator rows from the posts frame and the private ID map."""
    creator_set = set(creator_ids)
    mask = posts["creator_id"].isin(creator_set)
    new_posts = posts.loc[~mask].reset_index(drop=True)
    removed_rows = int(mask.sum())
    new_map = {key: value for key, value in id_map.items() if key not in creator_set}
    return new_posts, new_map, removed_rows


def refresh_sort_key(item):
    """Sort oldest refreshes first; invalid or missing timestamps come first."""
    creator_id, entry = item
    refreshed = parse_iso_utc(entry.get("last_refreshed_at")) if isinstance(entry, dict) else None
    if refreshed is None:
        refreshed = datetime.min.replace(tzinfo=timezone.utc)
    return (refreshed, creator_id)


def refresh_command(data_file=None, id_file=None, api_key=None, salt=None, now=None):
    """Refresh the oldest tracked channels, checkpointing each one."""
    target_data_file = collect.DATA_FILE if data_file is None else data_file
    target_id_file = collect.PRIVATE_FILE if id_file is None else id_file
    id_map = load_id_map(target_id_file)
    error_counts = {}
    if not id_map:
        return {
            "refreshed": 0,
            "removed": 0,
            "videos": 0,
            "errors": 0,
            "quota_reached": False,
            "api_errors": error_counts,
        }

    if now is None:
        now = utc_now()
    if salt is None:
        salt = require_env("ID_SALT")
    if api_key is None:
        api_key = require_env("YT_API_KEY")

    for creator_id, entry in id_map.items():
        if hash_channel_id(entry["channel_id"], salt) != creator_id:
            raise RuntimeError("ID_SALT does not match the private ID file. Run collect.py for a fresh dataset.")

    selected = sorted(id_map.items(), key=refresh_sort_key)[:collect.MAX_CHANNELS]
    channel_ids = [entry["channel_id"] for _, entry in selected]
    posts = collect.load_posts(target_data_file)
    cutoff = now - timedelta(days=collect.DAYS_BACK)
    refreshed_at = to_iso_utc(now)
    refreshed = 0
    removed = 0
    errors = 0
    quota_reached = False

    try:
        channel_info = collect.get_channels(channel_ids, api_key, error_counts)
    except RuntimeError as error:
        if collect.is_quota_error(error):
            return {
                "refreshed": 0,
                "removed": 0,
                "videos": len(posts),
                "errors": 0,
                "quota_reached": True,
                "api_errors": error_counts,
            }
        if collect.is_temporary_error(error):
            return {
                "refreshed": 0,
                "removed": 0,
                "videos": len(posts),
                "errors": len(channel_ids),
                "quota_reached": False,
                "api_errors": error_counts,
            }
        raise

    for creator_id, entry in selected:
        channel_id = entry["channel_id"]
        info = channel_info.get(channel_id)
        uploads_playlist_id = info.get("uploads_playlist_id") if info else None
        if not uploads_playlist_id:
            # The channel no longer has a usable uploads playlist, so drop it.
            posts = collect.replace_creator_rows(posts, creator_id, [])
            id_map.pop(creator_id, None)
            collect.save_posts(posts, target_data_file)
            save_id_map(id_map, target_id_file)
            removed += 1
            continue

        try:
            rows = collect.collect_channel_rows(
                creator_id,
                info["followers"],
                uploads_playlist_id,
                cutoff,
                now,
                api_key,
                error_counts,
            )
        except RuntimeError as error:
            if collect.is_quota_error(error):
                quota_reached = True
                break
            errors += 1
            continue

        posts = collect.replace_creator_rows(posts, creator_id, rows)
        id_map[creator_id] = {
            "channel_id": channel_id,
            "channel_name": info.get("channel_name") or entry.get("channel_name") or "",
            "description": info.get("description", entry.get("description") or ""),
            "uploads_playlist_id": uploads_playlist_id,
            "last_refreshed_at": refreshed_at,
        }
        collect.save_posts(posts, target_data_file)
        save_id_map(id_map, target_id_file)
        refreshed += 1

    return {
        "refreshed": refreshed,
        "removed": removed,
        "videos": len(posts),
        "errors": errors,
        "quota_reached": quota_reached,
        "api_errors": error_counts,
    }


def delete_command(creator_id, data_file=None, id_file=None):
    """Delete one creator's rows and private ID mapping."""
    creator_id = creator_id.strip()
    posts = collect.load_posts(data_file)
    id_map = load_id_map(id_file)
    deleted_channels = 1 if creator_id in id_map else 0
    new_posts, new_map, removed_rows = remove_creators(posts, id_map, [creator_id])

    if deleted_channels or removed_rows:
        collect.save_posts(new_posts, data_file)
        save_id_map(new_map, id_file)

    return {"deleted_channels": deleted_channels, "removed_rows": removed_rows}


def purge_expired_command(data_file=None, id_file=None, now=None):
    """Delete channels whose stored data is 30 days old or older."""
    id_map = load_id_map(id_file)
    expired = expired_creator_ids(id_map, now)
    if not expired:
        return {"purged_channels": 0, "removed_rows": 0}

    posts = collect.load_posts(data_file)
    new_posts, new_map, removed_rows = remove_creators(posts, id_map, expired)
    collect.save_posts(new_posts, data_file)
    save_id_map(new_map, id_file)
    return {"purged_channels": len(id_map) - len(new_map), "removed_rows": removed_rows}


def build_parser():
    """Build the small command-line parser."""
    parser = argparse.ArgumentParser(description="Refresh or delete stored YouTube data.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "refresh",
        help="Refresh tracked channels, oldest first, up to the total channel limit.",
    )

    delete_parser = subparsers.add_parser("delete", help="Delete one creator's rows and private ID entry.")
    delete_parser.add_argument("--creator-id", required=True, help="Hashed creator_id from posts.parquet.")

    subparsers.add_parser("purge-expired", help="Delete channels whose data is 30 days old or older.")
    return parser


def format_result(command, result):
    """Format command results as counts only."""
    if command == "refresh":
        return "\n".join(
            [
                f"Refreshed channels: {result['refreshed']}",
                f"Removed channels: {result['removed']}",
                f"Stored videos: {result['videos']}",
                f"Errors: {result['errors']}",
                f"Quota reached: {1 if result['quota_reached'] else 0}",
            ]
        )
    if command == "delete":
        return "\n".join(
            [
                f"Deleted channels: {result['deleted_channels']}",
                f"Removed rows: {result['removed_rows']}",
            ]
        )
    return "\n".join(
        [
            f"Purged channels: {result['purged_channels']}",
            f"Removed rows: {result['removed_rows']}",
        ]
    )


def main(argv=None):
    """Command-line entry point. Normal output is counts only."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "refresh":
            result = refresh_command()
        elif args.command == "delete":
            result = delete_command(args.creator_id)
        else:
            result = purge_expired_command()
        run_errors = result.get("api_errors") or {}
        if run_errors:
            collect.save_error_counts(
                collect.merge_error_counts(collect.load_error_counts(), run_errors)
            )
        collect.save_review_file(load_id_map(), posts=collect.load_posts())
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(format_result(args.command, result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
