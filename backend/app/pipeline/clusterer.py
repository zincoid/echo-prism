"""Stage 4: `scikit-learn` normalized K-Means clustering + silhouette selection."""

import asyncio
from collections import Counter

import numpy as np
from pydantic import BaseModel, Field
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import normalize

from app.domain.dataset import FeedbackCluster, FeedbackItem
from app.domain.ports import LLMGateway


class ClusterTopicDraft(BaseModel):
    topic_label: str = Field(max_length=80)
    topic_summary: str = Field(max_length=300)


_CLUSTER_PROMPT = (
    "Summarize this cluster of user feedback into a crisp `topic_label` (4-14 chars) "
    "and a factual 1-2 sentence `topic_summary` capturing the core user viewpoint."
)


def _fit_kmeans_sync(texts: list[str], embeddings: list[list[float] | None]) -> list[int]:
    n_samples = len(texts)
    if n_samples <= 3:
        return [0] * n_samples

    has_dense = all(vec is not None and len(vec) > 0 for vec in embeddings)
    if has_dense:
        matrix = normalize(np.asarray(embeddings, dtype=np.float32), norm="l2")
    else:
        vec_model = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), max_features=1024)
        sparse = vec_model.fit_transform(texts)
        if sparse.shape[1] < 2:
            return [0] * n_samples
        matrix = normalize(sparse, norm="l2")

    max_k = min(8, max(2, n_samples // 3))
    if max_k <= 2 or n_samples < 6:
        k_opt = min(2, n_samples)
        km = KMeans(n_clusters=k_opt, n_init="auto", random_state=42)
        return [int(c) for c in km.fit_predict(matrix)]

    best_score = -1.0
    best_labels: list[int] = [0] * n_samples
    for k in range(2, max_k + 1):
        km = KMeans(n_clusters=k, n_init="auto", random_state=42)
        labels = km.fit_predict(matrix)
        if len(set(labels)) < 2:
            continue
        score = float(silhouette_score(matrix, labels, metric="cosine"))
        if score > best_score:
            best_score = score
            best_labels = [int(c) for c in labels]
    return best_labels


class FeedbackClusterer:
    """Clusters deduplicated feedbacks off-loop via `asyncio.to_thread` and summarizes clusters."""

    def __init__(self, llm: LLMGateway) -> None:
        self._llm = llm

    async def cluster_feedbacks(
        self, feedbacks: list[FeedbackItem]
    ) -> tuple[list[FeedbackItem], list[FeedbackCluster]]:
        if not feedbacks:
            return [], []

        texts = [fb.clean_text or fb.raw_text for fb in feedbacks]
        embeddings = [fb.embedding for fb in feedbacks]
        labels = await asyncio.to_thread(_fit_kmeans_sync, texts, embeddings)

        assigned = [
            fb.model_copy(update={"cluster_id": cid})
            for fb, cid in zip(feedbacks, labels, strict=False)
        ]
        grouped: dict[int, list[FeedbackItem]] = {}
        for fb in assigned:
            assert fb.cluster_id is not None
            grouped.setdefault(fb.cluster_id, []).append(fb)

        total_weight = sum(fb.duplicate_weight for fb in assigned) or 1
        clusters = await asyncio.gather(
            *(
                self._summarize_cluster(cid, members, total_weight)
                for cid, members in sorted(grouped.items())
            )
        )
        clusters_sorted = sorted(clusters, key=lambda c: c.feedback_count, reverse=True)
        return assigned, clusters_sorted

    async def _summarize_cluster(
        self, cid: int, members: list[FeedbackItem], total_weight: int
    ) -> FeedbackCluster:
        ranked = sorted(members, key=lambda f: (f.like_count, f.duplicate_weight), reverse=True)
        samples = ranked[:5]
        weight_count = sum(m.duplicate_weight for m in members)
        sent_dist = dict(Counter(m.sentiment.value for m in members))
        aspects = [m.aspect for m in members if m.aspect and m.aspect != "general"]
        fallback_aspect = Counter(aspects).most_common(1)[0][0] if aspects else f"Topic #{cid + 1}"

        sample_lines = "\n".join(
            f"- ({s.sentiment.value}, likes={s.like_count}) {(s.clean_text or s.raw_text)[:180]}"
            for s in samples
        )
        label = fallback_aspect
        summary = (samples[0].clean_text or samples[0].raw_text)[:160]
        try:
            draft, _ = await self._llm.generate_structured(
                system_prompt=_CLUSTER_PROMPT,
                user_prompt=f"Cluster samples:\n{sample_lines}",
                schema=ClusterTopicDraft,
                fast=True,
            )
            label = draft.topic_label.strip() or fallback_aspect
            summary = draft.topic_summary.strip() or summary
        except Exception:
            pass

        return FeedbackCluster(
            cluster_id=cid,
            topic_label=label,
            topic_summary=summary,
            feedback_count=weight_count,
            ratio=round(min(1.0, weight_count / total_weight), 4),
            total_likes=sum(m.like_count for m in members),
            sentiment_dist=sent_dist,
            sample_feedback_keys=[s.feedback_key for s in samples[:3]],
        )
