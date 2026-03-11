"""
pipeline.py — the main pipeline entry point.

Run directly:   python -m scheduler.pipeline
Or import and call run_stats_update() / run_topic_refresh() / run_wrapped_refresh()
from jobs.py (the scheduler).

Three modes:
  stats   — re-fetch messages, recompute analytics, reuse cached AI topics (fast, cheap)
  topics  — same as stats but also re-runs Claude analysis (monthly)
  wrapped — full prior-year pull + generate Wrapped data (annual)
"""
import os
import pandas as pd
from datetime import datetime, timedelta
from dotenv import load_dotenv

from core import slack_client, analytics, ai_analysis, wrapped, storage

load_dotenv()
DAYS_BACK = int(os.getenv("DAYS_BACK", 30))
MIN_CHANNEL_MEMBERS = 10
MAX_TOP_CHANNELS = 6
EXCLUDE_CHANNELS = {"intros"}


# ── Shared helpers ────────────────────────────────────────────────────────────

def _fetch_and_build_df(days_back: int) -> tuple[dict, pd.DataFrame]:
    print(f"Fetching last {days_back} days of messages...")
    workspace_data = slack_client.fetch_workspace_messages(days_back)
    df = analytics.messages_to_dataframe(workspace_data)
    print(f"   → {len(df)} total messages across {df['channel'].nunique()} channels")
    return workspace_data, df


def _select_top_channels(channel_stats: pd.DataFrame, name_to_id: dict) -> list[tuple[str, int]]:
    selected = []
    for channel in channel_stats.index:
        if channel in EXCLUDE_CHANNELS:
            continue
        ch_id = name_to_id.get(channel)
        if not ch_id:
            continue
        member_count = slack_client.get_channel_member_count(ch_id)
        if member_count >= MIN_CHANNEL_MEMBERS:
            selected.append((channel, member_count))
        if len(selected) >= MAX_TOP_CHANNELS:
            break
    return selected


def _build_dashboard_data(df: pd.DataFrame, run_ai: bool = False) -> dict:
    """Core assembly of the dashboard JSON structure."""
    channel_stats = analytics.channel_activity_analytics(df)
    user_stats = analytics.user_activity_analytics(df)
    time_stats = analytics.time_analytics(df)

    total_workspace_users = slack_client.get_total_workspace_users()
    name_to_id = slack_client.build_channel_name_to_id_map()

    # Load caches
    ai_cache = storage.get_ai_cache()
    hash_cache = storage.get_corpus_hashes()

    top_channels = _select_top_channels(channel_stats, name_to_id)

    channel_activity = []
    new_hashes = {}

    for channel, total_members in top_channels:
        channel_df = df[df["channel"] == channel]
        new_hash = analytics.corpus_hash(channel_df)
        old_hash = hash_cache.get(channel, "")
        new_hashes[channel] = new_hash

        if run_ai:
            topics = ai_analysis.get_topics(channel, channel_df, old_hash, new_hash)
            if not topics:
                topics = ai_cache.get(channel, [])  # fall back to cache if skipped
        else:
            topics = ai_cache.get(channel, [])

        stats = channel_stats.loc[channel]
        channel_activity.append({
            "channel_name": channel,
            "statistics": {
                "message_count": int(stats["message_count"]),
                "unique_users": int(stats["unique_users"]),
                "total_channel_members": total_members,
                "total_replies": int(stats["total_replies"]),
                "engagement_score": int(stats["engagement_score"]),
            },
            "top_users": [
                {"user_id": u, "message_count": int(c)}
                for u, c in df[df["channel"] == channel]["user"]
                .value_counts()
                .head(5)
                .items()
            ],
            "ai_analysis": {"claude_stats": topics},
        })

    top_users = [
        {
            "user_id": uid,
            "display_name": slack_client.get_user_display_name_cached(uid),
            "message_count": int(user_stats.loc[uid, "message_count"]),
            "active_channels": int(user_stats.loc[uid, "active_channels"]),
            "engagement_score": float(user_stats.loc[uid, "engagement_score"]),
        }
        for uid in user_stats.head(10).index
    ]

    peak_hours = [
        {
            "hour": int(h),
            "message_count": int(time_stats.loc[h, "message_count"]),
            "engagement_score": float(time_stats.loc[h, "engagement_score"]),
        }
        for h in time_stats.index
    ]

    return {
        "summary": {
            "total_messages": len(df),
            "total_channels": df["channel"].nunique(),
            "total_users": df["user"].nunique(),
            "total_workspace_users": total_workspace_users,
            "date_range": {
                "start": df["datetime"].min().isoformat(),
                "end": df["datetime"].max().isoformat(),
            },
        },
        "channel_activity": channel_activity,
        "top_users_overall": top_users,
        "peak_hours": peak_hours,
        "_corpus_hashes": {**hash_cache, **new_hashes},
    }


# ── Public run functions (called by jobs.py) ──────────────────────────────────

def run_stats_update():
    """
    Fast update: re-fetch messages + recompute stats.
    Reuses cached AI topics. Runs every 6 hours.
    """
    print(f"\n{'='*60}")
    print(f"🔄 STATS UPDATE  [{datetime.now().strftime('%Y-%m-%d %H:%M')}]")
    print(f"{'='*60}")

    _, df = _fetch_and_build_df(DAYS_BACK)
    if df.empty:
        print("⚠️  No messages found. Skipping.")
        return

    data = _build_dashboard_data(df, run_ai=False)

    # Preserve existing Wrapped data
    existing = storage.load() or {}
    data["user_wrapped_data"] = existing.get("user_wrapped_data", {})
    data["workspace_wrapped_data"] = existing.get("workspace_wrapped_data", {})

    storage.save(data)
    print("Stats update complete.")


def run_topic_refresh():
    """
    Monthly update: re-fetch + re-run Claude analysis on changed channels.
    """
    print(f"\n{'='*60}")
    print(f"🤖 TOPIC REFRESH  [{datetime.now().strftime('%Y-%m-%d %H:%M')}]")
    print(f"{'='*60}")

    _, df = _fetch_and_build_df(DAYS_BACK)
    if df.empty:
        print("⚠️  No messages found. Skipping.")
        return

    # Show cost estimate before spending
    est = ai_analysis.estimate_cost(df, num_channels=MAX_TOP_CHANNELS)
    print(f"💰 Estimated cost: ${est['estimated_cost_usd']} ({est['estimated_input_tokens']:,} input tokens)")

    data = _build_dashboard_data(df, run_ai=True)

    existing = storage.load() or {}
    data["user_wrapped_data"] = existing.get("user_wrapped_data", {})
    data["workspace_wrapped_data"] = existing.get("workspace_wrapped_data", {})

    storage.save(data)
    print("Topic refresh complete.")


def run_wrapped_refresh():
    """
    Annual update: pull full prior year + regenerate Wrapped data.
    """
    print(f"\n{'='*60}")
    print(f"🎊 WRAPPED REFRESH  [{datetime.now().strftime('%Y-%m-%d %H:%M')}]")
    print(f"{'='*60}")

    # Pull the full prior year (365 days)
    _, df = _fetch_and_build_df(days_back=365)
    if df.empty:
        print("⚠️  No messages found. Skipping.")
        return

    wrapped_data = wrapped.generate(df)

    existing = storage.load() or {}
    existing.update(wrapped_data)
    storage.save(existing)
    print("Wrapped refresh complete.")


# ── CLI entry point ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "stats"

    if mode == "stats":
        run_stats_update()
    elif mode == "topics":
        run_topic_refresh()
    elif mode == "wrapped":
        run_wrapped_refresh()
    else:
        print(f"Unknown mode '{mode}'. Use: stats | topics | wrapped")
 