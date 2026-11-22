"""Data extraction pipeline: db_readonly → api_fetch → mcp (fallback)."""

from tools.extract.pipeline import extract_data, run_extract_pipeline

__all__ = ["extract_data", "run_extract_pipeline"]
