// The 3-D view: the part on its bed with its measures, what goes out and in over it, and the faces picked.
import * as THREE from 'three';
import { OrbitControls } from '/vendor/three/OrbitControls.js';
import { t } from '/i18n.js';

const token = (name) => new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888');
const VIEWS = { iso: [0.62, -0.62, 0.48], front: [0, -1, 0.0001], top: [0, -0.0001, 1], side: [1, 0, 0.0001] };

export function createView(host, svg) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100000);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x3a3833, 1.15));
  const key = new THREE.DirectionalLight(0xffffff, 2.1);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.radius = 5;
  scene.add(key, key.target);
  const back = new THREE.DirectionalLight(0xffffff, 0.45);
  scene.add(back);
  const plain = new THREE.MeshStandardMaterial({ roughness: 0.84, metalness: 0, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  // A sculpted surface is seen smooth and an edge stays an edge: the shared normal counts only among small triangles and close to that of their own.
  plain.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader.replace('#include <common>', '#include <common>\nattribute float fine; varying float vFine;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvFine = fine;');
    shader.fragmentShader = shader.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vFine;').replace('#include <normal_fragment_begin>', `#include <normal_fragment_begin>
    { vec3 plane = normalize(cross(dFdx(vViewPosition), dFdy(vViewPosition))); float close = dot(plane, normal); if (close < 0.0) { plane = -plane; close = -close; }
      normal = normalize(mix(plane, normal, step(0.999, vFine) * smoothstep(0.78, 0.92, close))); nonPerturbedNormal = normal; }`);
  };
  const tinted = plain.clone();
  tinted.onBeforeCompile = plain.onBeforeCompile;
  tinted.vertexColors = true;
  const marked = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.42, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  const lineMat = new THREE.LineBasicMaterial({ color: 0x2a2520, transparent: true, opacity: 0.75 });
  const bedMat = new THREE.ShadowMaterial({ depthWrite: false });
  const bed = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), bedMat);
  bed.receiveShadow = true;
  bed.visible = false;
  scene.add(bed);
  let mesh = null, lines = null, over = null, source = null, box = null, radius = 1, dirty = true, dims = true;

  function theme() {
    plain.color.set(token('--pieza')); tinted.color.set(0xffffff); marked.color.copy(token('--hoard-acento'));
    bedMat.opacity = document.documentElement.dataset.theme === 'light' ? 0.16 : 0.34;
    dirty = true;
  }
  theme();
  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    if (w < 700) camera.setViewOffset(w, h, 0, 22, w, h); else camera.clearViewOffset();       // the bar of views is under the part
    camera.updateProjectionMatrix();
    dirty = true;
  }
  new ResizeObserver(resize).observe(host);
  controls.addEventListener('change', () => { dirty = true; });
  (function loop() {
    requestAnimationFrame(loop);
    if (!controls.update() && !dirty) return;
    renderer.render(scene, camera);
    draw();
    dirty = false;
  })();

  const parse = (buffer, withDelta) => {
    const head = new Uint32Array(buffer, 0, 2), at = 8 + head[0] * 12;
    return { points: new Float32Array(buffer, 8, head[0] * 3), index: new Uint32Array(buffer, at, head[1] * 3),
      delta: withDelta ? new Float32Array(buffer, at + head[1] * 12, head[0]) : null };
  };

  /** 1 on the points whose triangles are all small, 0 where a large flat face begins. */
  function fineness({ points, index }, limit) {
    const out = new Float32Array(points.length / 3).fill(1), far = limit * limit;
    for (let i = 0; i < index.length; i += 3) for (let k = 0; k < 3; k++) {
      const a = index[i + k] * 3, b = index[i + (k + 1) % 3] * 3, x = points[a] - points[b], y = points[a + 1] - points[b + 1], z = points[a + 2] - points[b + 2];
      if (x * x + y * y + z * z > far) { out[index[i]] = out[index[i + 1]] = out[index[i + 2]] = 0; break; }
    }
    return out;
  }

  /** `delta` true: the buffer brings how far each point goes; `tint` false shows the part as it would be. */
  function show(buffer, { keep = false, delta = false, tint = true } = {}) {
    const data = parse(buffer, delta);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(data.points, 3));
    geo.setIndex(new THREE.BufferAttribute(data.index, 1));
    geo.computeBoundingBox();
    geo.computeVertexNormals();
    geo.setAttribute('fine', new THREE.BufferAttribute(fineness(data, geo.boundingBox.getSize(new THREE.Vector3()).length() / 60), 1));
    if (data.delta) paint(geo, data.delta);
    if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); }
    mesh = new THREE.Mesh(geo, data.delta && tint ? tinted : plain);
    mesh.castShadow = true;
    scene.add(mesh);
    box = geo.boundingBox.clone();
    const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
    radius = Math.max(size.length() / 2, 1e-3);
    if (!keep) look('iso');
    key.position.set(centre.x - radius * 1.6, centre.y - radius * 1.9, box.min.z + radius * 4);
    key.target.position.copy(centre);
    back.position.set(centre.x + radius * 2, centre.y + radius * 1.5, centre.z + radius);
    Object.assign(key.shadow.camera, { left: -radius * 1.8, right: radius * 1.8, top: radius * 1.8, bottom: -radius * 1.8, near: radius / 10, far: radius * 12 });
    key.shadow.camera.updateProjectionMatrix();
    key.shadow.normalBias = radius / 250;
    bed.visible = true;
    bed.scale.set(radius * 12, radius * 12, 1);
    bed.position.set(centre.x, centre.y, box.min.z - radius * 0.002);
    dirty = true;
    return { points: data.points.length / 3, triangles: data.index.length / 3 };
  }

  function paint(geo, delta) {
    let top = 1e-6;
    for (const d of delta) top = Math.max(top, Math.abs(d));
    const still = token('--pieza'), out = token('--pone'), into = token('--quita');
    const colors = new Float32Array(delta.length * 3);
    for (let i = 0; i < delta.length; i++) {
      const share = Math.min(1, Math.abs(delta[i]) / top) ** 1.4, to = delta[i] > 0 ? out : into;
      colors[i * 3] = still.r + (to.r - still.r) * share;
      colors[i * 3 + 1] = still.g + (to.g - still.g) * share;
      colors[i * 3 + 2] = still.b + (to.b - still.b) * share;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  }
  function setTint(on) { if (mesh) { mesh.material = on && mesh.geometry.getAttribute('color') ? tinted : plain; dirty = true; } }

  /** The original, kept apart: its triangles are the ones a zone is made of. */
  function setSource(buffer) { source = buffer ? parse(buffer) : null; mark(null); }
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
      over = new THREE.Mesh(geo, marked);
      over.renderOrder = 2;
      scene.add(over);
    }
    dirty = true;
  }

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
  let picking = null, down = null;
  renderer.domElement.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', (e) => {
    if (!picking || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const found = pick(e);
    if (found) picking(found);
  });
  function onPick(fn) { picking = fn; host.classList.toggle('coge', !!fn); }

  function look(name) {
    if (!box) return;
    const centre = box.getCenter(new THREE.Vector3());
    const d = radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * (host.clientWidth < 700 ? 1.22 : 1.08) * Math.max(1, 0.95 / Math.min(1, camera.aspect || 1));
    controls.target.copy(centre);
    camera.position.copy(centre).add(new THREE.Vector3(...VIEWS[name]).normalize().multiplyScalar(d));
    camera.near = d / 200; camera.far = d * 20;
    camera.updateProjectionMatrix();
    controls.update();
    dirty = true;
  }

  function setEdges(buffer) {
    if (lines) { scene.remove(lines); lines.geometry.dispose(); lines = null; }
    if (buffer) {
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(buffer, 4, new Uint32Array(buffer, 0, 1)[0] * 6), 3));
      lines = new THREE.LineSegments(geo, lineMat);
      scene.add(lines);
    }
    dirty = true;
  }
  function showEdges(on) { if (lines) { lines.visible = on; dirty = true; } }
  function clear() {
    setEdges(null); setSource(null);
    if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); mesh = null; }
    box = null; bed.visible = false; svg.replaceChildren(); dirty = true;
  }

  // The three measures of what is in sight, outside the part and on the sides that face the camera.
  const corner = (x, y, z) => new THREE.Vector3(x ? box.max.x : box.min.x, y ? box.max.y : box.min.y, z ? box.max.z : box.min.z);
  const said = (v) => `${v.toLocaleString(t('es-ES'), { maximumFractionDigits: v >= 100 ? 0 : 1 })} mm`;
  function draw() {
    svg.replaceChildren();
    if (!dims || !box) return;
    const w = host.clientWidth, h = host.clientHeight, size = box.getSize(new THREE.Vector3());
    const eye = camera.position.clone().sub(box.getCenter(new THREE.Vector3())), view = eye.clone().normalize();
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
      node('text', { x: Math.min(Math.max((x1 + x2) / 2, 28), w - 28), y: (y1 + y2) / 2 }, said(value));
    };
    add(corner(0, ny, 0), corner(1, ny, 0), new THREE.Vector3(0, ny ? 1 : -1, 0), size.x, Math.abs(view.x));
    add(corner(nx, 0, 0), corner(nx, 1, 0), new THREE.Vector3(nx ? 1 : -1, 0, 0), size.y, Math.abs(view.y));
    if (Math.abs(view.z) < 0.93) add(corner(!nx, ny, 0), corner(!nx, ny, 1), new THREE.Vector3(nx ? -1 : 1, 0, 0), size.z, Math.abs(view.z));
  }
  function setDims(on) { dims = on; dirty = true; }
  return { show, clear, resize, setEdges, showEdges, setSource, mark, pick, onPick, look, setDims, setTint, theme, sourceOf: () => source };
}
