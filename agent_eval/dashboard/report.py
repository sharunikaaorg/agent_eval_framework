"""
Dashboard report generator - creates score history and version comparisons.

Inspired by LangSmith's experiment comparison and Braintrust's score tracking,
this generates markdown reports showing:
- Agent performance across versions
- Score trends over time  
- Detailed breakdowns by evaluation layer
- Pass rate analysis and regression detection

The reports help teams track agent improvements and catch regressions.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from agent_eval.trace.store import trace_store, eval_store
from agent_eval.trace.schema import Trace


def generate_report(output_file: Optional[Path] = None) -> Path:
    """
    Generate a comprehensive evaluation report across all agent versions.
    
    Creates a markdown report with:
    - Executive summary with key metrics
    - Version comparison table
    - Detailed breakdowns by layer
    - Trend analysis and recommendations
    """
    if not output_file:
        output_file = Path("agent_eval") / "dashboard" / "report.md"
        
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    # Load all traces and evaluation results
    agent_versions = trace_store.get_agent_versions()
    
    if not agent_versions:
        # Generate empty report
        with open(output_file, "w") as f:
            f.write("# Agent Evaluation Report\n\n")
            f.write("No evaluation data available yet.\n\n")
            f.write("Run some evaluations first:\n")
            f.write("```bash\n")
            f.write("python -m agent_eval.run_eval --version agent_v1 --inputs inputs_v1.json\n")
            f.write("```\n")
        return output_file
    
    # Generate comprehensive report
    report_sections = []
    
    # Header and metadata
    report_sections.append(_generate_header())
    
    # Executive summary
    report_sections.append(_generate_executive_summary(agent_versions))
    
    # Version comparison table
    report_sections.append(_generate_version_comparison(agent_versions))
    
    # Detailed breakdowns
    for version in sorted(agent_versions):
        report_sections.append(_generate_version_detail(version))
    
    # Trend analysis and recommendations
    if len(agent_versions) > 1:
        report_sections.append(_generate_trend_analysis(agent_versions))
    
    # Footer with metadata
    report_sections.append(_generate_footer())
    
    # Write the complete report
    with open(output_file, "w") as f:
        f.write("\n\n".join(report_sections))
    
    print(f"📊 Generated evaluation report: {output_file}")
    return output_file


def _generate_header() -> str:
    """Generate report header with timestamp."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"""# Agent Evaluation Report

**Generated:** {timestamp}

This report shows agent performance across versions, tracking improvements
and identifying regressions in reasoning quality, tool usage, and goal completion.

---"""


def _generate_executive_summary(agent_versions: list[str]) -> str:
    """Generate high-level summary statistics."""
    summary_data = {}
    
    for version in agent_versions:
        # Load dataset for this version  
        dataset_path = Path("agent_eval") / "dataset" / f"dataset_{version}.jsonl"
        if not dataset_path.exists():
            continue
            
        entries = []
        with open(dataset_path, "r") as f:
            for line in f:
                if line.strip():
                    entries.append(json.loads(line))
        
        if not entries:
            continue
            
        # Calculate summary metrics
        total_traces = len(entries)
        overall_pass_rate = sum(1 for e in entries if e.get("overall_pass", False)) / total_traces
        
        # Layer-specific pass rates
        l1_pass_rate = _calculate_layer_pass_rate(entries, "layer1")
        l2_pass_rate = _calculate_layer_pass_rate(entries, "layer2")  
        l3_pass_rate = _calculate_layer_pass_rate(entries, "layer3")
        
        summary_data[version] = {
            "total_traces": total_traces,
            "overall_pass_rate": overall_pass_rate,
            "l1_pass_rate": l1_pass_rate,
            "l2_pass_rate": l2_pass_rate,
            "l3_pass_rate": l3_pass_rate,
        }
    
    if not summary_data:
        return "## Executive Summary\n\nNo evaluation data available."
    
    # Find best and worst performing versions
    best_version = max(summary_data.keys(), key=lambda v: summary_data[v]["overall_pass_rate"])
    worst_version = min(summary_data.keys(), key=lambda v: summary_data[v]["overall_pass_rate"]) 
    
    best_pass_rate = summary_data[best_version]["overall_pass_rate"]
    worst_pass_rate = summary_data[worst_version]["overall_pass_rate"]
    
    summary = f"""## Executive Summary

**Evaluated Versions:** {len(summary_data)} versions ({', '.join(sorted(summary_data.keys()))})

**Best Performer:** {best_version} ({best_pass_rate:.1%} pass rate)  
**Needs Attention:** {worst_version} ({worst_pass_rate:.1%} pass rate)

### Key Metrics Overview

| Version | Traces | Overall Pass Rate | L1 (Reasoning) | L2 (Tool Calls) | L3 (Goal Completion) |
|---------|---------|-------------------|-----------------|-----------------|----------------------|"""
    
    for version in sorted(summary_data.keys()):
        data = summary_data[version]
        summary += f"\n| {version} | {data['total_traces']} | {data['overall_pass_rate']:.1%} | {data['l1_pass_rate']:.1%} | {data['l2_pass_rate']:.1%} | {data['l3_pass_rate']:.1%} |"
    
    return summary


def _calculate_layer_pass_rate(entries: list[dict[str, Any]], layer: str) -> float:
    """Calculate pass rate for a specific evaluation layer."""
    layer_results = [e.get(layer, {}) for e in entries]
    valid_results = [r for r in layer_results if isinstance(r, dict)]
    
    if not valid_results:
        return 0.0
    
    # Different layers store pass information differently
    passes = 0
    for result in valid_results:
        if "pass_rate" in result:
            # L1 and L2 style
            passes += 1 if result["pass_rate"] >= 0.7 else 0
        elif "pass" in result:
            # L3 style
            passes += 1 if result["pass"] else 0
        else:
            # Fallback: check if any scores are decent
            scores = result.get("scores", {})
            if scores:
                avg_score = sum(scores.values()) / len(scores)
                passes += 1 if avg_score >= 7.0 else 0
    
    return passes / len(valid_results)


def _generate_version_comparison(agent_versions: list[str]) -> str:
    """Generate detailed version comparison table."""
    comparison_data = {}
    
    for version in agent_versions:
        dataset_path = Path("agent_eval") / "dataset" / f"dataset_{version}.jsonl"
        if not dataset_path.exists():
            continue
            
        entries = []
        with open(dataset_path, "r") as f:
            for line in f:
                if line.strip():
                    entries.append(json.loads(line))
        
        if not entries:
            continue
        
        # Calculate detailed metrics
        comparison_data[version] = _calculate_detailed_metrics(entries)
    
    if not comparison_data:
        return "## Version Comparison\n\nNo data available for comparison."
    
    comparison = """## Version Comparison

### Overall Performance

| Version | Traces | Pass Rate | Avg L1 Score | Avg L2 Score | Avg L3 Score | Issues Found |
|---------|---------|-----------|---------------|---------------|---------------|--------------|"""
    
    for version in sorted(comparison_data.keys()):
        data = comparison_data[version]
        comparison += f"\n| {version} | {data['total_traces']} | {data['pass_rate']:.1%} | {data['l1_avg']:.1f} | {data['l2_avg']:.1f} | {data['l3_avg']:.1f} | {data['total_issues']} |"
    
    # Add performance indicators
    if len(comparison_data) > 1:
        versions = sorted(comparison_data.keys())
        latest = versions[-1]
        previous = versions[-2]
        
        latest_pass = comparison_data[latest]['pass_rate']
        previous_pass = comparison_data[previous]['pass_rate']
        
        trend_emoji = "📈" if latest_pass > previous_pass else "📉" if latest_pass < previous_pass else "➡️"
        
        comparison += f"\n\n**Performance Trend:** {trend_emoji} "
        if latest_pass > previous_pass:
            comparison += f"Improving (+{(latest_pass - previous_pass):.1%} from {previous} to {latest})"
        elif latest_pass < previous_pass:
            comparison += f"Declining ({(previous_pass - latest_pass):.1%} drop from {previous} to {latest})"
        else:
            comparison += f"Stable (no change from {previous} to {latest})"
    
    return comparison


def _calculate_detailed_metrics(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate detailed metrics for a set of evaluation entries."""
    total_traces = len(entries)
    
    if total_traces == 0:
        return {
            "total_traces": 0,
            "pass_rate": 0.0,
            "l1_avg": 0.0,
            "l2_avg": 0.0, 
            "l3_avg": 0.0,
            "total_issues": 0,
        }
    
    # Overall pass rate
    overall_passes = sum(1 for e in entries if e.get("overall_pass", False))
    pass_rate = overall_passes / total_traces
    
    # Layer averages
    l1_scores = []
    l2_scores = []
    l3_scores = []
    total_issues = 0
    
    for entry in entries:
        # Layer 1 scores
        l1 = entry.get("layer1", {})
        if isinstance(l1, dict):
            if "reasoning_score_avg" in l1:
                l1_scores.append(l1["reasoning_score_avg"])
            total_issues += len(l1.get("issues", []))
        
        # Layer 2 scores  
        l2 = entry.get("layer2", {})
        if isinstance(l2, dict):
            if "arg_validity_score_avg" in l2:
                l2_scores.append(l2["arg_validity_score_avg"])
            total_issues += len(l2.get("issues", []))
        
        # Layer 3 scores
        l3 = entry.get("layer3", {})
        if isinstance(l3, dict):
            if "goal_completion_score" in l3:
                l3_scores.append(l3["goal_completion_score"])
            total_issues += len(l3.get("issues", []))
    
    return {
        "total_traces": total_traces,
        "pass_rate": pass_rate,
        "l1_avg": sum(l1_scores) / len(l1_scores) if l1_scores else 0.0,
        "l2_avg": sum(l2_scores) / len(l2_scores) if l2_scores else 0.0,
        "l3_avg": sum(l3_scores) / len(l3_scores) if l3_scores else 0.0,
        "total_issues": total_issues,
    }


def _generate_version_detail(version: str) -> str:
    """Generate detailed breakdown for a specific version."""
    dataset_path = Path("agent_eval") / "dataset" / f"dataset_{version}.jsonl"
    
    if not dataset_path.exists():
        return f"## {version} - Detailed Analysis\n\nNo evaluation data found."
    
    entries = []
    with open(dataset_path, "r") as f:
        for line in f:
            if line.strip():
                entries.append(json.loads(line))
    
    if not entries:
        return f"## {version} - Detailed Analysis\n\nNo evaluation entries found."
    
    detail = f"""## {version} - Detailed Analysis

**Total Evaluations:** {len(entries)}  
**Evaluation Backend:** {entries[0].get('eval_backend', 'unknown')}

### Layer Performance Breakdown"""
    
    # Layer 1 Analysis
    l1_analysis = _analyze_layer_performance(entries, "layer1", "L1 (Pre-Tool-Call Reasoning)")
    detail += f"\n\n{l1_analysis}"
    
    # Layer 2 Analysis  
    l2_analysis = _analyze_layer_performance(entries, "layer2", "L2 (Tool Call Execution)")
    detail += f"\n\n{l2_analysis}"
    
    # Layer 3 Analysis
    l3_analysis = _analyze_layer_performance(entries, "layer3", "L3 (End-to-End Completion)")
    detail += f"\n\n{l3_analysis}"
    
    # Common Issues
    all_issues = []
    for entry in entries:
        for layer in ["layer1", "layer2", "layer3"]:
            layer_data = entry.get(layer, {})
            if isinstance(layer_data, dict):
                all_issues.extend(layer_data.get("issues", []))
    
    if all_issues:
        issue_counts = {}
        for issue in all_issues:
            issue_counts[issue] = issue_counts.get(issue, 0) + 1
        
        detail += "\n\n#### Most Common Issues\n\n"
        sorted_issues = sorted(issue_counts.items(), key=lambda x: x[1], reverse=True)
        for issue, count in sorted_issues[:5]:  # Top 5 issues
            detail += f"- **{issue}** ({count} occurrences)\n"
    
    return detail


def _analyze_layer_performance(entries: list[dict[str, Any]], layer_key: str, layer_name: str) -> str:
    """Analyze performance for a specific evaluation layer."""
    layer_entries = [e.get(layer_key, {}) for e in entries if isinstance(e.get(layer_key), dict)]
    
    if not layer_entries:
        return f"#### {layer_name}\n\nNo data available."
    
    analysis = f"#### {layer_name}\n\n"
    
    # Calculate statistics based on layer type
    if layer_key == "layer3":
        # Layer 3 has different structure
        scores = []
        passes = 0
        for entry in layer_entries:
            if "goal_completion_score" in entry:
                scores.append(entry["goal_completion_score"])
            if entry.get("pass", False):
                passes += 1
        
        if scores:
            avg_score = sum(scores) / len(scores)
            pass_rate = passes / len(layer_entries)
            analysis += f"**Average Score:** {avg_score:.1f}/10  \n"
            analysis += f"**Pass Rate:** {pass_rate:.1%}  \n"
    else:
        # Layer 1 and 2 have pass_rate field
        pass_rates = [e.get("pass_rate", 0.0) for e in layer_entries]
        avg_pass_rate = sum(pass_rates) / len(pass_rates) if pass_rates else 0.0
        analysis += f"**Average Pass Rate:** {avg_pass_rate:.1%}  \n"
    
    # Count issues
    total_issues = sum(len(e.get("issues", [])) for e in layer_entries)
    analysis += f"**Issues Found:** {total_issues}  \n"
    
    return analysis


def _generate_trend_analysis(agent_versions: list[str]) -> str:
    """Generate trend analysis across versions."""
    if len(agent_versions) < 2:
        return ""
    
    trend_analysis = """## Trend Analysis

### Performance Evolution"""
    
    # Get performance data for each version
    version_performance = {}
    for version in sorted(agent_versions):
        dataset_path = Path("agent_eval") / "dataset" / f"dataset_{version}.jsonl"
        if dataset_path.exists():
            entries = []
            with open(dataset_path, "r") as f:
                for line in f:
                    if line.strip():
                        entries.append(json.loads(line))
            
            if entries:
                metrics = _calculate_detailed_metrics(entries)
                version_performance[version] = metrics
    
    if len(version_performance) < 2:
        return trend_analysis + "\n\nInsufficient data for trend analysis."
    
    # Analyze trends
    versions = sorted(version_performance.keys())
    latest = versions[-1]
    previous = versions[-2]
    
    latest_metrics = version_performance[latest]
    previous_metrics = version_performance[previous]
    
    # Calculate changes
    pass_rate_change = latest_metrics["pass_rate"] - previous_metrics["pass_rate"]
    l1_change = latest_metrics["l1_avg"] - previous_metrics["l1_avg"] 
    l2_change = latest_metrics["l2_avg"] - previous_metrics["l2_avg"]
    l3_change = latest_metrics["l3_avg"] - previous_metrics["l3_avg"]
    
    trend_analysis += f"\n\n**Change from {previous} to {latest}:**\n\n"
    trend_analysis += f"- Overall Pass Rate: {pass_rate_change:+.1%}\n"
    trend_analysis += f"- L1 Reasoning Quality: {l1_change:+.1f} points\n" 
    trend_analysis += f"- L2 Tool Usage: {l2_change:+.1f} points\n"
    trend_analysis += f"- L3 Goal Completion: {l3_change:+.1f} points\n"
    
    # Recommendations
    trend_analysis += "\n### Recommendations\n\n"
    
    if pass_rate_change > 0.05:
        trend_analysis += "✅ **Great progress!** Continue current development direction.\n\n"
    elif pass_rate_change < -0.05:
        trend_analysis += "⚠️ **Regression detected.** Review recent changes and consider rollback.\n\n"
    else:
        trend_analysis += "➡️ **Stable performance.** Consider optimizing specific layers for improvement.\n\n"
    
    # Specific recommendations by layer
    if l1_change < -0.5:
        trend_analysis += "- **L1 Reasoning:** Focus on improving agent reasoning quality and tool selection logic.\n"
    if l2_change < -0.5:
        trend_analysis += "- **L2 Tool Usage:** Review tool parameter validation and result interpretation.\n"
    if l3_change < -0.5:
        trend_analysis += "- **L3 Goal Completion:** Improve end-to-end execution and hallucination detection.\n"
    
    return trend_analysis


def _generate_footer() -> str:
    """Generate report footer with metadata and usage instructions."""
    return """---

## About This Report

This evaluation report is generated automatically by the Agent Evaluation Framework.
It tracks agent quality across three critical layers:

- **Layer 1:** Pre-tool-call reasoning and intent understanding
- **Layer 2:** Tool parameter validation and result interpretation  
- **Layer 3:** End-to-end goal completion and hallucination detection

### Using This Data

- **Pass rates < 70%** indicate areas needing improvement
- **Trend analysis** helps catch regressions early
- **Issue analysis** provides specific improvement guidance
- Use **CI/CD gates** to prevent deployment of regressed versions

### Next Steps

1. **Review failing traces** to understand specific issues
2. **Iterate on agent implementation** based on feedback
3. **Run evaluations regularly** to track improvement
4. **Set up CI/CD gates** to prevent regressions

For more details, see the individual evaluation files in `agent_eval/dataset/`."""


# CLI entry point
def main() -> None:
    """Generate report from command line."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate agent evaluation report")
    parser.add_argument("--output", "-o", help="Output file path")
    args = parser.parse_args()
    
    output_path = Path(args.output) if args.output else None
    report_path = generate_report(output_path)
    
    print(f"\n📊 Evaluation report generated: {report_path}")
    print(f"📖 Open in your editor or browser to view the results.")


if __name__ == "__main__":
    main()