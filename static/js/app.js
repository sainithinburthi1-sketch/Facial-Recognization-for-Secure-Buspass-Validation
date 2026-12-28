'use strict';
const $ = id => document.getElementById(id);
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const admin = document.body.dataset.role === 'admin';
const faceAvailable = document.body.dataset.face === 'yes';
const webcam = new WebcamController($('webcamVideo'));
const money = value => value == null ? '—' : new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'}).format(value/100);
let cameraPending = false;
let selected = null, requestId = null, busy = false, editing = null, enrollment = null, registration = null, registrationTimer, holderOffset = 0, logOffset = 0;

async function api(path, method='GET', body) {
    const headers = {'X-CSRF-Token':csrf};
    const opts = {method, headers, credentials:'same-origin', cache:'no-store'};
    if (body !== undefined) {headers['Content-Type']='application/json'; opts.body=JSON.stringify(body);}
    const res=await fetch(document.body.dataset.base+path,opts);
    if (res.status===401) {location.assign(document.body.dataset.base+'/login'); throw new Error('Session expired.');}
    let data;
    try {data=await res.json();} catch {throw new Error('Unexpected server response.');}
    if (!res.ok || !data.success) throw new Error(data.error || 'Request failed.');
    return data;
}
function message(id,text,error=false) { const node=$(id); if(node){node.textContent=text;node.classList.toggle('error',error);} }
function status(text,kind='ready') { const node=$('validationStatus');node.textContent=text;node.className=`result-banner banner-${kind}`; }
function cell(row,value) { const td=document.createElement('td');td.textContent=value??'—';row.append(td);return td; }
function button(parent,label,handler){const b=document.createElement('button');b.type='button';b.className='btn-secondary';b.textContent=label;b.addEventListener('click',handler);parent.append(b);return b;}
function emptyRows(body,span,text){ const tr=document.createElement('tr');const td=cell(tr,text);td.colSpan=span;body.append(tr); }
function renderDetails(p){ const dl=$('passDetails');dl.replaceChildren();dl.hidden=!p;if(!p)return;for(const [label,value] of [['Name',p.name],['Type',p.pass_type],['Route',p.route],['Expiry',p.expiry_date],['Balance',money(p.balance_paise)],['Prepaid rides',p.rides_left]]){const dt=document.createElement('dt');dt.textContent=label;const dd=document.createElement('dd');dd.textContent=value;dl.append(dt,dd);} }
const poseInstructions = {
    center: 'Look straight ahead with your head upright.',
    left: 'Turn your face slightly to your left. Keep your eyes level.',
    right: 'Turn your face slightly to your right. Keep your eyes level.',
    'tilt-left': 'Look forward and tilt your left ear toward your left shoulder.',
    'tilt-right': 'Look forward and tilt your right ear toward your right shoulder.'
};
let motionStep = null, proof = null, motionTimer;
function resetMotion() {
    clearTimeout(motionTimer);
    proof = motionStep = null;
    if (faceAvailable) {
        $('compareFace').textContent = 'Start motion check';
        $('compareResult').hidden = true;
    }
}
function motionMessage(text, error=false) {
    $('compareResult').hidden = false;
    message('compareResult', text, error);
}
function controls(){
    $('checkForm').querySelector('button').disabled=busy;
    const ready = selected && (!selected.enrolled || proof);
    $('confirmProof').disabled=!ready||busy;
    $('confirmRide').disabled=!ready||busy||!$('confirmProof').checked;
 if(faceAvailable){
    const comparing = !!selected?.enrolled && !proof;
    const enrolling = admin && !!enrollment;
    const active = !!webcam.stream && !cameraPending;
    $('cameraTitle').textContent = enrolling ? 'Enroll passenger face' : 'Face and motion check';
    $('comparisonIntro').hidden = enrolling;
    $('compareFace').hidden = enrolling;
    $('compareConsent').disabled = !comparing || busy;
    const allowed = (comparing && $('compareConsent').checked) ||
        (enrolling && $('enrollConsent').checked);
    $('cameraFacing').disabled = busy || active || cameraPending;
    $('startCamera').disabled = busy || !allowed || active || cameraPending;
    $('startCamera').textContent = cameraPending ? 'Starting…' : 'Start camera';
    $('stopCamera').disabled = !active && !cameraPending;
    $('stopCamera').textContent = cameraPending ? 'Cancel start' : 'Stop camera';
    $('livePreview').hidden = !active && !cameraPending;
    $('compareFace').disabled = !comparing || !active || !allowed || busy;
    if (admin) {
        $('enrollmentIntro').hidden = $('enrollmentActions').hidden = !enrolling;
        $('enrollConsent').disabled = !enrolling || busy;
        $('cancelEnrollment').disabled = busy;
        $('captureSample').disabled = !enrolling || !active || !allowed || !!registration?.proof || busy;
        $('resetSamples').disabled = !registration || busy;
        $('saveEnrollment').disabled = !enrolling || !active || !allowed || !registration?.proof || busy;
        $('captureSample').textContent = registration?.proof ? 'Check passed' :
            registration ? 'Capture pose ' + registration.step + ' of ' + registration.total : 'Start enrollment check';
    }
 }
}

function beginEnrollment(p) {
    if (busy || cameraPending) return;
    clearSelection();
    enrollment = p.pass_id;
    message('enrollSelection',p.name + ' · ' + p.pass_id);
    message('cameraStatus','Confirm enrollment consent above to enable Start camera.');
    status('Enrollment selected. Check a pass again before confirming a ride.');
    controls();
    $('cameraPanel').scrollIntoView({block:'start'});
    $('enrollConsent').focus({preventScroll:true});
}

function discardRegistration(step) {
    const token = step?.token || step?.proof;
    if (token) api('/api/enroll_face/cancel','POST',{token}).catch(() => {});
}

function resetRegistration() {
    clearTimeout(registrationTimer);
    discardRegistration(registration);
    registration = null;
}

function stopStaffCamera() {
    if (!faceAvailable) return;
    resetMotion();
    webcam.stopCamera();
    resetRegistration();
    $('compareConsent').checked = false;
    if (admin) {
        $('enrollConsent').checked = false;
        message('enrollStatus', '');
    }
    message('compareResult', '');
    message('cameraStatus', 'Camera off. Unsaved samples cleared.');
    controls();
}
document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
        if (proof) status('Motion check cleared. Start again.');
        stopStaffCamera();
    }
});
document.querySelectorAll('[data-demo]').forEach(button => {
    button.addEventListener('click', () => {
        if (busy) return;
        $('passId').value = button.dataset.demo;
        $('checkForm').requestSubmit();
    });
});
function clearSelection(){
    stopStaffCamera();
    enrollment = null;
    message('enrollSelection','No passholder selected.');
window.localFaceReset?.();selected=null;requestId=null;$('confirmProof').checked=false;renderDetails(null);if(faceAvailable){$('compareConsent').checked=false;message('compareResult','');}controls();}
$('passId').addEventListener('input',()=>{clearSelection();status('Check the new pass ID.');});
$('confirmProof').addEventListener('change',controls);
$('checkForm').addEventListener('submit',async e=>{e.preventDefault();if(busy)return;clearSelection();busy=true;controls();const id=$('passId').value.trim().toUpperCase();try{const r=await api('/api/check','POST',{pass_id:id});if($('passId').value.trim().toUpperCase()!==id)return;renderDetails(r.passholder);status(r.message,r.status==='ELIGIBLE'?'ready':'invalid');if(r.status==='ELIGIBLE'){selected=r.passholder;
if (selected.enrolled) status(faceAvailable ? 'Enrolled pass. Complete the face and motion check before confirming.' : 'Motion check unavailable. This enrolled pass cannot be confirmed.',faceAvailable?'ready':'invalid');
requestId=crypto.randomUUID();window.localFaceSelect?.(id);}}catch(err){status(err.message,'invalid');}finally{busy=false;controls();}});
$('confirmRide').addEventListener('click',async()=>{if(!selected||busy||!$('confirmProof').checked)return;busy=true;controls();$('passId').disabled=true;try{const r=await api('/api/validate','POST',{pass_id:selected.pass_id,confirmed:true,request_id:requestId,proof});const v=r.validation;status(`${v.status}: ${v.message} Receipt ${v.transaction_id.slice(0,12)}`,v.status==='VALID'?'valid':'invalid');if(v.status==='VALID'){renderDetails({...selected,balance_paise:v.balance_after,rides_left:v.rides_after});}stopStaffCamera();window.localFaceReset?.();selected=null;requestId=null;$('confirmProof').checked=false;await refresh();if(admin)await loadHolders();}catch(err){status(`${err.message} Retry uses the same request ID.`,'invalid');}finally{busy=false;$('passId').disabled=false;controls();}});

async function refresh(){try{const [stats,logs]=await Promise.all([api('/api/stats'),api(`/api/logs?limit=50&offset=${logOffset}`)]);const s=stats.data;$('statTotal').textContent=s.total;$('statValid').textContent=s.valid;$('statDuplicate').textContent=s.duplicate;$('statRevenue').textContent=money(s.revenue_paise);const body=$('logRows');body.replaceChildren();for(const l of logs.data){const tr=document.createElement('tr');[new Date(l.timestamp*1000).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}),l.transaction_id.slice(0,12),l.pass_id,l.route,l.status,money(l.fare_paise),l.message].forEach(v=>cell(tr,v));body.append(tr);}if(!logs.data.length)emptyRows(body,7,'No receipts yet.');$('prevLogs').disabled=logOffset===0;$('nextLogs').disabled=logs.data.length<50;$('logPage').textContent=`Page ${Math.floor(logOffset/50)+1}`;message('refreshStatus','');}catch(err){message('refreshStatus',err.message,true);}}
$('refresh').addEventListener('click',refresh);$('prevLogs').addEventListener('click',()=>{logOffset=Math.max(0,logOffset-50);refresh();});$('nextLogs').addEventListener('click',()=>{logOffset+=50;refresh();});

if (faceAvailable) {
    webcam.onDisconnect = () => {
        stopStaffCamera();
        message('cameraStatus','Camera disconnected. Reconnect and confirm consent to restart.',true);
    };
    $('startCamera').addEventListener('click', async () => {
        if (cameraPending || busy || $('startCamera').disabled) return;
        cameraPending = true;
        controls();
        message('cameraStatus','Allow camera access in your browser. Waiting for live video…');
        try {
            if (!await webcam.startCamera($('cameraFacing').value)) return;
            message('cameraStatus', enrollment ? 'Camera ready. Select Start enrollment check.' :
                'Camera ready. Select Start motion check.');
            $('livePreview').scrollIntoView({block:'center'});
        } catch (err) {
            message('cameraStatus',err.message,true);
        } finally {
            cameraPending = false;
            controls();
        }
    });
    $('stopCamera').addEventListener('click',stopStaffCamera);
    function consentChanged(event) {
        if (!event.target.checked) stopStaffCamera();
        else message('cameraStatus','Choose a camera and select Start camera.');
        controls();
    }
    $('compareConsent').addEventListener('change',consentChanged);
    if (admin) {
        $('enrollConsent').addEventListener('change',consentChanged);
        $('cancelEnrollment').addEventListener('click', () => {
            clearSelection();
            $('directory').scrollIntoView({block:'start'});
        });
        $('captureSample').addEventListener('click', async () => {
            if (busy || !enrollment || !webcam.stream || registration?.proof || !$('enrollConsent').checked) return;
            const stream = webcam.stream, passenger = enrollment;
            busy = true;
            clearTimeout(registrationTimer);
            controls();
            try {
                const body = {pass_id:passenger, consent:true};
                if (registration) {
                    body.token = registration.token;
                    body.image = webcam.captureFrameBase64();
                }
                message('enrollStatus',registration ? 'Checking pose and face…' : 'Starting check…');
                const next = await api(registration ? '/api/enroll_face/capture' : '/api/enroll_face/start','POST',body);
                if (webcam.stream !== stream || passenger !== enrollment || document.hidden) {
                    discardRegistration(next);
                    return;
                }
                registration = next;
                message('enrollStatus',next.proof ?
                    'All six poses passed. Verify the passenger’s physical proof and select Save template within 45 seconds.' :
                    poseInstructions[next.prompt] + ' Hold for a second, then capture within 20 seconds.');
                registrationTimer = setTimeout(() => {
                    stopStaffCamera();
                    message('enrollStatus','Check expired. Confirm consent and restart.',true);
                }, (next.expires_in || 20)*1000);
            } catch (err) {
                if (webcam.stream === stream) {
                    resetRegistration();
                    message('enrollStatus',err.message + ' Select Start enrollment check to retry.',true);
                }
            } finally {
                busy = false;
                controls();
            }
        });
        $('resetSamples').addEventListener('click',() => {
            resetRegistration();
            message('enrollStatus','Check cleared. Select Start enrollment check.');
            controls();
        });
        $('saveEnrollment').addEventListener('click',async () => {
            if (busy || !enrollment || !registration?.proof || !$('enrollConsent').checked) return;
            clearTimeout(registrationTimer);
            busy = true;
            controls();
            message('enrollStatus','Saving the verified template…');
            try {
                const r = await api('/api/enroll_face','POST',{
                    pass_id:enrollment,consent:true,proof:registration.proof
                });
                registration = null;
                stopStaffCamera();
                enrollment = null;
                $('savedEnroll').hidden = true;
                message('adminMessage',r.message);
                message('cameraStatus',r.message);
                await loadHolders();
            } catch (err) {
                stopStaffCamera();
                message('enrollStatus',err.message + ' Check enrollment status before retrying.',true);
            } finally {
                busy = false;
                controls();
            }
        });
    }
    $('compareFace').addEventListener('click', async () => {
        if (!selected?.enrolled || !$('compareConsent').checked || busy || !webcam.stream) return;
        const stream = webcam.stream, passenger = selected;
        busy = true;
        controls();
        clearTimeout(motionTimer);
        try {
            const body = {pass_id:passenger.pass_id, consent:true};
            if (motionStep) {
                body.token = motionStep.token;
                body.image = webcam.captureFrameBase64();
            }
            motionMessage('Checking…');
            const result = await api(motionStep ? '/api/face/compare' : '/api/face/start','POST',body);
            if (webcam.stream !== stream || passenger !== selected || document.hidden) return;
            if (result.proof) {
                stopStaffCamera();
                proof = result.proof;
                $('confirmProof').checked = false;
                const note = 'Face and motion matched. Inspect physical proof and confirm within 45 seconds.';
                motionMessage(note);
                status(note, 'valid');
                motionTimer = setTimeout(() => {
                    resetMotion();
                    $('confirmProof').checked = false;
                    status('Motion check expired. Start again.', 'invalid');
                    controls();
                }, result.expires_in*1000);
                return;
            }
            motionStep = result;
            $('compareFace').textContent = 'Capture pose ' + result.step + ' of ' + result.total;
            motionMessage(poseInstructions[result.prompt] + ' Hold for a second, then capture.');
            motionTimer = setTimeout(() => {
                stopStaffCamera();
                motionMessage('Time expired. Confirm consent and start again.', true);
            }, 20000);
        } catch(err) {
            if (webcam.stream !== stream) return;
            resetMotion();
            motionMessage(err.message + ' Start a new motion check.', true);
        } finally {
            busy=false;
            controls();
        }
    });
}

let holderQuery = '', holderRequest = 0;
if (admin) {
    function search(query) {
        holderQuery = query;
        holderOffset = 0;
        loadHolders();
    }
    $('holderSearch').addEventListener('submit', event => {
        event.preventDefault();
        search($('holderQuery').value.trim());
    });
    $('holderSearch').addEventListener('reset', () => search(''));
}

async function loadHolders() {
    if (!admin) return;
    const current = ++holderRequest;
    const body = $('holderRows');
    body.replaceChildren();
    $('prevHolders').disabled = $('nextHolders').disabled = true;
    message('searchStatus', 'Loading passholders…');
    try {
        const suffix = '?offset=' + holderOffset;
        const r = holderQuery
            ? await api('/api/passholders/search' + suffix, 'POST', {query:holderQuery})
            : await api('/api/passholders' + suffix);
        if (current !== holderRequest) return;
        if (!r.data.length && holderOffset) {
            holderOffset -= 100;
            return loadHolders();
        }
        message('searchStatus', r.data.length + ' shown on this page' + (holderQuery ? ' · Filter applied' : ''));
        for(const p of r.data){const tr=document.createElement('tr');[p.pass_id,p.name,p.pass_type,p.route,p.expiry_date,`${money(p.balance_paise)} / ${p.rides_left}`,p.status,p.enrolled?'Enrolled':'None'].forEach(v=>cell(tr,v));const actions=cell(tr,'');actions.className='table-actions';button(actions,'Edit',()=>openForm(p));button(actions,'Access',()=>accountMode('passenger',p.pass_id));if(faceAvailable)button(actions,'Enroll',()=>beginEnrollment(p));if(p.enrolled)button(actions,'Revoke template',async()=>{if(!confirm('Delete this biometric template?'))return;try{await api(`/api/face/${encodeURIComponent(p.pass_id)}`,'DELETE');message('adminMessage','Template revoked.');clearSelection();await loadHolders();}catch(err){message('adminMessage',err.message,true);}});button(actions,'Delete',async()=>{if(!confirm(`Delete ${p.pass_id} and its stored face template? Historical receipts remain.`))return;try{await api(`/api/passholders/${p.id}`,'DELETE');message('adminMessage','Pass deleted.');if(faceAvailable)$('savedEnroll').hidden=true;clearSelection();await loadHolders();}catch(err){message('adminMessage',err.message,true);}});body.append(tr);}if(!r.data.length)emptyRows(body,9,holderQuery?'No matching passholders.':'No passholders.');$('prevHolders').disabled=holderOffset===0;$('nextHolders').disabled=!r.has_more;$('holderPage').textContent=`Page ${Math.floor(holderOffset/100)+1}`;
    } catch (err) {
        if (current === holderRequest) message('searchStatus',err.message,true);
    }
}
function openForm(p=null){editing=p;const form=$('passForm');form.reset();form.hidden=false;$('formTitle').textContent=p?'Edit passholder':'Add new passenger';$('regName').value=p?.name??'';$('regPassId').value=p?.pass_id??'';$('regPassId').disabled=!!p;$('regType').value=p?.pass_type??'Standard Pass';$('regRoute').value=p?.route??'All Routes';$('regExpiry').value=p?.expiry_date??'';$('regBalance').value=(p?.balance_paise??0)/100;$('regRides').value=p?.rides_left??0;$('regStatus').value=p?.status??'ACTIVE';message('formMessage','');$('regName').focus();}
if(admin){$('newPass').addEventListener('click',()=>openForm());$('cancelPass').addEventListener('click',()=>{$('passForm').hidden=true;editing=null;});$('prevHolders').addEventListener('click',()=>{holderOffset=Math.max(0,holderOffset-100);loadHolders();});$('nextHolders').addEventListener('click',()=>{holderOffset+=100;loadHolders();});$('passForm').addEventListener('submit',async e=>{e.preventDefault();const btn=e.submitter;btn.disabled=true;const p={name:$('regName').value,pass_id:$('regPassId').value,pass_type:$('regType').value,route:$('regRoute').value,expiry_date:$('regExpiry').value,balance_paise:Math.round(Number($('regBalance').value)*100),rides_left:Number($('regRides').value),status:$('regStatus').value};if(editing)p.version=editing.version;try{const saved=await api(editing?`/api/passholders/${editing.id}`:'/api/passholders',editing?'PUT':'POST',p);$('passForm').hidden=true;editing=null;message('adminMessage','Pass saved. ID: '+saved.data.pass_id+'. Choose Access to set a passenger password.');clearSelection();
if (faceAvailable) {
    const button = $('savedEnroll');
    button.textContent = 'Enroll face · ' + saved.data.pass_id;
    button.onclick = () => beginEnrollment(saved.data);
    button.hidden = false;
    button.scrollIntoView({block:'center'});
}
await loadHolders();}catch(err){message('formMessage',err.message,true);}finally{btn.disabled=false;}});}
window.addEventListener('pagehide',stopStaffCamera);
refresh();
if (admin) {
    loadHolders();
    if (location.hash === '#add-passenger') {
        openForm();
        history.replaceState(null, '', location.pathname + location.search);
    }
}
controls();

function accountMode(kind, identifier='') {
    const conductor=kind==='conductor';
    $('kind').value=kind;
    $('accountLabel').textContent=conductor?'Conductor username':'Pass ID';
    $('accountId').value=identifier;
    $('newPassword').value='';
    $('routeLabel').hidden=!conductor;
    $('issue').textContent=conductor?'Create conductor':'Set passenger password';
    message('accountResult','');
    if(identifier) $('newPassword').focus();
}
if(admin) {
    $('kind').addEventListener('change',()=>accountMode($('kind').value));
    $('accountForm').addEventListener('submit',async event=>{
        event.preventDefault();
        const identifier=$('accountId').value.trim(), kind=$('kind').value;
        if(kind==='passenger' && !confirm('Set or replace the password for '+identifier+' and sign out previous passenger sessions?')) return;
        $('issue').disabled=true;
        try {
            const result=await api('/api/accounts','POST',{kind,identifier,password:$('newPassword').value,route:$('accountRoute').value});
            message('accountResult',result.message);
        } catch(error) {
            message('accountResult',error.message,true);
        } finally {
            $('newPassword').value='';
            $('issue').disabled=false;
        }
    });
}
