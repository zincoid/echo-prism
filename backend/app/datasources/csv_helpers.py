"""Encoding detection, Polars CSV/ZIP extraction, and column alias helpers."""

import io
import re
import zipfile
from datetime import UTC, datetime
from typing import Any

import polars as pl
from charset_normalizer import from_bytes

from app.domain.dataset import MetricDefinition
from app.domain.errors import ValidationFailedError

ITEM_ALIASES: dict[str, tuple[str, ...]] = {
    "item_key": ("item_key", "item_id", "content_id", "post_id", "bvid", "id", "作品id", "内容id"),
    "headline": ("headline", "title", "subject", "标题", "作品标题"),
    "body_text": ("body_text", "body", "content", "description", "desc", "正文", "简介"),
    "author_name": ("author_name", "author", "creator", "user_name", "作者", "博主"),
    "published_at": ("published_at", "publish_time", "created_at", "date", "发布时间"),
    "tags": ("tags", "tag", "topics", "标签", "话题"),
    "view_count": (
        "view_count",
        "views",
        "impressions",
        "read_count",
        "播放量",
        "阅读量",
        "曝光量",
    ),
    "like_count": ("like_count", "likes", "digg_count", "点赞数", "点赞"),
    "share_count": ("share_count", "shares", "reposts", "forward_count", "转发数", "分享数"),
    "comment_count": ("comment_count", "comments", "reply_count", "评论数"),
}

FEEDBACK_ALIASES: dict[str, tuple[str, ...]] = {
    "feedback_key": ("feedback_key", "comment_id", "feedback_id", "rpid", "id", "评论id"),
    "item_key": ("item_key", "item_id", "content_id", "post_id", "bvid", "作品id", "内容id"),
    "parent_key": ("parent_key", "parent_id", "root_id", "reply_to", "父评论id"),
    "author_name": ("author_name", "user_name", "username", "author", "nickname", "评论者", "昵称"),
    "raw_text": ("raw_text", "text", "content", "comment", "message", "body", "评论内容", "内容"),
    "like_count": ("like_count", "likes", "upvotes", "digg_count", "点赞数", "点赞"),
    "reply_count": ("reply_count", "replies", "sub_count", "回复数"),
    "published_at": (
        "published_at",
        "created_at",
        "comment_time",
        "time",
        "date",
        "评论时间",
        "时间",
    ),
}


def decode_csv_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    match = from_bytes(raw).best()
    return str(match) if match is not None else raw.decode("gb18030", errors="replace")


def read_polars_csv(raw: bytes) -> pl.DataFrame:
    if not raw or not raw.strip():
        raise ValidationFailedError("Uploaded CSV payload is empty")
    try:
        df = pl.read_csv(io.StringIO(decode_csv_bytes(raw)), infer_schema_length=2000)
    except Exception as exc:
        raise ValidationFailedError(f"Failed to parse CSV table: {exc}") from exc
    if df.height == 0 or df.width == 0:
        raise ValidationFailedError("CSV table contains zero data rows")
    return df.rename({c: c.strip() for c in df.columns})


def resolve_columns(
    columns: list[str], aliases: dict[str, tuple[str, ...]], overrides: dict[str, str]
) -> dict[str, str]:
    lower_map = {c.lower(): c for c in columns}
    resolved: dict[str, str] = {}
    for canonical, candidates in aliases.items():
        manual = overrides.get(canonical, "").strip()
        if manual and manual in columns:
            resolved[canonical] = manual
            continue
        for alias in candidates:
            hit = lower_map.get(alias.lower())
            if hit:
                resolved[canonical] = hit
                break
    return resolved


def parse_count(val: Any) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, (int, float)):
        return max(0, int(val))
    s = str(val).strip().replace(",", "").lower()
    mult = 10000.0 if s.endswith(("w", "万")) else (1000.0 if s.endswith("k") else 1.0)
    if mult > 1.0:
        s = s[:-1]
    try:
        return max(0, int(float(s) * mult))
    except ValueError:
        return 0


def parse_timestamp(val: Any) -> datetime | None:
    if val is None or str(val).strip() == "":
        return None
    s = str(val).strip()
    if s.isdigit():
        ts = int(s)
        return datetime.fromtimestamp(ts / 1000 if ts > 10**11 else ts, tz=UTC)
    try:
        dt = datetime.fromisoformat(s.replace("/", "-").replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


_MAX_ZIP_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_RESERVED_ITEM_COLS = frozenset(
    {
        "id",
        "dataset_id",
        "item_key",
        "headline",
        "body_text",
        "author_name",
        "published_at",
        "tags",
        "view_count",
        "like_count",
        "share_count",
        "comment_count",
        "ext_metrics",
    }
)


def extract_csv_tables(raw_bytes: bytes, filename: str) -> tuple[pl.DataFrame | None, pl.DataFrame]:
    if filename.lower().endswith(".zip") or raw_bytes[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                total_uncompressed = sum(info.file_size for info in zf.infolist())
                if total_uncompressed > _MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise ValidationFailedError("Uncompressed ZIP content exceeds 50MB safety cap")
                csv_names = [
                    n
                    for n in zf.namelist()
                    if n.lower().endswith(".csv") and not n.startswith("__MACOSX")
                ]
                if not csv_names:
                    raise ValidationFailedError("ZIP archive contains no .csv files")
                items_df: pl.DataFrame | None = None
                feedbacks_df: pl.DataFrame | None = None
                for entry in csv_names:
                    base = entry.rsplit("/", maxsplit=1)[-1].lower()
                    df = read_polars_csv(zf.read(entry))
                    if any(k in base for k in ("item", "post", "content", "work")):
                        items_df = df
                    else:
                        feedbacks_df = df
                if feedbacks_df is None:
                    raise ValidationFailedError("ZIP package must include a feedbacks CSV")
                return items_df, feedbacks_df
        except zipfile.BadZipFile as exc:
            raise ValidationFailedError("Corrupted ZIP archive") from exc
    return None, read_polars_csv(raw_bytes)


def infer_ext_metrics(
    items_df: pl.DataFrame, mapped_cols: set[str]
) -> tuple[list[MetricDefinition], dict[str, str]]:
    defs: list[MetricDefinition] = []
    col_to_key: dict[str, str] = {}
    used_keys: set[str] = set(_RESERVED_ITEM_COLS)
    seq = 1
    for col, dtype in zip(items_df.columns, items_df.dtypes, strict=False):
        if col in mapped_cols or not dtype.is_numeric():
            continue
        slug = re.sub(r"[^a-z0-9_]+", "_", col.strip().lower()).strip("_")
        if not slug:
            slug = f"metric_{seq}"
            seq += 1
        elif not slug[0].isalpha() or len(slug) < 2:
            slug = f"m_{slug}"
        base_key = slug[:42]
        key = base_key
        suffix = 2
        while key in used_keys:
            key = f"{base_key}_{suffix}"
            suffix += 1
        used_keys.add(key)
        vtype = "int" if dtype.is_integer() else "float"
        defs.append(MetricDefinition(key=key, label=col, value_type=vtype))
        col_to_key[col] = key
    return defs, col_to_key
