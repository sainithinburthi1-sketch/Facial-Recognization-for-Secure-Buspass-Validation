/**
 * Main Application & Dashboard Controller
 */
class AppController {
    constructor() {
        this.activeTab = 'logs';
        this.enrollmentFrames = [];
        this.selectedPassholderForEnroll = null;
        this.lastValidState = null;
        this.idleTimer = null;
    }

    init() {
        console.log("[App] Initializing Bus Pass Validation Dashboard...");
        
        // Start Webcam
        window.webcam.startCamera();

        // Event Listeners
        this.bindEvents();

        // Initial Data Fetch
        this.refreshStats();
        this.refreshLogs();
        this.refreshPassholders();

        // Auto-refresh stats & logs every 5 seconds
        setInterval(() => {
            this.refreshStats();
            this.refreshLogs();
        }, 5000);
    }

    bindEvents() {
        // Tab switching
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const tab = e.target.dataset.tab;
                this.switchTab(tab);
            });
        });

        // Search Passholders
        const searchInput = document.getElementById('passholderSearch');
        if (searchInput) {
            searchInput.addEventListener('input', (e) => {
                this.filterPassholdersTable(e.target.value.toLowerCase());
            });
        }

        // Register Passholder Form
        const regForm = document.getElementById('registerForm');
        if (regForm) {
            regForm.addEventListener('submit', (e) => {
                e.preventDefault();
                this.handleRegisterSubmit();
            });
        }
    }

    switchTab(tabName) {
        this.activeTab = tabName;
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.tab === tabName);
        });

        document.getElementById('logsTabContent').style.display = tabName === 'logs' ? 'block' : 'none';
        document.getElementById('passholdersTabContent').style.display = tabName === 'passholders' ? 'block' : 'none';

        if (tabName === 'passholders') {
            this.refreshPassholders();
        }
    }

    async refreshStats() {
        try {
            const res = await fetch('/api/stats');
            const json = await res.json();
            if (json.success && json.data) {
                const s = json.data;
                document.getElementById('statValidations').textContent = s.total_validations_today || 0;
                document.getElementById('statSuccessRate').textContent = `${s.success_rate}%`;
                document.getElementById('statSpoofs').textContent = s.spoof_attempts_today || 0;
                document.getElementById('statRevenue').textContent = `$${s.revenue_today.toFixed(2)}`;
                document.getElementById('statActivePasses').textContent = s.active_passholders || 0;
            }
        } catch (e) {
            console.error("Error loading stats:", e);
        }
    }

    async refreshLogs() {
        try {
            const res = await fetch('/api/logs?limit=30');
            const json = await res.json();
            if (json.success && json.data) {
                this.renderLogsTable(json.data);
            }
        } catch (e) {
            console.error("Error loading logs:", e);
        }
    }

    renderLogsTable(logs) {
        const tbody = document.getElementById('logsTableBody');
        if (!tbody) return;

        if (logs.length === 0) {
            tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: var(--text-muted); padding: 2rem;">No validation logs recorded today.</td></tr>`;
            return;
        }

        tbody.innerHTML = logs.map(log => {
            let badgeClass = 'badge-valid';
            if (log.status === 'SPOOF_DETECTED') badgeClass = 'badge-spoof';
            else if (log.status === 'DUPLICATE_TAP') badgeClass = 'badge-warning';
            else if (['EXPIRED', 'SUSPENDED', 'INSUFFICIENT_BALANCE', 'UNAUTHORIZED_ROUTE'].includes(log.status)) badgeClass = 'badge-invalid';
            else if (log.status === 'UNKNOWN_FACE') badgeClass = 'badge-warning';

            const timeStr = new Date(log.timestamp).toLocaleTimeString();

            return `
                <tr>
                    <td><span style="font-family: var(--font-mono); color: var(--text-muted); font-size: 0.8rem;">${timeStr}</span></td>
                    <td><strong>${this.escapeHtml(log.user_name || 'Unknown')}</strong> <span style="font-size:0.75rem; color:var(--text-dim);">(${log.pass_id})</span></td>
                    <td><span class="badge ${badgeClass}">${log.status}</span></td>
                    <td>${log.confidence > 0 ? log.confidence + '%' : 'N/A'}</td>
                    <td><span style="color: ${log.liveness_score >= 60 ? '#34d399' : '#f472b6'}; font-weight: 600;">${log.liveness_score}%</span></td>
                    <td>${log.fare_deducted > 0 ? '$' + log.fare_deducted.toFixed(2) : '-'}</td>
                    <td style="color: var(--text-muted); font-size: 0.8rem;">${this.escapeHtml(log.message || '')}</td>
                </tr>
            `;
        }).join('');
    }

    async refreshPassholders() {
        try {
            const res = await fetch('/api/passholders');
            const json = await res.json();
            if (json.success && json.data) {
                this.passholdersList = json.data;
                this.renderPassholdersTable(json.data);
            }
        } catch (e) {
            console.error("Error loading passholders:", e);
        }
    }

    renderPassholdersTable(passholders) {
        const tbody = document.getElementById('passholdersTableBody');
        if (!tbody) return;

        if (passholders.length === 0) {
            tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: var(--text-muted); padding: 2rem;">No passholders enrolled yet.</td></tr>`;
            return;
        }

        tbody.innerHTML = passholders.map(p => `
            <tr>
                <td><strong style="font-family: var(--font-mono); color: var(--primary);">${p.pass_id}</strong></td>
                <td><strong>${this.escapeHtml(p.name)}</strong></td>
                <td><span class="pass-type-badge">${p.pass_type}</span></td>
                <td>${p.route}</td>
                <td>${p.expiry_date}</td>
                <td><strong>$${p.balance.toFixed(2)}</strong> <span style="color:var(--text-muted);">(${p.rides_left} rides)</span></td>
                <td>
                    <button class="btn-secondary" style="padding: 0.25rem 0.6rem; font-size: 0.75rem; margin-right: 0.3rem;" onclick="app.openEnrollModal('${p.pass_id}', '${this.escapeHtml(p.name)}')">📷 Enroll Face</button>
                    <button class="btn-secondary" style="padding: 0.25rem 0.6rem; font-size: 0.75rem; color: #f87171;" onclick="app.deletePassholder(${p.id}, '${this.escapeHtml(p.name)}')">Delete</button>
                </td>
            </tr>
        `).join('');
    }

    filterPassholdersTable(query) {
        if (!this.passholdersList) return;
        const filtered = this.passholdersList.filter(p => 
            p.name.toLowerCase().includes(query) || 
            p.pass_id.toLowerCase().includes(query) ||
            p.pass_type.toLowerCase().includes(query)
        );
        this.renderPassholdersTable(filtered);
    }

    handleValidationResult(val) {
        const banner = document.getElementById('resultBanner');
        const title = document.getElementById('bannerTitle');
        const subtitle = document.getElementById('bannerSubtitle');

        // Passholder profile fields
        const profName = document.getElementById('profName');
        const profPassId = document.getElementById('profPassId');
        const profType = document.getElementById('profType');
        const profRoute = document.getElementById('profRoute');
        const profBalance = document.getElementById('profBalance');
        const profExpiry = document.getElementById('profExpiry');
        const profAvatar = document.getElementById('profAvatar');

        if (this.idleTimer) clearTimeout(this.idleTimer);

        if (val.status === 'NO_FACE' || val.status === 'MODEL_UNTRAINED') {
            window.webcam.clearOverlay();
            this.idleTimer = setTimeout(() => {
                banner.className = 'result-banner banner-ready';
                title.textContent = 'SCANNER READY';
                subtitle.textContent = 'Position passholder face in scanner frame';
            }, 2500);
            return;
        }

        const pass = val.passholder || {};

        if (val.status === 'VALID') {
            banner.className = 'result-banner banner-valid';
            title.textContent = '✅ PASS VALIDATED';
            subtitle.textContent = val.message || 'Access Granted';
            window.webcam.playChime('VALID');
            window.webcam.drawBoundingBox(val.bbox, `${pass.name || 'VALID'} (${val.confidence}%)`, '#10b981');

        } else if (val.status === 'SPOOF_DETECTED') {
            banner.className = 'result-banner banner-spoof';
            title.textContent = '🚨 SECURITY ALERT: SPOOF DETECTED';
            subtitle.textContent = val.message || 'Liveness verification failed';
            window.webcam.playChime('SPOOF');
            window.webcam.drawBoundingBox(val.bbox, `SPOOF RISK (${val.liveness_score}%)`, '#ec4899');

        } else if (val.status === 'DUPLICATE_TAP') {
            banner.className = 'result-banner banner-warning';
            title.textContent = '⚠️ DUPLICATE TAP WARNING';
            subtitle.textContent = val.message || 'Anti-passback cooldown active';
            window.webcam.playChime('DUPLICATE');
            window.webcam.drawBoundingBox(val.bbox, `DUPLICATE TAP (${pass.name || 'PASS'})`, '#f59e0b');

        } else if (['EXPIRED', 'SUSPENDED', 'INSUFFICIENT_BALANCE', 'UNAUTHORIZED_ROUTE'].includes(val.status)) {
            banner.className = 'result-banner banner-invalid';
            title.textContent = `❌ ${val.status.replace('_', ' ')}`;
            subtitle.textContent = val.message || 'Access Denied';
            window.webcam.playChime('INVALID');
            window.webcam.drawBoundingBox(val.bbox, `${pass.name || 'DENIED'} (${val.status})`, '#ef4444');

        } else if (val.status === 'UNKNOWN_FACE') {
            banner.className = 'result-banner banner-invalid';
            title.textContent = '❓ UNREGISTERED FACE';
            subtitle.textContent = 'No matching passholder found in database';
            window.webcam.playChime('INVALID');
            window.webcam.drawBoundingBox(val.bbox, 'UNREGISTERED PERSON', '#9ca3af');
        }

        // Update profile display card
        if (pass.name) {
            profName.textContent = pass.name;
            profPassId.textContent = pass.pass_id;
            profType.textContent = pass.pass_type;
            profRoute.textContent = pass.route;
            profBalance.textContent = `$${pass.balance ? pass.balance.toFixed(2) : '0.00'} (${pass.rides_left || 0} rides)`;
            profExpiry.textContent = pass.expiry_date;
            profAvatar.innerHTML = `<div style="font-size:2rem; color:var(--primary); font-weight:800;">${pass.name.charAt(0)}</div>`;
        }

        // Trigger log and stats refresh
        this.refreshStats();
        this.refreshLogs();
    }

    openRegisterModal() {
        document.getElementById('registerModal').classList.add('active');
    }

    closeRegisterModal() {
        document.getElementById('registerModal').classList.remove('active');
    }

    async handleRegisterSubmit() {
        const name = document.getElementById('regName').value;
        const pass_id = document.getElementById('regPassId').value;
        const pass_type = document.getElementById('regPassType').value;
        const route = document.getElementById('regRoute').value;
        const expiry_date = document.getElementById('regExpiry').value;
        const balance = document.getElementById('regBalance').value;

        try {
            const res = await fetch('/api/passholders', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, pass_id, pass_type, route, expiry_date, balance })
            });
            const data = await res.json();
            if (data.success) {
                this.closeRegisterModal();
                alert(data.message);
                this.refreshPassholders();

                // Ask if user wants to enroll face right away
                if (confirm(`Would you like to enroll face samples for ${name} (${data.data.pass_id}) right now?`)) {
                    this.openEnrollModal(data.data.pass_id, name);
                }
            } else {
                alert("Error: " + data.error);
            }
        } catch (e) {
            alert("Failed to register passholder: " + e.message);
        }
    }

    async deletePassholder(id, name) {
        if (!confirm(`Are you sure you want to delete passholder '${name}'? This will remove their face dataset and retrain the model.`)) return;

        try {
            const res = await fetch(`/api/passholders/${id}`, { method: 'DELETE' });
            const data = await res.json();
            if (data.success) {
                alert(data.message);
                this.refreshPassholders();
                this.refreshStats();
            } else {
                alert("Error: " + data.error);
            }
        } catch (e) {
            alert("Delete failed: " + e.message);
        }
    }

    openEnrollModal(passId, name) {
        this.selectedPassholderForEnroll = { passId, name };
        document.getElementById('enrollName').textContent = name;
        document.getElementById('enrollPassId').textContent = passId;
        document.getElementById('enrollStatusMsg').textContent = "Position user face in camera view and click 'Start Enrollment'.";
        document.getElementById('enrollProgressBar').style.width = '0%';
        document.getElementById('enrollModal').classList.add('active');
    }

    closeEnrollModal() {
        document.getElementById('enrollModal').classList.remove('active');
    }

    async startFaceCaptureWizard() {
        if (!this.selectedPassholderForEnroll) return;
        const passId = this.selectedPassholderForEnroll.passId;

        const btn = document.getElementById('startCaptureBtn');
        const statusMsg = document.getElementById('enrollStatusMsg');
        const pBar = document.getElementById('enrollProgressBar');

        btn.disabled = true;
        this.enrollmentFrames = [];

        statusMsg.textContent = "Hold still! Capturing 10 face samples...";

        for (let i = 1; i <= 10; i++) {
            statusMsg.textContent = `Capturing sample ${i} of 10...`;
            const frameB64 = window.webcam.captureFrameBase64();
            if (frameB64) {
                this.enrollmentFrames.push(frameB64);
            }
            pBar.style.width = `${i * 10}%`;
            await new Promise(r => setTimeout(r, 250));
        }

        statusMsg.textContent = "Uploading face samples and running automatic LBPH model training...";
        pBar.style.width = "100%";

        try {
            const res = await fetch('/api/enroll_face', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    pass_id: passId,
                    frames: this.enrollmentFrames
                })
            });
            const data = await res.json();
            if (data.success) {
                statusMsg.style.color = '#34d399';
                statusMsg.textContent = `✅ ${data.message}`;
                setTimeout(() => {
                    this.closeEnrollModal();
                    this.refreshPassholders();
                }, 2000);
            } else {
                statusMsg.style.color = '#f87171';
                statusMsg.textContent = "Error: " + data.error;
            }
        } catch (e) {
            statusMsg.style.color = '#f87171';
            statusMsg.textContent = "Enrollment failed: " + e.message;
        } finally {
            btn.disabled = false;
        }
    }

    async triggerManualTrain() {
        if (!confirm("Trigger automatic LBPH model retraining across all enrolled passholders?")) return;
        try {
            const res = await fetch('/api/train', { method: 'POST' });
            const data = await res.json();
            alert(data.message || "Model retrained successfully!");
        } catch (e) {
            alert("Training failed: " + e.message);
        }
    }

    escapeHtml(str) {
        return (str || '').replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }
}

document.addEventListener('DOMContentLoaded', () => {
    window.app = new AppController();
    window.app.init();
});
