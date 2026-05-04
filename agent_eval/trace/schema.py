"""
Pydantic models for structured agent traces.

Inspired by LangSmith's trace structure but simplified for our 3-layer evaluation.
Each Trace contains multiple TraceSteps, and each step can contain a ToolCall.

Key design principles:
- All timestamps are UTC datetime objects
- Tool results are stored as raw strings/objects (no pre-processing)  
- Reasoning text is captured at specific hooks (before/after tool calls)
- Unique trace_id for linking traces to evaluation results
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    """
    Represents a single tool invocation within an agent trace.
    
    This captures not just the tool name/args/result, but also the agent's
    reasoning before and after the call - critical for Layer 1 and Layer 2 evals.
    """
    tool_name: str
    args: dict[str, Any]
    result: Any  # Tool output (usually string, but could be dict/list)
    
    # Agent reasoning captured at different hooks
    reasoning_before: str = ""        # CoT reasoning BEFORE calling tool
    interpretation_after: str = ""    # How agent interpreted the result  
    next_step_decision: str = ""      # What agent decided to do next
    
    # Timing and metadata
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None
    
    # Error handling
    error: Optional[str] = None
    success: bool = True


class TraceStep(BaseModel):
    """
    One step in the agent execution trace.
    
    Most steps contain a tool_call, but the final step is usually just
    the agent's final response (is_final=True, tool_call=None).
    """
    step_index: int
    tool_call: Optional[ToolCall] = None
    is_final: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
    # Additional step metadata
    step_type: str = "tool_call"  # "tool_call", "final_response", "error"
    step_output: str = ""         # Any additional output from this step


class Trace(BaseModel):
    """
    Complete trace of an agent execution session.
    
    This is the main object that gets stored in the database and passed
    to evaluation functions. Contains all the raw data needed for 3-layer eval.
    """
    # Unique identifiers
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    agent_version: str = "agent_v1"
    
    # User interaction  
    user_input: str
    final_output: str
    goal_description: str = ""  # Optional: what the agent should accomplish
    
    # Execution trace
    steps: list[TraceStep] = Field(default_factory=list)
    
    # Timing and metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    total_duration_ms: Optional[float] = None
    
    # Execution context
    metadata: dict[str, Any] = Field(default_factory=dict)  # Agent config, model, etc.
    
    # Quality indicators (computed)
    total_steps: int = 0
    successful_tool_calls: int = 0  
    failed_tool_calls: int = 0
    
    def model_post_init(self, __context: Any) -> None:
        """Compute derived fields after initialization."""
        self.total_steps = len(self.steps)
        
        tool_calls = [step.tool_call for step in self.steps if step.tool_call]
        self.successful_tool_calls = sum(1 for tc in tool_calls if tc.success)
        self.failed_tool_calls = sum(1 for tc in tool_calls if not tc.success)
        
        if not self.completed_at and self.steps:
            self.completed_at = max(step.timestamp for step in self.steps)
            
    def get_tool_calls(self) -> list[ToolCall]:
        """Return all tool calls in chronological order."""
        return [step.tool_call for step in self.steps if step.tool_call]
    
    def get_step_by_index(self, index: int) -> Optional[TraceStep]:
        """Get a specific step by its index."""
        for step in self.steps:
            if step.step_index == index:
                return step
        return None
        
    def to_langsmith_format(self) -> dict[str, Any]:
        """Convert to LangSmith-like format for compatibility."""
        return {
            "id": self.trace_id,
            "name": f"agent_execution_{self.agent_version}",
            "inputs": {"input": self.user_input},
            "outputs": {"output": self.final_output},
            "start_time": self.created_at.isoformat() if self.created_at else None,
            "end_time": self.completed_at.isoformat() if self.completed_at else None,
            "extra": {
                "agent_version": self.agent_version,
                "goal_description": self.goal_description,
                "step_count": self.total_steps,
                "metadata": self.metadata,
            }
        }
        
    def to_braintrust_format(self) -> dict[str, Any]:
        """Convert to Braintrust-like format for compatibility."""
        return {
            "id": self.trace_id,
            "input": self.user_input,
            "expected": self.goal_description,
            "output": self.final_output,
            "metadata": {
                "agent_version": self.agent_version,
                "step_count": self.total_steps,
                "successful_calls": self.successful_tool_calls,
                "failed_calls": self.failed_tool_calls,
                **self.metadata,
            },
            "metrics": {
                "duration_ms": self.total_duration_ms,
                "step_count": self.total_steps,
            },
            "tags": [self.agent_version, f"steps_{self.total_steps}"],
        }


class EvaluationResult(BaseModel):
    """
    Result of evaluating a trace at one layer.
    
    This standardizes the output format across L1/L2/L3 evals,
    making it easy to aggregate scores and generate reports.
    """
    trace_id: str
    layer: str  # "layer1", "layer2", or "layer3"
    agent_version: str
    
    # Core scores (0-10 scale)
    scores: dict[str, float] = Field(default_factory=dict)
    
    # Pass/fail determination
    pass_threshold: float = 7.0
    overall_pass: bool = False
    
    # Detailed feedback
    issues: list[str] = Field(default_factory=list)
    feedback: str = ""
    
    # Timing
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    evaluation_duration_ms: float = 0.0
    
    # Step-by-step results (for L1 and L2)
    step_results: list[dict[str, Any]] = Field(default_factory=list)
    
    def model_post_init(self, __context: Any) -> None:
        """Compute overall pass based on scores."""
        if self.scores:
            avg_score = sum(self.scores.values()) / len(self.scores)
            self.overall_pass = avg_score >= self.pass_threshold


# Type aliases for convenience
TraceDict = dict[str, Any]
EvaluationDict = dict[str, Any]