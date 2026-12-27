"""FAKE data for building and testing. Never report any number computed from it."""
import json
import numpy as np
import pandas as pd
from common import ROOT, COLLECTED

TOPICS = {"skincare": "skincare routine", "sunscreen": "sunscreen review", "beauty": "beauty tips",
          "outdoor": "outdoor hiking day", "gaming": "gaming setup", "tech": "tech unboxing",
          "esports": "esports match", "headset": "headset audio test", "fitness": "fitness workout",
          "cooking": "cooking recipe", "snacks": "protein snack", "routine": "morning routine"}
NICHES = [["skincare", "sunscreen", "beauty", "outdoor"],
          ["gaming", "tech", "esports", "headset"], ["fitness", "cooking", "snacks", "routine"]]

def main(n=150, seed=1):
    rng = np.random.default_rng(seed)
    creators, posts = [], []
    for i in range(n):
        cid, niche = f"c{i:03d}", NICHES[i % 3]
        followers = int(10 ** rng.uniform(3.5, 6.4))
        level = followers ** 0.8 * rng.lognormal(-1.5, 0.5)
        gap = rng.uniform(3, 14)
        day, mood = COLLECTED - pd.Timedelta(days=420), 0.0
        while True:
            day += pd.Timedelta(days=max(1, int(rng.exponential(gap))))
            if day >= COLLECTED:
                break
            weights = np.ones(4)
            if day > COLLECTED - pd.Timedelta(days=150):
                weights[1] = 3                      # planted truth: 2nd topic of each niche rises
            topic = niche[rng.choice(4, p=weights / weights.sum())]
            mood = 0.6 * mood + rng.normal(0, 0.3)  # planted truth: good runs persist
            boost = 0.25 if day.dayofweek >= 5 else 0.0   # planted truth: weekends do better
            result = int(level * np.exp(mood + boost + rng.normal(0, 0.3)))
            posts.append((f"{cid}-{len(posts)}", cid, day.date(), f"{TOPICS[topic]} #{topic}", result))
        creators.append((cid, followers, int(rng.random() < 0.1)))
    (ROOT / "data").mkdir(exist_ok=True)
    pd.DataFrame(creators, columns=["creator_id", "followers", "unseen"]).to_csv(ROOT / "data/creators.csv", index=False)
    pd.DataFrame(posts, columns=["post_id", "creator_id", "published_at", "caption", "result"]).to_csv(ROOT / "data/posts.csv", index=False)
    (ROOT / "data/topics.json").write_text(json.dumps({t: [t] for t in TOPICS}, indent=1))
    brief = {"brand": "Sunscreen for daily use", "goal": "Reach first-time buyers",
             "topics": ["skincare", "sunscreen", "beauty", "outdoor"], "avoid": ["medical claims"],
             "budget": 1_000_000}
    (ROOT / "data/brief.json").write_text(json.dumps(brief, indent=1))
    print(f"{len(creators)} fake creators, {len(posts)} fake posts")

if __name__ == "__main__":
    main()
