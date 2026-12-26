"""Stage 1: Unicode normalization and spam/bot duplicate folding preserving reply trees."""

import hashlib
import re
import unicodedata

from app.domain.dataset import FeedbackItem

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_STRIP_RE = re.compile(r"[^\w\u4e00-\u9fff]+")


def normalize_feedback_text(raw_text: str) -> str:
    """Normalize full-width characters and collapse redundant whitespace."""
    normalized = unicodedata.normalize("NFKC", raw_text)
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def _dedup_fingerprint(item_key: str, clean_text: str) -> str:
    core = _PUNCT_STRIP_RE.sub("", clean_text.lower())
    if not core:
        core = clean_text.lower()
    return hashlib.sha1(f"{item_key}::{core}".encode()).hexdigest()


def clean_and_fold_feedbacks(
    feedbacks: list[FeedbackItem],
) -> tuple[list[FeedbackItem], float]:
    """Fold duplicate bot/spam comments per item while preserving reply-thread parents.

    Returns `(deduplicated_feedbacks, spam_fold_ratio)`.
    """
    if not feedbacks:
        return [], 0.0

    parent_keys = {fb.parent_key for fb in feedbacks if fb.parent_key}
    folded: list[FeedbackItem] = []
    index_by_fp: dict[str, int] = {}

    for fb in feedbacks:
        clean = normalize_feedback_text(fb.raw_text)
        if not clean:
            continue
        updated = fb.model_copy(update={"clean_text": clean, "duplicate_weight": 1})

        if updated.feedback_key in parent_keys or updated.parent_key is not None:
            folded.append(updated)
            continue

        fp = _dedup_fingerprint(updated.item_key, clean)
        existing_idx = index_by_fp.get(fp)
        if existing_idx is None:
            index_by_fp[fp] = len(folded)
            folded.append(updated)
        else:
            anchor = folded[existing_idx]
            folded[existing_idx] = anchor.model_copy(
                update={
                    "duplicate_weight": anchor.duplicate_weight + 1,
                    "like_count": anchor.like_count + updated.like_count,
                }
            )

    raw_count = len(feedbacks)
    fold_ratio = round(max(0.0, 1.0 - (len(folded) / raw_count)), 4) if raw_count else 0.0
    return folded, fold_ratio
