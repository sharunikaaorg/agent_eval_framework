"""
End-to-end runner CLI.

Runs the full pipeline (agent → trace → eval → dataset → report) for one
agent version.

Usage:
    python -m agent_eval.run_eval --version agent_v1 --inputs inputs.json
    python -m agent_eval.run_eval --version agent_v2 --inputs inputs.json --backend crew

inputs.json format:
[
  {
    "user_input": "Find me a flight from NYC to London on 2025-12-01",
    "goal_description": "Return available flights with prices and times"
  }
]

--backend crew   : use the CrewAI evaluation crew (L1+L2+L3 agents)
--backend direct : call each eval function directly (default, faster)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent_eval.agent.task_agent import run_travel_agent
from agent_eval.dataset.writer import append_to_dataset
from agent_eval.dashboard.report import generate_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent eval runner")
    parser.add_argument("--version", default="agent_v1")
    parser.add_argument("--inputs", required=True, help="Path to JSON inputs file")
    parser.add_argument(
        "--backend",
        choices=["direct", "crew"],
        default="direct",
        help="Eval backend: 'direct' (fast) or 'crew' (CrewAI agents)",
    )
    args = parser.parse_args()

    inputs = json.loads(Path(args.inputs).read_text())
    print(f"\n▶  Running {len(inputs)} trace(s) for {args.version} "
          f"[eval backend: {args.backend}]\n")

    for i, item in enumerate(inputs, 1):
        print(f"  [{i}/{len(inputs)}] {item['user_input'][:70]}...")
        _, trace = run_travel_agent(
            item["user_input"],
            goal_description=item.get("goal_description", ""),
            agent_version=args.version,
        )
        entry = append_to_dataset(trace, backend=args.backend)
        status = "✅" if entry["overall_pass"] else "❌"
        print(f"         {status}  trace_id={trace.trace_id[:8]}")

    print("\n▶  Generating dashboard report...\n")
    generate_report()


if __name__ == "__main__":
    main()
