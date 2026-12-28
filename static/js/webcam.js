'use strict';

class WebcamController {
    constructor(video) {
        this.video = video;
        this.stream = null;
        this.cancelStart = null;
        this.onDisconnect = null;
    }

    static reason(error) {
        switch (error.name) {
            case 'NotAllowedError':
            case 'SecurityError':
                return 'Camera blocked. Open this site directly in Chrome or Safari, allow Camera in site and device settings, then retry.';
            case 'NotFoundError':
            case 'OverconstrainedError':
                return 'No camera found. Connect one or choose another camera, then retry.';
            case 'NotReadableError':
            case 'AbortError':
                return 'Camera unavailable. Close other camera apps or tabs, then retry.';
            default:
                return error.message || 'Unable to open the camera. Please retry.';
        }
    }

    async startCamera(facing = 'user') {
        this.stopCamera();
        if (!this.video || !navigator.mediaDevices?.getUserMedia)
            throw new Error('Open the HTTPS website directly in a browser with camera access.');
        const video = this.video;
        const request = new AbortController();
        this.cancelStart = request;
        const cancelled = new Promise(resolve => request.signal.addEventListener('abort', () => resolve(false)));
        let timer, poll;
        const timeout = (ms, reason) => new Promise((_, reject) => {
            clearTimeout(timer);
            timer = setTimeout(() => reject(new Error(reason)), ms);
        });
        try {
            const opening = navigator.mediaDevices.getUserMedia({
                video: {width:{ideal:640}, height:{ideal:480}, facingMode:{ideal:facing}}, audio:false
            }).then(stream => {
                if (request.signal.aborted) {
                    stream.getTracks().forEach(track => track.stop());
                    return false;
                }
                this.stream = stream;
                return stream;
            });
            const stream = await Promise.race([opening, cancelled,
                timeout(30000, 'No camera permission received. Allow camera access and try again.')]);
            if (!stream || request.signal.aborted) return false;
            const track = stream.getVideoTracks()[0];
            if (!track || track.readyState !== 'live') throw new Error('Camera disconnected. Reconnect it and retry.');
            track.addEventListener('ended', () => {
                if (this.stream !== stream) return;
                this.stopCamera();
                this.onDisconnect?.();
            }, {once:true});
            video.muted = true;
            video.playsInline = true;
            video.srcObject = stream;
            const ready = new Promise(resolve => {
                poll = setInterval(() => {
                    if (this.hasFrame()) resolve(true);
                }, 60);
            });
            const started = await Promise.race([
                Promise.all([video.play(), ready]), cancelled,
                timeout(10000, 'No video frames received. Change cameras or close other camera apps, then retry.')
            ]);
            return !!started && !request.signal.aborted;
        } catch (error) {
            if (request.signal.aborted) return false;
            this.stopCamera();
            throw new Error(WebcamController.reason(error));
        } finally {
            clearTimeout(timer);
            clearInterval(poll);
            if (this.cancelStart === request) this.cancelStart = null;
        }
    }

    hasFrame() {
        const track = this.stream?.getVideoTracks()[0];
        const v = this.video;
        return !!(track && track.readyState === 'live' && !track.muted && !v.paused &&
            v.readyState >= 2 && v.videoWidth && v.videoHeight);
    }

    stopCamera() {
        this.cancelStart?.abort();
        this.cancelStart = null;
        this.stream?.getTracks().forEach(track => track.stop());
        this.stream = null;
        if (this.video) this.video.srcObject = null;
    }

    captureFrameBase64() {
        if (!this.hasFrame()) throw new Error('No live image. Wait for the preview or restart the camera.');
        const scale = Math.min(1, 960 / Math.max(this.video.videoWidth, this.video.videoHeight));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(this.video.videoWidth * scale);
        canvas.height = Math.round(this.video.videoHeight * scale);
        canvas.getContext('2d').drawImage(this.video, 0, 0, canvas.width, canvas.height);
        const frame = canvas.toDataURL('image/jpeg', 0.8);
        canvas.width = canvas.height = 0;
        if (!frame.startsWith('data:image/jpeg;base64,')) throw new Error('Capture failed. Restart the camera.');
        return frame;
    }
}
window.WebcamController = WebcamController;
