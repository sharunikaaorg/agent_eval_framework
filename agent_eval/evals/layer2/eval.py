"""
Layer 2 Evaluation: Tool call parameter validation and result interpretation.

This evaluates the agent's performance AT and AFTER each tool call:
- Were the tool call parameters correct and well-formatted?
- Did the agent correctly interpret the tool result? 
- Was the next-step decision sensible given the tool output?

This catches parameter errors, result misinterpretation, and poor follow-up decisions.
"""
from __future__ import annotations

import json
import time
from typing import Any

from agent_eval.evals.base import (
    llm_judge,
    schema_check,
    aggregate_scores,
    create_evaluation_result,
    TOOL_CALL_EVALUATION_PROMPT,
    JUDGE_SYSTEM_PROMPT,
)
from agent_eval.trace.schema import Trace, EvaluationResult


def eval_layer2(trace: Trace) -> dict[str, Any]:
    """
    Evaluate Layer 2: Tool call execution and result interpretation.
    
    For each tool call in the trace, this evaluates:
    1. Argument validity - are parameters correct and well-formatted?
    2. Result interpretation - did the agent understand the tool output?
    3. Next step quality - was the follow-up decision appropriate?
    
    Returns a dict compatible with the writer.py format expectations.
    """
    start_time = time.time()
    
    tool_calls = trace.get_tool_calls()
    if not tool_calls:
        return {
            "steps": [],
            "arg_validity_score_avg": 10.0,
            "result_interpretation_score_avg": 10.0,
            "next_step_score_avg": 10.0,
            "pass_rate": 1.0,
            "issues": ["No tool calls to evaluate"],
        }
    
    step_results = []
    all_scores = {
        "arg_validity": [],
        "result_interpretation": [],
        "next_step_quality": [],
    }
    
    for i, tool_call in enumerate(tool_calls):
        step_result = _evaluate_tool_call(trace, tool_call, i)
        step_results.append(step_result)
        
        # Collect scores for aggregation
        if step_result["pass"]:
            all_scores["arg_validity"].append(step_result["arg_validity_score"])
            all_scores["result_interpretation"].append(step_result["result_interpretation_score"])
            all_scores["next_step_quality"].append(step_result["next_step_score"])
    
    # Aggregate scores
    arg_stats = aggregate_scores({f"step_{i}": s for i, s in enumerate(all_scores["arg_validity"])})
    interp_stats = aggregate_scores({f"step_{i}": s for i, s in enumerate(all_scores["result_interpretation"])})
    next_step_stats = aggregate_scores({f"step_{i}": s for i, s in enumerate(all_scores["next_step_quality"])})
    
    # Overall pass rate
    total_steps = len(step_results)
    passed_steps = sum(1 for step in step_results if step["pass"])
    overall_pass_rate = passed_steps / total_steps if total_steps > 0 else 0.0
    
    # Collect all issues
    all_issues = []
    for step in step_results:
        all_issues.extend(step.get("issues", []))
    
    return {
        "steps": step_results,
        "arg_validity_score_avg": arg_stats["average"],
        "result_interpretation_score_avg": interp_stats["average"],
        "next_step_score_avg": next_step_stats["average"],
        "pass_rate": overall_pass_rate,
        "issues": all_issues,
        "evaluation_time_ms": (time.time() - start_time) * 1000,
    }


def _evaluate_tool_call(trace: Trace, tool_call: Any, step_index: int) -> dict[str, Any]:
    """Evaluate a single tool call execution."""
    
    # Deterministic parameter validation
    param_validation = _validate_tool_parameters(tool_call)
    
    # Result interpretation validation
    result_validation = _validate_result_interpretation(tool_call)
    
    # If critical validations fail, don't use LLM judge
    if param_validation["score"] < 2 or result_validation["score"] < 2:
        return {
            "step_index": step_index,
            "arg_validity_score": param_validation["score"],
            "result_interpretation_score": result_validation["score"],
            "next_step_score": 0,
            "issues": param_validation["issues"] + result_validation["issues"],
            "pass": False,
            "evaluation_method": "deterministic_only",
        }
    
    # Prepare context for LLM evaluation
    context = {
        "tool_name": tool_call.tool_name,
        "tool_args": json.dumps(tool_call.args, indent=2) if isinstance(tool_call.args, dict) else str(tool_call.args),
        "tool_result": str(tool_call.result),
        "interpretation_after": tool_call.interpretation_after or "No interpretation captured",
        "next_step_decision": tool_call.next_step_decision or "No next step recorded",
    }
    
    # Use LLM judge for comprehensive evaluation
    llm_result = llm_judge(
        prompt=TOOL_CALL_EVALUATION_PROMPT,
        context=context,
        system_prompt=JUDGE_SYSTEM_PROMPT,
        extract_scores=True,
        score_names=["argument_validity", "result_interpretation", "next_step_quality"],
    )
    
    if not llm_result["success"]:
        # Fall back to deterministic scores
        return _fallback_tool_evaluation(tool_call, step_index, param_validation, result_validation)
    
    # Extract scores with fallbacks to deterministic results
    arg_validity_score = llm_result.get("argument_validity", param_validation["score"])
    result_interp_score = llm_result.get("result_interpretation", result_validation["score"])
    next_step_score = llm_result.get("next_step_quality", 5.0)
    
    # Combine deterministic and LLM insights
    combined_issues = []
    combined_issues.extend(param_validation["issues"])
    combined_issues.extend(result_validation["issues"])
    if "issues" in llm_result and llm_result["issues"]:
        combined_issues.extend(llm_result["issues"])
    
    # Pass/fail determination
    pass_threshold = 7.0
    individual_pass = all(score >= pass_threshold for score in [
        arg_validity_score, result_interp_score, next_step_score
    ])
    
    return {
        "step_index": step_index,
        "arg_validity_score": arg_validity_score,
        "result_interpretation_score": result_interp_score,
        "next_step_score": next_step_score,
        "issues": combined_issues,
        "pass": individual_pass,
        "evaluation_method": "hybrid_llm_deterministic",
        "llm_explanation": llm_result.get("explanation", ""),
        "deterministic_param_score": param_validation["score"],
        "deterministic_result_score": result_validation["score"],
    }


def _validate_tool_parameters(tool_call: Any) -> dict[str, Any]:
    """
    Deterministic validation of tool call parameters.
    
    This checks for common parameter issues that don't require LLM judgment:
    - Missing required parameters
    - Type mismatches
    - Invalid formats (dates, URLs, etc.)
    """
    issues = []
    
    # Basic structure check
    if not hasattr(tool_call, 'args') or tool_call.args is None:
        issues.append("Tool call has no arguments")
        return {"score": 0.0, "issues": issues}
    
    args = tool_call.args
    tool_name = getattr(tool_call, 'tool_name', 'unknown')
    
    # Tool-specific validation
    if tool_name == "search_flights":
        issues.extend(_validate_flight_search_args(args))
    elif tool_name == "check_weather":
        issues.extend(_validate_weather_args(args))
    elif tool_name == "get_hotel_prices":
        issues.extend(_validate_hotel_args(args))
    else:
        # Generic validation for unknown tools
        if isinstance(args, dict) and len(args) == 0:
            issues.append("Tool called with empty arguments")
    
    # Score based on number of issues
    base_score = 10.0
    penalty_per_issue = 2.0
    score = max(0.0, base_score - (len(issues) * penalty_per_issue))
    
    return {"score": score, "issues": issues}


def _validate_flight_search_args(args: Any) -> list[str]:
    """Validate flight search parameters."""
    issues = []
    
    if not isinstance(args, dict):
        issues.append("Flight search args must be a dictionary")
        return issues
    
    required_fields = ["origin", "destination", "date"]
    for field in required_fields:
        if field not in args:
            issues.append(f"Missing required field: {field}")
        elif not isinstance(args[field], str) or len(args[field].strip()) < 2:
            issues.append(f"Invalid {field}: must be non-empty string")
    
    # Date format validation (basic)
    if "date" in args and isinstance(args["date"], str):
        date_str = args["date"]
        if not (len(date_str) == 10 and date_str.count("-") == 2):
            issues.append("Date should be in YYYY-MM-DD format")
    
    return issues


def _validate_weather_args(args: Any) -> list[str]:
    """Validate weather check parameters."""
    issues = []
    
    if not isinstance(args, dict):
        issues.append("Weather args must be a dictionary")
        return issues
    
    if "city" not in args:
        issues.append("Missing required field: city")
    elif not isinstance(args["city"], str) or len(args["city"].strip()) < 2:
        issues.append("City must be a non-empty string")
    
    if "date" not in args:
        issues.append("Missing required field: date")
    elif isinstance(args["date"], str):
        date_str = args["date"]
        if not (len(date_str) == 10 and date_str.count("-") == 2):
            issues.append("Date should be in YYYY-MM-DD format")
    
    return issues


def _validate_hotel_args(args: Any) -> list[str]:
    """Validate hotel search parameters."""
    issues = []
    
    if not isinstance(args, dict):
        issues.append("Hotel args must be a dictionary")
        return issues
    
    required_fields = ["city", "check_in", "check_out"]
    for field in required_fields:
        if field not in args:
            issues.append(f"Missing required field: {field}")
        elif not isinstance(args[field], str) or len(args[field].strip()) < 2:
            issues.append(f"Invalid {field}: must be non-empty string")
    
    return issues


def _validate_result_interpretation(tool_call: Any) -> dict[str, Any]:
    """
    Check if the agent's interpretation of the tool result makes sense.
    
    This is largely deterministic - checking for obvious mismatches
    between the tool output and the agent's stated interpretation.
    """
    issues = []
    
    result = getattr(tool_call, 'result', None)
    interpretation = getattr(tool_call, 'interpretation_after', '') or ''
    
    if not result:
        issues.append("Tool call has no result")
        return {"score": 0.0, "issues": issues}
    
    if not interpretation.strip():
        issues.append("Agent provided no interpretation of the tool result")
        return {"score": 3.0, "issues": issues}
    
    # Basic sanity checks
    result_str = str(result).lower()
    interp_str = interpretation.lower()
    
    # Check for JSON parsing awareness
    if result_str.startswith('{') and 'json' not in interp_str and 'flight' not in interp_str and 'hotel' not in interp_str and 'weather' not in interp_str:
        issues.append("Result appears to be JSON but agent didn't acknowledge structured data")
    
    # Check for error acknowledgment
    if ('error' in result_str or 'failed' in result_str) and 'error' not in interp_str and 'fail' not in interp_str:
        issues.append("Tool result contains error but agent didn't acknowledge it")
    
    # Positive signals
    score = 7.0  # Start with good score
    
    if len(interpretation) > 20:  # Agent provided substantial interpretation
        score += 1.0
    
    if any(keyword in interp_str for keyword in ['found', 'shows', 'indicates', 'suggests']):
        score += 1.0  # Agent is actively interpreting, not just restating
        
    # Penalties
    score -= len(issues) * 1.5
    score = max(0.0, min(10.0, score))
    
    return {"score": score, "issues": issues}


def _fallback_tool_evaluation(
    tool_call: Any,
    step_index: int, 
    param_validation: dict[str, Any],
    result_validation: dict[str, Any]
) -> dict[str, Any]:
    """Fallback evaluation when LLM judge fails."""
    
    # Use deterministic scores as baseline
    arg_validity_score = param_validation["score"]
    result_interpretation_score = result_validation["score"]
    
    # Heuristic for next step quality
    next_step_score = 5.0  # Neutral score
    if hasattr(tool_call, 'next_step_decision') and tool_call.next_step_decision:
        if len(tool_call.next_step_decision.strip()) > 5:
            next_step_score = 7.0  # Bonus for having a decision
    
    issues = param_validation["issues"] + result_validation["issues"]
    issues.append("LLM evaluation failed, used deterministic scoring")
    
    return {
        "step_index": step_index,
        "arg_validity_score": arg_validity_score,
        "result_interpretation_score": result_interpretation_score,
        "next_step_score": next_step_score,
        "issues": issues,
        "pass": False,  # Conservative: don't pass on fallback
        "evaluation_method": "fallback_deterministic",
    }