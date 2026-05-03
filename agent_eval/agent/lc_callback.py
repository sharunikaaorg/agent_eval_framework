"""
Trace extraction from langgraph message history.

The ``build_trace_from_messages`` function walks the list of messages
returned by a langgraph agent and converts them into our ``Trace`` schema.

Message flow from langgraph's react agent:
  HumanMessage → AIMessage (with tool_calls) → ToolMessage (result)
  → AIMessage (with tool_calls) → ToolMessage (result) → … → AIMessage (final)

Usage
-----
    result = agent.invoke({"messages": [("human", user_input)]})
    trace = build_trace_from_messages(
        messages=result["messages"],
        user_input=user_input,
        agent_version="agent_v1",
    )
"""
from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, ToolMessage

from agent_eval.trace.schema import Trace, TraceStep, ToolCall


def build_trace_from_messages(
    messages: list,
    user_input: str,
    goal_description: str = "",
    agent_version: str = "agent_v1",
) -> Trace:
    """Build a Trace from a langgraph message list."""
    steps: list[TraceStep] = []
    step_index = 0

    # Index ToolMessage results by tool_call_id for fast lookup
    tool_results: dict[str, str] = {}
    for msg in messages:
        if isinstance(msg, ToolMessage):
            tool_results[msg.tool_call_id] = msg.content

    # Walk AIMessages and pair tool_calls with their ToolMessage results
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue

        if msg.tool_calls:
            reasoning = msg.content or ""
            for tc in msg.tool_calls:
                result = tool_results.get(tc["id"], "")
                steps.append(TraceStep(
                    step_index=step_index,
                    tool_call=ToolCall(
                        tool_name=tc["name"],
                        args=tc["args"],
                        result=result,
                        reasoning_before=reasoning,
                    ),
                ))
                step_index += 1
                reasoning = ""  # only first call gets the reasoning text

    # Final step
    final_output = ""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not msg.tool_calls:
            final_output = msg.content or ""
            # Backfill interpretation on last tool step
            if steps and steps[-1].tool_call:
                steps[-1].tool_call.interpretation_after = final_output
                steps[-1].tool_call.next_step_decision = "end_turn"
            break

    steps.append(TraceStep(step_index=step_index, is_final=True))

    return Trace(
        agent_version=agent_version,
        user_input=user_input,
        steps=steps,
        final_output=final_output,
        goal_description=goal_description,
    )
