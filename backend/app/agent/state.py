"""Internal LangGraph AgentState and opaque JSON checkpoint serialization."""

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, messages_from_dict, messages_to_dict
from langgraph.graph.message import add_messages

from app.domain.analysis import AnalysisMode


class AgentState(TypedDict):
    """Stateful cyclic graph state isolated inside `app/agent/`."""

    user_goal: str
    requested_mode: str
    resolved_mode: str
    plan_hypotheses: list[str]
    messages: Annotated[list[AnyMessage], add_messages]
    evidence_map: dict[str, dict[str, Any]]
    draft_report: dict[str, Any] | None
    verified_report: dict[str, Any] | None
    critic_verdict: dict[str, Any] | None
    tool_steps: int
    critic_round: int
    stripped_citations: int
    numeric_warnings: int
    token_usage: dict[str, int]
    node_durations_ms: dict[str, int]
    resume_target: str


def build_initial_state(
    *,
    user_goal: str,
    mode: AnalysisMode,
    checkpoint: dict[str, Any] | None = None,
) -> AgentState:
    """Create a fresh AgentState or rehydrate from a persisted JSON checkpoint."""
    if checkpoint:
        raw_msgs = checkpoint.get("messages") or []
        return AgentState(
            user_goal=str(checkpoint.get("user_goal") or user_goal),
            requested_mode=str(checkpoint.get("requested_mode") or mode.value),
            resolved_mode=str(checkpoint.get("resolved_mode") or mode.value),
            plan_hypotheses=list(checkpoint.get("plan_hypotheses") or []),
            messages=messages_from_dict(raw_msgs) if raw_msgs else [],
            evidence_map=dict(checkpoint.get("evidence_map") or {}),
            draft_report=checkpoint.get("draft_report"),
            verified_report=checkpoint.get("verified_report"),
            critic_verdict=checkpoint.get("critic_verdict"),
            tool_steps=int(checkpoint.get("tool_steps") or 0),
            critic_round=int(checkpoint.get("critic_round") or 0),
            stripped_citations=int(checkpoint.get("stripped_citations") or 0),
            numeric_warnings=int(checkpoint.get("numeric_warnings") or 0),
            token_usage=dict(
                checkpoint.get("token_usage")
                or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
            ),
            node_durations_ms=dict(checkpoint.get("node_durations_ms") or {}),
            resume_target=str(checkpoint.get("resume_target") or "planner"),
        )

    return AgentState(
        user_goal=user_goal,
        requested_mode=mode.value,
        resolved_mode=mode.value,
        plan_hypotheses=[],
        messages=[],
        evidence_map={},
        draft_report=None,
        verified_report=None,
        critic_verdict=None,
        tool_steps=0,
        critic_round=0,
        stripped_citations=0,
        numeric_warnings=0,
        token_usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        node_durations_ms={},
        resume_target="planner",
    )


def export_checkpoint(state: AgentState) -> dict[str, Any]:
    """Serialize AgentState into a pure JSON-compatible dict for PostgreSQL storage."""
    return {
        "user_goal": state["user_goal"],
        "requested_mode": state["requested_mode"],
        "resolved_mode": state["resolved_mode"],
        "plan_hypotheses": list(state["plan_hypotheses"]),
        "messages": messages_to_dict(state["messages"]),
        "evidence_map": dict(state["evidence_map"]),
        "draft_report": state["draft_report"],
        "verified_report": state["verified_report"],
        "critic_verdict": state["critic_verdict"],
        "tool_steps": state["tool_steps"],
        "critic_round": state["critic_round"],
        "stripped_citations": state["stripped_citations"],
        "numeric_warnings": state["numeric_warnings"],
        "token_usage": dict(state["token_usage"]),
        "node_durations_ms": dict(state["node_durations_ms"]),
        "resume_target": state["resume_target"],
    }


ACTIVE_GRAPH_STAGES = frozenset(
    {"planner", "investigator", "tools", "synthesizer", "verifier", "critic"}
)


def initial_active_stage(checkpoint: dict[str, Any] | None) -> str:
    """Resolve the active stage label when starting or resuming from a checkpoint."""
    target = str((checkpoint or {}).get("resume_target") or "")
    return target if target in ACTIVE_GRAPH_STAGES else "planner"


def next_active_stage(finished_node: str, checkpoint: dict[str, Any]) -> str:
    """Resolve the next stage currently executing after `finished_node` completes."""
    if finished_node == "synthesizer":
        return "verifier"
    target = str(checkpoint.get("resume_target") or "")
    if target in ACTIVE_GRAPH_STAGES:
        return target
    return "completed" if target == "done" else finished_node


def checkpoint_progress_detail(checkpoint: dict[str, Any] | None) -> dict[str, Any]:
    """Extract live progress counters and per-node durations from a checkpoint snapshot."""
    data = checkpoint or {}
    return {
        "tool_steps": int(data.get("tool_steps") or 0),
        "critic_round": int(data.get("critic_round") or 0),
        "evidence_count": len(data.get("evidence_map") or {}),
        "node_durations_ms": dict(data.get("node_durations_ms") or {}),
    }
