import json
import os
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
DATA_FILE = os.getenv("DATA_FILE", "slack_dashboard_data.json")


def load() -> dict | None:
    if not os.path.exists(DATA_FILE):
        return None
    with open(DATA_FILE, "r") as f:
        return json.load(f)


#Prevents having half-written files if something doesn't work
def save(data: dict) -> None:
    data["generated_at"] = datetime.now().isoformat()
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, default=str)
    os.replace(tmp, DATA_FILE)
    print(f"Saved dashboard data to {DATA_FILE}")


def get_ai_cache() -> dict[str, list]:
    existing = load()
    if not existing:
        return {}
    cache = {}
    for ch in existing.get("channel_activity", []):
        topics = ch.get("ai_analysis", {}).get("claude_stats", [])
        if topics:
            cache[ch["channel_name"]] = topics
    return cache


def get_corpus_hashes() -> dict[str, str]:
    existing = load()
    if not existing:
        return {}
    return existing.get("_corpus_hashes", {})


def update_corpus_hashes(hashes: dict[str, str]) -> None:
    existing = load() or {}
    existing["_corpus_hashes"] = {**existing.get("_corpus_hashes", {}), **hashes}
    save(existing)
