import re
import pandas as pd


# ── Text cleaning ─────────────────────────────────────────────────────────────

def clean_slack_text(text: str) -> str:
    """Strip Slack-specific markup: mentions, channels, URLs, emoji codes."""
    text = re.sub(r"<@[^>]+>", "", text)
    text = re.sub(r"<#[C][A-Z0-9]+\|[^>]*>", "", text)
    text = re.sub(r"<https?://[^>]+>", "", text)
    text = re.sub(r":[a-z_]+:", "", text)
    text = re.sub(r"\*\*|__|\\*|_", "", text)
    text = re.sub(r"[<>|]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ── DataFrame builder ─────────────────────────────────────────────────────────

def messages_to_dataframe(workspace_data: dict) -> pd.DataFrame:
    """
    Convert raw workspace messages dict to a flat DataFrame.
    workspace_data: {channel_name: {"messages": [...]}}
    """
    rows = []
    for channel_name, channel_obj in workspace_data.items():
        messages = channel_obj["messages"] if isinstance(channel_obj, dict) else channel_obj
        for msg in messages:
            if msg.get("user") == "USLACKBOT":
                continue
            rows.append({
                "channel": channel_name,
                "user": msg.get("user"),
                "text": msg.get("text", ""),
                "ts": msg.get("ts"),
                "reply_count": msg.get("reply_count", 0),
                "reactions": msg.get("reactions", []),
            })

    if not rows:
        return pd.DataFrame(columns=["channel", "user", "text", "ts", "reply_count", "reactions", "datetime"])

    df = pd.DataFrame(rows)
    df["datetime"] = pd.to_datetime(df["ts"].astype(float), unit="s")
    return df


# ── Aggregations ──────────────────────────────────────────────────────────────

def channel_activity_analytics(df: pd.DataFrame) -> pd.DataFrame:
    """Per-channel: message_count, unique_users, total_replies, engagement_score."""
    agg = df.groupby("channel").agg(
        message_count=("text", "count"),
        unique_users=("user", "nunique"),
        total_replies=("reply_count", "sum"),
    )
    agg["engagement_score"] = (
        agg["total_replies"] + 2 * agg["message_count"] + agg["unique_users"]
    )
    return agg.sort_values("engagement_score", ascending=False)


def user_activity_analytics(df: pd.DataFrame) -> pd.DataFrame:
    """Per-user: message_count, active_channels, total_replies, engagement_score."""
    agg = df.groupby("user").agg(
        message_count=("text", "count"),
        active_channels=("channel", "nunique"),
        total_replies=("reply_count", "sum"),
    )
    agg["engagement_score"] = (
        agg["total_replies"] + 2 * agg["message_count"] + 5 * agg["active_channels"]
    )
    return agg.sort_values("engagement_score", ascending=False)


def time_analytics(df: pd.DataFrame) -> pd.DataFrame:
    """Per-hour-of-day: message_count, unique_users, engagement_score."""
    df = df.copy()
    df["hour"] = df["datetime"].dt.hour
    agg = df.groupby("hour").agg(
        message_count=("text", "count"),
        unique_users=("user", "nunique"),
        total_replies=("reply_count", "sum"),
    )
    agg["engagement_score"] = (
        agg["total_replies"] + 2 * agg["message_count"] + agg["unique_users"]
    )
    return agg.sort_index()


def calculate_streak(user_df: pd.DataFrame) -> int:
    """Return the longest consecutive-days-active streak for a user."""
    if len(user_df) == 0:
        return 0
    dates = sorted(user_df["datetime"].dt.date.unique())
    max_streak = current = 1
    for i in range(1, len(dates)):
        if (dates[i] - dates[i - 1]).days == 1:
            current += 1
            max_streak = max(max_streak, current)
        else:
            current = 1
    return max_streak


def corpus_hash(channel_df: pd.DataFrame) -> str:
    """
    Cheap fingerprint of a channel's message corpus.
    Used to detect whether content changed enough to warrant re-analysis.
    Returns a string like "1234_500" (latest_ts_count).
    """
    if len(channel_df) == 0:
        return "0_0"
    latest_ts = channel_df["ts"].astype(float).max()
    count = len(channel_df)
    return f"{int(latest_ts)}_{count}"
