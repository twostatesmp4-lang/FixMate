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
        [74, 139, 255],
        [53, 212, 255]
    ],
    listen: [
        [53, 212, 255],
        [74, 139, 255]
    ],
    speak: [
        [155, 107, 255],
        [74, 139, 255]
    ],
    pause: [
        [251, 191, 36],
        [255, 140, 70]
    ],
    alert: [
        [255, 84, 112],
        [255, 140, 90]
    ]
};
let c1 = [74, 139, 255],
    c2 = [53, 212, 255],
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
let lastMode = '';

function frame(ts) {
    const t = ts / 1000,
        m = mode();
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
    try { e = await (await fetch('/api/economics?seconds=' + ((Date.now() - startedAt) / 1000))).json(); } catch (err) {}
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
  $('newJob').onclick = () => location.reload();
}
$('modal').onclick = (ev) => { if (ev.target.id === 'modal') $('modal').classList.remove('show'); };
$('alertBar').onclick = () => { $('alertBar').style.display = 'none'; alertUntil = 0; };

// ---------- session ----------
async function start() {
  $('errBox').innerHTML = '';
  playCtx = new AudioContext({ sampleRate: 24000 }); micCtx = new AudioContext({ sampleRate: 16000 });
  await playCtx.resume(); await micCtx.resume();
  playAn = playCtx.createAnalyser(); playAn.fftSize = 512; playAn.connect(playCtx.destination);
  stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  await micCtx.audioWorklet.addModule('pcm-worklet.js');
  node = new AudioWorkletNode(micCtx, 'pcm-capture');
  const micSrc = micCtx.createMediaStreamSource(stream);
  micAn = micCtx.createAnalyser(); micAn.fftSize = 512; micSrc.connect(node); micSrc.connect(micAn);
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`); ws.binaryType = 'arraybuffer';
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
  running = true; startedAt = Date.now(); $('mic').classList.add('live'); $('micLab').textContent = 'Tap to stop';
  clearInterval(timerId);
  timerId = setInterval(() => { const s = Math.floor((Date.now() - startedAt) / 1000); $('timer').textContent = String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); }, 1000);
}
function stop() {
  running = false; clearInterval(timerId);
  try { ws && ws.close(); } catch (e) {}
  try { stream && stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
  try { micCtx && micCtx.close(); playCtx && playCtx.close(); } catch (e) {}
  stopPlayback(); micAn = playAn = null; paused = false;
  $('mic').classList.remove('live'); $('micLab').textContent = 'Tap to talk';
}
$('mic').onclick = () => (running ? stop() : start().catch((e) => { $('errBox').innerHTML = `<div class="err">${esc(e.message)}</div>`; stop(); }));
renderPlan();