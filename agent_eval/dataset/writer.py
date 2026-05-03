"""
Versioned eval dataset writer.

Supports two evaluation backends:
  • "crew"   — run the CrewAI evaluation crew (L1+L2+L3 agents, sequential)
  • "direct" — call each layer's eval function directly (faster, no crew overhead)

One JSONL file per agent version.  Each line = one trace + all layer scores.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from agent_eval.trace.schema import Trace

DATASET_DIR = Path("agent_eval/dataset")
DATASET_DIR.mkdir(parents=True, exist_ok=True)

EvalBackend = Literal["crew", "direct"]


def build_dataset_entry(
    trace: Trace,
    backend: EvalBackend = "direct",
) -> dict:
    """
    Run all three eval layers and return a single dataset row.

    Parameters
    ----------
    trace   : the Trace to evaluate
    backend : "crew"   → use CrewAI agents (richer, slower)
              "direct" → call eval functions directly (faster, cheaper)
    """
    if backend == "crew":
        from agent_eval.agent.crew import run_eval_crew
        scores = run_eval_crew(trace)
        l1 = scores["layer1"]
        l2 = scores["layer2"]
        l3 = scores["layer3"]
    else:
        from agent_eval.evals.layer1.eval import eval_layer1
        from agent_eval.evals.layer2.eval import eval_layer2
        from agent_eval.evals.layer3.eval import eval_layer3
        l1 = eval_layer1(trace)
        l2 = eval_layer2(trace)
        l3 = eval_layer3(trace)

    # Normalise L1 / L2 to always have pass_rate
    def _pass_rate(layer: dict) -> float:
        if "pass_rate" in layer:
            return float(layer["pass_rate"])
        steps = layer.get("steps", [])
        if not steps:
            return 1.0
        return sum(1 for s in steps if s.get("pass")) / len(steps)

    overall_pass = all([
        _pass_rate(l1) >= 0.7,
        _pass_rate(l2) >= 0.7,
        bool(l3.get("pass", False)),
    ])

    return {
        "trace_id": trace.trace_id,
        "agent_version": trace.agent_version,
        "user_input": trace.user_input,
        "final_output": trace.final_output,
        "goal_description": trace.goal_description,
        "eval_backend": backend,
        "layer1": l1,
        "layer2": l2,
        "layer3": l3,
        "overall_pass": overall_pass,
    }


def append_to_dataset(
    trace: Trace,
    backend: EvalBackend = "direct",
) -> dict:
    """Evaluate a trace and append the result to the versioned JSONL file."""
    entry = build_dataset_entry(trace, backend=backend)
    path = DATASET_DIR / f"dataset_{trace.agent_version}.jsonl"
    with open(path, "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry
