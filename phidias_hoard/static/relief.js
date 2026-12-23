// What is sculpted on chosen faces: the zones of a part, the relief seen before sculpting it (millimetres, size and
// grams against the smooth model) and the changes an agent proposes.
import { $, el, api, toast, fail, nf } from '/ui.js';
import { lang, t } from '/i18n.js';

const PATTERNS = [['rock', 'Roca'], ['cracks', 'Grietas'], ['cobble', 'Adoquines'], ['bricks', 'Ladrillo'], ['planks', 'Tablas'], ['tiles', 'Tejas'], ['bark', 'Corteza'],
  ['ripples', 'Ondas'], ['flutes', 'Estrías de columna'], ['carved_wood', 'Madera tallada'], ['scales', 'Escamas'], ['moss', 'Musgo']];
const PICKS = [['surface', 'Superficie'], ['plane', 'Plano'], ['facing', 'Mismo lado'], ['body', 'Cuerpo entero']];
const n1 = (v, digits = 1) => v.toLocaleString(lang, { maximumFractionDigits: digits });
const signed = (v, digits = 2) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${n1(Math.abs(v), digits)}`;

export function createRelief({ view, call, project, showing, see, reload }) {
  let open = '', picking = null, seen = null, turn = 0, store = null, leave = () => {}, mode = 'after', chosen = '', source = '';

  // ------------------------------------------------------------------ the relief in the 3-D view
  const changes = () => store?.changes || [];
  const waiting = () => changes().filter((c) => c.status === 'pending' && c.op !== 'call');

  async function refresh(keep = true) {
    const p = project(), mine = ++turn;
    if (!p || !showing()) return;
    $('loading').hidden = false;
    $('mesh-notice').hidden = true;
    try {
      const smoothed = mode === 'before' && waiting().length;
      const only = smoothed ? [] : (chosen && mode === 'after' ? [chosen] : undefined);
      const answer = await api(`/api/projects/${p.id}/relief`, { method: 'POST', body: { only } });
      const res = await fetch(answer.mesh);
      if (!res.ok) throw new Error();
      const buffer = await res.arrayBuffer();
      if (mine !== turn || project()?.id !== p.id || !showing()) return;
      if (!smoothed) seen = answer;
      view.show(buffer, keep, true, $('tint').checked);
      view.setEdges(null);
      $('view-info').textContent = answer.out_mm || answer.in_mm
        ? [answer.out_mm ? t('Sale hasta ${n} mm', { n: n1(answer.out_mm, 2) }) : '', answer.in_mm ? t('Se talla hasta ${n} mm', { n: n1(answer.in_mm, 2) }) : ''].filter(Boolean).join(' · ')
        : t('Sin relieve');
      balance();
      await source_of(p);
    } catch (error) {
      if (mine !== turn) return;
      view.clear();
      $('mesh-notice').hidden = false;
    } finally { if (mine === turn) $('loading').hidden = true; }
  }

  function balance() {
    $('relief-card').hidden = !seen || !showing();
    if (!seen) return;
    const a = seen.before, b = seen.after;
    const rows = [['Ancho', a.bbox_mm[0], b.bbox_mm[0], 'mm'], ['Fondo', a.bbox_mm[1], b.bbox_mm[1], 'mm'], ['Alto', a.bbox_mm[2], b.bbox_mm[2], 'mm'],
      ['Volumen', a.volume_mm3 / 1000, b.volume_mm3 / 1000, 'cm³'], ['Peso', a.weight.grams, b.weight.grams, 'g']];
    $('balance').replaceChildren(el('span'), el('b', { text: t(seen.comparing ? 'Ahora' : 'Liso') }), el('b', { text: t(seen.comparing ? 'Propuesta' : 'Con relieve') }), el('span'),
      ...rows.flatMap(([name, x, y, unit]) => {
        const d = Math.round((y - x) * 100) / 100;
        return [el('span', { class: 'what', text: t(name) }), el('span', { text: n1(x) }), el('span', { text: `${n1(y)} ${unit}` }), el('span', { class: 'delta', text: d ? signed(d) : '' })];
      }));
  }

  /** The original mesh: its triangles are the ones a zone is made of. */
  async function source_of(p) {
    const key = `${p.id}/${p.settings.size_mm}`;
    if (source === key) return;
    const res = await fetch(`/api/projects/${p.id}/mesh/before.bin?t=${p.updated}`).catch(() => null);
    if (res?.ok) { view.setSource(await res.arrayBuffer()); source = key; }
  }

  // ------------------------------------------------------------------ zones
  const patternName = (key) => t((PATTERNS.find(([k]) => k === key) || ['', key])[1]);
  function describe(d) {
    if (!d) return t('Liso');
    const way = { in: 'hacia dentro', out: 'hacia fuera', both: 'dentro y fuera' }[d.way];
    return `${d.pattern === 'image' ? t('Imagen') : patternName(d.pattern)} · ${n1(d.size_mm)} mm · ${n1(d.depth_mm, 2)} mm ${t(way)}`;
  }
  const longest = (p) => Math.max(...(seen?.after.bbox_mm || [p.settings.size_mm]));
  const fresh = (p) => ({ size_mm: Math.max(1.5, Math.round(longest(p) / 12)), depth_mm: 0.6, way: 'in' });

  async function save(zone, change) {
    const p = project();
    try {
      const out = await call('zone_set', { project_id: p.id, ...(zone ? { zone: zone.id } : {}), ...change });
      const next = await call('project_get', { project_id: p.id });
      if (project()?.id !== p.id) return null;
      Object.assign(p, next);
      open = out.zone.id;
      draw();
      if (showing()) refresh(); else see();
      return out.zone;
    } catch (error) { fail(error); draw(); return null; }
  }
  async function remove(zone) {
    const p = project();
    try {
      await call('zone_remove', { project_id: p.id, zone: zone.id });
      const next = await call('project_get', { project_id: p.id });
      if (project()?.id !== p.id) return;
      Object.assign(p, next);
      open = '';
      stopPicking();
      draw();
      if (showing()) refresh(); else see();
      toast(t('Zona quitada'));
    } catch (error) { fail(error); }
  }

  const option = (value, label, current) => el('option', { value, text: t(label), selected: value === current });
  const field = (label, control) => el('label', { class: 'field' }, el('span', { text: t(label) }), control);
  function number(label, value, min, max, step, onchange) {
    return field(label, el('input', { class: 'input', type: 'number', min, max, step, value, onchange: (e) => { if (e.target.value !== '') onchange(+e.target.value); } }));
  }

  function editor(zone) {
    const p = project(), d = zone.detail, image = d?.pattern === 'image';
    const set = (detail) => save(zone, { detail });
    const file = el('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, 'aria-label': t('Imagen'), onchange: () => file.files[0] && stamp(file.files[0], { zone }) });
    const what = el('select', { class: 'input', onchange: (e) => {
      const key = e.target.value;
      if (key === '') save(zone, { smooth: true });
      else if (key === 'image') file.click();
      else set({ pattern: key, ...(d && !image ? { size_mm: d.size_mm, depth_mm: d.depth_mm, way: d.way, fade_mm: d.fade_mm } : fresh(p)) });
    } }, option('', 'Liso', d ? null : ''), ...PATTERNS.map(([key, label]) => option(key, label, d?.pattern)), image ? option('image', 'Imagen', 'image') : null);
    const parts = [
      field('Nombre', el('input', { class: 'input', value: zone.name, maxlength: 60, onchange: (e) => save(zone, { name: e.target.value }) })),
      field('Qué se esculpe', what),
      el('div', { class: 'row' }, el('button', { type: 'button', class: 'btn small', onclick: () => file.click() }, t(image ? 'Cambiar imagen' : 'Poner una imagen')), file)];
    if (image) parts.push(el('img', { class: 'sheet zone-picture', alt: t('Imagen'), src: `/api/projects/${p.id}/image/${d.image}` }));
    if (d) {
      parts.push(number('Tamaño (mm)', d.size_mm, 0.3, 400, 0.5, (v) => set({ size_mm: v })),
        number('Profundidad (mm)', d.depth_mm, 0, 10, 0.05, (v) => set({ depth_mm: v })),
        field('Sentido', el('select', { class: 'input', onchange: (e) => set({ way: e.target.value }) },
          option('in', 'Hacia dentro', d.way), option('out', 'Hacia fuera', d.way), image ? null : option('both', 'Los dos', d.way))),
        number('Borde liso (mm)', d.fade_mm ?? 0, 0, 30, 0.1, (v) => set({ fade_mm: v })),
        number('Giro (°)', d.turn || 0, -360, 360, 1, (v) => set({ turn: v })));
      if (image) {
        const [x, y] = d.shift || [0, 0];
        parts.push(number('A los lados (mm)', x, -1000, 1000, 0.5, (v) => set({ shift: [v, zone.detail.shift?.[1] || 0] })),
          number('Arriba y abajo (mm)', y, -1000, 1000, 0.5, (v) => set({ shift: [zone.detail.shift?.[0] || 0, v] })),
          el('label', { class: 'check' }, el('input', { type: 'checkbox', checked: !!d.invert, onchange: (e) => set({ invert: e.target.checked }) }), el('span', { text: t('Al revés') })));
      }
    }
    const on = (op) => picking?.zone === zone.id && picking.op === op;
    parts.push(el('div', { class: 'row zone-actions' },
      el('button', { type: 'button', class: `btn small${on('add') ? ' primary' : ''}`, 'aria-pressed': String(on('add')), onclick: () => startPicking(zone, 'add') }, t('Añadir caras')),
      el('button', { type: 'button', class: `btn small${on('remove') ? ' primary' : ''}`, 'aria-pressed': String(on('remove')), onclick: () => startPicking(zone, 'remove') }, t('Quitar caras')),
      el('button', { type: 'button', class: 'btn small danger', onclick: () => remove(zone) }, t('Quitar la zona'))));
    if (picking?.zone === zone.id) parts.push(...pickTools());
    return el('div', { class: 'zone-body' }, parts);
  }
  function pickTools() {
    const parts = [field('Qué se coge', el('select', { class: 'input', onchange: (e) => { picking.mode = e.target.value; draw(); } }, PICKS.map(([key, label]) => option(key, label, picking.mode))))];
    if (['surface', 'facing'].includes(picking.mode)) parts.push(number('Hasta dónde (°)', picking.angle, 2, 120, 1, (v) => { picking.angle = v; }));
    return parts;
  }

  function draw() {
    const p = project(), box = $('zone-list');
    box.replaceChildren();
    $('zone-count').textContent = p?.zones?.length ? String(p.zones.length) : '';
    const fromNew = !!picking && !picking.zone;
    $('zone-new').classList.toggle('primary', fromNew);
    $('zone-new').setAttribute('aria-pressed', String(fromNew));
    if (!p) return;
    if (fromNew) box.append(...pickTools());
    for (const zone of p.zones || []) {
      const shown = open === zone.id;
      box.append(el('div', { class: 'piece zone', dataset: { zone: zone.id } },
        el('button', { type: 'button', class: 'item', 'aria-expanded': String(shown), onclick: () => { open = shown ? '' : zone.id; stopPicking(); draw(); if (!shown) show_faces(zone.picks); } },
          el('span', { class: 'name' }, el('b', { text: zone.name }), el('small', { text: describe(zone.detail) }))),
        shown ? editor(zone) : null));
    }
  }

  async function show_faces(picks) {
    const p = project();
    if (!p || !picks?.length) { view.mark(null); return 0; }
    if (!showing()) await see();
    await source_of(p);
    const found = await api(`/api/projects/${p.id}/faces`, { method: 'POST', body: { picks } }).catch(fail);
    if (!found || project()?.id !== p.id) return 0;
    view.mark(new Uint32Array(Uint8Array.from(atob(found.ids), (c) => c.charCodeAt(0)).buffer));
    clearTimeout(show_faces.timer);
    if (!picking) show_faces.timer = setTimeout(() => view.mark(null), 1600);
    return found.count;
  }

  function startPicking(zone, op) {
    if (picking && picking.zone === (zone?.id || '') && picking.op === op) { stopPicking(); draw(); return; }
    picking = { zone: zone?.id || '', op, mode: picking?.mode || 'surface', angle: picking?.angle || 30 };
    $('view-note').hidden = false;
    $('view-note').textContent = t(op === 'remove' ? 'Pulsa lo que no va en la zona' : 'Pulsa la cara donde va');
    view.onPick(picked);
    if (!showing()) see();
    draw();
    if (zone) show_faces(zone.picks);
    if (matchMedia('(max-width: 840px)').matches) $('viewport').scrollIntoView({ block: 'center' });
  }
  function stopPicking() { picking = null; view.onPick(null); view.mark(null); $('view-note').hidden = true; }
  async function picked(spot) {
    const p = project(), zone = (p.zones || []).find((z) => z.id === picking.zone), angled = ['surface', 'facing'].includes(picking.mode);
    const pick = { mode: picking.mode, at: spot.at, direction: spot.direction, ...(angled ? { angle: picking.angle } : {}) };
    if (zone) {
      const out = await save(zone, { add: [{ ...pick, op: picking.op }] });
      if (out && picking) show_faces(out.picks);
      return;
    }
    stopPicking();
    const made = await save(null, { picks: [pick], detail: { pattern: 'rock', ...fresh(p) } });
    if (made) show_faces(made.picks);
  }

  // ------------------------------------------------------------------ a picture put on the part
  async function stamp(file, { zone = null, spot = null } = {}) {
    const p = project();
    try {
      const { image } = await api(`/api/projects/${p.id}/image`, { method: 'POST', raw: file, type: file.type || 'application/octet-stream' });
      const detail = zone?.detail?.pattern === 'image' ? {} : { depth_mm: 0.8, way: 'out', fade_mm: 0 };          // its size: the one that fits
      const where = spot ? { mode: 'plane', at: spot.at, direction: spot.direction } : { mode: 'side', side: 'front', angle: 25 };
      await save(zone, { image_name: image, detail, ...(zone ? {} : { name: (file.name || t('Imagen')).replace(/\.\w+$/, '').slice(0, 60), picks: [where] }) });
    } catch (error) { fail(error); }
  }

  // ------------------------------------------------------------------ what an agent proposes
  async function follow() {
    leave(); leave = () => {}; store = null; seen = null; open = ''; chosen = ''; mode = 'after'; source = '';
    view.setSource(null);
    stopPicking();
    drawChanges();
    const p = project();
    $('relief-card').hidden = true;
    if (!p) return;
    try {
      const module = await import('/api/family/proposals.js');
      if (project()?.id !== p.id) return;
      store = module.store(`hoard://phidias/project/${p.id}`);
      let known = '';
      leave = store.subscribe(() => {
        const key = waiting().map((c) => c.id).join();
        const current = waiting().some((c) => c.id === store.current) ? store.current : '';
        const moved = key !== known || current !== chosen;
        const first = key && !known;
        known = key; chosen = current;
        drawChanges();
        if (!moved) return;
        if (first && !showing()) see(); else refresh();
      });
    } catch { /* the part is sculpted the same without them */ }
  }
  document.addEventListener('hoard-proposal-applied', (event) => { if (event.detail?.uri === `hoard://phidias/project/${project()?.id}`) reload(); });

  const plain = (v) => v == null || v === '' ? t('nada') : typeof v === 'boolean' ? t(v ? 'sí' : 'no') : typeof v === 'object' ? '' : typeof v === 'number' ? n1(v, 2) : String(v);
  function oneChange(c) {
    const pending = c.status === 'pending';
    const state = { kept: 'Conservado', discarded: 'Descartado', stale: 'Ya no encaja' }[c.status];
    const button = (name, run) => el('button', { type: 'button', class: 'btn small', disabled: store.busy, onclick: () => Promise.resolve(run()).catch(fail) }, t(name));
    const detail = c.after?.detail ? describe(c.after.detail) : c.op === 'set' && plain(c.after) ? `${plain(c.before)} → ${plain(c.after)}` : '';
    return el('div', { class: 'piece change', dataset: { change: c.id } },
      pending ? el('button', { type: 'button', class: `item${store.current === c.id ? ' active' : ''}`, onclick: () => store.select(c.id) }, el('span', { class: 'name', text: c.label || c.path }))
        : el('div', { class: 'phead' }, el('b', { text: c.label || c.path }), state ? el('small', { text: t(state) }) : null),
      detail ? el('div', { class: 'pmeta', text: detail }) : null,
      c.reason ? el('div', { class: 'pmeta', text: c.reason }) : null,
      el('div', { class: 'row' }, ...(pending ? [button('Conservar', () => store.decide({ keep: [c.id] })), button('Descartar', () => store.decide({ discard: [c.id] }))]
        : c.status === 'stale' ? [button('Descartar', () => store.decide({ discard: [c.id] }))] : [button('Deshacer', () => store.undo(c.id))])));
  }
  function drawChanges() {
    const all = changes().filter((c) => c.status !== 'undone'), ids = waiting().map((c) => c.id);
    $('changes-card').hidden = !all.length;
    $('change-list').replaceChildren(...all.map(oneChange));
    $('change-view').hidden = $('change-all').hidden = !ids.length;
    for (const b of $('change-view').children) { b.classList.toggle('active', b.dataset.mode === mode); b.setAttribute('aria-pressed', String(b.dataset.mode === mode)); }
  }
  for (const b of $('change-view').children) b.addEventListener('click', () => { mode = b.dataset.mode; drawChanges(); if (showing()) refresh(); else see(); });
  $('changes-keep').addEventListener('click', () => store?.decide({ keep: waiting().map((c) => c.id) }).catch(fail));
  $('changes-discard').addEventListener('click', () => store?.decide({ discard: waiting().map((c) => c.id) }).catch(fail));

  $('zone-new').addEventListener('click', () => { open = ''; if (picking && !picking.zone) { stopPicking(); draw(); } else startPicking(null, 'add'); });
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && picking) { stopPicking(); draw(); } });
  $('tint').addEventListener('change', () => view.setTint($('tint').checked));

  return { refresh, follow, draw, stamp, stopPicking, hide: () => { $('relief-card').hidden = true; } };
}
