"""Private helpers: hash channel IDs and manage the private ID file."""

import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

RETENTION_DAYS = 30
DEFAULT_ID_FILE = Path("private") / "channel_ids.json"


def utc_now():
    """Return the current time in UTC."""
    return datetime.now(timezone.utc)


def to_iso_utc(value):
    """Format a datetime as an ISO UTC string."""
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_iso_utc(value):
    """Parse an ISO date string into a UTC datetime, or return None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def require_env(name):
    """Read an environment variable without ever printing its value."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing environment variable: {name}")
    return value


def hash_channel_id(channel_id, salt):
    """Return the HMAC-SHA256 hex digest used as creator_id."""
    if not salt:
        raise ValueError("ID_SALT is empty")
    return hmac.new(
        salt.encode("utf-8"),
        channel_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def load_id_map(id_file=None):
    """Load the private creator_id -> channel info map."""
    path = DEFAULT_ID_FILE if id_file is None else Path(id_file)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise RuntimeError("Could not read the private ID file.") from None
    if not isinstance(data, dict):
        raise RuntimeError("The private ID file has an unexpected format.")
    for entry in data.values():
        if not isinstance(entry, dict) or not entry.get("channel_id"):
            raise RuntimeError("The private ID file has an unexpected format.")
    return data


def save_id_map(id_map, id_file=None):
    """Write the private ID map. It must never contain API keys or the salt."""
    path = DEFAULT_ID_FILE if id_file is None else Path(id_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    text = json.dumps(id_map, indent=2, sort_keys=True) + "\n"
    temp_path.write_text(text, encoding="utf-8")
    os.replace(temp_path, path)


def expired_creator_ids(id_map, now=None):
    """Return creators whose stored data is 30 days old or older."""
    if now is None:
        now = utc_now()
    cutoff = now - timedelta(days=RETENTION_DAYS)
    expired = []
    for creator_id, entry in id_map.items():
        refreshed = parse_iso_utc(entry.get("last_refreshed_at")) if isinstance(entry, dict) else None
        if refreshed is None or refreshed <= cutoff:
            expired.append(creator_id)
    return expired
