// Scans: open one, see what every cleaning step does to it, fix its real size and take it on.
import { createView, read } from '/scan-view.js';

const lang = new URLSearchParams(location.search).get('lang') || (/^en\b/i.test(navigator.language) ? 'en' : 'es');
const L = (es, en) => (lang === 'en' ? en : es);
document.documentElement.lang = lang;
const $ = (id) => document.getElementById(id);
const locale = lang === 'en' ? 'en-GB' : 'es-ES';
const num = (v, d = 1) => new Intl.NumberFormat(locale, { maximumFractionDigits: d }).format(v);
const mm = (v) => `${num(v, v < 1 ? 2 : 1)} mm`;
const pct = (v) => `${num(v * 100, v < 0.1 ? 1 : 0)} %`;

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'text') n.textContent = v; else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (v === true) n.setAttribute(k, ''); else n.setAttribute(k, v);
  }
  n.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return n;
}
async function api(path, method = 'GET', body) {
  let res;
  try { res = await fetch(path, { method, headers: body && !(body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}, body: body instanceof FormData ? body : body && JSON.stringify(body) }); }
  catch { throw new Error(L('Phidias no contesta. Enciéndelo desde el Hub.', 'Phidias does not answer. Start it from the Hub.')); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(half(data.error) || `Error ${res.status}`);
  return data;
}
// Errors come as "español / English".
const half = (text) => { const p = String(text || '').split(' / '); return p.length === 2 ? L(p[0], p[1]) : text; };
function toast(text, action) {
  const n = el('div', { class: 'h-toast h-suelto', role: 'status' }, el('span', { text }), action && el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', text: action[0], onclick: () => { n.remove(); action[1](); } }));
  $('toasts').append(n);
  setTimeout(() => n.remove(), action ? 8000 : 5000);
}
const guard = (fn) => async (...a) => { try { return await fn(...a); } catch (err) { toast(err.message); } };

const view = createView($('view'), $('marks'));
const S = { schema: null, list: [], scan: null, step: null, mode: 'piece', colour: false, shown: '', share: 0.5, aim: null, points: [], buffers: new Map() };
const STAGE = { waiting: L('En espera', 'Waiting'), read: L('Leyendo', 'Reading'), surface: L('Uniendo los puntos', 'Joining the points'), save: L('Guardando', 'Saving') };
const WAY = { file: L('la del archivo', 'from the file'), measure: L('medida', 'measured'), coin: L('con una moneda', 'with a coin'), typed: L('escrita', 'typed') };

// ------------------------------------------------------------------------------------------------ what a step did
const did = {
  table: (r) => (!r.found ? L('No hay mesa', 'No table') : L(`${pct(r.removed_share || 0)} fuera`, `${pct(r.removed_share || 0)} gone`)),
  loose: (r) => (r.removed ? L(`${num(r.removed)} trozos fuera`, `${num(r.removed)} pieces gone`) : L('Nada suelto', 'Nothing loose')),
  smooth: (r) => `±${mm(r.moved_mean_mm || 0)}`,
  symmetry: (r) => (r.found ? pct(r.share) : L('No es simétrico', 'Not symmetrical')),
  holes: (r) => (r.closed ? L(`${num(r.closed)} cerrados`, `${num(r.closed)} closed`) : L('Ninguno', 'None')),
  base: (r) => (r.flat ? `${num(r.area_mm2 / 100)} cm²` : L('Sin apoyo', 'No footing')),
  solid: (r) => (r.closed ? L('Cerrado', 'Closed') : L(`${num(r.open_edges)} bordes abiertos`, `${num(r.open_edges)} open edges`)),
  lighten: (r) => num(r.triangles),
};
const more = {
  smooth: (r) => L(`Lo que más se ha movido, ${mm(r.moved_max_mm)}`, `The furthest move, ${mm(r.moved_max_mm)}`),
  symmetry: (r) => (r.found && S.scan.reports.find((x) => x.key === 'holes')?.mirrored ? L('Lo que faltaba sale de la otra mitad', 'What was missing comes from the other half') : ''),
  holes: (r) => [r.added_share ? L(`${pct(r.added_share)} de la superficie es nueva`, `${pct(r.added_share)} of the surface is new`) : '', r.left_open ? L(`${r.left_open} sin cerrar`, `${r.left_open} left open`) : ''].filter(Boolean).join('. '),
  solid: (r) => (r.remade ? L('Se ha rehecho la superficie entera', 'The whole surface was remade') : ''),
  lighten: (r) => L(`Antes, ${num(r.triangles_before)} triángulos`, `Before, ${num(r.triangles_before)} triangles`),
};

// --------------------------------------------------------------------------------------------------------- the list
const label = (two) => (two ? two[lang] : '');
const stage = (key) => STAGE[key] || label(S.schema.steps.find((x) => x.key === key)?.label) || key;
async function refresh() {
  S.list = (await api('/api/scans')).scans;
  $('list').replaceChildren(...S.list.map((s) => el('button', { class: 'h-fila', type: 'button', 'aria-selected': String(s.id === S.scan?.id), 'data-id': s.id, 'data-hoard-thing': s.uri, 'data-hoard-type': 'mesh', 'data-hoard-title': s.name, onclick: () => go(s.id) },
    s.result ? el('img', { src: `/api/scans/${s.id}/piece.png?r=${s.result.revision}`, alt: '', loading: 'lazy' }) : el('span', { class: 'hueco' }),
    el('span', { class: 'h-crece' }, s.name, el('small', { text: s.working ? stage(s.working.stage) : s.state === 'failed' ? L('No se pudo leer', 'Could not be read') : s.result ? s.result.size_mm.map((v) => num(v, 0)).join(' × ') + ' mm' : '' })))));
}
function go(id) { location.hash = `#/scan/${id}`; }
addEventListener('hashchange', () => route());
async function route() {
  const id = /^#\/scan\/(\w+)/.exec(location.hash)?.[1];
  if (!id) { const first = S.list[0]; if (first) { history.replaceState(null, '', `#/scan/${first.id}`); return route(); } return paint(); }
  if (S.scan?.id !== id) { S.step = null; S.mode = 'piece'; S.shown = ''; S.buffers.clear(); aim(null); }
  try { S.scan = await api(`/api/scans/${id}`); } catch (err) { S.scan = null; toast(err.message); history.replaceState(null, '', location.pathname + location.search); }
  $('app').dataset.ve = '';
  paint(); follow();
}
let timer = null;
function follow() {
  clearTimeout(timer);
  if (!S.scan?.working) return;
  timer = setTimeout(guard(async () => {
    const was = S.scan;
    const now = await api(`/api/scans/${was.id}`).catch((err) => { follow(); throw err; });
    if (S.scan?.id !== was.id) return;
    S.scan = now;
    if (!now.working) { S.buffers.clear(); await refresh(); paint(); } else progress();
    follow();
  }), 500);
}

// ------------------------------------------------------------------------------------------------------- painting
function progress() {
  const w = S.scan?.working;
  $('work').hidden = !w;
  if (w) { $('work-text').textContent = stage(w.stage); $('work-bar').style.setProperty('--v', w.share); }
}
function paint() {
  const s = S.scan, ready = Boolean(s?.result);
  $('app').toggleAttribute('data-solo', !s);
  $('inspector').hidden = !s; $('to-steps').hidden = !s; $('tools').hidden = !ready; $('angles').hidden = !ready; $('status').hidden = !ready;
  for (const row of $('list').children) row.setAttribute('aria-selected', String(row.dataset.id === s?.id));
  progress();
  $('empty').hidden = Boolean(s);
  $('trouble').hidden = !(s && s.state === 'failed');
  if (s?.state === 'failed') $('trouble').replaceChildren(el('b', { text: half(s.error) }), el('button', { class: 'h-btn', type: 'button', text: L('Reintentar', 'Try again'), onclick: guard(async () => { S.scan = await api(`/api/scans/${s.id}/retry`, 'POST'); paint(); follow(); }) }));
  if (!s) { view.clear(); $('legend').hidden = true; curtain(false); return; }
  $('title').textContent = s.name;
  document.title = `${s.name}, Phidias`;
  steps(); facts(); modes();
  if (ready) { status(); show(); }
}
function modes() {
  const options = S.step ? [['before', L('Antes', 'Before')], ['curtain', L('Cortina', 'Curtain')], ['after', L('Después', 'After')], ['change', L('Qué cambia', 'What changes')]] : [['piece', L('Pieza', 'Piece')], ['whole', L('Junto al escaneo', 'Against the scan')]];
  if (!options.some(([k]) => k === S.mode)) S.mode = S.step ? 'curtain' : 'piece';
  $('modes').setAttribute('aria-label', L('Qué se ve', 'What is shown'));
  $('modes').replaceChildren(...options.map(([k, text]) => el('button', { type: 'button', 'aria-pressed': String(S.mode === k), text, onclick: () => { S.mode = k; modes(); show(); } })));
  $('paint').hidden = !S.scan.read?.colours;
}
async function buffer(kind, step) {
  const key = `${kind}/${step}`;
  if (!S.buffers.has(key)) {
    const request = fetch(`/api/scans/${S.scan.id}/${kind}/${step}.bin?r=${S.scan.result.revision}`).then(async (r) => {
      if (!r.ok) throw new Error(half((await r.json().catch(() => ({}))).error) || L('No se puede dibujar', 'It cannot be drawn'));
      return read(await r.arrayBuffer());
    });
    S.buffers.set(key, request);
    request.catch(() => S.buffers.delete(key));
  }
  return S.buffers.get(key);
}
let turn = 0;
const show = guard(async () => {
  const s = S.scan, mine = ++turn, at = S.step, mode = S.mode;
  const mark = [s.id, s.result.revision, at, mode, S.colour].join();
  if (S.shown === mark) return;
  const look = S.colour ? 'colour' : '', keep = S.shown.startsWith(s.id);
  let data, before = null, kind = look, limit = 0.3;
  if (!at) { data = await buffer('mesh', look && mode === 'piece' ? 'colour' : 'piece'); if (mode === 'whole') before = await buffer('before', 'piece'); }
  else if (mode === 'before') data = await buffer('before', at);
  else if (mode === 'change') { data = await buffer('change', at); kind = 'change'; limit = reach(data.moved); }
  else { data = await buffer('mesh', at); if (mode === 'curtain') before = await buffer('before', at); }
  if (mine !== turn) return;
  view.show(data, { before, mode: kind, limit, keep });
  S.shown = mark;
  curtain(Boolean(before), at ? L('Antes', 'Before') : L('Escaneo', 'Scan'), at ? L('Después', 'After') : L('Pieza', 'Piece'));
  legend(mode === 'change' ? limit : 0);
});
// The range of the colours: what nearly all points moved, so that one spike does not wash out the rest.
function reach(moved) {
  const some = [], jump = Math.max(1, Math.floor(moved.length / 4000));
  for (let i = 0; i < moved.length; i += jump) some.push(Math.abs(moved[i]));
  some.sort((a, b) => a - b);
  return Math.max((some[Math.floor(some.length * 0.9)] || 0) * 1.5, 0.02);
}
function legend(limit) {
  $('legend').hidden = !limit;
  if (limit) $('legend').replaceChildren(...[['--pone', L(`Sale ${mm(limit)}`, `Out ${mm(limit)}`)], ['--quita', L(`Entra ${mm(limit)}`, `In ${mm(limit)}`)], ['--nuevo', L('Nuevo', 'New')]].flatMap(([c, text]) => [el('i', { style: `background:var(${c})` }), el('span', { text })]));
}
function curtain(on, a = '', b = '') {
  $('curtain').hidden = $('side-before').hidden = $('side-after').hidden = !on;
  $('side-before').textContent = a; $('side-after').textContent = b;
  $('curtain').setAttribute('aria-label', L('Mover la cortina', 'Move the curtain'));
  slide(S.share, on);
}
function slide(share, on = true) {
  S.share = Math.min(0.98, Math.max(0.02, share));
  $('curtain').style.left = `${S.share * 100}%`;
  $('curtain').setAttribute('aria-valuenow', Math.round(S.share * 100));
  view.curtain(on ? S.share : null);
}
$('curtain').addEventListener('pointerdown', (e) => { $('curtain').setPointerCapture(e.pointerId); e.preventDefault(); $('curtain').focus({ preventScroll: true }); });
$('curtain').addEventListener('pointermove', (e) => { if ($('curtain').hasPointerCapture(e.pointerId)) { const r = $('view').getBoundingClientRect(); slide((e.clientX - r.left) / r.width); } });
$('curtain').addEventListener('keydown', (e) => { const d = { ArrowLeft: -0.03, ArrowRight: 0.03 }[e.key]; if (d) { e.preventDefault(); slide(S.share + d); } });

function status() {
  const r = S.scan.result;
  const bits = [r.size_mm.map((v) => num(v)).join(' × ') + ' mm', `${num(r.volume_cm3)} cm³`, r.closed ? L('Cerrado', 'Closed') : L(`${num(r.open_edges)} bordes abiertos`, `${num(r.open_edges)} open edges`), L(`${num(r.triangles)} triángulos`, `${num(r.triangles)} triangles`)];
  $('status').replaceChildren(...bits.map((text) => el('span', { text })));
}
function facts() {
  const s = S.scan, k = s.scale, drift = s.reports?.at(-1)?.drift;
  const row = (a, b) => el('div', { class: 'h-dato' }, el('span', { text: a }), b instanceof Node ? b : el('span', { text: b }));
  const pick = (name, all, now, key) => el('select', { class: 'h-sel', 'aria-label': name, onchange: guard(async (e) => change({ [key]: e.target.value })) }, ...all.map((u) => el('option', { value: u, text: u, selected: now === u })));
  const unit = L('Unidad del archivo', 'File unit'), up = L('Arriba', 'Up');
  $('facts').replaceChildren(...[row(L('Escala', 'Scale'), `× ${num(k.factor, 4)}, ${WAY[k.how]}${k.real_mm ? ` (${mm(k.real_mm)})` : ''}`),
    s.read && row(unit, pick(unit, S.schema.units, s.unit || s.read.unit, 'unit')), s.read && row(up, pick(up, S.schema.ups, s.up || s.read.up, 'up')),
    s.read?.cloud && row(L('Puntos', 'Points'), num(s.read.points_read)),
    drift && row(L('Hasta el escaneo', 'To the scan'), L(`${mm(drift.mean)} de media`, `${mm(drift.mean)} on average`)), row(L('Archivo', 'File'), s.came_as)].filter(Boolean));
}

// ------------------------------------------------------------------------------------------------------- the steps
let wait = null;
async function change(what) { S.scan = await api(`/api/scans/${S.scan.id}`, 'PATCH', what); paint(); follow(); }
function tune(step, values, now = false) {
  Object.assign(S.scan.steps[step], values);
  clearTimeout(wait);
  wait = setTimeout(guard(() => change({ steps: { [step]: values } })), now ? 0 : 350);
}
function openStep(key) {
  S.step = S.step === key ? null : key;
  if (S.step && !S.scan.steps[S.step].on) { steps(); return; }
  S.mode = S.step ? (S.mode === 'change' ? 'change' : 'curtain') : 'piece';
  aim(null); steps(); modes(); if (S.scan.result) show();
}
function steps() {
  const s = S.scan, focus = document.activeElement?.id;
  $('steps').replaceChildren(...S.schema.steps.map((step) => {
    const set = s.steps[step.key], r = s.reports?.find((x) => x.key === step.key), open = S.step === step.key;
    const head = el('button', { type: 'button', id: `step-${step.key}`, 'aria-expanded': String(open), onclick: () => openStep(step.key) }, label(step.label), el('small', { text: set.on && r && !s.working ? did[step.key](r) : '' }));
    const box = el('div', { class: 'paso', 'data-off': !set.on }, el('div', { class: 'cab' }, el('input', { type: 'checkbox', class: 'h-cas', id: `on-${step.key}`, checked: set.on, 'aria-label': label(step.label),
      onchange: (e) => { if (!e.target.checked && open) { S.step = null; S.mode = 'piece'; } tune(step.key, { on: e.target.checked }, true); } }), head));
    if (open) box.append(el('div', { class: 'ajustes' }, r && more[step.key]?.(r) ? el('div', { class: 'cuenta', text: more[step.key](r) }) : null,
      r?.drift ? el('div', { class: 'cuenta', text: L(`A ${mm(r.drift.mean)} de lo escaneado`, `${mm(r.drift.mean)} from what was scanned`) }) : null, ...step.controls.map((c) => control(step, c, set))));
    return box;
  }));
  if (focus) $(focus)?.focus({ preventScroll: true });
}
function control(step, c, set) {
  const id = `${step.key}-${c.key}`, value = set[c.key];
  const point = (what) => () => { const on = S.aim !== what; S.mode = 'before'; modes(); show(); aim(on ? what : null); steps(); };
  if (c.kind === 'plane') return el('div', { class: 'h-dato' }, el('span', { text: value ? L('Mesa marcada', 'Table marked') : L('¿No es esa?', 'Not that one?') }), el('span', {},
    value ? el('button', { class: 'h-btn h-btn-s', type: 'button', text: L('Buscarla sola', 'Find it alone'), onclick: () => tune(step.key, { plane: null }, true) })
      : el('button', { class: 'h-btn h-btn-s', type: 'button', 'aria-pressed': String(S.aim === 'plane'), text: L('Marcar 3 puntos', 'Mark 3 points'), onclick: point('plane') })));
  if (c.kind === 'picks') return el('div', { class: 'h-dato' }, el('span', { text: value?.length ? L(`${value.length} a mano`, `${value.length} by hand`) : L('Elegir a mano', 'Choose by hand') }), el('span', {},
    el('button', { class: 'h-btn h-btn-s', type: 'button', 'aria-pressed': String(S.aim === 'picks'), text: L('Pulsar trozos', 'Click pieces'), onclick: point('picks') }),
    value?.length ? el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', text: L('Olvidar', 'Forget'), onclick: () => tune(step.key, { picks: null }, true) }) : null));
  if (c.kind === 'bool') return el('label', { class: 'h-dato' }, el('span', { text: label(c.label) }), el('span', {}, el('input', { type: 'checkbox', class: 'h-int', id, checked: Boolean(value), onchange: (e) => tune(step.key, { [c.key]: e.target.checked }, true) })));
  if (c.kind === 'share') {
    const out = el('output', { text: pct(value) });
    return el('label', { class: 'h-dato' }, el('span', { text: label(c.label) }), el('span', { class: 'desliza' }, el('input', { type: 'range', class: 'h-des', id, min: c.low, max: c.high, step: 0.01, value, oninput: (e) => { out.textContent = pct(+e.target.value); }, onchange: (e) => tune(step.key, { [c.key]: +e.target.value }) }), out));
  }
  return el('label', { class: 'h-dato' }, el('span', { text: label(c.label) }), el('span', { class: 'mm' }, el('input', { type: 'number', class: 'h-campo', id, min: c.low, max: c.high, step: 'any', value: value === null || (c.kind === 'count' && !value && c.empty.es) ? '' : +(+value).toFixed(3), placeholder: label(c.empty), onchange: (e) => tune(step.key, { [c.key]: e.target.value === '' ? null : +e.target.value }) }), c.kind === 'mm' ? el('span', { text: 'mm' }) : null));
}

// -------------------------------------------------------------------------------------------- pointing at the piece
function aim(what) {
  S.aim = what; S.points = [];
  view.points([]);
  $('view').toggleAttribute('data-apunta', Boolean(what));
  $('measure').setAttribute('aria-pressed', String(what === 'ruler'));
  $('ruler').hidden = what !== 'ruler';
  if (what === 'ruler') rulerForm();
}
let down = null;
view.canvas.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
view.canvas.addEventListener('pointerup', guard(async (e) => {
  if (!S.aim || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
  const p = view.pick(e);
  if (!p) return;
  if (S.aim === 'ruler') {
    S.points = S.points.length === 2 ? [p] : [...S.points, p];
    view.points(S.points); rulerForm();
  } else if (S.aim === 'plane') {
    S.points.push(p); view.points(S.points);
    if (S.points.length === 3) { const plane = S.points; aim(null); S.mode = 'curtain'; tune('table', { plane }, true); }
  } else if (S.aim === 'picks') {
    const kept = near((await buffer('mesh', 'loose')).position, p), old = S.scan.steps.loose.picks || [];
    toast(kept ? L('Trozo fuera', 'Piece gone') : L('Trozo conservado', 'Piece kept'), [L('Deshacer', 'Undo'), () => tune('loose', { picks: old.length ? old : null }, true)]);
    tune('loose', { picks: [...old, { at: p, keep: !kept }] }, true);
  }
}));
function near(position, p) {
  const reach = Math.max(...view.size) * 0.004;
  for (let i = 0; i < position.length; i += 3) if (Math.abs(position[i] - p[0]) < reach && Math.abs(position[i + 1] - p[1]) < reach && Math.abs(position[i + 2] - p[2]) < reach) return true;
  return false;
}
function rulerForm() {
  const two = S.points.length === 2, now = two ? Math.hypot(...S.points[0].map((v, i) => v - S.points[1][i])) : 0;
  const real = el('input', { class: 'h-campo', type: 'number', min: 0.1, step: 'any', id: 'real', disabled: !two });
  const coin = el('select', { class: 'h-sel', id: 'coin', disabled: !two, onchange: () => { real.value = S.schema.coins[coin.value] ?? ''; } }, el('option', { value: '', text: L('Otra medida', 'Another measure') }), ...Object.keys(S.schema.coins).map((name) => el('option', { value: name, text: L(`Moneda de ${name}`, `${name} coin`) })));
  $('ruler').replaceChildren(el('b', { text: two ? L(`Ahora mide ${mm(now)}`, `It measures ${mm(now)} now`) : S.points.length ? L('Pulsa el otro extremo', 'Click the other end') : L('Pulsa dos puntos de la pieza', 'Click two points of the piece') }),
    el('label', { class: 'h-dato' }, el('span', { text: L('Con qué', 'Against') }), coin), el('label', { class: 'h-dato' }, el('span', { text: L('Mide de verdad', 'Really is') }), el('span', { class: 'mm' }, real, el('span', { text: 'mm' }))),
    el('div', { class: 'h-pie' }, el('button', { class: 'h-btn h-btn-0', type: 'button', text: L('Cancelar', 'Cancel'), onclick: () => aim(null) }), el('button', { class: 'h-btn h-btn-1', type: 'submit', disabled: !two, text: L('Fijar escala', 'Set scale') })));
  if (two) real.focus();
}
$('ruler').addEventListener('submit', guard(async (e) => {
  e.preventDefault();
  const was = S.scan.scale.factor, coin = $('coin').value;
  if (!coin && !+$('real').value) { $('real').setAttribute('aria-invalid', 'true'); $('real').focus(); return; }
  S.scan = await api(`/api/scans/${S.scan.id}/measure`, 'POST', { points: S.points, ...(coin ? { coin } : { real_mm: +$('real').value }) });
  aim(null); paint(); follow();
  toast(L('Escala fijada', 'Scale set'), [L('Deshacer', 'Undo'), guard(async () => { S.scan = await api(`/api/scans/${S.scan.id}/measure`, 'POST', { factor: was }); paint(); follow(); })]);
}));

// ------------------------------------------------------------------------------------------------------- taking it on
function menu(anchor, rows) {
  document.querySelector('.h-menu.propio')?.remove();
  const box = el('div', { class: 'h-menu h-suelto propio', role: 'menu' }, ...rows.map((r) => (r ? el('button', { class: 'h-fila', type: 'button', role: 'menuitem', onclick: () => { close(); r[1](); } }, el('span', { class: 'h-crece', text: r[0] }), r[2] ? el('small', { text: r[2] }) : null) : el('hr'))));
  const close = () => { box.remove(); removeEventListener('pointerdown', out, true); removeEventListener('keydown', key, true); };
  const out = (e) => { if (!box.contains(e.target)) close(); };
  const key = (e) => { const all = [...box.querySelectorAll('button')], i = all.indexOf(document.activeElement); if (e.key === 'Escape') { close(); anchor.focus(); } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); all[(i + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length].focus(); } };
  document.body.append(box);
  const r = anchor.getBoundingClientRect();
  box.style.top = `${Math.min(r.bottom + 4, innerHeight - box.offsetHeight - 8)}px`; box.style.left = `${Math.max(8, Math.min(r.right - box.offsetWidth, innerWidth - box.offsetWidth - 8))}px`;
  box.querySelector('button').focus();
  setTimeout(() => { addEventListener('pointerdown', out, true); addEventListener('keydown', key, true); });
}
const slicer = L('Para el laminador', 'For the slicer'), tinted = L('Con colores', 'With colours');
$('download').onclick = () => menu($('download'), S.schema.formats.map((f) => [f.toUpperCase(), () => { const a = el('a', { href: `/api/scans/${S.scan.id}/download/${f}`, download: '' }); document.body.append(a); a.click(); a.remove(); }, f === '3mf' || f === 'stl' ? slicer : S.scan.read?.colours ? tinted : '']));
$('sculpt').onclick = guard(async () => { const p = await api(`/api/scans/${S.scan.id}/sculpt`, 'POST'); location.href = `/#/project/${p.id}`; });
$('more').onclick = () => menu($('more'), [[L('Cambiar el nombre', 'Rename'), rename], [L('Volver a los pasos del principio', 'Reset the steps'), guard(async () => {
  const was = structuredClone(S.scan.steps), id = S.scan.id;
  await change({ steps: Object.fromEntries(S.schema.steps.map((s) => [s.key, { on: s.on, ...Object.fromEntries(s.controls.map((c) => [c.key, c.default])) }])) });
  toast(L('Pasos como al principio', 'Steps as at first'), [L('Deshacer', 'Undo'), guard(async () => { if (S.scan.id === id) await change({ steps: was }); })]);
})], null, [L('Eliminar', 'Delete'), remove]]);
function dialog(title, body, ok, act, danger) {
  const box = el('form', { class: 'h-dialogo h-suelto', role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, el('h2', { text: title }), body, el('div', { class: 'h-pie' }, el('button', { class: 'h-btn', type: 'button', text: L('Cancelar', 'Cancel'), onclick: () => done() }), el('button', { class: `h-btn ${danger ? 'h-btn-x h-lleno' : 'h-btn-1'}`, text: ok })));
  const veil = el('div', { class: 'h-velo', onclick: () => done() });
  const back = document.activeElement, done = () => { veil.remove(); box.remove(); back?.focus?.(); };
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape') done(); });
  box.addEventListener('submit', (e) => { e.preventDefault(); done(); act(); });
  document.body.append(veil, box);
  (box.querySelector('input') || box.querySelector('.h-pie button')).focus();
}
function rename() {
  const field = el('input', { class: 'h-campo', value: S.scan.name, maxlength: 120, 'aria-label': L('Nombre', 'Name') });
  dialog(L('Cambiar el nombre', 'Rename'), field, L('Guardar', 'Save'), guard(async () => { if (field.value.trim()) { await change({ name: field.value }); await refresh(); paint(); } }));
  field.select();
}
function remove() {
  const s = S.scan;
  dialog(L(`¿Eliminar «${s.name}»?`, `Delete “${s.name}”?`), el('p', { text: L('Se borra el escaneo con sus pasos. El archivo de origen se queda donde está.', 'The scan goes with its steps. The original file stays where it is.') }), L('Eliminar', 'Delete'), guard(async () => {
    await api(`/api/scans/${s.id}`, 'DELETE'); S.scan = null; history.replaceState(null, '', location.pathname + location.search); await refresh(); route();
  }), true);
}

// ------------------------------------------------------------------------------------------------------------ files
const send = guard(async (files) => {
  if (!files.length) return;
  const form = new FormData();
  for (const f of files) form.append('files', f, f.name);
  $('work').hidden = false; $('work-text').textContent = L('Copiando', 'Copying');
  try { const s = await api('/api/scans', 'POST', form); await refresh(); go(s.id); } finally { progress(); }
});
$('open').onclick = () => $('file').click();
$('file').onchange = () => { send([...$('file').files]); $('file').value = ''; };
for (const type of ['dragenter', 'dragover']) $('view').addEventListener(type, (e) => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); $('view').classList.add('encima'); } });
for (const type of ['dragleave', 'drop']) $('view').addEventListener(type, () => $('view').classList.remove('encima'));
$('view').addEventListener('drop', (e) => { if (e.dataTransfer.files.length) { e.preventDefault(); send([...e.dataTransfer.files]); } });

// ------------------------------------------------------------------------------------------------------------ start
$('paint').onclick = () => { S.colour = !S.colour; $('paint').setAttribute('aria-pressed', String(S.colour)); if (S.mode === 'change') { S.mode = 'after'; modes(); } show(); };
$('measure').onclick = () => { if (S.aim === 'ruler') return aim(null); S.step = null; S.mode = 'piece'; steps(); modes(); show(); aim('ruler'); };
$('back').onclick = () => { $('app').dataset.ve = $('app').dataset.ve ? '' : 'lateral'; };
$('to-steps').onclick = () => { $('app').dataset.ve = $('app').dataset.ve === 'inspector' ? '' : 'inspector'; };
addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.aim) aim(null); });
for (const [node, es, en] of [['open', 'Abrir escaneo', 'Open a scan'], ['paint', 'Color', 'Colour'], ['measure', 'Medir', 'Measure'], ['download', 'Descargar', 'Download'], ['sculpt', 'Esculpir', 'Sculpt'], ['back', 'Escaneos', 'Scans'], ['to-steps', 'Pasos', 'Steps'], ['go-studio', 'Esculpir', 'Sculpt'], ['go-cut', 'Cortar', 'Cut'], ['here', 'Escaneos', 'Scans']]) $(node).textContent = L(es, en);
$('go-studio').onclick = () => { location.href = `/${location.search}`; };
$('go-cut').onclick = () => { location.href = `/cut.html${location.search}`; };
$('angles').setAttribute('aria-label', L('Desde dónde', 'From where'));
$('angles').append(...[['iso', L('Tres cuartos', 'Three quarters')], ['front', L('Frente', 'Front')], ['side', L('Lado', 'Side')], ['top', L('Arriba', 'Top')]].map(([k, text]) => el('button', { type: 'button', text, onclick: () => view.look(k) })));
$('empty').append(el('b', { text: L('Suelta aquí un escaneo', 'Drop a scan here') }), el('span', { text: 'PLY, OBJ, GLB, STL, XYZ' }));
(async () => {
  try { S.schema = await api('/api/scans/schema'); $('file').accept = [...S.schema.reads, '.mtl', '.png', '.jpg', '.jpeg', '.bin'].join(); await refresh(); await route(); } catch (err) { toast(err.message); }
})();
