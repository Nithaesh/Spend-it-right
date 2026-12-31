"""Shared rules. Change only by team agreement."""
import json
from functools import lru_cache
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).parent
COLLECTED = pd.Timestamp("2026-12-27")                 # C: day the data was collected
TEST_START = COLLECTED - pd.Timedelta(days=86)
TUNE_START = COLLECTED - pd.Timedelta(days=142)
RATE_CARD = [(10_000, 5_000), (50_000, 12_000), (250_000, 40_000),
             (1_000_000, 120_000), (float("inf"), 300_000)]

def price(followers):
    return next(cost for upper, cost in RATE_CARD if followers < upper)

def load():
    creators = pd.read_csv(ROOT / "data/creators.csv")
    posts = pd.read_csv(ROOT / "data/posts.csv", parse_dates=["published_at"])
    return creators, posts.sort_values(["creator_id", "published_at"])

@lru_cache(maxsize=1)
def creator_names():
    """Map creator_id -> channel name from data/lookup.csv. Read once, empty if the file is missing."""
    path = ROOT / "data/lookup.csv"
    if not path.exists():
        return {}
    frame = pd.read_csv(path, dtype=str)
    if not {"creator_id", "channel_name"} <= set(frame.columns):
        return {}
    names = {}
    for cid, name in zip(frame["creator_id"], frame["channel_name"]):
        name = (name or "").strip() if isinstance(name, str) else ""
        if isinstance(cid, str) and cid and name:
            names[cid] = name
    return names

def creator_name(cid, names=None):
    """Channel name for a creator_id, or a short id when the name is unknown."""
    names = creator_names() if names is None else names
    return names.get(str(cid)) or str(cid)[:8].upper()

def history(posts, as_of):
    """Posts whose results may be used on the date as_of (published 7+ days before)."""
    return posts[posts.published_at <= as_of - pd.Timedelta(days=7)]

def read_json(name):
    """A teammate's real output if it exists, otherwise the frozen sample."""
    path = ROOT / "outputs" / name
    if not path.exists():
        path = ROOT / "sample_outputs" / name
    return json.loads(path.read_text())

def write_json(name, obj):
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "outputs" / name).write_text(json.dumps(obj, indent=1))
