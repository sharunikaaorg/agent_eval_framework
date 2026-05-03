"""
Layer 1 Evaluation: Pre-tool-call reasoning quality.

This evaluates the agent's reasoning BEFORE each tool call:
- Was the reasoning sound and logical?
- Did the agent select the right tool for the situation?  
- Does the action align with the user's intent?

Key insight: Many agent failures happen at the planning stage, not execution.
Catching reasoning errors early can prevent cascading failures.
"""
from __future__ import annotations

import time
from typing import Any

from agent_eval.evals.base import (
    llm_judge,
    schema_check, 
    aggregate_scores,
    create_evaluation_result,
    REASONING_EVALUATION_PROMPT,
    JUDGE_SYSTEM_PROMPT,
)
from agent_eval.trace.schema import Trace, EvaluationResult


def eval_layer1(trace: Trace) -> dict[str, Any]:
    """
    Evaluate Layer 1: Pre-tool-call reasoning quality.
    
    For each tool call in the trace, this evaluates:
    1. Reasoning soundness - logical coherence of the thought process
    2. Tool selection - appropriateness of chosen tool
    3. Intent match - alignment with user's stated goal
    
    Returns a dict compatible with the writer.py format expectations.
    """
    start_time = time.time()
    
    tool_calls = trace.get_tool_calls()
    if not tool_calls:
        # No tool calls to evaluate
        return {
            "steps": [],
            "reasoning_score_avg": 10.0,  # Perfect score if no tools needed
            "tool_selection_score_avg": 10.0,
            "intent_match_score_avg": 10.0, 
            "pass_rate": 1.0,
            "issues": ["No tool calls to evaluate"],
        }
    
    step_results = []
    all_scores = {
        "reasoning_soundness": [],
        "tool_selection": [], 
        "intent_match": [],
    }
    
    for i, tool_call in enumerate(tool_calls):
        step_result = _evaluate_single_step(trace, tool_call, i)
        step_results.append(step_result)
        
        # Collect scores for aggregation
        if step_result["pass"]:  # Only count scores from successful evaluations
            all_scores["reasoning_soundness"].append(step_result["reasoning_score"])
            all_scores["tool_selection"].append(step_result["tool_selection_score"])
            all_scores["intent_match"].append(step_result["intent_match_score"])
    
    # Aggregate scores across all steps
    reasoning_stats = aggregate_scores({f"step_{i}": s for i, s in enumerate(all_scores["reasoning_soundness"])})
    tool_selection_stats = aggregate_scores({f"step_{i}": s for i, s in enumerate(all_scores["tool_selection"])})
    intent_match_stats = aggregate_scores({f"step_{i}": s for i, s in enumerate(all_scores["intent_match"])})
    
    # Overall pass rate: percentage of steps that passed individual evaluation
    total_steps = len(step_results)
    passed_steps = sum(1 for step in step_results if step["pass"])
    overall_pass_rate = passed_steps / total_steps if total_steps > 0 else 0.0
    
    # Collect all issues from all steps
    all_issues = []
    for step in step_results:
        all_issues.extend(step.get("issues", []))
    
    return {
        "steps": step_results,
        "reasoning_score_avg": reasoning_stats["average"],
        "tool_selection_score_avg": tool_selection_stats["average"], 
        "intent_match_score_avg": intent_match_stats["average"],
        "pass_rate": overall_pass_rate,
        "issues": all_issues,
        "evaluation_time_ms": (time.time() - start_time) * 1000,
    }


def _evaluate_single_step(
    trace: Trace, 
    tool_call: Any, 
    step_index: int
) -> dict[str, Any]:
    """Evaluate a single tool call step."""
    
    # First do some basic schema validation (deterministic)
    schema_result = schema_check(
        tool_call.args,
        expected_type=dict,
        validation_func=lambda args: len(args) > 0,  # Tool should have some arguments
    )
    
    # If basic schema fails badly, don't bother with LLM evaluation
    if not schema_result["valid"] and schema_result["score"] < 3:
        return {
            "step_index": step_index,
            "reasoning_score": 0,
            "tool_selection_score": 0, 
            "intent_match_score": 0,
            "issues": schema_result["issues"] + ["Tool call failed basic validation"],
            "pass": False,
            "evaluation_method": "schema_only",
        }
    
    # Prepare context for LLM evaluation
    context = {
        "user_input": trace.user_input,
        "goal_description": trace.goal_description or "Not specified",
        "reasoning_before": tool_call.reasoning_before or "No reasoning captured",
        "tool_name": tool_call.tool_name,
        "tool_args": str(tool_call.args),
    }
    
    # Use LLM judge for subjective evaluation
    llm_result = llm_judge(
        prompt=REASONING_EVALUATION_PROMPT,
        context=context,
        system_prompt=JUDGE_SYSTEM_PROMPT,
        extract_scores=True,
        score_names=["reasoning_soundness", "tool_selection", "intent_match"],
    )
    
    if not llm_result["success"]:
        # LLM evaluation failed, fall back to heuristics
        return _fallback_evaluation(tool_call, step_index, schema_result)
    
    # Extract scores with fallbacks
    reasoning_score = llm_result.get("reasoning_soundness", 5.0)
    tool_selection_score = llm_result.get("tool_selection", 5.0)  
    intent_match_score = llm_result.get("intent_match", 5.0)
    
    # Determine pass/fail (using 7.0 threshold as suggested in skill)
    individual_pass = all(score >= 7.0 for score in [reasoning_score, tool_selection_score, intent_match_score])
    
    # Extract issues from LLM response
    issues = []
    if "issues" in llm_result:
        issues.extend(llm_result["issues"])
    if schema_result["issues"]:
        issues.extend(schema_result["issues"])
        
    return {
        "step_index": step_index,
        "reasoning_score": reasoning_score,
        "tool_selection_score": tool_selection_score,
        "intent_match_score": intent_match_score,
        "issues": issues,
        "pass": individual_pass,
        "evaluation_method": "llm_judge",
        "llm_explanation": llm_result.get("explanation", ""),
    }


def _fallback_evaluation(
    tool_call: Any, 
    step_index: int,
    schema_result: dict[str, Any]
) -> dict[str, Any]:
    """
    Fallback heuristic evaluation when LLM judge fails.
    
    This uses simple rules to provide basic scoring, ensuring the
    evaluation pipeline doesn't break if the LLM is unavailable.
    """
    # Base scores on schema validation
    base_score = max(3.0, schema_result["score"] * 0.7)  # Scale down schema score
    
    # Heuristic adjustments
    reasoning_score = base_score
    tool_selection_score = base_score
    intent_match_score = base_score
    
    # Bonus points for having reasoning text
    if tool_call.reasoning_before and len(tool_call.reasoning_before.strip()) > 10:
        reasoning_score = min(10.0, reasoning_score + 2.0)
    
    # Penalty for empty arguments (suggests poor planning)
    if not tool_call.args or len(tool_call.args) == 0:
        tool_selection_score = max(0.0, tool_selection_score - 3.0)
    
    issues = schema_result["issues"] + ["LLM evaluation failed, used heuristic scoring"]
    
    return {
        "step_index": step_index,
        "reasoning_score": reasoning_score,
        "tool_selection_score": tool_selection_score,
        "intent_match_score": intent_match_score,
        "issues": issues,
        "pass": False,  # Conservative: don't pass on fallback evaluation
        "evaluation_method": "fallback_heuristic",
    }