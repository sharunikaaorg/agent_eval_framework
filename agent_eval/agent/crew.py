"""
CrewAI evaluation crew — runs L1 → L2 → L3 eval agents as a sequential crew.

Each eval agent is a CrewAI Agent with a specific role and backstory.
The three Tasks map directly to the three eval layers.

Usage
-----
    from agent_eval.agent.crew import run_eval_crew
    scores = run_eval_crew(trace)
"""
from __future__ import annotations

import json
from crewai import Agent, Crew, Process, Task
from crewai.tools import tool as crewai_tool
from langchain_groq import ChatGroq

from agent_eval.trace.schema import Trace

llm = ChatGroq(model="llama-3.3-70b-versatile", max_tokens=1024)

# ── CrewAI tools that expose trace data to agents ────────────────────────────

def _make_trace_tools(trace: Trace):
    """Return crewai tools bound to a specific trace instance."""

    @crewai_tool("get_tool_calls")
    def get_tool_calls() -> str:
        """Return all tool calls in this trace as JSON."""
        calls = []
        for step in trace.steps:
            if step.tool_call:
                tc = step.tool_call
                calls.append({
                    "step_index": step.step_index,
                    "tool_name": tc.tool_name,
                    "args": tc.args,
                    "result": tc.result,
                    "reasoning_before": tc.reasoning_before,
                    "interpretation_after": tc.interpretation_after,
                    "next_step_decision": tc.next_step_decision,
                })
        return json.dumps(calls, indent=2)

    @crewai_tool("get_trace_summary")
    def get_trace_summary() -> str:
        """Return trace metadata and final output."""
        return json.dumps({
            "user_input": trace.user_input,
            "goal_description": trace.goal_description,
            "agent_version": trace.agent_version,
            "step_count": len(trace.steps),
            "final_output": trace.final_output,
        }, indent=2)

    return [get_tool_calls, get_trace_summary]


# ── Agents ────────────────────────────────────────────────────────────────────

def _build_crew(trace: Trace) -> Crew:
    trace_tools = _make_trace_tools(trace)

    # L1 Agent — evaluates reasoning BEFORE tool calls
    l1_agent = Agent(
        role="Layer-1 Pre-Call Evaluator",
        goal=(
            "Score the quality of the agent's reasoning and tool selection BEFORE "
            "each tool call. Check: (1) reasoning soundness, (2) correct tool chosen, "
            "(3) intent understood. Return a JSON object with scores 0-10 and a pass flag."
        ),
        backstory=(
            "You are a senior AI quality engineer specialising in evaluating agent "
            "reasoning chains. You are rigorous, evidence-based, and never inflate scores."
        ),
        tools=trace_tools,
        llm=llm,
        verbose=True,
        allow_delegation=False,
    )

    # L2 Agent — evaluates tool call parameters + result interpretation
    l2_agent = Agent(
        role="Layer-2 Tool-Call Evaluator",
        goal=(
            "Score each tool call: (1) arg validity (were the correct parameters passed?), "
            "(2) result interpretation (did the agent read the result correctly?), "
            "(3) next-step quality (was the follow-up decision sensible?). "
            "Return a JSON object per tool call."
        ),
        backstory=(
            "You are an expert in tool-augmented LLM systems. You catch subtle parameter "
            "errors and hallucinated interpretations that humans often miss."
        ),
        tools=trace_tools,
        llm=llm,
        verbose=True,
        allow_delegation=False,
    )

    # L3 Agent — evaluates end-to-end goal completion
    l3_agent = Agent(
        role="Layer-3 End-to-End Evaluator",
        goal=(
            "Score the full agent run: (1) goal completion (did the final output satisfy "
            "the user's goal?), (2) efficiency (were steps reasonable — no pointless loops?), "
            "(3) hallucination (are claims in the final output grounded in tool results?). "
            "Return a single JSON object."
        ),
        backstory=(
            "You are an LLM-as-judge specialist trained on thousands of agent traces. "
            "You give honest, calibrated scores and clearly list any factual hallucinations."
        ),
        tools=trace_tools,
        llm=llm,
        verbose=True,
        allow_delegation=False,
    )

    # ── Tasks ─────────────────────────────────────────────────────────────────
    JSON_REMINDER = (
        "\n\nIMPORTANT: Your FINAL ANSWER must be a single valid JSON object — "
        "no markdown fences, no extra text before or after the JSON."
    )

    l1_task = Task(
        description=(
            "Use the get_tool_calls tool to retrieve all tool calls in this trace. "
            "For each tool call, evaluate the agent's reasoning and tool selection "
            "BEFORE the call was made. "
            "Return JSON with this exact shape:\n"
            '{"steps": [{"step_index": int, "reasoning_score": 0-10, '
            '"tool_selection_score": 0-10, "intent_match_score": 0-10, '
            '"issues": [...], "pass": bool}], '
            '"reasoning_score_avg": float, "tool_selection_score_avg": float, '
            '"intent_match_score_avg": float, "pass_rate": float}'
            + JSON_REMINDER
        ),
        agent=l1_agent,
        expected_output="JSON object with per-step scores and averages",
    )

    l2_task = Task(
        description=(
            "Use the get_tool_calls tool to retrieve all tool calls. "
            "For each tool call, evaluate arg validity, result interpretation, and "
            "next-step decision quality. "
            "Return JSON with this exact shape:\n"
            '{"steps": [{"step_index": int, "arg_validity_score": 0-10, '
            '"result_interpretation_score": 0-10, "next_step_score": 0-10, '
            '"issues": [...], "pass": bool}], '
            '"arg_validity_score_avg": float, '
            '"result_interpretation_score_avg": float, '
            '"next_step_score_avg": float, "pass_rate": float}'
            + JSON_REMINDER
        ),
        agent=l2_agent,
        expected_output="JSON object with per-step scores and averages",
        context=[l1_task],   # runs after L1; has access to L1 findings
    )

    l3_task = Task(
        description=(
            "Use BOTH get_trace_summary and get_tool_calls tools. "
            "Evaluate the complete agent run holistically. "
            "Return JSON with this exact shape:\n"
            '{"goal_completion_score": 0-10, "efficiency_score": 0-10, '
            '"hallucination_score": 0-10, "step_count": int, '
            '"issues": [...], "pass": bool}'
            "\npass = true when goal_completion >= 7 AND hallucination >= 7"
            + JSON_REMINDER
        ),
        agent=l3_agent,
        expected_output="JSON object with end-to-end scores",
        context=[l1_task, l2_task],
    )

    return Crew(
        agents=[l1_agent, l2_agent, l3_agent],
        tasks=[l1_task, l2_task, l3_task],
        process=Process.sequential,
        verbose=True,
    )


# ── Public entry-point ────────────────────────────────────────────────────────

def run_eval_crew(trace: Trace) -> dict:
    """
    Run the three-layer evaluation crew on a trace.

    Returns a dict with keys: layer1, layer2, layer3
    """
    crew = _build_crew(trace)
    crew_result = crew.kickoff()

    # crew.kickoff() returns a CrewOutput; tasks_output holds each task's result
    def _parse(raw: str) -> dict:
        text = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text, "parse_error": True}

    outputs = crew_result.tasks_output  # list of TaskOutput objects
    return {
        "layer1": _parse(outputs[0].raw if outputs else "{}"),
        "layer2": _parse(outputs[1].raw if len(outputs) > 1 else "{}"),
        "layer3": _parse(outputs[2].raw if len(outputs) > 2 else "{}"),
    }
