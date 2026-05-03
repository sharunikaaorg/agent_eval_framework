#!/usr/bin/env python3
"""
Trace-focused backend API for Agent Evaluation Dashboard.

This backend serves the proper trace data structure as specified in the requirements:
- Traces: user request, agent steps, tool calls, tool outputs, timestamps, version tags
- Eval results: layer-1, layer-2, layer-3 scores with pass/fail labels
- Run metadata: agent version, dataset version, latency, cost, error status
"""
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

app = Flask(__name__, template_folder='frontend/templates', static_folder='frontend/static')
app.config['SECRET_KEY'] = 'trace-dashboard-key'
CORS(app)

# Configuration
DATASET_DIR = Path("agent_eval/dataset")
TRACES_DIR = Path("agent_eval/traces")
TRACES_DIR.mkdir(parents=True, exist_ok=True)

# Available agents
AVAILABLE_AGENTS = {
    "demo_agent_v1": "DemoAgentV1",
    "demo_agent_v2": "DemoAgentV2", 
    "web_demo_v3": "WebDemoAgentV3",
}

@app.route('/')
def dashboard():
    """Serve the trace dashboard page."""
    return render_template('trace_dashboard.html')

@app.route('/unified')
def unified_dashboard():
    """Serve the unified dashboard page."""
    return render_template('unified_dashboard.html')

@app.route('/api/traces')
def get_traces():
    """Get all traces with evaluation results."""
    try:
        traces = []
        
        # Load traces from dataset files
        for agent_version in AVAILABLE_AGENTS.keys():
            dataset_file = DATASET_DIR / f"dataset_{agent_version}.jsonl"
            
            if dataset_file.exists():
                with open(dataset_file, 'r') as f:
                    for line in f:
                        if line.strip():
                            entry = json.loads(line)
                            
                            # Convert to frontend-ready trace format
                            trace = {
                                "trace_id": entry.get("trace_id", str(uuid.uuid4())),
                                "agent_version": entry.get("agent_version", agent_version),
                                "dataset_version": entry.get("dataset_version", "dataset_v1"),
                                "user_query": entry.get("user_input", ""),
                                "final_output": entry.get("final_output", ""),
                                "created_at": entry.get("created_at", datetime.now(timezone.utc).isoformat()),
                                "latency": entry.get("execution_time_ms", 0),
                                "cost": entry.get("cost", 0.0),
                                "status": "completed",
                                "overall_status": "pass" if entry.get("overall_pass", False) else "fail",
                                
                                # Evaluation scores for quick display
                                "layer1_score": entry.get("layer1", {}).get("reasoning_score_avg", 0),
                                "layer2_score": entry.get("layer2", {}).get("arg_validity_score_avg", 0),
                                "layer3_score": entry.get("layer3", {}).get("goal_completion_score", 0),
                            }
                            
                            traces.append(trace)
        
        # Sort by creation time (newest first)
        traces.sort(key=lambda x: x["created_at"], reverse=True)
        
        return jsonify({
            "success": True,
            "traces": traces,
            "total": len(traces)
        })
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/trace/<trace_id>')
def get_trace_details(trace_id):
    """Get detailed trace data including steps and evaluations."""
    try:
        # Find the trace in dataset files
        trace_data = None
        
        for agent_version in AVAILABLE_AGENTS.keys():
            dataset_file = DATASET_DIR / f"dataset_{agent_version}.jsonl"
            
            if dataset_file.exists():
                with open(dataset_file, 'r') as f:
                    for line in f:
                        if line.strip():
                            entry = json.loads(line)
                            if entry.get("trace_id") == trace_id:
                                trace_data = entry
                                break
                
                if trace_data:
                    break
        
        if not trace_data:
            return jsonify({"success": False, "error": "Trace not found"})
        
        # Load the actual trace from trace store if available
        try:
            from agent_eval.trace.store import trace_store
            stored_trace = trace_store.load_trace(trace_id)
        except:
            stored_trace = None
        
        # Build the detailed trace response
        trace = {
            "trace_id": trace_id,
            "agent_version": trace_data.get("agent_version", "unknown"),
            "dataset_version": trace_data.get("dataset_version", "dataset_v1"),
            "user_query": trace_data.get("user_input", ""),
            "created_at": trace_data.get("created_at", datetime.now(timezone.utc).isoformat()),
            "latency": trace_data.get("execution_time_ms", 0),
            "cost": trace_data.get("cost", 0.0),
            "status": "completed",
            "overall_status": "pass" if trace_data.get("overall_pass", False) else "fail",
            
            # Final output
            "final_output": {
                "summary": trace_data.get("final_output", ""),
                "raw": trace_data.get("final_output", "")
            },
            
            # Steps from stored trace if available
            "steps": [],
            
            # Evaluation results in the expected format
            "evaluations": {
                "layer_1_before_tool_call": {
                    "correct_intent": True,  # Simplified - would come from actual eval
                    "correct_tool_selected": True,
                    "sound_reasoning_score": trace_data.get("layer1", {}).get("reasoning_score_avg", 0) / 10,
                    "feedback": "Layer 1 evaluation feedback would go here"
                },
                "layer_2_at_after_tool_call": {
                    "tool_args_valid": True,
                    "tool_args_correct": True,
                    "result_interpreted_correctly": True,
                    "next_step_correct": True,
                    "feedback": "Layer 2 evaluation feedback would go here"
                },
                "layer_3_end_to_end": {
                    "task_completed": trace_data.get("overall_pass", False),
                    "efficiency_score": trace_data.get("layer3", {}).get("efficiency_score", 0) / 10 if trace_data.get("layer3", {}).get("efficiency_score") else 0.8,
                    "hallucination_score": 0.0,  # Lower is better for hallucination
                    "final_answer_correct": trace_data.get("overall_pass", False),
                    "feedback": "Layer 3 evaluation feedback would go here"
                }
            }
        }
        
        # Add steps from stored trace if available
        if stored_trace and stored_trace.steps:
            for i, step in enumerate(stored_trace.steps):
                if step.tool_call:
                    trace["steps"].append({
                        "step_id": i + 1,
                        "tool_name": step.tool_call.tool_name,
                        "tool_args": step.tool_call.args,
                        "tool_result": step.tool_call.result,
                        "reasoning": step.tool_call.reasoning_before,
                        "interpretation": step.tool_call.interpretation_after,
                        "duration": step.tool_call.duration_ms,
                        "success": step.tool_call.success,
                        "error": step.tool_call.error
                    })
        else:
            # Create mock steps for demo purposes
            if "flight" in trace["user_query"].lower():
                trace["steps"] = [
                    {
                        "step_id": 1,
                        "tool_name": "search_flights",
                        "tool_args": {
                            "origin": "NYC",
                            "destination": "London", 
                            "date": "2025-12-01"
                        },
                        "tool_result": {
                            "flights_found": 3,
                            "results": [
                                {"flight_no": "BA178", "price": 520, "departure": "18:40"},
                                {"flight_no": "VS004", "price": 485, "departure": "14:20"},
                                {"flight_no": "AA100", "price": 610, "departure": "09:15"}
                            ]
                        },
                        "reasoning": "User wants flights from NYC to London. I need to search available flights for the specified date.",
                        "interpretation": "Found 3 flights with different prices and times. BA178 seems like a good option.",
                        "duration": 1200,
                        "success": True,
                        "error": None
                    },
                    {
                        "step_id": 2,
                        "tool_name": "compare_flights",
                        "tool_args": {
                            "flights": ["BA178", "VS004", "AA100"],
                            "sort_by": "price"
                        },
                        "tool_result": {
                            "best_option": {
                                "flight_no": "VS004",
                                "price": 485,
                                "reason": "Best balance of price and timing"
                            }
                        },
                        "reasoning": "Need to compare the flight options and recommend the best one based on price and convenience.",
                        "interpretation": "VS004 offers the best value - not the cheapest but good timing and reasonable price.",
                        "duration": 800,
                        "success": True,
                        "error": None
                    }
                ]
            elif "weather" in trace["user_query"].lower():
                trace["steps"] = [
                    {
                        "step_id": 1,
                        "tool_name": "get_weather",
                        "tool_args": {
                            "location": "Paris",
                            "date": "today"
                        },
                        "tool_result": {
                            "temperature": 18,
                            "condition": "partly cloudy",
                            "humidity": 65,
                            "wind_speed": 12
                        },
                        "reasoning": "User wants current weather for Paris. I'll use the weather API to get current conditions.",
                        "interpretation": "Weather data shows pleasant conditions - 18°C and partly cloudy.",
                        "duration": 600,
                        "success": True,
                        "error": None
                    }
                ]
        
        return jsonify({
            "success": True,
            "trace": trace
        })
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/run_agent', methods=['POST'])
def run_agent():
    """Execute an agent and return the trace with evaluations."""
    try:
        data = request.get_json()
        user_input = data.get('user_input', '')
        agent_version = data.get('agent_version', 'demo_agent_v1')
        dataset_version = data.get('dataset_version', 'dataset_v1')
        
        if not user_input:
            return jsonify({"success": False, "error": "User input is required"})
        
        if agent_version not in AVAILABLE_AGENTS:
            return jsonify({"success": False, "error": f"Unknown agent version: {agent_version}"})
        
        # Lazy import to avoid startup delays
        try:
            if agent_version == "demo_agent_v1":
                from demo_simple_agent import DemoAgentV1
                agent = DemoAgentV1()
            elif agent_version == "demo_agent_v2":
                from demo_simple_agent import DemoAgentV2
                agent = DemoAgentV2()
            elif agent_version == "web_demo_v3":
                from web_demo_agent import WebDemoAgentV3
                agent = WebDemoAgentV3()
            else:
                return jsonify({"success": False, "error": "Agent not available"})
            
            # Run agent and get trace
            output, trace = agent.run(user_input)
            
            # Run evaluations and append to dataset
            from agent_eval.dataset.writer import append_to_dataset
            dataset_entry = append_to_dataset(trace, backend="direct")
            
            # Add dataset version to the entry
            dataset_entry["dataset_version"] = dataset_version
            
            # Update the dataset file with dataset version
            dataset_file = DATASET_DIR / f"dataset_{agent_version}.jsonl"
            
            # Read existing entries
            existing_entries = []
            if dataset_file.exists():
                with open(dataset_file, 'r') as f:
                    for line in f:
                        if line.strip():
                            existing_entries.append(json.loads(line))
            
            # Add new entry
            existing_entries.append(dataset_entry)
            
            # Write back all entries
            with open(dataset_file, 'w') as f:
                for entry in existing_entries:
                    f.write(json.dumps(entry) + '\n')
            
            return jsonify({
                "success": True,
                "trace_id": trace.trace_id,
                "agent_version": agent_version,
                "dataset_version": dataset_version,
                "message": "Agent executed successfully"
            })
            
        except Exception as e:
            return jsonify({"success": False, "error": f"Agent execution failed: {str(e)}"})
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/overview')
def get_overview():
    """Get overview dashboard data."""
    try:
        all_traces = []
        
        # Load all traces
        for agent_version in AVAILABLE_AGENTS.keys():
            dataset_file = DATASET_DIR / f"dataset_{agent_version}.jsonl"
            
            if dataset_file.exists():
                with open(dataset_file, 'r') as f:
                    for line in f:
                        if line.strip():
                            entry = json.loads(line)
                            all_traces.append(entry)
        
        # Calculate overview stats
        total_traces = len(all_traces)
        passed_traces = sum(1 for t in all_traces if t.get("overall_pass", False))
        pass_rate = (passed_traces / total_traces * 100) if total_traces > 0 else 0
        
        avg_latency = sum(t.get("execution_time_ms", 0) for t in all_traces) / total_traces if total_traces > 0 else 0
        avg_cost = sum(t.get("cost", 0) for t in all_traces) / total_traces if total_traces > 0 else 0
        
        # Score trends over time
        score_trends = []
        for i, trace in enumerate(all_traces[-20:]):  # Last 20 traces
            score_trends.append({
                "index": i + 1,
                "layer1": trace.get("layer1", {}).get("reasoning_score_avg", 0),
                "layer2": trace.get("layer2", {}).get("arg_validity_score_avg", 0),
                "layer3": trace.get("layer3", {}).get("goal_completion_score", 0),
                "timestamp": trace.get("created_at", "")
            })
        
        # Version comparison
        version_comparison = []
        for agent_version in AVAILABLE_AGENTS.keys():
            version_traces = [t for t in all_traces if t.get("agent_version") == agent_version]
            if version_traces:
                version_pass_rate = sum(1 for t in version_traces if t.get("overall_pass", False)) / len(version_traces) * 100
                avg_l1 = sum(t.get("layer1", {}).get("reasoning_score_avg", 0) for t in version_traces) / len(version_traces)
                avg_l2 = sum(t.get("layer2", {}).get("arg_validity_score_avg", 0) for t in version_traces) / len(version_traces)
                avg_l3 = sum(t.get("layer3", {}).get("goal_completion_score", 0) for t in version_traces) / len(version_traces)
                
                version_comparison.append({
                    "version": agent_version,
                    "pass_rate": version_pass_rate,
                    "layer1_avg": avg_l1,
                    "layer2_avg": avg_l2,
                    "layer3_avg": avg_l3,
                    "total_traces": len(version_traces)
                })
        
        return jsonify({
            "success": True,
            "overview": {
                "total_traces": total_traces,
                "pass_rate": pass_rate,
                "avg_latency": avg_latency,
                "avg_cost": avg_cost,
                "score_trends": score_trends,
                "version_comparison": version_comparison
            }
        })
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

if __name__ == '__main__':
    print("🚀 Starting Trace-Focused Dashboard...")
    print("✅ GROQ API key loaded" if os.getenv('GROQ_API_KEY') else "⚠️  GROQ API key not found")
    print("🌐 Dashboard available at: http://localhost:5003")
    print("📊 Features:")
    print("  • Trace Explorer - execution from start to finish")
    print("  • Layer Evaluation View - 3-layer breakdown")
    print("  • Dataset Version Comparison")
    print("  • Run Metadata & Performance Tracking")
    print("-" * 50)
    
    app.run(debug=True, host='0.0.0.0', port=5003)