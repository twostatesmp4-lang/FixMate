const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

let ws, micCtx, playCtx, stream, node, micAn, playAn, nextTime = 0,
    sources = [];
let running = false,
    startedAt = 0,
    paused = false,
    alertUntil = 0,
    timerId = null;
let lastRole = null,
    bubble = null,
    bubbleCap = '';
let steps = [],
    cur = 0;
let sid = Math.random().toString(36).slice(2) + Date.now().toString(36),
    jobStart = 0,
    jobClosed = false;

// ---------- small helpers ----------
function setStatus(t, cls) { const s = $('status');
    s.textContent = t;
    s.className = 'chip ' + (cls || ''); }

function feed(kind, html) {
    const li = document.createElement('li');
    const t = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    li.innerHTML = `<time>${t}</time><span class="k ${kind}"></span><span>${html}</span>`;
    $('feed').prepend(li);
}

function addText(role, text) {
    if (role !== lastRole || !bubble) {
        bubble = document.createElement('div');
        bubble.className = 'bubble ' + role;
        $('log').appendChild(bubble);
        lastRole = role;
        if (role === 'agent') bubbleCap = '';
        else $('you').textContent = '';
    }
    bubble.textContent += text;
    if (role === 'agent') { bubbleCap += text;
        $('cap').textContent = bubbleCap; } else { $('you').textContent = 'You: ' + bubble.textContent; }
    $('log').scrollTop = $('log').scrollHeight;
}

function renderPlan() {
    $('planph').style.display = steps.length ? 'none' : 'block';
    $('plan').innerHTML = steps.map((s, i) =>
        `<li class="${i < cur ? 'done' : i === cur ? 'now' : ''}"><span class="dot">${i < cur ? '&#10003;' : i + 1}</span><span>${esc(s)}</span></li>`).join('');
    const done = Math.min(cur, steps.length);
    $('prog').style.width = steps.length ? (done / steps.length * 100) + '%' : '0';
    $('stepcount').textContent = steps.length ? `${Math.min(cur + 1, steps.length)} / ${steps.length}` : '';
}

function showSource(hit, query) {
    if (hit) {
        $('srcph').style.display = 'none';
        $('src').style.display = 'block';
        $('pg').textContent = 'p. ' + hit.page;
        $('srcname').textContent = hit.source || '';
        $('snip').textContent = String(hit.text || '').replace(/\s+/g, ' ').slice(0, 340) + '…';
    } else {
        $('srcph').style.display = 'block';
        $('src').style.display = 'none';
        $('srcph').innerHTML = `<b style="color:var(--amber)">No match in the manuals for "${esc(query)}".</b> I will say I am not sure instead of guessing.`;
    }
}

function showPart(p) {
    $('partsph').style.display = 'none';
    const d = document.createElement('div');
    d.className = 'part';
    d.innerHTML = `<span><b>${esc(p.name)}</b><br><small style="color:var(--muted)">Rs ${esc(p.price_inr)}</small></span>` +
        (p.qty > 0 ? `<span class="ok">${esc(p.qty)} in stock</span>` : `<span class="no">Out of stock</span>`);
    $('parts').prepend(d);
}

function showAlert(hazard, action) {
    $('alertText').textContent = `${hazard}. ${action || 'Stop work and make the area safe first.'}`;
    $('alertBar').style.display = 'block';
    alertUntil = performance.now() + 12000;
    setTimeout(() => { if (performance.now() >= alertUntil) $('alertBar').style.display = 'none'; }, 12100);
}

// ---------- audio-reactive orb ----------
const cv = $('orb'),
    cx = cv.getContext('2d');
const PAL = {
    idle: [
        [66, 133, 244],
        [106, 168, 255]
    ],
    listen: [
        [66, 133, 244],
        [120, 175, 255]
    ],
    speak: [
        [66, 133, 244],
        [138, 180, 248]
    ],
    pause: [
        [251, 191, 36],
        [255, 140, 70]
    ],
    alert: [
        [255, 59, 79],
        [255, 110, 90]
    ]
};
let c1 = [66, 133, 244],
    c2 = [106, 168, 255],
    amp = 0,
    micLv = 0,
    agLv = 0,
    meterLit = 0;

function level(an) {
    if (!an) return 0;
    const b = new Uint8Array(an.fftSize);
    an.getByteTimeDomainData(b);
    let s = 0;
    for (let i = 0; i < b.length; i++) { const x = (b[i] - 128) / 128;
        s += x * x; }
    return Math.min(1, Math.sqrt(s / b.length) * 4);
}

function mode() {
    if (!running) return 'idle';
    if (performance.now() < alertUntil) return 'alert';
    if (sources.length) return 'speak';
    if (paused) return 'pause';
    return 'listen';
}
const lerp = (a, b, t) => a + (b - a) * t,
    mix = (c, t) => c.map((v, i) => lerp(v, t[i], 0.08));
const LAB = { idle: 'Tap to start', listen: 'Listening', speak: 'FixMate speaking', pause: 'Paused. Say ready to continue', alert: 'Safety alert' };
const CHIP = { idle: ['Idle', ''], listen: ['Listening', 'on'], speak: ['Speaking', 'talk'], pause: ['Paused', 'warn'], alert: ['Safety alert', 'red'] };

// ---------- flowing line background (port of the BackgroundPaths ribbon) ----------
const bgc = $('bg'),
    bx = bgc.getContext('2d');
const BG = {
    SAMPLES: 64,
    OVER: 0.06,
    COUNT: 42,
    SPREAD: 1,
    SLOPE: Math.tan(-8 * Math.PI / 180),
    T: 40,
    t0: 0,
    LAYERS: [{ w: 1, o: 0.22, ph: 0.6, pace: 0.7, part: 0.45 }, { w: 1.25, o: 0.34, ph: 0.3, pace: 0.85, part: 0.75 }, { w: 1.5, o: 0.5, ph: 0, pace: 1, part: 1 }],
    ptr: { x: 0, y: 0, amt: 0, on: false }
};
const BLUE = [66, 133, 244],
    REDC = [234, 67, 53];
window.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse') { BG.ptr.x = e.clientX;
        BG.ptr.y = e.clientY;
        BG.ptr.on = true; } });
window.addEventListener('pointerleave', () => { BG.ptr.on = false; });

function bgLineY(s, u, L, W, H, band) {
    const t = BG.T * L.pace,
        x = u * W;
    const center = H * 0.5 + BG.SLOPE * (x - W / 2) + band * 0.1 * Math.sin(Math.PI * 2 * (0.75 * u + 0.1) + L.ph + t * 0.35);
    const turn = 0.22 + 0.09 * Math.sin(t * 0.21 + L.ph),
        breathe = 0.3 * Math.sin(t * 0.5 + s * 4 + L.ph);
    return center + s * BG.SPREAD * band * Math.cos(Math.PI * (u - turn) + s * (0.6 + breathe) + L.ph);
}

function drawBg(ts, dt) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2),
        W = bgc.clientWidth,
        H = bgc.clientHeight;
    if (bgc.width !== Math.round(W * dpr)) { bgc.width = Math.round(W * dpr);
        bgc.height = Math.round(H * dpr); }
    bx.setTransform(dpr, 0, 0, dpr, 0, 0);
    bx.clearRect(0, 0, W, H);
    if (!BG.t0) BG.t0 = ts;
    BG.T += dt * (running ? 1.6 : 1);
    const p = BG.ptr;
    p.amt += ((p.on ? 1 : 0) - p.amt) * 0.08;
    const band = Math.min(H, W * 1.1),
        per = Math.round(BG.COUNT / 3);
    bx.lineCap = 'round';
    bx.lineJoin = 'round';
    BG.LAYERS.forEach((L, li) => {
        bx.lineWidth = L.w;
        for (let i = 0; i < per; i++) {
            const s = i / (per - 1) - 0.5;
            const local = Math.min(1, Math.max(0, (ts - BG.t0 - i * 40) / 1400)),
                drawn = 1 - Math.pow(1 - local, 3);
            if (drawn <= 0) continue;
            const last = Math.max(1, Math.ceil(BG.SAMPLES * drawn)),
                xs = [],
                ys = [];
            for (let k = 0; k <= last; k++) {
                const u = -BG.OVER + (k / BG.SAMPLES) * (1 + BG.OVER * 2),
                    x = u * W;
                let y = bgLineY(s, u, L, W, H, band);
                if (p.amt > 0.001) { const dx = x - p.x,
                        dy = y - p.y,
                        f = Math.exp(-(dx * dx + dy * dy) / 22500);
                    y += (dy / (Math.abs(dy) + 24)) * f * 56 * L.part * p.amt; }
                xs.push(x);
                ys.push(y);
            }
            const m = s + 0.5,
                w = Math.pow(m, 5) * 0.45,
                c = BLUE.map((v, j) => { const lb = v + ([138, 180, 248][j] - v) * m * 0.7; return lb + (REDC[j] - lb) * w; }); // blue on one edge of the ribbon, red on the other
            bx.strokeStyle = `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;
            bx.globalAlpha = L.o * (0.45 + 0.55 * (1 - Math.abs(s) * 2));
            bx.beginPath();
            bx.moveTo(xs[0], ys[0]);
            for (let k = 1; k < last; k++) bx.quadraticCurveTo(xs[k], ys[k], (xs[k] + xs[k + 1]) / 2, (ys[k] + ys[k + 1]) / 2);
            bx.lineTo(xs[last], ys[last]);
            bx.stroke();
        }
    });
    bx.globalAlpha = 1;
}
let lastTs = 0;
let lastMode = '';

function frame(ts) {
    const t = ts / 1000,
        m = mode();
    const dt = Math.min((ts - (lastTs || ts)) / 1000, 0.05);
    lastTs = ts;
    drawBg(ts, dt);
    if (m !== lastMode) { lastMode = m;
        $('stateLab').textContent = LAB[m];
        setStatus(CHIP[m][0], CHIP[m][1]); }
    micLv += (level(micAn) - micLv) * 0.25;
    agLv += (level(playAn) - agLv) * 0.3;
    const target = m === 'speak' ? agLv : m === 'listen' ? micLv : m === 'alert' ? 0.5 + 0.3 * Math.sin(t * 8) : 0.04;
    amp += (target - amp) * 0.2;
    const pal = PAL[m];
    c1 = mix(c1, pal[0]);
    c2 = mix(c2, pal[1]);
    const dpr = window.devicePixelRatio || 1,
        W = cv.clientWidth,
        H = cv.clientHeight;
    if (cv.width !== W * dpr) { cv.width = W * dpr;
        cv.height = H * dpr; }
    cx.setTransform(dpr, 0, 0, dpr, 0, 0);
    cx.clearRect(0, 0, W, H);
    const X = W / 2,
        Y = H / 2 - H * 0.02,
        R = W * 0.25 * (1 + Math.sin(t * 1.4) * 0.025);
    const rgb = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
    for (let i = 0; i < 3; i++) { // halo rings
        cx.beginPath();
        cx.arc(X, Y, R * (1.35 + i * 0.2 + amp * 0.4) + Math.sin(t * 1.2 + i) * 4, 0, 7);
        cx.strokeStyle = rgb(c1, 0.22 - i * 0.06);
        cx.lineWidth = 1.5;
        cx.stroke();
    }
    const N = 140;
    cx.beginPath();
    for (let i = 0; i <= N; i++) {
        const a = i / N * Math.PI * 2;
        const r = R * (1 + amp * 0.16 * Math.sin(3 * a + t * 3) + amp * 0.08 * Math.sin(5 * a - t * 2.2) + 0.05 * Math.sin(2 * a + t * 0.9));
        const px = X + Math.cos(a) * r,
            py = Y + Math.sin(a) * r;
        i ? cx.lineTo(px, py) : cx.moveTo(px, py);
    }
    const g = cx.createRadialGradient(X - R * 0.3, Y - R * 0.35, R * 0.1, X, Y, R * 1.35);
    g.addColorStop(0, rgb([255, 255, 255], 0.95));
    g.addColorStop(0.28, rgb(c2, 0.95));
    g.addColorStop(1, rgb(c1, 0.9));
    cx.shadowColor = rgb(c1, 0.9);
    cx.shadowBlur = 50 + amp * 60;
    cx.fillStyle = g;
    cx.fill();
    cx.shadowBlur = 0;
    // mic meter
    const lit = Math.round((m === 'listen' ? micLv : 0) * 14);
    meterLit += (lit - meterLit) * 0.4;
    document.querySelectorAll('#meter i').forEach((b, i) => { b.classList.toggle('l', i < meterLit); });
    requestAnimationFrame(frame);
}
(() => { const m = $('meter'); for (let i = 0; i < 14; i++) { const b = document.createElement('i');
        b.style.height = (6 + i * 1.1) + 'px';
        m.appendChild(b); } })();
requestAnimationFrame(frame);

// ---------- playback ----------
function playPcm(arrayBuf) {
    const i16 = new Int16Array(arrayBuf),
        f32 = new Float32Array(i16.length);
    for (let i = 0; i < i16.length; i++) f32[i] = i16[i] / 32768;
    const buf = playCtx.createBuffer(1, f32.length, 24000);
    buf.copyToChannel(f32, 0);
    const src = playCtx.createBufferSource();
    src.buffer = buf;
    src.connect(playAn);
    nextTime = Math.max(playCtx.currentTime, nextTime);
    src.start(nextTime);
    nextTime += buf.duration;
    sources.push(src);
    src.onended = () => { sources = sources.filter((s) => s !== src); };
}

function stopPlayback() { sources.forEach((s) => { try { s.stop(); } catch (e) {} });
    sources = [];
    nextTime = 0; }

// ---------- tool events ----------
function onTool(m) {
    const r = m.result || {},
        a = m.args || {};
    switch (m.name) {
        case 'search_manual':
            {
                const hit = r.results && r.results[0];showSource(hit, a.query);
                if (r.auto_plan) { steps = r.auto_plan.map(String);
                    cur = 0;
                    paused = false;
                    renderPlan();
                    feed('blue', `Repair plan saved: <b>${steps.length} steps</b>`); }
                feed(hit ? 'green' : 'amber', hit ? `Manual search <b>${esc(a.query)}</b> &rarr; page ${esc(hit.page)}` : `Manual search <b>${esc(a.query)}</b> &rarr; nothing found`);
                break;
            }
        case 'start_plan':
            steps = (a.steps || []).map(String);
            cur = 0;
            paused = false;
            renderPlan();
            feed('blue', `Repair plan saved: <b>${steps.length} steps</b>`);
            break;
        case 'get_next_step':
            paused = false;
            if (r.all_steps_done) { cur = steps.length;
                renderPlan();
                feed('green', 'All steps completed'); } else if (r.step) { cur = r.step_number - 1;
                renderPlan();
                feed('blue', `Step <b>${esc(r.step_number)} of ${esc(r.total)}</b>`); }
            break;
        case 'pause_session':
            paused = true;
            feed('amber', 'Paused, waiting for the technician');
            break;
        case 'safety_alert':
            showAlert(r.hazard || a.hazard || 'Hazard reported', r.action);
            feed('red', `<b>Safety alert</b>: ${esc(r.hazard || a.hazard)}`);
            break;
        case 'check_parts_stock':
            {
                const p = r.parts && r.parts[0];
                if (p) { showPart(p);
                    feed(p.qty > 0 ? 'green' : 'amber', `Stock: ${esc(p.name)} &rarr; ${p.qty > 0 ? esc(p.qty) + ' in stock' : 'out of stock'}`); } else feed('amber', 'Stock: part not found');
                break;
            }
        case 'prepare_visit_log':
            feed('violet', 'Visit log drafted, waiting for confirmation');
            break;
        case 'confirm_visit_log':
            jobClosed = true;
            feed('green', `Visit log saved <b>${esc(r.log_id || '')}</b>`);
            if (r.record) showReport(r);
            break;
        case 'escalate_to_senior':
            $('esc').style.display = 'inline-block';
            feed('red', `Escalated to senior: ${esc(a.summary || '')}`);
            break;
    }
}
async function showReport(r) {
    let e = null;
    try { e = await (await fetch('/api/economics?seconds=' + ((Date.now() - (jobStart || startedAt)) / 1000))).json(); } catch (err) {}
    const rec = r.record,
        msg = encodeURIComponent(r.customer_message || ''),
        subj = encodeURIComponent('Service report ' + r.log_id);
    $('card').innerHTML = `
    <h2><span class="tick">&#10003;</span>Service report saved</h2>
    <div class="logid">${esc(r.log_id)} · sent nowhere yet, choose below</div>
    <div class="rows">
      <div><span>Unit</span><b>${esc(rec.model)}</b></div><div><span>Fault</span><b>${esc(rec.issue)}</b></div>
      <div><span>Fix</span><b>${esc(rec.resolution)}</b></div><div><span>Parts</span><b>${esc((rec.parts_used || []).join(', ') || 'none')}</b></div>
    </div>
    ${e ? `<div class="stats">
      <div class="stat"><small>AI voice cost this visit</small><b>Rs ${esc(e.ai_cost_inr)}</b></div>
      <div class="stat"><small>Time saved (no paperwork, no manual hunt)</small><b>Rs ${esc(e.time_saved_inr)}</b></div>
      <div class="stat"><small>Expected fewer repeat visits</small><b>Rs ${esc(e.repeat_saved_inr)}</b></div></div>
      <div class="net"><span>Net saving per visit<br><small style="color:var(--muted)">about ${esc(e.return_multiple)}x the AI cost</small></span><b>Rs ${esc(e.net_saving_inr)}</b></div>
      <div class="fine">Estimates from stated assumptions, not measured results.</div>` : ''}
    <div class="btns">
      <a class="btn wa" target="_blank" rel="noopener" href="https://wa.me/?text=${msg}">Send on WhatsApp</a>
      <a class="btn" href="mailto:?subject=${subj}&body=${msg}">Email report</a>
      <button class="btn pri" id="newJob">New job</button><button class="btn" id="closeM">Close</button>
    </div>`;
  $('modal').classList.add('show');
  $('closeM').onclick = () => $('modal').classList.remove('show');
  $('newJob').onclick = () => { $('modal').classList.remove('show'); resetJob(); };
}
$('modal').onclick = (ev) => { if (ev.target.id === 'modal') $('modal').classList.remove('show'); };
$('alertBar').onclick = () => { $('alertBar').style.display = 'none'; alertUntil = 0; };


// ---------- camera (vision): optional, one tap, then fully hands-free ----------
let camStream = null, camTimer = null, camWanted = true;
const camCanvas = document.createElement('canvas');
async function camOn() {
  if (camStream) return;
  try {
    camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 960 }, height: { ideal: 720 } }, audio: false });
  } catch (e) { camStream = null; $('camBtn').textContent = 'Camera blocked'; feed('amber', 'Camera not available, continuing voice only'); return; }
  const v = $('cam'); v.srcObject = camStream; v.style.display = 'block'; $('camTag').style.display = 'block'; await v.play().catch(() => {});
  $('camBtn').textContent = 'Camera on'; $('camBtn').className = 'chip on'; feed('blue', 'Vision on: FixMate can see the work');
  clearInterval(camTimer);
  camTimer = setInterval(() => {
    if (!ws || ws.readyState !== 1 || !v.videoWidth) return;
    const w = 640, h = Math.round(w * v.videoHeight / v.videoWidth);
    camCanvas.width = w; camCanvas.height = h; camCanvas.getContext('2d').drawImage(v, 0, 0, w, h);
    ws.send(JSON.stringify({ type: 'video', data: camCanvas.toDataURL('image/jpeg', 0.6).split(',')[1] }));
  }, 1000);
}
function camOff() {
  clearInterval(camTimer); camTimer = null;
  try { camStream && camStream.getTracks().forEach((t) => t.stop()); } catch (e) {}
  camStream = null; $('cam').style.display = 'none'; $('camTag').style.display = 'none';
  $('camBtn').textContent = 'Camera off'; $('camBtn').className = 'chip';
}
$('camBtn').onclick = () => { if (camStream) { camWanted = false; camOff(); } else { camWanted = true; if (running) camOn(); else $('camBtn').textContent = 'Camera on at start'; } };

// ---------- language ----------
let lang = '';
document.querySelectorAll('#langs button').forEach((b) => { b.onclick = () => {
  lang = b.dataset.l; document.querySelectorAll('#langs button').forEach((x) => x.classList.toggle('on', x === b)); }; });

// ---------- session ----------
function resetJob() {
  sid = Math.random().toString(36).slice(2) + Date.now().toString(36); jobStart = 0; jobClosed = false; steps = []; cur = 0; paused = false;
  renderPlan(); $('parts').innerHTML = ''; $('partsph').style.display = 'block'; $('feed').innerHTML = ''; showSource(null, ''); 
  $('srcph').innerHTML = 'Every technical answer cites the manual page it came from. If the manual is silent, I say so.';
  $('esc').style.display = 'none'; $('cap').textContent = ''; $('you').textContent = ''; $('log').innerHTML = ''; $('timer').textContent = '00:00'; $('alertBar').style.display = 'none';
}
async function start() {
  if (jobClosed) resetJob();   // the last job was saved: tapping again starts a new one
  else if (steps.length) feed('blue', 'Resuming the job where you left off');
  $('errBox').innerHTML = '';
  playCtx = new AudioContext({ sampleRate: 24000 }); micCtx = new AudioContext({ sampleRate: 16000 });
  await playCtx.resume(); await micCtx.resume();
  playAn = playCtx.createAnalyser(); playAn.fftSize = 512; playAn.connect(playCtx.destination);
  stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  await micCtx.audioWorklet.addModule('pcm-worklet.js');
  node = new AudioWorkletNode(micCtx, 'pcm-capture');
  const micSrc = micCtx.createMediaStreamSource(stream);
  micAn = micCtx.createAnalyser(); micAn.fftSize = 512; micSrc.connect(node); micSrc.connect(micAn);
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws?lang=${encodeURIComponent(lang)}&sid=${sid}`); ws.binaryType = 'arraybuffer';
  node.port.onmessage = (e) => { if (ws.readyState === 1) ws.send(e.data); };
  ws.onmessage = (e) => {
    if (e.data instanceof ArrayBuffer) return playPcm(e.data);
    const m = JSON.parse(e.data);
    if (m.type === 'interrupted') stopPlayback();
    else if (m.type === 'user') addText('user', m.text);
    else if (m.type === 'agent') addText('agent', m.text);
    else if (m.type === 'turn_complete') { lastRole = null; bubble = null; }
    else if (m.type === 'tool') onTool(m);
    else if (m.type === 'error') { $('errBox').innerHTML = `<div class="err">${esc(m.text)}</div>`; stop(); }
  };
  ws.onclose = () => { if (running) stop(); };
  if (!jobStart) jobStart = Date.now();
  running = true; startedAt = jobStart; $('langs').classList.add('lock'); if (camWanted) camOn(); $('mic').classList.add('live'); $('micLab').textContent = 'Tap to stop';
  clearInterval(timerId);
  timerId = setInterval(() => { const s = Math.floor((Date.now() - startedAt) / 1000); $('timer').textContent = String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); }, 1000);
}
function stop() {
  running = false; clearInterval(timerId);
  try { ws && ws.close(); } catch (e) {}
  try { stream && stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
  try { micCtx && micCtx.close(); playCtx && playCtx.close(); } catch (e) {}
  stopPlayback(); micAn = playAn = null; paused = false; camOff(); $('langs').classList.remove('lock');
  $('mic').classList.remove('live'); $('micLab').textContent = 'Tap to talk';
}
$('mic').onclick = () => (running ? stop() : start().catch((e) => { $('errBox').innerHTML = `<div class="err">${esc(e.message)}</div>`; stop(); }));
renderPlan();