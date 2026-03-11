import json
import os
import anthropic
from dotenv import load_dotenv
from core.analytics import clean_slack_text, corpus_hash

load_dotenv()
_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

MAX_MESSAGES_PER_CHANNEL = int(os.getenv("MAX_MESSAGES_PER_CHANNEL", 500))

_SYSTEM_PROMPT = (
    "You are a community analyst. When given Slack messages, identify 3 recurring themes "
    "discussed by multiple people. Ignore one-off questions or individual threads. "
    "Respond ONLY with valid JSON — no markdown, no explanation."
)

_USER_TEMPLATE = """Analyze these messages from #{channel} and return exactly:
{{
  "top_topics": [
    {{"topic": "Name", "summary": "One sentence, max 15 words"}},
    {{"topic": "Name", "summary": "One sentence, max 15 words"}},
    {{"topic": "Name", "summary": "One sentence, max 15 words"}}
  ]
}}

Messages:
{messages}"""


def get_topics(channel_name: str, channel_df, cached_hash: str = "", new_hash: str = "") -> list[dict]:

    if cached_hash and new_hash:
        try:
            old_count = int(cached_hash.split("_")[1])
            new_count = int(new_hash.split("_")[1])
            if new_count - old_count < 20:
                print(f"  ↩️  #{channel_name}: <20 new messages, reusing cache")
                return []
        except (ValueError, IndexError):
            pass

    sample = channel_df.head(MAX_MESSAGES_PER_CHANNEL)
    texts = [clean_slack_text(str(row["text"])) for _, row in sample.iterrows()]
    messages_blob = "\n".join(t for t in texts if t)

    prompt = _USER_TEMPLATE.format(channel=channel_name, messages=messages_blob)

    try:
        response = _client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=400,
            temperature=0.3,
            system=_SYSTEM_PROMPT, 
            messages=[{"role": "user", "content": prompt}],
        )
        text = response.content[0].text.strip()

        if "```" in text:
            text = text.split("```")[1].lstrip("json").strip()
            if "```" in text:
                text = text.split("```")[0].strip()

        result = json.loads(text)
        return result.get("top_topics", [])

    except Exception as e:
        print(f" Claude error for #{channel_name}: {e}")
        return []


def estimate_cost(df, num_channels: int = None) -> dict:
    if num_channels is None:
        num_channels = df["channel"].nunique()

    avg_len = df["text"].str.len().mean() or 50
    input_tokens = (MAX_MESSAGES_PER_CHANNEL * avg_len / 4) * num_channels
    output_tokens = 350 * num_channels

    cost = (input_tokens / 1e6 * 3.0) + (output_tokens / 1e6 * 15.0)

    return {
        "num_channels": num_channels,
        "estimated_input_tokens": int(input_tokens),
        "estimated_output_tokens": int(output_tokens),
        "estimated_cost_usd": round(cost, 4),
    }
