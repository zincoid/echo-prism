"""Unit tests for the 4-stage enrichment pipeline (cleaner, tagger, embedder, clusterer)."""

from collections.abc import Sequence
from typing import Any, TypeVar

from pydantic import BaseModel

from app.domain.analysis import TokenUsage
from app.domain.dataset import FeedbackItem, IntentLabel, SentimentLabel
from app.pipeline.cleaner import clean_and_fold_feedbacks
from app.pipeline.clusterer import FeedbackClusterer
from app.pipeline.embedder import FeedbackEmbedder
from app.pipeline.tagger import BatchTagResponse, FeedbackTagger, SingleTagPrediction

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class FakePipelineLLM:
    """In-memory deterministic fake LLMGateway for pipeline unit testing."""

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[SchemaT],
        fast: bool = False,
    ) -> tuple[SchemaT, TokenUsage]:
        if schema is BatchTagResponse:
            preds = []
            for line in user_prompt.splitlines():
                if not line.startswith("["):
                    continue
                key = line.split("]", maxsplit=1)[0][1:]
                is_neg = "续航" in line or "断连" in line
                preds.append(
                    SingleTagPrediction(
                        feedback_key=key,
                        sentiment=SentimentLabel.NEGATIVE if is_neg else SentimentLabel.POSITIVE,
                        intent=IntentLabel.COMPLAINT if is_neg else IntentLabel.PRAISE,
                        aspect="续航功耗" if "续航" in line else "降噪体验",
                    )
                )
            return BatchTagResponse(items=preds), TokenUsage(total_tokens=40)  # type: ignore[return-value]
        instance = schema.model_validate(
            {"topic_label": "核心反馈簇", "topic_summary": "用户集中讨论续航表现与降噪舒适度。"}
        )
        return instance, TokenUsage(total_tokens=25)

    async def invoke_with_tools(
        self, *, messages: Sequence[Any], tools: Sequence[Any]
    ) -> tuple[Any, TokenUsage]:
        raise NotImplementedError

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]] | None:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * 8
            if "续航" in text or "掉电" in text:
                vec[0] = 1.0
                vec[1] = 0.2
            else:
                vec[4] = 1.0
                vec[5] = 0.3
            vectors.append(vec)
        return vectors


async def test_cleaner_folds_spam_duplicates_but_preserves_reply_parents() -> None:
    raw = [
        FeedbackItem(feedback_key="P1", item_key="I1", raw_text="续航缩水明显", like_count=10),
        FeedbackItem(
            feedback_key="R1",
            item_key="I1",
            parent_key="P1",
            raw_text="确实掉电快",
            like_count=3,
        ),
        FeedbackItem(feedback_key="S1", item_key="I1", raw_text="好物必买！！！", like_count=1),
        FeedbackItem(feedback_key="S2", item_key="I1", raw_text="好物必买!", like_count=2),
        FeedbackItem(feedback_key="S3", item_key="I1", raw_text="好物必买！！", like_count=0),
    ]
    folded, ratio = clean_and_fold_feedbacks(raw)

    assert len(folded) == 3
    assert ratio == 0.4
    spam_item = next(f for f in folded if f.feedback_key == "S1")
    assert spam_item.duplicate_weight == 3
    assert spam_item.like_count == 3


async def test_tagger_embedder_and_clusterer_end_to_end() -> None:
    llm = FakePipelineLLM()
    items = [
        FeedbackItem(feedback_key=f"A{i}", item_key="I1", raw_text=f"开启降噪续航掉电太快 {i}")
        for i in range(4)
    ] + [
        FeedbackItem(feedback_key=f"B{i}", item_key="I1", raw_text=f"地铁降噪非常干净舒适 {i}")
        for i in range(4)
    ]
    folded, _ = clean_and_fold_feedbacks(items)
    tagged = await FeedbackTagger(llm).tag_feedbacks(folded)
    embedded, coverage = await FeedbackEmbedder(llm, expected_dim=8).embed_feedbacks(tagged)
    clustered, clusters = await FeedbackClusterer(llm).cluster_feedbacks(embedded)

    assert coverage == 1.0
    assert len(clusters) == 2
    assert all(fb.cluster_id is not None for fb in clustered)
    assert sum(c.feedback_count for c in clusters) == 8
