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

    frameNumber() {
        // Some browsers don't expose playback counters for MediaStreams.
        const quality = this.video.getVideoPlaybackQuality?.();
        return quality?.totalVideoFrames
            ? quality.totalVideoFrames - quality.droppedVideoFrames
            : this.video.currentTime;
    }

    stopCamera() {
        this.cancelStart?.abort();
        this.cancelStart = null;
        this.stream?.getTracks().forEach(track => track.stop());
        this.stream = null;
        if (this.video) this.video.srcObject = null;
    }

    snapshot() {
        if (!this.hasFrame()) throw new Error('No live image. Wait for the preview or restart the camera.');
        const scale = Math.min(1, 960 / Math.max(this.video.videoWidth, this.video.videoHeight));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(this.video.videoWidth * scale);
        canvas.height = Math.round(this.video.videoHeight * scale);
        canvas.getContext('2d').drawImage(this.video, 0, 0, canvas.width, canvas.height);
        return canvas;
    }

    captureFrameBase64(canvas = this.snapshot()) {
        const frame = canvas.toDataURL('image/jpeg', 0.8);
        canvas.width = canvas.height = 0;
        if (!frame.startsWith('data:image/jpeg;base64,')) throw new Error('Capture failed. Restart the camera.');
        return frame;
    }
}
window.WebcamController = WebcamController;

// Local pose guidance only. The staff server still checks the captured pixels.
class PoseGuide {
    static async load(base, descriptors = false) {
        if (!window.faceapi) {
            await new Promise((resolve, reject) => {
                const script = document.createElement('script');
                script.src = base + '/face-api.js';
                script.onload = resolve;
                script.onerror = () => reject(new Error('Camera guide unavailable. Retry the check.'));
                document.head.append(script);
            });
        }
        await faceapi.tf.setBackend('cpu');
        await faceapi.tf.ready();
        const nets = [faceapi.nets.tinyFaceDetector, faceapi.nets.faceLandmark68TinyNet];
        if (descriptors) nets.push(faceapi.nets.faceRecognitionNet);
        await Promise.all(nets.map(net => net.loadFromUri(base)));
    }

    static matches(face, prompt) {
        const points = face.landmarks.positions;
        const eye = (a,b) => ({x:(points[a].x+points[b].x)/2, y:(points[a].y+points[b].y)/2});
        const a = eye(36,39), b = eye(42,45), nose = points[30];
        const dx = b.x-a.x, dy = b.y-a.y;
        if (dx < 10) return false;
        const roll = dy/dx;
        const yaw = ((nose.x-(a.x+b.x)/2)*dx+(nose.y-(a.y+b.y)/2)*dy)/(dx*dx+dy*dy);
        if (!Number.isFinite(yaw) || Math.abs(yaw)>.75 || Math.abs(roll)>.65) return false;
        if (prompt==='center') return Math.abs(yaw)<=.10 && Math.abs(roll)<=.12;
        if (prompt==='left' || prompt==='right')
            return Math.abs(roll)<=.16 && (prompt==='left'?yaw:-yaw)>=.16;
        return Math.abs(yaw)<=.14 && (prompt==='tilt-left'?roll:-roll)>=.24;
    }

    static async inspect(canvas, prompt) {
        const faces = await faceapi.detectAllFaces(canvas,
            new faceapi.TinyFaceDetectorOptions({inputSize:224, scoreThreshold:0.5}))
            .withFaceLandmarks(true);
        if (faces.length !== 1) return 'Keep exactly one face in view.';
        const {width,height} = faces[0].detection.box;
        if (Math.min(width,height) < 100) return 'Move a little closer.';
        return this.matches(faces[0], prompt) ? '' : 'Adjust your pose.';
    }

    static async wait(camera, prompt, current, feedback) {
        const deadline = performance.now()+20000;
        const valid = () => current() && !document.hidden && performance.now()<deadline;
        const delay = ms => new Promise(resolve => setTimeout(resolve,ms));
        // Let the passenger read the instruction, then look for consecutive matches.
        await delay(650);
        let held = false, lastFrame = null;
        while (valid()) {
            if (!camera.hasFrame()) {
                held = false;
                feedback('Waiting for live video…');
            } else if (camera.frameNumber() === lastFrame) {
                feedback('Waiting for a new camera frame…');
            } else {
                lastFrame = camera.frameNumber();
                const canvas = camera.snapshot();
                const hint = await this.inspect(canvas,prompt);
                if (!valid()) return null;
                if (!hint && held) return canvas;
                canvas.width = canvas.height = 0;
                held = !hint;
                feedback(hint || 'Hold still…');
            }
            await delay(350);
        }
        return null;
    }
}
