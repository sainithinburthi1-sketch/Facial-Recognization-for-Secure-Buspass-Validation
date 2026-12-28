'use strict';
class WebcamController {
    constructor(video) { this.video = video; this.generation = 0; this.stream = null; }
    async startCamera() {
        if (!this.video || !navigator.mediaDevices?.getUserMedia) throw new Error('Camera access requires HTTPS or localhost.');
        this.stopCamera();
        const generation = this.generation;
        const stream = await navigator.mediaDevices.getUserMedia({video: {width: {ideal: 640}, height: {ideal: 480}, facingMode: 'user'}, audio: false});
        if (generation !== this.generation) {
            stream.getTracks().forEach(track => track.stop());
            return false;
        }
        this.stream = stream;
        try { this.video.srcObject = stream; await this.video.play(); }
        catch (err) {
            if (generation !== this.generation) return false;
            this.stopCamera();
            throw err;
        }
        return generation === this.generation;
    }
    stopCamera() {
        this.generation++;
        this.stream?.getTracks().forEach(track => track.stop());
        this.stream = null;
        if (this.video) this.video.srcObject = null;
    }
    captureFrameBase64() {
        if (!this.stream || !this.video.videoWidth || !this.video.videoHeight) throw new Error('Start the camera first.');
        const scale = Math.min(1, 960 / Math.max(this.video.videoWidth, this.video.videoHeight));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(this.video.videoWidth * scale); canvas.height = Math.round(this.video.videoHeight * scale);
        canvas.getContext('2d').drawImage(this.video, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL('image/jpeg', 0.8);
    }
}
window.WebcamController = WebcamController;
