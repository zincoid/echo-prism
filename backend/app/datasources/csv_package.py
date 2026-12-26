"""Multi-encoding CSV & ZIP package adapter built on `charset-normalizer` and `Polars`."""

import hashlib
import math
import re

import polars as pl

from app.datasources.csv_helpers import (
    FEEDBACK_ALIASES,
    ITEM_ALIASES,
    extract_csv_tables,
    infer_ext_metrics,
    parse_count,
    parse_timestamp,
    resolve_columns,
)
from app.domain.dataset import (
    CanonicalDataset,
    ContentItem,
    FeedbackItem,
    MetricDefinition,
    SourceSpec,
)
from app.domain.errors import ValidationFailedError


class GenericCsvPackageAdapter:
    """Ingests single feedback CSVs or `items.csv + feedbacks.csv` ZIP packages."""

    source_type = "csv_package"

    def __init__(self, *, max_bytes: int = 10_485_760) -> None:
        self._max_bytes = max_bytes

    def compute_fingerprint(self, spec: SourceSpec) -> str:
        digest = hashlib.sha256()
        digest.update(b"csv_package:")
        digest.update(spec.raw_bytes or b"")
        digest.update(repr(sorted(spec.column_mapping.items())).encode())
        return digest.hexdigest()

    async def validate(self, spec: SourceSpec) -> None:
        if not spec.raw_bytes:
            raise ValidationFailedError("CSV/ZIP upload payload is empty")
        if len(spec.raw_bytes) > self._max_bytes:
            limit_mb = self._max_bytes // (1024 * 1024)
            raise ValidationFailedError(f"File exceeds {limit_mb}MB limit")
        _, fb_df = extract_csv_tables(spec.raw_bytes, spec.filename)
        fb_cols = resolve_columns(fb_df.columns, FEEDBACK_ALIASES, spec.column_mapping)
        if "raw_text" not in fb_cols:
            raise ValidationFailedError(
                f"Cannot locate comment text column in {fb_df.columns}; "
                "specify column_mapping.raw_text"
            )

    async def fetch(self, spec: SourceSpec) -> CanonicalDataset:
        await self.validate(spec)
        assert spec.raw_bytes is not None
        items_df, fb_df = extract_csv_tables(spec.raw_bytes, spec.filename)
        fb_map = resolve_columns(fb_df.columns, FEEDBACK_ALIASES, spec.column_mapping)
        text_col = fb_map["raw_text"]

        feedbacks: list[FeedbackItem] = []
        counts_by_item: dict[str, int] = {}
        seen_fkeys: set[str] = set()
        for idx, row in enumerate(fb_df.to_dicts(), start=1):
            text = str(row.get(text_col) or "").strip()
            if not text:
                continue
            ikey = str(row.get(fb_map.get("item_key", "")) or "ITEM-1").strip() or "ITEM-1"
            fkey = str(row.get(fb_map.get("feedback_key", "")) or f"FB-{idx}").strip()
            if fkey in seen_fkeys:
                fkey = f"{fkey}-{idx}"
            seen_fkeys.add(fkey)
            pkey = str(row.get(fb_map.get("parent_key", "")) or "").strip() or None
            counts_by_item[ikey] = counts_by_item.get(ikey, 0) + 1
            feedbacks.append(
                FeedbackItem(
                    feedback_key=fkey,
                    item_key=ikey,
                    parent_key=pkey,
                    author_name=str(row.get(fb_map.get("author_name", "")) or "user").strip(),
                    raw_text=text,
                    like_count=parse_count(row.get(fb_map.get("like_count", ""))),
                    reply_count=parse_count(row.get(fb_map.get("reply_count", ""))),
                    published_at=parse_timestamp(row.get(fb_map.get("published_at", ""))),
                )
            )
        if not feedbacks:
            raise ValidationFailedError("No non-empty feedback rows found after cleaning")

        items, metric_defs = self._build_items(items_df, spec.column_mapping, counts_by_item)
        return CanonicalDataset(
            name=spec.name or spec.filename or "CSV Dataset",
            source_type=self.source_type,
            source_uri=spec.filename,
            metric_definitions=metric_defs,
            items=items,
            feedbacks=feedbacks,
        )

    def _build_items(
        self,
        items_df: pl.DataFrame | None,
        overrides: dict[str, str],
        counts_by_item: dict[str, int],
    ) -> tuple[list[ContentItem], list[MetricDefinition]]:
        if items_df is None:
            synth = [
                ContentItem(item_key=k, headline=k, comment_count=c)
                for k, c in counts_by_item.items()
            ]
            return synth, []
        imap = resolve_columns(items_df.columns, ITEM_ALIASES, overrides)
        metric_defs, ext_col_map = infer_ext_metrics(items_df, set(imap.values()))
        items: list[ContentItem] = []
        seen_keys: set[str] = set()
        for idx, row in enumerate(items_df.to_dicts(), start=1):
            ikey = str(row.get(imap.get("item_key", "")) or f"ITEM-{idx}").strip()
            if ikey in seen_keys:
                continue
            seen_keys.add(ikey)
            raw_tags = str(row.get(imap.get("tags", "")) or "").strip()
            tags = [t.strip() for t in re.split(r"[|,;/]", raw_tags) if t.strip()]
            ext: dict[str, int | float] = {}
            for col, mkey in ext_col_map.items():
                val = row.get(col)
                if (
                    isinstance(val, (int, float))
                    and not isinstance(val, bool)
                    and math.isfinite(float(val))
                ):
                    ext[mkey] = int(val) if isinstance(val, int) else float(val)
            items.append(
                ContentItem(
                    item_key=ikey,
                    headline=str(row.get(imap.get("headline", "")) or ikey).strip(),
                    body_text=str(row.get(imap.get("body_text", "")) or "").strip(),
                    author_name=str(row.get(imap.get("author_name", "")) or "").strip(),
                    published_at=parse_timestamp(row.get(imap.get("published_at", ""))),
                    tags=tags,
                    view_count=parse_count(row.get(imap.get("view_count", ""))),
                    like_count=parse_count(row.get(imap.get("like_count", ""))),
                    share_count=parse_count(row.get(imap.get("share_count", ""))),
                    comment_count=parse_count(row.get(imap.get("comment_count", "")))
                    or counts_by_item.get(ikey, 0),
                    ext_metrics=ext,
                )
            )
        for orphan_key, cnt in counts_by_item.items():
            if orphan_key not in seen_keys:
                items.append(
                    ContentItem(item_key=orphan_key, headline=orphan_key, comment_count=cnt)
                )
        return items, metric_defs
