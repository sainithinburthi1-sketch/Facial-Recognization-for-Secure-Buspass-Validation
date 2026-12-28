'use strict';
const $ = id => document.getElementById(id);
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const admin = document.body.dataset.role === 'admin';
const faceAvailable = document.body.dataset.face === 'yes';
const webcam = new WebcamController($('webcamVideo'));
const money = value => value == null ? '—' : new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'}).format(value/100);
let cameraPending = false;
let selected = null, requestId = null, busy = false, editing = null, enrollment = null, frames = [], holderOffset = 0, logOffset = 0;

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
function controls(){ $('checkForm').querySelector('button').disabled=busy; $('confirmProof').disabled=!selected||busy;$('confirmRide').disabled=!selected||busy||!$('confirmProof').checked;
 if(faceAvailable){
    const comparing = !!selected?.enrolled;
    $('compareConsent').disabled = !comparing || busy;
    if (admin) $('enrollConsent').disabled = !enrollment || busy;
    const allowed = (comparing && $('compareConsent').checked) ||
        (admin && enrollment && $('enrollConsent').checked);
    $('startCamera').disabled = busy || !allowed || !!webcam.stream || cameraPending;
    $('compareFace').disabled=!selected||!selected.enrolled||!webcam.stream||!$('compareConsent').checked||busy;$('stopCamera').disabled=!webcam.stream;if(admin){$('captureSample').disabled=!enrollment||!webcam.stream||!$('enrollConsent').checked||frames.length>=3||busy;$('saveEnrollment').disabled=!enrollment||frames.length!==3||!$('enrollConsent').checked||busy; $('captureSample').textContent=`Capture sample (${frames.length}/3)`;}} }
function stopStaffCamera() {
    if (!faceAvailable) return;
    webcam.stopCamera();
    frames = [];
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
    if (document.hidden) stopStaffCamera();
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
$('checkForm').addEventListener('submit',async e=>{e.preventDefault();if(busy)return;clearSelection();busy=true;controls();const id=$('passId').value.trim().toUpperCase();try{const r=await api('/api/check','POST',{pass_id:id});if($('passId').value.trim().toUpperCase()!==id)return;renderDetails(r.passholder);status(r.message,r.status==='ELIGIBLE'?'ready':'invalid');if(r.status==='ELIGIBLE'){selected=r.passholder;requestId=crypto.randomUUID();window.localFaceSelect?.(id);}}catch(err){status(err.message,'invalid');}finally{busy=false;controls();}});
$('confirmRide').addEventListener('click',async()=>{if(!selected||busy||!$('confirmProof').checked)return;busy=true;controls();$('passId').disabled=true;try{const r=await api('/api/validate','POST',{pass_id:selected.pass_id,confirmed:true,request_id:requestId});const v=r.validation;status(`${v.status}: ${v.message} Receipt ${v.transaction_id.slice(0,12)}`,v.status==='VALID'?'valid':'invalid');if(v.status==='VALID'){renderDetails({...selected,balance_paise:v.balance_after,rides_left:v.rides_after});}stopStaffCamera();window.localFaceReset?.();selected=null;requestId=null;$('confirmProof').checked=false;await refresh();if(admin)await loadHolders();}catch(err){status(`${err.message} Retry uses the same request ID.`,'invalid');}finally{busy=false;$('passId').disabled=false;controls();}});

async function refresh(){try{const [stats,logs]=await Promise.all([api('/api/stats'),api(`/api/logs?limit=50&offset=${logOffset}`)]);const s=stats.data;$('statTotal').textContent=s.total;$('statValid').textContent=s.valid;$('statDuplicate').textContent=s.duplicate;$('statRevenue').textContent=money(s.revenue_paise);const body=$('logRows');body.replaceChildren();for(const l of logs.data){const tr=document.createElement('tr');[new Date(l.timestamp*1000).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}),l.transaction_id.slice(0,12),l.pass_id,l.route,l.status,money(l.fare_paise),l.message].forEach(v=>cell(tr,v));body.append(tr);}if(!logs.data.length)emptyRows(body,7,'No receipts yet.');$('prevLogs').disabled=logOffset===0;$('nextLogs').disabled=logs.data.length<50;$('logPage').textContent=`Page ${Math.floor(logOffset/50)+1}`;message('refreshStatus','');}catch(err){message('refreshStatus',err.message,true);}}
$('refresh').addEventListener('click',refresh);$('prevLogs').addEventListener('click',()=>{logOffset=Math.max(0,logOffset-50);refresh();});$('nextLogs').addEventListener('click',()=>{logOffset+=50;refresh();});

if(faceAvailable){$('startCamera').addEventListener('click',async()=>{cameraPending=true;controls();try{if (!await webcam.startCamera()) return;message('cameraStatus','Camera ready. Capture only with passenger consent.');}catch(err){message('cameraStatus',`Camera unavailable: ${err.message}`,true);}finally{cameraPending=false;controls();}});$('stopCamera').addEventListener('click',stopStaffCamera);$('compareConsent').addEventListener('change',()=>{if(!$('compareConsent').checked)stopStaffCamera();controls();});$('compareFace').addEventListener('click',async()=>{if(!selected||!$('compareConsent').checked||busy)return;busy=true;controls();try{const r=await api('/api/face/compare','POST',{pass_id:selected.pass_id,consent:true,image:webcam.captureFrameBase64()});if (!$('compareConsent').checked || !webcam.stream) return;const c=r.comparison;message('compareResult',`${c.match?'Similarity above configured threshold':'Similarity below configured threshold'} (${c.similarity.toFixed(4)}). Not proof of liveness or authorization. Inspect physical proof.`,!c.match);}catch(err){message('compareResult',err.message,true);}finally{busy=false;controls();}});}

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
        for(const p of r.data){const tr=document.createElement('tr');[p.pass_id,p.name,p.pass_type,p.route,p.expiry_date,`${money(p.balance_paise)} / ${p.rides_left}`,p.status,p.enrolled?'Enrolled':'None'].forEach(v=>cell(tr,v));const actions=cell(tr,'');actions.className='table-actions';button(actions,'Edit',()=>openForm(p));button(actions,'Access',()=>accountMode('passenger',p.pass_id));if(faceAvailable)button(actions,'Enroll',()=>{if(busy)return;clearSelection();status('Enrollment selected. Check a pass again before confirming a ride.');enrollment=p.pass_id;frames=[];$('enrollConsent').checked=false;message('enrollSelection',`${p.name} · ${p.pass_id}`);message('enrollStatus','');controls();$('cameraPanel').scrollIntoView({behavior:'smooth'});});if(p.enrolled)button(actions,'Revoke template',async()=>{if(!confirm('Delete this biometric template?'))return;try{await api(`/api/face/${encodeURIComponent(p.pass_id)}`,'DELETE');message('adminMessage','Template revoked.');clearSelection();await loadHolders();}catch(err){message('adminMessage',err.message,true);}});button(actions,'Delete',async()=>{if(!confirm(`Delete ${p.pass_id} and its stored face template? Historical receipts remain.`))return;try{await api(`/api/passholders/${p.id}`,'DELETE');message('adminMessage','Pass deleted.');clearSelection();await loadHolders();}catch(err){message('adminMessage',err.message,true);}});body.append(tr);}if(!r.data.length)emptyRows(body,9,holderQuery?'No matching passholders.':'No passholders.');$('prevHolders').disabled=holderOffset===0;$('nextHolders').disabled=!r.has_more;$('holderPage').textContent=`Page ${Math.floor(holderOffset/100)+1}`;
    } catch (err) {
        if (current === holderRequest) message('searchStatus',err.message,true);
    }
}
function openForm(p=null){editing=p;const form=$('passForm');form.reset();form.hidden=false;$('formTitle').textContent=p?'Edit passholder':'Add new passenger';$('regName').value=p?.name??'';$('regPassId').value=p?.pass_id??'';$('regPassId').disabled=!!p;$('regType').value=p?.pass_type??'Standard Pass';$('regRoute').value=p?.route??'All Routes';$('regExpiry').value=p?.expiry_date??'';$('regBalance').value=(p?.balance_paise??0)/100;$('regRides').value=p?.rides_left??0;$('regStatus').value=p?.status??'ACTIVE';message('formMessage','');$('regName').focus();}
if(admin){$('newPass').addEventListener('click',()=>openForm());$('cancelPass').addEventListener('click',()=>{$('passForm').hidden=true;editing=null;});$('prevHolders').addEventListener('click',()=>{holderOffset=Math.max(0,holderOffset-100);loadHolders();});$('nextHolders').addEventListener('click',()=>{holderOffset+=100;loadHolders();});$('passForm').addEventListener('submit',async e=>{e.preventDefault();const btn=e.submitter;btn.disabled=true;const p={name:$('regName').value,pass_id:$('regPassId').value,pass_type:$('regType').value,route:$('regRoute').value,expiry_date:$('regExpiry').value,balance_paise:Math.round(Number($('regBalance').value)*100),rides_left:Number($('regRides').value),status:$('regStatus').value};if(editing)p.version=editing.version;try{const saved=await api(editing?`/api/passholders/${editing.id}`:'/api/passholders',editing?'PUT':'POST',p);$('passForm').hidden=true;editing=null;message('adminMessage','Pass saved. ID: '+saved.data.pass_id+'. Choose Access to set a passenger password.');clearSelection();await loadHolders();}catch(err){message('formMessage',err.message,true);}finally{btn.disabled=false;}});if(faceAvailable){$('enrollConsent').addEventListener('change',()=>{if(!$('enrollConsent').checked)stopStaffCamera();controls();});$('captureSample').addEventListener('click',()=>{try{frames.push(webcam.captureFrameBase64());message('enrollStatus',`${frames.length} of 3 samples captured. Move slightly before the next capture.`);}catch(err){message('enrollStatus',err.message,true);}controls();});$('resetSamples').addEventListener('click',()=>{frames=[];message('enrollStatus','Samples cleared.');controls();});$('saveEnrollment').addEventListener('click',async()=>{if(busy||!enrollment||frames.length!==3||!$('enrollConsent').checked)return;busy=true;controls();try{const r=await api('/api/enroll_face','POST',{pass_id:enrollment,consent:true,frames});message('enrollStatus',r.message);enrollment=null;message('enrollSelection','No passholder selected.');$('enrollConsent').checked=false;await loadHolders();}catch(err){message('enrollStatus',err.message,true);}finally{frames=[];busy=false;webcam.stopCamera();message('cameraStatus','Camera is off.');controls();}});}}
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
