// Unified Dashboard JavaScript
class UnifiedDashboard {
    constructor() {
        this.currentPage = 'overview';
        this.charts = {};
        this.data = {
            traces: [],
            overview: {},
            selectedTrace: null
        };
        this.init();
    }

    init() {
        this.setupNavigation();
        this.setupEventListeners();
        this.loadInitialData();
    }

    setupNavigation() {
        const navItems = document.querySelectorAll('.nav-item');
        navItems.forEach(item => {
            item.addEventListener('click', (e) => {
                const page = item.dataset.page;
                this.switchPage(page);
            });
        });
    }

    setupEventListeners() {
        // Refresh button
        document.getElementById('refresh-data').addEventListener('click', () => {
            this.loadInitialData();
        });

        // Run agent form
        const runForm = document.getElementById('run-agent-form');
        if (runForm) {
            runForm.addEventListener('submit', (e) => {
                e.preventDefault();
                this.runAgent();
            });
        }

        // Search functionality
        const searchInput = document.getElementById('global-search');
        if (searchInput) {
            searchInput.addEventListener('input', (e) => {
                this.filterTraces(e.target.value);
            });
        }

        // Filters
        ['agent-filter', 'status-filter', 'date-filter'].forEach(filterId => {
            const filter = document.getElementById(filterId);
            if (filter) {
                filter.addEventListener('change', () => this.applyFilters());
            }
        });
    }

    switchPage(page) {
        // Update navigation
        document.querySelectorAll('.nav-item').forEach(item => {
            item.classList.remove('active');
        });
        document.querySelector(`[data-page="${page}"]`).classList.add('active');

        // Update page content
        document.querySelectorAll('.page').forEach(p => {
            p.style.display = 'none';
        });
        document.getElementById(`${page}-page`).style.display = 'block';

        // Update header
        const titles = {
            'overview': { title: 'Overview', subtitle: 'System performance and metrics' },
            'traces': { title: 'Traces', subtitle: 'Execution history and details' },
            'evaluations': { title: 'Evaluations', subtitle: 'Layer-by-layer analysis' },
            'versions': { title: 'Versions', subtitle: 'Agent comparison and performance' },
            'run-agent': { title: 'Run Agent', subtitle: 'Execute new agent queries' }
        };

        document.getElementById('page-title').textContent = titles[page].title;
        document.getElementById('page-subtitle').textContent = titles[page].subtitle;

        this.currentPage = page;

        // Load page-specific data
        if (page === 'overview') {
            this.loadOverviewData();
        } else if (page === 'traces') {
            this.loadTracesData();
        } else if (page === 'versions') {
            this.loadVersionsData();
        }
    }

    async loadInitialData() {
        this.showLoading(true);
        try {
            await Promise.all([
                this.loadOverviewData(),
                this.loadTracesData()
            ]);
        } catch (error) {
            console.error('Error loading data:', error);
        } finally {
            this.showLoading(false);
        }
    }

    async loadOverviewData() {
        try {
            const response = await fetch('/api/overview');
            const result = await response.json();
            
            if (result.success) {
                this.data.overview = result.overview;
                this.updateOverviewStats();
                this.updateOverviewCharts();
                this.updateRecentActivity();
            }
        } catch (error) {
            console.error('Error loading overview:', error);
        }
    }

    async loadTracesData() {
        try {
            const response = await fetch('/api/traces');
            const result = await response.json();
            
            if (result.success) {
                this.data.traces = result.traces;
                this.updateTracesTable();
                this.updateFilters();
            }
        } catch (error) {
            console.error('Error loading traces:', error);
        }
    }

    async loadVersionsData() {
        if (!this.data.overview.version_comparison) {
            await this.loadOverviewData();
        }
        this.updateVersionCards();
        this.updateVersionChart();
    }

    updateOverviewStats() {
        const overview = this.data.overview;
        document.getElementById('total-traces').textContent = overview.total_traces || 0;
        document.getElementById('pass-rate').textContent = `${Math.round(overview.pass_rate || 0)}%`;
        document.getElementById('avg-latency').textContent = `${Math.round(overview.avg_latency || 0)}ms`;
        document.getElementById('avg-cost').textContent = `$${(overview.avg_cost || 0).toFixed(3)}`;
    }

    updateOverviewCharts() {
        this.createTrendsChart();
        this.createComparisonChart();
    }

    createTrendsChart() {
        const ctx = document.getElementById('trends-chart');
        if (!ctx || !this.data.overview.score_trends) return;

        if (this.charts.trends) {
            this.charts.trends.destroy();
        }

        const trends = this.data.overview.score_trends;
        this.charts.trends = new Chart(ctx, {
            type: 'line',
            data: {
                labels: trends.map((_, i) => `Run ${i + 1}`),
                datasets: [
                    {
                        label: 'Layer 1 (Reasoning)',
                        data: trends.map(t => t.layer1),
                        borderColor: '#2563eb',
                        backgroundColor: 'rgba(37, 99, 235, 0.1)',
                        tension: 0.4
                    },
                    {
                        label: 'Layer 2 (Tool Usage)',
                        data: trends.map(t => t.layer2),
                        borderColor: '#10b981',
                        backgroundColor: 'rgba(16, 185, 129, 0.1)',
                        tension: 0.4
                    },
                    {
                        label: 'Layer 3 (End-to-End)',
                        data: trends.map(t => t.layer3),
                        borderColor: '#f59e0b',
                        backgroundColor: 'rgba(245, 158, 11, 0.1)',
                        tension: 0.4
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        beginAtZero: true,
                        max: 10
                    }
                },
                plugins: {
                    legend: {
                        position: 'bottom'
                    }
                }
            }
        });
    }

    createComparisonChart() {
        const ctx = document.getElementById('comparison-chart');
        if (!ctx || !this.data.overview.version_comparison) return;

        if (this.charts.comparison) {
            this.charts.comparison.destroy();
        }

        const versions = this.data.overview.version_comparison;
        this.charts.comparison = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: versions.map(v => v.version.replace('_', ' ').toUpperCase()),
                datasets: [{
                    label: 'Pass Rate (%)',
                    data: versions.map(v => v.pass_rate),
                    backgroundColor: ['#2563eb', '#10b981', '#f59e0b'],
                    borderRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        beginAtZero: true,
                        max: 100
                    }
                },
                plugins: {
                    legend: {
                        display: false
                    }
                }
            }
        });
    }

    updateRecentActivity() {
        const container = document.getElementById('recent-activity');
        if (!container || !this.data.traces) return;

        const recentTraces = this.data.traces.slice(0, 5);
        container.innerHTML = recentTraces.map(trace => `
            <div class="activity-item">
                <div class="activity-icon ${trace.overall_status}">
                    <i class="fas ${trace.overall_status === 'pass' ? 'fa-check' : 'fa-times'}"></i>
                </div>
                <div class="activity-content">
                    <div class="activity-title">${trace.user_query.substring(0, 50)}...</div>
                    <div class="activity-meta">${trace.agent_version} • ${new Date(trace.created_at).toLocaleString()}</div>
                </div>
            </div>
        `).join('');
    }

    updateTracesTable() {
        const tbody = document.getElementById('traces-table-body');
        if (!tbody) return;

        tbody.innerHTML = this.data.traces.map(trace => `
            <tr onclick="dashboard.viewTraceDetails('${trace.trace_id}')">
                <td><span class="trace-id">${trace.trace_id.substring(0, 8)}</span></td>
                <td>${trace.user_query.substring(0, 40)}...</td>
                <td>${trace.agent_version}</td>
                <td><span class="status-badge ${trace.overall_status}">${trace.overall_status}</span></td>
                <td><span class="score-badge ${this.getScoreClass(trace.layer1_score)}">${trace.layer1_score.toFixed(1)}</span></td>
                <td><span class="score-badge ${this.getScoreClass(trace.layer2_score)}">${trace.layer2_score.toFixed(1)}</span></td>
                <td><span class="score-badge ${this.getScoreClass(trace.layer3_score)}">${trace.layer3_score.toFixed(1)}</span></td>
                <td>${trace.latency}ms</td>
                <td><button class="action-btn" onclick="event.stopPropagation(); dashboard.viewTraceDetails('${trace.trace_id}')">View</button></td>
            </tr>
        `).join('');
    }

    updateFilters() {
        const agentFilter = document.getElementById('agent-filter');
        if (agentFilter) {
            const versions = [...new Set(this.data.traces.map(t => t.agent_version))];
            agentFilter.innerHTML = '<option value="">All Versions</option>' + 
                versions.map(v => `<option value="${v}">${v}</option>`).join('');
        }
    }

    updateVersionCards() {
        if (!this.data.overview.version_comparison) return;

        this.data.overview.version_comparison.forEach(version => {
            const versionKey = version.version.replace('demo_agent_v', 'v').replace('web_demo_v', 'v');
            document.getElementById(`${versionKey}-traces`).textContent = version.total_traces;
            document.getElementById(`${versionKey}-pass-rate`).textContent = `${Math.round(version.pass_rate)}%`;
            const avgScore = (version.layer1_avg + version.layer2_avg + version.layer3_avg) / 3;
            document.getElementById(`${versionKey}-avg-score`).textContent = avgScore.toFixed(1);
        });
    }

    updateVersionChart() {
        const ctx = document.getElementById('version-performance-chart');
        if (!ctx || !this.data.overview.version_comparison) return;

        if (this.charts.versionPerformance) {
            this.charts.versionPerformance.destroy();
        }

        const versions = this.data.overview.version_comparison;
        this.charts.versionPerformance = new Chart(ctx, {
            type: 'radar',
            data: {
                labels: ['Pass Rate', 'Layer 1', 'Layer 2', 'Layer 3'],
                datasets: versions.map((version, i) => ({
                    label: version.version.replace('_', ' ').toUpperCase(),
                    data: [
                        version.pass_rate,
                        version.layer1_avg,
                        version.layer2_avg,
                        version.layer3_avg
                    ],
                    borderColor: ['#2563eb', '#10b981', '#f59e0b'][i],
                    backgroundColor: ['rgba(37, 99, 235, 0.1)', 'rgba(16, 185, 129, 0.1)', 'rgba(245, 158, 11, 0.1)'][i]
                }))
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    r: {
                        beginAtZero: true,
                        max: 10
                    }
                }
            }
        });
    }

    async viewTraceDetails(traceId) {
        try {
            const response = await fetch(`/api/trace/${traceId}`);
            const result = await response.json();
            
            if (result.success) {
                this.data.selectedTrace = result.trace;
                this.showTraceModal(result.trace);
                this.updateEvaluationPage(result.trace);
            }
        } catch (error) {
            console.error('Error loading trace details:', error);
        }
    }

    showTraceModal(trace) {
        const modal = document.getElementById('trace-modal');
        const modalTitle = document.getElementById('modal-title');
        const modalBody = document.getElementById('modal-body');

        modalTitle.textContent = `Trace: ${trace.trace_id}`;
        
        modalBody.innerHTML = `
            <div class="trace-details">
                <div class="trace-header">
                    <h4>Query: ${trace.user_query}</h4>
                    <div class="trace-meta">
                        <span>Agent: ${trace.agent_version}</span>
                        <span>Status: <span class="status-badge ${trace.overall_status}">${trace.overall_status}</span></span>
                        <span>Duration: ${trace.latency}ms</span>
                    </div>
                </div>
                
                <div class="trace-steps">
                    <h5>Execution Steps</h5>
                    ${trace.steps.map((step, i) => `
                        <div class="step-item">
                            <div class="step-header">
                                <strong>Step ${step.step_id}: ${step.tool_name}</strong>
                                <span class="step-duration">${step.duration}ms</span>
                            </div>
                            <div class="step-content">
                                <div class="step-reasoning">
                                    <strong>Reasoning:</strong> ${step.reasoning}
                                </div>
                                <div class="step-args">
                                    <strong>Arguments:</strong>
                                    <pre>${JSON.stringify(step.tool_args, null, 2)}</pre>
                                </div>
                                <div class="step-result">
                                    <strong>Result:</strong>
                                    <pre>${JSON.stringify(step.tool_result, null, 2)}</pre>
                                </div>
                            </div>
                        </div>
                    `).join('')}
                </div>
                
                <div class="trace-evaluation">
                    <h5>Evaluation Results</h5>
                    <div class="eval-layers">
                        <div class="eval-layer">
                            <h6>Layer 1: Reasoning</h6>
                            <p>Score: ${(trace.evaluations.layer_1_before_tool_call.sound_reasoning_score * 10).toFixed(1)}/10</p>
                            <p>${trace.evaluations.layer_1_before_tool_call.feedback}</p>
                        </div>
                        <div class="eval-layer">
                            <h6>Layer 2: Tool Usage</h6>
                            <p>Args Valid: ${trace.evaluations.layer_2_at_after_tool_call.tool_args_valid ? 'Yes' : 'No'}</p>
                            <p>${trace.evaluations.layer_2_at_after_tool_call.feedback}</p>
                        </div>
                        <div class="eval-layer">
                            <h6>Layer 3: End-to-End</h6>
                            <p>Completed: ${trace.evaluations.layer_3_end_to_end.task_completed ? 'Yes' : 'No'}</p>
                            <p>Efficiency: ${(trace.evaluations.layer_3_end_to_end.efficiency_score * 10).toFixed(1)}/10</p>
                            <p>${trace.evaluations.layer_3_end_to_end.feedback}</p>
                        </div>
                    </div>
                </div>
            </div>
        `;

        modal.style.display = 'block';
    }

    updateEvaluationPage(trace) {
        const container = document.getElementById('eval-container');
        if (!container) return;

        container.innerHTML = `
            <div class="eval-details">
                <div class="eval-header">
                    <h3>Evaluation: ${trace.trace_id}</h3>
                    <div class="eval-meta">
                        <span>Query: ${trace.user_query}</span>
                        <span>Agent: ${trace.agent_version}</span>
                        <span>Status: <span class="status-badge ${trace.overall_status}">${trace.overall_status}</span></span>
                    </div>
                </div>
                
                <div class="eval-layers-detailed">
                    <div class="layer-card">
                        <div class="layer-header">
                            <h4><i class="fas fa-brain"></i> Layer 1: Before Tool Call</h4>
                            <div class="layer-score ${this.getScoreClass(trace.evaluations.layer_1_before_tool_call.sound_reasoning_score * 10)}">
                                ${(trace.evaluations.layer_1_before_tool_call.sound_reasoning_score * 10).toFixed(1)}/10
                            </div>
                        </div>
                        <div class="layer-content">
                            <div class="eval-metrics">
                                <div class="metric">
                                    <span class="metric-label">Correct Intent:</span>
                                    <span class="metric-value ${trace.evaluations.layer_1_before_tool_call.correct_intent ? 'pass' : 'fail'}">
                                        ${trace.evaluations.layer_1_before_tool_call.correct_intent ? 'Yes' : 'No'}
                                    </span>
                                </div>
                                <div class="metric">
                                    <span class="metric-label">Tool Selection:</span>
                                    <span class="metric-value ${trace.evaluations.layer_1_before_tool_call.correct_tool_selected ? 'pass' : 'fail'}">
                                        ${trace.evaluations.layer_1_before_tool_call.correct_tool_selected ? 'Correct' : 'Incorrect'}
                                    </span>
                                </div>
                            </div>
                            <div class="eval-feedback">
                                <strong>Feedback:</strong>
                                <p>${trace.evaluations.layer_1_before_tool_call.feedback}</p>
                            </div>
                        </div>
                    </div>
                    
                    <div class="layer-card">
                        <div class="layer-header">
                            <h4><i class="fas fa-cogs"></i> Layer 2: At & After Tool Call</h4>
                            <div class="layer-score high">Tool Usage</div>
                        </div>
                        <div class="layer-content">
                            <div class="eval-metrics">
                                <div class="metric">
                                    <span class="metric-label">Args Valid:</span>
                                    <span class="metric-value ${trace.evaluations.layer_2_at_after_tool_call.tool_args_valid ? 'pass' : 'fail'}">
                                        ${trace.evaluations.layer_2_at_after_tool_call.tool_args_valid ? 'Yes' : 'No'}
                                    </span>
                                </div>
                                <div class="metric">
                                    <span class="metric-label">Result Interpreted:</span>
                                    <span class="metric-value ${trace.evaluations.layer_2_at_after_tool_call.result_interpreted_correctly ? 'pass' : 'fail'}">
                                        ${trace.evaluations.layer_2_at_after_tool_call.result_interpreted_correctly ? 'Correctly' : 'Incorrectly'}
                                    </span>
                                </div>
                            </div>
                            <div class="eval-feedback">
                                <strong>Feedback:</strong>
                                <p>${trace.evaluations.layer_2_at_after_tool_call.feedback}</p>
                            </div>
                        </div>
                    </div>
                    
                    <div class="layer-card">
                        <div class="layer-header">
                            <h4><i class="fas fa-flag-checkered"></i> Layer 3: End-to-End</h4>
                            <div class="layer-score ${this.getScoreClass(trace.evaluations.layer_3_end_to_end.efficiency_score * 10)}">
                                ${(trace.evaluations.layer_3_end_to_end.efficiency_score * 10).toFixed(1)}/10
                            </div>
                        </div>
                        <div class="layer-content">
                            <div class="eval-metrics">
                                <div class="metric">
                                    <span class="metric-label">Task Completed:</span>
                                    <span class="metric-value ${trace.evaluations.layer_3_end_to_end.task_completed ? 'pass' : 'fail'}">
                                        ${trace.evaluations.layer_3_end_to_end.task_completed ? 'Yes' : 'No'}
                                    </span>
                                </div>
                                <div class="metric">
                                    <span class="metric-label">Hallucination:</span>
                                    <span class="metric-value ${trace.evaluations.layer_3_end_to_end.hallucination_score < 0.1 ? 'pass' : 'fail'}">
                                        ${trace.evaluations.layer_3_end_to_end.hallucination_score.toFixed(2)}
                                    </span>
                                </div>
                            </div>
                            <div class="eval-feedback">
                                <strong>Feedback:</strong>
                                <p>${trace.evaluations.layer_3_end_to_end.feedback}</p>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        `;
    }

    async runAgent() {
        const query = document.getElementById('agent-query').value;
        const agentVersion = document.getElementById('agent-version').value;
        const datasetVersion = document.getElementById('dataset-version').value;
        
        if (!query.trim()) {
            alert('Please enter a query');
            return;
        }

        const executeBtn = document.getElementById('execute-btn');
        const resultsCard = document.getElementById('execution-results');
        const statusElement = document.getElementById('execution-status');
        
        executeBtn.disabled = true;
        executeBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Running...';
        resultsCard.style.display = 'block';
        statusElement.innerHTML = '<span class="status-badge">Running...</span>';

        try {
            const response = await fetch('/api/run_agent', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    user_input: query,
                    agent_version: agentVersion,
                    dataset_version: datasetVersion
                })
            });

            const result = await response.json();
            
            if (result.success) {
                statusElement.innerHTML = '<span class="status-badge pass">Completed</span>';
                
                // Load the trace details
                await this.viewTraceDetails(result.trace_id);
                
                // Update the results display
                this.displayExecutionResults(result.trace_id);
                
                // Refresh data
                await this.loadInitialData();
            } else {
                statusElement.innerHTML = '<span class="status-badge fail">Failed</span>';
                document.getElementById('agent-response').textContent = `Error: ${result.error}`;
            }
        } catch (error) {
            statusElement.innerHTML = '<span class="status-badge fail">Error</span>';
            document.getElementById('agent-response').textContent = `Error: ${error.message}`;
        } finally {
            executeBtn.disabled = false;
            executeBtn.innerHTML = '<i class="fas fa-play"></i> Execute Agent';
        }
    }

    displayExecutionResults(traceId) {
        if (!this.data.selectedTrace) return;

        const trace = this.data.selectedTrace;
        
        // Agent Response
        document.getElementById('agent-response').textContent = trace.final_output.summary || trace.final_output;
        
        // Tool Timeline
        const timeline = document.getElementById('tool-timeline');
        timeline.innerHTML = trace.steps.map(step => `
            <div class="timeline-item">
                <div class="timeline-header">
                    <div class="timeline-title">${step.tool_name}</div>
                    <div class="timeline-duration">${step.duration}ms</div>
                </div>
                <div class="timeline-content">
                    <div><strong>Reasoning:</strong> ${step.reasoning}</div>
                    <div class="code-block">${JSON.stringify(step.tool_args, null, 2)}</div>
                    <div><strong>Result:</strong></div>
                    <div class="code-block">${JSON.stringify(step.tool_result, null, 2)}</div>
                </div>
            </div>
        `).join('');
        
        // Evaluation Summary
        const evalSummary = document.getElementById('eval-summary');
        evalSummary.innerHTML = `
            <div class="eval-layer">
                <h5>Layer 1</h5>
                <div class="eval-score ${this.getScoreClass(trace.evaluations.layer_1_before_tool_call.sound_reasoning_score * 10)}">
                    ${(trace.evaluations.layer_1_before_tool_call.sound_reasoning_score * 10).toFixed(1)}
                </div>
            </div>
            <div class="eval-layer">
                <h5>Layer 2</h5>
                <div class="eval-score high">
                    ${trace.evaluations.layer_2_at_after_tool_call.tool_args_valid ? 'Pass' : 'Fail'}
                </div>
            </div>
            <div class="eval-layer">
                <h5>Layer 3</h5>
                <div class="eval-score ${this.getScoreClass(trace.evaluations.layer_3_end_to_end.efficiency_score * 10)}">
                    ${(trace.evaluations.layer_3_end_to_end.efficiency_score * 10).toFixed(1)}
                </div>
            </div>
        `;
    }

    getScoreClass(score) {
        if (score >= 8) return 'high';
        if (score >= 6) return 'medium';
        return 'low';
    }

    filterTraces(searchTerm) {
        const rows = document.querySelectorAll('#traces-table-body tr');
        rows.forEach(row => {
            const text = row.textContent.toLowerCase();
            row.style.display = text.includes(searchTerm.toLowerCase()) ? '' : 'none';
        });
    }

    applyFilters() {
        const agentFilter = document.getElementById('agent-filter').value;
        const statusFilter = document.getElementById('status-filter').value;
        const dateFilter = document.getElementById('date-filter').value;
        
        const rows = document.querySelectorAll('#traces-table-body tr');
        rows.forEach(row => {
            let show = true;
            
            if (agentFilter && !row.textContent.includes(agentFilter)) {
                show = false;
            }
            
            if (statusFilter && !row.querySelector('.status-badge').classList.contains(statusFilter)) {
                show = false;
            }
            
            row.style.display = show ? '' : 'none';
        });
    }

    showLoading(show) {
        const overlay = document.getElementById('loading-overlay');
        overlay.style.display = show ? 'flex' : 'none';
    }
}

// Global functions
function closeModal() {
    document.getElementById('trace-modal').style.display = 'none';
}

function switchPage(page) {
    dashboard.switchPage(page);
}

// Initialize dashboard when DOM is loaded
let dashboard;
document.addEventListener('DOMContentLoaded', () => {
    dashboard = new UnifiedDashboard();
});

// Close modal when clicking outside
window.addEventListener('click', (e) => {
    const modal = document.getElementById('trace-modal');
    if (e.target === modal) {
        closeModal();
    }
});