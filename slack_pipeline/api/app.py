import os
from flask import Flask, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from core import storage, slack_client

load_dotenv()
app = Flask(__name__)
CORS(app)


def _data_or_404():
    data = storage.load()
    if not data:
        return None, (jsonify({"error": "No data available — run the pipeline first"}), 404)
    return data, None


# ── Health ────────────────────────────────────────────────────────────────────

@app.route("/api/health")
def health():
    return jsonify({"status": "healthy"})


# ── Summary ───────────────────────────────────────────────────────────────────

@app.route("/api/summary")
def get_summary():
    data, err = _data_or_404()
    if err: return err
    return jsonify({
        "summary": data.get("summary"),
        "generated_at": data.get("generated_at"),
    })


# ── Channels ──────────────────────────────────────────────────────────────────

@app.route("/api/channels")
def get_channels():
    data, err = _data_or_404()
    if err: return err
    channels = [
        {
            "channel_name": ch["channel_name"],
            "message_count": ch["statistics"]["message_count"],
            "engagement_score": ch["statistics"]["engagement_score"],
        }
        for ch in data.get("channel_activity", [])
    ]
    return jsonify({"channels": channels})


@app.route("/api/channels/<channel_name>/topics")
def get_topics(channel_name):
    data, err = _data_or_404()
    if err: return err
    channel = next(
        (ch for ch in data.get("channel_activity", []) if ch["channel_name"] == channel_name),
        None,
    )
    if not channel:
        return jsonify({"error": "Channel not found"}), 404
    topics = channel.get("ai_analysis", {}).get("claude_stats", [])
    return jsonify({"channel": channel_name, "topics": topics})


# ── Wrapped ───────────────────────────────────────────────────────────────────

@app.route("/api/wrapped/search/<display_name>")
def search_wrapped(display_name):
    data, err = _data_or_404()
    if err: return err
    search = display_name.lower()
    matches = [
        u for u in data.get("user_wrapped_data", {}).values()
        if search in u.get("display_name", "").lower()
    ]
    if not matches:
        return jsonify({"error": "No users found"}), 404
    return jsonify({"matches": matches})


@app.route("/api/wrapped/<user_id>")
def get_wrapped(user_id):
    data, err = _data_or_404()
    if err: return err

    user_wrapped = data.get("user_wrapped_data", {})

    # 1. Exact match
    user = user_wrapped.get(user_id)
    # 2. Case-insensitive ID
    if not user:
        user = user_wrapped.get(user_id.upper())
    # 3. Name search
    if not user:
        lower = user_id.lower()
        user = next(
            (u for u in user_wrapped.values() if u.get("display_name", "").lower() == lower),
            None,
        )
    if not user:
        return jsonify({"error": "User not found"}), 404

    # Backfill display name if missing
    if not user.get("display_name") or user["display_name"] == user.get("user_id"):
        user["display_name"] = slack_client.get_user_display_name_cached(user["user_id"])

    return jsonify({
        "user": user,
        "workspace": data.get("workspace_wrapped_data", {}),
    })


if __name__ == "__main__":
    print("🚀 API server on http://localhost:5000")
    app.run(debug=True, port=5000)
