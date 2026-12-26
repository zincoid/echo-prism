"""PostgreSQL `pgvector` HNSW + `pg_trgm` GIN Reciprocal Rank Fusion (RRF) query builder."""

from typing import Any

from app.domain.ports import FeedbackSearchQuery


def _escape_like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def build_hybrid_search_query(
    dataset_id: int, params: FeedbackSearchQuery
) -> tuple[str, dict[str, Any]]:
    """Build parameterized SQL and bind dict for HNSW + pg_trgm RRF feedback retrieval."""
    filters = ["dataset_id = :dataset_id", "like_count >= :min_likes"]
    bind: dict[str, Any] = {
        "dataset_id": dataset_id,
        "min_likes": params.min_likes,
        "lim": params.limit,
        "pool_lim": max(40, params.limit * 4),
    }
    for col, val in (
        ("item_key", params.item_key),
        ("sentiment", params.sentiment),
        ("intent", params.intent),
        ("cluster_id", params.cluster_id),
    ):
        if val is not None and val != "":
            filters.append(f"{col} = :{col}")
            bind[col] = val

    where_sql = " AND ".join(filters)
    qtext = params.query_text.strip()
    has_vec = bool(params.query_embedding)

    if has_vec and qtext:
        bind["qvec"] = "[" + ",".join(f"{v:.6f}" for v in params.query_embedding or []) + "]"
        bind["qtext"] = qtext
        bind["qlike"] = _escape_like(qtext)
        sql = f"""
        WITH vec_top AS (
            SELECT id, ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:qvec AS vector)) AS r_vec
            FROM feedback_items
            WHERE {where_sql} AND embedding IS NOT NULL
            ORDER BY embedding <=> CAST(:qvec AS vector) LIMIT :pool_lim
        ),
        txt_top AS (
            SELECT id, ROW_NUMBER() OVER (
                ORDER BY (CASE WHEN clean_text ILIKE :qlike ESCAPE '\\' THEN 0.5 ELSE 0.0 END
                          + similarity(clean_text, :qtext)) DESC, like_count DESC
            ) AS r_txt
            FROM feedback_items
            WHERE {where_sql}
              AND (clean_text ILIKE :qlike ESCAPE '\\' OR similarity(clean_text, :qtext) > 0.08)
            LIMIT :pool_lim
        ),
        fused AS (
            SELECT COALESCE(v.id, t.id) AS id,
                   COALESCE(1.0 / (60 + v.r_vec), 0.0)
                   + COALESCE(1.0 / (60 + t.r_txt), 0.0) AS rrf
            FROM vec_top v FULL OUTER JOIN txt_top t ON v.id = t.id
        )
        SELECT b.* FROM fused f JOIN feedback_items b ON b.id = f.id
        ORDER BY f.rrf DESC, b.like_count DESC LIMIT :lim
        """
        return sql, bind

    if qtext:
        bind["qtext"] = qtext
        bind["qlike"] = _escape_like(qtext)
        sql = f"""
        SELECT * FROM feedback_items
        WHERE {where_sql}
          AND (clean_text ILIKE :qlike ESCAPE '\\' OR similarity(clean_text, :qtext) > 0.08)
        ORDER BY (CASE WHEN clean_text ILIKE :qlike ESCAPE '\\' THEN 0.5 ELSE 0.0 END
                  + similarity(clean_text, :qtext)) DESC, like_count DESC
        LIMIT :lim
        """
        return sql, bind

    sql = f"""
    SELECT * FROM feedback_items WHERE {where_sql}
    ORDER BY like_count DESC, duplicate_weight DESC LIMIT :lim
    """
    return sql, bind
