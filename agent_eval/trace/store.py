"""
SQLite trace storage with query capabilities.

Inspired by LangSmith's trace storage but simplified for local development.
For production, swap the SQLite connection for PostgreSQL via SQLAlchemy.

Key features:
- Automatic schema migration
- Efficient queries by agent_version, date range, trace_id
- JSON serialization for complex trace objects
- Connection pooling and error handling
- Export capabilities for integration with other tools
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .schema import Trace, EvaluationResult

# Database configuration
DB_PATH = Path("agent_eval") / "traces.db"
EVAL_RESULTS_PATH = Path("agent_eval") / "eval_results.db"


class TraceStore:
    """SQLite-based trace storage with query capabilities."""
    
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._ensure_db_exists()
    
    def _ensure_db_exists(self) -> None:
        """Create database and tables if they don't exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        with self._connect() as conn:
            # Traces table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS traces (
                    trace_id TEXT PRIMARY KEY,
                    agent_version TEXT NOT NULL,
                    user_input TEXT NOT NULL,
                    final_output TEXT NOT NULL,
                    goal_description TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    total_steps INTEGER,
                    successful_tool_calls INTEGER,
                    failed_tool_calls INTEGER,
                    data TEXT NOT NULL,  -- Full JSON serialized trace
                    metadata TEXT        -- Additional metadata as JSON
                )
            """)
            
            # Create indexes for common queries
            conn.execute("CREATE INDEX IF NOT EXISTS idx_agent_version ON traces(agent_version)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_created_at ON traces(created_at)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_total_steps ON traces(total_steps)")
            
            conn.commit()
    
    def _connect(self) -> sqlite3.Connection:
        """Get a database connection with proper settings."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row  # Enable dict-like access
        return conn
    
    def save_trace(self, trace: Trace) -> None:
        """Save a trace to the database."""
        with self._connect() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO traces 
                (trace_id, agent_version, user_input, final_output, goal_description,
                 created_at, completed_at, total_steps, successful_tool_calls, 
                 failed_tool_calls, data, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trace.trace_id,
                trace.agent_version,
                trace.user_input,
                trace.final_output,
                trace.goal_description,
                trace.created_at.isoformat() if trace.created_at else None,
                trace.completed_at.isoformat() if trace.completed_at else None,
                trace.total_steps,
                trace.successful_tool_calls,
                trace.failed_tool_calls,
                trace.model_dump_json(),
                json.dumps(trace.metadata),
            ))
            conn.commit()
    
    def load_trace(self, trace_id: str) -> Optional[Trace]:
        """Load a single trace by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM traces WHERE trace_id = ?", 
                (trace_id,)
            ).fetchone()
            
            if row:
                return Trace.model_validate_json(row["data"])
            return None
    
    def load_traces(
        self,
        agent_version: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        order_by: str = "created_at DESC",
    ) -> list[Trace]:
        """Load multiple traces with filtering and pagination."""
        query = "SELECT data FROM traces"
        params: list[Any] = []
        
        if agent_version:
            query += " WHERE agent_version = ?"
            params.append(agent_version)
        
        query += f" ORDER BY {order_by}"
        
        if limit:
            query += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])
        
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            
        return [Trace.model_validate_json(row["data"]) for row in rows]
    
    def get_trace_stats(
        self, 
        agent_version: Optional[str] = None
    ) -> dict[str, Any]:
        """Get aggregated statistics for traces."""
        query = """
            SELECT 
                COUNT(*) as total_traces,
                AVG(total_steps) as avg_steps,
                AVG(successful_tool_calls) as avg_successful_calls,
                AVG(failed_tool_calls) as avg_failed_calls,
                MIN(created_at) as earliest_trace,
                MAX(created_at) as latest_trace
            FROM traces
        """
        params: list[Any] = []
        
        if agent_version:
            query += " WHERE agent_version = ?"
            params.append(agent_version)
        
        with self._connect() as conn:
            row = conn.execute(query, params).fetchone()
            
        return dict(row) if row else {}
    
    def get_agent_versions(self) -> list[str]:
        """Get all unique agent versions in the database."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT agent_version FROM traces ORDER BY agent_version"
            ).fetchall()
            
        return [row["agent_version"] for row in rows]
    
    def delete_traces(
        self, 
        agent_version: Optional[str] = None,
        older_than: Optional[datetime] = None
    ) -> int:
        """Delete traces matching criteria. Returns number of deleted traces."""
        query = "DELETE FROM traces WHERE 1=1"
        params: list[Any] = []
        
        if agent_version:
            query += " AND agent_version = ?"
            params.append(agent_version)
            
        if older_than:
            query += " AND created_at < ?"
            params.append(older_than.isoformat())
        
        with self._connect() as conn:
            cursor = conn.execute(query, params)
            deleted_count = cursor.rowcount
            conn.commit()
            
        return deleted_count
    
    def export_traces(
        self,
        format: str = "jsonl",
        agent_version: Optional[str] = None,
        output_file: Optional[Path] = None,
    ) -> Path:
        """Export traces to a file in the specified format."""
        traces = self.load_traces(agent_version=agent_version)
        
        if not output_file:
            version_suffix = f"_{agent_version}" if agent_version else ""
            output_file = Path(f"traces_export{version_suffix}.{format}")
        
        if format == "jsonl":
            with open(output_file, "w") as f:
                for trace in traces:
                    f.write(trace.model_dump_json() + "\n")
        elif format == "langsmith":
            with open(output_file, "w") as f:
                for trace in traces:
                    f.write(json.dumps(trace.to_langsmith_format()) + "\n")
        elif format == "braintrust":
            with open(output_file, "w") as f:
                for trace in traces:
                    f.write(json.dumps(trace.to_braintrust_format()) + "\n")
        else:
            raise ValueError(f"Unsupported export format: {format}")
        
        return output_file


class EvaluationStore:
    """Storage for evaluation results linked to traces."""
    
    def __init__(self, db_path: Path = EVAL_RESULTS_PATH) -> None:
        self.db_path = db_path
        self._ensure_db_exists()
    
    def _ensure_db_exists(self) -> None:
        """Create evaluation results table."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS evaluation_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trace_id TEXT NOT NULL,
                    layer TEXT NOT NULL,
                    agent_version TEXT NOT NULL,
                    overall_pass BOOLEAN NOT NULL,
                    evaluated_at TEXT NOT NULL,
                    data TEXT NOT NULL,  -- Full JSON serialized result
                    UNIQUE(trace_id, layer)
                )
            """)
            
            conn.execute("CREATE INDEX IF NOT EXISTS idx_eval_trace_id ON evaluation_results(trace_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_eval_layer ON evaluation_results(layer)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_eval_agent_version ON evaluation_results(agent_version)")
            
            conn.commit()
    
    def _connect(self) -> sqlite3.Connection:
        """Get a database connection."""
        conn = sqlite3.Connection(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn
    
    def save_evaluation(self, result: EvaluationResult) -> None:
        """Save an evaluation result."""
        with self._connect() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO evaluation_results
                (trace_id, layer, agent_version, overall_pass, evaluated_at, data)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                result.trace_id,
                result.layer,
                result.agent_version,
                result.overall_pass,
                result.evaluated_at.isoformat(),
                result.model_dump_json(),
            ))
            conn.commit()
    
    def load_evaluations(
        self,
        trace_id: Optional[str] = None,
        layer: Optional[str] = None,
        agent_version: Optional[str] = None,
    ) -> list[EvaluationResult]:
        """Load evaluation results with filtering."""
        query = "SELECT data FROM evaluation_results WHERE 1=1"
        params: list[Any] = []
        
        if trace_id:
            query += " AND trace_id = ?"
            params.append(trace_id)
        if layer:
            query += " AND layer = ?"
            params.append(layer)
        if agent_version:
            query += " AND agent_version = ?"
            params.append(agent_version)
            
        query += " ORDER BY evaluated_at DESC"
        
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        
        return [EvaluationResult.model_validate_json(row["data"]) for row in rows]


# Global instances (singleton pattern for simplicity)
trace_store = TraceStore()
eval_store = EvaluationStore()

# Convenience functions that mirror the original API
def save_trace(trace: Trace) -> None:
    """Save a trace to the default store."""
    trace_store.save_trace(trace)

def load_traces(agent_version: Optional[str] = None) -> list[Trace]:
    """Load traces from the default store.""" 
    return trace_store.load_traces(agent_version=agent_version)

def load_trace(trace_id: str) -> Optional[Trace]:
    """Load a single trace by ID."""
    return trace_store.load_trace(trace_id)

def get_agent_versions() -> list[str]:
    """Get all agent versions."""
    return trace_store.get_agent_versions()

def save_evaluation(result: EvaluationResult) -> None:
    """Save an evaluation result."""
    eval_store.save_evaluation(result)

def load_evaluations(
    trace_id: Optional[str] = None,
    layer: Optional[str] = None, 
    agent_version: Optional[str] = None,
) -> list[EvaluationResult]:
    """Load evaluation results."""
    return eval_store.load_evaluations(
        trace_id=trace_id,
        layer=layer, 
        agent_version=agent_version
    )