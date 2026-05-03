# Agent Evaluation Framework

A 3-layer evaluation system for AI agents that use tools. Captures structured execution traces and evaluates agent behavior at every step — not just the final output.

---

## Problem Statement

Most AI agent evaluation today is **output-only**: you check whether the agent's final answer is correct and call it a day. This misses the majority of failure modes in tool-using agents:

- **Silent reasoning failures** — the agent picks the right tool by luck, but its reasoning chain is incoherent. The next slightly harder query will break it.
- **Parameter hallucination** — the agent calls `search_flights(origin="NYC")` instead of `search_flights(origin="New York", destination="London", date="2025-12-15")`. The tool returns garbage, and the agent confidently summarizes it.
- **Result misinterpretation** — the tool returns valid JSON, but the agent cherry-picks one field, ignores errors, or invents data that was never in the response.
- **Undetected hallucination** — the final answer looks polished and confident, but contains prices, times, or hotel names that no tool ever returned.
- **No regression tracking** — you improve the prompt, but have no way to know if you broke a previously-passing scenario.

Production teams using LangSmith, Braintrust, and RAGAS have shown that **layered evaluation** catches 3–5× more defects than output-only checks. This framework brings that pattern into a single, self-contained pipeline.

---

## Ideation

The core idea is to split agent evaluation into **three independent layers**, each targeting a different failure class:

| Layer | What It Evaluates | Why It Matters |
|-------|-------------------|----------------|
| **L1 — Pre-Tool-Call Reasoning** | Was the thinking sound *before* the agent acted? Did it pick the right tool? Does the action match the user's intent? | Catches planning errors before they cascade into execution failures. |
| **L2 — Tool Call Execution** | Were parameters correct? Did the agent interpret the tool's response accurately? Was the follow-up decision sensible? | Catches data-handling bugs that output-only evals miss entirely. |
| **L3 — End-to-End Goal Completion** | Did the final output satisfy the user? Was the path efficient? Are all claims grounded in tool results? | The user-facing quality check — includes hallucination detection. |

Each layer uses a **hybrid evaluation strategy**:
1. **Deterministic checks** (schema validation, parameter format, loop detection) run first — fast and reliable.
2. **LLM-as-judge** (Groq `llama-3.3-70b-versatile`, temperature 0.1) handles subjective criteria — reasoning quality, interpretation accuracy, goal satisfaction.
3. **Heuristic fallback** kicks in if the LLM judge is unavailable, so the pipeline never breaks.

Results are versioned per agent release, stored as JSONL datasets, and fed into:
- **Markdown reports** with version-over-version comparison and trend analysis
- **A web dashboard** (Flask + vanilla JS) for interactive trace exploration
- **CI/CD quality gates** that block deployment when pass rates drop below thresholds

Two evaluation backends are supported:
- `direct` — calls each layer's eval function sequentially (fast, good for CI)
- `crew` — runs a CrewAI sequential crew of 3 specialized eval agents (richer feedback, slower)

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        USER / CI PIPELINE                          │
│                                                                     │
│   python -m agent_eval.run_eval --version v2 --inputs inputs.json  │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                      AGENT EXECUTION LAYER                          │
│                                                                      │
│  ┌──────────────┐    ┌───────────────────┐    ┌──────────────────┐  │
│  │  Task Agent   │───▶│  LangChain Tools   │───▶│  Tool Results    │  │
│  │ (LangGraph)   │    │  search_flights    │    │  (JSON stubs)    │  │
│  │              │    │  check_weather     │    │                  │  │
│  │  Groq LLM    │    │  get_hotel_prices  │    │                  │  │
│  └──────┬───────┘    └───────────────────┘    └──────────────────┘  │
│         │                                                            │
│         ▼                                                            │
│  ┌──────────────────────────────────────────┐                       │
│  │  Trace Extraction (lc_callback.py)        │                       │
│  │  Walks LangGraph message history:         │                       │
│  │  HumanMsg → AIMsg(tool_calls) → ToolMsg   │                       │
│  │  → ... → AIMsg(final)                     │                       │
│  │  Builds: Trace → TraceStep → ToolCall     │                       │
│  └──────────────────┬───────────────────────┘                       │
└─────────────────────┼────────────────────────────────────────────────┘
                      │
                      ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     TRACE STORAGE LAYER                              │
│                                                                      │
│  ┌────────────────────────────────────────────────────────────────┐  │
│  │  SQLite (traces.db)                                            │  │
│  │  ┌─────────────┐  Indexed by: agent_version, created_at       │  │
│  │  │ traces      │  Full Trace JSON stored in `data` column     │  │
│  │  └─────────────┘                                               │  │
│  │  ┌─────────────┐                                               │  │
│  │  │ eval_results│  Linked by trace_id + layer                  │  │
│  │  └─────────────┘                                               │  │
│  └────────────────────────────────────────────────────────────────┘  │
└──────────────────────────┬───────────────────────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     EVALUATION LAYER                                 │
│                                                                      │
│         ┌──────────────────────────────────────────┐                │
│         │          backend = "direct"               │                │
│         │                                          │                │
│         │  ┌─────────┐ ┌─────────┐ ┌─────────┐   │                │
│         │  │ L1 Eval │ │ L2 Eval │ │ L3 Eval │   │                │
│         │  │reasoning│ │tool call│ │end-to-  │   │                │
│         │  │quality  │ │validity │ │end goal │   │                │
│         │  └────┬────┘ └────┬────┘ └────┬────┘   │                │
│         │       │           │           │         │                │
│         │       ▼           ▼           ▼         │                │
│         │  schema_check + llm_judge + fallback    │                │
│         └──────────────────┬───────────────────────┘                │
│                            │                                        │
│         ┌──────────────────┴───────────────────────┐                │
│         │          backend = "crew"                 │                │
│         │                                          │                │
│         │  CrewAI Sequential Crew                  │                │
│         │  Agent 1 (L1) → Agent 2 (L2) → Agent 3  │                │
│         │  Each agent has get_tool_calls &          │                │
│         │  get_trace_summary tools                  │                │
│         └──────────────────┬───────────────────────┘                │
│                            │                                        │
└────────────────────────────┼────────────────────────────────────────┘
                             │
                             ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     OUTPUT LAYER                                     │
│                                                                      │
│  ┌─────────────────┐  ┌─────────────────┐  ┌────────────────────┐  │
│  │ Versioned JSONL  │  │ Markdown Report  │  │  CI/CD Gate        │  │
│  │ dataset/         │  │ dashboard/       │  │  cicd/gate.py      │  │
│  │ dataset_{ver}.   │  │ report.md        │  │                    │  │
│  │ jsonl            │  │                  │  │  exit 0 = pass     │  │
│  │                  │  │ Version compare  │  │  exit 1 = fail     │  │
│  │ One line per     │  │ Trend analysis   │  │                    │  │
│  │ trace + all      │  │ Issue breakdown  │  │  Thresholds:       │  │
│  │ layer scores     │  │                  │  │  L1 ≥ 70%          │  │
│  └─────────────────┘  └─────────────────┘  │  L2 ≥ 70%          │  │
│                                             │  L3 ≥ 70%          │  │
│  ┌─────────────────────────────────────┐   │  Regression ≤ 10%   │  │
│  │ Web Dashboard (trace_backend.py)    │   └────────────────────┘  │
│  │ Flask API + HTML/CSS/JS frontend    │                            │
│  │ Interactive trace explorer           │                            │
│  │ Score visualizations                 │                            │
│  └─────────────────────────────────────┘                            │
└──────────────────────────────────────────────────────────────────────┘
```


---

## Orchestration Flow

A single evaluation run follows this sequence:

```
1. CLI invocation
   python -m agent_eval.run_eval --version agent_v2 --inputs inputs.json --backend direct

2. For each input scenario in the JSON file:

   a. AGENT EXECUTION
      run_travel_agent(user_input, goal, version)
        → LangGraph react agent invokes tools as needed
        → Message history: Human → AI(tool_calls) → Tool(result) → … → AI(final)

   b. TRACE EXTRACTION
      build_trace_from_messages(messages)
        → Walks the message list
        → Pairs each AIMessage.tool_calls with its ToolMessage result
        → Captures reasoning_before, interpretation_after, next_step_decision
        → Produces a Trace object with ordered TraceSteps

   c. TRACE PERSISTENCE
      save_trace(trace)
        → Serializes the full Trace as JSON
        → INSERT OR REPLACE into SQLite traces table
        → Indexed by agent_version and created_at

   d. 3-LAYER EVALUATION (backend = "direct")
      eval_layer1(trace)  →  per-step reasoning scores
      eval_layer2(trace)  →  per-step tool call scores
      eval_layer3(trace)  →  holistic goal/efficiency/hallucination scores

      Each layer internally:
        i.   schema_check()   — deterministic validation (fast, reliable)
        ii.  llm_judge()      — LLM-as-judge via Groq (subjective criteria)
        iii. fallback          — heuristic scoring if LLM is unavailable

   d′. 3-LAYER EVALUATION (backend = "crew")
      run_eval_crew(trace)
        → Builds a CrewAI sequential crew with 3 agents
        → Each agent has tools: get_tool_calls, get_trace_summary
        → L1 Agent → L2 Agent (sees L1 output) → L3 Agent (sees L1+L2)
        → Parses JSON output from each agent's final answer

   e. DATASET WRITE
      append_to_dataset(trace, backend)
        → Combines trace metadata + L1/L2/L3 scores into one dict
        → Appends as a single JSON line to dataset_{version}.jsonl

   f. OVERALL PASS/FAIL
      overall_pass = L1 pass_rate ≥ 0.7
                   AND L2 pass_rate ≥ 0.7
                   AND L3 pass = True

3. After all scenarios:
   generate_report()
     → Reads all versioned JSONL datasets
     → Computes per-version metrics, cross-version trends
     → Writes a Markdown report to agent_eval/dashboard/report.md
```

### Evaluation Strategy Per Layer

**Layer 1 — Pre-Tool-Call Reasoning** (`evals/layer1/eval.py`)
- Iterates over every `ToolCall` in the trace
- Runs `schema_check` on tool arguments (must be non-empty dict)
- Sends reasoning_before + tool_name + args to `llm_judge` with the `REASONING_EVALUATION_PROMPT`
- Extracts three scores: `reasoning_soundness`, `tool_selection`, `intent_match` (0–10 each)
- A step passes if all three scores ≥ 7.0
- Falls back to heuristic scoring (bonus for having reasoning text, penalty for empty args)

**Layer 2 — Tool Call Execution** (`evals/layer2/eval.py`)
- Iterates over every `ToolCall` in the trace
- Runs tool-specific parameter validation (e.g., `search_flights` requires origin, destination, date in YYYY-MM-DD)
- Validates result interpretation (checks if agent acknowledged JSON structure, errors)
- Sends tool_args + result + interpretation + next_step to `llm_judge` with the `TOOL_CALL_EVALUATION_PROMPT`
- Extracts: `argument_validity`, `result_interpretation`, `next_step_quality` (0–10 each)
- Combines deterministic and LLM scores; falls back to deterministic-only if LLM fails

**Layer 3 — End-to-End Goal Completion** (`evals/layer3/eval.py`)
- Runs basic checks first: non-empty output, reasonable step count (≤ 20), tool success rate, loop detection
- Builds an execution summary string (e.g., `Step 1: search_flights(origin=NYC, …) → Step 2: check_weather(…)`)
- Sends full context to `llm_judge` with the `END_TO_END_EVALUATION_PROMPT`
- Extracts: `goal_completion`, `efficiency`, `hallucination_check` (0–10 each)
- Passes only if `goal_completion ≥ 7` AND `hallucination_check ≥ 7`
- Fallback includes a deterministic hallucination detector (regex for prices/times not in tool results)

---

## Implementation Details

### Project Structure

```
agent_eval_framework/
├── agent_eval/                    # Core Python package
│   ├── __init__.py
│   ├── run_eval.py                # CLI entry point — orchestrates the full pipeline
│   │
│   ├── agent/                     # Agent execution + trace extraction
│   │   ├── task_agent.py          # LangGraph travel agent with 3 stub tools
│   │   ├── lc_callback.py         # Converts LangGraph messages → Trace objects
│   │   └── crew.py                # CrewAI 3-agent evaluation crew
│   │
│   ├── trace/                     # Data model + persistence
│   │   ├── schema.py              # Pydantic models: Trace, TraceStep, ToolCall, EvaluationResult
│   │   └── store.py               # SQLite storage: TraceStore, EvaluationStore
│   │
│   ├── evals/                     # 3-layer evaluation engine
│   │   ├── base.py                # Shared utilities: llm_judge(), schema_check(), prompts
│   │   ├── layer1/eval.py         # L1: pre-tool-call reasoning quality
│   │   ├── layer2/eval.py         # L2: tool parameter + result interpretation
│   │   └── layer3/eval.py         # L3: end-to-end goal completion + hallucination
│   │
│   ├── dataset/                   # Versioned evaluation datasets
│   │   └── writer.py              # Builds dataset entries, appends to JSONL files
│   │
│   ├── dashboard/                 # Reporting
│   │   └── report.py              # Generates Markdown reports with version comparison
│   │
│   └── cicd/                      # Deployment quality gates
│       └── gate.py                # QualityGate class + CLI for CI/CD integration
│
├── trace_backend.py               # Flask web API — serves trace data to the dashboard
├── frontend/                      # Web dashboard (HTML/CSS/JS)
│   ├── templates/                 # Jinja2 HTML templates
│   │   ├── dashboard.html
│   │   ├── trace_dashboard.html
│   │   └── unified_dashboard.html
│   └── static/
│       ├── css/                   # Dashboard stylesheets
│       └── js/                    # Dashboard client-side logic
│
├── inputs_v1.json                 # Sample evaluation scenarios (8 travel queries)
└── requirements.txt               # Python dependencies
```

### Trace Data Model

The trace schema (`trace/schema.py`) uses Pydantic models to capture every detail of an agent execution:

- **`Trace`** — the top-level object representing one complete agent run. Contains the user input, final output, agent version, timing metadata, and an ordered list of `TraceStep` objects. Computed fields track `total_steps`, `successful_tool_calls`, and `failed_tool_calls`. Includes export methods for LangSmith and Braintrust compatibility.

- **`TraceStep`** — one step in the execution. Most steps wrap a `ToolCall`; the final step is the agent's response (`is_final=True`). Each step carries a timestamp and a `step_type` tag.

- **`ToolCall`** — a single tool invocation. Stores the tool name, arguments dict, raw result, and three reasoning hooks: `reasoning_before` (the agent's chain-of-thought before calling), `interpretation_after` (how the agent read the result), and `next_step_decision` (what it chose to do next). Also tracks timing and error state.

- **`EvaluationResult`** — standardized output from any evaluation layer. Contains a scores dict (0–10 scale), pass/fail flag, issue list, free-text feedback, and optional per-step breakdowns.

### Trace Extraction

`lc_callback.py` converts LangGraph's message history into the `Trace` schema:

1. Indexes all `ToolMessage` objects by their `tool_call_id` for O(1) lookup.
2. Walks every `AIMessage` — if it contains `tool_calls`, pairs each call with its corresponding `ToolMessage` result.
3. The `AIMessage.content` before a tool call becomes `reasoning_before`.
4. The final `AIMessage` (no tool calls) becomes the `final_output` and is backfilled as `interpretation_after` on the last tool step.
5. Appends a terminal `TraceStep` with `is_final=True`.

### Storage Layer

`store.py` provides two SQLite-backed stores:

- **`TraceStore`** — persists full `Trace` objects as JSON in a `data` column, with indexed columns for `agent_version` and `created_at` to support fast filtering. Supports pagination, stats aggregation, deletion by version or date, and export to JSONL / LangSmith / Braintrust formats.

- **`EvaluationStore`** — stores `EvaluationResult` objects linked to traces by `trace_id` + `layer`, with a uniqueness constraint so re-evaluation overwrites previous results.

Both stores auto-create their tables and indexes on first use.

### Evaluation Engine

**Base utilities** (`evals/base.py`):
- `llm_judge()` — sends a prompt + context to Groq's `llama-3.3-70b-versatile` (temperature 0.1) and extracts numeric scores from the response. Tries JSON parsing first, then falls back to regex patterns like `score_name: 8/10`.
- `schema_check()` — deterministic type/field/custom validation returning a 0–10 score.
- Three prompt templates (`REASONING_EVALUATION_PROMPT`, `TOOL_CALL_EVALUATION_PROMPT`, `END_TO_END_EVALUATION_PROMPT`) define the scoring rubrics sent to the LLM judge.

**Layer evaluators** each follow the same pattern: iterate over tool calls → run deterministic checks → call `llm_judge` → merge scores → fall back to heuristics on failure. Layer 2 adds tool-specific validators for `search_flights`, `check_weather`, and `get_hotel_prices`. Layer 3 adds a deterministic hallucination detector that regex-matches prices and times in the final output against tool results.

### CrewAI Backend

`crew.py` wraps the same 3-layer evaluation in a CrewAI sequential crew:
- Three `Agent` objects (L1 Evaluator, L2 Evaluator, L3 Evaluator), each with a specialized role, goal, and backstory.
- Two `@crewai_tool` functions (`get_tool_calls`, `get_trace_summary`) are bound to the trace instance and given to every agent.
- Three `Task` objects define the expected JSON output schema. L2's task receives L1's output as context; L3 receives both.
- The crew runs sequentially (`Process.sequential`), and each agent's raw JSON output is parsed into the same dict format used by the direct backend.

### Dataset Writer

`writer.py` is the bridge between evaluation and persistence:
1. Calls the chosen backend (direct or crew) to get L1/L2/L3 results.
2. Computes `overall_pass` from the three layer results.
3. Appends a single JSON line to `dataset_{agent_version}.jsonl`.

Each line contains the full trace metadata, all three layers' scores, and the overall pass/fail — making the JSONL file a self-contained evaluation record.

### Report Generator

`report.py` reads all versioned JSONL datasets and produces a Markdown report with:
- Executive summary (best/worst version, key metrics table)
- Version comparison table with performance trend indicators
- Per-version detailed breakdown (layer scores, pass rates, top issues)
- Cross-version trend analysis with regression detection and recommendations

### CI/CD Quality Gate

`gate.py` provides a `QualityGate` class with configurable thresholds:

| Check | Default Threshold |
|-------|-------------------|
| L1 pass rate | ≥ 70% |
| L2 pass rate | ≥ 70% |
| L3 pass rate | ≥ 70% |
| Overall pass rate | ≥ 70% |
| Regression vs previous version | ≤ 10% drop |
| Minimum evaluation count | ≥ 5 traces |

The CLI exits with code 0 (pass) or 1 (fail), making it directly usable in CI pipelines.

### Web Dashboard

`trace_backend.py` is a Flask application that serves:
- A REST API reading from the JSONL datasets and SQLite stores
- Three HTML dashboard views (basic, trace-focused, unified) via Jinja2 templates
- Static CSS/JS assets for interactive trace exploration and score visualization

---

## API Reference

### CLI — `run_eval.py`

```bash
python -m agent_eval.run_eval --version <agent_version> --inputs <path> [--backend direct|crew]
```

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `--version` | No | `agent_v1` | Agent version tag (used for dataset filenames and comparison) |
| `--inputs` | Yes | — | Path to JSON file with evaluation scenarios |
| `--backend` | No | `direct` | `direct` for fast sequential evals, `crew` for CrewAI multi-agent evals |

**Input file format** (`inputs_v1.json`):
```json
[
  {
    "user_input": "Find me a flight from New York to London on 2025-12-15",
    "goal_description": "Return available flights with prices and departure times"
  }
]
```

### CLI — `cicd/gate.py`

```bash
python -m agent_eval.cicd.gate --version <agent_version> [options]
```

| Argument | Default | Description |
|----------|---------|-------------|
| `--version` | *(required)* | Agent version to evaluate |
| `--l1_pass_rate` | `0.7` | Minimum L1 pass rate |
| `--l2_pass_rate` | `0.7` | Minimum L2 pass rate |
| `--l3_pass_rate` | `0.7` | Minimum L3 pass rate |
| `--overall_pass_rate` | `0.7` | Minimum overall pass rate |
| `--min_evaluations` | `5` | Minimum number of traces required |
| `--allow_regression` | `0.1` | Max allowed regression vs previous version |
| `--quiet` | `false` | Suppress output |

Exit code: `0` = pass, `1` = fail.

### Python — Core Functions

**Agent execution:**
```python
from agent_eval.agent.task_agent import run_travel_agent

final_output, trace = run_travel_agent(
    user_input="Find flights from NYC to London on 2025-12-15",
    goal_description="Return flights with prices",
    agent_version="agent_v2",
)
```

**Trace extraction (from raw LangGraph messages):**
```python
from agent_eval.agent.lc_callback import build_trace_from_messages

trace = build_trace_from_messages(
    messages=result["messages"],
    user_input="...",
    goal_description="...",
    agent_version="agent_v2",
)
```

**Direct evaluation:**
```python
from agent_eval.evals.layer1.eval import eval_layer1
from agent_eval.evals.layer2.eval import eval_layer2
from agent_eval.evals.layer3.eval import eval_layer3

l1_result = eval_layer1(trace)  # dict with steps, pass_rate, scores
l2_result = eval_layer2(trace)  # dict with steps, pass_rate, scores
l3_result = eval_layer3(trace)  # dict with goal_completion_score, pass, etc.
```

**CrewAI evaluation:**
```python
from agent_eval.agent.crew import run_eval_crew

scores = run_eval_crew(trace)  # {"layer1": {...}, "layer2": {...}, "layer3": {...}}
```

**Dataset writing:**
```python
from agent_eval.dataset.writer import append_to_dataset

entry = append_to_dataset(trace, backend="direct")
# entry["overall_pass"] → True/False
```

**Trace storage:**
```python
from agent_eval.trace.store import save_trace, load_trace, load_traces

save_trace(trace)
trace = load_trace("trace-uuid")
all_traces = load_traces(agent_version="agent_v2")
```

**Quality gate (programmatic):**
```python
from agent_eval.cicd.gate import QualityGate

gate = QualityGate(l1_pass_rate_threshold=0.8)
result = gate.evaluate_version("agent_v2")
# result["overall_pass"] → True/False
# result["checks"], result["feedback"], result["metrics"]
```

**Report generation:**
```python
from agent_eval.dashboard.report import generate_report

report_path = generate_report()  # writes to agent_eval/dashboard/report.md
```

### Web Dashboard API — `trace_backend.py`

Start the server:
```bash
python trace_backend.py
```

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Trace dashboard UI |
| `/unified` | GET | Unified dashboard UI |
| `/api/traces` | GET | List all traces with scores |
| `/api/trace/<trace_id>` | GET | Detailed trace with steps and evaluations |

### Evaluation Output Schemas

**Layer 1 result:**
```json
{
  "steps": [{"step_index": 0, "reasoning_score": 8.0, "tool_selection_score": 9.0, "intent_match_score": 8.5, "pass": true}],
  "reasoning_score_avg": 8.0,
  "tool_selection_score_avg": 9.0,
  "intent_match_score_avg": 8.5,
  "pass_rate": 1.0,
  "issues": []
}
```

**Layer 2 result:**
```json
{
  "steps": [{"step_index": 0, "arg_validity_score": 9.0, "result_interpretation_score": 7.5, "next_step_score": 8.0, "pass": true}],
  "arg_validity_score_avg": 9.0,
  "result_interpretation_score_avg": 7.5,
  "next_step_score_avg": 8.0,
  "pass_rate": 1.0,
  "issues": []
}
```

**Layer 3 result:**
```json
{
  "goal_completion_score": 8.5,
  "efficiency_score": 9.0,
  "hallucination_score": 8.0,
  "step_count": 3,
  "pass": true,
  "issues": []
}
```

---

## Getting Started

```bash
# Install dependencies
pip install -r requirements.txt

# Set your Groq API key
export GROQ_API_KEY="your-key-here"

# Run evaluation on sample inputs
python -m agent_eval.run_eval --version agent_v1 --inputs inputs_v1.json

# Check quality gate
python -m agent_eval.cicd.gate --version agent_v1

# Launch web dashboard
python trace_backend.py
```
