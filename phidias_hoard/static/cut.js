// The cutting page: figures on the left, the figure in the middle, its cuts, parts and printing on the right.
import { $, api, el } from '/ui.js';
import { lang, num, stage, tr, volume, words } from '/cut-text.js';
import { View, fetchView, THREE } from '/cut-view.js';

document.documentElement.lang = lang;
document.title = `${tr('title')}, Phidias`;

const S = { list: null, doc: null, id: '', mode: 'figure', tool: 'look', cut: null, part: null, tab: 'cuts', bed: 0, open: 1, snap: 0.6, points: [], path: null, job: null, ready: true, seen: 0 };
const call = (name, args = {}) => api('/api/ui/call', { method: 'POST', body: { name, arguments: args } });
const sleep = (ms) => new Promise((go) => setTimeout(go, ms));
const ICONS = {
  undo: 'M5.5 3 2.5 6l3 3M2.5 6h7a4 4 0 0 1 0 8H7', redo: 'M10.5 3l3 3-3 3M13.5 6h-7a4 4 0 0 0 0 8H9', down: 'M8 2.5v8m0 0 3.2-3.2M8 10.5 4.8 7.3M3 13.5h10', trash: 'M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 9h5.8l.6-9',
  list: 'M2.5 4h11M2.5 8h11M2.5 12h11', side: 'M3 5h6M12 5h1M3 11h1M7 11h6M10.5 3.5v3M5.5 9.5v3', more: 'M3.5 8h.01M8 8h.01M12.5 8h.01',
};
const icon = (name) => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 16 16'); svg.setAttribute('class', 'cut-ic'); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = `<path d="${ICONS[name]}"/>`;
  return svg;
};

function toast(text, action) {
  const node = el('div', { class: 'h-toast h-suelto', role: 'status' }, el('span', { text }));
  if (action) node.append(el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => { node.remove(); action.run(); } }, action.label));
  $('toasts').append(node);
  while ($('toasts').children.length > 3) $('toasts').firstChild.remove();
  setTimeout(() => node.remove(), action ? 7000 : 5000);
}
const fail = (err) => { console.warn(err); toast([err.message, err.hint].filter(Boolean).join(' ')); };
const guard = (fn) => async (...a) => { try { return await fn(...a); } catch (err) { fail(err); return null; } };

// Redraw a panel without losing the field being used.
function fill(box, nodes) {
  const key = document.activeElement?.closest?.('[data-key]')?.dataset.key;
  const inside = key && box.contains(document.activeElement);
  const top = box.scrollTop;
  box.replaceChildren(...[].concat(nodes).flat().filter(Boolean));
  box.scrollTop = top;
  if (inside) box.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
}
const row = (label, ...control) => el('label', { class: 'h-dato' }, el('span', { text: label }), ...control);
const pick = (key, value, options, change, more = {}) => {
  const s = el('select', { class: 'h-sel', dataset: { key }, ...more, onchange: () => change(s.value) });
  for (const o of options) {
    if (o.group) s.append(el('optgroup', { label: o.group }, ...o.options.map(([v, text]) => el('option', { value: v, selected: v === value }, text))));
    else s.append(el('option', { value: o[0], selected: String(o[0]) === String(value) }, o[1]));
  }
  return s;
};
const number = (key, value, change, more = {}) => {
  const n = el('input', { class: 'h-campo', type: 'number', inputmode: 'decimal', dataset: { key }, value: value ?? '', ...more });
  n.addEventListener('change', () => { if (n.value !== '' && !Number.isFinite(n.valueAsNumber)) return; change(n.value === '' ? null : n.valueAsNumber); });
  return n;
};

// ------------------------------------------------------------------ the 3D view
let view = null;
try {
  view = new View($('view'), {
    chose: (id) => choose(id), hover: (p) => hover(p), pick: (p, ev) => placed(p, ev), miss: () => toast(tr('noTouch')), name: (c) => tr('number', { n: c.id.slice(1) }),
    part: (id) => { S.part = id === S.part ? null : id; view.markPart(S.part); if (S.part) setTab('parts'); else paintSide(); },
    moved: (id, point, normal, done) => (done ? commitMove(id, point, normal) : tryMove(id, point, normal)),
  });
  view.dom.setAttribute('aria-label', tr('view3d'));
} catch (err) {
  console.warn(err);
}

// ------------------------------------------------------------------ figures
async function refreshList() {
  const got = await api('/api/cuts');
  S.list = got.cuts; S.ready = got.ready;
  paintList();
  const mine = S.list.find((c) => c.id === S.id);
  if (mine && S.doc && !S.job && mine.updated > S.doc.updated + 0.001) await load(S.id);      // somebody else changed it
  return got;
}

function paintList() {
  const rows = (S.list || []).map((c) => el('button', {
    class: 'h-fila cut-fig', type: 'button', 'aria-current': String(c.id === S.id), dataset: { hoardThing: c.uri, hoardType: 'mesh', hoardTitle: c.name, key: c.id },
    onclick: () => { location.hash = `#/cut/${c.id}`; $('app').dataset.ve = ''; },
  }, el('img', { src: c.state === 'ready' ? `/api/cuts/${c.id}/picture/${c.parts ? 'parts' : 'figure'}.png?v=${Math.round(c.updated || 0)}` : null, alt: '', loading: 'lazy', onerror: (e) => { e.target.style.visibility = 'hidden'; } }),
  el('span', { class: 'h-crece' }, el('b', { text: c.name }), el('small', { class: 'h-sub', text: c.parts ? pieces(c.parts) : c.size_mm ? `${num(Math.max(...c.size_mm))} mm` : c.state === 'failed' ? tr('failed', { why: '' }).replace(/[:.]\s*$/, '') : tr('opening') }))));
  fill($('list'), [el('div', { class: 'cut-new' }, el('button', { class: 'h-btn', type: 'button', id: 'open', onclick: () => $('file').click() }, tr('open')),
    el('button', { class: 'h-btn h-btn-i', type: 'button', title: tr('fromProject'), 'aria-label': tr('fromProject'), onclick: guard(fromProject) }, icon('more'))), ...rows]);
}
const pieces = (n) => (n === 1 ? tr('piece1') : tr('pieces', { n }));
const beds = (n) => (n === 1 ? tr('bed1') : tr('bedsN', { n }));

async function sendFile(file) {
  if (!file) return;
  if (!S.ready) { toast(tr('notReady')); return; }
  S.job = { stage: tr('opening'), progress: 0, own: true };
  paintJob();
  try {
    const got = await api(`/api/cuts/upload?name=${encodeURIComponent(file.name)}`, { method: 'POST', raw: file });
    await adopt(got);
  } catch (err) { S.job = null; paintJob(); fail(err); }
}

async function adopt(got) {
  S.job = null;
  S.id = got.cut.id; S.doc = got.cut;
  history.pushState(null, '', `#/cut/${S.id}`);
  await refreshList();
  view?.setFigure(null); view?.setParts(null);
  await follow(got.job, tr('opening'));
  await load(S.id);
  if (got.next) await follow(got.next, tr('suggesting'));
}

async function fromProject() {
  const got = await call('project_list');
  const list = (got.projects || []).filter((p) => { const r = p.results || {}; return Array.isArray(r) ? r.some((x) => x === 'closed' || x === 'sculpt') : r.closed || r.sculpt; });
  if (!list.length) { toast(tr('noProjects')); return; }
  const id = await ask(tr('fromProject'), [row(tr('projectAsk'), pick('project', list[0].id, list.map((p) => [p.id, p.name]), () => {}))], tr('openIt'), (form) => form.querySelector('select').value);
  if (!id) return;
  const got2 = await call('cut_open', { project_id: id, wait: false });
  await adopt(got2);
}

function ask(title, body, label, value, danger = false) {
  return new Promise((done) => {
    const before = document.activeElement;
    const veil = el('div', { class: 'h-velo' });
    const close = (v) => { veil.remove(); form.remove(); before?.focus?.(); done(v); };
    const form = el('form', { class: 'h-dialogo h-suelto', role: 'dialog', 'aria-modal': 'true', 'aria-label': title, onsubmit: (e) => { e.preventDefault(); close(value(form)); } },
      el('h2', { text: title }), ...body, el('div', { class: 'h-pie' }, el('button', { class: 'h-btn', type: 'button', onclick: () => close(null) }, tr('cancel')), el('button', { class: `h-btn ${danger ? 'h-btn-x h-lleno' : 'h-btn-1'}`, type: 'submit' }, label)));
    veil.addEventListener('click', () => close(null));
    form.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(null); } });
    document.body.append(veil, form);
    (form.querySelector('input,select') || form.querySelector('[type=submit]')).focus();
  });
}

function menu(button, items) {
  document.querySelector('.h-menu')?.remove();
  const box = el('div', { class: 'h-menu h-suelto', role: 'menu' });
  const close = () => { box.remove(); removeEventListener('pointerdown', away, true); button.setAttribute('aria-expanded', 'false'); };
  const away = (e) => { if (!box.contains(e.target) && !button.contains(e.target)) close(); };
  for (const it of items) box.append(it === '-' ? el('hr') : el('button', { class: 'h-fila', role: 'menuitem', type: 'button', onclick: () => { close(); it.run(); } }, el('span', { class: 'h-crece', text: it.text }), it.keys ? el('small', { text: it.keys }) : null));
  document.body.append(box);
  const r = button.getBoundingClientRect(), w = box.offsetWidth;
  box.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.right - w))}px`;
  box.style.top = `${r.bottom + 5}px`;
  button.setAttribute('aria-expanded', 'true');
  box.addEventListener('keydown', (e) => {
    const all = [...box.querySelectorAll('button')], at = all.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { all[(at + 1) % all.length].focus(); e.preventDefault(); } else if (e.key === 'ArrowUp') { all[(at - 1 + all.length) % all.length].focus(); e.preventDefault(); } else if (e.key === 'Escape') { close(); button.focus(); e.stopPropagation(); }
  });
  addEventListener('pointerdown', away, true);
  box.querySelector('button')?.focus();
}

// ------------------------------------------------------------------ one figure
async function load(id) {
  const doc = await api(`/api/cuts/${id}`);
  const other = S.shown !== `${id}:${(doc.size_mm || []).join()}:${doc.up}`;
  S.id = id; S.doc = doc;
  if (S.cut && !doc.cuts.some((c) => c.id === S.cut)) S.cut = null;
  const running = doc.jobs?.[0];
  if (doc.state === 'ready' && other && view) {
    view.setBed(doc.bed.size);
    view.setFigure(await fetchView(`/api/cuts/${id}/view.bin?v=${Math.round(doc.updated)}`));
    S.shown = `${id}:${doc.size_mm.join()}:${doc.up}`; S.cutAt = 0; S.mode = 'figure'; S.tool = 'look'; S.cut = null; S.part = null; S.points = []; S.path = null;
  }
  await showMade();
  sync();
  if (running && !S.job) { follow(running, { open: tr('opening'), suggest: tr('suggesting'), make: tr('making') }[running.kind]).then(() => load(id)).catch(fail); }
}

async function showMade(play = false) {
  const made = S.doc.made;
  if (!made) { if (S.cutAt) view?.setParts(null); S.cutAt = 0; if (S.mode !== 'figure') S.mode = 'figure'; return; }
  if (S.cutAt === made.at || !view) return;
  view.bed = S.doc.bed.size;
  view.setParts(await fetchView(`/api/cuts/${S.id}/view.bin?what=parts&v=${made.at}`), made);
  S.cutAt = made.at;
  if (play) { S.mode = 'parts'; view.setMode('parts'); view.glide(0, S.open, 320); }
}

// Everything on screen from what is known now.
function sync() {
  const doc = S.doc;
  $('name').hidden = !doc;
  if (doc) { $('name').textContent = doc.name; $('name').title = tr('rename'); }
  const ready = doc?.state === 'ready';
  $('undo').disabled = !doc?.can?.undo || !!S.job; $('redo').disabled = !doc?.can?.redo || !!S.job;
  $('export').disabled = !doc?.made;
  const on = ready ? doc.cuts.filter((c) => c.on) : [];
  $('make').disabled = !ready || !!S.job || !on.length || doc.fresh;
  $('make').textContent = doc?.made ? (doc.fresh ? tr('made') : tr('remake')) : tr('make');
  document.querySelector('meta[name="hoard-thing"]')?.remove();
  if (doc) document.head.append(el('meta', { name: 'hoard-thing', content: doc.uri }));
  $('empty').hidden = !!doc && doc.state !== 'failed' && !!view;
  if (!$('empty').hidden) fill($('empty'), !view ? [el('b', { text: tr('no3d') })] : doc?.state === 'failed'
    ? [el('b', { text: tr('failed', { why: doc.error || '' }) }), el('button', { class: 'h-btn', type: 'button', onclick: guard(removeFigure) }, tr('delete'))]
    : [el('b', { text: S.ready ? tr('empty') : tr('notReady') }), S.ready ? el('span', { text: tr('emptyText') }) : null, S.ready ? el('button', { class: 'h-btn', type: 'button', onclick: () => $('file').click() }, tr('open')) : null]);
  $('eyes').hidden = !ready;
  paintTools(); paintSide(); paintState(); paintCuts(); paintList();
  if (view && view.mode !== S.mode) view.setMode(S.mode, S.bed);
}

function paintCuts() {
  if (view && S.doc?.state === 'ready') view.setCuts(S.doc.cuts.map((c) => (S.trial?.id === c.id ? { ...c, ...S.trial } : c)), S.cut);
}

function paintTools() {
  const doc = S.doc, ready = doc?.state === 'ready';
  const seg = (label, options, value, set, off = () => false) => el('div', { class: 'h-seg', role: 'group', 'aria-label': label }, ...options.map(([k, text]) => el('button', {
    type: 'button', 'aria-pressed': String(k === value), disabled: !ready || off(k), dataset: { key: `${label}-${k}` }, onclick: () => set(k) }, text)));
  const parts = [seg(tr('cut'), [['look', tr('look')], ['ring', tr('ring')], ['line', tr('line')]], S.mode === 'figure' ? S.tool : '', setTool), el('span', { class: 'h-crece' })];
  if (S.mode === 'parts') {
    const slide = el('input', { type: 'range', class: 'h-des', min: 0, max: 1.6, step: 0.01, value: S.open, 'aria-label': tr('opened'), dataset: { key: 'open' }, oninput: () => { S.open = slide.valueAsNumber; view.spread(S.open); } });
    parts.push(el('label', { class: 'cut-open' }, el('span', { text: tr('opened') }), slide));
  }
  if (S.mode === 'beds' && doc?.made?.beds.length > 1) {
    parts.push(pick('bed', String(S.bed), [['0', tr('allBeds')], ...doc.made.beds.map((_, n) => [String(n + 1), tr('bed', { n: n + 1 })])], (v) => { S.bed = Number(v); view.setMode('beds', S.bed); }, { 'aria-label': tr('beds'), style: 'width:120px' }));
  }
  parts.push(seg(tr('look'), [['figure', tr('figure')], ['parts', tr('parts')], ['beds', tr('beds')]], S.mode, setMode, (k) => k !== 'figure' && !doc?.made));
  fill($('tools'), parts);
  const stale = !!doc?.made && !doc.fresh && S.mode !== 'figure';
  $('stale').hidden = !stale;
  if (stale) fill($('stale'), [el('span', { class: 'h-crece', text: tr('stale') }), el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => make() }, tr('remake'))]);
  paintHint();
}

function paintHint() {
  const show = S.mode === 'figure' && S.tool !== 'look' && S.doc?.state === 'ready';
  $('hint').hidden = !show;
  if (!show) return;
  if (S.tool === 'ring') { fill($('hint'), [el('span', { text: tr('ringHint') })]); return; }
  const slide = el('input', { type: 'range', class: 'h-des', min: 0, max: 1, step: 0.05, value: S.snap, dataset: { key: 'snap' }, 'aria-label': tr('lineSnap'), onchange: () => { S.snap = slide.valueAsNumber; trace(); } });
  fill($('hint'), [el('span', { text: S.busy ? tr('pathing') : tr('lineHint') }), el('div', { class: 'cut-row' }, el('span', { text: tr('lineSnap') }), slide),
    S.points.length ? el('div', { class: 'cut-row' }, el('button', { class: 'h-btn h-btn-s', type: 'button', disabled: S.points.length < 3, onclick: () => closeLine() }, tr('lineClose')),
      el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => { S.points = []; S.path = null; view.setLine(null); paintHint(); } }, tr('lineClear'))) : null]);
}

function paintState() {
  const d = S.doc;
  if (!d || d.state !== 'ready') { fill($('state'), el('span', { text: S.list?.length ? `${S.list.length} ${tr('figures').toLowerCase()}` : '' })); return; }
  const out = [el('span', { text: tr('statusFigure', { x: num(d.size_mm[0]), y: num(d.size_mm[1]), z: num(d.size_mm[2]), v: volume(d.volume_mm3) }) })];
  if (d.made) {
    out.push(el('span', { text: tr('status1', { parts: pieces(d.made.parts.filter((p) => !p.loose).length), beds: beds(d.made.beds.length), g: num(d.made.grams) }) }));
    out.push(el('span', { text: tr('statusSupport', { a: volume(d.support_mm3), b: volume(d.made.support_mm3) }) }));
  }
  fill($('state'), out);
}

// ------------------------------------------------------------------ work in the background
async function follow(job, label) {
  if (!job) return null;
  S.job = { ...job, label };
  paintJob(); sync();
  try {
    for (;;) {
      const now = await call('cut_job', { job_id: job.id });
      if (now.state === 'done') return now.result;
      if (now.state === 'error') { if (now.code === 'stopped') { toast(tr('stopped')); return null; } throw new Error(now.error); }
      S.job = { ...now, label };
      paintJob();
      await sleep(320);
    }
  } finally { S.job = null; paintJob(); }
}

function paintJob() {
  const j = S.job;
  $('job').hidden = !j;
  if (!j) return;
  fill($('job'), [el('div', { class: 'cut-row' }, el('span', { class: 'h-crece', text: j.label ? `${j.label}: ${stage(j.stage || '')}` : j.stage }), el('span', { class: 'h-sub', text: `${Math.round(100 * (j.progress || 0))} %` }),
    j.id ? el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', dataset: { key: 'stop' }, onclick: guard(() => call('cut_job', { job_id: j.id, stop: true })) }, tr('stop')) : null),
  el('div', { class: 'h-prog', style: `--v:${j.progress || 0}` })]);
}

const make = guard(async () => {
  if (S.job || !S.doc) return;
  setTool('look');
  const { job } = await call('cut_make', { cut_id: S.id, wait: false });
  const done = await follow(job, tr('making'));
  S.doc = await api(`/api/cuts/${S.id}`);
  if (done) { await showMade(true); S.tab = S.doc.made.cuts.some((c) => c.state !== 'ok') ? 'cuts' : 'parts'; }
  sync();
  refreshList().catch(fail);
});

const suggest = guard(async () => {
  const { job } = await call('cut_suggest', { cut_id: S.id, wait: false });
  const got = await follow(job, tr('suggesting'));
  await load(S.id);
  if (got) toast(got.found ? tr('found', { n: got.found, on: got.chosen }) : tr('found0'));
});

const change = guard(async (args) => {
  await call('cut_change', { cut_id: S.id, ...args });
  S.doc = await api(`/api/cuts/${S.id}`);
  S.trial = null;
  sync();
  return S.doc;
});
const edit = (id, args) => change({ update: [{ id, ...args }] });

const undo = guard(async (redo = false) => {
  if (!S.doc || S.job) return;
  if (!S.doc.can[redo ? 'redo' : 'undo']) return;
  await call('cut_undo', { cut_id: S.id, redo });
  S.base = null; S.trial = null;
  await load(S.id);
});

// ------------------------------------------------------------------ choosing, moving and adding cuts
function choose(id) {
  S.cut = id; S.base = null; S.trial = null;
  if (id) S.tab = 'cuts';
  paintCuts(); paintSide();
  $('pane').querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
}

function tryMove(id, point, normal) {
  S.trial = { id, point: point.toArray(), normal: normal.toArray() };
  paintCuts();
}

async function commitMove(id, point, normal) {
  const found = view.surface.section(point, normal).loop;
  if (!found) { S.trial = null; paintCuts(); toast(tr('noTouch')); return; }
  const centre = found.inside ? found.centre : point;
  await edit(id, { point: centre.toArray(), normal: normal.toArray() });
}

let hovering = 0;
function hover(point) {
  if (!point) { view.setHover(null); return; }
  const now = performance.now();
  if (now - hovering < 45) return;
  hovering = now;
  const normal = view.surface.along(point);
  const { loop } = view.surface.section(point, normal);
  view.setHover(loop, normal);
}

const placed = guard(async (point, ev) => {
  if (S.tool === 'ring') {
    const exact = ev.shiftKey;
    const got = await call('cut_ring', { cut_id: S.id, point: point.toArray(), thin: !exact, ...(exact ? { normal: view.surface.along(point).toArray() } : {}) });
    view.setHover(null);
    const doc = await change({ add: [{ point: got.point, normal: got.normal }] });
    if (!doc) return;
    const mine = doc.cuts[doc.cuts.length - 1];
    choose(mine.id);
    toast(got.separates ? tr('added', { n: mine.id.slice(1), share: num(100 * got.share, got.share < 0.02 ? 1 : 0) }) : tr('addedJoined', { n: mine.id.slice(1) }));
    return;
  }
  if (S.tool === 'line') {
    if (S.points.length > 2 && point.distanceTo(S.points[0]) < view.surface.size * 0.02) { await closeLine(); return; }
    S.points.push(point.clone());
    view.setLine(S.points, S.path);
    await trace();
  }
});

// The line is redrawn after each point; only the last request counts.
const trace = guard(async (closed = false) => {
  const turn = (S.turn = (S.turn || 0) + 1);
  if (S.points.length < 2) { S.path = null; view.setLine(S.points, null); paintHint(); return null; }
  S.busy = true; paintHint();
  try {
    const got = await call('cut_path', { cut_id: S.id, points: S.points.map((p) => p.toArray()), snap: S.snap, closed });
    if (turn !== S.turn) return null;
    S.path = got.line;
    view.setLine(S.points, S.path);
    return got;
  } finally { if (turn === S.turn) { S.busy = false; paintHint(); } }
});

const closeLine = guard(async () => {
  if (S.points.length < 3) { toast(tr('lineShort')); return; }
  const got = await trace(true);
  if (!got) return;
  const doc = await change({ add: [{ line: got.line }] });
  S.points = []; S.path = null; view.setLine(null);
  if (doc) { setTool('look'); choose(doc.cuts[doc.cuts.length - 1].id); }
});

function setTool(tool) {
  if (S.mode !== 'figure') { S.mode = 'figure'; view?.setMode('figure'); }
  S.tool = tool; if (view) { view.tool = tool; view.setHover(null); }
  if (tool !== 'line') { S.points = []; S.path = null; view?.setLine(null); }
  paintTools();
}
function setMode(mode) {
  if (mode !== 'figure' && !S.doc?.made) return;
  S.mode = mode; S.tool = 'look'; if (view) { view.tool = 'look'; view.setMode(mode, S.bed); if (mode !== 'figure') view.markPart(S.part); }
  if (S.tab !== 'print') S.tab = mode === 'figure' ? 'cuts' : 'parts';
  paintTools(); paintSide();
}
function setTab(tab) { S.tab = tab; paintSide(); }

// ------------------------------------------------------------------ the inspector
const place = (c) => (c.kind === 'seam' ? tr('seam') : c.by === 'person' ? tr('mine') : tr({ neck: 'neck', root: 'root', bed: 'bedCut' }[c.why?.place] || 'mine'));

function paintSide() {
  fill($('tabs'), [['cuts', tr('cuts')], ['parts', tr('parts')], ['print', tr('print')]].map(([k, text]) => el('button', { type: 'button', role: 'tab', 'aria-selected': String(S.tab === k), dataset: { key: `tab-${k}` }, onclick: () => setTab(k) }, text)));
  $('side').setAttribute('aria-label', tr(S.tab));
  if (!S.doc || S.doc.state !== 'ready') { fill($('pane'), []); return; }
  fill($('pane'), S.tab === 'cuts' ? cutsPane() : S.tab === 'parts' ? partsPane() : printPane());
}

function cutsPane() {
  const doc = S.doc;
  if (!doc.cuts.length) return [el('div', { class: 'h-vacio' }, el('b', { text: tr('none') }), el('span', { text: tr('noneText') }), el('button', { class: 'h-btn', type: 'button', disabled: !!S.job, onclick: suggest }, tr('suggest')))];
  const made = new Map((doc.fresh ? doc.made.cuts : []).map((c) => [c.id, c]));
  const rows = doc.cuts.map((c) => {
    const m = made.get(c.id);
    const bad = m && m.state !== 'ok' ? tr(m.state) : m?.warnings?.length ? tr('tight') : '';
    const line = el('div', { class: `cut-line${c.on ? '' : ' is-off'}`, role: 'option', tabindex: 0, 'aria-selected': String(c.id === S.cut), dataset: { key: `cut-${c.id}` },
      onclick: (e) => { if (e.target.type !== 'checkbox') choose(c.id); }, onkeydown: (e) => cutKeys(e, c) },
    el('input', { type: 'checkbox', class: 'h-cas', checked: c.on, 'aria-label': tr('number', { n: c.id.slice(1) }), dataset: { key: `on-${c.id}` }, onchange: (e) => edit(c.id, { on: e.target.checked }) }),
    el('span', { class: 'cut-no', text: c.id.slice(1) }), el('span', { class: 'h-crece', text: place(c) }),
    bad ? el('span', { class: `h-ins ${m.state === 'ok' ? 'h-ins-on' : 'h-ins-x'}`, text: bad }) : c.why?.saves_mm3 ? el('small', { text: tr('saves', { v: volume(c.why.saves_mm3) }) }) : null);
    return line;
  });
  const chosen = doc.cuts.find((c) => c.id === S.cut);
  return [el('div', { role: 'listbox', 'aria-label': tr('cuts') }, ...rows), chosen ? cutDetail(chosen, made.get(chosen.id)) : null,
    el('div', { class: 'cut-pad' }, el('button', { class: 'h-btn', type: 'button', disabled: !!S.job, onclick: suggest }, tr('suggestAgain')))];
}

function cutKeys(e, c) {
  const ids = S.doc.cuts.map((k) => k.id);
  const go = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (go) { e.preventDefault(); const id = ids[Math.min(ids.length - 1, Math.max(0, ids.indexOf(c.id) + go))]; choose(id); $('pane').querySelector(`[data-key="cut-${id}"]`)?.focus(); }
  else if (e.key === ' ' && e.target.type !== 'checkbox') { e.preventDefault(); e.stopPropagation(); edit(c.id, { on: !c.on }); }
}

const KINDS = ['auto', 'peg', 'dowel', 'magnet', 'pin', 'ball', 'none'];
const kindName = (k) => tr(k === 'none' ? 'noJoint' : k);

function cutDetail(c, m) {
  const j = c.joint || {}, kind = j.kind || 'auto';
  const joint = (args) => edit(c.id, { joint: args });
  const out = [el('header', {}, el('span', { class: 'h-crece', text: tr('number', { n: c.id.slice(1) }) }), el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => removeCut(c) }, tr('remove')))];
  if (m?.reason && m.state !== 'ok') out.push(el('p', { class: 'cut-warn', text: typeof m.reason === 'string' ? m.reason : m.reason[lang] || m.reason.es }));
  for (const w of m?.warnings || []) out.push(el('p', { class: 'cut-warn', text: w[lang] || w.es }));
  if (c.group) out.push(el('p', { text: tr('groupNote') }));
  if (c.kind === 'plane') {
    const base = S.base?.id === c.id ? S.base : (S.base = { id: c.id, point: c.point, normal: c.normal, move: 0, tilt: 0, lean: 0 });
    const n0 = new THREE.Vector3(...base.normal), p0 = new THREE.Vector3(...base.point);
    const x = Math.abs(n0.z) < 0.9 ? new THREE.Vector3(0, 0, 1).cross(n0).normalize() : new THREE.Vector3(1, 0, 0).cross(n0).normalize();
    const y = new THREE.Vector3().crossVectors(n0, x);
    const now = () => {
      const n = n0.clone().applyAxisAngle(x, (base.tilt * Math.PI) / 180).applyAxisAngle(y, (base.lean * Math.PI) / 180);
      return [p0.clone().addScaledVector(n0, base.move), n];
    };
    const slider = (key, label, reach, step, unit) => {
      const shown = el('output', { text: `${num(base[key], 1)}${unit}` });
      const s = el('input', { type: 'range', class: 'h-des', min: -reach, max: reach, step, value: base[key], dataset: { key: `m-${key}` }, 'aria-label': label,
        oninput: () => { base[key] = s.valueAsNumber; shown.textContent = `${num(base[key], 1)}${unit}`; tryMove(c.id, ...now()); }, onchange: () => { const keep = { ...base }; commitMove(c.id, ...now()).then(() => { S.base = keep; paintSide(); }); } });
      return row(label, el('span', { class: 'cut-slide' }, s, shown));
    };
    const reach = Math.max(5, Math.round(view.surface.size * 0.12));
    out.push(slider('move', tr('move'), reach, 0.1, ''), slider('tilt', tr('tilt'), 45, 0.5, '°'), slider('lean', tr('turn'), 45, 0.5, '°'));
    out.push(row(tr('scope'), pick('scope', c.scope, [['limb', tr('limb')], ['through', tr('through')]], (v) => edit(c.id, { scope: v }))));
  } else {
    const f = el('input', { type: 'range', class: 'h-des', min: 0, max: 1, step: 0.05, value: c.flatness || 0, dataset: { key: 'flat' }, onchange: () => edit(c.id, { flatness: f.valueAsNumber }) });
    out.push(row(tr('flatness'), f));
  }
  out.push(row(tr('joint'), pick('kind', kind, KINDS.map((k) => [k, kindName(k)]), (v) => joint({ kind: v, d: 0, depth: 0 }))));
  if (kind !== 'none') {
    const used = m?.joints?.[0];
    const real = kind === 'auto' ? used?.kind : kind;
    if (used) out.push(el('p', { text: `${kindName(used.kind)}, ${num(used.d, 2)} mm${used.kind === 'magnet' ? ` × ${num(used.h, 1)}` : ''}${(used.places || []).length > 1 ? ` × ${used.places.length}` : ''}` }));
    if (['auto', 'peg', 'dowel'].includes(kind)) out.push(row(tr('shape'), pick('shape', j.shape || 'auto', [['auto', tr('shapeAuto')], ...['round', 'd', 'square', 'hex'].map((k) => [k, tr(k)])], (v) => joint({ shape: v }))));
    if (kind !== 'pin') out.push(row(tr(real === 'ball' ? 'widthBall' : real === 'magnet' ? 'widthMagnet' : 'width'), number('d', j.d || null, (v) => joint({ d: v || 0 }), { min: 0, max: 60, step: 0.1, placeholder: used ? num(used.d, 2) : tr('autoValue') })));
    if (kind === 'magnet') out.push(row(tr('height'), number('h', j.h || null, (v) => joint({ h: v || 0 }), { min: 0, max: 20, step: 0.1, placeholder: used?.h ? num(used.h, 1) : '2' })));
    if (!['magnet', 'ball'].includes(kind)) out.push(row(tr('depth'), number('depth', j.depth || null, (v) => joint({ depth: v || 0 }), { min: 0, max: 80, step: 0.5, placeholder: used?.depth_a ? num(Math.max(used.depth_a, used.depth_b), 1) : tr('autoValue') })));
    if (kind !== 'ball') out.push(row(tr('count'), pick('count', String(j.count || 0), [['0', tr('autoValue')], ...[1, 2, 3, 4].map((n) => [String(n), String(n)])], (v) => joint({ count: Number(v) }))));
    if (['auto', 'peg', 'ball'].includes(kind)) out.push(row(tr(kind === 'ball' ? 'maleBall' : 'male'), pick('male', j.male || 'auto', [['auto', tr('sideAuto')], ['a', tr('sideA')], ['b', tr('sideB')]], (v) => joint({ male: v }))));
  }
  if (c.kind === 'plane') out.push(el('div', { class: 'cut-foot' }, el('button', { class: 'h-btn h-btn-s', type: 'button', onclick: guard(async () => {
    const got = await call('cut_ring', { cut_id: S.id, point: c.point, normal: c.normal, thin: true });
    S.base = null;
    await edit(c.id, { point: got.point, normal: got.normal });
  }) }, tr('thinnest'))));
  return el('section', { class: 'cut-one' }, ...out);
}

async function removeCut(c) {
  S.cut = null;
  const doc = await change({ remove: [c.id] });
  if (doc) toast(tr('removed'), { label: tr('undo'), run: () => undo() });
}

function partsPane() {
  const made = S.doc.made;
  if (!made) return [el('div', { class: 'h-vacio' }, el('b', { text: tr('noParts') }), el('span', { text: tr('noPartsText') }))];
  const inBed = (id) => made.beds.findIndex((b) => b.some((q) => q.part === id)) + 1;
  const solid = made.parts.filter((p) => !p.loose), pins = made.parts.filter((p) => p.loose);
  const line = (p) => {
    const name = el('input', { value: p.name, maxlength: 60, 'aria-label': tr('part'), dataset: { key: `n-${p.id}` }, onclick: (e) => e.stopPropagation() });
    name.addEventListener('change', () => change({ rename: { [p.id]: name.value } }));
    name.addEventListener('keydown', (e) => { if (e.key === 'Enter') name.blur(); });
    return el('tr', { tabindex: 0, 'aria-selected': String(S.part === p.id), dataset: { key: `p-${p.id}` }, onclick: () => showPart(p.id), onkeydown: (e) => { if (e.key === 'Enter' && e.target.tagName === 'TR') showPart(p.id); } },
      el('td', {}, name, el('small', { class: p.fits ? '' : 'cut-warn', text: p.fits ? p.size_mm.map((v) => num(v)).join(' × ') : tr('tooBig') })),
      el('td', { class: 'h-num' }, `${num(p.grams, 1)} g`, el('small', { text: p.support_mm3 >= 1 ? volume(p.support_mm3) : '0' })), el('td', { class: 'h-num', text: String(inBed(p.id)) }));
  };
  const chosen = solid.find((p) => p.id === S.part);
  const out = [el('div', { class: 'cut-pad cut-phone' }, el('button', { class: 'h-btn', type: 'button', 'aria-haspopup': 'menu', onclick: (e) => exportMenu(e.currentTarget) }, tr('export'))), el('table', { class: 'h-tabla cut-table' }, el('thead', {}, el('tr', {}, el('th', { text: tr('part') }), el('th', { class: 'h-num', text: `${tr('weight')}, ${tr('support').toLowerCase()}` }), el('th', { class: 'h-num', text: tr('inBed') }))), el('tbody', {}, ...solid.map(line)))];
  if (pins.length) {
    const sizes = new Map();
    for (const p of pins) { const k = `${num(p.d, 2)} × ${num(p.length, 1)} mm`; sizes.set(k, (sizes.get(k) || 0) + 1); }
    out.push(el('div', { class: 'cut-pins', text: `${pins.length === 1 ? tr('pins1') : tr('pins', { n: pins.length })}: ${[...sizes].map(([k, n]) => (n > 1 ? `${n} de ${k}`.replace(' de ', lang === 'en' ? ' of ' : ' de ') : k)).join(', ')}` }));
  }
  if (chosen) out.push(el('div', { class: 'cut-pad cut-foot' }, el('a', { class: 'h-btn h-btn-s', href: `/api/cuts/${S.id}/part/${chosen.id}.stl`, download: '' }, tr('files')), el('a', { class: 'h-btn h-btn-s', href: `/api/cuts/${S.id}/part/${chosen.id}.3mf`, download: '' }, tr('files3'))));
  return out;
}

function showPart(id) {
  S.part = S.part === id ? null : id;
  if (S.mode === 'figure') setMode('parts');
  view?.markPart(S.part);
  paintSide();
}

function printPane() {
  const doc = S.doc, size = doc.bed.size.map((v) => Math.round(v * 10) / 10);
  const key = doc.bed.id ? `p:${doc.bed.id}` : size.join('x');
  const mine = (S.printers?.printers || []).map((p) => [`p:${p.id}`, p.name]);
  const usual = (S.printers?.usual || []).map((p) => [p.size.join('x'), p.name]);
  const known = [...mine, ...usual].some(([k]) => k === key);
  const groups = [mine.length ? { group: tr('printers'), options: mine } : null, { group: tr('usual'), options: usual }].filter(Boolean);
  const setBed = (v) => {
    if (v === 'own') { S.ownBed = true; paintSide(); return; }
    S.ownBed = false;
    const p = (S.printers?.printers || []).find((q) => `p:${q.id}` === v);
    change(p ? { bed_mm: p.size, bed_name: p.name, bed_id: String(p.id) } : { bed_mm: v.split('x').map(Number) }).then(() => { view?.setBed(S.doc.bed.size); paintCuts(); });
  };
  const own = S.ownBed || !known;
  const out = [row(tr('printer'), pick('bed', own ? 'own' : key, [...groups, ['own', tr('custom')]], setBed))];
  if (own) out.push(row(tr('bedSize'), el('span', { class: 'cut-three' }, ...size.map((v, i) => number(`bed${i}`, v, (n) => { const b = [...size]; b[i] = n || b[i]; change({ bed_mm: b }).then(() => { view?.setBed(S.doc.bed.size); paintCuts(); }); }, { min: 20, max: 2000, 'aria-label': tr('bedSize') })))));
  out.push(row(tr('sizeAsk'), number('size', Math.round(Math.max(...doc.size_mm) * 10) / 10, (v) => (v ? resize({ size_mm: v }) : null), { min: 5, max: 5000, step: 1 })));
  out.push(row(tr('up'), pick('up', doc.up, [['z', tr('upZ')], ['y', tr('upY')]], (v) => resize({ up: v }))));
  out.push(row(tr('material'), pick('material', doc.material, ['PLA', 'PETG', 'ABS', 'ASA', 'TPU', 'resina'].map((m) => [m, m === 'resina' && lang === 'en' ? 'resin' : m]), (v) => change({ material: v }))));
  out.push(row(tr('clearance'), number('clearance', doc.clearance, (v) => change({ clearance: v ?? 0.15 }), { min: 0, max: 2, step: 0.05 })), el('p', { class: 'h-sub', style: 'margin:0 0 6px;padding-left:126px', text: tr('clearanceHint') }));
  out.push(row(tr('wall'), number('wall', doc.wall, (v) => change({ wall: v || 1.2 }), { min: 0.4, max: 6, step: 0.1 })));
  out.push(row(tr('marks'), el('input', { type: 'checkbox', class: 'h-int', checked: doc.marks, dataset: { key: 'marks' }, onchange: (e) => change({ marks: e.target.checked }) })));
  for (const n of doc.notes || []) out.push(el('p', { class: 'h-sub', style: 'margin:8px 0 0', text: n[lang] || n.es }));
  return [el('div', { class: 'cut-pad' }, ...out, el('div', { class: 'cut-foot' }, el('button', { class: 'h-btn h-btn-s h-btn-x', type: 'button', onclick: guard(removeFigure) }, tr('delete'))))];
}

const resize = guard(async (args) => {
  const got = await call('cut_size', { cut_id: S.id, wait: false, ...args });
  if (!got.job) return;
  view?.setParts(null); S.cutAt = 0; S.shown = '';
  await follow(got.job, tr('opening'));
  await load(S.id);
  refreshList().catch(fail);
});

async function removeFigure() {
  const doc = S.doc;
  if (!doc || !(await ask(tr('deleteAsk', { name: doc.name }), [el('span', { text: tr('deleteText') })], tr('delete'), () => true, true))) return;
  await call('cut_delete', { cut_id: doc.id });
  S.doc = null; S.id = ''; S.shown = ''; S.cutAt = 0;
  view?.setFigure(null); view?.setParts(null); view?.setCuts([], null);
  history.pushState(null, '', '#');
  toast(tr('deleted'));
  await refreshList(); sync();
}

// ------------------------------------------------------------------ out
const get = (url) => { const a = el('a', { href: url, download: '' }); document.body.append(a); a.click(); a.remove(); };
function exportMenu(button = $('export')) {
  const made = S.doc.made, base = `/api/cuts/${S.id}`;
  menu(button, [
    { text: tr('zip'), run: () => get(`${base}/all.zip?lang=${lang}`) }, ...made.beds.map((_, n) => ({ text: tr('perBed', { n: n + 1 }), run: () => get(`${base}/bed/${n + 1}.3mf`) })),
    { text: tr('sheet'), run: () => open(`${base}/sheet?lang=${lang}`, '_blank') }, '-',
    { text: tr('folder'), run: guard(async () => {
      const where = await ask(tr('folder'), [row(tr('folderAsk'), el('input', { class: 'h-campo', placeholder: tr('folderDefault'), spellcheck: 'false' }))], tr('save'), (f) => f.querySelector('input').value.trim());
      if (where === null) return;
      const got = await call('cut_export', { cut_id: S.id, folder: where, language: lang });
      toast(tr('saved', { folder: got.folder }));
    }) },
    { text: tr('queue'), run: guard(async () => { const got = await call('cut_print', { cut_id: S.id }); toast(got.sent === 1 ? tr('queued1') : tr('queued', { n: got.sent })); }) },
  ]);
}

// ------------------------------------------------------------------ the frame of the page
$('areas').setAttribute('aria-label', 'Phidias');
$('areas').append(el('button', { type: 'button', 'aria-pressed': 'false', onclick: () => { location.href = `/${location.search}`; } }, tr('sculpt')),
  el('button', { type: 'button', 'aria-pressed': 'false', onclick: () => { location.href = `/scan.html${location.search}`; } }, lang === 'en' ? 'Scans' : 'Escaneos'), el('button', { type: 'button', 'aria-pressed': 'true' }, tr('cut')));
for (const [id, name, label] of [['undo', 'undo', 'undo'], ['redo', 'redo', 'redo'], ['go-list', 'list', 'figures'], ['go-side', 'side', 'settings']]) { $(id).append(icon(name)); $(id).setAttribute('aria-label', tr(label)); $(id).title = tr(label); }
$('export').textContent = tr('export');
$('make').textContent = tr('make');
$('drop').textContent = tr('drop');
$('list').setAttribute('aria-label', tr('figures'));
for (const [k, text] of [['front', tr('front')], ['side', tr('side')], ['top', tr('top')], ['iso', tr('iso')], ['fit', tr('fit')]]) $('eyes').append(el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => (k === 'fit' ? view?.fit(true) : view?.from(k)) }, text));
$('undo').onclick = () => undo(); $('redo').onclick = () => undo(true); $('make').onclick = () => make(); $('export').onclick = () => exportMenu();
$('go-list').onclick = () => { $('app').dataset.ve = $('app').dataset.ve === 'lateral' ? '' : 'lateral'; };
$('go-side').onclick = () => { $('app').dataset.ve = $('app').dataset.ve === 'inspector' ? '' : 'inspector'; };
$('name').onclick = guard(async () => {
  const name = await ask(tr('rename'), [el('input', { class: 'h-campo', value: S.doc.name, maxlength: 120, 'aria-label': tr('rename') })], tr('save'), (f) => f.querySelector('input').value.trim());
  if (name && name !== S.doc.name) { await change({ name }); refreshList().catch(fail); }
});
$('file').onchange = () => { const f = $('file').files[0]; $('file').value = ''; sendFile(f); };

let over = 0;
const files = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', (e) => { if (files(e)) { over += 1; $('drop').hidden = false; } });
addEventListener('dragleave', (e) => { if (files(e) && --over <= 0) { over = 0; $('drop').hidden = true; } });
addEventListener('dragover', (e) => { if (files(e)) e.preventDefault(); });
addEventListener('drop', (e) => { if (!files(e)) return; e.preventDefault(); over = 0; $('drop').hidden = true; sendFile(e.dataTransfer.files[0]); });
addEventListener('pointermove', (e) => { const b = e.target.closest?.('.h-btn'); if (b) b.style.setProperty('--x', `${e.clientX - b.getBoundingClientRect().x}px`); }, { passive: true });

addEventListener('keydown', (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && !['range', 'checkbox'].includes(e.target.type);
  if (document.querySelector('.h-dialogo,.h-menu') || e.altKey) return;
  const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  if (mod && k === 'z' && !typing) { e.preventDefault(); undo(e.shiftKey); return; }
  if (mod && k === 'y' && !typing) { e.preventDefault(); undo(true); return; }
  if (mod || typing || !S.doc) return;
  if (S.tool === 'line' && S.points.length) {
    if (e.key === 'Enter') { e.preventDefault(); closeLine(); return; }
    if (e.key === 'Backspace') { e.preventDefault(); S.points.pop(); if (S.points.length) trace(); else { S.path = null; view.setLine(null); paintHint(); } return; }
  }
  if (e.key === 'Escape') { if (S.points.length || S.tool !== 'look') setTool('look'); else if (S.cut) choose(null); else if (S.part) showPart(S.part); return; }
  if (e.key === 'Delete' && S.cut) { const c = S.doc.cuts.find((q) => q.id === S.cut); if (c) removeCut(c); return; }
  if (k === 'a') setTool('ring'); else if (k === 'l') setTool('line'); else if (k === 'v') setTool('look');
  else if (k === '1') setMode('figure'); else if (k === '2') setMode('parts'); else if (k === '3') setMode('beds'); else if (k === 'f') view?.fit(true);
});

const wanted = () => /^#\/cut\/([A-Za-z0-9]{1,64})/.exec(location.hash)?.[1] || '';
const route = guard(async () => {
  const id = wanted();
  if (id && id !== S.id) { S.shown = ''; await load(id).catch((err) => { history.replaceState(null, '', '#'); S.id = ''; S.doc = null; throw err; }); }
});
addEventListener('hashchange', route);
addEventListener('popstate', route);

window.hoardGestures = Object.assign(window.hoardGestures || {}, {
  open: (thing) => { if (thing.kind !== 'cut') return false; location.hash = `#/cut/${thing.id}`; return true; },
  actions: () => (S.doc ? [
    { id: 'make', title: { es: 'Cortar la figura', en: 'Cut the figure' }, when: () => !$('make').disabled, run: () => make() },
    { id: 'ring', title: { es: 'Añadir un corte con el anillo', en: 'Add a cut with the ring' }, keys: 'A', run: () => setTool('ring') },
    { id: 'line', title: { es: 'Añadir un corte siguiendo una línea', en: 'Add a cut along a line' }, keys: 'L', run: () => setTool('line') },
    { id: 'suggest', title: { es: 'Buscar por dónde cortar', en: 'Find where to cut' }, run: () => suggest() },
    ...(S.doc.made ? [{ id: 'sheet', title: { es: 'Ver la hoja de montaje', en: 'See the assembly page' }, run: () => open(`/api/cuts/${S.id}/sheet?lang=${lang}`, '_blank') }] : []),
  ] : []),
});

async function start() {
  sync();
  await refreshList();
  const project = new URLSearchParams(location.search).get('project');
  if (project) { const got = await call('cut_open', { project_id: project, wait: false }); history.replaceState(null, '', location.pathname); await adopt(got); } else {
    const id = wanted() || S.list[0]?.id;
    if (id) { if (!wanted()) history.replaceState(null, '', `#/cut/${id}`); await load(id); } else sync();
  }
  call('cut_printers').then((p) => { S.printers = p; if (S.tab === 'print') paintSide(); }).catch(() => {});
  setInterval(() => { if (!document.hidden && !S.job) refreshList().catch(() => {}); }, 5000);
}
start().catch(fail);
window.phidiasCut = { S, view, words };          // to look at the page from a test
