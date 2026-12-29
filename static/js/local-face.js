'use strict';
(() => {
    const el = id => document.getElementById(id);
    const video = el('localVideo'), consent = el('localConsent'), start = el('localStart');
    const stop = el('localStop'), scan = el('localScan'), clear = el('localClear');
    const camera = new WebcamController(video);
    const result = el('localResult');
    let pass = null, reference = null, timer, epoch = 0, pending = false, loading;
    let poses = [];
    const samples = new Set();
    function resetPoses() {
        poses = [];
        samples.clear();
    }
    function say(text, type='ready') {
        result.textContent = text;
        result.className = 'result-banner banner-' + type;
    }
    function update() {
        consent.disabled = !pass;
        start.disabled = !pass || !consent.checked || pending || !!camera.stream;
        scan.disabled = !camera.stream || pending || !consent.checked || !pass;
        scan.textContent = poses.length ? 'Auto capture running…' : reference ? 'Start motion check' : 'Save face reference';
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
            loading ??= PoseGuide.load('/demo-models',true).catch(err => { loading = null; throw err; });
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
    async function descriptor(canvas) {
        const faces = await faceapi.detectAllFaces(canvas,
            new faceapi.TinyFaceDetectorOptions({inputSize:416,scoreThreshold:0.5}))
            .withFaceLandmarks(true).withFaceDescriptors();
        canvas.width = canvas.height = 0;
        if (faces.length !== 1) throw new Error('Show exactly one face in good light and retry.');
        const face = faces[0], box = face.detection.box;
        if (Math.min(box.width,box.height)<95) throw new Error('Move a little closer and retry.');
        if (face.descriptor.length!==128 || !face.descriptor.every(Number.isFinite))
            throw new Error('Please capture a clearer image.');
        return face;
    }

    scan.onclick = async () => {
        if (pending || !pass || !camera.stream || !consent.checked) return;
        const generation = epoch;
        const current = () => generation === epoch && !!camera.stream && consent.checked && !document.hidden;
        pending = true;
        update();
        try {
            if (!reference) {
                say('Checking the image on this device…');
                const face = await descriptor(camera.snapshot());
                if (!current()) return;
                reference = face.descriptor.slice();
                say('Reference saved for ' + pass + '. Select Start motion check.');
                return;
            }
            const moves = ['left','right','tilt-left','tilt-right'];
            while (moves.length) {
                const index = crypto.getRandomValues(new Uint32Array(1))[0] % moves.length;
                poses.push(moves.splice(index,1)[0]);
            }
            poses = ['center', ...poses, 'center'];
            update();
            while (poses.length && current()) {
                const prompt = poses[0];
                const label = 'Pose ' + (7-poses.length) + ' of 6 · ' + poseInstructions[prompt];
                say(label + ' Hold for automatic capture.');
                const frame = await PoseGuide.wait(camera,prompt,current,hint => say(label+' '+hint));
                if (!current()) return;
                if (!frame) throw new Error('Pose timed out. Restart the check.');
                say('Checking capture on this device…');
                const face = await descriptor(frame);
                if (!current()) return;
                const fingerprint = face.descriptor.join(',');
                if (samples.has(fingerprint) || faceapi.euclideanDistance(reference,face.descriptor) > 0.5 ||
                    !PoseGuide.matches(face,prompt)) {
                    throw new Error('Face or pose did not match. Restart the motion check.');
                }
                samples.add(fingerprint);
                poses.shift();
            }
            if (current()) {
                say('Face and motion matched for ' + pass + '. Demo only. Inspect physical proof.', 'valid');
                pause();
            }
        } catch(err) {
            if (current()) { resetPoses(); say(err.message,'invalid'); }
        } finally { pending = false; update(); }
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
