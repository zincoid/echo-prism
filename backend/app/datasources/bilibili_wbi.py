"""Deterministic WBI signing and reply parsing helpers for Bilibili endpoints."""

import hashlib
import time
import urllib.parse
from datetime import UTC, datetime
from typing import Any

from app.domain.dataset import FeedbackItem, MetricDefinition

MIXIN_KEY_ENC_TAB: tuple[int, ...] = (
    46,
    47,
    18,
    2,
    53,
    8,
    23,
    32,
    15,
    50,
    10,
    31,
    58,
    3,
    45,
    35,
    27,
    43,
    5,
    49,
    33,
    9,
    42,
    19,
    29,
    28,
    14,
    39,
    12,
    38,
    41,
    13,
    37,
    48,
    7,
    16,
    24,
    55,
    40,
    61,
    26,
    17,
    0,
    1,
    60,
    51,
    30,
    4,
    22,
    25,
    54,
    21,
    56,
    59,
    6,
    63,
    57,
    62,
    11,
    36,
    20,
    34,
    44,
    52,
)
_FILTER_CHARS = str.maketrans("", "", "!'()*")

BILIBILI_METRICS: list[MetricDefinition] = [
    MetricDefinition(key="favorite_count", label="Favorites", value_type="int"),
    MetricDefinition(key="coin_count", label="Coins", value_type="int"),
    MetricDefinition(key="danmaku_count", label="Realtime Overlays", value_type="int"),
]


def extract_key_stem(url: str) -> str:
    """Extract filename stem from `wbi_img.img_url` / `sub_url`."""
    tail = url.rsplit("/", maxsplit=1)[-1]
    return tail.split(".", maxsplit=1)[0]


def derive_mixin_key(img_key: str, sub_key: str) -> str:
    """Permute `img_key + sub_key` into the 32-character WBI mixin key."""
    raw = img_key + sub_key
    if len(raw) < 64:
        return raw[:32]
    return "".join(raw[idx] for idx in MIXIN_KEY_ENC_TAB)[:32]


def sign_wbi_params(
    params: dict[str, str | int],
    mixin_key: str,
    *,
    now_ts: int | None = None,
) -> dict[str, str]:
    """Attach `wts` and MD5 `w_rid` signature to Bilibili WBI request parameters."""
    timestamp = now_ts if now_ts is not None else int(time.time())
    working: dict[str, str] = {k: str(v).translate(_FILTER_CHARS) for k, v in params.items()}
    working["wts"] = str(timestamp)
    sorted_items = sorted(working.items(), key=lambda pair: pair[0])
    encoded = urllib.parse.urlencode(sorted_items)
    digest = hashlib.md5(f"{encoded}{mixin_key}".encode()).hexdigest()
    return {**dict(sorted_items), "w_rid": digest}


def unix_to_utc(unix_ts: Any) -> datetime | None:
    try:
        val = int(unix_ts)
        return datetime.fromtimestamp(val, tz=UTC) if val > 0 else None
    except (TypeError, ValueError, OSError):
        return None


def parse_bilibili_reply(
    raw: dict[str, Any], item_key: str, parent_key: str | None = None
) -> FeedbackItem | None:
    text = str((raw.get("content") or {}).get("message") or "").strip()
    rpid = str(raw.get("rpid_str") or raw.get("rpid") or "").strip()
    if not text or not rpid:
        return None
    member = raw.get("member") or {}
    return FeedbackItem(
        feedback_key=rpid,
        item_key=item_key,
        parent_key=parent_key,
        author_name=str(member.get("uname") or "anonymous"),
        raw_text=text,
        like_count=max(0, int(raw.get("like") or 0)),
        reply_count=max(0, int(raw.get("rcount") or 0)),
        published_at=unix_to_utc(raw.get("ctime")),
    )
