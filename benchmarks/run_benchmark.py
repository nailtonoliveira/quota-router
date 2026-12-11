#!/usr/bin/env python3
"""Deterministic token & cost benchmark runner for Quota Router."""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import sys
from typing import Any

PHASES: tuple[str, ...] = ("search", "plan", "edit", "test_triage", "review")
LLM_PHASES: tuple[str, ...] = ("search", "plan", "edit", "review")
TIER_ORDER: tuple[str, ...] = ("lightweight", "standard", "heavy")

DEFAULT_TASKS_PATH = pathlib.Path(__file__).resolve().parent / "tasks.json"
DEFAULT_PRICING_PATH = pathlib.Path(__file__).resolve().parent / "pricing.json"

SECURITY_BLOCKLIST_RE = re.compile(
    r"\b(?:security|securities|audit(?:s|ed|ing|or|ors)?|"
    r"auth(?:enticat(?:e|ed|es|ing|ion)|oriz(?:e|ed|es|ing|ation)|n|z)?|"
    r"crypto(?:graphy|graphic)?|payments?)\b",
    re.IGNORECASE,
)


def load_json(path: pathlib.Path) -> dict[str, Any]:
    """Load and return a JSON object from disk."""
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def is_security_sensitive_task(task: dict[str, Any]) -> bool:
    """Return True if a task is flagged security-sensitive or hits the blocklist."""
    if bool(task.get("security_sensitive", False)):
        return True
    text = f"{task.get('title', '')} {task.get('category', '')}".strip()
    return bool(text and SECURITY_BLOCKLIST_RE.search(text))


def route_task_phases(task: dict[str, Any]) -> dict[str, str]:
    """Determine Quota Router tier per phase for a given task."""
    if is_security_sensitive_task(task):
        return {
            "search": "heavy",
            "plan": "heavy",
            "edit": "heavy",
            "test_triage": "deterministic",
            "review": "heavy",
        }

    files_touched = int(task.get("files_touched", 0))
    escalated = bool(task.get("escalated", False))
    heavy_plan = files_touched > 6

    return {
        "search": "lightweight",
        "plan": "heavy" if heavy_plan else "standard",
        "edit": "standard",
        "test_triage": "deterministic",
        "review": "heavy" if escalated else "lightweight",
    }


def compute_phase_cost_usd(
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    tier_pricing: dict[str, Any],
) -> float:
    """Compute USD cost for a single phase from exact token counts and tier pricing."""
    return (
        input_tokens * float(tier_pricing["input_per_1m_usd"])
        + cached_input_tokens * float(tier_pricing["cached_input_per_1m_usd"])
        + output_tokens * float(tier_pricing["output_per_1m_usd"])
    ) / 1_000_000.0


def _pct_savings(baseline: float, optimized: float) -> float:
    if baseline <= 0:
        return 0.0
    return ((baseline - optimized) / baseline) * 100.0


def _task_triggers(task: dict[str, Any]) -> list[str]:
    triggers: list[str] = []
    if is_security_sensitive_task(task):
        triggers.append("security")
    if int(task.get("files_touched", 0)) > 6:
        triggers.append("files>6")
    if bool(task.get("escalated", False)):
        triggers.append("escalated")
    return triggers


def evaluate_task(task: dict[str, Any], pricing: dict[str, Any]) -> dict[str, Any]:
    """Compute Baseline vs Quota Router metrics for a single benchmark task."""
    tiers_pricing = pricing["tiers"]
    heavy_pricing = tiers_pricing["heavy"]
    routing = route_task_phases(task)
    phases = task["phases"]

    baseline_input = 0
    baseline_output = 0
    baseline_cost = 0.0

    qr_input = 0
    qr_cached_input = 0
    qr_output = 0
    qr_cost = 0.0

    phase_breakdown: dict[str, dict[str, Any]] = {}
    active_tiers_set: set[str] = set()

    for phase_name in PHASES:
        counts = phases[phase_name]
        p_in = int(counts["input"])
        p_cached = int(counts["cached_input"])
        p_out = int(counts["output"])

        # Baseline runs all phases on Heavy without prompt-cache preservation.
        b_in = p_in + p_cached
        b_out = p_out
        b_cost = compute_phase_cost_usd(b_in, 0, b_out, heavy_pricing)

        baseline_input += b_in
        baseline_output += b_out
        baseline_cost += b_cost

        # Quota Router runs test_triage deterministically with zero LLM tokens.
        qr_tier = routing[phase_name]
        if qr_tier == "deterministic":
            q_in = 0
            q_cached = 0
            q_out = 0
            q_cost = 0.0
        else:
            q_in = p_in
            q_cached = p_cached
            q_out = p_out
            q_cost = compute_phase_cost_usd(q_in, q_cached, q_out, tiers_pricing[qr_tier])
            if (q_in + q_cached + q_out) > 0:
                active_tiers_set.add(qr_tier)

        qr_input += q_in
        qr_cached_input += q_cached
        qr_output += q_out
        qr_cost += q_cost

        phase_breakdown[phase_name] = {
            "baseline_tier": "heavy",
            "baseline_tokens": b_in + b_out,
            "baseline_cost_usd": round(b_cost, 6),
            "quota_router_tier": qr_tier,
            "quota_router_tokens": q_in + q_cached + q_out,
            "quota_router_cost_usd": round(q_cost, 6),
        }

    baseline_total_tokens = baseline_input + baseline_output
    qr_total_tokens = qr_input + qr_cached_input + qr_output
    active_tiers = [tier for tier in TIER_ORDER if tier in active_tiers_set]

    return {
        "id": task["id"],
        "title": task["title"],
        "category": task["category"],
        "security_sensitive": is_security_sensitive_task(task),
        "files_touched": int(task["files_touched"]),
        "escalated": bool(task["escalated"]),
        "triggers": _task_triggers(task),
        "routing": routing,
        "active_tiers": active_tiers,
        "baseline": {
            "input_tokens": baseline_input,
            "cached_input_tokens": 0,
            "output_tokens": baseline_output,
            "total_tokens": baseline_total_tokens,
            "cost_usd": round(baseline_cost, 6),
        },
        "quota_router": {
            "input_tokens": qr_input,
            "cached_input_tokens": qr_cached_input,
            "output_tokens": qr_output,
            "total_tokens": qr_total_tokens,
            "cost_usd": round(qr_cost, 6),
        },
        "token_savings": baseline_total_tokens - qr_total_tokens,
        "token_savings_pct": round(_pct_savings(baseline_total_tokens, qr_total_tokens), 1),
        "cost_savings_usd": round(baseline_cost - qr_cost, 6),
        "cost_savings_pct": round(_pct_savings(baseline_cost, qr_cost), 1),
        "phases": phase_breakdown,
    }


def run_benchmark(
    tasks_data: dict[str, Any],
    pricing_data: dict[str, Any],
) -> dict[str, Any]:
    """Run the full deterministic benchmark across all tasks."""
    tasks = tasks_data["tasks"]
    results = [evaluate_task(task, pricing_data) for task in tasks]

    baseline_tokens = sum(r["baseline"]["total_tokens"] for r in results)
    baseline_cost = sum(r["baseline"]["cost_usd"] for r in results)
    qr_tokens = sum(r["quota_router"]["total_tokens"] for r in results)
    qr_cost = sum(r["quota_router"]["cost_usd"] for r in results)

    security_count = sum(1 for r in results if r["security_sensitive"])
    escalated_count = sum(1 for r in results if r["escalated"])
    multifile_count = sum(1 for r in results if r["files_touched"] > 6)

    return {
        "benchmark_version": tasks_data.get("schema_version", "0.1.0"),
        "telemetry_mode": tasks_data.get("telemetry_mode", "deterministic_modeled_simulation"),
        "source_run": tasks_data.get("source_run"),
        "commit_sha": tasks_data.get("commit_sha"),
        "pricing_source_date": pricing_data["source_date"],
        "pricing_disclaimer": pricing_data["disclaimer"],
        "pricing_tiers": pricing_data["tiers"],
        "task_count": len(results),
        "security_sensitive_count": security_count,
        "escalated_count": escalated_count,
        "multifile_count": multifile_count,
        "summary": {
            "baseline_total_tokens": baseline_tokens,
            "baseline_total_cost_usd": round(baseline_cost, 6),
            "quota_router_total_tokens": qr_tokens,
            "quota_router_total_cost_usd": round(qr_cost, 6),
            "token_savings": baseline_tokens - qr_tokens,
            "token_savings_pct": round(_pct_savings(baseline_tokens, qr_tokens), 1),
            "cost_savings_usd": round(baseline_cost - qr_cost, 6),
            "cost_savings_pct": round(_pct_savings(baseline_cost, qr_cost), 1),
        },
        "tasks": results,
    }


def _chart_y_max(results: list[dict[str, Any]]) -> float:
    max_cost = max(
        (max(r["baseline"]["cost_usd"], r["quota_router"]["cost_usd"]) for r in results),
        default=0.1,
    )
    step = 0.05
    return round(math.ceil((max_cost * 1.1) / step) * step, 2)


def render_markdown(report: dict[str, Any]) -> str:
    """Render the deterministic benchmark report as GitHub-flavored Markdown."""
    summary = report["summary"]
    tiers = report["pricing_tiers"]
    tasks = report["tasks"]

    task_ids_json = ", ".join(f'"{t["id"]}"' for t in tasks)
    baseline_series = ", ".join(f'{t["baseline"]["cost_usd"]:.4f}' for t in tasks)
    qr_series = ", ".join(f'{t["quota_router"]["cost_usd"]:.4f}' for t in tasks)
    y_max = _chart_y_max(tasks)

    telemetry_mode = report.get("telemetry_mode", "deterministic_modeled_simulation")
    is_live = telemetry_mode == "live_measured"
    mode_label = (
        "Live Measured Telemetry"
        if is_live
        else "Deterministic Modeled Simulation (NOT Live API Telemetry)"
    )
    provenance_parts = [f"**Telemetry Mode:** `{telemetry_mode}`"]
    if report.get("source_run"):
        provenance_parts.append(f"**Source Run:** `{report['source_run']}`")
    if report.get("commit_sha"):
        provenance_parts.append(f"**Commit SHA:** `{report['commit_sha']}`")
    provenance_parts.extend(
        [
            f"**Tasks Evaluated:** {report['task_count']}",
            f"**Pricing Reference Date:** {report['pricing_source_date']}",
            "**Currency:** USD",
        ]
    )
    banner_body = (
        "> **Transparency & Limitations — Live Measured Telemetry:** "
        "Token counts in this report come from measured API telemetry recorded in `benchmarks/tasks.json` and dated reference pricing (`benchmarks/pricing.json`). "
        if is_live
        else "> **Transparency & Limitations — Deterministic Modeled Simulation (NOT Live API Telemetry):** "
        "The v0.1 numbers in this report come from a **deterministic modeled simulation** over versioned task token profiles (`benchmarks/tasks.json`) and dated reference pricing (`benchmarks/pricing.json`), **not** live API telemetry. "
    )

    lines: list[str] = [
        f"# Quota Router Benchmark Report (v{report['benchmark_version']}) — {mode_label}",
        "",
        " · ".join(provenance_parts),
        "",
        "> [!IMPORTANT]",
        banner_body
        + "Real-world savings depend on codebase size, prompt-cache hit rates, retry frequency, and provider rate changes. "
        + report["pricing_disclaimer"],
        "",
        "## Summary",
        "",
        "| Metric | Baseline (All-Heavy) | Quota Router | Savings |",
        "| :--- | ---: | ---: | ---: |",
        f"| **Total Tokens (N={report['task_count']})** | {summary['baseline_total_tokens']:,} | {summary['quota_router_total_tokens']:,} | {summary['token_savings']:,} ({summary['token_savings_pct']:.1f}%) |",
        f"| **Estimated Cost (USD)** | ${summary['baseline_total_cost_usd']:.4f} | ${summary['quota_router_total_cost_usd']:.4f} | ${summary['cost_savings_usd']:.4f} ({summary['cost_savings_pct']:.1f}%) |",
        "",
        f"- **Security-sensitive tasks ({report['security_sensitive_count']}/{report['task_count']}):** 100% of active LLM phases retained on Heavy tier (never downgraded).",
        f"- **Multi-file architecture tasks >6 files ({report['multifile_count']}/{report['task_count']}):** Planning (`plan`) escalated to Heavy tier while editing (`edit`) stayed on Standard tier (`Pro Plan + Flash Edit`).",
        f"- **Retry/failure escalations ({report['escalated_count']}/{report['task_count']}):** Phase 5 escalated to Heavy tier.",
        "",
        "## Methodology",
        "",
        "### 1. Reference Tier Pricing",
        "",
        f"Reference rates per 1M tokens as of **{report['pricing_source_date']}**:",
        "",
        "| Tier | Reference Model | Input ($/1M) | Cached Input ($/1M) | Output ($/1M) |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ]

    for tier_key in TIER_ORDER:
        tier = tiers[tier_key]
        lines.append(
            f"| **{tier_key.capitalize()}** | `{tier['reference_model']}` | "
            f"${tier['input_per_1m_usd']:.4f} | "
            f"${tier['cached_input_per_1m_usd']:.4f} | "
            f"${tier['output_per_1m_usd']:.4f} |"
        )

    lines.extend(
        [
            "",
            "### 2. Routing & Accounting Rules",
            "",
            "- **Baseline (Single-Tier Heavy):** Executes all five phases (`search`, `plan`, `edit`, `test_triage`, `review`) on the **Heavy** tier. Includes LLM test-loop overhead (`test_triage`) and bills `input + cached_input` at the uncached input rate (no cross-phase prompt-cache preservation).",
            "- **Quota Router (3-Tier + Deterministic Verification):**",
            "  - **Phase 1 (`search`) & Phase 5 (`review`):** Routed to **Lightweight** tier.",
            "  - **Phase 2 (`plan`) & Phase 3 (`edit`):** Routed to **Standard** tier with prompt-cache preservation (`cached_input` billed at cached rate).",
            "  - **Phase 4 (`test_triage`):** Executed deterministically in the shell with **0 LLM tokens**.",
            "  - **Escalation & Security Blocklist:**",
            "    - `security_sensitive=True` (or matching `auth`/`crypto`/`payment`/`security`/`audit`): **all LLM phases stay on Heavy tier** (never downgraded).",
            "    - `files_touched > 6`: `plan` escalates to **Heavy** tier while `edit` remains on **Standard** tier (matching `core/skills/goat-router/SKILL.md`: Pro Plan + Flash Edit).",
            "    - `escalated=True`: `review` (failure fix & review) escalates to **Heavy** tier.",
            "",
            "### 3. Reproducibility",
            "",
            "Run a single command from the repository root (zero external dependencies, Python 3.10+ stdlib only):",
            "",
            "```bash",
            "python3 benchmarks/run_benchmark.py --write-report docs/benchmarks/BENCHMARK-v0.1.md",
            "```",
            "",
            "### 4. Substituting Live Measured Telemetry",
            "",
            "The committed `v0.1.0` dataset (`benchmarks/tasks.json`) stores deterministic modeled task profiles (`\"telemetry_mode\": \"deterministic_modeled_simulation\"`, `\"source_run\": null`, `\"commit_sha\": null`), **not** live API telemetry. To record a manual live benchmark run:",
            "",
            "1. Set top-level `\"telemetry_mode\": \"live_measured\"` in `benchmarks/tasks.json`.",
            "2. Populate `\"source_run\"` (workflow/CI run ID or URL) and `\"commit_sha\"` (tested git commit SHA) at the top level and/or on each measured task entry.",
            "3. Replace each task's `phases.<phase>.{input,cached_input,output}` counts with measured API usage tokens, then regenerate this report with `python3 benchmarks/run_benchmark.py --write-report docs/benchmarks/BENCHMARK-v0.1.md`.",
            "",
            "## Per-Task Comparison",
            "",
            "| ID | Task | Category | Triggers | Active Tiers | Baseline Tokens | QR Tokens | Baseline Cost | QR Cost | Cost Savings |",
            "| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )

    for t in tasks:
        triggers_str = ", ".join(t["triggers"]) if t["triggers"] else "none"
        tiers_str = ", ".join(t["active_tiers"])
        lines.append(
            f"| {t['id']} | {t['title']} | {t['category']} | {triggers_str} | {tiers_str} | "
            f"{t['baseline']['total_tokens']:,} | {t['quota_router']['total_tokens']:,} | "
            f"${t['baseline']['cost_usd']:.4f} | ${t['quota_router']['cost_usd']:.4f} | "
            f"{t['cost_savings_pct']:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## Cost Comparison Chart",
            "",
            "Series 1 (first bar per task): **Baseline (All-Heavy)** · Series 2 (second bar per task): **Quota Router**.",
            "",
            "```mermaid",
            "xychart-beta",
            '    title "Estimated Cost per Task: Baseline vs Quota Router (USD)"',
            f"    x-axis [{task_ids_json}]",
            f'    y-axis "Estimated Cost (USD)" 0 --> {y_max:.2f}',
            f"    bar [{baseline_series}]",
            f"    bar [{qr_series}]",
            "```",
            "",
        ]
    )

    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Run the deterministic Quota Router token & cost benchmark."
    )
    parser.add_argument(
        "--tasks",
        type=pathlib.Path,
        default=DEFAULT_TASKS_PATH,
        help="Path to tasks JSON file (default: benchmarks/tasks.json).",
    )
    parser.add_argument(
        "--pricing",
        type=pathlib.Path,
        default=DEFAULT_PRICING_PATH,
        help="Path to pricing JSON file (default: benchmarks/pricing.json).",
    )
    format_group = parser.add_mutually_exclusive_group()
    format_group.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output to stdout.",
    )
    format_group.add_argument(
        "--markdown",
        action="store_true",
        help="Emit Markdown report to stdout.",
    )
    parser.add_argument(
        "--write-report",
        type=pathlib.Path,
        default=None,
        help="Write the Markdown report to the specified file path.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    tasks_data = load_json(args.tasks)
    pricing_data = load_json(args.pricing)
    report = run_benchmark(tasks_data, pricing_data)

    markdown_output: str | None = None
    if args.write_report is not None:
        markdown_output = render_markdown(report)
        args.write_report.parent.mkdir(parents=True, exist_ok=True)
        args.write_report.write_text(markdown_output, encoding="utf-8")

    if args.json:
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    elif args.markdown or args.write_report is None:
        if markdown_output is None:
            markdown_output = render_markdown(report)
        sys.stdout.write(markdown_output)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
