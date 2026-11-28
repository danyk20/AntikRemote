import json
import re
import unicodedata
from pathlib import Path

from pydantic import BaseModel

CATALOG = Path(__file__).with_name("channels.json")


class Channel(BaseModel):
    id: str
    name: str
    url: str


def load_channels() -> dict[str, Channel]:
    # The scraper replaces this small file atomically. Each request sees a complete edit.
    channels = {}
    for item in json.loads(CATALOG.read_text(encoding="utf-8")):
        channel = Channel.model_validate(item)
        if (not re.fullmatch(r"[\w.-]+", channel.id)
                or channel.id in {".", ".."}
                or channel.url != f"https://webtv.sk/tv/{channel.id}"):
            raise ValueError("Invalid channel URL in the catalog.")
        channels[channel.id] = channel
    return channels


def normalize(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+|\+", plain))


def search(channels: dict[str, Channel], query: str) -> list[Channel]:
    term = normalize(query)
    matches = []
    for channel in channels.values():
        keys = (normalize(channel.name), normalize(channel.id))
        if term in keys:
            rank = 0
        elif any(key.startswith(term) for key in keys):
            rank = 1
        elif any(term in key for key in keys):
            rank = 2
        else:
            continue
        matches.append((rank, channel))
    return [channel for _, channel in sorted(matches, key=lambda pair: pair[0])]
