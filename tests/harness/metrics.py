from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from typing import Any, Iterator


@dataclass
class StepMetric:
    name: str
    latency_ms: float
    ok: bool = True
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class CaseReport:
    case_id: str
    steps: list[StepMetric] = field(default_factory=list)
    total_latency_ms: float = 0.0
    accuracy_flags: dict[str, bool] = field(default_factory=dict)

    def add(self, step: StepMetric) -> None:
        self.steps.append(step)

    def finalize(self) -> None:
        self.total_latency_ms = round(sum(s.latency_ms for s in self.steps), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "total_latency_ms": self.total_latency_ms,
            "accuracy": self.accuracy_flags,
            "steps": [asdict(s) for s in self.steps],
        }


@contextmanager
def timed(name: str) -> Iterator[dict[str, Any]]:
    box: dict[str, Any] = {"name": name, "ok": True, "detail": {}}
    t0 = time.perf_counter()
    try:
        yield box
    except Exception as e:
        box["ok"] = False
        box["detail"]["error"] = str(e)
        raise
    finally:
        box["latency_ms"] = round((time.perf_counter() - t0) * 1000, 3)


def summarize(reports: list[CaseReport]) -> dict[str, Any]:
    if not reports:
        return {"cases": 0}
    totals = [r.total_latency_ms for r in reports]
    step_names: dict[str, list[float]] = {}
    for r in reports:
        for s in r.steps:
            step_names.setdefault(s.name, []).append(s.latency_ms)

    lang_acc = [r.accuracy_flags.get("lang") for r in reports if "lang" in r.accuracy_flags]
    route_acc = [r.accuracy_flags.get("route_hint") for r in reports if "route_hint" in r.accuracy_flags]

    def avg(xs: list[float]) -> float:
        return round(sum(xs) / len(xs), 3) if xs else 0.0

    def rate(flags: list) -> float | None:
        xs = [f for f in flags if f is not None]
        if not xs:
            return None
        return round(sum(1 for f in xs if f) / len(xs), 3)

    return {
        "cases": len(reports),
        "e2e_latency_ms": {
            "avg": avg(totals),
            "min": round(min(totals), 3),
            "max": round(max(totals), 3),
            "sum": round(sum(totals), 3),
        },
        "per_step_avg_ms": {k: avg(v) for k, v in step_names.items()},
        "accuracy": {
            "language_detection": rate(lang_acc),
            "route_hint": rate(route_acc),
        },
    }
