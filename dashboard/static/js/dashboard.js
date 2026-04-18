/**
 * Trading Bot Dashboard — Real-time Client
 * Connects via WebSocket for live updates
 */

class TradingDashboard {
    constructor() {
        this.ws = null;
        this.charts = {};
        this.init();
    }

    init() {
        this.connectWebSocket();
        this.loadInitialData();
        this.setupEventListeners();
        this.startAutoRefresh();
    }

    // ─── WebSocket ─────────────────────────────────────────
    connectWebSocket() {
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/ws`;

        try {
            this.ws = new WebSocket(wsUrl);

            this.ws.onopen = () => {
                console.log('🔌 Dashboard WebSocket connected');
                this.updateConnectionStatus(true);
            };

            this.ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                this.handleMessage(data);
            };

            this.ws.onclose = () => {
                console.log('🔌 WebSocket disconnected, reconnecting...');
                this.updateConnectionStatus(false);
                setTimeout(() => this.connectWebSocket(), 3000);
            };

            this.ws.onerror = (err) => {
                console.error('WebSocket error:', err);
            };
        } catch (e) {
            console.warn('WebSocket not available, using polling mode');
        }
    }

    handleMessage(msg) {
        switch (msg.type) {
            case 'status_update':
                this.updateBotStatus(msg.data);
                break;
            case 'trade_update':
                this.addTradeRow(msg.data);
                break;
            case 'position_update':
                this.updatePositions(msg.data);
                break;
            case 'pnl_update':
                this.updatePnL(msg.data);
                break;
        }
    }

    // ─── Data Loading ──────────────────────────────────────
    async loadInitialData() {
        await Promise.all([
            this.fetchStatus(),
            this.fetchTrades(),
            this.fetchPositions(),
            this.fetchPerformance(),
            this.fetchPoliticians(),
            this.fetchEquityCurve(),
        ]);
    }

    async fetchJSON(url) {
        try {
            const resp = await fetch(url);
            return await resp.json();
        } catch (e) {
            console.error(`Failed to fetch ${url}:`, e);
            return null;
        }
    }

    async fetchStatus() {
        const data = await this.fetchJSON('/api/status');
        if (data) this.updateBotStatus(data);
    }

    async fetchTrades() {
        const trades = await this.fetchJSON('/api/trades?limit=30');
        if (trades) this.renderTradeTable(trades);
    }

    async fetchPositions() {
        const positions = await this.fetchJSON('/api/positions');
        if (positions) this.renderPositions(positions);
    }

    async fetchPerformance() {
        const perf = await this.fetchJSON('/api/performance');
        if (perf) this.renderPerformance(perf);
    }

    async fetchPoliticians() {
        const trades = await this.fetchJSON('/api/politicians?limit=15');
        if (trades) this.renderPoliticianFeed(trades);
    }

    async fetchEquityCurve() {
        const data = await this.fetchJSON('/api/equity-curve?days=30');
        if (data && data.length > 0) this.renderEquityChart(data);
    }

    // ─── Rendering ─────────────────────────────────────────
    updateBotStatus(data) {
        const badge = document.getElementById('bot-status');
        if (badge) {
            badge.className = `status-badge ${data.status}`;
            badge.innerHTML = `<span class="status-dot"></span>${data.status}`;
        }

        const mode = document.getElementById('trading-mode');
        if (mode) mode.textContent = data.mode || 'paper';

        if (data.total_pnl !== undefined) {
            this.updateElement('total-pnl', this.formatPnL(data.total_pnl));
        }
        if (data.daily_pnl !== undefined) {
            this.updateElement('daily-pnl', this.formatPnL(data.daily_pnl));
        }
    }

    renderTradeTable(trades) {
        const tbody = document.getElementById('trades-body');
        if (!tbody) return;

        if (trades.length === 0) {
            tbody.innerHTML = `
                <tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:40px;">
                    No trades yet. Start the bot to begin paper trading.
                </td></tr>`;
            return;
        }

        tbody.innerHTML = trades.map(t => `
            <tr>
                <td>${t.symbol}</td>
                <td><span class="badge badge-${t.side.toLowerCase()}">${t.side}</span></td>
                <td>$${Number(t.entry_price).toFixed(2)}</td>
                <td>${t.exit_price ? '$' + Number(t.exit_price).toFixed(2) : '—'}</td>
                <td>${Number(t.quantity).toFixed(4)}</td>
                <td class="${t.pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}">
                    ${t.pnl !== null ? this.formatPnL(t.pnl) : '—'}
                </td>
                <td style="color:var(--text-muted)">${t.strategy || '—'}</td>
                <td style="color:var(--text-muted)">${t.entry_time ? new Date(t.entry_time).toLocaleString() : '—'}</td>
            </tr>
        `).join('');
    }

    renderPositions(positions) {
        const container = document.getElementById('positions-body');
        if (!container) return;

        const count = document.getElementById('open-positions-count');
        if (count) count.textContent = positions.length;

        if (positions.length === 0) {
            container.innerHTML = `
                <tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:30px;">
                    No open positions
                </td></tr>`;
            return;
        }

        container.innerHTML = positions.map(p => {
            const pnl = p.unrealized_pnl || 0;
            const pnlPct = p.unrealized_pnl_pct || 0;
            const pnlClass = pnl >= 0 ? 'pnl-positive' : 'pnl-negative';
            return `
            <tr>
                <td>${p.symbol}</td>
                <td><span class="badge badge-${p.side.toLowerCase()}">${p.side}</span></td>
                <td>$${Number(p.entry_price).toFixed(2)}</td>
                <td>$${Number(p.current_price || p.entry_price).toFixed(2)}</td>
                <td>${Number(p.quantity).toFixed(6)} <span style="color:var(--text-muted);font-size:11px">($${Number(p.market_value || (p.quantity * (p.current_price || p.entry_price))).toFixed(2)})</span></td>
                <td class="${pnlClass}">${pnl >= 0 ? '+' : ''}$${pnl.toFixed(2)} (${pnlPct >= 0 ? '+' : ''}${pnlPct.toFixed(1)}%)</td>
                <td style="color:var(--text-muted)">${p.strategy || '—'}</td>
            </tr>`;
        }).join('');
    }

    renderPerformance(perf) {
        this.updateElement('total-trades', perf.total_trades || 0);
        this.updateElement('win-rate', `${((perf.win_rate || 0) * 100).toFixed(0)}%`);
        this.updateElement('profit-factor', (perf.profit_factor || 0).toFixed(2));

        const totalPnlEl = document.getElementById('perf-total-pnl');
        if (totalPnlEl) {
            totalPnlEl.textContent = this.formatPnL(perf.total_pnl || 0);
            totalPnlEl.className = `stat-value ${perf.total_pnl >= 0 ? 'pnl-positive' : 'pnl-negative'}`;
        }

        // Render strategy breakdown chart
        if (perf.strategy_breakdown && Object.keys(perf.strategy_breakdown).length > 0) {
            this.renderStrategyChart(perf.strategy_breakdown);
        }
    }

    renderPoliticianFeed(trades) {
        const container = document.getElementById('politician-feed');
        if (!container) return;

        if (trades.length === 0) {
            container.innerHTML = `
                <div style="text-align:center;color:var(--text-muted);padding:30px;">
                    No politician trades detected yet
                </div>`;
            return;
        }

        container.innerHTML = trades.map(t => {
            const isBuy = t.trade_type?.toLowerCase().includes('purchase');
            const partyClass = t.party === 'D' ? 'dem' : t.party === 'R' ? 'rep' : '';
            return `
                <div class="feed-item">
                    <div class="feed-icon ${isBuy ? 'buy' : 'sell'}">${isBuy ? '📈' : '📉'}</div>
                    <div class="feed-content">
                        <div class="feed-title">
                            ${t.politician}
                            <span class="feed-badge ${partyClass}">${t.party || '?'}</span>
                            ${isBuy ? 'bought' : 'sold'} <strong>${t.symbol}</strong>
                        </div>
                        <div class="feed-meta">
                            ${t.amount || ''} · ${t.source || ''} ·
                            ${t.disclosure_date ? new Date(t.disclosure_date).toLocaleDateString() : ''}
                        </div>
                    </div>
                </div>`;
        }).join('');
    }

    // ─── Charts ────────────────────────────────────────────
    renderEquityChart(data) {
        const canvas = document.getElementById('equity-chart');
        if (!canvas || typeof Chart === 'undefined') return;

        if (this.charts.equity) this.charts.equity.destroy();

        const labels = data.map(d => new Date(d.timestamp).toLocaleDateString());
        const values = data.map(d => d.equity);

        const gradient = canvas.getContext('2d').createLinearGradient(0, 0, 0, 300);
        gradient.addColorStop(0, 'rgba(99, 102, 241, 0.3)');
        gradient.addColorStop(1, 'rgba(99, 102, 241, 0.0)');

        this.charts.equity = new Chart(canvas, {
            type: 'line',
            data: {
                labels,
                datasets: [{
                    label: 'Equity ($)',
                    data: values,
                    borderColor: '#6366f1',
                    borderWidth: 2,
                    fill: true,
                    backgroundColor: gradient,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: 'rgba(12, 18, 41, 0.95)',
                        borderColor: 'rgba(99, 102, 241, 0.3)',
                        borderWidth: 1,
                        titleColor: '#f1f5f9',
                        bodyColor: '#94a3b8',
                        padding: 12,
                        displayColors: false,
                    },
                },
                scales: {
                    x: {
                        grid: { color: 'rgba(148,163,184,0.06)' },
                        ticks: { color: '#64748b', font: { size: 10 } },
                    },
                    y: {
                        grid: { color: 'rgba(148,163,184,0.06)' },
                        ticks: {
                            color: '#64748b',
                            font: { size: 10 },
                            callback: v => '$' + v.toFixed(2),
                        },
                    },
                },
            },
        });
    }

    renderStrategyChart(breakdown) {
        const canvas = document.getElementById('strategy-chart');
        if (!canvas || typeof Chart === 'undefined') return;

        if (this.charts.strategy) this.charts.strategy.destroy();

        const names = Object.keys(breakdown);
        const winRates = names.map(n => {
            const s = breakdown[n];
            const total = s.wins + s.losses;
            return total > 0 ? (s.wins / total * 100) : 0;
        });

        const colors = ['#6366f1', '#10b981', '#f59e0b', '#8b5cf6'];

        this.charts.strategy = new Chart(canvas, {
            type: 'bar',
            data: {
                labels: names.map(n => n.replace('_', ' ')),
                datasets: [{
                    label: 'Win Rate %',
                    data: winRates,
                    backgroundColor: colors.slice(0, names.length),
                    borderRadius: 6,
                    barThickness: 30,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { color: '#64748b', font: { size: 10 } },
                    },
                    y: {
                        grid: { color: 'rgba(148,163,184,0.06)' },
                        max: 100,
                        ticks: {
                            color: '#64748b',
                            callback: v => v + '%',
                        },
                    },
                },
            },
        });
    }

    // ─── Helpers ───────────────────────────────────────────
    formatPnL(value) {
        const sign = value >= 0 ? '+' : '';
        return `${sign}$${Number(value).toFixed(2)}`;
    }

    updateElement(id, value) {
        const el = document.getElementById(id);
        if (el) el.textContent = value;
    }

    updateConnectionStatus(connected) {
        const el = document.getElementById('ws-status');
        if (el) {
            el.textContent = connected ? '🟢' : '🔴';
            el.title = connected ? 'Live connection' : 'Disconnected';
        }
    }

    // ─── Event Listeners ──────────────────────────────────
    setupEventListeners() {
        const startBtn = document.getElementById('btn-start');
        const stopBtn = document.getElementById('btn-stop');
        const pauseBtn = document.getElementById('btn-pause');

        if (startBtn) startBtn.addEventListener('click', () => this.controlBot('start'));
        if (stopBtn) stopBtn.addEventListener('click', () => this.controlBot('stop'));
        if (pauseBtn) pauseBtn.addEventListener('click', () => this.controlBot('pause'));
    }

    async controlBot(action) {
        try {
            const resp = await fetch(`/api/bot/${action}`, { method: 'POST' });
            const data = await resp.json();
            this.updateBotStatus(data);
        } catch (e) {
            console.error(`Bot ${action} failed:`, e);
        }
    }

    // ─── Auto-refresh ─────────────────────────────────────
    startAutoRefresh() {
        // Fast refresh for live P&L and Active Positions (every 300ms - ultra fast)
        setInterval(() => {
            this.fetchStatus();
            this.fetchPositions();
        }, 300); 

        // Slower refresh for heavy data to avoid rate limits (every 30 seconds)
        setInterval(() => {
            this.fetchTrades();
            this.fetchPerformance();
            this.fetchPoliticians();
            this.fetchEquityCurve();
        }, 30000); 
    }
}

// Initialize when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    window.dashboard = new TradingDashboard();
});
