# Data extraction order (mandatory)

When you need records, catalog rows, orders, CRM, or any structured business data:

1. Call `extract_data` first.
2. That tool runs stages from `config/extract_pipeline.yaml` in order:
   - **db_readonly** — allowlisted named read-only queries (DB-backed Core reads or SELECT-only templates)
   - **api_fetch** — direct allowlisted HTTP API
   - **mcp** — last fallback only
3. Do **not** call `mcp_call_tool` before `extract_data` fails or returns `extract_pipeline_exhausted`.
4. Never invent SQL. Only named queries / allowlisted paths from YAML.
