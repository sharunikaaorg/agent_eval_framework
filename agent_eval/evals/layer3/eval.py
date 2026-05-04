"""
Layer 3 Evaluation: End-to-end goal completion and output quality.

This evaluates the complete agent execution holistically:
- Did the agent accomplish the user's goal?
- Was the execution efficient (no unnecessary steps or loops)?
- Are there hallucinations or unsupported claims in the final output?

This is the most important layer - it determines whether the agent actually
succeeded from the user's perspective, regardless of intermediate step quality.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from agent_eval.evals.base import (
    llm_judge,
    schema_check,
    create_evaluation_result,
    END_TO_END_EVALUATION_PROMPT,
    JUDGE_SYSTEM_PROMPT,
)
from agent_eval.trace.schema import Trace, EvaluationResult


def eval_layer3(trace: Trace) -> dict[str, Any]:
    """
    Evaluate Layer 3: End-to-end goal completion and quality.
    
    This is a holistic evaluation of the entire agent run:
    1. Goal completion - did the final output satisfy the user's request?
    2. Efficiency - was the execution path reasonable and direct?
    3. Hallucination check - are claims grounded in tool results?
    
    Returns a dict with the specific format expected by writer.py
    """
    start_time = time.time()
    
    # Quick deterministic checks first
    basic_checks = _perform_basic_checks(trace)
    
    # If basic checks fail catastrophically, skip LLM evaluation
    if basic_checks["critical_failure"]:
        return {
            "goal_completion_score": 0,
            "efficiency_score": 0,
            "hallucination_score": 0,
            "step_count": trace.total_steps,
            "issues": basic_checks["issues"],
            "pass": False,
            "evaluation_time_ms": (time.time() - start_time) * 1000,
            "evaluation_method": "basic_checks_only",
        }
    
    # Prepare execution summary for LLM
    execution_summary = _create_execution_summary(trace)
    tools_used = list(set(tc.tool_name for tc in trace.get_tool_calls()))
    
    # Context for LLM evaluation
    context = {
        "user_input": trace.user_input,
        "goal_description": trace.goal_description or "Complete the user's request",
        "final_output": trace.final_output,
        "step_count": trace.total_steps,
        "tools_used": ", ".join(tools_used) if tools_used else "None",
        "execution_summary": execution_summary,
    }
    
    # Use LLM judge for comprehensive evaluation
    llm_result = llm_judge(
        prompt=END_TO_END_EVALUATION_PROMPT,
        context=context,
        system_prompt=JUDGE_SYSTEM_PROMPT,
        extract_scores=True,
        score_names=["goal_completion", "efficiency", "hallucination_check"],
    )
    
    if not llm_result["success"]:
        # Fall back to heuristic evaluation
        return _fallback_end_to_end_evaluation(trace, basic_checks, start_time)
    
    # Extract scores with fallbacks
    goal_completion_score = llm_result.get("goal_completion", basic_checks.get("goal_completion_heuristic", 5.0))
    efficiency_score = llm_result.get("efficiency", basic_checks.get("efficiency_heuristic", 5.0))
    hallucination_score = llm_result.get("hallucination_check", basic_checks.get("hallucination_heuristic", 5.0))
    
    # Combine issues from basic checks and LLM
    all_issues = basic_checks["issues"].copy()
    if "issues" in llm_result and llm_result["issues"]:
        all_issues.extend(llm_result["issues"])
    
    # Pass determination: goal_completion >= 7 AND hallucination >= 7 (as per skill spec)
    passes_goal = goal_completion_score >= 7.0
    passes_hallucination = hallucination_score >= 7.0
    overall_pass = passes_goal and passes_hallucination
    
    return {
        "goal_completion_score": goal_completion_score,
        "efficiency_score": efficiency_score,
        "hallucination_score": hallucination_score,
        "step_count": trace.total_steps,
        "issues": all_issues,
        "pass": overall_pass,
        "evaluation_time_ms": (time.time() - start_time) * 1000,
        "evaluation_method": "llm_judge",
        "llm_explanation": llm_result.get("explanation", ""),
        "execution_summary": execution_summary,
    }


def _perform_basic_checks(trace: Trace) -> dict[str, Any]:
    """
    Perform deterministic sanity checks on the trace.
    
    These catch obvious failures before expensive LLM evaluation.
    """
    issues = []
    critical_failure = False
    
    # Check if we have a final output
    if not trace.final_output or len(trace.final_output.strip()) < 5:
        issues.append("Agent produced no meaningful final output")
        critical_failure = True
    
    # Check for reasonable step count
    if trace.total_steps == 0:
        issues.append("Agent took no steps")
        critical_failure = True
    elif trace.total_steps > 20:
        issues.append(f"Agent took {trace.total_steps} steps (likely inefficient)")
    
    # Check for tool call success rates
    tool_calls = trace.get_tool_calls()
    if tool_calls:
        failed_calls = sum(1 for tc in tool_calls if not getattr(tc, 'success', True))
        if failed_calls > 0:
            failure_rate = failed_calls / len(tool_calls)
            if failure_rate > 0.5:
                issues.append(f"High tool failure rate: {failed_calls}/{len(tool_calls)} failed")
                critical_failure = True
            elif failure_rate > 0:
                issues.append(f"Some tool calls failed: {failed_calls}/{len(tool_calls)}")
    
    # Check for loops or repeated tool calls
    tool_sequence = [tc.tool_name for tc in tool_calls]
    if len(tool_sequence) > 3:
        # Look for repeated patterns
        for i in range(len(tool_sequence) - 2):
            pattern = tool_sequence[i:i+2]
            remaining = tool_sequence[i+2:]
            if remaining[:2] == pattern:
                issues.append("Detected potential loop: repeated tool call pattern")
                break
    
    # Heuristic scores for fallback
    goal_completion_heuristic = 8.0 if not critical_failure and len(trace.final_output.strip()) > 20 else 2.0
    efficiency_heuristic = max(2.0, 10.0 - (trace.total_steps * 0.5))  # Penalty for too many steps
    hallucination_heuristic = 7.0  # Neutral - hard to check deterministically
    
    return {
        "issues": issues,
        "critical_failure": critical_failure,
        "goal_completion_heuristic": goal_completion_heuristic,
        "efficiency_heuristic": efficiency_heuristic,
        "hallucination_heuristic": hallucination_heuristic,
    }


def _create_execution_summary(trace: Trace) -> str:
    """Create a concise summary of the agent's execution path."""
    tool_calls = trace.get_tool_calls()
    
    if not tool_calls:
        return "Agent completed without using any tools"
    
    # Create step-by-step summary
    steps = []
    for i, tc in enumerate(tool_calls, 1):
        tool_name = tc.tool_name
        # Simplify arguments for readability
        args_summary = _summarize_args(tc.args)
        steps.append(f"Step {i}: {tool_name}({args_summary})")
    
    summary = " → ".join(steps)
    
    # Add efficiency observations
    if len(tool_calls) == 1:
        summary += " [Single tool use - efficient]"
    elif len(tool_calls) > 5:
        summary += f" [Used {len(tool_calls)} tools - may be inefficient]"
    
    return summary


def _summarize_args(args: Any) -> str:
    """Create a readable summary of tool arguments."""
    if not args:
        return "no args"
    
    if isinstance(args, dict):
        # Show key-value pairs concisely
        items = []
        for key, value in args.items():
            if isinstance(value, str) and len(value) > 15:
                value = value[:12] + "..."
            items.append(f"{key}={value}")
        return ", ".join(items)
    
    # For non-dict args, just show string representation
    arg_str = str(args)
    return arg_str[:30] + "..." if len(arg_str) > 30 else arg_str


def _check_hallucinations(trace: Trace) -> dict[str, Any]:
    """
    Deterministic check for obvious hallucinations.
    
    This looks for claims in the final output that are clearly not
    supported by the tool results.
    """
    issues = []
    
    final_output = trace.final_output.lower()
    tool_calls = trace.get_tool_calls()
    
    # Collect all tool results
    all_tool_results = []
    for tc in tool_calls:
        if tc.result:
            all_tool_results.append(str(tc.result).lower())
    
    combined_tool_data = " ".join(all_tool_results)
    
    # Look for specific claims that might be hallucinated
    
    # Price claims
    price_matches = re.findall(r'\$(\d+)', trace.final_output)
    if price_matches:
        for price in price_matches:
            if price not in combined_tool_data:
                issues.append(f"Price ${price} not found in tool results")
    
    # Time claims 
    time_matches = re.findall(r'(\d{1,2}:\d{2})', trace.final_output)
    if time_matches:
        for time_str in time_matches:
            if time_str not in combined_tool_data:
                issues.append(f"Time {time_str} not found in tool results")
    
    # Hotel/flight names
    if 'hotel' in final_output or 'flight' in final_output:
        # This would need more sophisticated matching, but basic version:
        if tool_calls and 'hotel' in final_output and not any('hotel' in str(tc.result).lower() for tc in tool_calls):
            issues.append("Mentions hotels but no hotel data retrieved")
    
    # Score based on issues found
    base_score = 9.0
    penalty_per_issue = 2.0
    score = max(0.0, base_score - (len(issues) * penalty_per_issue))
    
    return {
        "hallucination_score": score,
        "hallucination_issues": issues,
    }


def _fallback_end_to_end_evaluation(
    trace: Trace,
    basic_checks: dict[str, Any], 
    start_time: float
) -> dict[str, Any]:
    """
    Fallback heuristic evaluation when LLM judge fails.
    
    Uses simple rules to provide basic end-to-end scoring.
    """
    # Use heuristic scores from basic checks
    goal_completion_score = basic_checks.get("goal_completion_heuristic", 5.0)
    efficiency_score = basic_checks.get("efficiency_heuristic", 5.0)
    
    # Try deterministic hallucination check
    hallucination_check = _check_hallucinations(trace)
    hallucination_score = hallucination_check["hallucination_score"]
    
    # Combine issues
    all_issues = basic_checks["issues"].copy()
    all_issues.extend(hallucination_check["hallucination_issues"])
    all_issues.append("LLM evaluation failed, used heuristic scoring")
    
    # Conservative pass determination
    overall_pass = (goal_completion_score >= 7.0 and 
                   hallucination_score >= 7.0 and 
                   not basic_checks["critical_failure"])
    
    return {
        "goal_completion_score": goal_completion_score,
        "efficiency_score": efficiency_score,
        "hallucination_score": hallucination_score,
        "step_count": trace.total_steps,
        "issues": all_issues,
        "pass": overall_pass,
        "evaluation_time_ms": (time.time() - start_time) * 1000,
        "evaluation_method": "fallback_heuristic",
    }