// Phidias's Hoard studio: library of game models, projects, the 3-D view and the sculpting controls.
import * as THREE from 'three';
import { OrbitControls } from '/vendor/three/OrbitControls.js';
import { $, el, api, toast, fail, modal, confirmBox, askText, nf, store } from '/ui.js';
import { arrive, copyAddress, followRelated, linkText, readRoute } from '/family.js';
import { lang, t, translateStatic } from '/i18n.js';
import { createRelief } from '/relief.js';
import { link as linkCharacter, whoCard, wishField } from '/who.js';

translateStatic();

const call = (name, args = {}) => api('/api/ui/call', { method: 'POST', body: { name, arguments: args } });
const state = { project: null, which: 'before', library: null, projects: [], poll: null, loaded: '' };
const RECIPES = [['auto', 'Automática'], ['normal', 'Mapa de normales'], ['relief', 'Relieve'], ['depth', 'Relieve estimado'],
  ['lines', 'Solo líneas'], ['steps', 'Escalones'], ['flat', 'Liso'], ['crown', 'Copa con volumen'], ['drop', 'Quitar']];
const PATTERNS = [['', 'Sin detalle añadido'], ['rock', 'Roca'], ['cracks', 'Grietas'], ['cobble', 'Adoquines'],
  ['bricks', 'Ladrillo'], ['planks', 'Tablas'], ['tiles', 'Tejas'], ['bark', 'Corteza'], ['ripples', 'Ondas'],
  ['flutes', 'Estrías de columna'], ['carved_wood', 'Madera tallada'], ['scales', 'Escamas'], ['moss', 'Musgo']];
const WHY = { before: 'Original', relief: 'Relieve', remodel: 'Remodelado', sculpt: 'Esculpido', closed: 'Sólido cerrado', asset: 'Asset de juego' };
const KINDS = [['roof', 'Tejado'], ['tiled', 'Tejado tal cual, con tejas'], ['sweep', 'Viga'], ['body', 'Cuerpo con pilares'], ['block', 'Bloque'], ['lathe', 'Torneado'], ['stairs', 'Escalera'], ['organic', 'Figura suavizada'], ['rock', 'Roca en quads'], ['keep', 'Original limpio'], ['drop', 'Quitar']];
const PARAMS = { roof: [['tiles', 'Tejas por lado', 14], ['rows', 'Tramos', 6], ['corner_lift', 'Alero levantado', 0.35], ['concave', 'Curva', 1.45]], body: [['bays_x', 'Vanos frente', 3], ['bays_y', 'Vanos lado', 3], ['bars', 'Barrotes', 5]], block: [['bevel', 'Bisel (mm)', 0.25], ['emboss', 'Dibujo en relieve (0/1)', 1]], lathe: [['segments', 'Segmentos', 24], ['sides', 'Lados (0 redondo)', 0], ['flutes', 'Estrías', 0]], tiled: [['tiles', 'Tejas a lo ancho', 14], ['emboss', 'Dibujo en relieve (0/1)', 1], ['cap', 'Completar lado ausente (0/1)', 1]], sweep: [['emboss', 'Dibujo en relieve (0/1)', 1]], stairs: [['steps', 'Peldaños', 5]], rock: [['level', 'Subdivisiones (1-4)', 2], ['emboss', 'Dibujo en relieve (0/1)', 1], ['thickness_mm', 'Grosor (mm, 0 sin grosor)', 0]], organic: [['level', 'Subdivisiones (1-4)', 3], ['emboss', 'Dibujo en relieve (0/1)', 1], ['thickness_mm', 'Grosor (mm, 0 sin grosor)', 0]], keep: [['thickness_mm', 'Grosor (mm, 0 sin grosor)', 0], ['bevel', 'Bisel (mm)', 0.15], ['emboss', 'Dibujo en relieve (0/1)', 1], ['cap', 'Completar lado ausente (0/1)', 1]], drop: [] };

// ------------------------------------------------------------------ 3-D view
const view = (() => {
  const host = $('viewport');
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100000);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  scene.add(new THREE.HemisphereLight(0xfff4e0, 0x2a2622, 0.9));
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  scene.add(key);
  const material = new THREE.MeshStandardMaterial({ color: 0xd9c8ad, roughness: 0.82, metalness: 0.0, side: THREE.DoubleSide });
  let mesh = null;
  let lines = null;
  const lineMat = new THREE.LineBasicMaterial({ color: 0x2a2520, transparent: true, opacity: 0.75 });
  let dirty = true;
  // The three measures of what is in sight, outside the part and on the sides that face the camera.
  const VIEWS = { iso: [0.62, -0.62, 0.48], front: [0, -1, 0.0001], top: [0, -0.0001, 1], side: [1, 0, 0.0001] };
  const svg = $('dims');
  let dims = true;
  function drawDims() {
    svg.replaceChildren();
    const box = mesh?.geometry.boundingBox;
    if (!dims || !box) return;
    const corner = (x, y, z) => new THREE.Vector3(x ? box.max.x : box.min.x, y ? box.max.y : box.min.y, z ? box.max.z : box.min.z);
    const w = host.clientWidth, h = host.clientHeight, size = box.getSize(new THREE.Vector3());
    const eye = camera.position.clone().sub(box.getCenter(new THREE.Vector3())), sight = eye.clone().normalize();
    const nx = eye.x > 0, ny = eye.y > 0, gap = size.length() * 0.07;
    const to = (p) => { const q = p.clone().project(camera); return [(q.x + 1) / 2 * w, (1 - q.y) / 2 * h]; };
    const node = (tag, attrs, text) => { const n = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); if (text) n.textContent = text; svg.append(n); };
    const add = (a, b, out, value, facing) => {
      if (facing > 0.93 || value <= 0) return;
      const far = out.clone().multiplyScalar(gap), near = out.clone().multiplyScalar(gap * 0.35), all = far.clone().add(near);
      const [x1, y1] = to(a.clone().add(far)), [x2, y2] = to(b.clone().add(far));
      if (Math.hypot(x2 - x1, y2 - y1) < 34) return;
      node('line', { x1, y1, x2, y2 });
      for (const end of [a, b]) { const [p, q] = to(end.clone().add(near)), [r, s] = to(end.clone().add(all)); node('line', { x1: p, y1: q, x2: r, y2: s }); }
      node('text', { x: Math.min(Math.max((x1 + x2) / 2, 28), w - 28), y: (y1 + y2) / 2 }, `${value.toLocaleString(lang, { maximumFractionDigits: value >= 100 ? 0 : 1 })} mm`);
    };
    add(corner(0, ny, 0), corner(1, ny, 0), new THREE.Vector3(0, ny ? 1 : -1, 0), size.x, Math.abs(sight.x));
    add(corner(nx, 0, 0), corner(nx, 1, 0), new THREE.Vector3(nx ? 1 : -1, 0, 0), size.y, Math.abs(sight.y));
    if (Math.abs(sight.z) < 0.93) add(corner(!nx, ny, 0), corner(!nx, ny, 1), new THREE.Vector3(nx ? -1 : 1, 0, 0), size.z, Math.abs(sight.z));
  }
  function setDims(on) { dims = on; dirty = true; }
  function look(name) {
    if (!mesh) return;
    const s = mesh.geometry.boundingSphere;
    const d = s.radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.05;
    controls.target.copy(s.center);
    camera.position.copy(s.center).add(new THREE.Vector3(...VIEWS[name]).normalize().multiplyScalar(d));
    controls.update();
    dirty = true;
  }
  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    dirty = true;
  }
  new ResizeObserver(resize).observe(host);
  controls.addEventListener('change', () => { dirty = true; });
  (function loop() {
    requestAnimationFrame(loop);
    if (controls.update() || dirty) {
      key.position.copy(camera.position).add(new THREE.Vector3(0, 0, camera.position.length() * 0.6));
      renderer.render(scene, camera);
      drawDims();
      dirty = false;
    }
  })();
  function show(buffer, keepCamera, delta = false, tint = true) {
    const head = new Uint32Array(buffer, 0, 2);
    const points = new Float32Array(buffer, 8, head[0] * 3);
    const index = new Uint32Array(buffer, 8 + head[0] * 12, head[1] * 3);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(points, 3));
    geo.setIndex(new THREE.BufferAttribute(index, 1));
    geo.computeVertexNormals();
    geo.computeBoundingSphere();
    geo.computeBoundingBox();
    $('look-from').hidden = false;
    if (delta) paint(geo, new Float32Array(buffer, 8 + head[0] * 12 + head[1] * 12, head[0]));
    if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); }
    mesh = new THREE.Mesh(geo, delta && tint ? tinted : material);
    scene.add(mesh);
    if (!keepCamera) {
      const s = geo.boundingSphere;
      const d = s.radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.05;
      controls.target.copy(s.center);
      camera.position.copy(s.center).add(new THREE.Vector3(0.62, -0.62, 0.48).normalize().multiplyScalar(d));
      camera.near = s.radius / 500; camera.far = s.radius * 50;
      camera.updateProjectionMatrix();
    }
    dirty = true;
    return { points: head[0], triangles: head[1] };
  }
  function setEdges(buffer) {
    if (lines) { scene.remove(lines); lines.geometry.dispose(); lines = null; }
    if (buffer) {
      const count = new Uint32Array(buffer, 0, 1)[0];
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(buffer, 4, count * 6), 3));
      lines = new THREE.LineSegments(geo, lineMat);
      scene.add(lines);
    }
    dirty = true;
  }
  function showEdges(on) { if (lines) { lines.visible = on; dirty = true; } }
  function clear() { setEdges(null); if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); mesh = null; dirty = true; } $('look-from').hidden = true; }
  material.polygonOffset = true; material.polygonOffsetFactor = 1; material.polygonOffsetUnits = 1;
  // Choosing faces: the original stays in memory, since a zone is made of its triangles whatever is in sight.
  let source = null, over = null, picking = null, down = null;
  const marked = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.55, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  const parse = (buffer) => { const head = new Uint32Array(buffer, 0, 2); return { points: new Float32Array(buffer, 8, head[0] * 3), index: new Uint32Array(buffer, 8 + head[0] * 12, head[1] * 3) }; };
  const token = (name) => new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
  function mark(ids) {
    if (over) { scene.remove(over); over.geometry.dispose(); over = null; }
    if (ids?.length && source) {
      const at = new Float32Array(ids.length * 9);
      for (let i = 0; i < ids.length; i++) for (let k = 0; k < 3; k++) {
        const p = source.index[ids[i] * 3 + k] * 3;
        at.set(source.points.subarray(p, p + 3), i * 9 + k * 3);
      }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(at, 3));
      marked.color = token('--hoard-success');
      over = new THREE.Mesh(geo, marked);
      over.renderOrder = 2;
      scene.add(over);
    }
    dirty = true;
  }
  function setSource(buffer) { source = buffer ? parse(buffer) : null; mark(null); }
  // A relief brings how far each point goes: out in the accent of the app, carved in its red.
  const tinted = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.82, metalness: 0.0, side: THREE.DoubleSide });
  function paint(geo, delta) {
    let top = 1e-6;
    for (const d of delta) top = Math.max(top, Math.abs(d));
    const still = material.color, out = token('--hoard-accent'), into = token('--hoard-danger');
    const colors = new Float32Array(delta.length * 3);
    for (let i = 0; i < delta.length; i++) {
      const share = Math.min(1, Math.abs(delta[i]) / top) ** 0.7, to = delta[i] > 0 ? out : into;
      colors[i * 3] = still.r + (to.r - still.r) * share;
      colors[i * 3 + 1] = still.g + (to.g - still.g) * share;
      colors[i * 3 + 2] = still.b + (to.b - still.b) * share;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  }
  function setTint(on) { if (mesh?.geometry.getAttribute('color')) { mesh.material = on ? tinted : material; dirty = true; } }
  const ray = new THREE.Raycaster(), spot = new THREE.Vector2();
  function pick(event) {
    if (!mesh) return null;
    const r = renderer.domElement.getBoundingClientRect();
    spot.set((event.clientX - r.left) / r.width * 2 - 1, 1 - (event.clientY - r.top) / r.height * 2);
    ray.setFromCamera(spot, camera);
    const hit = ray.intersectObject(mesh, false)[0];
    if (!hit) return null;
    const normal = hit.face.normal.clone();
    if (normal.dot(ray.ray.direction) > 0) normal.negate();
    return { at: hit.point.toArray().map((v) => Math.round(v * 100) / 100), direction: normal.toArray().map((v) => Math.round(v * 1e4) / 1e4) };
  }
  renderer.domElement.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', (e) => {
    if (!picking || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const found = pick(e);
    if (found) picking(found);
  });
  function onPick(fn) { picking = fn; host.style.cursor = fn ? 'crosshair' : ''; }
  return { show, clear, resize, setEdges, showEdges, mark, setSource, setTint, pick, onPick, look, setDims };
})();
$('show-dims').addEventListener('change', (e) => view.setDims(e.target.checked));
$('look-from').addEventListener('click', (e) => { const from = e.target.dataset.lookFrom; if (from) view.look(from); });
const drawWho = whoCard(() => state.project);

const relief = createRelief({ view, call, project: () => state.project, showing: () => state.which === 'relief', see: () => see('relief'), reload: () => reloadProject() });
let meshRequest;
async function loadMesh(keepCamera = false) {
  const p = state.project;
  if (!p) return;
  const which = state.which;
  if (which === 'relief') {
    meshRequest?.abort();
    $('wire-box').hidden = true;
    const same = state.loaded.startsWith(p.id + '/');
    state.loaded = `${p.id}/relief/${p.updated}`;
    return relief.refresh(keepCamera && same);
  }
  relief.hide();
  const key = `${p.id}/${which}/${p.updated}`;
  meshRequest?.abort();
  const request = new AbortController();
  meshRequest = request;
  $('loading').hidden = false;
  $('mesh-notice').hidden = true;
  try {
    const res = await fetch(`/api/projects/${p.id}/mesh/${which}.bin?t=${p.updated}`, { signal: request.signal });
    if (!res.ok) throw new Error('La vista 3D de este resultado no está disponible (malla demasiado grande): descarga el STL.');
    const buffer = await res.arrayBuffer();
    if (request.signal.aborted) return;
    const info = view.show(buffer, keepCamera && state.loaded.startsWith(p.id + '/'));
    view.setEdges(null);
    $('wire-box').hidden = which !== 'remodel';
    if (which === 'remodel') {
      const er = await fetch(`/api/projects/${p.id}/mesh/remodel_edges.bin?t=${p.updated}`, { signal: request.signal });
      if (er.ok) {
        const edges = await er.arrayBuffer();
        if (request.signal.aborted) return;
        view.setEdges(edges);
        view.showEdges($('wire').checked);
      }
    }
    state.loaded = key;
    $('view-info').textContent = `${t(WHY[which])} · ${t('${n} triángulos en la vista', { n: nf.format(info.triangles) })}`;
  } catch (err) {
    if (!request.signal.aborted) {
      state.loaded = '';
      view.clear();
      $('wire-box').hidden = true;
      $('view-info').textContent = '';
      $('mesh-notice').hidden = false;
    }
  } finally {
    if (meshRequest === request) $('loading').hidden = true;
  }
}

// ------------------------------------------------------------------ library and projects
function human(bytes) { return bytes > 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} kB`; }

let libraryLoading = false;
async function loadLibrary(refresh = false) {
  if (libraryLoading) return;
  libraryLoading = true;
  const list = $('lib-list');
  list.replaceChildren(el('div', { class: 'hint', role: 'status', text: t('Leyendo las carpetas…') }));
  try {
    state.library = await call('library_scan', { refresh, limit: 400 });
  } catch {
    list.replaceChildren(el('div', { class: 'hint', role: 'status', text: t('No se pudo leer la biblioteca.') }),
      el('button', { type: 'button', class: 'btn small', onclick: () => loadLibrary(refresh), text: t('Reintentar') }));
    return;
  } finally { libraryLoading = false; }
  drawLibrary();
}

function drawLibrary() {
  const lib = state.library, list = $('lib-list');
  if (!lib) return;
  const q = $('lib-search').value.trim().toLowerCase();
  list.replaceChildren();
  if (!lib.dirs.length) {
    list.append(el('div', { class: 'hint' }, t('Todavía no hay ninguna carpeta de modelos.') + ' ',
      el('button', { class: 'btn small', onclick: openSettings }, t('Elegir carpetas'))));
    return;
  }
  for (const m of lib.missing) list.append(el('div', { class: 'hint', text: `No encuentro la carpeta ${m}` }));
  let group = null, shown = 0;
  for (const e of lib.entries) {
    if (q && !(`${e.name} ${e.group}`.toLowerCase().includes(q))) continue;
    if (e.group !== group) { group = e.group; list.append(el('div', { class: 'group', text: group })); }
    shown += 1;
    list.append(el('button', { class: `item${state.project && e.project_id === state.project.id ? ' active' : ''}`,
      dataset: { sourceId: e.id }, title: e.path + (e.inner ? ` → ${e.inner}` : ''),
      onclick: () => openEntry(e) },
      el('span', { class: 'name', text: e.name }), el('span', { class: 'meta', text: human(e.bytes) }),
      el('span', { class: `tag${e.project_id ? ' done' : ''}`, text: e.format })));
  }
  if (!shown) list.append(el('div', { class: 'hint', text: t(q ? 'Nada con ese nombre.' : 'No hay modelos compatibles en esas carpetas.') }));
}

async function openEntry(e) {
  try {
    if (e.project_id) return openProject(e.project_id);
    const version = ++navigation;
    toast(`${['fbx', 'blend'].includes(e.format) ? 'Convirtiendo con Blender:' : 'Leyendo'} ${e.name}…`);
    const p = await call('project_create', { source: e.path, inner: e.inner || '' });
    e.project_id = p.id;
    if (version === navigation) setProject(p);
    loadProjects();
    drawLibrary();
  } catch (err) { fail(err); }
}

let projectsVersion = 0, projectsReady = false;
async function loadProjects() {
  const version = ++projectsVersion;
  const list = $('project-list');
  if (!projectsReady) list.replaceChildren(el('div', { class: 'hint', role: 'status', text: t('Cargando proyectos…') }));
  try {
    const { projects } = await call('project_list');
    if (version !== projectsVersion) return;
    state.projects = projects;
    projectsReady = true;
  } catch {
    if (version !== projectsVersion) return;
    projectsReady = false;
    list.replaceChildren(el('div', { class: 'hint', role: 'status', text: t('No se pudieron cargar los proyectos.') }),
      el('button', { type: 'button', class: 'btn small', onclick: loadProjects, text: t('Reintentar') }));
    return;
  }
  drawProjects();
}

function drawProjects() {
  if (!projectsReady) return;
  const list = $('project-list');
  const query = $('project-search').value.trim().toLocaleLowerCase(lang);
  const visible = state.projects.filter((project) => project.name.toLocaleLowerCase(lang).includes(query));
  list.replaceChildren();
  if (!visible.length) {
    const message = state.projects.length ? 'Nada con ese nombre.' : 'Abre un escenario de la biblioteca para empezar.';
    list.append(el('div', { class: 'hint', role: 'status', text: t(message) }));
  }
  for (const p of visible) {
    const best = ['closed', 'sculpt', 'remodel', 'asset'].find((kind) => p.results[kind]) || 'before';
    const done = best === 'before' ? t('sin esculpir') : t(WHY[best]);
    list.append(el('div', { class: 'row', 'data-hoard-thing': `hoard://phidias/project/${p.id}`, 'data-hoard-type': 'mesh/stl', 'data-hoard-title': p.name },
      el('button', { class: `item${state.project && p.id === state.project.id ? ' active' : ''}`, onclick: () => openProject(p.id) },
        el('img', { class: 'thumb', src: `/api/projects/${p.id}/picture/${best}.png`, alt: '', loading: 'lazy' }),
        el('span', { class: 'name', text: p.name }), el('span', { class: `tag${best !== 'before' ? ' done' : ''}`, text: done })),
      el('button', { class: 'btn small danger', title: 'Borrar el proyecto (el modelo de origen no se toca)', onclick: () => removeProject(p) }, '×')));
  }
}

async function removeProject(p) {
  if (!await confirmBox('Borrar el proyecto', `Se borran «${p.name}» y sus resultados. El modelo de origen no se toca.`, 'Borrar', true)) return;
  try {
    await call('project_delete', { project_id: p.id });
    if (state.project && state.project.id === p.id) setProject(null);
    await loadProjects(); await loadLibrary();
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ family navigation
let navigation = 0;
const related = $('related');
related.lang = lang;

function setRoute(hash) {
  if (location.hash !== hash) history.replaceState(null, '', hash || location.pathname + location.search);
}

function drawRelated(p) {
  $('related-card').hidden = !p;
  drawWho(p);
  $('jump-related').hidden = !p;
  related.toggleAttribute('data-private', !p || !!(p.private || p.archived || p.job));
  if (p?.addresses?.project) related.setAttribute('uri', p.addresses.project);
  else related.removeAttribute('uri');
}

function addressIssue(route, message, retry = false) {
  $('empty').hidden = true;
  $('address-message').textContent = t(message);
  const action = $('address-action');
  action.textContent = t(retry ? 'Reintentar' : route.kind === 'source' ? 'Volver a la biblioteca' : 'Ver proyectos');
  action.onclick = () => {
    if (retry) { followRoute(route); return; }
    $('address-notice').hidden = true;
    $('empty').hidden = !!state.project;
    setRoute(state.project ? `#/project/${state.project.id}` : '');
    selectTab(route.kind === 'source' ? 'library' : 'projects', true);
  };
  $('address-notice').hidden = false;
  arrive($('address-notice'));
}

async function openProject(id, route = null) {
  const version = ++navigation;
  let p;
  try {
    p = await call('project_get', { project_id: id });
  } catch (error) {
    if (version !== navigation) return;
    if (!route) { fail(error); return; }
    setProject(null, false, route);
    const missing = error.status === 404;
    addressIssue(route, missing ? 'Este elemento ya no está' : 'No se pudo abrir el elemento.', !missing);
    return;
  }
  if (version !== navigation) return;
  setProject(p, false, route);
  if (!route) return;
  if (route.kind === 'result') {
    if (!Object.hasOwn(p.addresses.results, route.item)) {
      addressIssue(route, 'Este elemento ya no está');
      return;
    }
    const split = route.item === 'split';
    arrive($(split ? 'print-card' : 'viewport'), `${p.name} · ${split ? t('Piezas') : t(WHY[route.item])}`);
  } else if (route.kind === 'material') {
    const name = Object.keys(p.addresses.materials).find((key) => p.addresses.materials[key].endsWith('/' + route.item));
    if (name === undefined) addressIssue(route, 'Este elemento ya no está');
    else openMaterial(name, true);
  } else arrive($('studio'), p.name);
}

async function followRoute(route) {
  if (['project', 'result', 'material'].includes(route.kind)) return openProject(route.id, route);
  const version = ++navigation;
  setProject(null, false, route);
  if (route.kind !== 'source') {
    addressIssue(route, 'No hay enlace al sitio exacto.');
    return;
  }
  try {
    const library = await call('library_scan', { limit: 400 });
    if (version !== navigation) return;
    let entry = library.entries.find((e) => e.id === route.id);
    if (!entry) {
      const match = await call('library_scan', { entry_id: route.id, refresh: true, limit: 1 });
      if (version !== navigation) return;
      entry = match.entries[0];
      if (entry) library.entries.unshift(entry);
    }
    state.library = library;
    drawLibrary();
    if (!entry) { addressIssue(route, 'Este elemento ya no está'); return; }
    $('lib-search').value = '';
    selectTab('library');
    drawLibrary();
    arrive($('lib-list').querySelector(`[data-source-id="${route.id}"]`), entry.name);
  } catch {
    if (version === navigation) addressIssue(route, 'No se pudo abrir el elemento.', true);
  }
}
window.addEventListener('hashchange', () => {
  const route = readRoute(location.hash);
  if (route) followRoute(route);
  else { navigation += 1; setProject(null); }
});

// ------------------------------------------------------------------ the open project
function setProject(p, keepView = false, route = null) {
  const changed = !state.project || !p || state.project.id !== p.id;
  if (changed) $('publish-memory-status').textContent = '';
  state.project = p;
  store('project', p ? p.id : '');
  if (!route && !keepView) setRoute(p ? `#/project/${p.id}` : '');
  $('address-notice').hidden = true;
  $('mesh-notice').hidden = true;
  drawRelated(p);
  $('right').hidden = !p;
  $('empty').hidden = !!p;
  $('project-heading').hidden = !p;
  $('project-title').textContent = p ? p.name : '';
  $('inspect-mesh').hidden = !p;
  const scan = p?.source?.scan_handoff;
  $('scan-source').hidden = !scan;
  $('scan-source').textContent = scan ? `${t('Modelo de origen')} · ${scan.file.uri}` : '';
  $('variant-origin').hidden = !p?.variant_of;
  if (p?.variant_of) $('variant-origin').href = `#/project/${p.variant_of}`;
  if (!p) {
    meshRequest?.abort();
    $('loading').hidden = true;
    $('wire-box').hidden = true;
    state.loaded = '';
    view.clear();
    $('view-info').textContent = '';
    relief.follow();
    drawResult();
    refreshButtons();
    return;
  }
  if (changed) {
    view.clear();
    state.loaded = '';
    $('wire-box').hidden = true;
    $('view-info').textContent = '';
  }
  const r = p.results || {};
  if (changed && !keepView) state.which = r.remodel ? 'remodel' : (r.closed ? 'closed' : (r.sculpt ? 'sculpt' : 'before'));
  if (!r[state.which] && !['before', 'relief'].includes(state.which)) state.which = r.remodel ? 'remodel' : (r.sculpt ? 'sculpt' : 'before');
  if (route?.kind === 'result' && Object.hasOwn(r, route.item) && route.item !== 'split') state.which = route.item;
  const s = p.settings;
  $('s-size').value = s.size_mm; $('s-edge').value = s.min_edge_mm; $('s-ground').checked = !!s.ground; $('s-base').value = s.base_mm;
  $('s-plinth').value = s.plinth || 'none';
  $('plinth-detail').hidden = $('s-plinth').value === 'none';
  $('s-plinth-name').value = s.plinth_name || '';
  $('s-plinth-socket').value = s.plinth_socket_mm ?? 0;
  $('s-plinth-depth').value = s.plinth_socket_depth_mm ?? 1.2;
  const faces = $('s-faces');
  if (![...faces.options].some((o) => +o.value === +s.max_faces)) faces.append(el('option', { value: s.max_faces, text: `${nf.format(s.max_faces)}` }));
  faces.value = s.max_faces;
  if (changed) relief.follow();
  relief.draw();
  drawMaterials();
  drawPieces();
  drawDirector();
  drawResult();
  refreshButtons();
  loadMesh(!changed);
  drawProjects();
  drawLibrary();
  if (p.job) watchJob(p.job.id);
  view.resize();
}

function refreshButtons() {
  const p = state.project, r = p ? (p.results || {}) : {}, busy = !!state.poll;
  for (const b of $('view-seg').children) {
    const w = b.dataset.which;
    b.disabled = !p || (!['before', 'relief'].includes(w) && !r[w]);
    b.classList.toggle('active', w === state.which);
  }
  $('btn-sculpt').disabled = !p || busy;
  $('btn-direct').disabled = !p || busy;
  $('btn-remodel').disabled = !p || busy;
  $('btn-remodel-ai').disabled = !p || busy;
  $('btn-remodel').textContent = t(r.remodel ? 'Volver a remodelar' : 'Remodelar');
  const rm = state.which === 'remodel';
  const asset = state.which === 'asset';
  $('btn-download').textContent = t(rm ? 'Descargar .blend' : (asset ? 'Descargar .glb' : 'Descargar STL'));
  $('btn-download-obj').hidden = !rm;
  $('btn-sculpt').textContent = t(r.sculpt ? 'Volver a esculpir' : 'Esculpir');
  $('btn-close').disabled = !p || busy || !r.sculpt;
  $('btn-asset').disabled = !p || busy || !r.sculpt;
  $('btn-asset').textContent = t(r.asset ? 'Rehacer asset' : 'Preparar asset');
  drawAssetFiles(p, r);
  const cut = new URLSearchParams(location.search);
  if (p) cut.set('project', p.id);
  $('btn-cut').href = `/cut.html${cut.size ? `?${cut}` : ''}`;
  $('print-card').hidden = !p || !r.sculpt;
  $('btn-split').disabled = busy || !r.closed?.watertight;
  $('print-pieces').hidden = !r.split;
  if (p && r.sculpt) {
    const url = `/api/projects/${p.id}/print/`;
    $('download-color-3mf').href = url + 'sculpt.3mf';
    $('download-piece-a').href = url + 'piece-a.stl';
    $('download-piece-b').href = url + 'piece-b.stl';
    $('download-pieces-3mf').href = url + 'pieces.3mf';
  }
  $('btn-download').disabled = !p || !(rm ? r.remodel : (asset ? r.asset?.files?.includes('asset.glb') : r.sculpt));
  $('btn-export').disabled = !p || !(r.sculpt || r.remodel);
}

function drawResult() {
  const p = state.project, bar = $('resultbar');
  bar.replaceChildren();
  $('copy-result-address').hidden = !p?.addresses?.results[state.which];
  $('send-result').hidden = !p?.results?.[state.which];
  const sent = Object.values(p?.family_exports?.[state.which] || {})
    .concat(Object.values(p?.family_exports?.split || {}));
  $('sent-results').replaceChildren(...sent.map((file) => el('a', { class: 'btn small', href: file.uri,
    'data-hoard-uri': file.uri, title: file.name, text: t('Abrir archivo enviado') })));
  if (!p) return;
  const src = p.source;
  const triangleCount = (n) => t('${n} triángulos', { n: nf.format(n) });
  const measurements = (values, unit) => el('span', {}, t('Medidas') + ': ',
    el('b', { text: `${values.map((v) => nf.format(v)).join(' × ')} ${unit}` }));
  bar.append(el('span', {}, t('Origen') + ': ', el('b', { text: triangleCount(src.triangles) }), ` · ${src.format.toUpperCase()}`));
  if (state.which === 'remodel' && (p.results || {}).remodel) {
    const m = p.results.remodel;
    bar.append(el('span', {}, t('Remodelado') + ': ', el('b', { text: `${nf.format(m.quads)} quads` }),
      ` · ${triangleCount(m.tris)} · ${nf.format(m.ngons)} n-gons · ${t('${n} vértices', { n: nf.format(m.verts) })}`));
    bar.append(el('span', { text: t('${objects} objetos de ${pieces} piezas', m) }));
    if (m.completed_sides) bar.append(el('span', { text: t(m.completed_sides === 1 ? 'Un lado completado' : '${n} lados completados', { n: m.completed_sides }) }));
    bar.append(measurements(m.size_mm, 'mm'));
    bar.append(el('span', { text: `${m.seconds} s` }));
    return;
  }
  if (state.which === 'asset' && (p.results || {}).asset) {
    const a = p.results.asset;
    bar.append(el('span', {}, t('Asset de juego') + ': ', el('b', { text: triangleCount(a.triangles) }),
      a.low_quads ? ` · ${nf.format(a.low_quads)} quads` : '', ` · ${a.method === 'quadriflow' ? 'QuadriFlow' : t('decimación')}`));
    bar.append(measurements(a.size_m, 'm'));
    bar.append(el('span', { text: t('Mapas de ${px} px · Ocupación UV: ${coverage} %', { px: a.spec.texture_px, coverage: Math.round(a.uv_coverage * 100) }) }));
    for (const note of a.notes || []) bar.append(el('span', { class: 'warn', text: note }));
    bar.append(el('span', { text: `${a.seconds} s` }));
    return;
  }
  const shown = ['before', 'relief'].includes(state.which) ? 'sculpt' : state.which;
  const r = (p.results || {})[shown];
  if (!r) { bar.append(el('span', { text: t('Sin esculpir todavía.') })); return; }
  bar.append(el('span', {}, t(WHY[shown]) + ': ',
    el('b', { text: triangleCount(r.triangles_total) })), measurements(r.size_mm, 'mm'));
  if (r.edge_mm) bar.append(el('span', { class: r.edge_mm > r.edge_asked_mm * 1.05 ? 'warn' : '' },
    t('Detalle: ${n} mm', { n: nf.format(r.edge_mm) }) + (r.edge_mm > r.edge_asked_mm * 1.05
      ? t(' (solicitado: ${n} mm)', { n: nf.format(r.edge_asked_mm) }) : '')));
  bar.append(el('span', { class: r.open_edges ? 'warn' : 'ok', text: r.open_edges
    ? t('${n} bordes abiertos', { n: nf.format(r.open_edges) }) : t('Malla cerrada') }));
  if (r.crowns?.crowns) {
    const loose = r.crowns.items.filter((c) => !c.held).length;
    bar.append(el('span', { class: r.crowns.closed ? 'ok' : 'warn', text: t(r.crowns.crowns === 1 ? '1 copa con volumen · ${v} mm³' : '${n} copas con volumen · ${v} mm³', { n: nf.format(r.crowns.crowns), v: nf.format(Math.round(r.crowns.volume_mm3)) }) }));
    if (loose) bar.append(el('span', { class: 'warn', text: t('${n} copas sin nada que las sujete', { n: nf.format(loose) }) }));
  }
  if (r.cavities_filled) bar.append(el('span', { text: t(r.cavities_filled === 1
    ? 'Una cavidad rellenada' : '${n} cavidades rellenadas', { n: nf.format(r.cavities_filled) }) }));
  bar.append(el('span', { text: `${human(r.file_bytes)} · ${r.seconds} s` }));
}

async function drawPieces() {
  const p = state.project, list = $('piece-list');
  let plan;
  try { plan = await call('remodel_plan', { project_id: p.id }); } catch (err) { list.replaceChildren(el('div', { class: 'hint', text: err.message || 'No se pudo despiezar.' })); return; }
  if (!state.project || state.project.id !== p.id) return;
  $('piece-count').textContent = [plan.pieces === 1 ? t('1 pieza') : t('${n} piezas', { n: plan.pieces }), plan.types.length === 1 ? t('1 tipo') : t('${n} tipos', { n: plan.types.length })].join(', ');
  list.replaceChildren();
  const save = async (type, change) => { try { await call('remodel_set', { project_id: p.id, types: { [type]: change } }); drawPieces(); } catch (err) { fail(err); } };
  for (const part of plan.types) {
    const type = t('Tipo ${n}', { n: part.type });
    const kind = el('select', { class: 'input', 'aria-label': type, onchange: (ev) => save(part.type, { kind: ev.target.value }) },
      KINDS.filter(([v]) => part.allowed.includes(v)).map(([v, txt]) => el('option', { value: v, text: t(txt), selected: v === part.kind })));
    const params = el('div', { class: 'pparams' }, (PARAMS[part.kind] || []).map(([key, label, dflt]) => el('label', {}, t(label),
      el('input', { class: 'input', type: 'number', step: 'any', value: part.params[key] ?? dflt, onchange: (ev) => save(part.type, { params: { [key]: +ev.target.value } }) }))));
    const mats = Object.keys(part.materials).slice(0, 3).map((name) => name === 'sin material' ? t(name) : name).join(', ');
    list.append(el('div', { class: 'piece' },
      el('div', { class: 'phead' }, el('b', { text: type }), el('span', { text: `× ${part.count}` }), kind),
      el('div', { class: 'pmeta', text: `${part.size_mm.map((v) => nf.format(v)).join(' × ')} mm · ${t('${n} triángulos', { n: part.triangles })} · ${mats}${part.what ? ` · ${part.what}` : ''}` }),
      params));
  }
}

function drawDirector() {
  const rd = state.project.remodel_director, sd = state.project.director;
  const d = (rd && (!sd || rd.at >= sd.at)) ? rd : sd, card = $('director-card'), box = $('director-log');
  card.hidden = !d;
  if (!d) return;
  $('director-model').textContent = d.model || '';
  box.replaceChildren();
  for (const step of d.log || []) {
    if (step.types) {
      const k = Object.keys(step.types).length;
      const head = step.step === 'piezas' ? 'Lectura de las piezas' : `${step.step[0].toUpperCase()}${step.step.slice(1)}: ${step.verdict === 'redo' ? 'rehacer' : 'aceptada'}`;
      box.append(el('div', { class: 'dstep' }, el('b', { text: head }), el('div', { text: step.scene || step.notes || '' }),
        k ? el('div', { class: 'dchg', text: `${k} tipo${k === 1 ? '' : 's'} de pieza decidido${k === 1 ? '' : 's'}` }) : null));
      continue;
    }
    const n = Object.keys(step.materials || {}).length;
    const closeups = step.closeups?.length || 0;
    const head = step.step === 'materiales' ? 'Lectura de los materiales' : `${step.step[0].toUpperCase()}${step.step.slice(1)}: ${step.verdict === 'redo' ? 'rehacer' : 'aceptada'}`;
    box.append(el('div', { class: 'dstep' }, el('b', { text: head }), el('div', { text: step.scene || step.notes || '' }),
      n ? el('div', { class: 'dchg', text: `${n} material${n === 1 ? '' : 'es'} cambiado${n === 1 ? '' : 's'}: ${Object.keys(step.materials).slice(0, 6).join(', ')}${n > 6 ? '…' : ''}` }) : null,
      closeups ? el('div', { class: 'dchg', text: closeups === 1 ? 'Pidió un primer plano' : `Pidió ${closeups} primeros planos` }) : null));
  }
}

async function startRemodelDirect() {
  const field = wishField('Opcional: qué quieres (celosías en los pisos altos, puerta en el frente, columnas estriadas…)');
  const r = await modal({ title: 'Remodelar con IA', body: [
    el('p', { text: 'El modelo mira cada tipo de pieza del original y sus texturas, decide qué es y con qué parámetros se reconstruye, mira la construcción junto al original y la corrige. Sus decisiones sustituyen a las del panel Piezas.' }), ...field.nodes],
    buttons: [{ label: 'Cancelar', value: null }, { label: 'Empezar', value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try {
    watchJob((await call('remodel_start', { project_id: state.project.id, direct: true, wish: field.wish.value })).id);
    if (field.who) await linkCharacter(state.project, field.who);
  } catch (err) { fail(err); }
}

async function startDirect() {
  const field = wishField('Opcional: qué quieres de este esculpido (piedra más gastada, suelo liso, tejas muy marcadas…)');
  const r = await modal({ title: 'Dirigir con IA', body: [
    el('p', { text: 'El modelo mira cada material, decide receta, profundidad, recortes y detalle añadido, esculpe una prueba, la mira junto al original y la rehace mientras no le convenza. Después hace el esculpido final. Sus decisiones sustituyen a las recetas actuales.' }), ...field.nodes],
    buttons: [{ label: 'Cancelar', value: null }, { label: 'Empezar', value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try {
    await flushSettings();
    watchJob((await call('direct_start', { project_id: state.project.id, wish: field.wish.value })).id);
    if (field.who) await linkCharacter(state.project, field.who);
  } catch (err) { fail(err); }
}

function drawMaterials() {
  const p = state.project, list = $('mat-list');
  const mats = Object.entries(p.materials).sort((a, b) => b[1].share - a[1].share);
  $('mat-count').textContent = `${mats.length}`;
  list.replaceChildren();
  for (const [name, m] of mats) {
    const recipe = el('select', { class: 'input', 'aria-label': `Receta de ${name}`, onchange: (ev) => saveMaterial(name, { recipe: ev.target.value }) },
      RECIPES.map(([v, label]) => el('option', { value: v, text: t(label), selected: v === m.recipe })));
    const depth = el('input', { class: 'input', type: 'number', min: '0', max: '20', step: '0.1', value: m.depth_mm, title: 'Profundidad del relieve (mm)',
      'aria-label': `Profundidad de ${name}`, onchange: (ev) => saveMaterial(name, { depth_mm: +ev.target.value }) });
    const cut = m.transparent > 0.01 && m.transparent < 0.99 ? el('label', { class: 'check', title: 'Quitar lo que la textura deja transparente (vallas, hojas, barandillas) y dar grosor al resto' },
      el('input', { type: 'checkbox', checked: !!m.cutout, onchange: (ev) => saveMaterial(name, { cutout: ev.target.checked }) }), el('span', { text: 'Recortar por transparencia' })) : null;
    const e = m.enrich || null;
    const ePat = el('select', { class: 'input', title: 'Detalle esculpido que la textura no trae', 'aria-label': `Detalle añadido de ${name}` },
      PATTERNS.map(([v, label]) => el('option', { value: v, text: t(label), selected: v === (e ? e.pattern : '') })));
    const eSize = el('input', { class: 'input', type: 'number', min: '0.3', max: '60', step: '0.5', value: e ? e.size_mm : 2, title: 'Tamaño de cada piedra, hilada o tabla (mm)', disabled: !e });
    const eDepth = el('input', { class: 'input', type: 'number', min: '0', max: '10', step: '0.1', value: e ? e.depth_mm : 0.3, title: 'Profundidad del detalle (mm)', disabled: !e });
    const saveEnrich = () => saveMaterial(name, ePat.value ? { enrich: { pattern: ePat.value, size_mm: +eSize.value || 2, depth_mm: +eDepth.value || 0.3 } } : { no_enrich: true });
    for (const n of [ePat, eSize, eDepth]) n.addEventListener('change', saveEnrich);
    const tex = m.texture[0] ? `${m.texture[0]}×${m.texture[1]}` : t('sin textura');
    list.append(el('div', { class: `mat${m.recipe === 'drop' ? ' dropped' : ''}` },
      el('button', { class: 'pic', title: 'Ver textura, normales y mapa de alturas', onclick: () => openMaterial(name) },
        el('img', { class: 'thumb', src: `/api/projects/${p.id}/materials/thumb?name=${encodeURIComponent(name)}`, alt: '', loading: 'lazy' })),
      el('div', {},
        el('div', { class: 'mname', text: name === 'sin material' ? t(name) : name, title: name }),
        m.what ? el('div', { class: 'mwhat', text: m.what, title: m.what }) : null,
        el('div', { class: 'mmeta', text: `${nf.format(m.share * 100)} % · ${tex}${m.normal_map ? ' · ' + t('Mapa de normales') : ''}${m.why ? ` · ${t(m.why)}` : ''}` }),
        el('div', { class: 'mctl' }, recipe, depth), el('div', { class: 'menr' }, ePat, eSize, eDepth), cut)));
  }
}

async function saveMaterial(name, change) {
  try {
    let materials = { [name]: change };
    if (name === '*') {                                   // everything except what is being removed (shadows, flames)
      materials = {};
      for (const [n, m] of Object.entries(state.project.materials)) if (m.recipe !== 'drop') materials[n] = change;
    }
    await call('material_set', { project_id: state.project.id, materials });
    const p = await call('project_get', { project_id: state.project.id });
    state.project = p;
    drawMaterials();
  } catch (err) { fail(err); }
}

async function openMaterial(name, fromAddress = false) {
  const p = state.project, m = p.materials[name];
  let recipe = m.recipe;
  const img = el('img', { class: 'sheet', alt: t('Textura, mapa de normales y mapa de alturas') });
  const src = () => { img.src = `/api/projects/${p.id}/materials/sheet?name=${encodeURIComponent(name)}&recipe=${recipe}&t=${Date.now()}`; };
  const bar = el('div', { class: 'recipes' }, RECIPES.filter(([v]) => v !== 'drop').map(([v, label]) =>
    el('button', { class: 'btn small', type: 'button', onclick: () => { recipe = v; src(); } }, t(label))));
  src();
  const address = p.addresses?.materials[name];
  const copy = address && el('button', { class: 'btn small', type: 'button', onclick: () => copyAddress(address) }, t('Copiar dirección'));
  const r = await modal({ title: name, wide: true, body: [bar, img, copy,
    el('div', { class: 'legend' }, el('span', { text: t('Textura') }), el('span', { text: t('Mapa de normales') }),
      el('span', { text: t('Alturas (claro = sale, oscuro = se talla)') }))],
    buttons: [{ label: 'Cerrar', value: null }, { label: 'Usar la receta que se ve', value: 'use', kind: 'primary' }],
    onOpen: (dialog) => { if (fromAddress) arrive(dialog, name); } });
  if (r && state.project?.id === p.id) saveMaterial(name, { recipe });
}

let saveTimer = null, settingsWrite = Promise.resolve(), pendingSettings = null;
function saveSettings() {
  const p = state.project;
  if (!p) return;
  $('plinth-detail').hidden = $('s-plinth').value === 'none';
  pendingSettings = { project_id: p.id, size_mm: +$('s-size').value, min_edge_mm: +$('s-edge').value, max_faces: +$('s-faces').value,
    ground: $('s-ground').checked, base_mm: +$('s-base').value, plinth: $('s-plinth').value, plinth_name: $('s-plinth-name').value,
    plinth_socket_mm: +$('s-plinth-socket').value, plinth_socket_depth_mm: +$('s-plinth-depth').value || 1.2 };
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => flushSettings().catch(fail), 350);
}

function flushSettings() {
  if (!pendingSettings) return settingsWrite;
  const args = pendingSettings;
  pendingSettings = null;
  clearTimeout(saveTimer);
  settingsWrite = settingsWrite.catch(() => {}).then(async () => {
    const np = await call('project_set', args);
    if (state.project?.id !== np.id) return;
    const before = state.project.settings.size_mm;
    state.project = np;
    if (np.settings.size_mm !== before && state.which === 'before') loadMesh(true);
  });
  return settingsWrite;
}

// ------------------------------------------------------------------ jobs
function watchJob(id) {
  clearInterval(state.poll);
  $('job').hidden = false;
  const cancel = $('job-cancel');
  cancel.hidden = true;
  let cancelling = false;
  cancel.onclick = async () => {
    cancelling = true;
    cancel.disabled = true;
    try {
      await call('job_cancel', { job_id: id });
    } catch (err) {
      fail(err);
    } finally {
      cancelling = false;
    }
  };
  const tick = async () => {
    let j;
    try { j = await call('job_status', { job_id: id }); } catch (err) { clearInterval(state.poll); state.poll = null; $('job').hidden = true; refreshButtons(); return; }
    const names = { asset: 'Preparando el asset', close: 'Cerrando', split: 'Partiendo', direct: 'Dirigiendo', remodel: 'Remodelando', remodel_direct: 'Remodelando', sculpt: 'Esculpiendo' };
    $('job-stage').textContent = `${names[j.kind]} · ${j.stage}`;
    $('job-fill').style.width = `${Math.round(j.progress * 100)}%`;
    cancel.hidden = !j.cancellable && !j.cancel_requested;
    cancel.disabled = cancelling || !j.cancellable;
    cancel.textContent = j.cancel_requested ? 'Cancelando…' : 'Cancelar trabajo';
    if (['done', 'error', 'cancelled'].includes(j.state)) {
      clearInterval(state.poll); state.poll = null; $('job').hidden = true;
      if (j.state === 'error') toast(j.error, 'err', 12000);
      else if (j.state === 'cancelled') toast('Trabajo cancelado.');
      else if (j.kind === 'split') toast('Las piezas están listas para descargar.', 'ok');
      else if (j.kind === 'asset') toast('Asset de juego listo.', 'ok');
      else toast(j.kind === 'close' ? 'Sólido cerrado listo.' : (j.kind.startsWith('remodel') ? 'Remodelado listo.' : 'Esculpido listo.'), 'ok');
      if (state.project && state.project.id === j.project_id) {
        const p = await call('project_get', { project_id: j.project_id });
        if (j.state === 'done' && j.kind !== 'split') state.which = j.kind === 'close' ? 'closed' : (j.kind === 'asset' ? 'asset' : (j.kind.startsWith('remodel') ? 'remodel' : 'sculpt'));
        setProject(p, true);
      }
      loadProjects();
    }
  };
  state.poll = setInterval(tick, 1000);
  refreshButtons();
  tick();
}

async function startJob(tool, options = {}) {
  try {
    await flushSettings();
    const j = await call(tool, { project_id: state.project.id, ...options });
    watchJob(j.id);
  } catch (err) { fail(err); }
}

function compareAsset(project, asset) {
  const q = asset.quality;
  const mm = (value) => value.toLocaleString(lang, { maximumFractionDigits: 5 }) + ' mm';
  const source = asset.source === 'closed' ? t('Sólido cerrado') : t('Esculpido');
  const metrics = (direction, row) => el('div', { class: 'surface-reading' },
    el('strong', { text: direction }), el('span', { text: t('Media') + ' · ' + mm(row.mean_mm) }),
    el('span', { text: 'P95 · ' + mm(row.p95_mm) }),
    el('span', { text: t('Máximo') + ' · ' + mm(row.max_mm) }),
    el('small', { text: t('Muestras') + ' · ' + nf.format(row.samples) }),
    el('small', { text: t('Pico X, Y, Z') + ' · ' + row.peak_xyz_mm.map(mm).join(' / ') }));
  const title = t('Comparar superficies');
  const url = '/api/projects/' + project.id + '/asset/asset_quality.png';
  const axes = q.delta_mm.map((v, i) => 'XYZ'[i] + ' ' + (v > 0 ? '+' : '') + mm(v));
  const uv = q.uv;
  const content = el('div', { class: 'surface-report' },
    el('div', { class: 'surface-data' },
      el('strong', { text: 'A · ' + source + '   /   B · ' + t('Malla ligera') }),
      el('p', { text: t('Distancia a la superficie más cercana antes de hornear y escalar. Las muestras pueden omitir detalles pequeños.') }),
      metrics('A → B', q.high_to_low), metrics('B → A', q.low_to_high),
      el('strong', { text: t('Cambio de tamaño') }), el('p', { text: axes.join(' · ') }),
      el('strong', { text: 'UV · ' + nf.format(uv.triangles) + ' ' + t('triángulos') }),
      el('span', { class: uv.outside || uv.degenerate || uv.invalid ? 'surface-warn' : '',
        text: t('Fuera') + ' ' + uv.outside + ' · ' + t('Sin área') + ' ' + uv.degenerate + ' · ' + t('Inválidos') + ' ' + uv.invalid }),
      el('a', { class: 'btn small', href: url, text: t('Descargar mapa PNG') })),
    el('img', { class: 'sheet', src: url, alt: t('Distancias en tres proyecciones. Los círculos marcan los máximos.') }));
  return modal({ title, body: content, wide: true });
}

function drawAssetFiles(p, r) {
  const card = $('asset-card');
  card.hidden = !p || !r.asset;
  if (card.hidden) return;
  const labels = { 'asset.glb': 'glTF (.glb)', 'asset.fbx': 'FBX', 'asset_normal.png': 'Mapa de normales', 'asset_ao.png': 'Mapa de oclusión' };
  $('asset-files').replaceChildren(...(r.asset.files || []).filter((name) => Object.hasOwn(labels, name)).map((name) =>
    el('a', { class: 'btn small', href: `/api/projects/${p.id}/asset/${encodeURIComponent(name)}`, text: t(labels[name]) })));
  if (r.asset.quality) $('asset-files').prepend(el('button', { type: 'button', class: 'btn small',
    text: t('Comparar superficies'), onclick: () => compareAsset(p, r.asset) }));
}

async function startAsset() {
  const number = (value, min, max, step = 1) => el('input', { class: 'input', type: 'number', value, min, max, step });
  const select = (options, value) => el('select', { class: 'input' }, options.map(([v, text]) => el('option', { value: v, text, selected: v === value })));
  const source = select([['auto', 'El sólido cerrado si existe, si no el esculpido'], ['closed', 'Sólido cerrado'], ['sculpt', 'Esculpido']], 'auto');
  const method = select([['quadriflow', 'QuadriFlow (quads limpios)'], ['decimate', 'Decimación (triángulos)']], 'quadriflow');
  const faces = number(5000, 100, 500000, 100), size = number(1, 0.01, 10000, 'any');
  const texture = select([['512', '512 px'], ['1024', '1024 px'], ['2048', '2048 px'], ['4096', '4096 px']], '1024');
  const samples = number(32, 1, 512), glb = el('input', { type: 'checkbox', checked: true }), fbx = el('input', { type: 'checkbox', checked: true });
  const field = (text, input) => el('label', { class: 'field' }, el('span', { text }), input);
  const check = (text, input) => el('label', { class: 'check' }, input, el('span', { text }));
  const ok = await modal({ title: 'Preparar asset de juego', body: [
    field('Malla de origen', source), field('Retopología', method), field('Caras de la malla ligera', faces),
    field('Tamaño del lado mayor (m)', size), field('Resolución de los mapas', texture), field('Muestras de oclusión', samples),
    check('glTF (.glb)', glb), check('FBX', fbx)],
    buttons: [{ label: 'Cancelar', value: null }, { label: 'Preparar', value: true, kind: 'primary' }] });
  if (!ok) return;
  const formats = [glb.checked && 'glb', fbx.checked && 'fbx'].filter(Boolean);
  if (!formats.length) { toast('Elige glTF, FBX o los dos.', 'err'); return; }
  await startJob('asset_start', { source: source.value, method: method.value, target_faces: +faces.value, size_m: +size.value,
    texture_px: +texture.value, ao_samples: +samples.value, formats });
}

async function startSplit() {
  const axis = el('select', { class: 'input' }, ['X', 'Y', 'Z'].map((a) => el('option', { value: a.toLowerCase(), text: a })));
  const number = (value, min, max, step = 0.1) => el('input', { class: 'input', type: 'number', value, min, max, step });
  const position = number('', 0.1, 2000), pins = number(2, 0, 2, 1), diameter = number(4, 1, 20);
  const depth = number(3, 0.5, 15), clearance = number(0.25, 0, 2, 0.05);
  position.placeholder = 'Mitad';
  const field = (text, input) => el('label', { class: 'field' }, el('span', { text }), input);
  const ok = await modal({ title: 'Partir sólido', body: [
    field('Eje del corte', axis), field('Distancia desde el borde (mm)', position),
    field('Número de encajes', pins), field('Diámetro del encaje (mm)', diameter),
    field('Profundidad del encaje (mm)', depth), field('Holgura (mm)', clearance)],
    buttons: [{ label: 'Cancelar', value: null }, { label: 'Partir', value: true, kind: 'primary' }] });
  if (ok) await startJob('split_start', { axis: axis.value, position_mm: position.value ? +position.value : null, pins: +pins.value,
    diameter_mm: +diameter.value, depth_mm: +depth.value, clearance_mm: +clearance.value });
}

// ------------------------------------------------------------------ settings
async function openSettings() {
  let s, st;
  try { [s, st] = await Promise.all([call('settings_get'), call('status')]); } catch (err) { fail(err); return; }
  const dirs = el('textarea', { class: 'input', rows: '4', placeholder: 'Una carpeta por línea' });
  dirs.value = s.library_dirs.join('\n');
  const voxel = el('input', { class: 'input', type: 'number', min: '0.05', max: '5', step: '0.05', value: s.voxel_mm });
  const shell = el('input', { class: 'input', type: 'number', min: '0', max: '20', step: '0.1', value: s.shell_mm });
  const blender = el('input', { class: 'input', type: 'text', value: s.blender, placeholder: st.blender || 'No encuentro Blender: escribe la ruta de blender.exe' });
  const depthModel = el('input', { class: 'input', type: 'text', value: s.depth_model, placeholder: 'Carpeta de Depth Anything V2' });
  const depthPython = el('input', { class: 'input', type: 'text', value: s.depth_python, placeholder: 'Opcional si Phidias ya tiene Torch y Transformers' });
  const filament = el('select', { class: 'input' }, ['pla', 'petg', 'abs', 'asa', 'tpu', 'pa', 'pc', 'pla-cf', 'petg-cf', 'resin'].map((key) =>
    el('option', { value: key, text: { pa: 'Nylon', resin: t('Resina') }[key] || key.toUpperCase(), selected: key === s.filament })));
  const infill = el('input', { class: 'input', type: 'number', min: '0', max: '100', step: '5', value: Math.round(s.infill * 100) });
  const walls = el('input', { class: 'input', type: 'number', min: '1', max: '10', step: '1', value: s.walls });
  const r = await modal({ title: 'Ajustes', body: [
    el('label', { class: 'field' }, el('span', { text: t('Peso: filamento') }), filament),
    el('label', { class: 'field' }, el('span', { text: t('Peso: relleno (%)') }), infill),
    el('label', { class: 'field' }, el('span', { text: t('Peso: paredes') }), walls),
    el('label', {}, el('span', { text: 'Carpetas con modelos (OBJ, DAE, GLB, glTF, FBX, .blend o ZIP)' }), dirs),
    el('label', { class: 'field' }, el('span', { text: 'Cerrar malla: tamaño de vóxel (mm)' }), voxel),
    el('label', { class: 'field' }, el('span', { text: 'Cerrar malla: grosor de láminas sueltas (mm)' }), shell),
    el('label', {}, el('span', { text: `Blender${st.blender ? ' (encontrado solo)' : ''}` }), blender),
    el('label', {}, el('span', { text: 'Modelo de relieve local' }), depthModel),
    el('label', {}, el('span', { text: 'Python del modelo de relieve' }), depthPython)],
    buttons: [{ label: 'Cancelar', value: null }, { label: 'Guardar', value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try {
    await call('settings_set', { changes: { library_dirs: dirs.value.split('\n').map((x) => x.trim()).filter(Boolean),
      voxel_mm: +voxel.value, shell_mm: +shell.value, blender: blender.value.trim(),
      depth_model: depthModel.value.trim(), depth_python: depthPython.value.trim(),
      filament: filament.value, infill: +infill.value / 100, walls: +walls.value } });
    if (state.which === 'relief') relief.refresh();
    loadLibrary(true);
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ wiring
const tabs = [...document.querySelectorAll('.tab')];
function selectTab(name, focus = false) {
  for (const tab of tabs) {
    const active = tab.dataset.tab === name;
    tab.classList.toggle('active', active);
    tab.ariaSelected = String(active);
    tab.tabIndex = active ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !active;
    if (active && focus) tab.focus();
  }
  if (name === 'library' && !state.library) loadLibrary();
}
for (const tab of tabs) {
  tab.addEventListener('click', () => selectTab(tab.dataset.tab));
  tab.addEventListener('keydown', (event) => {
    const other = tab.dataset.tab === 'library' ? 'projects' : 'library';
    const name = { Home: 'library', End: 'projects', ArrowLeft: other, ArrowRight: other }[event.key];
    if (!name) return;
    event.preventDefault();
    selectTab(name, true);
  });
}
$('copy-project-address').addEventListener('click', () => copyAddress(state.project?.addresses?.project));
$('create-variant').addEventListener('click', async (event) => {
  const project = state.project;
  if (!project) return;
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = t('Creando variante…');
  try {
    await flushSettings();
    const variant = await call('project_variant', {
      project_id: project.id, name: t('${name} (variante)', { name: project.name.slice(0, 108) }),
    });
    if (state.project?.id === project.id) setProject(variant);
    loadProjects();
    toast(t('Variante creada'), 'ok');
  } catch (error) { fail(error); }
  finally {
    button.disabled = false;
    button.textContent = t('Crear variante');
  }
});
$('copy-result-address').addEventListener('click', () => copyAddress(state.project?.addresses?.results[state.which]));
linkText($('sent-results'));
async function sendResult(result, button, label) {
  const project = state.project;
  if (!project?.results?.[result]) return;
  const destination = await askText(t('Enviar a la familia'), t('Dirección del proyecto de destino'),
    store('send-destination') || '', t('Enviar'));
  if (!destination) return;
  button.disabled = true;
  button.textContent = t('Enviando…');
  try {
    const file = await call('result_send', { project_id: project.id, result, destination });
    store('send-destination', destination);
    if (state.project?.id === project.id) {
      state.project.family_exports ||= {};
      state.project.family_exports[result] ||= {};
      state.project.family_exports[result][destination] = file;
      drawResult();
    }
    toast(t('Archivo enviado'), 'ok');
  } catch (error) { fail(error); }
  finally {
    button.disabled = false;
    button.textContent = t(label);
  }
}
$('send-result').addEventListener('click', (event) => sendResult(state.which, event.currentTarget, 'Enviar a la familia'));
$('send-split').addEventListener('click', (event) => sendResult('split', event.currentTarget, 'Enviar piezas a la familia'));
$('inspect-mesh').addEventListener('click', async () => {
  const project = state.project;
  if (!project) return;
  const result = state.which === 'relief' ? 'before' : state.which;
  const output = el('div', {}, el('p', { role: 'status', text: t('Midiendo la malla…') }));
  modal({ title: `${t('Inspeccionar malla')} · ${t(WHY[result])}`, body: output });
  try {
    const report = await call('mesh_inspect', { project_id: project.id, result });
    const labels = [['vertices', 'Vértices'], ['triangles', 'Triángulos'], ['boundary_edges', 'Bordes abiertos'],
      ['nonmanifold_edges', 'Aristas con más de dos caras'], ['winding_conflicts', 'Conflictos de orientación'],
      ['degenerate_triangles', 'Triángulos degenerados']];
    output.replaceChildren(el('dl', { class: 'mesh-report' },
      el('dt', { text: t('Dimensiones X × Y × Z') }),
      el('dd', { text: report.dimensions_mm.map((n) => nf.format(n)).join(' × ') + ' mm' }),
      labels.flatMap(([key, label]) => [el('dt', { text: t(label) }), el('dd', { text: nf.format(report[key]) })])),
    el('p', { text: t('Comprueba también los apoyos y las paredes finas en el laminador.') }));
  } catch {
    output.replaceChildren(el('p', { role: 'alert', text: t('No se pudo medir la malla.') }));
  }
});
$('compare-project').addEventListener('click', async () => {
  const project = state.project;
  if (!project) return;
  const result = state.which === 'relief' ? 'before' : state.which;
  const choices = [...new Map([project, ...state.projects].map((item) => [item.id, item])).values()];
  const other = el('select', { class: 'input', 'aria-label': t('Proyecto para comparar') },
    choices.map((item) => el('option', { value: item.id, text: item.name })));
  const mesh = el('select', { class: 'input', 'aria-label': t('Vista para comparar') });
  const status = el('p', { role: 'status' });
  const output = el('div', { class: 'compare-output' });
  other.value = choices.some((item) => item.id === project.variant_of) ? project.variant_of : project.id;
  let latest = 0;
  const dimensions = (values) => values.map((value) => nf.format(value)).join(' × ') + ' mm';

  function chooseMesh() {
    const item = choices.find((entry) => entry.id === other.value);
    const kinds = Object.keys(WHY).filter((kind) => kind === 'before' || item.results[kind]);
    mesh.replaceChildren(...kinds.map((kind) => el('option', { value: kind, text: t(WHY[kind]) })));
    if (item.id !== project.id) mesh.value = kinds.at(-1);
    draw();
  }

  async function draw() {
    const version = ++latest;
    const args = { other_id: other.value, result, other_result: mesh.value };
    status.textContent = t('Comparando…');
    output.replaceChildren();
    try {
      const report = await call('project_compare', { project_id: project.id, ...args });
      if (version !== latest) return;
      const image = el('img', { class: 'sheet', alt: t('Dos mallas a la misma escala'),
        src: `/api/projects/${project.id}/compare.png?${new URLSearchParams(args)}` });
      image.addEventListener('error', () => { if (version === latest) status.textContent = t('No se pudo dibujar la comparación.'); });
      const stats = el('div', { class: 'compare-stats' }, [report.left, report.right].map((row) =>
        el('div', {}, el('strong', { text: row.name }), el('p', { text: `${t(WHY[row.result])} · ${dimensions(row.dimensions_mm)}` }))));
      const changes = Object.entries(report.material_changes);
      output.append(stats, image, el('p', { text: t('Diferencia X × Y × Z: ${dimensions}', { dimensions: dimensions(report.delta_mm) }) }));
      if (changes.length) {
        const describe = (m) => m.recipe ? `${t(RECIPES.find(([key]) => key === m.recipe)?.[1] || m.recipe)} · ${nf.format(m.depth_mm ?? 0)} mm` : '—';
        output.append(el('details', {}, el('summary', { text: t('Materiales con cambios (${n})', { n: changes.length }) }),
          el('ul', {}, changes.map(([name, pair]) => el('li', { text: `${name} · ${describe(pair.left)} → ${describe(pair.right)}` })))));
      }
      status.textContent = '';
    } catch (error) {
      if (version === latest) status.textContent = t('No se pudo comparar la malla.');
    }
  }

  other.addEventListener('change', chooseMesh);
  mesh.addEventListener('change', draw);
  modal({ title: t('Comparar mallas'), wide: true, body: [el('div', { class: 'row compare-controls' }, other, mesh), status, output] });
  chooseMesh();
});
$('jump-related').addEventListener('click', () => {
  const panel = $('related-card');
  panel.focus({ preventScroll: true });
  panel.scrollIntoView({ block: 'center' });
});
$('publish-memory').addEventListener('click', async (event) => {
  const project = state.project;
  if (!project) return;
  const button = event.currentTarget;
  const status = $('publish-memory-status');
  button.disabled = true;
  status.textContent = t('Publicando…');
  try {
    const report = await call('project_publish_memory', { project_id: project.id });
    if (state.project?.id !== project.id) return;
    status.textContent = [
      report.published.length && t('Publicados: ${n}', { n: report.published.length }),
      report.queued.length && t('Pendientes de enviar: ${n}', { n: report.queued.length }),
      report.failed.length && t('Con error: ${n}', { n: report.failed.length }),
    ].filter(Boolean).join(' · ');
  } catch {
    if (state.project?.id === project.id) status.textContent = t('No se pudo publicar el proyecto.');
  } finally { button.disabled = false; }
});
followRelated(related);
linkText($('director-log'));
$('lib-search').addEventListener('input', drawLibrary);
$('project-search').addEventListener('input', drawProjects);
$('retry-mesh').addEventListener('click', () => loadMesh(true));
$('lib-refresh').addEventListener('click', () => loadLibrary(true));
$('btn-settings').addEventListener('click', openSettings);
linkText($('scan-source'));
$('import-family-mesh').addEventListener('click', async () => {
  const input = el('input', { class: 'input', placeholder: 'hoard://atlas/file/…', required: true });
  const axis = (values, chosen) => {
    const select = el('select', { class: 'input' }, values.map(([value, name]) => el('option', { value, text: name })));
    select.value = chosen;
    return select;
  };
  const unit = axis([['mm', 'mm'], ['cm', 'cm'], ['m', 'm']], 'm');
  const up = axis(['+X', '-X', '+Y', '-Y', '+Z', '-Z'].map((value) => [value, value]), '+Y');
  const handedness = axis([['right', t('Derecha')], ['left', t('Izquierda')]], 'right');
  const label = (name, control) => el('label', { class: 'field' }, el('span', { text: t(name) }), control);
  const answer = await modal({
    title: t('Importar de la familia'),
    body: [el('label', {}, t('Dirección del archivo'), input), label('Unidad del modelo', unit),
      label('Eje vertical', up), label('Orientación de los ejes', handedness)],
    buttons: [{ label: t('Cancelar'), value: null }, { label: t('Importar'), value: 'import', kind: 'primary' }],
    onOpen: () => input.focus(),
  });
  if (!answer) return;
  const button = $('import-family-mesh');
  const version = ++navigation;
  button.disabled = true;
  button.textContent = t('Importando modelo…');
  try {
    const project = await call('import_family_mesh', { uri: input.value.trim(), unit: unit.value,
      up: up.value, handedness: handedness.value });
    if (version === navigation) setProject(project);
    loadProjects();
  } catch (error) { fail(error); }
  finally {
    button.disabled = false;
    button.textContent = t('Importar de la familia');
  }
});
$('btn-skills').addEventListener('click', () => window.open('/api/agent/skills/page', '_blank', 'noopener'));
for (const id of ['s-size', 's-edge', 's-faces', 's-ground', 's-base', 's-plinth', 's-plinth-name', 's-plinth-socket', 's-plinth-depth']) $(id).addEventListener('change', saveSettings);
function see(which) {
  if (which !== 'relief') relief.stopPicking();
  state.which = which;
  $('address-notice').hidden = true;
  const id = state.project.id;
  setRoute(['before', 'relief'].includes(which) ? `#/project/${id}` : `#/project/${id}/result/${which}`);
  refreshButtons();
  drawResult();
  return loadMesh(true);
}
for (const b of $('view-seg').children) b.addEventListener('click', () => see(b.dataset.which));
async function reloadProject() {
  const id = state.project?.id;
  if (!id) return;
  try {
    const p = await call('project_get', { project_id: id });
    if (state.project?.id === id) setProject(p, true);
    loadProjects();
  } catch (error) { fail(error); }
}

// ------------------------------------------------------------------ opening files from this computer, by hand or dropped
async function openFile(file) {
  const button = $('btn-open');
  button.disabled = true;
  button.textContent = t('Abriendo…');
  try {
    const { path } = await api(`/api/upload?name=${encodeURIComponent(file.name)}`, { method: 'POST', raw: file });
    const version = ++navigation;
    const p = await call('project_create', { source: path });
    if (version === navigation) setProject(p);
    loadProjects();
  } catch (error) { fail(error); }
  finally {
    button.disabled = false;
    button.textContent = t('Abrir un archivo');
  }
}
$('btn-open').addEventListener('click', () => $('open-file').click());
$('open-file').addEventListener('change', () => { const file = $('open-file').files[0]; $('open-file').value = ''; if (file) openFile(file); });
$('studio').addEventListener('dragover', (e) => { if ([...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
$('studio').addEventListener('drop', (e) => {
  const file = e.dataTransfer.files[0];
  if (!file) return;
  e.preventDefault();
  if (!/\.(png|jpe?g|webp)$/i.test(file.name) && !file.type.startsWith('image/')) openFile(file);
  else if (state.project) relief.stamp(file, { spot: view.pick(e) });
  else toast(t('Abre antes una pieza.'), 'err');
});
for (const id of ['go-cut', 'go-scan']) $(id).href += location.search;
$('btn-sculpt').addEventListener('click', () => startJob('sculpt_start'));
$('btn-direct').addEventListener('click', startDirect);
$('btn-remodel').addEventListener('click', () => startJob('remodel_start'));
$('btn-remodel-ai').addEventListener('click', startRemodelDirect);
$('wire').addEventListener('change', (ev) => view.showEdges(ev.target.checked));
$('btn-download-obj').addEventListener('click', () => { window.location.href = `/api/projects/${state.project.id}/download/remodel.obj`; });
$('btn-close').addEventListener('click', () => startJob('close_start', { fill_interior: $('close-fill-interior').checked }));
$('btn-split').addEventListener('click', startSplit);
$('btn-asset').addEventListener('click', startAsset);
$('btn-download').addEventListener('click', () => {
  if (state.which === 'remodel') { window.location.href = `/api/projects/${state.project.id}/download/remodel.blend`; return; }
  if (state.which === 'asset') { window.location.href = `/api/projects/${state.project.id}/asset/asset.glb`; return; }
  const which = state.which === 'closed' ? 'closed' : 'sculpt';
  window.location.href = `/api/projects/${state.project.id}/download/${which}.stl`;
});
$('btn-export').addEventListener('click', async () => {
  try {
    const r = await call('result_export', { project_id: state.project.id, result: state.which === 'remodel' ? 'remodel' : (state.which === 'asset' ? 'asset' : (state.which === 'closed' ? 'closed' : 'sculpt')) });
    toast(`Guardado en ${r.path}`, 'ok', 9000);
  } catch (err) { fail(err); }
});
$('bulk-recipe').addEventListener('change', async (ev) => {
  if (!ev.target.value || !state.project) return;
  await saveMaterial('*', { recipe: ev.target.value });
  ev.target.value = '';
});
$('bulk-depth').addEventListener('change', async (ev) => {
  if (ev.target.value === '' || !state.project) return;
  await saveMaterial('*', { depth_mm: +ev.target.value });
  ev.target.value = '';
});

(async function boot() {
  const route = readRoute(location.hash);
  if (route) {
    await followRoute(route);
    if (route.kind !== 'source') selectTab('projects');
    loadProjects();
    return;
  }
  loadLibrary();
  await loadProjects();
  const last = !state.project && !location.hash && store('project');
  if (last && state.projects.some((p) => p.id === last)) openProject(last);
})();
