"""Unit tests for the `sqlglot` AST read-only SQL sandbox."""

import pytest

from app.domain.dataset import MetricDefinition
from app.domain.errors import ValidationFailedError
from app.infra.db.sql_sandbox import rewrite_sandboxed_sql

METRICS = [
    MetricDefinition(key="favorite_count", label="Favorites", value_type="int"),
    MetricDefinition(key="conversion_rate", label="Conversion Rate", value_type="float"),
]


def test_rewrites_select_with_tenant_ctes_and_typed_ext_metrics() -> None:
    raw = (
        "SELECT item_key, view_count, favorite_count, conversion_rate "
        "FROM v_items ORDER BY favorite_count DESC"
    )
    rewritten = rewrite_sandboxed_sql(raw, METRICS, max_limit=50)

    assert "WHERE dataset_id = :dataset_id" in rewritten
    assert "favorite_count" in rewritten and "BIGINT" in rewritten.upper()
    assert "conversion_rate" in rewritten and "DOUBLE PRECISION" in rewritten.upper()
    assert "LIMIT 50" in rewritten


def test_preserves_user_cte_while_prepending_sandbox_views() -> None:
    raw = (
        "WITH neg AS (SELECT item_key, COUNT(*) AS cnt FROM v_feedbacks "
        "WHERE sentiment = 'negative' GROUP BY item_key) "
        "SELECT i.headline, n.cnt FROM v_items i JOIN neg n ON i.item_key = n.item_key"
    )
    rewritten = rewrite_sandboxed_sql(raw, METRICS)
    assert "WITH v_items AS" in rewritten
    assert "neg AS" in rewritten
    assert "LIMIT 100" in rewritten


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DELETE FROM v_feedbacks",
        "DROP TABLE users",
        "SELECT * FROM users",
        "SELECT * FROM pg_catalog.pg_tables",
        "SELECT * FROM v_items; SELECT * FROM users",
        "WITH v_items AS (SELECT * FROM content_items) SELECT * FROM v_items",
        "SELECT pg_sleep(10) FROM v_items",
        "SELECT current_setting('server_version') FROM v_items",
        "SELECT * FROM generate_series(1, 5000)",
        "WITH RECURSIVE r AS (SELECT 1 UNION ALL SELECT 1 FROM r) SELECT * FROM r",
    ],
)
def test_blocks_sql_injection_unauthorized_tables_and_dangerous_functions(
    malicious_sql: str,
) -> None:
    with pytest.raises(ValidationFailedError):
        rewrite_sandboxed_sql(malicious_sql, METRICS)


def test_quotes_reserved_keyword_ext_metric_aliases_safely() -> None:
    reserved_metrics = [MetricDefinition(key="order", label="Order Rank", value_type="int")]
    rewritten = rewrite_sandboxed_sql('SELECT item_key, "order" FROM v_items', reserved_metrics)
    assert 'AS "order"' in rewritten
