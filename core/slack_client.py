import os
import time
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from dotenv import load_dotenv

load_dotenv()
_client = WebClient(token=os.getenv("SLACK_BOT_TOKEN"))


def _with_retry(fn, *args, max_retries=4, **kwargs):
    for attempt in range(max_retries):
        try:
            return fn(*args, **kwargs)
        except SlackApiError as e:
            if e.response["error"] == "rate_limited":
                wait = int(e.response.headers.get("Retry-After", 60))
                print(f"Rate limited. Waiting {wait}s...")
                time.sleep(wait)
            elif attempt < max_retries - 1:
                print(f"Slack error '{e.response['error']}', retrying...")
                time.sleep(2 * (attempt + 1))
            else:
                print(f"Slack error after {max_retries} attempts: {e.response['error']}")
                raise


def _paginate(fn, result_key, **kwargs):
    cursor = None
    while True:
        resp = _with_retry(fn, cursor=cursor, limit=200, **kwargs)
        yield from resp.get(result_key, [])
        cursor = resp.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            break
        time.sleep(0.3)


# ── Public API ────────────────────────────────────────────────────────────────

def get_joined_channels() -> list[dict]:
    channels = []
    for ch in _paginate(_client.conversations_list, "channels", types="public_channel"):
        if ch.get("is_member"):
            channels.append({"id": ch["id"], "name": ch["name"]})
    return channels


def fetch_messages(channel_id: str, days_back: int) -> list[dict]:
    oldest = time.time() - days_back * 86400
    messages = []

    # Main channel history
    cursor = None
    while True:
        try:
            resp = _with_retry(
                _client.conversations_history,
                channel=channel_id,
                oldest=oldest,
                limit=100,
                cursor=cursor,
            )
            messages.extend(resp["messages"])
            cursor = resp.get("response_metadata", {}).get("next_cursor")
            if not cursor:
                break
            time.sleep(0.3)
        except SlackApiError:
            break

    # Thread replies
    parent_messages = [m for m in messages if m.get("reply_count", 0) > 0]
    for parent in parent_messages:
        thread_cursor = None
        while True:
            try:
                t_resp = _with_retry(
                    _client.conversations_replies,
                    channel=channel_id,
                    ts=parent["ts"],
                    limit=50,
                    cursor=thread_cursor,
                )
                messages.extend(t_resp["messages"][1:])  # skip parent (already have it)
                thread_cursor = t_resp.get("response_metadata", {}).get("next_cursor")
                if not thread_cursor:
                    break
                time.sleep(0.3)
            except SlackApiError:
                break

    return messages


def fetch_workspace_messages(days_back: int = 30) -> dict[str, dict]:
    """
    Fetch messages from all joined channels.
    Returns {channel_name: {"messages": [...]}}
    """
    channels = get_joined_channels()
    workspace = {}
    for ch in channels:
        print(f"  Fetching #{ch['name']}...")
        msgs = fetch_messages(ch["id"], days_back)
        workspace[ch["name"]] = {"messages": msgs}
        print(f"    → {len(msgs)} messages")
    return workspace


def get_user_display_name(user_id: str) -> str:
    """Resolve a Slack user ID to a human-readable display name."""
    try:
        resp = _with_retry(_client.users_info, user=user_id)
        user = resp.get("user", {})
        profile = user.get("profile", {}) or {}
        return (
            profile.get("display_name")
            or profile.get("real_name")
            or user.get("name")
            or user_id
        )
    except SlackApiError:
        return user_id


def get_total_workspace_users() -> int:
    """Count non-bot, non-deleted workspace members."""
    count = 0
    for user in _paginate(_client.users_list, "members"):
        if not user.get("deleted") and not user.get("is_bot"):
            count += 1
    return count


def get_channel_member_count(channel_id: str) -> int:
    """Return the number of members in a channel."""
    members = set()
    for uid in _paginate(_client.conversations_members, "members", channel=channel_id):
        members.add(uid)
    return len(members)


def build_channel_name_to_id_map() -> dict[str, str]:
    """Return {channel_name: channel_id} for all public channels."""
    mapping = {}
    for ch in _paginate(_client.conversations_list, "channels", types="public_channel"):
        mapping[ch["name"]] = ch["id"]
    return mapping


# ── Name cache (module-level, lives for the process lifetime) ─────────────────
_name_cache: dict[str, str] = {}

def get_user_display_name_cached(user_id: str) -> str:
    if user_id not in _name_cache:
        _name_cache[user_id] = get_user_display_name(user_id)
    return _name_cache[user_id]
