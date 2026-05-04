"""
LangChain travel agent — the main task agent.

Uses ``langchain.agents.create_agent`` (langgraph-based) which replaces the
deprecated ``AgentExecutor`` + ``create_tool_calling_agent`` combo.

Tracing is extracted from the returned message list after invocation.
"""
from __future__ import annotations

import json
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_groq import ChatGroq

from agent_eval.agent.lc_callback import build_trace_from_messages
from agent_eval.trace.store import save_trace

# ── LLM ─────────────────────────────────────────────────────────────────────
llm = ChatGroq(model="llama-3.3-70b-versatile", max_tokens=1024)

# ── Tools (replace stubs with real implementations) ──────────────────────────
@tool
def search_flights(origin: str, destination: str, date: str) -> str:
    """Search available flights between two cities on a given date (YYYY-MM-DD)."""
    return json.dumps({
        "flights": [
            {"id": "FL123", "price": 450, "dep": "08:00", "arr": "16:30"},
            {"id": "FL456", "price": 380, "dep": "13:00", "arr": "21:30"},
        ]
    })


@tool
def check_weather(city: str, date: str) -> str:
    """Get weather forecast for a city on a given date (YYYY-MM-DD)."""
    return json.dumps({"forecast": "Sunny, 28°C", "wind": "15 km/h", "humidity": "60%"})


@tool
def get_hotel_prices(city: str, check_in: str, check_out: str) -> str:
    """Get hotel prices for a city between check_in and check_out dates."""
    return json.dumps({
        "hotels": [
            {"name": "Grand Hotel", "price_per_night": 120, "rating": 4.5},
            {"name": "Budget Inn", "price_per_night": 55, "rating": 3.8},
        ]
    })


TOOLS = [search_flights, check_weather, get_hotel_prices]

# ── Prompt ───────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are a helpful travel planning assistant.
Use the available tools to answer the user's travel questions accurately.
Think step by step: first identify what information you need, then select
the appropriate tool, then interpret the result before responding."""

# ── Agent (langgraph CompiledStateGraph) ─────────────────────────────────────
agent = create_agent(llm, TOOLS, system_prompt=SYSTEM_PROMPT)


# ── Public entry-point (mirrors original run_travel_agent signature) ──────────
def run_travel_agent(
    user_input: str,
    goal_description: str = "",
    agent_version: str = "agent_v1",
) -> tuple[str, object]:
    """
    Run the LangChain travel agent and return (final_output, trace).

    The trace is built from the langgraph message history and persisted to SQLite.
    """
    result = agent.invoke({"messages": [("human", user_input)]})

    messages = result["messages"]
    final_output = messages[-1].content if messages else ""

    trace = build_trace_from_messages(
        messages=messages,
        user_input=user_input,
        goal_description=goal_description,
        agent_version=agent_version,
    )
    save_trace(trace)
    return final_output, trace
