const $ = (id) => document.getElementById(id);
const btn = $('mic'), statusEl = $('status'), log = $('log');
let ws, micCtx, playCtx, stream, node, nextTime = 0, sources = [], running = false;
let lastRole = null, bubble = null;

function setStatus(t, cls) { statusEl.textContent = t; statusEl.className = 'pill ' + (cls || ''); }

function addText(role, text) {
  if (role !== lastRole || !bubble) {
    bubble = document.createElement('div');
    bubble.className = 'bubble ' + role;
    log.appendChild(bubble);
    lastRole = role;
  }
  bubble.textContent += text;
  log.scrollTop = log.scrollHeight;
}
function addNote(cls, html) {
  const d = document.createElement('div'); d.className = cls; d.innerHTML = html;
  log.appendChild(d); lastRole = null; bubble = null; log.scrollTop = log.scrollHeight;
}
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

function playPcm(arrayBuf) {
  const i16 = new Int16Array(arrayBuf);
  const f32 = new Float32Array(i16.length);
  for (let i = 0; i < i16.length; i++) f32[i] = i16[i] / 32768;
  const buf = playCtx.createBuffer(1, f32.length, 24000);
  buf.copyToChannel(f32, 0);
  const src = playCtx.createBufferSource();
  src.buffer = buf; src.connect(playCtx.destination);
  nextTime = Math.max(playCtx.currentTime, nextTime);
  src.start(nextTime); nextTime += buf.duration;
  sources.push(src);
  src.onended = () => { sources = sources.filter((s) => s !== src); if (!sources.length) setStatus('Listening', 'on'); };
  setStatus('Speaking', 'speak');
}
function stopPlayback() {
  sources.forEach((s) => { try { s.stop(); } catch (e) {} });
  sources = []; nextTime = 0;
}

async function start() {
  playCtx = new AudioContext({ sampleRate: 24000 });
  micCtx = new AudioContext({ sampleRate: 16000 });
  await playCtx.resume(); await micCtx.resume();
  stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  await micCtx.audioWorklet.addModule('pcm-worklet.js');
  node = new AudioWorkletNode(micCtx, 'pcm-capture');
  micCtx.createMediaStreamSource(stream).connect(node);

  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  ws.binaryType = 'arraybuffer';
  node.port.onmessage = (e) => { if (ws.readyState === 1) ws.send(e.data); };
  ws.onmessage = (e) => {
    if (e.data instanceof ArrayBuffer) return playPcm(e.data);
    const m = JSON.parse(e.data);
    if (m.type === 'interrupted') stopPlayback();
    else if (m.type === 'user') addText('user', m.text);
    else if (m.type === 'agent') addText('agent', m.text);
    else if (m.type === 'turn_complete') { lastRole = null; bubble = null; }
    else if (m.type === 'tool') {
      const r = m.result || {}, a = m.args || {};
      if (m.name === 'search_manual') {
        const hit = r.results && r.results[0];
        addNote('tool', hit ? `Manual search: <b>${esc(a.query)}</b> &rarr; page <b>${esc(hit.page)}</b> <span>${esc(hit.source || '')}</span>`
                            : `Manual search: <b>${esc(a.query)}</b> &rarr; nothing found`);
      } else if (m.name === 'start_plan') {
        addNote('tool', `Repair plan saved: <b>${esc((a.steps || []).length)} steps</b>`);
      } else if (m.name === 'get_next_step') {
        addNote('tool', r.step ? `Step <b>${esc(r.step_number)} of ${esc(r.total)}</b>: ${esc(r.step)}` : esc(r.message || r.error || 'No more steps'));
      } else if (m.name === 'check_parts_stock') {
        const p = r.parts && r.parts[0];
        addNote('tool', p ? `Stock: <b>${esc(p.name)}</b> &rarr; ${p.qty > 0 ? esc(p.qty) + ' in stock' : '<b>out of stock</b>'} <span>Rs ${esc(p.price_inr)}</span>` : 'Stock: part not found');
      } else if (m.name === 'prepare_visit_log') {
        addNote('tool', `Visit log drafted, <b>waiting for your confirmation</b>`);
      } else if (m.name === 'confirm_visit_log') {
        const rec = r.record;
        addNote('report', rec ? `<b>Visit log saved</b> <span>${esc(r.log_id)}</span><br>Model: ${esc(rec.model)}<br>Issue: ${esc(rec.issue)}<br>Fix: ${esc(rec.resolution)}<br>Parts: ${esc((rec.parts_used || []).join(', ') || 'none')}` : esc(r.error || 'Not saved'));
      } else if (m.name === 'escalate_to_senior') {
        addNote('tool', `Escalated to senior: ${esc(a.summary || '')}`);
      }
    } else if (m.type === 'error') { addNote('err', esc(m.text)); stop(); }
  };
  ws.onclose = () => { if (running) stop(); };
  running = true; btn.classList.add('live'); btn.textContent = 'Stop';
  setStatus('Listening', 'on');
}

function stop() {
  running = false;
  try { ws && ws.close(); } catch (e) {}
  try { stream && stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
  try { micCtx && micCtx.close(); playCtx && playCtx.close(); } catch (e) {}
  stopPlayback();
  btn.classList.remove('live'); btn.textContent = 'Tap to talk';
  setStatus('Idle', '');
}

btn.onclick = () => (running ? stop() : start().catch((e) => { addNote('err', esc(e.message)); stop(); }));