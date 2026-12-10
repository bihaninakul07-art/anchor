/* Anchor frontend — full-page Light Blue UI, Live Source Inspector, Exam Readiness, Mistake Bank, Voice Viva, 20 MB client extraction + Vision OCR. */
(() => {
'use strict';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

if (window.pdfjsLib) {
  pdfjsLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
}

function md(text, cites = false) {
  let html = (window.marked && window.DOMPurify)
    ? DOMPurify.sanitize(marked.parse(String(text ?? ''), { breaks: true }))
    : esc(text).replace(/\n/g, '<br>');
  if (cites) html = html.replace(/\[(\d{1,2})\]/g, '<button class="cite" data-n="$1" title="Inspect source $1">$1</button>');
  return html;
}

function toast(msg, err = false) {
  $$('.toast').forEach(t => t.remove());
  const t = document.createElement('div');
  t.className = 'toast' + (err ? ' err' : '');
  t.textContent = msg;
  document.body.append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3000);
}

function newSid() {
  const a = new Uint8Array(12); crypto.getRandomValues(a);
  return [...a].map(b => b.toString(16).padStart(2, '0')).join('');
}
const sid = (() => { let s = LS.get('slcm.sid'); if (!s) { s = newSid(); LS.set('slcm.sid', s); } return s; })();

async function api(path, opts = {}) {
  const init = { method: opts.method || (opts.body || opts.form ? 'POST' : 'GET'), headers: { 'X-Session': sid } };
  if (opts.form) init.body = opts.form;
  else if (opts.body) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let r;
  try { r = await fetch(path, init); } catch { throw new Error('Cannot reach the server. Check your connection.'); }
  if (opts.blob && r.ok) return r.blob();
  let data = null;
  try { data = await r.json(); } catch {}
  if (!r.ok) {
    let d = data && data.detail;
    if (Array.isArray(d)) d = d.map(x => x.msg).join('; ');
    throw new Error(d || `Server error (${r.status}).`);
  }
  return data;
}

async function busy(btn, fn) {
  if (!btn) return fn();
  const label = btn.innerHTML;
  btn.disabled = true; btn.innerHTML = '<span class="spin"></span>';
  try { return await fn(); }
  catch (e) { toast(e.message, true); }
  finally { btn.disabled = false; btn.innerHTML = label; }
}

function download(data, name, type = 'text/plain') {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const copy = async t => { try { await navigator.clipboard.writeText(t); toast('Copied'); } catch { toast('Copy failed', true); } };

function markToday() {
  const d = new Date().toISOString().slice(0, 10);
  const days = LS.get('slcm.days', []);
  if (!days.includes(d)) { days.push(d); LS.set('slcm.days', days.slice(-120)); }
}
function streak() {
  const days = new Set(LS.get('slcm.days', []));
  let n = 0; const d = new Date();
  if (!days.has(d.toISOString().slice(0, 10))) d.setDate(d.getDate() - 1);
  while (days.has(d.toISOString().slice(0, 10))) { n++; d.setDate(d.getDate() - 1); }
  return n;
}

/* Progress + Mistake Bank in localStorage */
const prog = {
  get: () => LS.get('slcm.prog', { topics: {}, vivaSum: 0, vivaCount: 0 }),
  record(items) {
    const p = prog.get();
    items.forEach(it => {
      const k = it.topic || 'General';
      p.topics[k] = p.topics[k] || { attempts: 0, correct: 0 };
      p.topics[k].attempts += 1;
      p.topics[k].correct += it.correct ? 1 : 0;
    });
    LS.set('slcm.prog', p);
  },
  recordViva(topic, score) {
    const p = prog.get();
    const k = topic || 'General';
    p.topics[k] = p.topics[k] || { attempts: 0, correct: 0 };
    p.topics[k].attempts += 1;
    p.topics[k].correct += score >= 6 ? 1 : 0;
    p.vivaSum = (p.vivaSum || 0) + Number(score || 0);
    p.vivaCount = (p.vivaCount || 0) + 1;
    LS.set('slcm.prog', p);
  },
  weak() {
    const p = prog.get();
    return Object.entries(p.topics)
      .filter(([, d]) => d.attempts >= 1 && (d.correct / d.attempts) < 0.65)
      .sort((a, b) => (a[1].correct / a[1].attempts) - (b[1].correct / b[1].attempts))
      .map(([t]) => t);
  },
  summary() {
    const p = prog.get();
    return Object.entries(p.topics)
      .filter(([, d]) => d.attempts > 0)
      .map(([topic, d]) => ({ topic, attempts: d.attempts, accuracy: Math.round((d.correct / d.attempts) * 100) }))
      .sort((a, b) => b.accuracy - a.accuracy);
  },
  vivaAvg() {
    const p = prog.get();
    return p.vivaCount ? (p.vivaSum / p.vivaCount).toFixed(1) : null;
  },
  reset() { LS.set('slcm.prog', { topics: {}, vivaSum: 0, vivaCount: 0 }); mistakes.clear(); },
};

const mistakes = {
  all: () => LS.get('slcm.mistakes', []),
  add(q) {
    const list = mistakes.all();
    if (!list.some(m => m.question === q.question)) {
      list.unshift({ question: q.question, topic: q.topic || 'General', kind: q.options ? 'mcq' : 'viva', raw: q });
      LS.set('slcm.mistakes', list.slice(0, 30));
    }
  },
  clear() { LS.set('slcm.mistakes', []); },
};

const notes = {
  all: () => LS.get('slcm.notes', []),
  add(title, body, kind = 'note') { const a = notes.all(); a.unshift({ id: Date.now(), title, body, kind, ts: new Date().toISOString() }); LS.set('slcm.notes', a); },
  del(id) { LS.set('slcm.notes', notes.all().filter(n => n.id !== id)); },
};

const S = {
  sources: [], selected: new Set(), chat: [], mode: 'normal',
  topics: { key: '', list: [], on: new Set() }, paper: null, paperKey: null,
  quiz: null, deck: null, viva: null, plan: LS.get('slcm.plan', null),
  digest: { tab: 'summary', summary: null, glossary: null, likely: null, sig: '' },
};
const hasShelf = () => S.sources.length > 0;
function getSel() {
  const s = S.sources.filter(x => S.selected.has(x.name)).map(x => x.name);
  if (!s.length) throw new Error('Tick at least one file on your shelf first.');
  return s;
}
const sig = () => S.sources.map(s => s.name + s.chunks).sort().join('|') + '|' + [...S.selected].sort().join(',');
const needShelf = () => `<div class="empty"><b>Your shelf is empty</b><p class="small muted">Drop a PDF, slide deck or notes on the left, or click "Load sample notes".</p></div>`;

function fileBadge(name) {
  const ext = (name.split('.').pop() || '').toLowerCase();
  if (ext === 'pdf') return 'PDF';
  if (ext === 'pptx' || ext === 'ppt') return 'PPT';
  if (ext === 'docx' || ext === 'doc') return 'DOC';
  return ext.toUpperCase() || 'TXT';
}
function unitLabel(name, count) {
  const ext = (name.split('.').pop() || '').toLowerCase();
  if (ext === 'pptx' || ext === 'ppt') return `${count} slide${count === 1 ? '' : 's'}`;
  if (ext === 'pdf') return `${count} page${count === 1 ? '' : 's'}`;
  return `${count} section${count === 1 ? '' : 's'}`;
}


async function refreshShelf() {
  const { sources } = await api('/api/sources');
  const old = new Set(S.sources.map(s => s.name));
  S.sources = sources;
  sources.forEach(s => { if (!old.has(s.name)) S.selected.add(s.name); });
  [...S.selected].forEach(n => { if (!sources.find(s => s.name === n)) S.selected.delete(n); });
  renderShelf(); onShelfChanged();
}

function renderShelf() {
  const ul = $('#books'); ul.innerHTML = '';
  S.sources.forEach(s => {
    const li = document.createElement('li');
    li.className = 'book';
    li.innerHTML = `<input type="checkbox" ${S.selected.has(s.name) ? 'checked' : ''} aria-label="Use ${esc(s.name)}">
      <span class="fbadge">${fileBadge(s.name)}</span>
      <div class="book-meta"><span class="nm" title="${esc(s.name)}">${esc(s.name)}</span>
      <span class="ct">${unitLabel(s.name, s.units || s.chunks)}</span></div>
      <button class="x" aria-label="Remove ${esc(s.name)}">×</button>`;
    $('input', li).onchange = e => { e.target.checked ? S.selected.add(s.name) : S.selected.delete(s.name); onShelfChanged(); };
    $('.x', li).onclick = async () => { await busy(null, () => api('/api/sources?name=' + encodeURIComponent(s.name), { method: 'DELETE' })).catch(e => toast(e.message, true)); refreshShelf(); };
    ul.append(li);
  });
  $('#shelfEmpty').classList.toggle('hidden', hasShelf());
  $('#shelfActions').classList.toggle('hidden', !hasShelf());
  $('#shelfCount').textContent = hasShelf() ? `${S.sources.length} file${S.sources.length > 1 ? 's' : ''}` : '';
}

function onShelfChanged() {
  $('#askEmpty').classList.toggle('hidden', S.chat.length > 0);
  $('#askEmpty').querySelector('.starters').classList.toggle('hidden', !hasShelf());
  if (S.digest.sig !== sig()) S.digest = { tab: S.digest.tab, summary: null, glossary: null, likely: null, sig: sig() };
  if (curTab() === 'papers') loadPaperTopics();
  if (curTab() === 'practice' && !S.quiz) renderQuiz();
  if (curTab() === 'cards' && !S.deck) renderCards();
  if (curTab() === 'digest') renderDigest();
  if (curTab() === 'progress') renderProgress();
}

/* Client-side 20 MB extraction + Vision OCR for scanned PDF pages */
async function extractPdf(file, statusCb) {
  const buf = await file.arrayBuffer();
  const pdf = await pdfjsLib.getDocument({ data: buf }).promise;
  const units = [], needOcr = [];
  for (let i = 1; i <= pdf.numPages; i++) {
    const page = await pdf.getPage(i);
    const tc = await page.getTextContent();
    const txt = tc.items.map(x => x.str).join(' ').replace(/\s+/g, ' ').trim();
    if (txt.length >= 30) units.push({ label: `Page ${i}`, text: txt });
    else if (needOcr.length < 15) {
      const vp = page.getViewport({ scale: 1.4 });
      const canvas = document.createElement('canvas');
      canvas.width = vp.width; canvas.height = vp.height;
      await page.render({ canvasContext: canvas.getContext('2d'), viewport: vp }).promise;
      needOcr.push({ page: i, img: canvas.toDataURL('image/jpeg', 0.72) });
    }
  }
  if (needOcr.length) {
    statusCb(`OCR on ${needOcr.length} scanned page${needOcr.length > 1 ? 's' : ''}…`);
    for (let i = 0; i < needOcr.length; i += 2) {
      const batch = needOcr.slice(i, i + 2);
      try {
        const res = await api('/api/ocr', { body: { images: batch.map(b => b.img) } });
        batch.forEach((b, k) => { if (res.texts[k]?.trim()) units.push({ label: `Page ${b.page}`, text: res.texts[k].trim() }); });
      } catch {}
    }
  }
  return units;
}
async function extractPptx(file) {
  const zip = await JSZip.loadAsync(await file.arrayBuffer());
  const slides = Object.keys(zip.files).filter(k => /^ppt\/slides\/slide\d+\.xml$/.test(k))
    .sort((a, b) => parseInt(a.match(/\d+/)[0], 10) - parseInt(b.match(/\d+/)[0], 10));
  const parser = new DOMParser(), units = [];
  for (let i = 0; i < slides.length; i++) {
    const doc = parser.parseFromString(await zip.files[slides[i]].async('string'), 'text/xml');
    const texts = [...doc.getElementsByTagName('a:t')].map(n => n.textContent).join(' ');
    const notePath = `ppt/notesSlides/notesSlide${i + 1}.xml`;
    let notesTxt = '';
    if (zip.files[notePath]) {
      const ndoc = parser.parseFromString(await zip.files[notePath].async('string'), 'text/xml');
      notesTxt = [...ndoc.getElementsByTagName('a:t')].map(n => n.textContent).join(' ');
    }
    const combined = (texts + (notesTxt ? '\nNotes: ' + notesTxt : '')).replace(/\s+/g, ' ').trim();
    if (combined) units.push({ label: `Slide ${i + 1}`, text: combined });
  }
  return units;
}
async function extractDocx(file) {
  const zip = await JSZip.loadAsync(await file.arrayBuffer());
  const docFile = zip.files['word/document.xml'];
  if (!docFile) return [];
  const doc = new DOMParser().parseFromString(await docFile.async('string'), 'text/xml');
  const units = []; let cur = [], n = 1;
  [...doc.getElementsByTagName('w:p')].forEach(p => {
    const t = [...p.getElementsByTagName('w:t')].map(x => x.textContent).join('').trim();
    if (!t) return;
    cur.push(t);
    if (cur.join('\n').length > 1800) { units.push({ label: `Section ${n++}`, text: cur.join('\n') }); cur = []; }
  });
  if (cur.length) units.push({ label: `Section ${n}`, text: cur.join('\n') });
  return units;
}

async function upload(files) {
  if (!files.length) return;
  const drop = $('#drop b'); const old = drop.textContent;
  for (const f of [...files].slice(0, 5)) {
    if (f.size > 20 * 1024 * 1024) { toast(`${f.name}: larger than 20 MB.`, true); continue; }
    const ext = (f.name.split('.').pop() || '').toLowerCase();
    try {
      drop.textContent = `Reading ${f.name}…`;
      let units = [];
      if (ext === 'pdf' && window.pdfjsLib) units = await extractPdf(f, msg => { drop.textContent = msg; });
      else if (ext === 'pptx' && window.JSZip) units = await extractPptx(f);
      else if (ext === 'docx' && window.JSZip) units = await extractDocx(f);
      else if (ext === 'txt' || ext === 'md') units = [{ label: 'Text', text: await f.text() }];
      else {
        const fd = new FormData(); fd.append('files', f);
        const { results } = await api('/api/upload', { form: fd });
        results.forEach(r => r.ok ? toast(`${r.name}: indexed`) : toast(`${r.name}: ${r.error}`, true));
        continue;
      }
      if (!units.length) { toast(`${f.name}: no readable text found.`, true); continue; }
      drop.textContent = `Indexing ${f.name}…`;
      const res = await api('/api/ingest', { body: { source: f.name, units } });
      toast(`${res.name}: ${unitLabel(res.name, res.units)} indexed`);
      markToday();
    } catch (e) { toast(`${f.name}: ${e.message}`, true); }
  }
  drop.textContent = old; $('#file').value = '';
  refreshShelf();
}

$('#file').onchange = e => upload(e.target.files);
['dragover', 'dragenter'].forEach(ev => $('#drop').addEventListener(ev, e => { e.preventDefault(); $('#drop').classList.add('over'); }));
['dragleave', 'drop'].forEach(ev => $('#drop').addEventListener(ev, e => { e.preventDefault(); $('#drop').classList.remove('over'); }));
$('#drop').addEventListener('drop', e => upload(e.dataTransfer.files));

$('#sampleBtn').onclick = () => busy($('#sampleBtn'), async () => {
  await api('/api/sample', { method: 'POST', body: {} });
  toast('Sample Computer Networks notes loaded');
  markToday();
  await refreshShelf();
});
$('#allBtn').onclick = () => { const all = S.sources.every(s => S.selected.has(s.name)); S.selected = new Set(all ? [] : S.sources.map(s => s.name)); renderShelf(); onShelfChanged(); };
$('#clearBtn').onclick = async () => {
  if (!confirm('Remove all files and quiz history from this browser’s shelf?')) return;
  try { await api('/api/reset', { method: 'POST', body: {} }); } catch (e) { return toast(e.message, true); }
  prog.reset(); S.chat = []; S.paper = null; S.quiz = null; S.deck = null; S.plan = null; LS.set('slcm.plan', null); S.selected.clear();
  renderThread(); renderInspector(null); $('#paperOut').innerHTML = ''; refreshShelf();
};

const curTab = () => ($('.tab[aria-selected=true]') || {}).dataset?.tab;
function showTab(name) {
  if (!$('#tab-' + name)) name = 'ask';
  $$('.tab').forEach(t => t.setAttribute('aria-selected', t.dataset.tab === name));
  $$('.panel').forEach(p => p.classList.toggle('hidden', p.id !== 'tab-' + name));
  history.replaceState(null, '', '#' + name);
  if (name === 'papers') loadPaperTopics();
  if (name === 'practice' && !S.quiz) renderQuiz();
  if (name === 'viva') renderViva();
  if (name === 'cards' && !S.deck) renderCards();
  if (name === 'digest') renderDigest();
  if (name === 'notes') renderNotes();
  if (name === 'progress') renderProgress();
}
$$('.tab').forEach(t => { t.onclick = () => showTab(t.dataset.tab); });

/* Live Source Inspector */
function renderInspector(res, highlightN = null) {
  const faith = $('#siFaith'), list = $('#siList');
  if (!res || !res.sources?.length) {
    faith.classList.add('hidden');
    list.innerHTML = `<div class="empty" style="padding:20px 14px"><b>Grounded excerpts appear here</b><p class="small muted">Ask a question to inspect the exact slide or page quotes behind each citation.</p></div>`;
    return;
  }
  if (res.verdict === 'supported') {
    faith.className = 'si-faith ok';
    faith.textContent = '✓ Faithfulness check: 100% grounded';
  } else if (res.verdict) {
    faith.className = 'si-faith warn';
    faith.textContent = '⚠ Partial grounding: verify against slides';
  } else {
    faith.classList.add('hidden');
  }
  list.innerHTML = res.sources.map((s, k) => {
    const n = k + 1;
    const hl = String(highlightN) === String(n) ? 'hl' : '';
    return `<div class="si-card ${hl}" data-n="${n}"><div class="si-meta"><span class="fbadge">${fileBadge(s.source)}</span><span>[${n}] ${esc(s.source)} · ${esc(s.label)}</span></div><div>${esc(s.text)}</div></div>`;
  }).join('');
  if (highlightN) {
    const el = list.querySelector(`.si-card[data-n="${highlightN}"]`);
    el?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
}

const STARTERS = ['What are the main topics covered in these notes?', 'How does TCP handle congestion with AIMD?', 'Compare Distance Vector and Link State routing.'];
$('#starters').innerHTML = STARTERS.map(q => `<button class="chip">${esc(q)}</button>`).join('');
$$('#starters .chip').forEach((b, i) => { b.onclick = () => ask(STARTERS[i]); });
$$('#modeSeg button').forEach(b => b.onclick = () => {
  S.mode = b.dataset.mode; $$('#modeSeg button').forEach(x => x.setAttribute('aria-pressed', x === b));
});
$('#askBtn').onclick = () => { const q = $('#askInput').value.trim(); if (q) ask(q); };
$('#askInput').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#askBtn').click(); } });

async function ask(question, mode = S.mode) {
  if (!hasShelf()) return toast('Upload notes or load sample notes first.', true);
  let sources; try { sources = getSel(); } catch (e) { return toast(e.message, true); }
  const history = S.chat.filter(e => e.res).flatMap(e => [['user', e.q], ['assistant', e.res.answer]]).slice(-6);
  const entry = { q: question, mode, res: null, err: null };
  S.chat.push(entry); $('#askInput').value = ''; showTab('ask'); renderThread();
  try {
    entry.res = await api('/api/ask', { body: { question, history, sources, verify: $('#verify').checked, mode } });
    renderInspector(entry.res, 1);
    markToday();
  } catch (e) { entry.err = e.message; }
  renderThread(true);
}

function renderThread(scroll) {
  $('#askEmpty').classList.toggle('hidden', S.chat.length > 0);
  const th = $('#thread'); th.innerHTML = '';
  S.chat.forEach((e, i) => {
    const d = document.createElement('div'); d.dataset.i = i;
    let body;
    if (e.err) body = `<div class="warn">${esc(e.err)}</div>`;
    else if (!e.res) body = `<div class="dots" aria-label="Working"><span></span><span></span><span></span></div>`;
    else {
      const r = e.res;
      const v = r.verdict === 'supported' ? '<div class="verdict ok">✓ Verified against slides</div>'
        : (r.verdict === 'partially_supported' || r.verdict === 'unsupported')
          ? `<div class="verdict warn">May go beyond slides${r.unsupported.length ? ': ' + esc(r.unsupported.join('; ')) : ''}</div>` : '';
      body = `<div class="prose">${md(r.answer, true)}</div>${v}
        <div class="acts no-print"><button class="btn sm" data-a="copy">Copy</button><button class="btn sm" data-a="save">Save</button>
        ${e.mode !== 'simple' && r.grounded ? '<button class="btn sm" data-a="simpler">Explain simpler</button>' : ''}</div>`;
    }
    d.innerHTML = `<div class="q"><i>Q</i><span>${esc(e.q)}</span></div><div class="ans">${body}</div>`;
    th.append(d);
  });
  if (scroll) th.lastElementChild?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

$('#thread').addEventListener('click', ev => {
  const wrap = ev.target.closest('[data-i]'); if (!wrap) return;
  const e = S.chat[+wrap.dataset.i];
  const cite = ev.target.closest('.cite');
  if (cite && e.res) { renderInspector(e.res, cite.dataset.n); return; }
  const a = ev.target.closest('[data-a]')?.dataset.a;
  if (a === 'copy') copy(e.res.answer);
  if (a === 'save') { notes.add(e.q, e.res.answer, 'answer'); toast('Saved to notebook'); }
  if (a === 'simpler') ask(e.q, 'simple');
});

/* Papers */
const EXAMS = ['Mid-Semester', 'End-Semester', 'Quiz / Class Test'];
$('#pExam').innerHTML = EXAMS.map(e => `<option>${esc(e)}</option>`).join('');
$('#pCourse').value = LS.get('slcm.course', '');

async function loadPaperTopics(force) {
  if (!hasShelf()) { $('#pTopics').innerHTML = '<span class="small muted">Upload material to detect topics.</span>'; return; }
  let sel; try { sel = getSel(); } catch { return; }
  const key = sig();
  if (!force && S.topics.key === key) return renderTopicPills();
  await busy($('#pTopicsBtn'), async () => {
    const { topics } = await api('/api/topics', { body: { sources: sel } });
    S.topics = { key, list: topics, on: new Set(topics) }; renderTopicPills();
  });
}
function renderTopicPills() {
  $('#pTopics').innerHTML = S.topics.list.map((t, i) => `<span class="pill ${S.topics.on.has(t) ? '' : 'off'}" data-i="${i}" role="button" tabindex="0">${esc(t)}</span>`).join('')
    || '<span class="small muted">No topics found.</span>';
}
$('#pTopics').addEventListener('click', e => {
  const p = e.target.closest('.pill'); if (!p) return; const t = S.topics.list[+p.dataset.i];
  S.topics.on.has(t) ? S.topics.on.delete(t) : S.topics.on.add(t); renderTopicPills();
});
$('#pTopicsBtn').onclick = () => loadPaperTopics(true);
$('#pGo').onclick = () => busy($('#pGo'), async () => {
  const sources = getSel(); LS.set('slcm.course', $('#pCourse').value);
  const topics = S.topics.key === sig() ? [...S.topics.on] : [];
  S.paper = await api('/api/paper', { body: { exam_type: $('#pExam').value, course: $('#pCourse').value.trim() || 'Course', difficulty: $('#pDiff').value, topics, instructions: $('#pExtra').value, sources } });
  S.paperKey = null; renderPaper(); markToday();
});

function bars(obj) {
  const rows = Object.entries(obj).sort((a, b) => b[1] - a[1]); const max = Math.max(1, ...rows.map(r => r[1]));
  return `<div class="bars">${rows.map(([k, v]) => `<div class="bar"><span title="${esc(k)}">${esc(k)}</span><div class="tr"><div class="fl" style="width:${v / max * 100}%"></div></div><span>${v}</span></div>`).join('')}</div>`;
}
function paperMd(p) {
  let n = 1; const out = [`# ${p.course} — ${p.exam_type} Examination`, `Time: ${p.duration}   Max marks: ${p.total_marks}`, ''];
  p.sections.forEach(s => { out.push(`## ${s.title || 'Section'}`, `*${s.instructions || ''}*`, ''); (s.questions || []).forEach(q => out.push(`${n++}. ${q.text} [${q.marks} marks]`)); out.push(''); });
  return out.join('\n');
}
function renderPaper() {
  const p = S.paper, out = $('#paperOut'); if (!p) { out.innerHTML = ''; return; }
  let n = 1;
  const secs = p.sections.map(s => `<h3>${esc(s.title || 'Section')}</h3>${s.instructions ? `<p class="small muted">${esc(s.instructions)}</p>` : ''}<ol>${(s.questions || []).map(q =>
    `<li class="pq"><span class="n">Q${n++}.</span><span class="t">${esc(q.text)}<span class="det">${esc(q.bloom || '')} · ${esc(q.topic || '')} · ${esc(q.source || '')}</span></span><span class="m">[${esc(q.marks)}]</span></li>`).join('')}</ol>`).join('');
  const c = p.coverage || { by_topic: {}, by_bloom: {}, uncovered_topics: [] };
  const warns = [];
  if (c.uncovered_topics?.length) warns.push(`No questions on: ${c.uncovered_topics.map(esc).join(', ')}`);
  if (c.generated_marks !== c.target_marks) warns.push(`Marks add up to ${c.generated_marks}, target is ${c.target_marks}.`);
  out.innerHTML = `
    <div class="acts no-print"><button class="btn sm" id="pDet">Show topic &amp; source</button><button class="btn sm" id="pKey">Marking scheme</button>
      <button class="btn sm" id="pDocx">Download .docx</button><button class="btn sm" id="pMd">Download .md</button><button class="btn sm" id="pPrint">Print</button>
      <button class="btn sm" id="pSave">Save to notebook</button></div>
    <div class="two">
      <article class="sheet" id="sheet"><h1>${esc(p.course)}</h1><div style="text-align:center;font-weight:600">${esc(p.exam_type)} Examination</div>
        <div class="meta"><span>Time: ${esc(p.duration)}</span><span>Maximum marks: ${esc(p.total_marks)}</span></div>${secs}</article>
      <div class="card no-print"><h3 class="subhead">Blueprint check</h3>${warns.map(w => `<div class="warn" style="margin-bottom:8px">${w}</div>`).join('')}
        <p class="small muted">Marks by topic</p>${bars(c.by_topic)}
        <p class="small muted" style="margin-top:14px">Marks by Bloom level</p>${bars(c.by_bloom)}</div>
    </div>
    <div id="keyOut" class="card prose hidden"></div>`;
  $('#pDet').onclick = e => { const on = $('#sheet').classList.toggle('show-det'); e.target.textContent = on ? 'Hide topic & source' : 'Show topic & source'; };
  $('#pMd').onclick = () => download(paperMd(p), 'question-paper.md');
  $('#pPrint').onclick = () => window.print();
  $('#pSave').onclick = () => { notes.add(`${p.course} — ${p.exam_type}`, paperMd(p), 'paper'); toast('Saved to notebook'); };
  $('#pDocx').onclick = e => busy(e.currentTarget, async () => download(await api('/api/paper/docx', { body: { paper: p, key: S.paperKey }, blob: true }), 'question-paper.docx'));
  $('#pKey').onclick = e => busy(e.currentTarget, async () => {
    if (!S.paperKey) S.paperKey = (await api('/api/paper/key', { body: { paper: p, sources: getSel() } })).key;
    const k = $('#keyOut'); k.innerHTML = '<h3>Marking scheme</h3>' + md(S.paperKey); k.classList.remove('hidden'); k.scrollIntoView({ behavior: 'smooth' });
  });
}

/* Practice MCQs */
async function renderQuiz() {
  const b = $('#quizBody');
  if (!hasShelf()) { b.innerHTML = needShelf(); return; }
  if (S.quiz && S.quiz.qs) return drawQuiz();
  const weak = prog.weak();
  b.innerHTML = `<div class="stack" style="max-width:520px">
    <label class="f">How many questions: <span id="nVal" class="mono">8</span><input type="range" id="qN" min="4" max="20" value="8"></label>
    <label class="f">Difficulty<select id="qD"><option>mixed</option><option>easy</option><option>medium</option><option>hard</option></select></label>
    <label style="display:flex;gap:8px;align-items:center;font-weight:600;font-size:0.86rem"><input type="checkbox" id="qA" ${weak.length ? '' : 'disabled'}> Focus on my weak topics ${weak.length ? `<span class="small muted">(${esc(weak.slice(0, 3).join(', '))})</span>` : '<span class="small muted">(finish a quiz first)</span>'}</label>
    <button class="btn primary" id="qGo">Start quiz</button></div>`;
  $('#qN').oninput = e => { $('#nVal').textContent = e.target.value; };
  $('#qGo').onclick = () => busy($('#qGo'), async () => {
    const r = await api('/api/mcq', { body: { n: +$('#qN').value, difficulty: $('#qD').value, adaptive: $('#qA').checked, weak_topics: weak, sources: getSel() } });
    S.quiz = { qs: r.questions, i: 0, picks: [], done: false, record: true }; drawQuiz();
  });
}
const letter = q => String(q.answer).trim().toUpperCase()[0];
function drawQuiz() {
  const Q = S.quiz, b = $('#quizBody');
  if (Q.done) return drawQuizEnd();
  const q = Q.qs[Q.i], picked = Q.picks[Q.i];
  const pips = Q.qs.map((x, k) => { const p = Q.picks[k]; return `<span class="pip ${k === Q.i ? 'cur' : ''} ${p ? (p === letter(x) ? 'ok' : 'no') : ''}"></span>`; }).join('');
  b.innerHTML = `<div class="pips">${pips}</div><div class="small muted">Question ${Q.i + 1} of ${Q.qs.length} · <span class="tag">${esc(q.topic || 'General')}</span> <span class="tag">${esc(q.difficulty || '')}</span></div>
    <div class="qtext">${esc(q.question)}</div>
    <div class="opts">${q.options.map((o, j) => { const L = 'ABCD'[j]; const cls = picked ? (L === letter(q) ? 'right' : L === picked ? 'wrong' : '') : '';
      return `<button class="opt ${cls}" data-l="${L}" ${picked ? 'disabled' : ''}><b>${L}</b><span>${esc(String(o).replace(/^[A-D][.)]\s*/, ''))}</span></button>`; }).join('')}</div>
    ${picked ? `<div class="explain"><b>${picked === letter(q) ? 'Correct.' : `Not quite — the answer is ${letter(q)}.`}</b> ${esc(q.explanation || '')}<div class="small muted" style="margin-top:4px">Source: ${esc(q.source || '—')}</div></div>
    <div style="margin-top:14px"><button class="btn primary" id="qNext">${Q.i + 1 === Q.qs.length ? 'See results' : 'Next question'}</button></div>` : '<p class="small muted" style="margin-top:12px">Tip: press A–D on your keyboard.</p>'}`;
  $$('.opt', b).forEach(o => o.onclick = () => pick(o.dataset.l));
  $('#qNext')?.addEventListener('click', nextQ);
}
function pick(L) { const Q = S.quiz; if (!Q || Q.done || Q.picks[Q.i]) return; Q.picks[Q.i] = L; drawQuiz(); }
function nextQ() { const Q = S.quiz; if (Q.i + 1 >= Q.qs.length) { Q.done = true; finishQuiz(); } else Q.i++; drawQuiz(); }
async function finishQuiz() {
  const Q = S.quiz; markToday();
  Q.qs.forEach((q, i) => { if (Q.picks[i] !== letter(q)) mistakes.add(q); });
  if (!Q.record) return;
  const items = Q.qs.map((q, i) => ({ topic: q.topic || 'General', correct: Q.picks[i] === letter(q) }));
  prog.record(items);
  try { await api('/api/progress', { body: items }); } catch {}
}
function drawQuizEnd() {
  const Q = S.quiz, b = $('#quizBody');
  const ok = Q.qs.filter((q, i) => Q.picks[i] === letter(q)).length, pct = Math.round(ok / Q.qs.length * 100);
  const byT = {}; Q.qs.forEach((q, i) => { const t = q.topic || 'General'; (byT[t] ||= [0, 0])[1]++; if (Q.picks[i] === letter(q)) byT[t][0]++; });
  const missed = Q.qs.filter((q, i) => Q.picks[i] !== letter(q));
  b.innerHTML = `<div class="two"><div><div style="font-size:2.4rem;font-weight:700">${ok}<span class="muted" style="font-size:1.4rem">/${Q.qs.length}</span></div>
    <p><b>${pct >= 80 ? 'Solid.' : pct >= 50 ? 'Getting there.' : 'Worth another pass.'}</b> ${pct}% correct.</p>
    <div class="acts"><button class="btn primary" id="qAgain">New quiz</button>
    ${missed.length ? '<button class="btn" id="qRetry">Retry missed</button>' : ''}<button class="btn" id="qDl">Download .md</button></div></div>
    <div><p class="small muted">By topic (%)</p>${bars(Object.fromEntries(Object.entries(byT).map(([k, v]) => [k, Math.round(v[0] / v[1] * 100)])))}</div></div>`;
  $('#qAgain').onclick = () => { S.quiz = null; renderQuiz(); };
  $('#qRetry')?.addEventListener('click', () => { S.quiz = { qs: missed, i: 0, picks: [], done: false, record: false }; drawQuiz(); });
  $('#qDl').onclick = () => download(Q.qs.map((q, i) => `**Q${i + 1}. ${q.question}**\n${q.options.map((o, j) => `- ${'ABCD'[j]}. ${o}`).join('\n')}\n*Answer: ${letter(q)}* — ${q.explanation || ''}\n`).join('\n'), 'mcqs.md');
}

/* Viva with progressive rubric hints & answer outline */
async function renderViva() {
  const b = $('#vivaBody');
  if (!hasShelf()) { b.innerHTML = needShelf(); return; }
  if (S.viva && S.viva.q) return drawViva();
  let topics = []; try { topics = (await api('/api/topics', { body: { sources: getSel() } })).topics; } catch {}
  b.innerHTML = `<div class="stack" style="max-width:520px">
    <label class="f">Topic<select id="vT"><option value="">My weakest topic (or random)</option>${topics.map(t => `<option>${esc(t)}</option>`).join('')}</select></label>
    <button class="btn primary" id="vGo">Ask me a question</button></div>`;
  $('#vGo').onclick = () => busy($('#vGo'), async () => {
    const q = await api('/api/viva/question', { body: { topic: $('#vT').value || null, weak_topics: prog.weak(), sources: getSel() } });
    S.viva = { q, res: null, hints: 0 }; drawViva();
  });
}
function drawViva() {
  const V = S.viva, q = V.q, b = $('#vivaBody'), r = V.res;
  const rubric = Array.isArray(q.rubric) ? q.rubric : [];
  const shownHints = rubric.slice(0, V.hints || 0);
  const words = (V.text || '').trim() ? (V.text || '').trim().split(/\s+/).length : 0;
  b.innerHTML = `<div class="two">
    <div class="card"><span class="pill">${esc(q.topic)}</span> <span class="small muted">${esc(q.marks || 10)} marks</span>
      <h3 style="margin:10px 0">${esc(q.question)}</h3>
      ${shownHints.length ? `<div class="explain" style="margin:0 0 10px"><b>Hints (${shownHints.length}/${rubric.length})</b><ul style="margin:6px 0 0;padding-left:18px">${shownHints.map(h => `<li>${esc(h)}</li>`).join('')}</ul></div>` : ''}
      <textarea id="vA" rows="8" style="width:100%" placeholder="Write your answer as you would explain it in the viva…" ${r ? 'disabled' : ''}>${esc(V.text || '')}</textarea>
      <div class="small muted" id="vWords" style="margin-top:6px">${words} word${words === 1 ? '' : 's'}</div>
      <div class="acts">${r ? '' : `<button class="btn primary" id="vSub">Submit for marking</button>${rubric.length && (V.hints || 0) < rubric.length ? `<button class="btn" id="vHint">Hint (${V.hints || 0}/${rubric.length})</button>` : ''}<button class="btn ghost" id="vTpl">Insert outline</button>`}
        <button class="btn ghost" id="vNext">${r ? 'Next question' : 'Skip'}</button></div></div>
    <div class="card">${r ? `<h3 style="margin-top:0">Score: ${r.score} / ${r.max}</h3><p>${esc(r.feedback)}</p>
      ${(r.hit || []).length ? `<p><b>You covered</b></p><ul>${r.hit.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      ${(r.missed || []).length ? `<p><b>You missed</b></p><ul>${r.missed.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      <details open><summary><b>Model answer</b></summary><div style="margin-top:8px">${md(r.model_answer)}</div></details>
      <p class="small muted">Source: ${esc(q.source || '')}</p>`
      : '<div class="empty"><b>Rubric scorecard</b><p class="small muted">Submit your answer to see rubric points hit, missed points, and a full-marks model answer.</p></div>'}</div></div>`;
  $('#vNext').onclick = () => { S.viva = null; renderViva(); };
  if ($('#vA')) {
    $('#vA').oninput = e => {
      V.text = e.target.value;
      const w = V.text.trim() ? V.text.trim().split(/\s+/).length : 0;
      $('#vWords').textContent = `${w} word${w === 1 ? '' : 's'}`;
    };
  }
  if ($('#vHint')) {
    $('#vHint').onclick = () => {
      V.text = $('#vA').value;
      V.hints = Math.min(rubric.length, (V.hints || 0) + 1);
      drawViva();
    };
  }
  if ($('#vTpl')) {
    $('#vTpl').onclick = () => {
      const ta = $('#vA');
      const tpl = 'Definition:\n\nHow it works:\n\nExample / Key takeaway:';
      ta.value = ta.value.trim() ? `${ta.value.trim()}\n\n${tpl}` : tpl;
      V.text = ta.value;
      const w = V.text.trim().split(/\s+/).length;
      $('#vWords').textContent = `${w} word${w === 1 ? '' : 's'}`;
      ta.focus();
    };
  }
  if ($('#vSub')) $('#vSub').onclick = () => busy($('#vSub'), async () => {
    V.text = $('#vA').value.trim();
    if (V.text.length < 3) { toast('Write an answer first.', true); return; }
    V.res = await api('/api/viva/grade', { body: { question: q.question, topic: q.topic, rubric: q.rubric || [], answer: V.text, sources: getSel() } });
    prog.recordViva(q.topic, V.res.score);
    if (V.res.score < 6) mistakes.add(q);
    markToday(); drawViva();
  });
}

/* Cards */
function renderCards() {
  const b = $('#cardsBody');
  if (!hasShelf()) { b.innerHTML = needShelf(); return; }
  if (S.deck) return drawCard();
  b.innerHTML = `<div class="stack" style="max-width:480px"><label class="f">How many cards: <span id="cVal" class="mono">12</span><input type="range" id="cN" min="6" max="30" value="12"></label>
    <button class="btn primary" id="cGo">Make cards</button></div>`;
  $('#cN').oninput = e => { $('#cVal').textContent = e.target.value; };
  $('#cGo').onclick = () => busy($('#cGo'), async () => {
    const { cards } = await api('/api/flashcards', { body: { n: +$('#cN').value, sources: getSel() } });
    S.deck = { all: cards, cards: [...cards], i: 0, flip: false, missed: [], known: 0, done: false }; drawCard();
  });
}
function drawCard() {
  const D = S.deck, b = $('#cardsBody');
  if (D.done) {
    b.innerHTML = `<div style="font-size:2.2rem;font-weight:700">${D.known}<span class="muted" style="font-size:1.3rem">/${D.cards.length}</span></div><p>cards you knew this round.</p>
      <div class="acts"><button class="btn primary" id="dMiss" ${D.missed.length ? '' : 'disabled'}>Review ${D.missed.length} missed</button>
      <button class="btn" id="dNew">New deck</button><button class="btn" id="dCsv">Export for Anki</button></div>`;
    $('#dMiss').onclick = () => { D.cards = [...D.missed]; D.i = 0; D.missed = []; D.known = 0; D.done = false; D.flip = false; drawCard(); };
    $('#dNew').onclick = () => { S.deck = null; renderCards(); };
    $('#dCsv').onclick = () => exportAnki(D.all);
    return;
  }
  const c = D.cards[D.i];
  b.innerHTML = `<p class="small muted" style="text-align:center">Card ${D.i + 1} of ${D.cards.length} · <span class="tag">${esc(c.topic || 'General')}</span></p>
    <div class="deck-stage">
      <button class="deck-nav" id="dPrev" aria-label="Previous card" ${D.i === 0 ? 'disabled' : ''}>←</button>
      <div class="deck"><div class="fc ${D.flip ? 'flip' : ''}" id="fc"><div class="front"><div class="big">${esc(c.front)}</div><span class="hint">Click or press Space to flip</span></div>
      <div class="back"><div class="big">${esc(c.back)}</div></div></div></div>
      <button class="deck-nav" id="dNext" aria-label="Next card">→</button>
    </div>
    <div class="fcbar"><button class="btn" id="dMissBtn">Missed it</button><button class="btn primary" id="dGot">Got it</button>
    <button class="btn ghost" id="dShuf">Shuffle</button><button class="btn ghost" id="dCsv2">Anki CSV</button></div>`;
  $('#fc').onclick = flipCard;
  $('#dPrev').onclick = () => { if (D.i > 0) { D.i--; D.flip = false; drawCard(); } };
  $('#dNext').onclick = () => advance();
  $('#dMissBtn').onclick = () => { D.missed.push(c); advance(); };
  $('#dGot').onclick = () => { D.known++; advance(); };
  $('#dShuf').onclick = () => { D.cards.sort(() => Math.random() - .5); D.i = 0; D.flip = false; drawCard(); };
  $('#dCsv2').onclick = () => exportAnki(D.all);
}
function flipCard() { const D = S.deck; if (!D || D.done) return; D.flip = !D.flip; $('#fc')?.classList.toggle('flip', D.flip); }
function advance() { const D = S.deck; D.flip = false; if (D.i + 1 >= D.cards.length) { D.done = true; markToday(); } else D.i++; drawCard(); }
async function exportAnki(cards) { try { download(await api('/api/flashcards/anki', { body: { cards }, blob: true }), 'flashcards.csv'); } catch (e) { toast(e.message, true); } }

/* Digest & Notebook */
$$('#digestSeg button').forEach(b => b.onclick = () => { S.digest.tab = b.dataset.d; renderDigest(); });
function renderDigest() {
  $$('#digestSeg button').forEach(x => x.setAttribute('aria-pressed', x.dataset.d === S.digest.tab));
  const b = $('#digestBody'); if (!hasShelf()) { b.innerHTML = needShelf(); return; }
  const t = S.digest.tab, D = S.digest;
  if (t === 'summary') {
    b.innerHTML = `<div class="row" style="max-width:540px;align-items:flex-end"><label class="f">Style<select id="sStyle"><option>bullet summary</option><option>one-page cheat sheet</option><option>exam-focused revision notes</option></select></label>
      <button class="btn primary" id="sGo">Write it</button></div><div id="sOut" style="margin-top:16px"></div>`;
    const show = () => { if (!D.summary) return; $('#sOut').innerHTML = `<div class="prose card">${md(D.summary)}</div><div class="acts"><button class="btn sm" id="sCp">Copy</button><button class="btn sm" id="sSv">Save to notebook</button><button class="btn sm" id="sDl">Download .md</button></div>`;
      $('#sCp').onclick = () => copy(D.summary); $('#sSv').onclick = () => { notes.add('Summary', D.summary, 'summary'); toast('Saved'); }; $('#sDl').onclick = () => download(D.summary, 'summary.md'); };
    show();
    $('#sGo').onclick = () => busy($('#sGo'), async () => { D.summary = (await api('/api/summary', { body: { style: $('#sStyle').value, sources: getSel() } })).summary; show(); });
  } else if (t === 'glossary') {
    b.innerHTML = `<div class="row" style="max-width:540px;align-items:flex-end"><label class="f">Filter<input type="text" id="gF" placeholder="Search terms"></label>
      <button class="btn primary" id="gGo">${D.glossary ? 'Rebuild' : 'Build glossary'}</button></div><div id="gOut" class="terms"></div>`;
    const draw = () => { const f = $('#gF').value.toLowerCase(); $('#gOut').innerHTML = (D.glossary || []).filter(x => (x.term + x.definition).toLowerCase().includes(f))
      .map(x => `<div class="term"><b>${esc(x.term)}</b><span>${esc(x.definition)}</span><div class="small muted" style="margin-top:4px">${esc(x.source || '')}</div></div>`).join(''); };
    draw(); $('#gF').oninput = draw;
    $('#gGo').onclick = () => busy($('#gGo'), async () => { D.glossary = (await api('/api/glossary', { body: { sources: getSel() } })).terms; renderDigest(); });
  } else {
    b.innerHTML = `<div><button class="btn primary" id="lGo">${D.likely ? 'Refresh' : 'Predict likely questions'}</button>
      <p class="small muted">Based on what your slides stress.</p></div><div id="lOut" class="stack" style="margin-top:14px"></div>`;
    $('#lOut').innerHTML = (D.likely || []).map((q, i) => `<div class="lq"><span class="mk">${esc(q.marks ?? '?')}m</span><div style="flex:1"><b>${esc(q.question)}</b>
      <div class="small muted">${esc(q.why || '')} · ${esc(q.topic || '')} · ${esc(q.source || '')}</div></div><button class="btn sm" data-i="${i}">Answer it</button></div>`).join('');
    $$('#lOut .btn').forEach(x => x.onclick = () => ask(D.likely[+x.dataset.i].question, 'exam'));
    $('#lGo').onclick = () => busy($('#lGo'), async () => { D.likely = (await api('/api/likely', { body: { sources: getSel() } })).questions; renderDigest(); });
  }
}

function renderNotes() {
  const b = $('#notesBody'), all = notes.all();
  b.innerHTML = `<div class="stack"><div class="card"><label class="f">Title<input type="text" id="nT" placeholder="e.g. Things to revise"></label>
    <label class="f" style="margin-top:10px">Note<textarea id="nB" rows="3" placeholder="Markdown works here"></textarea></label>
    <div class="acts"><button class="btn primary" id="nAdd">Add note</button>${all.length ? '<button class="btn" id="nDl">Download all (.md)</button>' : ''}</div></div>
    ${all.length ? all.map(n => `<article class="note"><header><div><b>${esc(n.title)}</b> <span class="tag">${esc(n.kind)}</span></div><div><span class="small muted">${new Date(n.ts).toLocaleDateString()}</span>
      <button class="btn ghost sm" data-del="${n.id}">Delete</button></div></header><div class="prose">${md(n.body)}</div></article>`).join('')
      : '<div class="empty"><b>No notes yet</b><p class="small muted">Save an answer from Ask or write one above.</p></div>'}</div>`;
  $('#nAdd').onclick = () => { const t = $('#nT').value.trim(), body = $('#nB').value.trim(); if (!body) return toast('Write something first', true); notes.add(t || 'Untitled', body); renderNotes(); };
  $('#nDl')?.addEventListener('click', () => download(all.map(n => `## ${n.title}\n\n${n.body}\n`).join('\n---\n\n'), 'notebook.md'));
  $$('[data-del]', b).forEach(x => x.onclick = () => { notes.del(+x.dataset.del); renderNotes(); });
}

/* Progress 3-Row Full-Page Dashboard */
async function renderProgress() {
  const b = $('#progressBody');
  const topics = prog.summary();
  const weak = prog.weak();
  const total = topics.reduce((a, t) => a + t.attempts, 0);
  const acc = total ? Math.round(topics.reduce((a, t) => a + (t.accuracy / 100) * t.attempts, 0) / total * 100) : 0;
  const vivaAvg = prog.vivaAvg();
  const vivaPct = vivaAvg === null ? 0 : Math.round(Number(vivaAvg) * 10);
  const covPct = hasShelf() ? Math.min(100, Math.round((topics.length / Math.max(4, S.topics.list.length || 4)) * 100)) : 0;
  const ready = total ? Math.round(covPct * 0.3 + acc * 0.45 + (vivaAvg === null ? acc : vivaPct) * 0.25) : 0;
  const mList = mistakes.all();
  const soon = LS.get('slcm.examDate', new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10));
  const planRows = (S.plan || []).map(r => `<div class="plan-row"><span class="day-tag">${esc(r.day)}</span><span>${esc(r.task)}</span></div>`).join('');
  const circ = 2 * Math.PI * 38;
  const dash = circ * (1 - ready / 100);

  b.innerHTML = `
    <div class="stats">
      <div class="stat"><div class="stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg></div><div><b>${total ? acc + '%' : '—'}</b><span>Overall accuracy</span></div></div>
      <div class="stat"><div class="stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2c.5 4.5-3 6.5-3 10a5 5 0 0 0 10 0c0-4-3-6.5-3-10-1 2-2.5 3-4 0z"/></svg></div><div><b>${streak()} days</b><span>Study streak</span></div></div>
      <div class="stat"><div class="stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg></div><div><b>${total}</b><span>Questions done</span></div></div>
      <div class="stat"><div class="stat-ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/></svg></div><div><b>${vivaAvg === null ? '—' : vivaAvg + '/10'}</b><span>Avg viva mark</span></div></div>
    </div>

    <div class="two">
      <div>
        <h3 class="subhead">Accuracy by topic</h3>
        ${topics.length ? `<div class="bars">${topics.map(t => `<div class="bar"><span title="${esc(t.topic)}">${esc(t.topic)}</span><div class="tr"><div class="fl" style="width:${t.accuracy}%"></div></div><span>${t.accuracy}%</span></div>`).join('')}</div>
          ${weak.length ? `<span class="weak-pill">Weak topics: ${esc(weak.join(', '))}</span>` : ''}
          <div class="acts"><button class="btn ghost sm" id="rstP">Reset progress</button></div>`
          : '<div class="empty"><b>No quiz history yet</b><p class="small muted">Finish a quiz in Practice or answer a Viva question to populate topic mastery.</p></div>'}
      </div>
      <div>
        <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:8px">
          <h3 class="subhead" style="margin:0">Revision plan</h3>
          <button class="btn sm primary" id="plGo">${S.plan ? 'Refresh' : 'Build plan'}</button>
        </div>
        <div class="row" style="margin-bottom:10px">
          <label class="f">Exam date<input type="date" id="plD" value="${soon}"></label>
          <label class="f">Hours/day<input type="number" id="plH" min="0.5" max="12" step="0.5" value="2"></label>
        </div>
        <div id="plOut" class="plan-rows">${planRows || '<p class="small muted">Click "Build plan" to generate a schedule weighted toward your weak topics.</p>'}</div>
      </div>
    </div>

    <div class="two">
      <div>
        <h3 class="subhead">Exam readiness</h3>
        <div class="readiness-wrap">
          <div class="gauge">
            <svg viewBox="0 0 96 96">
              <circle cx="48" cy="48" r="38" fill="none" stroke="rgba(37,99,235,0.16)" stroke-width="8"/>
              <circle cx="48" cy="48" r="38" fill="none" stroke="url(#rg)" stroke-width="8" stroke-linecap="round" stroke-dasharray="${circ}" stroke-dashoffset="${dash}"/>
              <defs><linearGradient id="rg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#2563eb"/><stop offset="100%" stop-color="#38bdf8"/></linearGradient></defs>
            </svg>
            <div class="gauge-txt"><b>${ready}</b><span>/ 100 Ready</span></div>
          </div>
          <div class="readiness-bars">
            <div class="bar"><span style="font-size:0.78rem">Syllabus coverage</span><div class="tr"><div class="fl" style="width:${covPct}%"></div></div><span>${covPct}%</span></div>
            <div class="bar"><span style="font-size:0.78rem">Quiz mastery</span><div class="tr"><div class="fl" style="width:${acc}%"></div></div><span>${acc}%</span></div>
            <div class="bar"><span style="font-size:0.78rem">Viva avg</span><div class="tr"><div class="fl" style="width:${vivaPct}%"></div></div><span>${vivaPct}%</span></div>
          </div>
        </div>
      </div>
      <div>
        <h3 class="subhead">Mistake bank</h3>
        <div class="mistake-box">
          ${mList.length ? mList.slice(0, 4).map((m, i) => `<div class="mistake-row"><span>${i + 1}. ${esc(m.question)}</span><span class="tag">${esc(m.topic)}</span></div>`).join('') +
            `<button class="btn primary sm" id="retryMistakesBtn" style="margin-top:4px">Retry ${mList.filter(x => x.kind === 'mcq').length || mList.length} mistakes ↗</button>`
            : '<p class="small muted" style="margin:6px 0">Missed MCQs and low-scoring Viva questions will be collected here for one-click drilling.</p>'}
        </div>
      </div>
    </div>`;

  $('#rstP')?.addEventListener('click', async () => { prog.reset(); try { await api('/api/progress', { method: 'DELETE' }); } catch {} renderProgress(); });
  $('#plD')?.addEventListener('change', e => { LS.set('slcm.examDate', e.target.value); });
  $('#retryMistakesBtn')?.addEventListener('click', () => {
    const mcqs = mList.filter(m => m.kind === 'mcq' && m.raw?.options).map(m => m.raw);
    if (mcqs.length) {
      S.quiz = { qs: mcqs, i: 0, picks: [], done: false, record: false };
      showTab('practice');
      drawQuiz();
    } else {
      showTab('viva');
    }
  });
  $('#plGo').onclick = () => busy($('#plGo'), async () => {
    LS.set('slcm.examDate', $('#plD').value);
    const days = Math.max(1, Math.min(90, Math.ceil((new Date($('#plD').value) - new Date()) / 864e5)));
    if (!Number.isFinite(days)) throw new Error('Pick an exam date.');
    const { plan } = await api('/api/plan', { body: { days, hours: +$('#plH').value, weak_topics: weak, sources: getSel() } });
    S.plan = Array.isArray(plan) ? plan : [{ day: 'Plan', task: String(plan) }];
    LS.set('slcm.plan', S.plan);
    renderProgress();
  });
}

let fEnd = 0, fTick = null;
$('#focusBtn').onclick = () => {
  if (fEnd) { clearInterval(fTick); fEnd = 0; $('#focusBtn').textContent = 'Focus 25:00'; return toast('Focus timer stopped'); }
  fEnd = Date.now() + 25 * 60e3; toast('25 minutes. Phone away.');
  fTick = setInterval(() => {
    const left = Math.max(0, fEnd - Date.now()), m = Math.floor(left / 6e4), s = Math.floor(left % 6e4 / 1e3);
    $('#focusBtn').textContent = `Focus ${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    if (!left) { clearInterval(fTick); fEnd = 0; $('#focusBtn').textContent = 'Focus 25:00'; toast('Block done. Take five.');
      const d = new Date().toISOString().slice(0, 10), f = LS.get('slcm.focus', {}); f[d] = (f[d] || 0) + 1; LS.set('slcm.focus', f); markToday(); }
  }, 1000);
};

function setTheme(t) { document.documentElement.dataset.theme = t; $('#themeBtn').textContent = t === 'night' ? 'Day mode' : 'Night mode'; LS.set('slcm.theme', t); }
$('#themeBtn').onclick = () => setTheme(document.documentElement.dataset.theme === 'night' ? 'day' : 'night');
setTheme(LS.get('slcm.theme', 'day'));

document.addEventListener('keydown', e => {
  if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName) || e.metaKey || e.ctrlKey) return;
  const t = curTab();
  if (t === 'practice' && S.quiz && !S.quiz.done) {
    const k = e.key.toUpperCase();
    if ('ABCD'.includes(k) && k.length === 1) pick(k);
    if (e.key === 'Enter' && S.quiz.picks[S.quiz.i]) nextQ();
  }
  if (t === 'cards' && S.deck && !S.deck.done) {
    if (e.key === ' ') { e.preventDefault(); flipCard(); }
    if (e.key === 'ArrowRight') advance();
    if (e.key === 'ArrowLeft' && S.deck.i > 0) { S.deck.i--; S.deck.flip = false; drawCard(); }
  }
});

(async function boot() {
  try {
    const h = await api('/api/health');
    if (!h.llm_ready) { const bn = $('#banner'); bn.textContent = 'Model setup needed: ' + (h.error || 'missing API key'); bn.classList.remove('hidden'); }
  } catch (e) { toast(e.message, true); }
  await refreshShelf().catch(e => toast(e.message, true));
  showTab((location.hash || '#ask').slice(1));
  renderThread();
})();
})();
