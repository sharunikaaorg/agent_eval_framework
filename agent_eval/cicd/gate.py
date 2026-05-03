"""
CI/CD deployment gate - blocks releases when agent quality drops.

Inspired by deployment practices at companies using LangSmith and Braintrust,
this implements quality gates that:
- Check pass rates against configurable thresholds
- Compare performance to previous versions
- Provide clear pass/fail signals for CI/CD systems
- Generate actionable feedback for failed deployments

Use this in GitHub Actions, Jenkins, or other CI systems to prevent
deploying degraded agent versions to production.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Optional

from agent_eval.trace.store import trace_store


class QualityGate:
    """
    Quality gate for agent deployments.
    
    Evaluates whether an agent version meets minimum quality standards
    and provides detailed feedback for failures.
    """
    
    def __init__(
        self,
        l1_pass_rate_threshold: float = 0.7,
        l2_pass_rate_threshold: float = 0.7, 
        l3_pass_rate_threshold: float = 0.7,
        overall_pass_rate_threshold: float = 0.7,
        min_evaluation_count: int = 5,
        allow_regression_percent: float = 0.1,  # 10% regression allowed
    ):
        """
        Initialize quality gate with configurable thresholds.
        
        Args:
            l1_pass_rate_threshold: Minimum L1 (reasoning) pass rate
            l2_pass_rate_threshold: Minimum L2 (tool calls) pass rate  
            l3_pass_rate_threshold: Minimum L3 (goal completion) pass rate
            overall_pass_rate_threshold: Minimum overall pass rate
            min_evaluation_count: Minimum traces required for evaluation
            allow_regression_percent: Max allowed regression vs previous version
        """
        self.l1_threshold = l1_pass_rate_threshold
        self.l2_threshold = l2_pass_rate_threshold
        self.l3_threshold = l3_pass_rate_threshold
        self.overall_threshold = overall_pass_rate_threshold
        self.min_evaluations = min_evaluation_count
        self.regression_tolerance = allow_regression_percent
    
    def evaluate_version(self, agent_version: str) -> dict[str, Any]:
        """
        Evaluate if an agent version passes quality gates.
        
        Returns a detailed result dict with:
        - overall_pass: bool
        - checks: dict of individual check results
        - feedback: list of failure explanations
        - metrics: computed performance metrics
        """
        dataset_path = Path("agent_eval") / "dataset" / f"dataset_{agent_version}.jsonl"
        
        if not dataset_path.exists():
            return {
                "overall_pass": False,
                "checks": {},
                "feedback": [f"No evaluation dataset found for {agent_version}"],
                "metrics": {},
                "error": "missing_dataset",
            }
        
        # Load evaluation entries
        entries = []
        try:
            with open(dataset_path, "r") as f:
                for line in f:
                    if line.strip():
                        entries.append(json.loads(line))
        except Exception as e:
            return {
                "overall_pass": False,
                "checks": {},
                "feedback": [f"Failed to load dataset: {str(e)}"],
                "metrics": {},
                "error": "dataset_load_error",
            }
        
        if len(entries) < self.min_evaluations:
            return {
                "overall_pass": False,
                "checks": {},
                "feedback": [
                    f"Insufficient evaluation data: {len(entries)} traces",
                    f"Minimum required: {self.min_evaluations} traces"
                ],
                "metrics": {"trace_count": len(entries)},
                "error": "insufficient_data",
            }
        
        # Calculate performance metrics
        metrics = self._calculate_metrics(entries)
        
        # Run individual checks
        checks = {}
        feedback = []
        
        # Check 1: Overall pass rate
        checks["overall_pass_rate"] = {
            "actual": metrics["overall_pass_rate"],
            "threshold": self.overall_threshold,
            "pass": metrics["overall_pass_rate"] >= self.overall_threshold,
        }
        if not checks["overall_pass_rate"]["pass"]:
            feedback.append(
                f"Overall pass rate too low: {metrics['overall_pass_rate']:.1%} "
                f"< {self.overall_threshold:.1%}"
            )
        
        # Check 2: Layer-specific pass rates
        checks["l1_pass_rate"] = {
            "actual": metrics["l1_pass_rate"],
            "threshold": self.l1_threshold,
            "pass": metrics["l1_pass_rate"] >= self.l1_threshold,
        }
        if not checks["l1_pass_rate"]["pass"]:
            feedback.append(
                f"L1 (reasoning) pass rate too low: {metrics['l1_pass_rate']:.1%} "
                f"< {self.l1_threshold:.1%}"
            )
        
        checks["l2_pass_rate"] = {
            "actual": metrics["l2_pass_rate"],
            "threshold": self.l2_threshold,
            "pass": metrics["l2_pass_rate"] >= self.l2_threshold,
        }
        if not checks["l2_pass_rate"]["pass"]:
            feedback.append(
                f"L2 (tool calls) pass rate too low: {metrics['l2_pass_rate']:.1%} "
                f"< {self.l2_threshold:.1%}"
            )
        
        checks["l3_pass_rate"] = {
            "actual": metrics["l3_pass_rate"],
            "threshold": self.l3_threshold,
            "pass": metrics["l3_pass_rate"] >= self.l3_threshold,
        }
        if not checks["l3_pass_rate"]["pass"]:
            feedback.append(
                f"L3 (goal completion) pass rate too low: {metrics['l3_pass_rate']:.1%} "
                f"< {self.l3_threshold:.1%}"
            )
        
        # Check 3: Regression analysis (if previous version exists)
        regression_check = self._check_regression(agent_version, metrics)
        if regression_check:
            checks["regression"] = regression_check
            if not regression_check["pass"]:
                feedback.extend(regression_check["feedback"])
        
        # Overall pass determination
        all_checks_pass = all(check.get("pass", False) for check in checks.values())
        
        return {
            "overall_pass": all_checks_pass,
            "checks": checks,
            "feedback": feedback,
            "metrics": metrics,
            "agent_version": agent_version,
        }
    
    def _calculate_metrics(self, entries: list[dict[str, Any]]) -> dict[str, Any]:
        """Calculate performance metrics from evaluation entries."""
        total_traces = len(entries)
        
        # Overall pass rate
        overall_passes = sum(1 for e in entries if e.get("overall_pass", False))
        overall_pass_rate = overall_passes / total_traces
        
        # Layer-specific pass rates
        l1_pass_rate = self._calculate_layer_pass_rate(entries, "layer1")
        l2_pass_rate = self._calculate_layer_pass_rate(entries, "layer2")
        l3_pass_rate = self._calculate_layer_pass_rate(entries, "layer3")
        
        # Average scores
        l1_scores = []
        l2_scores = []
        l3_scores = []
        
        for entry in entries:
            l1 = entry.get("layer1", {})
            if isinstance(l1, dict) and "reasoning_score_avg" in l1:
                l1_scores.append(l1["reasoning_score_avg"])
            
            l2 = entry.get("layer2", {})
            if isinstance(l2, dict) and "arg_validity_score_avg" in l2:
                l2_scores.append(l2["arg_validity_score_avg"])
            
            l3 = entry.get("layer3", {})
            if isinstance(l3, dict) and "goal_completion_score" in l3:
                l3_scores.append(l3["goal_completion_score"])
        
        return {
            "total_traces": total_traces,
            "overall_pass_rate": overall_pass_rate,
            "l1_pass_rate": l1_pass_rate,
            "l2_pass_rate": l2_pass_rate,
            "l3_pass_rate": l3_pass_rate,
            "l1_avg_score": sum(l1_scores) / len(l1_scores) if l1_scores else 0.0,
            "l2_avg_score": sum(l2_scores) / len(l2_scores) if l2_scores else 0.0,
            "l3_avg_score": sum(l3_scores) / len(l3_scores) if l3_scores else 0.0,
        }
    
    def _calculate_layer_pass_rate(self, entries: list[dict[str, Any]], layer: str) -> float:
        """Calculate pass rate for a specific evaluation layer."""
        layer_results = [e.get(layer, {}) for e in entries]
        valid_results = [r for r in layer_results if isinstance(r, dict)]
        
        if not valid_results:
            return 0.0
        
        passes = 0
        for result in valid_results:
            if "pass_rate" in result:
                # L1 and L2 style - pass if >= 70%
                passes += 1 if result["pass_rate"] >= 0.7 else 0
            elif "pass" in result:
                # L3 style - direct pass/fail
                passes += 1 if result["pass"] else 0
            else:
                # Fallback: check average scores
                scores = []
                for key, value in result.items():
                    if "score" in key and isinstance(value, (int, float)):
                        scores.append(value)
                if scores:
                    avg_score = sum(scores) / len(scores)
                    passes += 1 if avg_score >= 7.0 else 0
        
        return passes / len(valid_results)
    
    def _check_regression(self, current_version: str, current_metrics: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Check for performance regression compared to previous version."""
        # Find previous version (assuming semantic versioning)
        all_versions = trace_store.get_agent_versions()
        if len(all_versions) < 2:
            return None  # No previous version to compare against
        
        # Sort versions and find the previous one
        sorted_versions = sorted([v for v in all_versions if v != current_version])
        if not sorted_versions:
            return None
        
        previous_version = sorted_versions[-1]  # Most recent previous version
        
        # Load previous version metrics
        previous_dataset_path = Path("agent_eval") / "dataset" / f"dataset_{previous_version}.jsonl"
        if not previous_dataset_path.exists():
            return None
        
        try:
            previous_entries = []
            with open(previous_dataset_path, "r") as f:
                for line in f:
                    if line.strip():
                        previous_entries.append(json.loads(line))
            
            if not previous_entries:
                return None
                
            previous_metrics = self._calculate_metrics(previous_entries)
        except Exception:
            return None  # Couldn't load previous data
        
        # Compare key metrics
        current_overall = current_metrics["overall_pass_rate"]
        previous_overall = previous_metrics["overall_pass_rate"]
        
        regression_amount = previous_overall - current_overall
        max_allowed_regression = self.regression_tolerance
        
        regression_detected = regression_amount > max_allowed_regression
        
        feedback = []
        if regression_detected:
            feedback.append(
                f"Performance regression detected vs {previous_version}: "
                f"{regression_amount:.1%} drop in overall pass rate "
                f"(> {max_allowed_regression:.1%} threshold)"
            )
        
        return {
            "pass": not regression_detected,
            "previous_version": previous_version,
            "current_pass_rate": current_overall,
            "previous_pass_rate": previous_overall,
            "regression_amount": regression_amount,
            "max_allowed": max_allowed_regression,
            "feedback": feedback,
        }


def run_gate(
    agent_version: str,
    l1_pass_rate: float = 0.7,
    l2_pass_rate: float = 0.7,
    l3_pass_rate: float = 0.7,
    overall_pass_rate: float = 0.7,
    min_evaluations: int = 5,
    allow_regression: float = 0.1,
    verbose: bool = True,
) -> bool:
    """
    Run quality gate evaluation for an agent version.
    
    Returns True if the version passes all quality checks, False otherwise.
    Designed to be used in CI/CD scripts with exit codes.
    """
    gate = QualityGate(
        l1_pass_rate_threshold=l1_pass_rate,
        l2_pass_rate_threshold=l2_pass_rate,
        l3_pass_rate_threshold=l3_pass_rate,
        overall_pass_rate_threshold=overall_pass_rate,
        min_evaluation_count=min_evaluations,
        allow_regression_percent=allow_regression,
    )
    
    result = gate.evaluate_version(agent_version)
    
    if verbose:
        print(f"\n🚦 Quality Gate Evaluation: {agent_version}")
        print("=" * 50)
        
        if result["overall_pass"]:
            print("✅ PASS - Version meets quality standards")
        else:
            print("❌ FAIL - Version does not meet quality standards")
        
        # Print metrics
        metrics = result.get("metrics", {})
        if metrics:
            print(f"\n📊 Performance Metrics:")
            print(f"  Total Traces: {metrics.get('total_traces', 0)}")
            print(f"  Overall Pass Rate: {metrics.get('overall_pass_rate', 0):.1%}")
            print(f"  L1 Pass Rate: {metrics.get('l1_pass_rate', 0):.1%}")
            print(f"  L2 Pass Rate: {metrics.get('l2_pass_rate', 0):.1%}")  
            print(f"  L3 Pass Rate: {metrics.get('l3_pass_rate', 0):.1%}")
        
        # Print check details
        checks = result.get("checks", {})
        if checks:
            print(f"\n🔍 Quality Checks:")
            for check_name, check_result in checks.items():
                status = "✅" if check_result.get("pass", False) else "❌"
                actual = check_result.get("actual", "N/A")
                threshold = check_result.get("threshold", "N/A")
                
                if isinstance(actual, float) and isinstance(threshold, float):
                    print(f"  {status} {check_name}: {actual:.1%} (threshold: {threshold:.1%})")
                else:
                    print(f"  {status} {check_name}: {actual} (threshold: {threshold})")
        
        # Print feedback for failures
        feedback = result.get("feedback", [])
        if feedback:
            print(f"\n💡 Issues to Address:")
            for item in feedback:
                print(f"  - {item}")
        
        print()
    
    return result["overall_pass"]


def main() -> None:
    """CLI entry point for quality gate evaluation."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Quality gate for agent deployments",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic usage
  python -m agent_eval.cicd.gate --version agent_v2
  
  # Custom thresholds
  python -m agent_eval.cicd.gate --version agent_v2 --l1_pass_rate 0.8 --overall_pass_rate 0.75
  
  # Use in CI/CD (exit code 0 = pass, 1 = fail)
  python -m agent_eval.cicd.gate --version $AGENT_VERSION || exit 1
""")
    
    parser.add_argument("--version", required=True, help="Agent version to evaluate")
    parser.add_argument("--l1_pass_rate", type=float, default=0.7, help="L1 pass rate threshold")
    parser.add_argument("--l2_pass_rate", type=float, default=0.7, help="L2 pass rate threshold")  
    parser.add_argument("--l3_pass_rate", type=float, default=0.7, help="L3 pass rate threshold")
    parser.add_argument("--overall_pass_rate", type=float, default=0.7, help="Overall pass rate threshold")
    parser.add_argument("--min_evaluations", type=int, default=5, help="Minimum evaluation count")
    parser.add_argument("--allow_regression", type=float, default=0.1, help="Max allowed regression")
    parser.add_argument("--quiet", "-q", action="store_true", help="Suppress output")
    
    args = parser.parse_args()
    
    # Run the quality gate
    passed = run_gate(
        agent_version=args.version,
        l1_pass_rate=args.l1_pass_rate,
        l2_pass_rate=args.l2_pass_rate,
        l3_pass_rate=args.l3_pass_rate,
        overall_pass_rate=args.overall_pass_rate,
        min_evaluations=args.min_evaluations,
        allow_regression=args.allow_regression,
        verbose=not args.quiet,
    )
    
    # Exit with appropriate code for CI/CD
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()