"""Platform-agnostic analytical mode router (SENTIMENT, ATTRIBUTION, TOPIC_MINING, COMPARISON)."""

from pydantic import BaseModel

from app.agent.prompts import MODE_PLAYBOOKS, MODE_ROUTER_PROMPT
from app.domain.analysis import AnalysisMode, TokenUsage
from app.domain.ports import LLMGateway

_COMPARISON_HINTS = ("对比", "横评", "横向", "哪篇", "哪款", "差异", "compare", "vs")
_MINING_HINTS = (
    "话题",
    "主要内容",
    "聊什么",
    "讨论",
    "争议",
    "痛点",
    "槽点",
    "需求",
    "诉求",
    "建议",
    "疑问",
    "缺陷",
    "bug",
    "改进",
    "挖掘",
)
_ATTRIBUTION_HINTS = ("归因", "为什么", "原因", "播放", "曝光", "转化", "互动率", "反差")


class ModeDecision(BaseModel):
    mode: AnalysisMode = AnalysisMode.SENTIMENT


def _heuristic_mode(user_goal: str, item_count: int) -> AnalysisMode:
    lowered = user_goal.lower()
    if item_count > 1 and any(k in lowered for k in _COMPARISON_HINTS):
        return AnalysisMode.COMPARISON
    if any(k in lowered for k in _ATTRIBUTION_HINTS):
        return AnalysisMode.ATTRIBUTION
    if any(k in lowered for k in _MINING_HINTS):
        return AnalysisMode.TOPIC_MINING
    return AnalysisMode.SENTIMENT


class ModeRouter:
    """Resolves `AUTO` mode into one of the 4 specialized attribution modes with fallback."""

    def __init__(self, llm: LLMGateway) -> None:
        self._llm = llm

    async def resolve(
        self,
        requested: AnalysisMode,
        user_goal: str,
        *,
        item_count: int = 1,
        dataset_context: str = "",
    ) -> tuple[AnalysisMode, TokenUsage]:
        if requested != AnalysisMode.AUTO:
            return requested, TokenUsage()
        ctx_block = f"\n{dataset_context}" if dataset_context else ""
        try:
            decision, usage = await self._llm.generate_structured(
                system_prompt=MODE_ROUTER_PROMPT,
                user_prompt=f"Dataset item_count={item_count}{ctx_block}\nUser goal: {user_goal}",
                schema=ModeDecision,
                fast=True,
            )
            if decision.mode != AnalysisMode.AUTO:
                return decision.mode, usage
        except Exception:
            pass
        return _heuristic_mode(user_goal, item_count), TokenUsage()

    @staticmethod
    def playbook(mode: AnalysisMode) -> str:
        resolved = AnalysisMode.SENTIMENT if mode == AnalysisMode.AUTO else mode
        return MODE_PLAYBOOKS[resolved]
