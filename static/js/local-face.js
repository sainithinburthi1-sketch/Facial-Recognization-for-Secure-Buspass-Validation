'use strict';
(() => {
    const el = id => document.getElementById(id);
    const video = el('localVideo'), consent = el('localConsent'), start = el('localStart');
    const stop = el('localStop'), scan = el('localScan'), clear = el('localClear');
    const camera = new WebcamController(video);
    const result = el('localResult');
    let pass = null, reference = null, timer, epoch = 0, pending = false, loading;
    let poses = [], deadline = 0, earliest = 0;
    const samples = new Set();
    function resetPoses() {
        poses = [];
        samples.clear();
    }
    function promptPose() {
        const now = performance.now();
        deadline = now + 20000;
        earliest = now + 550;
        say('Step ' + (7-poses.length) + '/6 · ' + poseInstructions[poses[0]] +
            ' Hold for a second, then capture within 20 seconds.');
    }
    function checkPose(face, prompt) {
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
    function say(text, type='ready') {
        result.textContent = text;
        result.className = 'result-banner banner-' + type;
    }
    function update() {
        consent.disabled = !pass;
        start.disabled = !pass || !consent.checked || pending || !!camera.stream;
        scan.disabled = !camera.stream || pending || !consent.checked || !pass;
        scan.textContent = poses.length ? 'Capture pose' : reference ? 'Start motion check' : 'Save face reference';
        stop.disabled = !camera.stream;
        clear.disabled = !reference && !consent.checked;
        video.hidden = !camera.stream;
    }
    function pause() {
        epoch++;
        resetPoses();
        camera.stopCamera();
        update();
    }
    function forget() {
        pause();
        clearTimeout(timer);
        reference?.fill(0);
        reference = null;
        consent.checked = false;
        update();
        say(pass ? 'Face data cleared. You can start again.' : 'Waiting for an eligible pass.');
    }
    window.localFaceReset = () => { pass = null; forget(); };
    window.localFaceSelect = id => {
        forget();
        pass = id;
        say(id + ' selected. Give consent and start your camera.');
        update();
    };
    async function models() {
        if (typeof faceapi === 'undefined') {
            await new Promise((resolve, reject) => {
                const script = document.createElement('script');
                script.src = '/demo-models/face-api.js';
                script.onload = resolve;
                script.onerror = () => reject(new Error('Model download failed. Please retry.'));
                document.head.append(script);
            });
        }
        await faceapi.tf.setBackend('cpu');
        await faceapi.tf.ready();
        await Promise.all([faceapi.nets.tinyFaceDetector,faceapi.nets.faceLandmark68TinyNet,
            faceapi.nets.faceRecognitionNet].map(net => net.loadFromUri('/demo-models')));
    }
    camera.onDisconnect = () => {
        pause();
        say('Camera disconnected. Reconnect it and restart.', 'invalid');
    };
    consent.onchange = () => consent.checked ? update() : forget();
    start.onclick = async () => {
        const current = ++epoch;
        pending = true;
        update();
        try {
            say('Loading face recognition on your device…');
            loading ??= models().catch(err => { loading = null; throw err; });
            await loading;
            if (epoch !== current) return;
            say('Allow camera access when prompted.');
            video.hidden = false;
            if (!await camera.startCamera()) return;
            if (epoch !== current) { camera.stopCamera(); return; }
            say('Look straight at the camera. Keep only your own face in the frame.');
            clearTimeout(timer);
            timer = setTimeout(forget, 300000);
        } catch (err) {
            if (epoch === current) say(err.name === 'NotAllowedError' ?
                'Camera permission denied. Allow camera access in site settings and retry.' :
                'Could not start. ' + err.message, 'invalid');
        } finally { pending = false; update(); }
    };
    scan.onclick = async () => {
        if (reference && !poses.length) {
            const moves = ['left','right','tilt-left','tilt-right'];
            while (moves.length) {
                const index = crypto.getRandomValues(new Uint32Array(1))[0] % moves.length;
                poses.push(moves.splice(index,1)[0]);
            }
            poses = ['center', ...poses, 'center'];
            promptPose();
            update();
            return;
        }
        const captured = performance.now();
        if (poses.length && captured < earliest) return;
        const current = epoch;
        pending = true;
        update();
        say('Checking the image on this device…');
        try {
            const canvas = document.createElement('canvas');
            const scale = Math.min(1,640 / Math.max(video.videoWidth,video.videoHeight));
            canvas.width = Math.round(video.videoWidth*scale);
            canvas.height = Math.round(video.videoHeight*scale);
            canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
            const faces = await faceapi.detectAllFaces(canvas,
                new faceapi.TinyFaceDetectorOptions({inputSize:416, scoreThreshold:0.5}))
                .withFaceLandmarks(true).withFaceDescriptors();
            canvas.width = canvas.height = 0;
            if (current !== epoch) return;
            if (faces.length !== 1) throw new Error('Show exactly one face in good light and retry.');
            const face = faces[0], box = face.detection.box;
            if (Math.min(box.width,box.height)<95) throw new Error('Move a little closer and retry.');
            if (face.descriptor.length!==128 || !face.descriptor.every(Number.isFinite))
                throw new Error('Please capture a clearer image.');
            if (!reference) {
                reference = face.descriptor.slice();
                say('Reference saved for ' + pass + '. Select Start motion check.');
            } else {
                const fingerprint = face.descriptor.join(',');
                if (captured > deadline || samples.has(fingerprint) ||
                    faceapi.euclideanDistance(reference,face.descriptor) > 0.5 ||
                    !checkPose(face,poses[0])) {
                    throw new Error('Face, timing or pose did not match. Restart the motion check.');
                }
                samples.add(fingerprint);
                poses.shift();
                if (poses.length) promptPose();
                else {
                    say('Face and motion matched for ' + pass + '. Demo only. Inspect physical proof.', 'valid');
                    pause();
                }
            }
        } catch(err) {
            if (current === epoch) { resetPoses(); say(err.message,'invalid'); }
        }
        finally { pending = false; update(); }
    };
    stop.onclick = () => { pause(); say('Camera off. Restart to continue or clear face data.'); };
    clear.onclick = forget;
    document.addEventListener('visibilitychange', () => {
        if (document.hidden && (camera.stream || pending)) { pause(); say('Camera paused. Restart when ready.'); }
    });
    window.addEventListener('pagehide',forget);
    document.querySelector('form[action="/logout"]').addEventListener('submit',forget);
    update();
})();
