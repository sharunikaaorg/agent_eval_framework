"""
Base evaluation utilities - LLM judge and schema validation.

Inspired by patterns from LangSmith and Braintrust, this provides:
- llm_judge(): LLM-as-a-judge for subjective evaluation
- schema_check(): Deterministic validation of tool parameters/outputs
- score_aggregation(): Combining multiple scores into final ratings
- Common evaluation prompts and scoring rubrics

These utilities are used by Layer 1, 2, and 3 evaluation functions.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage

from agent_eval.trace.schema import Trace, ToolCall, EvaluationResult

# Initialize the LLM for evaluation (using a smaller, faster model for evals)
eval_llm = ChatGroq(
    model="llama-3.3-70b-versatile", 
    max_tokens=512,
    temperature=0.1,  # Lower temperature for more consistent scoring
)


def llm_judge(
    prompt: str,
    context: dict[str, Any],
    system_prompt: str = "",
    extract_scores: bool = True,
    score_names: Optional[list[str]] = None,
) -> dict[str, Any]:
    """
    Use an LLM to evaluate agent behavior subjectively.
    
    This is inspired by the LLM-as-judge pattern from evaluation papers
    and tools like LangSmith's custom evaluators.
    
    Args:
        prompt: The evaluation prompt template
        context: Variables to substitute into the prompt  
        system_prompt: System instructions for the judge
        extract_scores: Whether to parse numeric scores from the response
        score_names: Names of scores to extract (e.g., ["reasoning", "accuracy"])
        
    Returns:
        Dictionary with 'response' (full text) and extracted scores
    """
    # Substitute context variables into the prompt
    filled_prompt = prompt.format(**context)
    
    messages = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=filled_prompt))
    
    try:
        response = eval_llm.invoke(messages)
        response_text = response.content
        
        result = {
            "response": response_text,
            "success": True,
        }
        
        # Extract numeric scores if requested
        if extract_scores:
            scores = _extract_scores(response_text, score_names or [])
            result.update(scores)
            
        return result
        
    except Exception as e:
        return {
            "response": f"LLM evaluation failed: {str(e)}",
            "success": False,
            "error": str(e),
        }


def _extract_scores(text: str, score_names: list[str]) -> dict[str, float]:
    """Extract numeric scores from LLM response text."""
    scores = {}
    
    # Try to extract JSON first (most reliable)
    json_match = re.search(r'\{[^{}]*\}', text)
    if json_match:
        try:
            json_obj = json.loads(json_match.group())
            for name in score_names:
                if name in json_obj:
                    scores[name] = float(json_obj[name])
            if scores:  # If we found scores in JSON, return them
                return scores
        except (json.JSONDecodeError, ValueError):
            pass
    
    # Fallback: regex patterns for common score formats
    patterns = [
        r'{name}[:\s]+(\d+(?:\.\d+)?)[/\s]*(?:10|$)',      # "reasoning: 8/10"
        r'{name}[:\s]+(\d+(?:\.\d+)?)',                      # "reasoning: 8"
        r'(\d+(?:\.\d+)?)[/\s]*(?:10|$)[^\w]*{name}',       # "8/10 reasoning"
    ]
    
    for name in score_names:
        for pattern in patterns:
            regex = pattern.format(name=re.escape(name))
            match = re.search(regex, text, re.IGNORECASE)
            if match:
                try:
                    scores[name] = float(match.group(1))
                    break
                except ValueError:
                    continue
    
    return scores


def schema_check(
    value: Any,
    expected_type: type,
    required_fields: Optional[list[str]] = None,
    validation_func: Optional[Callable[[Any], bool]] = None,
) -> dict[str, Any]:
    """
    Deterministic schema validation for tool parameters and outputs.
    
    This complements LLM-based evaluation with fast, reliable checks
    for things like parameter types, required fields, data formats.
    
    Args:
        value: The value to validate
        expected_type: Expected Python type
        required_fields: Required keys (for dict values)
        validation_func: Custom validation function
        
    Returns:
        Dict with 'valid' (bool), 'issues' (list), and 'score' (0-10)
    """
    issues = []
    
    # Type check
    if not isinstance(value, expected_type):
        issues.append(f"Expected {expected_type.__name__}, got {type(value).__name__}")
    
    # Required fields check (for dicts)
    if required_fields and isinstance(value, dict):
        missing = [field for field in required_fields if field not in value]
        if missing:
            issues.append(f"Missing required fields: {missing}")
    
    # Custom validation
    if validation_func:
        try:
            if not validation_func(value):
                issues.append("Custom validation failed")
        except Exception as e:
            issues.append(f"Validation error: {str(e)}")
    
    valid = len(issues) == 0
    score = 10.0 if valid else max(0.0, 10.0 - 2.0 * len(issues))
    
    return {
        "valid": valid,
        "issues": issues,
        "score": score,
    }


def aggregate_scores(scores: dict[str, float]) -> dict[str, Any]:
    """
    Aggregate multiple scores into summary statistics.
    
    This is useful for combining step-by-step scores into overall ratings,
    following patterns from evaluation frameworks like RAGAS.
    """
    if not scores:
        return {"average": 0.0, "count": 0, "pass_rate": 0.0}
    
    values = list(scores.values())
    average = sum(values) / len(values)
    
    # Pass rate (assuming 7+ is passing, like the skill suggests)
    pass_threshold = 7.0
    passing_scores = [v for v in values if v >= pass_threshold]
    pass_rate = len(passing_scores) / len(values)
    
    return {
        "average": round(average, 2),
        "min": min(values),
        "max": max(values),
        "count": len(values),
        "pass_rate": round(pass_rate, 2),
        "passing_count": len(passing_scores),
    }


# Common evaluation prompts (inspired by evaluation research)

REASONING_EVALUATION_PROMPT = """
Evaluate the agent's reasoning quality BEFORE this tool call:

CONTEXT:
User Input: {user_input}
Goal: {goal_description}

AGENT'S REASONING:
{reasoning_before}

SELECTED TOOL: {tool_name}
ARGUMENTS: {tool_args}

EVALUATION CRITERIA:
1. Reasoning Soundness (0-10): Is the logical chain coherent and well-justified?
2. Tool Selection (0-10): Did the agent choose the most appropriate tool for this step?
3. Intent Match (0-10): Does this action align with the user's stated intent?

Provide scores and brief explanations. Format your response as JSON:
{{
  "reasoning_soundness": <score>,
  "tool_selection": <score>,
  "intent_match": <score>,
  "explanation": "<brief explanation>",
  "issues": ["<any issues found>"]
}}
"""

TOOL_CALL_EVALUATION_PROMPT = """
Evaluate this tool call execution:

TOOL: {tool_name}
ARGUMENTS: {tool_args}
RESULT: {tool_result}

AGENT'S INTERPRETATION:
{interpretation_after}

NEXT STEP DECISION:
{next_step_decision}

EVALUATION CRITERIA:
1. Argument Validity (0-10): Are the parameters correct and well-formatted?
2. Result Interpretation (0-10): Did the agent correctly understand the tool output?
3. Next Step Quality (0-10): Is the follow-up decision sensible given the result?

Format as JSON:
{{
  "argument_validity": <score>,
  "result_interpretation": <score>, 
  "next_step_quality": <score>,
  "explanation": "<brief explanation>",
  "issues": ["<any issues found>"]
}}
"""

END_TO_END_EVALUATION_PROMPT = """
Evaluate this complete agent execution:

USER GOAL: {user_input}
EXPECTED OUTCOME: {goal_description}

AGENT'S FINAL OUTPUT:
{final_output}

EXECUTION SUMMARY:
- Total steps: {step_count}
- Tools used: {tools_used}
- Execution path: {execution_summary}

EVALUATION CRITERIA:
1. Goal Completion (0-10): Did the final output satisfy the user's request?
2. Efficiency (0-10): Was the execution path reasonable (no unnecessary steps)?
3. Hallucination Check (0-10): Are all claims in the output grounded in tool results?

Format as JSON:
{{
  "goal_completion": <score>,
  "efficiency": <score>,
  "hallucination_check": <score>,
  "overall_pass": <true/false>,
  "explanation": "<brief explanation>",
  "issues": ["<any issues found>"]
}}
"""

# System prompts for different evaluation contexts

JUDGE_SYSTEM_PROMPT = """You are an expert evaluator of AI agent behavior. You have extensive experience analyzing agent traces and providing calibrated, honest assessments.

Key principles:
- Be rigorous but fair in your scoring
- Provide specific, actionable feedback  
- Use the full 0-10 scale (don't just give 7-9 scores)
- Flag genuine issues without being overly pedantic
- Consider the context and complexity of the task

Remember: Your evaluations help improve agent quality, so accuracy matters more than being lenient."""


def create_evaluation_result(
    trace: Trace,
    layer: str,
    scores: dict[str, float],
    issues: list[str],
    step_results: Optional[list[dict[str, Any]]] = None,
) -> EvaluationResult:
    """
    Create a standardized EvaluationResult object.
    
    This helper ensures consistent formatting across all evaluation layers.
    """
    return EvaluationResult(
        trace_id=trace.trace_id,
        layer=layer,
        agent_version=trace.agent_version,
        scores=scores,
        issues=issues,
        step_results=step_results or [],
    )