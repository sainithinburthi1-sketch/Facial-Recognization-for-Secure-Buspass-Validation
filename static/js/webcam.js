/**
 * Webcam Scanner & Audio Synthesizer Controller
 */
class WebcamController {
    constructor() {
        this.video = document.getElementById('webcamVideo');
        this.overlay = document.getElementById('overlayCanvas');
        this.ctx = this.overlay ? this.overlay.getContext('2d') : null;
        this.stream = null;
        this.isScanning = false;
        this.scanInterval = null;
        this.audioCtx = null;
        this.soundEnabled = true;
        this.lastValidationTime = 0;
    }

    initAudio() {
        if (!this.audioCtx) {
            const AudioContext = window.AudioContext || window.webkitAudioContext;
            if (AudioContext) {
                this.audioCtx = new AudioContext();
            }
        }
        if (this.audioCtx && this.audioCtx.state === 'suspended') {
            this.audioCtx.resume();
        }
    }

    playChime(type) {
        if (!this.soundEnabled) return;
        this.initAudio();
        if (!this.audioCtx) return;

        try {
            const now = this.audioCtx.currentTime;

            if (type === 'VALID') {
                // Success dual chime (High bell C6 -> G6)
                const osc1 = this.audioCtx.createOscillator();
                const osc2 = this.audioCtx.createOscillator();
                const gain = this.audioCtx.createGain();

                osc1.type = 'sine';
                osc2.type = 'sine';

                osc1.frequency.setValueAtTime(1046.50, now); // C6
                osc2.frequency.setValueAtTime(1567.98, now + 0.1); // G6

                gain.gain.setValueAtTime(0.3, now);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.5);

                osc1.connect(gain);
                osc2.connect(gain);
                gain.connect(this.audioCtx.destination);

                osc1.start(now);
                osc1.stop(now + 0.2);
                osc2.start(now + 0.1);
                osc2.stop(now + 0.5);

            } else if (type === 'SPOOF' || type === 'INVALID' || type === 'EXPIRED') {
                // Warning low buzzer tone
                const osc = this.audioCtx.createOscillator();
                const gain = this.audioCtx.createGain();

                osc.type = 'sawtooth';
                osc.frequency.setValueAtTime(180, now);
                osc.frequency.linearRampToValueAtTime(120, now + 0.35);

                gain.gain.setValueAtTime(0.35, now);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.4);

                osc.connect(gain);
                gain.connect(this.audioCtx.destination);

                osc.start(now);
                osc.stop(now + 0.4);

            } else if (type === 'DUPLICATE') {
                // Double tap warning pulse
                const osc = this.audioCtx.createOscillator();
                const gain = this.audioCtx.createGain();

                osc.type = 'triangle';
                osc.frequency.setValueAtTime(440, now);
                osc.frequency.setValueAtTime(440, now + 0.15);

                gain.gain.setValueAtTime(0.3, now);
                gain.gain.setValueAtTime(0.05, now + 0.1);
                gain.gain.setValueAtTime(0.3, now + 0.15);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.35);

                osc.connect(gain);
                gain.connect(this.audioCtx.destination);

                osc.start(now);
                osc.stop(now + 0.35);
            }
        } catch (e) {
            console.warn("Audio playback error:", e);
        }
    }

    async startCamera() {
        try {
            if (this.stream) {
                this.stopCamera();
            }
            this.stream = await navigator.mediaDevices.getUserMedia({
                video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
                audio: false
            });
            this.video.srcObject = this.stream;
            await this.video.play();

            // Resize overlay canvas to match video dimensions
            this.video.addEventListener('loadedmetadata', () => {
                if (this.overlay) {
                    this.overlay.width = this.video.videoWidth || 640;
                    this.overlay.height = this.video.videoHeight || 480;
                }
            });

            this.isScanning = true;
            this.startScanningLoop();
            return true;
        } catch (err) {
            console.error("Camera access error:", err);
            alert("Could not access camera. Please check camera permissions in your browser.");
            return False;
        }
    }

    stopCamera() {
        this.isScanning = false;
        if (this.scanInterval) {
            clearInterval(this.scanInterval);
            this.scanInterval = null;
        }
        if (this.stream) {
            this.stream.getTracks().forEach(track => track.stop());
            this.stream = null;
        }
        this.clearOverlay();
    }

    captureFrameBase64() {
        if (!this.video || !this.video.videoWidth) return null;
        const canvas = document.createElement('canvas');
        canvas.width = this.video.videoWidth;
        canvas.height = this.video.videoHeight;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(this.video, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL('image/jpeg', 0.85);
    }

    clearOverlay() {
        if (this.ctx && this.overlay) {
            this.ctx.clearRect(0, 0, this.overlay.width, this.overlay.height);
        }
    }

    drawBoundingBox(bbox, label, color = "#10b981") {
        if (!this.ctx || !bbox || bbox.length < 4) {
            this.clearOverlay();
            return;
        }
        const [x, y, w, h] = bbox;
        this.clearOverlay();

        // Draw glowing bounding box corners
        this.ctx.strokeStyle = color;
        this.ctx.lineWidth = 3;
        this.ctx.shadowColor = color;
        this.ctx.shadowBlur = 10;

        const cornerLen = 20;
        // Top-Left
        this.ctx.beginPath();
        this.ctx.moveTo(x, y + cornerLen);
        this.ctx.lineTo(x, y);
        this.ctx.lineTo(x + cornerLen, y);
        this.ctx.stroke();

        // Top-Right
        this.ctx.beginPath();
        this.ctx.moveTo(x + w - cornerLen, y);
        this.ctx.lineTo(x + w, y);
        this.ctx.lineTo(x + w, y + cornerLen);
        this.ctx.stroke();

        // Bottom-Left
        this.ctx.beginPath();
        this.ctx.moveTo(x, y + h - cornerLen);
        this.ctx.lineTo(x, y + h);
        this.ctx.lineTo(x + cornerLen, y + h);
        this.ctx.stroke();

        // Bottom-Right
        this.ctx.beginPath();
        this.ctx.moveTo(x + w - cornerLen, y + h);
        this.ctx.lineTo(x + w, y + h);
        this.ctx.lineTo(x + w, y + h - cornerLen);
        this.ctx.stroke();

        // Label pill background
        if (label) {
            this.ctx.font = "bold 13px 'Plus Jakarta Sans', sans-serif";
            const textWidth = this.ctx.measureText(label).width;
            this.ctx.fillStyle = color;
            this.ctx.fillRect(x, y - 26, textWidth + 16, 22);

            this.ctx.fillStyle = "#ffffff";
            this.ctx.shadowBlur = 0;
            this.ctx.fillText(label, x + 8, y - 10);
        }
    }

    startScanningLoop() {
        if (this.scanInterval) clearInterval(this.scanInterval);

        this.scanInterval = setInterval(async () => {
            if (!this.isScanning) return;
            const now = Date.now();
            if (now - this.lastValidationTime < 900) return; // Rate limiter 900ms

            const frameB64 = this.captureFrameBase64();
            if (!frameB64) return;

            const selectedRoute = document.getElementById('routeSelect')?.value || "Route 101";

            try {
                const response = await fetch('/api/validate_frame', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ image: frameB64, route: selectedRoute })
                });

                const data = await response.json();
                if (data.success && data.validation) {
                    this.lastValidationTime = Date.now();
                    window.app.handleValidationResult(data.validation);
                }
            } catch (err) {
                console.error("Frame validation failed:", err);
            }
        }, 800);
    }
}

window.webcam = new WebcamController();
