// What is sculpted on the part: its zones, the trial that shows it in millimetres and grams, and the changes an agent proposes.
import { $, el, api, toast, fail, nf } from '/ui.js';
import { lang, t } from '/i18n.js';

const PATTERNS = [['rock', 'Roca'], ['cracks', 'Grietas'], ['cobble', 'Adoquines'], ['bricks', 'Ladrillo'], ['planks', 'Tablas'], ['tiles', 'Tejas'], ['bark', 'Corteza'],
  ['ripples', 'Ondas'], ['flutes', 'Estrías de columna'], ['carved_wood', 'Madera tallada'], ['scales', 'Escamas'], ['moss', 'Musgo']];
const PICKS = [['surface', 'Superficie'], ['plane', 'Plano'], ['facing', 'Mismo lado'], ['body', 'Cuerpo']];
const signed = (v, digits = 1) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toLocaleString(lang, { maximumFractionDigits: digits })}`;
const n1 = (v, digits = 1) => v.toLocaleString(lang, { maximumFractionDigits: digits });

export function createRelief({ view, call, project, showing, redraw, reload }) {
  let open = '', picking = null, seen = null, turn = 0, trial = null, store = null, leave = () => {}, forced = '', mode = 'change', timer = 0, framed = '';

  // ------------------------------------------------------------------ the trial
  async function refresh({ keep = true } = {}) {
    const p = project(), mine = ++turn;
    if (!p || !showing()) return;
    $('loading').hidden = false; $('loading').textContent = t('Probando el relieve');
    try {
      const only = trial ? undefined : forced ? [forced] : undefined;
      const now = mode === 'before' && comparing();
      const answer = await api(`/api/projects/${p.id}/relief`, { method: 'POST', body: { zone: trial || undefined, only: now ? [] : only } });
      if (mine !== turn) return;
      const res = await fetch(answer.mesh);
      if (!res.ok) throw new Error(t('No se pudo ver el relieve.'));
      const buffer = await res.arrayBuffer();
      if (mine !== turn || project()?.id !== p.id) return;
      if (!now) seen = answer;
      view.show(buffer, { keep: keep && framed === p.id, delta: true, tint: mode === 'change' && $('btn-tint').getAttribute('aria-pressed') === 'true' });
      framed = p.id;
      view.setEdges(null);
      $('legend').hidden = !(answer.out_mm || answer.in_mm) || mode !== 'change';
      $('btn-tint').hidden = comparing();
      $('view-info').textContent = answer.out_mm || answer.in_mm ? [answer.out_mm && t('Sale hasta ${n} mm', { n: n1(answer.out_mm, 2) }), answer.in_mm && t('Se talla hasta ${n} mm', { n: n1(answer.in_mm, 2) })].filter(Boolean).join('. ') : t('Sin relieve');
      $('mesh-notice').hidden = true;
      balance(); bar();
    } catch (error) {
      if (mine !== turn) return;
      $('mesh-message').textContent = error.message; $('mesh-notice').hidden = false;
    } finally { if (mine === turn) $('loading').hidden = true; }
  }
  const comparing = () => pending().length > 0;

  function balance() {
    const box = $('balance');
    $('balance-card').hidden = !seen;
    if (!seen) return;
    const a = seen.before, b = seen.after, rows = ['Ancho', 'Fondo', 'Alto'].map((name, i) => [name, a.bbox_mm[i], b.bbox_mm[i], 'mm']);
    rows.push(['Volumen', a.volume_mm3 / 1000, b.volume_mm3 / 1000, 'cm³'], ['Peso', a.weight.grams, b.weight.grams, 'g']);
    box.replaceChildren(el('div', { class: 'balance' }, el('span'), el('span', { text: t(seen.comparing ? 'Ahora' : 'Liso') }), el('span', { text: t(seen.comparing ? 'Después' : 'Con relieve') }), el('span'),
      rows.flatMap(([name, x, y, unit]) => { const d = Math.round((y - x) * 100) / 100; return [el('span', { text: t(name) }), el('span', { text: n1(x) }), el('span', { text: `${n1(y)} ${unit}` }), d ? el('b', { text: signed(d, 2) }) : el('span')]; })));
  }

  // ------------------------------------------------------------------ what waits
  const changes = () => store?.changes || [];
  const pending = () => changes().filter((c) => c.status === 'pending' && c.op !== 'call');
  async function follow() {
    leave(); store = null; framed = ''; forced = ''; mode = 'change'; trial = null; open = ''; seen = null; stopPicking();
    const p = project();
    if (!p) { drawChanges(); bar(); return; }
    const uri = `hoard://phidias/project/${p.id}`;
    try {
      const module = await import('/api/family/proposals.js');
      if (project()?.id !== p.id) return;
      store = module.store(uri);
      let known = '';
      leave = store.subscribe(() => {
        drawChanges(); bar();
        const key = pending().map((c) => c.id).join();
        const chosen = pending().some((c) => c.id === store.current) ? store.current : '';
        if (key !== known || chosen !== forced) { const first = key && !known; known = key; forced = chosen; if (first && !showing()) redraw('relief'); else refresh(); }
      });
    } catch { /* the part is sculpted the same without them */ }
  }
  document.addEventListener('hoard-proposal-applied', (event) => { if (event.detail?.uri === `hoard://phidias/project/${project()?.id}`) reload(); });

  const plain = (v) => v == null || v === '' ? t('nada') : typeof v === 'boolean' ? t(v ? 'sí' : 'no') : typeof v === 'object' ? '' : typeof v === 'number' ? n1(v, 2) : String(v);
  function oneChange(c) {
    const waits = c.status === 'pending', current = store.current === c.id;
    const state = { kept: 'Conservado', discarded: 'Descartado', stale: 'Ya no encaja' }[c.status];
    const button = (name, run, quiet) => el('button', { type: 'button', class: `h-btn h-btn-s${quiet ? ' h-btn-0' : ''}`, disabled: store.busy, onclick: run }, t(name));
    return el('li', { class: 'cambio', 'aria-current': current ? 'true' : null, dataset: { change: c.id } },
      el('div', { class: 'row' }, el('button', { type: 'button', class: 'ver h-crece', onclick: () => store.select(c.id) }, c.label || c.path), state && el('span', { class: 'h-ins', text: t(state) })),
      c.op === 'set' && plain(c.after) ? el('p', {}, el('span', { class: 'antes', text: plain(c.before) }), plain(c.after)) : c.after?.detail ? el('p', { text: describe(c.after.detail) }) : null,
      c.reason && el('p', { text: c.reason }),
      el('div', { class: 'row' }, waits && button('Conservar', () => store.decide({ keep: [c.id] })),
        waits || c.status === 'stale' ? button('Descartar', () => store.decide({ discard: [c.id] }), true) : button('Deshacer', () => store.undo(c.id), true)));
  }
  function drawChanges() {
    const box = $('changes'), all = changes(), waiting = all.filter((c) => ['pending', 'stale'].includes(c.status)), settled = all.filter((c) => ['kept', 'discarded'].includes(c.status));
    box.hidden = !all.length;
    box.replaceChildren(...(waiting.length ? [el('section', { class: 'card' }, el('h2', { text: t('Cambios propuestos') }), el('ul', {}, waiting.map(oneChange)))] : []),
      ...(settled.length ? [el('details', { class: 'card' }, el('summary', { text: `${t('Decididos')} (${settled.length})` }), el('ul', {}, settled.map(oneChange)))] : []));
  }
  function bar() {
    const box = $('notice'), waiting = changes().filter((c) => c.status === 'pending');
    box.hidden = !waiting.length;
    if (!waiting.length) return;
    const who = store.proposals.find((p) => p.agent)?.agent, name = who && !['agent', 'assistant'].includes(who) ? who[0].toUpperCase() + who.slice(1) : 'Faustus';
    const grams = seen?.comparing && seen.weight_change_g ? `, ${signed(seen.weight_change_g)} g` : '';
    box.replaceChildren(el('span', { class: 'h-crece num', text: t(waiting.length === 1 ? '${name} propone un cambio' : '${name} propone ${n} cambios', { name, n: waiting.length }) + grams }),
      el('div', { class: 'h-seg', role: 'group', 'aria-label': t('Qué se ve') }, [['before', 'Ahora'], ['change', 'Cambio'], ['after', 'Después']].map(([key, label]) =>
        el('button', { type: 'button', 'aria-pressed': String(mode === key), onclick: () => { mode = key; if (showing()) refresh(); else redraw('relief'); bar(); } }, t(label)))),
      el('button', { type: 'button', class: 'h-btn h-btn-0 h-btn-s', disabled: store.busy, onclick: () => store.decide({ discard: waiting.map((c) => c.id) }) }, t(waiting.length === 1 ? 'Descartar' : 'Descartar todo')),
      el('button', { type: 'button', class: 'h-btn h-btn-s', disabled: store.busy, onclick: () => store.decide({ keep: waiting.map((c) => c.id) }) }, t(waiting.length === 1 ? 'Conservar' : 'Conservar todo')));
  }

  // ------------------------------------------------------------------ zones
  const patternName = (key) => t((PATTERNS.find(([k]) => k === key) || ['', key])[1]);
  function describe(d) {
    if (!d) return t('Liso');
    const way = { in: 'hacia dentro', out: 'hacia fuera', both: 'dentro y fuera' }[d.way];
    return `${d.pattern === 'image' ? t('Imagen') : patternName(d.pattern)}, ${n1(d.size_mm)} mm, ${n1(d.depth_mm, 2)} mm ${t(way)}`;
  }
  const sample = (d, p) => !d ? null : d.pattern === 'image' ? `url(/api/projects/${p.id}/image/${d.image})` : `url(/api/patterns/${d.pattern}.png)`;

  async function save(zone, change, { quiet = false } = {}) {
    const p = project();
    try {
      const out = await call('zone_set', { project_id: p.id, ...(zone ? { zone: zone.id } : {}), ...change });
      const fresh = await call('project_get', { project_id: p.id });
      if (project()?.id !== p.id) return null;
      Object.assign(p, fresh);
      trial = null;
      if (!quiet) { open = out.zone.id; draw(); }
      if (showing()) refresh(); else redraw('relief');
      return out.zone;
    } catch (error) { fail(error); return null; }
  }
  /** Numbers under the finger: seen at once, kept when the hand rests. */
  function tryOut(zone, detail) {
    zone.detail = { ...zone.detail, ...detail };
    clearTimeout(timer);
    timer = setTimeout(() => save(zone, { detail: zone.detail.pattern === 'image' ? { size_mm: zone.detail.size_mm, depth_mm: zone.detail.depth_mm, way: zone.detail.way, fade_mm: zone.detail.fade_mm, turn: zone.detail.turn, shift: zone.detail.shift, invert: zone.detail.invert } : zone.detail }, { quiet: true }), 260);
  }
  async function remove(zone) {
    const p = project();
    try {
      await call('zone_remove', { project_id: p.id, zone: zone.id });
      p.zones = p.zones.filter((z) => z.id !== zone.id);
      open = ''; draw(); view.mark(null); refresh();
      const back = () => save(null, { name: zone.name, picks: zone.picks, ...(zone.detail && zone.detail.pattern !== 'image' ? { detail: zone.detail } : {}) });
      window.hoardGestures?.toast ? window.hoardGestures.toast(t('Zona quitada'), { actions: [{ title: t('Deshacer'), run: back }] }) : toast(t('Zona quitada'));
    } catch (error) { fail(error); }
  }

  function rule(label, value, min, max, step, onchange) {
    const box = el('input', { class: 'h-campo num', type: 'number', min, max, step, value, 'aria-label': t(label) });
    const slide = el('input', { class: 'h-des', type: 'range', min, max, step, value, 'aria-label': t(label) });
    slide.addEventListener('input', () => { box.value = slide.value; onchange(+slide.value); });
    box.addEventListener('change', () => { slide.value = box.value; onchange(+box.value); });
    return el('div', { class: 'regla' }, el('span', { text: t(label) }), slide, box);
  }
  const segment = (label, options, value, onchange, extra = '') => el('div', { class: `h-seg ${extra}`, role: 'group', 'aria-label': t(label) }, options.map(([key, name]) =>
    el('button', { type: 'button', 'aria-pressed': String(key === value), onclick: (e) => { for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget)); onchange(key); } }, t(name))));

  function editor(zone) {
    const p = project(), d = zone.detail, longest = Math.max(...(seen?.after.bbox_mm || [p.settings.size_mm]));
    const name = el('input', { class: 'h-campo', value: zone.name, maxlength: 60, 'aria-label': t('Nombre'), onchange: (e) => save(zone, { name: e.target.value }) });
    const file = el('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, onchange: () => file.files[0] && stamp(file.files[0], { zone }) });
    const tiles = el('div', { class: 'dibujos', role: 'group', 'aria-label': t('Qué se esculpe') },
      el('button', { type: 'button', 'aria-pressed': String(!d), title: t('Liso'), onclick: () => save(zone, { smooth: true }) }, t('Liso')),
      PATTERNS.map(([key, label]) => el('button', { type: 'button', 'aria-pressed': String(d?.pattern === key), 'aria-label': t(label), title: t(label), style: `background-image:url(/api/patterns/${key}.png)`,
        onclick: () => save(zone, { detail: { pattern: key, ...(d && d.pattern !== 'image' ? { size_mm: d.size_mm, depth_mm: d.depth_mm, way: d.way, fade_mm: d.fade_mm } : { size_mm: Math.max(1.5, Math.round(longest / 12)), depth_mm: 0.6, way: 'in' }) } }) })),
      el('button', { type: 'button', class: d?.pattern === 'image' ? 'imagen' : null, 'aria-pressed': String(d?.pattern === 'image'), title: t('Una imagen'), style: d?.pattern === 'image' ? `background-image:${sample(d, p)}` : '', onclick: () => file.click() }, d?.pattern === 'image' ? '' : t('Imagen')));
    const parts = [name, tiles, file];
    if (d) {
      parts.push(rule('Tamaño', d.size_mm, d.pattern === 'image' ? 2 : 0.5, d.pattern === 'image' ? Math.ceil(longest * 1.2) : 30, 0.5, (v) => tryOut(zone, { size_mm: v })),
        rule('Profundidad', d.depth_mm, 0.05, 5, 0.05, (v) => tryOut(zone, { depth_mm: v })),
        rule('Borde liso', d.fade_mm, 0, 15, 0.1, (v) => tryOut(zone, { fade_mm: v })),
        rule('Giro', d.turn || 0, -180, 180, 1, (v) => tryOut(zone, { turn: v })));
      if (d.pattern === 'image') {
        const shift = d.shift || [0, 0], reach = Math.ceil(longest / 2);
        parts.push(rule('A los lados', shift[0], -reach, reach, 0.5, (v) => tryOut(zone, { shift: [v, zone.detail.shift[1]] })),
          rule('Arriba y abajo', shift[1], -reach, reach, 0.5, (v) => tryOut(zone, { shift: [zone.detail.shift[0], v] })),
          el('label', { class: 'check' }, el('input', { type: 'checkbox', class: 'h-cas', checked: !!d.invert, onchange: (e) => tryOut(zone, { invert: e.target.checked }) }), el('span', { text: t('Al revés') })));
      }
      parts.push(segment('Sentido', [['in', 'Hacia dentro'], ['out', 'Hacia fuera'], ...(d.pattern === 'image' ? [] : [['both', 'Los dos']])], d.way, (way) => tryOut(zone, { way })));
    }
    const on = picking?.zone === zone.id;
    parts.push(el('div', { class: 'row' },
      el('button', { type: 'button', class: 'h-btn', 'aria-pressed': String(on && picking.op === 'add'), onclick: () => startPicking(zone, 'add') }, t('Añadir caras')),
      el('button', { type: 'button', class: 'h-btn', 'aria-pressed': String(on && picking.op === 'remove'), onclick: () => startPicking(zone, 'remove') }, t('Quitar caras')),
      el('button', { type: 'button', class: 'h-btn h-btn-0 h-btn-x', onclick: () => remove(zone) }, t('Quitar la zona'))));
    if (on) parts.push(pickTools());
    return el('div', { class: 'zona-cuerpo' }, parts);
  }
  function pickTools() {
    return el('div', { class: 'zona-cuerpo' }, segment('Qué se coge', PICKS, picking.mode, (key) => { picking.mode = key; draw(); }, 'reparte'),
      ['surface', 'facing'].includes(picking.mode) ? rule('Hasta dónde', picking.angle, 2, 120, 1, (v) => { picking.angle = v; }) : null);
  }
  function draw() {
    const p = project(), box = $('zone-list');
    box.replaceChildren();
    if (!p) return;
    const listed = p.zones || [];
    if (picking && !picking.zone) box.append(pickTools());
    if (!listed.length && !picking) box.append(el('p', { class: 'nota', text: t('Pulsa Nueva zona y después una cara de la pieza.') }));
    for (const zone of listed) {
      const shown = open === zone.id;
      box.append(el('div', { class: 'zona', dataset: { zone: zone.id } },
        el('button', { type: 'button', class: 'zona-cab', 'aria-expanded': String(shown), onclick: () => { open = shown ? '' : zone.id; stopPicking(); draw(); highlight(shown ? null : zone.picks); } },
          el('i', { class: zone.detail?.pattern === 'image' ? 'muestra imagen' : 'muestra', style: zone.detail ? `background-image:${sample(zone.detail, p)}` : '' }), el('span', {}, el('b', { text: zone.name }), el('small', { text: describe(zone.detail) }))),
        shown ? editor(zone) : null));
    }
    $('zone-new').setAttribute('aria-pressed', String(!!picking && !picking.zone));
  }
  async function highlight(picks) {
    const p = project();
    if (!p || !picks?.length) { view.mark(null); return 0; }
    const found = await api(`/api/projects/${p.id}/faces`, { method: 'POST', body: { picks } }).catch(fail);
    if (!found || project()?.id !== p.id) return 0;
    view.mark(new Uint32Array(Uint8Array.from(atob(found.ids), (c) => c.charCodeAt(0)).buffer));
    clearTimeout(highlight.timer);
    if (!picking) highlight.timer = setTimeout(() => view.mark(null), 1600);
    return found.count;
  }

  function startPicking(zone, op) {
    if (picking && picking.zone === (zone?.id || '') && picking.op === op) { stopPicking(); draw(); return; }
    picking = { zone: zone?.id || '', op, mode: picking?.mode || 'surface', angle: picking?.angle || 30 };
    $('view-note').hidden = false;
    $('view-note').textContent = t(op === 'remove' ? 'Pulsa lo que no va en la zona' : 'Pulsa la cara donde va');
    view.onPick(picked);
    if (zone) highlight(zone.picks);
    draw();
  }
  function stopPicking() { picking = null; view.onPick(null); view.mark(null); $('view-note').hidden = true; }
  async function picked(spot) {
    const p = project(), zone = (p.zones || []).find((z) => z.id === picking.zone);
    const pick = { mode: picking.mode, at: spot.at, direction: spot.direction, ...(['surface', 'facing'].includes(picking.mode) ? { angle: picking.angle } : {}) };
    if (zone) {
      const out = await save(zone, { add: [{ ...pick, op: picking.op }] });
      if (out && picking) highlight(out.picks);
      return;
    }
    if (!await highlight([pick])) return;
    const mine = picking.mode, angle = picking.angle;
    stopPicking();
    const longest = Math.max(...(seen?.after.bbox_mm || [p.settings.size_mm]));
    const made = await save(null, { picks: [{ ...pick, mode: mine, ...(pick.angle ? { angle } : {}) }], detail: { pattern: 'rock', size_mm: Math.max(1.5, Math.round(longest / 12)), depth_mm: 0.6, way: 'in' } });
    if (made) highlight(made.picks);
  }

  // ------------------------------------------------------------------ a picture dropped on the part
  async function stamp(file, { zone = null, spot = null, name = '' } = {}) {
    const p = project();
    try {
      const { image } = await api(`/api/projects/${p.id}/image`, { method: 'POST', raw: file, type: file.type || 'application/octet-stream' });
      const longest = Math.max(...(seen?.after.bbox_mm || [p.settings.size_mm]));
      const size = Math.max(5, Math.round(longest / 2.5));
      const detail = { size_mm: zone?.detail?.pattern === 'image' ? zone.detail.size_mm : size, depth_mm: 0.8, way: 'out', fade_mm: 0 };
      await save(zone, { image_name: image, detail, ...(zone ? {} : { name: (name || file.name || t('Imagen')).replace(/\.\w+$/, '').slice(0, 60), picks: [spot ? { mode: 'plane', at: spot.at, direction: spot.direction } : { mode: 'side', side: 'front', angle: 25 }] }) });
    } catch (error) { fail(error); }
  }

  $('zone-new').addEventListener('click', () => { open = ''; if (picking && !picking.zone) { stopPicking(); draw(); } else startPicking(null, 'add'); });
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && picking) { stopPicking(); draw(); } });
  $('btn-tint').addEventListener('click', () => { const on = $('btn-tint').getAttribute('aria-pressed') !== 'true'; $('btn-tint').setAttribute('aria-pressed', String(on)); view.setTint(on); $('legend').hidden = !on; });
  return { refresh, follow, draw, stamp, stopPicking, pick: () => startPicking(null, 'add'), openZone: (id) => { open = id; draw(); }, reset: () => { seen = null; $('balance-card').hidden = true; }, waiting: () => changes().filter((c) => c.status === 'pending').length };
}
