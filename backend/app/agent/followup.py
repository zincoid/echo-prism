"""Grounded multi-turn follow-up Q&A with live streaming, tool status, and verified citations."""

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.catalog import EvidenceCatalog
from app.agent.prompts import FOLLOWUP_SYSTEM_PROMPT
from app.agent.tools import build_analysis_tools
from app.domain.analysis import AnalysisReport, FollowupTurn, TokenUsage
from app.domain.ports import AnalyticsReader, LLMGateway

_TOOL_STATUS_MAP: dict[str, tuple[str, str]] = {
    "query_dataset_sql": ("querying", "正在执行数据统计下钻..."),
    "search_feedbacks": ("searching", "正在检索相关评论原话..."),
    "get_feedback_thread": ("thread", "正在展开评论楼中楼对话..."),
    "get_dataset_overview": ("querying", "正在读取数据集全局概览..."),
}
_LEAKED_TOOL_MARKUP_RE = re.compile(r"<\s*/?\s*[|｜]\s*(?:DSML|tool[_\u2581]calls?)", re.IGNORECASE)


def _extract_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, list):
        content = "".join(
            str(p.get("text", "")) if isinstance(p, dict) else str(p) for p in content
        )
    return str(content or "").strip()


def _format_report_sections(report: AnalysisReport) -> str:
    lines = [
        f"- {s.heading}：{s.claim[:260]}"
        + (
            f"（要点：{'；'.join(p[:120] for p in s.supporting_points[:3])}）"
            if s.supporting_points
            else ""
        )
        for s in report.sections[:6]
    ]
    return "\n".join(lines) if lines else "(无章节摘要)"


def _tool_status_for(tool_calls: list[dict[str, Any]]) -> tuple[str, str]:
    for tc in tool_calls:
        name = str(tc.get("name") or "")
        if name in _TOOL_STATUS_MAP:
            return _TOOL_STATUS_MAP[name]
    return ("querying", "正在调用工具检索证据...")


async def _run_tool_calls(
    tools_by_name: dict[str, Any], tool_calls: list[dict[str, Any]]
) -> list[ToolMessage]:
    results: list[ToolMessage] = []
    for tc in tool_calls:
        name, tc_id = str(tc.get("name") or ""), str(tc.get("id") or tc.get("name") or "")
        tool_obj = tools_by_name.get(name)
        if tool_obj is None:
            content = f"Unknown tool '{name}'"
        else:
            try:
                res = await tool_obj.ainvoke(tc.get("args") or {})
                content = res if isinstance(res, str) else str(res)
            except Exception as exc:
                content = f"Tool error ({name}): {exc}"
        results.append(ToolMessage(content=content, tool_call_id=tc_id, name=name))
    return results


class GroundedFollowupRunner:
    """Answers follow-up questions with live token streaming, tool drill-down, and grounding."""

    def __init__(self, llm: LLMGateway, *, max_tool_rounds: int = 3) -> None:
        self._llm = llm
        self._max_rounds = max_tool_rounds

    async def _step_llm(
        self, messages: list[AnyMessage], tools: list[Any]
    ) -> AsyncIterator[tuple[str, Any]]:
        streamer = getattr(self._llm, "stream_with_tools", None)
        if callable(streamer):
            async for event in streamer(messages=messages, tools=tools):
                yield event
            return
        ai_msg, step_usage = await self._llm.invoke_with_tools(messages=messages, tools=tools)
        text = _extract_text(ai_msg)
        if text and not getattr(ai_msg, "tool_calls", None):
            yield ("token", text)
        yield ("done", (ai_msg, step_usage))

    async def ask_stream(
        self,
        *,
        reader: AnalyticsReader,
        report: AnalysisReport,
        prior_turns: list[FollowupTurn],
        question: str,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield `status`, `token`, `reset`, and final `result` events for a follow-up turn."""
        before_ids = set(report.evidence_map.keys())
        catalog = EvidenceCatalog(existing=report.evidence_map)
        tools = build_analysis_tools(reader=reader, llm=self._llm, catalog=catalog)
        tools_by_name = {t.name: t for t in tools}
        usage = TokenUsage()

        history_str = "\n".join(f"Q: {t.question}\nA: {t.answer}" for t in prior_turns[-4:])
        sections_str = _format_report_sections(report)
        takeaways_str = "\n".join(f"- {t}" for t in report.key_takeaways[:5])
        messages: list[AnyMessage] = [
            SystemMessage(content=FOLLOWUP_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    f"Existing Report Headline: {report.headline}\n"
                    f"Existing Report Summary: {report.executive_summary}\n"
                    f"Key Takeaways:\n{takeaways_str or '(none)'}\n"
                    f"Existing Report Sections:\n{sections_str}\n\n"
                    f"Existing Evidence Digest:\n{catalog.render_prompt_digest()}\n"
                    f"Recent Follow-ups:\n{history_str or '(none)'}\n\n"
                    f"New User Question: {question}\n"
                    "Use tools only if new stats or quotes are needed; otherwise answer directly "
                    "in concise, well-structured Chinese Markdown (tables/lists allowed) with "
                    "inline evidence citations like [S1] [M1] [C1]."
                )
            ),
        ]

        yield {"type": "status", "stage": "thinking", "message": "正在结合报告与证据分析问题..."}

        raw_answer = ""
        for _ in range(self._max_rounds):
            emitted_tokens = False
            ai_msg: Any = None
            async for kind, payload in self._step_llm(messages, tools):
                if kind == "token":
                    emitted_tokens = True
                    yield {"type": "token", "delta": payload}
                elif kind == "done":
                    ai_msg, step_usage = payload
                    usage = usage.add(step_usage)

            if not isinstance(ai_msg, AIMessage):
                break
            messages.append(ai_msg)

            if ai_msg.tool_calls:
                if emitted_tokens:
                    yield {"type": "reset"}
                stage, status_msg = _tool_status_for(list(ai_msg.tool_calls))
                yield {"type": "status", "stage": stage, "message": status_msg}
                messages.extend(await _run_tool_calls(tools_by_name, list(ai_msg.tool_calls)))
                yield {
                    "type": "status",
                    "stage": "answering",
                    "message": "已获取补充证据，正在整理回答...",
                }
                continue

            candidate = _extract_text(ai_msg)
            if _LEAKED_TOOL_MARKUP_RE.search(candidate):
                if emitted_tokens:
                    yield {"type": "reset"}
                raw_answer = ""
                break
            raw_answer = candidate
            break

        if not raw_answer:
            yield {"type": "status", "stage": "answering", "message": "正在生成最终回答..."}
            fallback_msgs: list[AnyMessage] = [
                SystemMessage(content=FOLLOWUP_SYSTEM_PROMPT),
                HumanMessage(
                    content=(
                        f"Existing Report Headline: {report.headline}\n"
                        f"Existing Report Sections:\n{sections_str}\n\n"
                        f"Updated Evidence Catalog:\n{catalog.render_prompt_digest()}\n"
                        f"Recent Follow-ups:\n{history_str or '(none)'}\n\n"
                        f"Question: {question}\n"
                        "All evidence has been gathered. Write a complete, well-structured "
                        "Chinese Markdown answer with inline citations [S*]/[M*]/[C*]/[R*]. "
                        "Do NOT output any tool call syntax or XML tags."
                    )
                ),
            ]
            async for kind, payload in self._step_llm(fallback_msgs, []):
                if kind == "token":
                    yield {"type": "token", "delta": payload}
                elif kind == "done":
                    fallback_msg, extra_usage = payload
                    usage = usage.add(extra_usage)
                    raw_answer = _extract_text(fallback_msg)

        all_ev = catalog.all_items()
        valid_cids: list[str] = []

        def _clean_inline(match: re.Match[str]) -> str:
            cid = match.group(1)
            if cid in all_ev:
                if cid not in valid_cids:
                    valid_cids.append(cid)
                return f"[{cid}]"
            return ""

        clean_answer = re.sub(r"\[([SMCR]\d+)\]", _clean_inline, raw_answer).strip()
        new_ev = {eid: ev for eid, ev in all_ev.items() if eid not in before_ids}
        updated_report = report.model_copy(update={"evidence_map": all_ev})

        turn = FollowupTurn(
            question=question,
            answer=clean_answer,
            citation_ids=valid_cids,
            new_evidence=new_ev,
            created_at=datetime.now(UTC),
        )
        yield {"type": "result", "turn": turn, "updated_report": updated_report, "usage": usage}

    async def ask(
        self,
        *,
        reader: AnalyticsReader,
        report: AnalysisReport,
        prior_turns: list[FollowupTurn],
        question: str,
    ) -> tuple[FollowupTurn, AnalysisReport, TokenUsage]:
        final: dict[str, Any] | None = None
        async for event in self.ask_stream(
            reader=reader, report=report, prior_turns=prior_turns, question=question
        ):
            if event.get("type") == "result":
                final = event
        assert final is not None
        return final["turn"], final["updated_report"], final["usage"]
