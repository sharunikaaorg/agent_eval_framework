// Interactive Agent Evaluation Dashboard JavaScript

class InteractiveEvaluationDashboard {
    constructor() {
        this.baseUrl = '';
        this.chart = null;
        this.data = {
            versions: [],
            comparison: [],
            executionHistory: []
        };
        
        this.init();
    }

    async init() {
        this.bindEvents();
        await this.loadData();
        this.updateUI();
    }

    bindEvents() {
        // Run agent button
        const runBtn = document.getElementById('run-agent-btn');
        if (runBtn) {
            runBtn.addEventListener('click', () => {
                this.runAgent();
            });
        }

        // Refresh button
        const refreshBtn = document.getElementById('refresh-btn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => {
                this.loadData();
            });
        }

        // Modal close
        const closeBtn = document.querySelector('.close');
        if (closeBtn) {
            closeBtn.addEventListener('click', () => {
                this.closeModal();
            });
        }

        // Close modal when clicking outside
        window.addEventListener('click', (event) => {
            const modal = document.getElementById('details-modal');
            if (event.target === modal) {
                this.closeModal();
            }
        });

        // Enter key in input field
        const userInput = document.getElementById('user-input');
        if (userInput) {
            userInput.addEventListener('keypress', (event) => {
                if (event.key === 'Enter') {
                    this.runAgent();
                }
            });
        }
    }

    async runAgent() {
        const userInput = document.getElementById('user-input').value.trim();
        const agentVersion = document.getElementById('agent-select').value;
        
        if (!userInput) {
            alert('Please enter a question or task for the agent.');
            return;
        }

        // Update UI to show loading state
        const runBtn = document.getElementById('run-agent-btn');
        const originalText = runBtn.textContent;
        runBtn.disabled = true;
        runBtn.innerHTML = '<span class="loading"></span> Running...';
        
        this.setStatus('Running agent...', 'loading');
        
        try {
            const response = await fetch('/api/run_agent', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    user_input: userInput,
                    agent_version: agentVersion
                })
            });
            
            const result = await response.json();
            
            if (result.success) {
                this.displayExecutionResults(result);
                this.addToHistory(result);
                this.setStatus('Agent completed successfully', 'healthy');
            } else {
                this.setStatus(`Error: ${result.error}`, 'error');
                alert(`Error running agent: ${result.error}`);
            }
            
        } catch (error) {
            console.error('Error running agent:', error);
            this.setStatus('Error running agent', 'error');
            alert(`Error running agent: ${error.message}`);
        } finally {
            // Reset button
            runBtn.disabled = false;
            runBtn.textContent = originalText;
        }
    }

    displayExecutionResults(result) {
        // Show results section
        const resultsDiv = document.getElementById('execution-results');
        if (resultsDiv) {
            resultsDiv.style.display = 'block';
        }
        
        // Display agent output
        const outputDiv = document.getElementById('agent-output');
        if (outputDiv) {
            outputDiv.innerHTML = `
                <div style="background: white; padding: 15px; border-radius: 4px; border-left: 4px solid #28a745;">
                    <strong>Input:</strong> ${result.user_input}<br><br>
                    <strong>Output:</strong><br>
                    <div style="margin-top: 8px; white-space: pre-wrap;">${result.final_output}</div>
                </div>
            `;
        }
        
        // Display tool calls
        const toolCallsContainer = document.getElementById('tool-calls');
        if (toolCallsContainer) {
            if (result.tool_calls && result.tool_calls.length > 0) {
                toolCallsContainer.innerHTML = result.tool_calls.map((toolCall, index) => `
                    <div class="tool-call">
                        <div class="tool-call-header">
                            🔧 ${toolCall.tool_name} ${toolCall.success ? '✅' : '❌'}
                        </div>
                        <div class="tool-call-details">
                            <strong>Arguments:</strong> ${JSON.stringify(toolCall.args, null, 2)}<br>
                            <strong>Reasoning:</strong> ${toolCall.reasoning_before}<br>
                            <strong>Result:</strong> ${typeof toolCall.result === 'string' ? toolCall.result : JSON.stringify(toolCall.result, null, 2)}<br>
                            ${toolCall.interpretation_after ? `<strong>Interpretation:</strong> ${toolCall.interpretation_after}` : ''}
                            ${toolCall.error ? `<strong>Error:</strong> ${toolCall.error}` : ''}
                        </div>
                    </div>
                `).join('');
            } else {
                toolCallsContainer.innerHTML = '<p style="color: #6c757d; font-style: italic;">No tool calls made</p>';
            }
        }
        
        // Display evaluation results
        this.displayEvaluationResults(result.evaluation_results, result.trace_id);
        
        // Scroll to results
        const resultsSection = document.getElementById('execution-results');
        if (resultsSection) {
            resultsSection.scrollIntoView({ behavior: 'smooth' });
        }
    }

    displayEvaluationResults(evaluationResults, traceId) {
        const tbody = document.getElementById('evaluation-results');
        if (!tbody) return;
        
        const layers = [
            { 
                name: 'Layer 1 (Reasoning)', 
                key: 'layer1', 
                scoreKey: 'reasoning_score_avg',
                passRateKey: 'pass_rate'
            },
            { 
                name: 'Layer 2 (Tool Usage)', 
                key: 'layer2', 
                scoreKey: 'arg_validity_score_avg',
                passRateKey: 'pass_rate'
            },
            { 
                name: 'Layer 3 (Goal Completion)', 
                key: 'layer3', 
                scoreKey: 'goal_completion_score',
                passRateKey: 'pass_rate'
            }
        ];
        
        tbody.innerHTML = layers.map(layer => {
            const layerData = evaluationResults[layer.key] || {};
            const score = layerData[layer.scoreKey] || 0;
            const passRate = layerData[layer.passRateKey] || 0;
            const passed = score >= 7.0;
            
            return `
                <tr class="expandable-row">
                    <td><strong>${layer.name}</strong></td>
                    <td>${score.toFixed(1)}/10</td>
                    <td>${(passRate * 100).toFixed(1)}%</td>
                    <td>
                        <span class="score-badge ${passed ? 'score-pass' : 'score-fail'}">
                            ${passed ? 'PASS' : 'FAIL'}
                        </span>
                    </td>
                    <td>
                        <button onclick="window.dashboard.showEvaluationDetails('${traceId}', '${layer.key}')" 
                                style="background: #007bff; color: white; border: none; padding: 4px 8px; border-radius: 4px; cursor: pointer;">
                            View Details
                        </button>
                    </td>
                </tr>
            `;
        }).join('');
        
        // Add overall result
        const overallPassed = evaluationResults.overall_pass;
        tbody.innerHTML += `
            <tr style="border-top: 2px solid #dee2e6; font-weight: 600;">
                <td><strong>Overall Result</strong></td>
                <td colspan="2">-</td>
                <td>
                    <span class="score-badge ${overallPassed ? 'score-pass' : 'score-fail'}">
                        ${overallPassed ? 'PASS' : 'FAIL'}
                    </span>
                </td>
                <td>
                    <button onclick="window.dashboard.showFullTrace('${traceId}')" 
                            style="background: #28a745; color: white; border: none; padding: 4px 8px; border-radius: 4px; cursor: pointer;">
                        Full Trace
                    </button>
                </td>
            </tr>
        `;
    }

    async showEvaluationDetails(traceId, layer) {
        try {
            const response = await fetch(`/api/evaluation_details/${traceId}`);
            const result = await response.json();
            
            if (result.success) {
                const details = result.details;
                const layerData = details[`${layer}_details`] || {};
                
                const modalContent = `
                    <h2>📊 ${layer.toUpperCase()} Evaluation Details</h2>
                    <p><strong>Trace ID:</strong> ${traceId}</p>
                    <p><strong>User Input:</strong> ${details.user_input}</p>
                    
                    <h3>Evaluation Scores</h3>
                    <div class="json-display">${JSON.stringify(layerData, null, 2)}</div>
                    
                    <h3>Issues Found</h3>
                    ${layerData.issues && layerData.issues.length > 0 ? 
                        `<ul>${layerData.issues.map(issue => `<li>${issue}</li>`).join('')}</ul>` :
                        '<p>No issues found</p>'
                    }
                    
                    <h3>Tool Calls</h3>
                    ${details.tool_calls.map((toolCall, index) => `
                        <div class="trace-step">
                            <div class="step-header">Step ${index + 1}: ${toolCall.tool_name}</div>
                            <div class="reasoning-text">
                                <strong>Reasoning:</strong> ${toolCall.reasoning_before}
                            </div>
                            <div><strong>Arguments:</strong></div>
                            <div class="json-display">${JSON.stringify(toolCall.args, null, 2)}</div>
                            <div><strong>Result:</strong></div>
                            <div class="json-display">${typeof toolCall.result === 'string' ? toolCall.result : JSON.stringify(toolCall.result, null, 2)}</div>
                            ${toolCall.interpretation_after ? `
                                <div class="reasoning-text">
                                    <strong>Interpretation:</strong> ${toolCall.interpretation_after}
                                </div>
                            ` : ''}
                        </div>
                    `).join('')}
                `;
                
                this.showModal(modalContent);
            }
        } catch (error) {
            console.error('Error loading evaluation details:', error);
            alert('Error loading evaluation details');
        }
    }

    async showFullTrace(traceId) {
        try {
            const response = await fetch(`/api/evaluation_details/${traceId}`);
            const result = await response.json();
            
            if (result.success) {
                const details = result.details;
                
                const modalContent = `
                    <h2>🔍 Full Trace Analysis</h2>
                    <p><strong>Trace ID:</strong> ${traceId}</p>
                    <p><strong>Agent Version:</strong> ${details.agent_version}</p>
                    <p><strong>User Input:</strong> ${details.user_input}</p>
                    
                    <h3>Final Output</h3>
                    <div style="background: #f8f9fa; padding: 15px; border-radius: 4px; margin: 10px 0;">
                        ${details.final_output}
                    </div>
                    
                    <h3>Evaluation Summary</h3>
                    <table class="evaluation-table">
                        <tr>
                            <th>Layer</th>
                            <th>Score</th>
                            <th>Status</th>
                        </tr>
                        <tr>
                            <td>Layer 1 (Reasoning)</td>
                            <td>${(details.layer1_details.reasoning_score_avg || 0).toFixed(1)}/10</td>
                            <td><span class="score-badge ${(details.layer1_details.reasoning_score_avg || 0) >= 7 ? 'score-pass' : 'score-fail'}">${(details.layer1_details.reasoning_score_avg || 0) >= 7 ? 'PASS' : 'FAIL'}</span></td>
                        </tr>
                        <tr>
                            <td>Layer 2 (Tool Usage)</td>
                            <td>${(details.layer2_details.arg_validity_score_avg || 0).toFixed(1)}/10</td>
                            <td><span class="score-badge ${(details.layer2_details.arg_validity_score_avg || 0) >= 7 ? 'score-pass' : 'score-fail'}">${(details.layer2_details.arg_validity_score_avg || 0) >= 7 ? 'PASS' : 'FAIL'}</span></td>
                        </tr>
                        <tr>
                            <td>Layer 3 (Goal Completion)</td>
                            <td>${(details.layer3_details.goal_completion_score || 0).toFixed(1)}/10</td>
                            <td><span class="score-badge ${(details.layer3_details.goal_completion_score || 0) >= 7 ? 'score-pass' : 'score-fail'}">${(details.layer3_details.goal_completion_score || 0) >= 7 ? 'PASS' : 'FAIL'}</span></td>
                        </tr>
                    </table>
                    
                    <h3>Complete Execution Trace</h3>
                    <div class="json-display">${JSON.stringify(details.full_trace, null, 2)}</div>
                `;
                
                this.showModal(modalContent);
            }
        } catch (error) {
            console.error('Error loading full trace:', error);
            alert('Error loading full trace');
        }
    }

    addToHistory(result) {
        this.data.executionHistory.unshift(result);
        // Keep only last 10 results
        if (this.data.executionHistory.length > 10) {
            this.data.executionHistory = this.data.executionHistory.slice(0, 10);
        }
        this.updateHistoryDisplay();
    }

    updateHistoryDisplay() {
        const container = document.getElementById('history-container');
        if (!container) return;
        
        if (this.data.executionHistory.length === 0) {
            container.innerHTML = '<p style="color: #6c757d; font-style: italic;">No recent evaluations</p>';
            return;
        }
        
        container.innerHTML = this.data.executionHistory.map(result => {
            const l1Score = result.evaluation_results.layer1?.reasoning_score_avg || 0;
            const l2Score = result.evaluation_results.layer2?.arg_validity_score_avg || 0;
            const l3Score = result.evaluation_results.layer3?.goal_completion_score || 0;
            const overallPass = result.evaluation_results.overall_pass;
            
            return `
                <div class="history-item" onclick="window.dashboard.showFullTrace('${result.trace_id}')">
                    <div class="history-header">
                        <div class="history-input">${result.user_input}</div>
                        <div class="history-meta">
                            ${result.agent_version} • ${result.total_steps} steps • ${result.execution_time}ms
                        </div>
                    </div>
                    <div class="history-scores">
                        <span class="score-badge ${l1Score >= 7 ? 'score-pass' : 'score-fail'}">L1: ${l1Score.toFixed(1)}</span>
                        <span class="score-badge ${l2Score >= 7 ? 'score-pass' : 'score-fail'}">L2: ${l2Score.toFixed(1)}</span>
                        <span class="score-badge ${l3Score >= 7 ? 'score-pass' : 'score-fail'}">L3: ${l3Score.toFixed(1)}</span>
                        <span class="score-badge ${overallPass ? 'score-pass' : 'score-fail'}">${overallPass ? 'PASS' : 'FAIL'}</span>
                    </div>
                </div>
            `;
        }).join('');
    }

    async loadData() {
        try {
            this.setStatus('Loading...', 'loading');
            
            // Load versions data
            const versionsResponse = await fetch('/api/versions');
            const versionsData = await versionsResponse.json();
            
            if (versionsData.success) {
                this.data.versions = versionsData.versions;
            }

            // Load comparison data
            const comparisonResponse = await fetch('/api/comparison');
            const comparisonData = await comparisonResponse.json();
            
            if (comparisonData.success) {
                this.data.comparison = comparisonData.comparison;
            }

            this.setStatus('Ready', 'healthy');
            this.setLastUpdated();
            
        } catch (error) {
            console.error('Error loading data:', error);
            this.setStatus('Error', 'error');
        }
    }

    updateUI() {
        this.updateOverviewCards();
        this.updateVersionsTable();
        this.updateChart();
        this.updateHistoryDisplay();
    }

    updateOverviewCards() {
        const versions = this.data.versions;
        
        // Total versions
        const totalVersionsEl = document.getElementById('total-versions');
        if (totalVersionsEl) {
            totalVersionsEl.textContent = versions.length;
        }
        
        // Total evaluations
        const totalEvaluations = versions.reduce((sum, v) => sum + (v.total_evaluations || 0), 0);
        const totalEvaluationsEl = document.getElementById('total-evaluations');
        if (totalEvaluationsEl) {
            totalEvaluationsEl.textContent = totalEvaluations;
        }
        
        // Best performer
        const bestPerformer = versions.reduce((best, current) => {
            const currentRate = current.overall_pass_rate || 0;
            const bestRate = best.overall_pass_rate || 0;
            return currentRate > bestRate ? current : best;
        }, versions[0] || {});
        
        const bestPerformerEl = document.getElementById('best-performer');
        if (bestPerformerEl) {
            bestPerformerEl.textContent = bestPerformer.version || '-';
        }
    }

    updateVersionsTable() {
        const tbody = document.getElementById('versions-table-body');
        if (!tbody) return;
        
        const versions = this.data.versions;
        
        tbody.innerHTML = versions.map(version => `
            <tr>
                <td><strong>${version.version}</strong></td>
                <td>${version.total_evaluations || 0}</td>
                <td>${(version.l1_avg_score || 0).toFixed(1)}/10 (${((version.l1_pass_rate || 0) * 100).toFixed(1)}%)</td>
                <td>${(version.l2_avg_score || 0).toFixed(1)}/10 (${((version.l2_pass_rate || 0) * 100).toFixed(1)}%)</td>
                <td>${(version.l3_avg_score || 0).toFixed(1)}/10 (${((version.l3_pass_rate || 0) * 100).toFixed(1)}%)</td>
                <td>
                    <span class="score-badge ${(version.overall_pass_rate || 0) >= 0.7 ? 'score-pass' : 'score-fail'}">
                        ${((version.overall_pass_rate || 0) * 100).toFixed(1)}%
                    </span>
                </td>
                <td>
                    <button onclick="window.dashboard.showVersionDetails('${version.version}')" 
                            style="background: #007bff; color: white; border: none; padding: 4px 8px; border-radius: 4px; cursor: pointer;">
                        View Details
                    </button>
                </td>
            </tr>
        `).join('');
    }

    async showVersionDetails(version) {
        try {
            const response = await fetch(`/api/version/${version}/details`);
            const result = await response.json();
            
            if (result.success) {
                const details = result.details;
                
                const modalContent = `
                    <h2>📊 ${version} - Detailed Analysis</h2>
                    
                    <h3>Overview</h3>
                    <p><strong>Total Evaluations:</strong> ${details.total_evaluations}</p>
                    
                    <h3>Layer Performance</h3>
                    <table class="evaluation-table">
                        <tr>
                            <th>Layer</th>
                            <th>Average Score</th>
                            <th>Pass Rate</th>
                        </tr>
                        <tr>
                            <td>Layer 1 (Reasoning)</td>
                            <td>${(details.layer_breakdown.layer1.avg_score || 0).toFixed(1)}/10</td>
                            <td>${((details.layer_breakdown.layer1.pass_rate || 0) * 100).toFixed(1)}%</td>
                        </tr>
                        <tr>
                            <td>Layer 2 (Tool Usage)</td>
                            <td>${(details.layer_breakdown.layer2.avg_score || 0).toFixed(1)}/10</td>
                            <td>${((details.layer_breakdown.layer2.pass_rate || 0) * 100).toFixed(1)}%</td>
                        </tr>
                        <tr>
                            <td>Layer 3 (Goal Completion)</td>
                            <td>${(details.layer_breakdown.layer3.avg_score || 0).toFixed(1)}/10</td>
                            <td>${((details.layer_breakdown.layer3.pass_rate || 0) * 100).toFixed(1)}%</td>
                        </tr>
                    </table>
                    
                    <h3>Common Issues</h3>
                    ${details.common_issues && details.common_issues.length > 0 ? 
                        `<ul>${details.common_issues.map(issue => `<li>${issue.issue} (${issue.count} times)</li>`).join('')}</ul>` :
                        '<p>No common issues found</p>'
                    }
                    
                    <h3>Performance Timeline</h3>
                    ${details.performance_over_time && details.performance_over_time.length > 0 ?
                        `<div style="max-height: 300px; overflow-y: auto;">
                            ${details.performance_over_time.map(entry => `
                                <div style="padding: 8px; border-bottom: 1px solid #eee; cursor: pointer;" onclick="window.dashboard.showFullTrace('${entry.trace_id}')">
                                    <strong>#${entry.index}:</strong> ${entry.user_input} 
                                    <span style="float: right;">
                                        L1: ${entry.l1_score.toFixed(1)} | L2: ${entry.l2_score.toFixed(1)} | L3: ${entry.l3_score.toFixed(1)} 
                                        <span class="score-badge ${entry.overall_pass ? 'score-pass' : 'score-fail'}">${entry.overall_pass ? 'PASS' : 'FAIL'}</span>
                                    </span>
                                </div>
                            `).join('')}
                        </div>` :
                        '<p>No performance data available</p>'
                    }
                `;
                
                this.showModal(modalContent);
            }
        } catch (error) {
            console.error('Error loading version details:', error);
            alert('Error loading version details');
        }
    }

    updateChart() {
        const ctx = document.getElementById('comparison-chart');
        if (!ctx) return;
        
        const comparison = this.data.comparison;
        
        if (this.chart) {
            this.chart.destroy();
        }
        
        this.chart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: comparison.map(v => v.version),
                datasets: [
                    {
                        label: 'Layer 1 (Reasoning)',
                        data: comparison.map(v => v.l1_avg),
                        backgroundColor: 'rgba(54, 162, 235, 0.8)',
                        borderColor: 'rgba(54, 162, 235, 1)',
                        borderWidth: 1
                    },
                    {
                        label: 'Layer 2 (Tool Usage)',
                        data: comparison.map(v => v.l2_avg),
                        backgroundColor: 'rgba(255, 206, 86, 0.8)',
                        borderColor: 'rgba(255, 206, 86, 1)',
                        borderWidth: 1
                    },
                    {
                        label: 'Layer 3 (Goal Completion)',
                        data: comparison.map(v => v.l3_avg),
                        backgroundColor: 'rgba(75, 192, 192, 0.8)',
                        borderColor: 'rgba(75, 192, 192, 1)',
                        borderWidth: 1
                    }
                ]
            },
            options: {
                responsive: true,
                scales: {
                    y: {
                        beginAtZero: true,
                        max: 10,
                        title: {
                            display: true,
                            text: 'Score (0-10)'
                        }
                    }
                },
                plugins: {
                    title: {
                        display: true,
                        text: 'Agent Performance Comparison'
                    },
                    legend: {
                        display: true,
                        position: 'top'
                    }
                }
            }
        });
    }

    showModal(content) {
        const modalContent = document.getElementById('modal-content');
        const modal = document.getElementById('details-modal');
        
        if (modalContent && modal) {
            modalContent.innerHTML = content;
            modal.style.display = 'block';
        }
    }

    closeModal() {
        const modal = document.getElementById('details-modal');
        if (modal) {
            modal.style.display = 'none';
        }
    }

    setStatus(status, type) {
        const statusElement = document.getElementById('status');
        if (statusElement) {
            statusElement.textContent = status;
            statusElement.className = `status-${type}`;
        }
    }

    setLastUpdated() {
        const lastUpdatedEl = document.getElementById('last-updated');
        if (lastUpdatedEl) {
            lastUpdatedEl.textContent = new Date().toLocaleTimeString();
        }
    }
}

// Initialize dashboard when page loads
document.addEventListener('DOMContentLoaded', () => {
    window.dashboard = new InteractiveEvaluationDashboard();
});