"""Deterministic ECharts 5 option builder populated exclusively from verified evidence rows."""

from typing import Any

from app.agent.catalog import EvidenceCatalog
from app.domain.analysis import ChartIntent, EvidenceKind, RenderedChart

_PALETTE = ["#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#06b6d4"]


def _num(val: Any) -> float:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    try:
        return float(str(val))
    except (TypeError, ValueError):
        return 0.0


def _is_numeric_col(col: str, rows: list[dict[str, Any]]) -> bool:
    for row in rows:
        val = row.get(col)
        if val is None:
            continue
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    return False


def _build_single_option(intent: ChartIntent, rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not rows:
        return None
    available_cols = list(rows[0].keys())
    x_col = intent.x_field if intent.x_field in available_cols else available_cols[0]
    y_cols = [c for c in intent.y_fields if c in available_cols and _is_numeric_col(c, rows)]
    if not y_cols:
        numeric_cols = [c for c in available_cols if c != x_col and _is_numeric_col(c, rows)]
        if not numeric_cols:
            return None
        y_cols = numeric_cols[:2]

    labels = [str(r.get(x_col, "")) for r in rows[:20]]
    if intent.chart_type == "pie":
        val_col = y_cols[0]
        return {
            "color": _PALETTE,
            "tooltip": {"trigger": "item"},
            "legend": {"bottom": 0},
            "series": [
                {
                    "name": val_col,
                    "type": "pie",
                    "radius": ["40%", "70%"],
                    "data": [
                        {"name": str(r.get(x_col, "")), "value": _num(r.get(val_col))}
                        for r in rows[:12]
                    ],
                }
            ],
        }

    is_horiz = intent.chart_type == "horizontal_bar"
    series_type = "line" if intent.chart_type == "line" else "bar"
    series = [
        {
            "name": col,
            "type": series_type,
            "smooth": series_type == "line",
            "data": [_num(r.get(col)) for r in rows[:20]],
        }
        for col in y_cols
    ]
    cat_axis = {"type": "category", "data": labels}
    val_axis = {"type": "value"}
    return {
        "color": _PALETTE,
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 4},
        "grid": {"left": "4%", "right": "4%", "bottom": "8%", "containLabel": True},
        "xAxis": val_axis if is_horiz else cat_axis,
        "yAxis": cat_axis if is_horiz else val_axis,
        "series": series,
    }


def build_echarts_from_intents(
    intents: list[ChartIntent],
    catalog: EvidenceCatalog,
) -> tuple[list[RenderedChart], list[str]]:
    """Build verified ECharts configs from ChartIntents, adding a baseline fallback if empty."""
    charts: list[RenderedChart] = []
    warnings: list[str] = []

    for idx, intent in enumerate(intents[:4], start=1):
        ev = catalog.get(intent.source_evidence_id)
        if ev is None or ev.kind not in {EvidenceKind.OVERVIEW, EvidenceKind.SQL}:
            src_id = intent.source_evidence_id
            warnings.append(f"Dropped chart '{intent.title}': invalid tabular source '{src_id}'")
            continue
        option = _build_single_option(intent, ev.rows)
        if option is None:
            warnings.append(f"Dropped chart '{intent.title}': no plottable numeric rows")
            continue
        charts.append(
            RenderedChart(
                chart_id=intent.chart_id or f"chart_{idx}",
                title=intent.title,
                chart_type=intent.chart_type,
                source_evidence_id=ev.evidence_id,
                option=option,
            )
        )

    if not charts:
        for ev in catalog.all_items().values():
            if ev.kind in {EvidenceKind.OVERVIEW, EvidenceKind.SQL} and len(ev.rows) >= 2:
                cols = ev.columns or list(ev.rows[0].keys())
                str_cols = [c for c in cols if not _is_numeric_col(c, ev.rows)]
                num_cols = [
                    c for c in cols if _is_numeric_col(c, ev.rows) and not c.endswith("_id")
                ]
                x_pick = str_cols[0] if str_cols else cols[0]
                y_picks = [c for c in num_cols if c != x_pick][:2]
                if y_picks:
                    fallback_intent = ChartIntent(
                        chart_id="chart_baseline",
                        title=ev.title,
                        chart_type="bar",
                        source_evidence_id=ev.evidence_id,
                        x_field=x_pick,
                        y_fields=y_picks,
                    )
                    opt = _build_single_option(fallback_intent, ev.rows)
                    if opt is not None:
                        charts.append(
                            RenderedChart(
                                chart_id="chart_baseline",
                                title=ev.title,
                                chart_type="bar",
                                source_evidence_id=ev.evidence_id,
                                option=opt,
                            )
                        )
                        break

    return charts, warnings
