"""Stage 2: Concurrent micro-batch sentiment, intent, and aspect tagging with fallback."""

import asyncio
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, Field

from app.domain.dataset import FeedbackItem, IntentLabel, SentimentLabel
from app.domain.ports import LLMGateway

_NEG_WORDS = ("差", "慢", "烂", "卡", "断连", "缩水", "发烫", "掉电", "贵", "坑", "bug", "掉帧")
_POS_WORDS = ("好", "赞", "稳", "棒", "喜欢", "真香", "满意", "干净", "推荐", "给力")
_Q_WORDS = ("?", "？", "怎么", "请问", "求测", "什么时候", "能不能")
_BUY_WORDS = ("下单", "购买", "蹲", "入手", "链接", "价格")


class SingleTagPrediction(BaseModel):
    feedback_key: str
    sentiment: SentimentLabel = SentimentLabel.NEUTRAL
    intent: IntentLabel = IntentLabel.DISCUSSION
    aspect: str = Field(default="general", max_length=48)


class BatchTagResponse(BaseModel):
    items: list[SingleTagPrediction] = Field(default_factory=list)


_TAGGER_SYSTEM_PROMPT = (
    "You classify user comments for content attribution analytics. "
    "For each input `[feedback_key] text`, return exact `feedback_key`, `sentiment` "
    "(positive/neutral/negative), `intent` (praise/complaint/question/suggestion/"
    "purchase_intent/discussion/spam), and a concise 2-6 character `aspect` topic noun."
)


def _heuristic_tag(fb: FeedbackItem) -> tuple[SentimentLabel, IntentLabel, str]:
    text = (fb.clean_text or fb.raw_text).lower()
    neg = any(w in text for w in _NEG_WORDS)
    pos = any(w in text for w in _POS_WORDS)
    sentiment = (
        SentimentLabel.NEGATIVE
        if neg and not pos
        else (SentimentLabel.POSITIVE if pos and not neg else SentimentLabel.NEUTRAL)
    )
    if fb.duplicate_weight >= 4:
        intent = IntentLabel.SPAM
    elif any(w in text for w in _Q_WORDS):
        intent = IntentLabel.QUESTION
    elif any(w in text for w in _BUY_WORDS):
        intent = IntentLabel.PURCHASE_INTENT
    elif sentiment == SentimentLabel.NEGATIVE:
        intent = IntentLabel.COMPLAINT
    elif sentiment == SentimentLabel.POSITIVE:
        intent = IntentLabel.PRAISE
    else:
        intent = IntentLabel.DISCUSSION
    return sentiment, intent, "general"


class FeedbackTagger:
    """Annotates deduplicated FeedbackItems using concurrent micro-batches on the fast LLM."""

    def __init__(
        self,
        llm: LLMGateway,
        *,
        batch_size: int = 20,
        max_concurrency: int = 4,
    ) -> None:
        self._llm = llm
        self._batch_size = batch_size
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def tag_feedbacks(
        self,
        feedbacks: list[FeedbackItem],
        *,
        on_progress: Callable[[int, int], Awaitable[None]] | None = None,
    ) -> list[FeedbackItem]:
        if not feedbacks:
            return []
        total = len(feedbacks)
        completed = 0
        if on_progress is not None:
            await on_progress(0, total)
        batches = [feedbacks[i : i + self._batch_size] for i in range(0, total, self._batch_size)]

        async def _run_batch(batch: list[FeedbackItem]) -> list[FeedbackItem]:
            nonlocal completed
            out = await self._tag_batch(batch)
            completed += len(batch)
            if on_progress is not None:
                await on_progress(min(completed, total), total)
            return out

        results = await asyncio.gather(*(_run_batch(batch) for batch in batches))
        return [item for group in results for item in group]

    async def _tag_batch(self, batch: list[FeedbackItem]) -> list[FeedbackItem]:
        lines = [f"[{fb.feedback_key}] {(fb.clean_text or fb.raw_text)[:280]}" for fb in batch]
        user_prompt = "Classify every comment below:\n" + "\n".join(lines)
        predictions: dict[str, SingleTagPrediction] = {}
        async with self._semaphore:
            try:
                parsed, _ = await self._llm.generate_structured(
                    system_prompt=_TAGGER_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    schema=BatchTagResponse,
                    fast=True,
                )
                predictions = {p.feedback_key: p for p in parsed.items}
            except Exception:
                predictions = {}

        annotated: list[FeedbackItem] = []
        for fb in batch:
            pred = predictions.get(fb.feedback_key)
            if pred is not None:
                aspect = pred.aspect.strip()[:48] or "general"
                annotated.append(
                    fb.model_copy(
                        update={
                            "sentiment": pred.sentiment,
                            "intent": pred.intent,
                            "aspect": aspect,
                        }
                    )
                )
            else:
                sentiment, intent, aspect = _heuristic_tag(fb)
                annotated.append(
                    fb.model_copy(
                        update={"sentiment": sentiment, "intent": intent, "aspect": aspect}
                    )
                )
        return annotated
