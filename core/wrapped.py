import pandas as pd
from core.analytics import calculate_streak
from core import slack_client


def generate(df: pd.DataFrame) -> dict:
    unique_users = df["user"].dropna().unique()
    print(f"  Generating Wrapped for {len(unique_users)} users...")

    all_wrapped = {}
    for user_id in unique_users:
        user_df = df[df["user"] == user_id]
        display_name = slack_client.get_user_display_name_cached(user_id)

        all_wrapped[user_id] = {
            "user_id": user_id,
            "display_name": display_name,
            "total_messages_sent": len(user_df),
            "channels_active_in": user_df["channel"].nunique(),
            "most_active_channel": (
                user_df["channel"].mode()[0] if len(user_df) > 0 else "N/A"
            ),
            "most_active_hour": (
                int(user_df["datetime"].dt.hour.mode()[0]) if len(user_df) > 0 else 0
            ),
            "most_active_day": (
                user_df["datetime"].dt.day_name().mode()[0] if len(user_df) > 0 else "N/A"
            ),
            "avg_message_length": (
                int(user_df["text"].str.len().mean()) if len(user_df) > 0 else 0
            ),
            "reactions_received": int(user_df["reply_count"].sum()),
            "longest_streak_days": calculate_streak(user_df),
            "first_message_date": (
                user_df["datetime"].min().isoformat() if len(user_df) > 0 else "N/A"
            ),
            "rank": 0, 
        }

    sorted_users = sorted(
        all_wrapped.items(),
        key=lambda x: x[1]["total_messages_sent"],
        reverse=True,
    )
    for rank, (uid, _) in enumerate(sorted_users, 1):
        all_wrapped[uid]["rank"] = rank

    workspace = {
        "total_workspace_messages": len(df),
        "total_users": len(all_wrapped),
        "most_active_user": sorted_users[0][0] if sorted_users else "N/A",
        "most_active_channel": df["channel"].mode()[0] if len(df) > 0 else "N/A",
        "busiest_day": (
            df["datetime"].dt.date.mode()[0].isoformat() if len(df) > 0 else "N/A"
        ),
        "date_range": {
            "start": df["datetime"].min().isoformat(),
            "end": df["datetime"].max().isoformat(),
        },
    }

    return {
        "user_wrapped_data": all_wrapped,
        "workspace_wrapped_data": workspace,
    }
