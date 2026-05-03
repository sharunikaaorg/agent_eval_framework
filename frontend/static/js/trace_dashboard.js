// Agent Trace Evaluation Dashboard JavaScript

class TraceDashboard {
    constructor() {
        this.selectedTraceId = null;
        this.traces = [];
        this.filters = {
            agentVersion: '',
            datasetVersion: '',
            status: ''
        };
        
        this.init();
    }

    async init() {
        this.bindEvents();
        await this.loadTraces();
        this.updateTraceList();
        this.updateStats();
    }

    bindEvents() {
        // Filter changes
        document.getElementById('agent-version-filter').addEventListener('change', (e) => {
            this.filters.agentVersion = e.target.value;
            this.updateTraceList();
        });

        document.getElementById('dataset-version-filter').addEventListener('change', (e) => {
            this.filters.datasetVersion = e.target.value;
            this.updateTraceList();
        });

        document.getElementById('status-filter').addEventListener('change', (e) => {
            this.filters.status = e.target.value;
            this.updateTraceList();
        });

        // Run agent button
        document.getElementById('run-agent-btn').addEventListener('click', () => {
            this.showRunAgentModal();
        });

        // Modal close buttons
        document.getElementById('close-overview').addEventListener('click', () => {
            this.closeModal('overview-modal');
        });

        document.getElementById('close-run-agent').addEventListener('click', () => {
            this.closeModal('run-agent-modal');
        });

        // Execute agent button
        document.getElementById('execute-agent-btn').addEventListener('click', () => {
            this.executeAgent();
        });

        // Close modals when clicking outside
        window.addEventListener('click', (event) => {
            if (event.target.classList.contains('modal')) {
                event.target.style.display = 'none';
            }
        });
    }

    async loadTraces() {
        try {
            // Load traces from the API
            const response = await fetch('/api/traces');
            const data = await response.json();
            
            if (data.success) {
                this.traces = data.traces;
                this.populateFilters();
            } else {
                console.error('Failed to load traces:', data.error);
                this.traces = [];
            }
        } catch (error) {
            console.error('Error loading traces:', error);
            this.traces = [];
        }
    }

    populateFilters() {
        // Get unique agent versions
        const agentVersions = [...new Set(this.traces.map(t => t.agent_version))];
        const agentSelect = document.getElementById('agent-version-filter');
        agentSelect.innerHTML = '<option value="">All Agent Versions</option>';
        agentVersions.forEach(version => {
            agentSelect.innerHTML += `<option value="${version}">${version}</option>`;
        });

        // Get unique dataset versions
        const datasetVersions = [...new Set(this.traces.map(t => t.dataset_version || 'dataset_v1'))];
        const datasetSelect = document.getElementById('dataset-version-filter');
        datasetSelect.innerHTML = '<option value="">All Dataset Versions</option>';
        datasetVersions.forEach(version => {
            datasetSelect.innerHTML += `<option value="${version}">${version}</option>`;
        });
    }

    updateTraceList() {
        const traceList = document.getElementById('trace-list');
        const filteredTraces = this.getFilteredTraces();

        if (filteredTraces.length === 0) {
            traceList.innerHTML = '<div class="loading">No traces found</div>';
            return;
        }

        traceList.innerHTML = filteredTraces.map(trace => `
            <div class="trace-item ${trace.trace_id === this.selectedTraceId ? 'selected' : ''}" 
                 onclick="window.traceDashboard.selectTrace('${trace.trace_id}')">
                <div class="trace-header">
                    <span class="trace-id">${trace.trace_id.substring(0, 8)}</span>
                    <span class="trace-status ${trace.overall_status}">${trace.overall_status}</span>
                </div>
                <div class="trace-query">${trace.user_query}</div>
                <div class="trace-meta">
                    <span>${trace.agent_version}</span>
                    <span>${trace.latency}ms</span>
                </div>
            </div>
        `).join('');
    }

    getFilteredTraces() {
        return this.traces.filter(trace => {
            if (this.filters.agentVersion && trace.agent_version !== this.filters.agentVersion) {
                return false;
            }
            if (this.filters.datasetVersion && (trace.dataset_version || 'dataset_v1') !== this.filters.datasetVersion) {
                return false;
            }
            if (this.filters.status && trace.overall_status !== this.filters.status) {
                return false;
            }
            return true;
        });
    }

    updateStats() {
        const filteredTraces = this.getFilteredTraces();
        const totalTraces = filteredTraces.length;
        const passedTraces = filteredTraces.filter(t => t.overall_status === 'pass').length;
        const passRate = totalTraces > 0 ? Math.round((passedTraces / totalTraces) * 100) : 0;

        document.getElementById('total-traces').textContent = totalTraces;
        document.getElementById('pass-rate').textContent = `${passRate}%`;
    }

    async selectTrace(traceId) {
        this.selectedTraceId = traceId;
        this.updateTraceList(); // Update selection highlight

        try {
            // Load detailed trace data
            const response = await fetch(`/api/trace/${traceId}`);
            const data = await response.json();

            if (data.success) {
                this.displayTraceDetails(data.trace);
            } else {
                console.error('Failed to load trace details:', data.error);
            }
        } catch (error) {
            console.error('Error loading trace details:', error);
        }
    }

    displayTraceDetails(trace) {
        // Update trace info
        document.getElementById('trace-info').textContent = 
            `${trace.agent_version} • ${trace.dataset_version || 'dataset_v1'} • ${trace.latency}ms`;

        // Show sections
        document.getElementById('input-output-section').style.display = 'block';
        document.getElementById('timeline-section').style.display = 'block';
        document.getElementById('steps-section').style.display = 'block';

        // Display input/output
        document.getElementById('user-query').textContent = trace.user_query;
        document.getElementById('final-answer').textContent = trace.final_output.summary || trace.final_output;

        // Display timeline
        this.displayTimeline(trace.steps);

        // Display execution steps
        this.displayExecutionSteps(trace.steps);

        // Display evaluation results
        this.displayEvaluationResults(trace.evaluations);

        // Display metadata
        this.displayMetadata(trace);

        // Update overall status
        const overallStatus = document.getElementById('overall-status');
        overallStatus.innerHTML = `<span class="status-badge ${trace.overall_status}">${trace.overall_status.toUpperCase()}</span>`;
    }

    displayTimeline(steps) {
        const timeline = document.getElementById('tool-timeline');
        
        timeline.innerHTML = steps.map((step, index) => `
            <div class="timeline-step">
                <div class="step-header">
                    <span class="step-title">🔧 ${step.tool_name}</span>
                    <span class="step-duration">${step.duration || '~'}ms</span>
                </div>
                ${step.reasoning ? `<div class="step-reasoning">${step.reasoning}</div>` : ''}
                <div class="step-content">
                    <div class="tool-args">${JSON.stringify(step.tool_args, null, 2)}</div>
                    <div class="tool-result">${JSON.stringify(step.tool_result, null, 2)}</div>
                </div>
            </div>
        `).join('');
    }

    displayExecutionSteps(steps) {
        const stepsContainer = document.getElementById('execution-steps');
        
        stepsContainer.innerHTML = steps.map((step, index) => `
            <div class="execution-step">
                <h4>Step ${step.step_id}: ${step.tool_name}</h4>
                
                ${step.reasoning ? `
                    <div class="step-section">
                        <strong>🧠 Agent Reasoning:</strong>
                        <div class="reasoning-text">${step.reasoning}</div>
                    </div>
                ` : ''}
                
                <div class="step-section">
                    <strong>📥 Tool Arguments:</strong>
                    <pre class="code-block">${JSON.stringify(step.tool_args, null, 2)}</pre>
                </div>
                
                <div class="step-section">
                    <strong>📤 Tool Result:</strong>
                    <pre class="code-block">${JSON.stringify(step.tool_result, null, 2)}</pre>
                </div>
                
                ${step.interpretation ? `
                    <div class="step-section">
                        <strong>🔍 Result Interpretation:</strong>
                        <div class="interpretation-text">${step.interpretation}</div>
                    </div>
                ` : ''}
            </div>
        `).join('');
    }

    displayEvaluationResults(evaluations) {
        // Layer 1: Before Tool Call
        const l1 = evaluations.layer_1_before_tool_call || {};
        document.getElementById('layer1-score').textContent = l1.sound_reasoning_score ? 
            (l1.sound_reasoning_score * 10).toFixed(1) : '-';
        document.getElementById('layer1-score').className = `layer-score ${l1.sound_reasoning_score >= 0.7 ? 'pass' : 'fail'}`;
        
        document.getElementById('l1-intent').textContent = l1.correct_intent ? '✅' : '❌';
        document.getElementById('l1-intent').className = `value ${l1.correct_intent}`;
        
        document.getElementById('l1-tool-selection').textContent = l1.correct_tool_selected ? '✅' : '❌';
        document.getElementById('l1-tool-selection').className = `value ${l1.correct_tool_selected}`;
        
        document.getElementById('l1-reasoning').textContent = l1.sound_reasoning_score ? 
            (l1.sound_reasoning_score * 10).toFixed(1) : '-';
        
        document.getElementById('l1-feedback').textContent = l1.feedback || 'No feedback available';

        // Layer 2: At & After Tool Call
        const l2 = evaluations.layer_2_at_after_tool_call || {};
        const l2Score = (l2.tool_args_valid && l2.tool_args_correct && l2.result_interpreted_correctly) ? 10 : 5;
        document.getElementById('layer2-score').textContent = l2Score.toFixed(1);
        document.getElementById('layer2-score').className = `layer-score ${l2Score >= 7 ? 'pass' : 'fail'}`;
        
        document.getElementById('l2-args-valid').textContent = l2.tool_args_valid ? '✅' : '❌';
        document.getElementById('l2-args-valid').className = `value ${l2.tool_args_valid}`;
        
        document.getElementById('l2-args-correct').textContent = l2.tool_args_correct ? '✅' : '❌';
        document.getElementById('l2-args-correct').className = `value ${l2.tool_args_correct}`;
        
        document.getElementById('l2-result-interpreted').textContent = l2.result_interpreted_correctly ? '✅' : '❌';
        document.getElementById('l2-result-interpreted').className = `value ${l2.result_interpreted_correctly}`;
        
        document.getElementById('l2-next-step').textContent = l2.next_step_correct ? '✅' : '❌';
        document.getElementById('l2-next-step').className = `value ${l2.next_step_correct}`;
        
        document.getElementById('l2-feedback').textContent = l2.feedback || 'No feedback available';

        // Layer 3: End-to-End
        const l3 = evaluations.layer_3_end_to_end || {};
        const l3Score = l3.efficiency_score ? (l3.efficiency_score * 10) : 0;
        document.getElementById('layer3-score').textContent = l3Score.toFixed(1);
        document.getElementById('layer3-score').className = `layer-score ${l3Score >= 7 ? 'pass' : 'fail'}`;
        
        document.getElementById('l3-task-completed').textContent = l3.task_completed ? '✅' : '❌';
        document.getElementById('l3-task-completed').className = `value ${l3.task_completed}`;
        
        document.getElementById('l3-efficiency').textContent = l3.efficiency_score ? 
            (l3.efficiency_score * 10).toFixed(1) : '-';
        
        document.getElementById('l3-hallucination').textContent = l3.hallucination_score ? 
            (l3.hallucination_score * 10).toFixed(1) : '-';
        
        document.getElementById('l3-final-correct').textContent = l3.final_answer_correct ? '✅' : '❌';
        document.getElementById('l3-final-correct').className = `value ${l3.final_answer_correct}`;
        
        document.getElementById('l3-feedback').textContent = l3.feedback || 'No feedback available';
    }

    displayMetadata(trace) {
        const metadata = document.getElementById('metadata-grid');
        
        metadata.innerHTML = `
            <div class="metadata-item">
                <span class="label">Trace ID:</span>
                <span class="value font-mono">${trace.trace_id}</span>
            </div>
            <div class="metadata-item">
                <span class="label">Agent Version:</span>
                <span class="value">${trace.agent_version}</span>
            </div>
            <div class="metadata-item">
                <span class="label">Dataset Version:</span>
                <span class="value">${trace.dataset_version || 'dataset_v1'}</span>
            </div>
            <div class="metadata-item">
                <span class="label">Latency:</span>
                <span class="value">${trace.latency}ms</span>
            </div>
            <div class="metadata-item">
                <span class="label">Cost:</span>
                <span class="value">$${trace.cost || '0.00'}</span>
            </div>
            <div class="metadata-item">
                <span class="label">Status:</span>
                <span class="value">${trace.status || 'completed'}</span>
            </div>
            <div class="metadata-item">
                <span class="label">Created:</span>
                <span class="value">${new Date(trace.created_at).toLocaleString()}</span>
            </div>
        `;
    }

    showRunAgentModal() {
        document.getElementById('run-agent-modal').style.display = 'block';
    }

    closeModal(modalId) {
        document.getElementById(modalId).style.display = 'none';
    }

    async executeAgent() {
        const userQuery = document.getElementById('agent-input').value.trim();
        const agentVersion = document.getElementById('agent-version-select').value;
        const datasetVersion = document.getElementById('dataset-version-select').value;

        if (!userQuery) {
            alert('Please enter a user query');
            return;
        }

        // Show progress
        document.getElementById('execution-progress').style.display = 'block';
        document.getElementById('execute-agent-btn').disabled = true;

        try {
            const response = await fetch('/api/run_agent', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    user_input: userQuery,
                    agent_version: agentVersion,
                    dataset_version: datasetVersion
                })
            });

            const result = await response.json();

            if (result.success) {
                // Close modal
                this.closeModal('run-agent-modal');
                
                // Reload traces
                await this.loadTraces();
                this.updateTraceList();
                this.updateStats();
                
                // Select the new trace
                if (result.trace_id) {
                    this.selectTrace(result.trace_id);
                }
            } else {
                alert(`Error running agent: ${result.error}`);
            }
        } catch (error) {
            console.error('Error executing agent:', error);
            alert(`Error executing agent: ${error.message}`);
        } finally {
            // Hide progress
            document.getElementById('execution-progress').style.display = 'none';
            document.getElementById('execute-agent-btn').disabled = false;
        }
    }
}

// Initialize dashboard when page loads
document.addEventListener('DOMContentLoaded', () => {
    window.traceDashboard = new TraceDashboard();
});