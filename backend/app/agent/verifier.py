"""Deterministic citation backfill and regex numeric consistency verifier."""

import re

from app.domain.analysis import (
    AnalysisMode,
    AnalysisReport,
    ChartIntent,
    EvidenceItem,
    ReportSection,
)

_INLINE_ID_RE = re.compile(r"\[([SMCR]\d+)\]")
_THOUSAND_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.-])(\d{2,}(?:\.\d+)?)(?![A-Za-z0-9_])")


def _normalize_thousands(text: str) -> str:
    return _THOUSAND_COMMA_RE.sub("", text)


def _derive_column_aggregates(vals: list[float]) -> list[float]:
    """Allow common derived totals, top-k sums, differences, and shares within one column."""
    derived: list[float] = []
    if len(vals) < 2:
        return derived
    total = sum(vals)
    derived.append(total)
    prefix = 0.0
    for idx, val in enumerate(vals[:6]):
        prefix += val
        if idx >= 1:
            derived.append(prefix)
    head = vals[:10]
    for i in range(len(head)):
        for j in range(i + 1, len(head)):
            derived.append(head[i] + head[j])
            derived.append(abs(head[i] - head[j]))
    tri = vals[:7]
    for i in range(len(tri)):
        for j in range(i + 1, len(tri)):
            for k in range(j + 1, len(tri)):
                derived.append(tri[i] + tri[j] + tri[k])
    if total > 0 and all(v >= 0 for v in vals):
        running = 0.0
        for val in vals:
            derived.append(val / total * 100.0)
            running += val
            derived.append(running / total * 100.0)
    return derived


def _collect_evidence_numbers(ev: EvidenceItem) -> list[float]:
    nums: list[float] = []
    if ev.like_count is not None:
        nums.append(float(ev.like_count))
    for match in re.finditer(r"\d+(?:\.\d+)?", _normalize_thousands(ev.summary or "")):
        nums.append(float(match.group(0)))
    col_values: dict[str, list[float]] = {}
    for row in ev.rows[:25]:
        for col, val in row.items():
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                fval = float(val)
                nums.append(fval)
                if col != "id" and not col.endswith("_id"):
                    col_values.setdefault(col, []).append(fval)
    for vals in col_values.values():
        nums.extend(_derive_column_aggregates(vals))
    for rep in ev.thread_replies:
        lcnt = rep.get("like_count")
        if isinstance(lcnt, (int, float)) and not isinstance(lcnt, bool):
            nums.append(float(lcnt))
    return nums


def _matches_any(target: float, pool: list[float]) -> bool:
    for ref in pool:
        if abs(target - ref) < 1e-6:
            return True
        if ref != 0 and abs(target - ref) / abs(ref) <= 0.015:
            return True
        if ref != 0 and abs(target - ref * 100.0) <= 0.6:
            return True
    return False


def verify_report_against_evidence(
    *,
    evidence_items: dict[str, EvidenceItem],
    resolved_mode: AnalysisMode,
    headline: str,
    executive_summary: str,
    key_takeaways: list[str],
    sections: list[ReportSection],
    action_recommendations: list[str],
    limitations: list[str],
    chart_intents: list[ChartIntent],
) -> tuple[AnalysisReport, int, int]:
    """Strip fabricated citation IDs, attach verbatim evidence map, and check numeric claims."""
    stripped = 0
    numeric_warns = 0
    warnings: list[str] = []

    def _clean_text(txt: str) -> tuple[str, list[str]]:
        nonlocal stripped
        found_valid: list[str] = []

        def _repl(match: re.Match[str]) -> str:
            nonlocal stripped
            cid = match.group(1)
            if cid in evidence_items:
                found_valid.append(cid)
                return f"[{cid}]"
            stripped += 1
            warnings.append(f"Stripped fabricated inline citation [{cid}]")
            return ""

        return _INLINE_ID_RE.sub(_repl, txt).strip(), found_valid

    clean_summary, _ = _clean_text(executive_summary)
    clean_takeaways = [_clean_text(t)[0] for t in key_takeaways]
    clean_recs = [_clean_text(r)[0] for r in action_recommendations]
    clean_lims = [_clean_text(lim)[0] for lim in limitations]
    all_pool = [n for ev in evidence_items.values() for n in _collect_evidence_numbers(ev)]

    grounded_sections: list[ReportSection] = []
    for sec in sections:
        claim_clean, inline_claim_ids = _clean_text(sec.claim)
        pts_clean: list[str] = []
        inline_pt_ids: list[str] = []
        for pt in sec.supporting_points:
            cleaned_pt, pids = _clean_text(pt)
            pts_clean.append(cleaned_pt)
            inline_pt_ids.extend(pids)

        merged_ids: list[str] = []
        for candidate in [*sec.citation_ids, *inline_claim_ids, *inline_pt_ids]:
            cid = candidate.strip("[] ")
            if cid in evidence_items:
                if cid not in merged_ids:
                    merged_ids.append(cid)
            elif cid:
                stripped += 1
                warnings.append(f"Stripped unverified section citation '{cid}'")

        cited_nums = [
            n for cid in merged_ids for n in _collect_evidence_numbers(evidence_items[cid])
        ] or all_pool
        if cited_nums:
            for match in _NUMBER_RE.finditer(_normalize_thousands(claim_clean)):
                val = float(match.group(1))
                if 2018 <= val <= 2035:
                    continue
                if not _matches_any(val, cited_nums):
                    numeric_warns += 1
                    warnings.append(
                        f"Numeric value '{match.group(1)}' in section '{sec.heading}' "
                        "could not be matched to cited evidence tables"
                    )

        grounded_sections.append(
            ReportSection(
                heading=sec.heading,
                claim=claim_clean,
                supporting_points=pts_clean,
                citation_ids=merged_ids,
            )
        )

    valid_intents = [ci for ci in chart_intents if ci.source_evidence_id in evidence_items]
    report = AnalysisReport(
        resolved_mode=resolved_mode,
        headline=headline,
        executive_summary=clean_summary,
        key_takeaways=clean_takeaways,
        sections=grounded_sections,
        action_recommendations=clean_recs,
        limitations=clean_lims,
        chart_intents=valid_intents,
        evidence_map=dict(evidence_items),
        verification_warnings=warnings,
    )
    return report, stripped, numeric_warns
