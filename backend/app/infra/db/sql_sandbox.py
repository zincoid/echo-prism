"""`sqlglot` AST read-only SQL validator and tenant-isolated dynamic CTE rewriter."""

import re

import sqlglot
from sqlglot import exp

from app.domain.dataset import MetricDefinition
from app.domain.errors import ValidationFailedError

ALLOWED_VIEWS = frozenset({"v_items", "v_feedbacks", "v_clusters"})
_METRIC_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
_FORBIDDEN_FUNCTIONS = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "dblink",
        "dblink_exec",
        "lo_import",
        "lo_export",
        "set_config",
        "current_setting",
        "query_to_xml",
        "generate_series",
    }
)
_DISALLOWED_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Transaction,
    exp.Set,
    exp.Into,
    exp.Lock,
)


_BASE_ITEM_COLS = (
    "item_key",
    "headline",
    "author_name",
    "published_at",
    "tags",
    "view_count",
    "like_count",
    "share_count",
    "comment_count",
)


def _build_items_cte_sql(metrics: list[MetricDefinition]) -> str:
    cols = list(_BASE_ITEM_COLS)
    seen = set(_BASE_ITEM_COLS)
    for metric in metrics:
        if not _METRIC_KEY_RE.fullmatch(metric.key) or metric.key in seen:
            continue
        seen.add(metric.key)
        pg_type = "bigint" if metric.value_type == "int" else "double precision"
        cols.append(f"COALESCE((ext_metrics ->> '{metric.key}')::{pg_type}, 0) AS \"{metric.key}\"")
    projection = ", ".join(cols)
    return f"SELECT {projection} FROM content_items WHERE dataset_id = :dataset_id"


def _build_sandbox_ctes(metrics: list[MetricDefinition]) -> list[exp.CTE]:
    cte_Map = {
        "v_items": _build_items_cte_sql(metrics),
        "v_feedbacks": (
            "SELECT feedback_key, item_key, parent_key, author_name, clean_text, "
            "like_count, reply_count, duplicate_weight, published_at, sentiment, "
            "intent, aspect, cluster_id FROM feedback_items WHERE dataset_id = :dataset_id"
        ),
        "v_clusters": (
            "SELECT cluster_id, topic_label, topic_summary, feedback_count, ratio, "
            "total_likes, sentiment_dist FROM feedback_clusters WHERE dataset_id = :dataset_id"
        ),
    }
    ctes: list[exp.CTE] = []
    for alias, select_sql in cte_Map.items():
        parsed_select = sqlglot.parse_one(select_sql, read="postgres")
        ctes.append(
            exp.CTE(
                this=parsed_select,
                alias=exp.TableAlias(this=exp.to_identifier(alias)),
            )
        )
    return ctes


def rewrite_sandboxed_sql(
    raw_sql: str,
    metric_definitions: list[MetricDefinition],
    *,
    max_limit: int = 100,
) -> str:
    """Validate single SELECT AST against virtual views and inject `:dataset_id` CTEs."""
    cleaned = raw_sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValidationFailedError("SQL query must not be empty")
    try:
        statements = [s for s in sqlglot.parse(cleaned, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise ValidationFailedError(f"Invalid PostgreSQL SELECT syntax: {exc}") from exc

    if len(statements) != 1:
        raise ValidationFailedError("Only a single SELECT statement is allowed")
    stmt = statements[0]
    if not isinstance(stmt, (exp.Select, exp.Union)):
        raise ValidationFailedError("Only read-only SELECT queries are permitted")
    for bad in _DISALLOWED_NODES:
        if stmt.find(bad) is not None:
            raise ValidationFailedError(f"Forbidden SQL clause detected: {bad.__name__}")

    user_cte_names: set[str] = set()
    existing_with = stmt.args.get("with_")
    if isinstance(existing_with, exp.With):
        if existing_with.args.get("recursive"):
            raise ValidationFailedError("RECURSIVE CTEs are disabled in the SQL sandbox")
        for cte in existing_with.expressions:
            alias = cte.alias_or_name.lower()
            if alias in ALLOWED_VIEWS:
                raise ValidationFailedError(f"Query CTE cannot shadow sandbox view '{alias}'")
            user_cte_names.add(alias)

    for table in stmt.find_all(exp.Table):
        if table.catalog or table.db:
            raise ValidationFailedError("Explicit schema or catalog qualifiers are forbidden")
        tname = table.name.lower()
        if tname not in ALLOWED_VIEWS and tname not in user_cte_names:
            allowed_str = ", ".join(sorted(ALLOWED_VIEWS))
            raise ValidationFailedError(
                f"Table '{table.name}' is not accessible; query only: {allowed_str}"
            )

    for func in stmt.find_all(exp.Func):
        fname = func.name.lower() if isinstance(func, exp.Anonymous) else func.sql_name().lower()
        if fname.startswith("pg_") or fname in _FORBIDDEN_FUNCTIONS:
            raise ValidationFailedError(f"Function '{fname}' is blocked in the SQL sandbox")

    sandbox_ctes = _build_sandbox_ctes(metric_definitions)
    user_ctes = list(existing_with.expressions) if isinstance(existing_with, exp.With) else []
    stmt.set("with_", exp.With(expressions=[*sandbox_ctes, *user_ctes]))

    limit_node = stmt.args.get("limit")
    if isinstance(limit_node, exp.Limit) and isinstance(limit_node.expression, exp.Literal):
        try:
            requested = int(limit_node.expression.this)
            if requested > max_limit:
                stmt = stmt.limit(max_limit)
        except ValueError:
            stmt = stmt.limit(max_limit)
    else:
        stmt = stmt.limit(max_limit)

    sql_out = stmt.sql(dialect="postgres")
    return sql_out.replace("%(dataset_id)s", ":dataset_id").replace("$dataset_id", ":dataset_id")
