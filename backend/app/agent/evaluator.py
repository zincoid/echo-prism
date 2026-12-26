"""Pure deterministic quality evaluator shared by online tasks and offline golden benchmarks."""

from app.domain.analysis import AnalysisReport, QualityScorecard, TaskTelemetry


def evaluate_report(report: AnalysisReport, telemetry: TaskTelemetry) -> QualityScorecard:
    """Compute objective grounding, numeric consistency, and evidence diversity metrics."""
    notes: list[str] = []

    cited_ids: list[str] = [
        cid for sec in report.sections for cid in sec.citation_ids if cid in report.evidence_map
    ]
    total_valid = len(cited_ids)
    total_attempted = total_valid + telemetry.stripped_citations
    if total_attempted == 0:
        citation_precision = 0.0
        notes.append("No citations found in report sections")
    else:
        citation_precision = round(total_valid / total_attempted, 4)

    numeric_consistency = round(max(0.0, 1.0 - 0.2 * telemetry.numeric_warnings), 4)
    if telemetry.numeric_warnings > 0:
        notes.append(f"{telemetry.numeric_warnings} numeric claim(s) triggered verification alert")

    distinct_kinds = {
        report.evidence_map[cid].kind for cid in set(cited_ids) if cid in report.evidence_map
    }
    evidence_diversity = round(min(1.0, len(distinct_kinds) / 3.0), 4)
    if len(distinct_kinds) < 2:
        notes.append("Low evidence modality diversity (combine SQL stats with user quotes)")

    if not report.sections:
        section_grounding_rate = 0.0
    else:
        grounded_secs = sum(
            1
            for sec in report.sections
            if any(cid in report.evidence_map for cid in sec.citation_ids)
        )
        section_grounding_rate = round(grounded_secs / len(report.sections), 4)

    overall = round(
        0.35 * citation_precision
        + 0.30 * numeric_consistency
        + 0.20 * section_grounding_rate
        + 0.15 * evidence_diversity,
        4,
    )
    if not notes:
        notes.append("All sections grounded with verified multi-modal citations")

    return QualityScorecard(
        citation_precision=citation_precision,
        numeric_consistency=numeric_consistency,
        evidence_diversity=evidence_diversity,
        section_grounding_rate=section_grounding_rate,
        overall_score=overall,
        notes=notes,
    )
