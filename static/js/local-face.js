'use strict';
(() => {
    const el = id => document.getElementById(id);
    const video = el('localVideo'), consent = el('localConsent'), start = el('localStart');
    const stop = el('localStop'), scan = el('localScan'), clear = el('localClear');
    const camera = new WebcamController(video);
    const result = el('localResult');
    let pass = null, reference = null, timer, epoch = 0, pending = false, loading;
    function say(text, type='ready') {
        result.textContent = text;
        result.className = 'result-banner banner-' + type;
    }
    function update() {
        consent.disabled = !pass;
        start.disabled = !pass || !consent.checked || pending || !!camera.stream;
        scan.disabled = !camera.stream || pending || !consent.checked || !pass;
        scan.textContent = reference ? 'Compare face' : 'Save face reference';
        stop.disabled = !camera.stream;
        clear.disabled = !reference && !consent.checked;
        video.hidden = !camera.stream;
    }
    function pause() {
        epoch++;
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
            await camera.startCamera();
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
                say('Reference saved for ' + pass + '. Change your pose slightly and select Compare face.');
            } else {
                const distance = faceapi.euclideanDistance(reference,face.descriptor);
                const match = distance <= 0.5;
                say((match ? 'Face match' : 'Face mismatch') + ' for ' + pass +
                    ' · Distance ' + distance.toFixed(3) + ' (demo cutoff 0.500). Inspect proof separately.',
                    match ? 'valid' : 'invalid');
                pause();
            }
        } catch(err) { if (current === epoch) say(err.message,'invalid'); }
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
