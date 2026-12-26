"""Stage 3: Batch vector embedding enrichment with graceful degradation."""

from app.domain.dataset import FeedbackItem
from app.domain.ports import LLMGateway


class FeedbackEmbedder:
    """Populates normalized semantic embeddings on FeedbackItems via LLMGateway."""

    def __init__(self, llm: LLMGateway, *, expected_dim: int = 1024) -> None:
        self._llm = llm
        self._expected_dim = expected_dim

    async def embed_feedbacks(
        self, feedbacks: list[FeedbackItem]
    ) -> tuple[list[FeedbackItem], float]:
        """Return `(updated_feedbacks, embedding_coverage_ratio)`."""
        if not feedbacks:
            return [], 0.0

        texts = [fb.clean_text or fb.raw_text for fb in feedbacks]
        vectors = await self._llm.embed_texts(texts)
        if not vectors or len(vectors) != len(feedbacks):
            return feedbacks, 0.0

        enriched: list[FeedbackItem] = []
        valid_count = 0
        for fb, vec in zip(feedbacks, vectors, strict=False):
            if vec and len(vec) == self._expected_dim:
                enriched.append(fb.model_copy(update={"embedding": vec}))
                valid_count += 1
            else:
                enriched.append(fb)
        coverage = round(valid_count / len(feedbacks), 4)
        return enriched, coverage
