// The 3-D view of a scan: the piece, two meshes across a curtain, or what a step moved, painted on it.
import * as THREE from 'three';
import { OrbitControls } from '/vendor/three/OrbitControls.js';

const ANGLES = { iso: [0.62, -0.62, 0.48], front: [0, -1, 0.0001], side: [1, 0, 0.0001], top: [0, -0.0001, 1] };
const css = (name) => new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888');

export function read(buffer) {
  const [points, faces, flags] = new Uint32Array(buffer, 0, 3);
  let at = 12;
  const position = new Float32Array(buffer, at, points * 3); at += points * 12;
  const index = new Uint32Array(buffer, at, faces * 3); at += faces * 12;
  const colour = flags & 1 ? new Uint8Array(buffer, at, points * 4) : null; if (colour) at += points * 4;
  const moved = flags & 2 ? new Float32Array(buffer, at, points) : null;
  return { position, index, colour, moved, points, faces };
}

export function createView(host, marks) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setScissorTest(false);
  host.prepend(renderer.domElement);
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 1e5);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  const stage = new THREE.Scene();
  stage.add(new THREE.HemisphereLight(0xffffff, 0x3a3833, 1.1));
  const key = new THREE.DirectionalLight(0xffffff, 2.2), fill = new THREE.DirectionalLight(0xffffff, 0.5);
  stage.add(key, key.target, fill, fill.target);
  const make = (more) => new THREE.MeshStandardMaterial({ roughness: 0.82, metalness: 0, side: THREE.DoubleSide, flatShading: true, ...more });
  const plain = make({}), painted = make({ vertexColors: true });
  const inside = new THREE.MeshBasicMaterial({ side: THREE.BackSide });
  let left = null, right = null, share = null, dirty = true, centre = new THREE.Vector3(), radius = 1, box = null, ruler = [], dims = true;
  let posed = null;  // the fixed view on screen, while nobody has turned the piece

  function theme() { plain.color.copy(css('--pieza')); inside.color.copy(css('--quita')); dirty = true; }
  theme();
  new ResizeObserver(() => {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h; camera.updateProjectionMatrix(); dirty = true;
    if (posed && right) look(posed);
  }).observe(host);
  controls.addEventListener('start', () => { posed = null; });
  controls.addEventListener('change', () => { dirty = true; });

  function frame() {
    requestAnimationFrame(frame);
    if (!controls.update() && !dirty) return;
    dirty = false;
    const eye = camera.position.clone().sub(controls.target);
    const across = new THREE.Vector3().crossVectors(eye, camera.up).normalize();
    key.position.copy(controls.target).add(eye).addScaledVector(across, -radius * 1.6).add(new THREE.Vector3(0, 0, radius * 2));
    key.target.position.copy(controls.target);
    fill.position.copy(controls.target).add(eye).addScaledVector(across, radius * 2.5);
    fill.target.position.copy(controls.target);
    const w = host.clientWidth, h = host.clientHeight;
    const draw = (mesh, other, x, width) => {
      if (other) other.visible = false;
      if (mesh) mesh.visible = true;
      renderer.setScissor(x, 0, width, h);
      renderer.render(stage, camera);
    };
    if (left && share !== null) {
      const cut = Math.round(w * share);
      renderer.setScissorTest(true);
      draw(left, right, 0, cut); draw(right, left, cut, w - cut);
      renderer.setScissorTest(false);
    } else { if (left) left.visible = false; if (right) right.visible = true; renderer.render(stage, camera); }
    annotate();
  }
  requestAnimationFrame(frame);

  function build(data, mode, limit) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(data.position, 3));
    geo.setIndex(new THREE.BufferAttribute(data.index, 1));
    let material = plain;
    if (mode === 'colour' && data.colour) {
      const c = new Float32Array(data.points * 3), x = new THREE.Color();
      for (let i = 0; i < data.points; i++) { x.setRGB(data.colour[i * 4] / 255, data.colour[i * 4 + 1] / 255, data.colour[i * 4 + 2] / 255, THREE.SRGBColorSpace); x.toArray(c, i * 3); }
      geo.setAttribute('color', new THREE.BufferAttribute(c, 3)); material = painted;
    } else if (mode === 'change' && data.moved) {
      const c = new Float32Array(data.points * 3), still = css('--pieza'), out = css('--pone'), into = css('--quita'), made = css('--nuevo'), x = new THREE.Color();
      for (let i = 0; i < data.points; i++) {
        const d = data.moved[i], a = Math.abs(d);
        if (a > limit * 3) x.copy(made); else x.copy(still).lerp(d > 0 ? out : into, Math.min(1, a / limit) ** 0.8);
        x.toArray(c, i * 3);
      }
      geo.setAttribute('color', new THREE.BufferAttribute(c, 3)); material = painted;
    }
    const mesh = new THREE.Mesh(geo, material);
    stage.add(mesh);
    return mesh;
  }
  const drop = (mesh) => { if (mesh) { stage.remove(mesh); mesh.geometry.dispose(); } };

  /** `data` is the mesh; `before`, another one to see across the curtain. `keep` leaves the camera where it is. */
  function show(data, { before = null, mode = '', limit = 0.3, keep = false } = {}) {
    drop(left); drop(right);
    right = build(data, mode, limit);
    left = before ? build(before, mode === 'change' ? '' : mode, limit) : null;
    if (!left) share = null;
    right.geometry.computeBoundingBox();
    box = right.geometry.boundingBox.clone();
    const size = box.getSize(new THREE.Vector3());
    const old = radius, was = centre.clone();
    centre = box.getCenter(new THREE.Vector3());
    radius = Math.max(size.length() / 2, 1e-6);
    if (!keep || Math.abs(Math.log(radius / old)) > 0.7) look('iso');
    else { const d = centre.clone().sub(was); controls.target.add(d); camera.position.add(d); }
    dirty = true;
  }
  function look(name) {
    const way = new THREE.Vector3(...ANGLES[name]).normalize(), at = new THREE.Vector3();
    let d = radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * (camera.aspect < 1 ? 1.12 / camera.aspect : 1.12);
    posed = name;
    controls.target.copy(centre);
    camera.near = radius / 200; camera.far = radius * 60; camera.updateProjectionMatrix();
    // As close as the piece and its measures allow: its box takes up to 86 % of the height or 78 % of the width (66 on a phone, where the figures need the margin)
    for (let turn = 0; turn < 4; turn++) {
      camera.position.copy(centre).addScaledVector(way, d); camera.lookAt(centre); camera.updateMatrixWorld();
      let most = 0;
      for (let k = 0; k < 8; k++) {
        at.set(k & 1 ? box.max.x : box.min.x, k & 2 ? box.max.y : box.min.y, k & 4 ? box.max.z : box.min.z).project(camera);
        most = Math.max(most, Math.abs(at.y) / 0.86, Math.abs(at.x) / (camera.aspect < 1 ? 0.66 : 0.78));
      }
      if (!(most > 0)) break;
      d = Math.max(d * most, radius * 1.2);
    }
    camera.position.copy(centre).addScaledVector(way, d);
    controls.update(); dirty = true;
  }

  const ray = new THREE.Raycaster(), spot = new THREE.Vector2();
  function pick(event, side = 'right') {
    const mesh = side === 'left' ? left : right;
    if (!mesh) return null;
    const r = renderer.domElement.getBoundingClientRect();
    spot.set((event.clientX - r.left) / r.width * 2 - 1, 1 - (event.clientY - r.top) / r.height * 2);
    ray.setFromCamera(spot, camera);
    const was = mesh.visible; mesh.visible = true;
    const hit = ray.intersectObject(mesh, false)[0];
    mesh.visible = was;
    return hit ? hit.point.toArray() : null;
  }

  const NS = 'http://www.w3.org/2000/svg';
  const place = (p) => { const v = new THREE.Vector3(...p).project(camera); return [(v.x + 1) / 2 * host.clientWidth, (1 - v.y) / 2 * host.clientHeight]; };
  function put(tag, attrs, text) { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); if (text) n.textContent = text; marks.append(n); }
  const number = (v) => new Intl.NumberFormat(document.documentElement.lang === 'en' ? 'en-GB' : 'es-ES', { maximumFractionDigits: v < 10 ? 2 : 1 }).format(v);
  function annotate() {
    marks.replaceChildren();
    if (box && dims && !left) {
      const a = box.min, b = box.max, eye = camera.position;
      const y = eye.y < centre.y ? a.y : b.y, x = eye.x > centre.x ? b.x : a.x, off = radius * 0.09;
      const oy = y === a.y ? -off : off, ox = x === b.x ? off : -off;
      const far = eye.x > centre.x ? a.x : b.x;
      for (const [p, q, v] of [[[a.x, y + oy, a.z], [b.x, y + oy, a.z], b.x - a.x], [[x + ox, a.y, a.z], [x + ox, b.y, a.z], b.y - a.y], [[far - ox, y + oy, a.z], [far - ox, y + oy, b.z], b.z - a.z]]) {
        const s = place(p), e = place(q);
        if (Math.hypot(s[0] - e[0], s[1] - e[1]) < 34) continue;
        put('line', { x1: s[0], y1: s[1], x2: e[0], y2: e[1] });
        put('text', { x: (s[0] + e[0]) / 2, y: (s[1] + e[1]) / 2 + 4 }, `${number(v)} mm`);
      }
    }
    if (ruler.length === 2) { const [s, e] = ruler.map(place); put('line', { class: 'regla', x1: s[0], y1: s[1], x2: e[0], y2: e[1] }); }
    for (const p of ruler) { const [cx, cy] = place(p); put('circle', { cx, cy, r: 4.5 }); }
  }

  return { show, look, pick, theme, canvas: renderer.domElement,
    curtain(v) { share = v; dirty = true; }, points(list) { ruler = list; dirty = true; }, get size() { return box ? box.getSize(new THREE.Vector3()).toArray() : [0, 0, 0]; },
    clear() { drop(left); drop(right); left = right = box = null; share = null; ruler = []; dirty = true; } };
}
