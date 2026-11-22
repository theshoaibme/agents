"""Stage 1 (fast): allowlisted read-only named queries — never arbitrary SQL."""

from __future__ import annotations

import os
import re
from typing import Any

from tools.extract.config import load_extract_pipeline
from tools.ext._http import core_get


_SELECT_ONLY = re.compile(r"^\s*SELECT\b", re.IGNORECASE)
_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|EXECUTE)\b",
    re.IGNORECASE,
)


def _fill(template: str, params: dict[str, Any]) -> str:
    out = template
    for k, v in params.items():
        out = out.replace("{" + str(k) + "}", str(v))
    return out


async def _run_sql_template(sql: str, max_rows: int) -> dict[str, Any]:
    dsn = os.getenv("EXTRACT_DB_DSN", "").strip()
    if not dsn:
        return {"ok": False, "stage": "db_readonly", "error": "EXTRACT_DB_DSN_unset"}
    if not _SELECT_ONLY.match(sql) or _FORBIDDEN.search(sql) or ";" in sql.rstrip().rstrip(";"):
        return {"ok": False, "stage": "db_readonly", "error": "sql_not_allowlisted"}
    # Optional drivers — skip cleanly if missing
    try:
        import asyncpg  # type: ignore

        conn = await asyncpg.connect(dsn)
        try:
            rows = await conn.fetch(sql)
            data = [dict(r) for r in rows[:max_rows]]
            return {"ok": True, "stage": "db_readonly", "engine": "asyncpg", "rows": data}
        finally:
            await conn.close()
    except ImportError:
        pass
    try:
        import psycopg  # type: ignore

        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                cols = [d.name for d in cur.description or []]
                raw = cur.fetchmany(max_rows)
                data = [dict(zip(cols, row)) for row in raw]
                return {"ok": True, "stage": "db_readonly", "engine": "psycopg", "rows": data}
    except Exception as e:
        return {"ok": False, "stage": "db_readonly", "error": str(e)}


async def try_extract(
    resource: str | None = None,
    query_name: str | None = None,
    params: dict | None = None,
    tenant_id: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    cfg = load_extract_pipeline().get("db_readonly") or {}
    queries = cfg.get("queries") or {}
    name = query_name or resource or kwargs.get("name")
    if not name or name not in queries:
        return {
            "ok": False,
            "stage": "db_readonly",
            "error": "unknown_or_missing_query",
            "known": list(queries.keys()),
        }
    spec = queries[name]
    if spec.get("enabled") is False:
        return {"ok": False, "stage": "db_readonly", "error": "query_disabled", "query": name}

    p = dict(params or {})
    p.update({k: kwargs[k] for k in (spec.get("params_from") or []) if k in kwargs})
    kind = (spec.get("kind") or "api").lower()
    max_rows = int(cfg.get("max_rows", 100))

    if kind == "sql_template":
        sql = _fill(str(spec.get("sql") or ""), p)
        return await _run_sql_template(sql, max_rows)

    # kind: api — DB-backed Core read (tenant-scoped HTTP)
    path = _fill(str(spec.get("path") or ""), p)
    q = spec.get("query") or {}
    query_params = {k: _fill(str(v), p) for k, v in q.items()} if isinstance(q, dict) else {}
    headers = {"X-Tenant-ID": tenant_id or kwargs.get("tenant_id") or "default"}
    live = await core_get(path, headers=headers, params=query_params or None)
    if live.get("ok"):
        return {
            "ok": True,
            "stage": "db_readonly",
            "engine": "core_api_db_backed",
            "query": name,
            "data": live.get("data"),
        }
    return {
        "ok": False,
        "stage": "db_readonly",
        "query": name,
        "error": live.get("error") or live.get("status"),
        "offline": live.get("offline"),
    }
