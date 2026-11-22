#!/usr/bin/env python3
"""
Accuracy + latency harness for BMS agents (local steps always; optional --live LLM).

Reports per-case step latencies, per-component averages, language accuracy, and E2E totals.

Usage (from agent/):
  python tests/harness/run_bench.py
  python tests/harness/run_bench.py --live
  python tests/harness/run_bench.py --json out/bench.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]  # agent/
sys.path.insert(0, str(ROOT))

from lang.detect import detect_language  # noqa: E402
from templates.loader import load_profile, list_profiles  # noqa: E402
from tests.harness.metrics import CaseReport, StepMetric, summarize, timed  # noqa: E402


def load_cases() -> list[dict]:
    path = ROOT / "tests" / "fixtures" / "user_inputs.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("cases", []))


def route_hint(text: str) -> str:
    """Weighted lexicon from prompts/routing-keywords.md; policy in config/routing.yaml."""
    from runtime.route_hint import route_hint_label

    return route_hint_label(text)


def run_catalog_step(query: str) -> dict:
    from bridge.config_loader import load_bridge_config
    from bridge.tools.commerce import check_availability

    cfg = load_bridge_config(ROOT)
    return check_availability({"config": cfg}, query=query)


def run_template_step() -> dict:
    base = load_profile("ecommerce")
    custom = load_profile("ecommerce", overlay="example_custom")
    return {
        "profiles": list_profiles(),
        "base_style": base.get("response_style"),
        "overlay_id": custom.get("profile_id"),
        "overlay_packs": custom.get("enabled_packs"),
    }


def run_fast_path_step(text: str) -> dict:
    from runtime.path_router import choose_path

    d = choose_path(text)
    deep_id_env = __import__("os").getenv("MODEL_STANDARD", "gpt-6-astra")
    return {
        "path": d.path,
        "model_ref": d.model_ref,
        "model_id": d.model_id,
        "reason": d.reason,
        "fast_differs_from_deep": d.model_id != deep_id_env,
    }


def run_tools_inventory_step() -> dict:
    from tools.ext_loader import list_ext_tools
    from tools.registry import tool_registry

    ext = list_ext_tools()
    return {
        "ext_count": len(ext),
        "registry_count": len(tool_registry.list_tools()),
        "sample": [t["name"] for t in ext[:8]],
    }


async def run_live_agent(text: str, agent_type: str | None = None) -> dict:
    from agents.orchestrator import orchestrator

    return await orchestrator.dispatch(
        user_input=text,
        agent_type=agent_type,
        context={"tenant_id": "bench_tenant", "business_name": "Bench Mart"},
    )


def run_case(case: dict, live: bool) -> CaseReport:
    report = CaseReport(case_id=case["id"])
    text = case["text"]

    # 1) Language detection
    with timed("lang_detect") as box:
        det = detect_language(text)
        box["detail"] = det.to_dict()
    report.add(
        StepMetric("lang_detect", box["latency_ms"], box["ok"], box["detail"])
    )
    report.accuracy_flags["lang"] = det.lang == case.get("expect_lang")

    # 2) Route hint (config)
    with timed("route_hint") as box:
        hinted = route_hint(text)
        box["detail"] = {"hint": hinted}
    report.add(StepMetric("route_hint", box["latency_ms"], True, box["detail"]))
    expect_route = case.get("expect_route_hint")
    if expect_route:
        report.accuracy_flags["route_hint"] = hinted == expect_route

    # 3) Catalog / tool processing (local YAML API-shaped data)
    with timed("tool_catalog") as box:
        cat = run_catalog_step(text)
        box["detail"] = {
            "available": cat.get("summary", {}).get("available_count"),
            "unavailable": cat.get("summary", {}).get("unavailable_count"),
        }
    report.add(StepMetric("tool_catalog", box["latency_ms"], box["ok"], box["detail"]))

    # 4) Customization template merge
    with timed("template_merge") as box:
        box["detail"] = run_template_step()
    report.add(StepMetric("template_merge", box["latency_ms"], box["ok"], box["detail"]))

    # 5) Fast vs deep path (dedicated free model on fast)
    with timed("fast_path_router") as box:
        box["detail"] = run_fast_path_step(text)
    report.add(StepMetric("fast_path_router", box["latency_ms"], box["ok"], box["detail"]))
    if box["detail"].get("path") == "fast":
        report.accuracy_flags["fast_model_isolated"] = bool(box["detail"].get("fast_differs_from_deep"))

    # 6) Tools inventory smoke
    with timed("tools_inventory") as box:
        box["detail"] = run_tools_inventory_step()
    report.add(StepMetric("tools_inventory", box["latency_ms"], box["ok"], box["detail"]))

    # 7) Optional live agent / model path
    if live:
        with timed("agent_live_e2e") as box:
            try:
                result = asyncio.get_event_loop().run_until_complete(run_live_agent(text))
            except RuntimeError:
                result = asyncio.run(run_live_agent(text))
            box["detail"] = {
                "routed_agent": result.get("routed_agent"),
                "model_used": result.get("model_used"),
                "agent_latency_ms": result.get("total_latency_ms"),
                "steps": result.get("steps"),
            }
        report.add(
            StepMetric("agent_live_e2e", box["latency_ms"], box["ok"], box["detail"])
        )
        # model call breakdown if agent returned steps
        for i, step in enumerate(result.get("steps") or []):
            ms = float(step.get("latency_ms") or step.get("duration_ms") or 0)
            report.add(
                StepMetric(
                    f"model_or_tool_step_{i}",
                    ms,
                    True,
                    {"raw": step},
                )
            )

    report.finalize()
    return report


def print_report(reports: list[CaseReport], summary: dict) -> None:
    print("\n=== BMS Agent Bench ===\n")
    for r in reports:
        lang_ok = r.accuracy_flags.get("lang")
        print(
            f"[{r.case_id}] e2e={r.total_latency_ms}ms  "
            f"lang_ok={lang_ok}  steps="
            + ", ".join(f"{s.name}:{s.latency_ms}ms" for s in r.steps)
        )
    print("\n--- Summary ---")
    print(json.dumps(summary, indent=2))
    print(
        "\nLanguage detection design: agent/lang/DESIGN.md"
        "\nTemplates: agent/templates/profiles + overlays"
        "\nFixtures: agent/tests/fixtures/user_inputs.yaml (from docs samples)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="BMS agent accuracy/latency harness")
    parser.add_argument("--live", action="store_true", help="Call live orchestrator/LLM")
    parser.add_argument("--json", type=str, default="", help="Write full JSON report path")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of cases")
    args = parser.parse_args()

    cases = load_cases()
    if args.limit:
        cases = cases[: args.limit]

    t0 = time.perf_counter()
    reports = [run_case(c, live=args.live) for c in cases]
    wall = round((time.perf_counter() - t0) * 1000, 3)
    summary = summarize(reports)
    summary["harness_wall_ms"] = wall
    summary["mode"] = "live" if args.live else "local"

    print_report(reports, summary)

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "summary": summary,
            "cases": [r.to_dict() for r in reports],
        }
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nWrote {out}")

    # Non-zero if language accuracy below 0.7 in local mode
    lang_acc = summary.get("accuracy", {}).get("language_detection")
    if lang_acc is not None and lang_acc < 0.7:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
