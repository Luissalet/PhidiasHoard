// The 3D side of the cutter: the figure with its cuts, its parts opened, and the beds. Sections of a plane are worked out
// here, on the mesh that is on screen, so a cut follows the pointer; the server cuts the real solid.
import * as THREE from 'three';
import { OrbitControls } from '/vendor/three/OrbitControls.js';

const V = THREE.Vector3;
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ------------------------------------------------------------------ meshes from the server
export async function fetchView(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status}`);
  const raw = await res.arrayBuffer();
  const size = new DataView(raw).getUint32(0, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(raw, 4, size)));
  let at = 4 + size;
  const parts = head.parts.map((p) => {
    const points = new Float32Array(raw, at, p.points * 3); at += p.points * 12;
    const skin = new Uint32Array(raw, at, p.skin * 3); at += p.skin * 12;
    const cut = new Uint32Array(raw, at, p.cut * 3); at += p.cut * 12;
    const colour = new Uint8Array(raw, at, p.skin); at += Math.ceil(p.skin / 4) * 4;
    return { id: p.id, points, skin, cut, colour };
  });
  return { palette: head.palette, parts };
}

function smoothNormals(points, faces) {
  const n = new Float32Array(points.length);
  for (let i = 0; i < faces.length; i += 3) {
    const a = faces[i] * 3, b = faces[i + 1] * 3, c = faces[i + 2] * 3;
    const ux = points[b] - points[a], uy = points[b + 1] - points[a + 1], uz = points[b + 2] - points[a + 2];
    const vx = points[c] - points[a], vy = points[c + 1] - points[a + 1], vz = points[c + 2] - points[a + 2];
    const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx;
    for (const k of [a, b, c]) { n[k] += x; n[k + 1] += y; n[k + 2] += z; }
  }
  for (let i = 0; i < n.length; i += 3) {
    const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1;
    n[i] /= l; n[i + 1] /= l; n[i + 2] /= l;
  }
  return n;
}

// ------------------------------------------------------------------ geometry on the visible mesh
export class Surface {
  constructor(part) {
    this.P = part.points;
    this.F = part.cut.length ? Uint32Array.from([...part.skin, ...part.cut]) : part.skin;
    this.count = this.P.length / 3;
    const n = this.F.length / 3;
    this.centres = new Float32Array(n * 3);
    this.normals = new Float32Array(n * 3);          // as long as twice the area
    const { P, F } = this;
    for (let i = 0; i < n; i++) {
      const a = F[i * 3] * 3, b = F[i * 3 + 1] * 3, c = F[i * 3 + 2] * 3;
      for (let k = 0; k < 3; k++) this.centres[i * 3 + k] = (P[a + k] + P[b + k] + P[c + k]) / 3;
      const ux = P[b] - P[a], uy = P[b + 1] - P[a + 1], uz = P[b + 2] - P[a + 2], vx = P[c] - P[a], vy = P[c + 1] - P[a + 1], vz = P[c + 2] - P[a + 2];
      this.normals[i * 3] = uy * vz - uz * vy; this.normals[i * 3 + 1] = uz * vx - ux * vz; this.normals[i * 3 + 2] = ux * vy - uy * vx;
    }
    const box = new THREE.Box3().setFromArray(P);
    this.box = box;
    this.size = Math.max(...box.getSize(new V()).toArray());
    this.side = new Float32Array(this.count);
  }

  // Which way a limb runs at a point of its surface: across the plane in which the normals around it fan out.
  along(p) {
    const { centres: C, normals: N } = this;
    let best = null;
    for (const r of [0.05, 0.09, 0.16]) {
      const far = (r * this.size) ** 2;
      const m = [0, 0, 0, 0, 0, 0];
      let near = 0;
      for (let i = 0; i < C.length; i += 3) {
        const dx = C[i] - p.x, dy = C[i + 1] - p.y, dz = C[i + 2] - p.z;
        if (dx * dx + dy * dy + dz * dz > far) continue;
        near += 1;
        const l = Math.hypot(N[i], N[i + 1], N[i + 2]) || 1e-9;
        const x = N[i] / l, y = N[i + 1] / l, z = N[i + 2] / l;
        m[0] += l * x * x; m[1] += l * x * y; m[2] += l * x * z; m[3] += l * y * y; m[4] += l * y * z; m[5] += l * z * z;
      }
      if (near < 40) continue;
      const { values, vectors } = eigen(m);
      best = vectors[0];
      if (values[1] > 3 * values[0]) break;
    }
    return best || new V(0, 0, 1);
  }

  // The outlines a plane makes. The one around `at` comes as `loop`; `loops` has them all.
  section(at, normal) {
    const { P, F, side } = this;
    const nx = normal.x, ny = normal.y, nz = normal.z;
    const off = nx * at.x + ny * at.y + nz * at.z;
    for (let i = 0; i < this.count; i++) {
      const d = nx * P[i * 3] + ny * P[i * 3 + 1] + nz * P[i * 3 + 2] - off;
      side[i] = d === 0 ? 1e-7 : d;
    }
    const where = new Map();
    const xyz = [];
    const link = [];
    const cross = (a, b) => {
      const lo = a < b ? a : b, hi = a < b ? b : a, key = lo * this.count + hi;
      let k = where.get(key);
      if (k === undefined) {
        const t = side[lo] / (side[lo] - side[hi]);
        k = link.length;
        where.set(key, k);
        xyz.push(P[lo * 3] + t * (P[hi * 3] - P[lo * 3]), P[lo * 3 + 1] + t * (P[hi * 3 + 1] - P[lo * 3 + 1]), P[lo * 3 + 2] + t * (P[hi * 3 + 2] - P[lo * 3 + 2]));
        link.push([-1, -1]);
      }
      return k;
    };
    const tie = (a, b) => {
      if (link[a][0] < 0) link[a][0] = b; else link[a][1] = b;
      if (link[b][0] < 0) link[b][0] = a; else link[b][1] = a;
    };
    for (let i = 0; i < F.length; i += 3) {
      const a = F[i], b = F[i + 1], c = F[i + 2];
      const sa = side[a] > 0, sb = side[b] > 0, sc = side[c] > 0;
      if (sa === sb && sb === sc) continue;
      if (sa === sb) tie(cross(a, c), cross(b, c));
      else if (sa === sc) tie(cross(a, b), cross(b, c));
      else tie(cross(a, b), cross(a, c));
    }
    const seen = new Uint8Array(link.length);
    const x = Math.abs(nz) < 0.9 ? new V(0, 0, 1).cross(normal).normalize() : new V(1, 0, 0).cross(normal).normalize();
    const y = new V().crossVectors(normal, x);
    const loops = [];
    for (let s = 0; s < link.length; s++) {
      if (seen[s]) continue;
      const loop = [];
      let k = s, before = -1;
      while (k >= 0 && !seen[k]) {
        seen[k] = 1; loop.push(k);
        const next = link[k][0] !== before ? link[k][0] : link[k][1];
        before = k; k = next;
      }
      if (loop.length < 3) continue;
      const flat = loop.map((q) => {
        const dx = xyz[q * 3] - at.x, dy = xyz[q * 3 + 1] - at.y, dz = xyz[q * 3 + 2] - at.z;
        return [dx * x.x + dy * x.y + dz * x.z, dx * y.x + dy * y.y + dz * y.z];
      });
      let area = 0, cx = 0, cy = 0, inside = false, near = Infinity;
      for (let i = 0, j = flat.length - 1; i < flat.length; j = i++) {
        const [x1, y1] = flat[j], [x2, y2] = flat[i];
        const w = x1 * y2 - x2 * y1;
        area += w; cx += (x1 + x2) * w; cy += (y1 + y2) * w;
        if ((y1 > 0) !== (y2 > 0) && 0 < ((x2 - x1) * (0 - y1)) / (y2 - y1) + x1) inside = !inside;
        const l2 = (x2 - x1) ** 2 + (y2 - y1) ** 2 || 1e-12;
        const t = Math.min(1, Math.max(0, -(x1 * (x2 - x1) + y1 * (y2 - y1)) / l2));
        near = Math.min(near, Math.hypot(x1 + t * (x2 - x1), y1 + t * (y2 - y1)));
      }
      const centre = Math.abs(area) > 1e-9 ? new V().copy(at).addScaledVector(x, cx / (3 * area)).addScaledVector(y, cy / (3 * area)) : new V().copy(at);
      loops.push({ points: loop.map((q) => new V(xyz[q * 3], xyz[q * 3 + 1], xyz[q * 3 + 2])), flat, area: Math.abs(area) / 2, centre, inside, near });
    }
    const around = loops.filter((l) => l.inside).sort((a, b) => a.area - b.area)[0] || [...loops].sort((a, b) => a.near - b.near)[0] || null;
    return { loop: around, loops, x, y };
  }
}

function eigen([a, b, c, d, e, f]) {                    // symmetric 3 x 3, values from small to large
  const m = [[a, b, c], [b, d, e], [c, e, f]];
  const v = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  for (let round = 0; round < 24; round++) {
    let p = 0, q = 1;
    if (Math.abs(m[0][2]) > Math.abs(m[p][q])) { p = 0; q = 2; }
    if (Math.abs(m[1][2]) > Math.abs(m[p][q])) { p = 1; q = 2; }
    if (Math.abs(m[p][q]) < 1e-12 * (Math.abs(m[0][0]) + Math.abs(m[1][1]) + Math.abs(m[2][2]) + 1e-30)) break;
    const h = (m[q][q] - m[p][p]) / (2 * m[p][q]);
    const t = Math.sign(h || 1) / (Math.abs(h) + Math.sqrt(h * h + 1));
    const co = 1 / Math.sqrt(t * t + 1), si = t * co;
    for (let k = 0; k < 3; k++) { const x = m[k][p], y = m[k][q]; m[k][p] = co * x - si * y; m[k][q] = si * x + co * y; }
    for (let k = 0; k < 3; k++) { const x = m[p][k], y = m[q][k]; m[p][k] = co * x - si * y; m[q][k] = si * x + co * y; }
    for (let k = 0; k < 3; k++) { const x = v[k][p], y = v[k][q]; v[k][p] = co * x - si * y; v[k][q] = si * x + co * y; }
  }
  const order = [0, 1, 2].sort((i, j) => m[i][i] - m[j][j]);
  return { values: order.map((i) => m[i][i]), vectors: order.map((i) => new V(v[0][i], v[1][i], v[2][i]).normalize()) };
}

// ------------------------------------------------------------------ the scene
export class View {
  constructor(box, on = {}) {
    this.box = box;
    this.on = on;                                   // pick(point, event), hover(point), chose(id), part(id), moved(id, point, normal, done)
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.dom = this.renderer.domElement;
    this.dom.tabIndex = 0;
    box.append(this.dom);
    this.labels = document.createElement('div');
    this.labels.className = 'cut-labels';
    box.append(this.labels);
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(32, 1, 0.5, 20000);
    this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, this.dom);
    this.controls.enableDamping = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.controls.dampingFactor = 0.16;
    this.controls.addEventListener('change', () => this.draw());
    this.sky = new THREE.HemisphereLight(0xffffff, 0x5b5a56, 1.15);
    this.key = new THREE.DirectionalLight(0xfff4e4, 2.1);
    this.fill = new THREE.DirectionalLight(0xdfe8ff, 0.55);
    this.camera.add(this.key, this.fill, this.key.target, this.fill.target);
    this.key.position.set(-0.8, 1.1, 1); this.fill.position.set(1.4, -0.2, 0.6);
    this.key.target.position.set(0, 0, -1); this.fill.target.position.set(0, 0, -1);
    this.scene.add(this.sky, this.camera);
    this.figure = new THREE.Group(); this.parts = new THREE.Group(); this.plates = new THREE.Group(); this.marks = new THREE.Group(); this.grid = new THREE.Group();
    this.scene.add(this.figure, this.parts, this.plates, this.marks, this.grid);
    this.ray = new THREE.Raycaster();
    this.mode = 'figure'; this.tool = 'look'; this.open = 1; this.rings = new Map(); this.pieces = new Map();
    this.colours();
    new ResizeObserver(() => this.resize()).observe(box);
    new MutationObserver(() => { this.colours(); this.paint(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class', 'style'] });
    this.listen();
    this.resize();
  }

  colours() {
    const light = document.documentElement.dataset.theme === 'light';
    this.tint = {
      clay: new THREE.Color(light ? 0xb9b2a5 : 0xb8b1a5), cut: new THREE.Color(light ? 0xa9674d : 0xb5745a), pin: new THREE.Color(light ? 0x8f9aa0 : 0x8d989e),
      on: new THREE.Color(css('--hoard-acento') || '#ecb84f'), line: new THREE.Color(light ? 0x2f302e : 0xf2f1ee), off: new THREE.Color(light ? 0x8d8e8b : 0x7d7d79), grid: new THREE.Color(light ? 0xa8a9a6 : 0x4a4a48),
    };
  }

  material(colour, more = {}) {
    return new THREE.MeshStandardMaterial({ color: colour, roughness: 0.82, metalness: 0, side: THREE.DoubleSide, ...more });
  }

  // One part as up to two meshes: its skin (in the colours of the file, if it has them) and its cut faces.
  build(part, palette) {
    const group = new THREE.Group();
    group.name = part.id;
    const loose = part.id[0] === 'd';
    const place = new THREE.BufferAttribute(part.points, 3);
    const skin = new THREE.BufferGeometry();
    skin.setAttribute('position', place);
    skin.setAttribute('normal', new THREE.BufferAttribute(smoothNormals(part.points, part.skin), 3));
    let looks;
    if (palette.length > 1 && !loose) {
      const lists = palette.map(() => []);
      for (let i = 0; i < part.colour.length; i++) lists[Math.min(part.colour[i], palette.length - 1)].push(part.skin[i * 3], part.skin[i * 3 + 1], part.skin[i * 3 + 2]);
      let from = 0;
      looks = [];
      const all = new Uint32Array(part.skin.length);
      lists.forEach((l, k) => {
        if (!l.length) return;
        all.set(l, from); skin.addGroup(from, l.length, looks.length); from += l.length;
        looks.push(this.material(new THREE.Color().setRGB(...palette[k].map((v) => v / 255), THREE.SRGBColorSpace)));
      });
      skin.setIndex(new THREE.BufferAttribute(all, 1));
    } else {
      skin.setIndex(new THREE.BufferAttribute(part.skin, 1));
      looks = this.material(loose ? this.tint.pin : palette.length === 1 && !loose ? new THREE.Color().setRGB(...palette[0].map((v) => v / 255), THREE.SRGBColorSpace) : this.tint.clay);
    }
    const mesh = new THREE.Mesh(skin, looks);
    mesh.userData = { part: part.id, loose };
    group.add(mesh);
    if (part.cut.length) {
      const inner = new THREE.BufferGeometry();
      inner.setAttribute('position', place);
      inner.setIndex(new THREE.BufferAttribute(part.cut, 1));
      const face = new THREE.Mesh(inner, this.material(this.tint.cut, { flatShading: true }));
      face.userData = { part: part.id, inner: true };
      group.add(face);
    }
    return group;
  }

  clear(group) {
    group.traverse((o) => { o.geometry?.dispose(); [].concat(o.material || []).forEach((m) => m.dispose()); });
    group.clear();
  }

  setFigure(view) {
    this.clear(this.figure);
    this.surface = null;
    if (!view) { this.draw(); return; }
    const part = view.parts[0];
    this.surface = new Surface(part);
    this.figure.add(this.build(part, view.palette));
    this.setBed(this.bed);
    this.fit(true);
  }

  setParts(view, made) {
    this.clear(this.parts);
    this.clear(this.plates);
    this.pieces.clear();
    this.made = made;
    if (!view || !made) { this.draw(); return; }
    const rows = new Map(made.parts.map((r) => [r.id, r]));
    for (const p of view.parts) {
      const group = this.build(p, view.palette);
      const row = rows.get(p.id);
      this.parts.add(group);
      this.pieces.set(p.id, { group, row, shift: new V(...(row?.shift || [0, 0, 0])) });
    }
    this.spread(this.open);
  }

  setBed(size) {
    this.bed = size;
    this.clear(this.grid);
    if (size) this.grid.add(this.plate(size));
    this.show();
  }

  plate([w, d]) {
    const at = [];
    const add = (x1, y1, x2, y2) => at.push(x1 - w / 2, y1 - d / 2, 0, x2 - w / 2, y2 - d / 2, 0);
    for (let x = 0; x <= w + 0.01; x += 10) add(Math.min(x, w), 0, Math.min(x, w), d);
    for (let y = 0; y <= d + 0.01; y += 10) add(0, Math.min(y, d), w, Math.min(y, d));
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3));
    const lines = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: this.tint.grid, transparent: true, opacity: 0.5 }));
    const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([new V(-w / 2, -d / 2, 0), new V(w / 2, -d / 2, 0), new V(w / 2, d / 2, 0), new V(-w / 2, d / 2, 0)]), new THREE.LineBasicMaterial({ color: this.tint.off }));
    const group = new THREE.Group();
    group.add(lines, edge);
    return group;
  }

  // -------------------------------------------------------------- figure, parts or beds
  setMode(mode, bed = 0) {
    this.mode = mode;
    this.onlyBed = bed;
    if (mode === 'beds') this.layBeds();
    else for (const { group, shift } of this.pieces.values()) { group.matrixAutoUpdate = true; group.rotation.set(0, 0, 0); group.scale.set(1, 1, 1); group.position.copy(shift).multiplyScalar(this.open); group.visible = true; }
    this.show();
    this.fit(true);
  }

  show() {
    this.figure.visible = this.mode === 'figure' || !this.pieces.size;
    this.parts.visible = this.mode !== 'figure' && this.pieces.size > 0;
    this.plates.visible = this.mode === 'beds';
    this.grid.visible = this.mode === 'figure';
    this.marks.visible = this.figure.visible && this.mode === 'figure';
    this.labels.hidden = !this.marks.visible;
    this.draw();
  }

  layBeds() {
    this.clear(this.plates);
    if (!this.made) return;
    const [w, d] = this.bed;
    const beds = this.made.beds;
    const columns = Math.ceil(Math.sqrt(beds.length));
    for (const { group } of this.pieces.values()) group.visible = false;
    beds.forEach((bed, n) => {
      if (this.onlyBed && this.onlyBed !== n + 1) return;
      const cx = this.onlyBed ? 0 : (n % columns) * (w + 24), cy = this.onlyBed ? 0 : -Math.floor(n / columns) * (d + 24);
      const plate = this.plate(this.bed);
      plate.position.set(cx, cy, 0);
      this.plates.add(plate);
      for (const q of bed) {
        const piece = this.pieces.get(q.part);
        if (!piece) continue;
        const t = q.turn;
        const m = new THREE.Matrix4().set(t[0][0], t[0][1], t[0][2], q.move[0] + cx + this.bedOff(w), t[1][0], t[1][1], t[1][2], q.move[1] + cy + this.bedOff(d), t[2][0], t[2][1], t[2][2], q.move[2], 0, 0, 0, 1);
        piece.group.matrixAutoUpdate = false;
        piece.group.matrix.copy(m);
        piece.group.matrixWorldNeedsUpdate = true;
        piece.group.visible = true;
      }
    });
  }

  bedOff(side) { return -side / 2; }                   // the parts are laid from a corner of the bed, the plate from its middle

  spread(open) {
    this.open = open;
    if (this.mode === 'beds') return;
    for (const { group, shift } of this.pieces.values()) group.position.copy(shift).multiplyScalar(open);
    this.draw();
  }

  glide(from, to, ms = 200) {                          // from together to opened, when the parts arrive
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { this.spread(to); return; }
    const started = performance.now();
    const step = (now) => {
      const f = Math.min(1, (now - started) / ms);
      this.spread(from + (to - from) * (1 - (1 - f) ** 3));
      if (f < 1 && this.mode === 'parts') requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  bounds() {
    const box = new THREE.Box3();
    const from = this.mode === 'figure' || !this.pieces.size ? [this.figure] : [...this.parts.children].filter((g) => g.visible);
    this.scene.updateMatrixWorld(true);
    for (const o of from) box.expandByObject(o);
    if (this.mode === 'beds') box.expandByObject(this.plates);
    return box;
  }

  fit(keep = false, way = null) {
    const box = this.bounds();
    if (box.isEmpty()) return;
    const c = box.getCenter(new V());
    const size = box.getSize(new V());
    let dir = way || (keep && this.fitted ? new V().subVectors(this.camera.position, this.controls.target) : new V(0.55, -1.35, 0.42));
    if (this.mode === 'beds' && !way) dir = new V(0.12, -0.9, 1.15);
    else if (this.mode !== 'beds' && this.wasBeds && !way) dir = new V(0.55, -1.35, 0.42);
    this.wasBeds = this.mode === 'beds';
    dir.normalize();
    const right = new V().crossVectors(dir, this.camera.up).normalize();
    const up = new V().crossVectors(right, dir);
    const reach = (a) => Math.abs(a.x) * size.x / 2 + Math.abs(a.y) * size.y / 2 + Math.abs(a.z) * size.z / 2;
    const half = Math.tan((this.camera.fov * Math.PI) / 360);
    const far = Math.max(reach(up) / half, reach(right) / (half * Math.max(this.camera.aspect, 0.2))) * 1.12 + reach(dir);
    this.controls.target.copy(c);
    this.camera.position.copy(c).addScaledVector(dir, far);
    this.camera.near = Math.max(far / 400, 0.2); this.camera.far = far * 8;
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.fitted = true;
    this.draw();
  }

  from(name) {
    this.fit(false, { front: new V(0, -1, 0.02), side: new V(1, 0, 0.02), top: new V(0, -0.001, 1), iso: new V(0.55, -1.35, 0.42) }[name]);
  }

  // -------------------------------------------------------------- the cuts on the figure
  setCuts(cuts, chosen) {
    this.cuts = cuts; this.chosen = chosen;
    this.paint();
  }

  paint() {
    this.clear(this.marks);
    this.labels.replaceChildren();
    this.rings.clear();
    this.tags = [];
    if (!this.surface) { this.draw(); return; }
    (this.cuts || []).forEach((c) => this.ring(c));
    this.handles();
    this.draw();
  }

  ringOf(c) {
    if (c.kind === 'seam') {
      const points = c.line.map((q) => new V(...q));
      const centre = points.reduce((a, b) => a.add(b), new V()).divideScalar(points.length);
      return { loops: [points], centre, loop: { points, centre, area: 0 } };
    }
    const at = new V(...c.point), n = new V(...c.normal);
    const s = this.surface.section(at, n);
    if (!s.loop) return null;
    return { loops: c.scope === 'through' ? s.loops.map((l) => l.points) : [s.loop.points], centre: s.loop.centre, loop: s.loop };
  }

  ring(c) {
    const found = this.ringOf(c);
    if (!found) return;
    const here = c.id === this.chosen;
    const colour = here ? this.tint.on : c.on ? this.tint.line : this.tint.off;
    for (const points of found.loops) {
      const g = new THREE.BufferGeometry().setFromPoints(points);
      const seen = new THREE.LineLoop(g, new THREE.LineBasicMaterial({ color: colour, depthTest: true, transparent: true, opacity: c.on || here ? 1 : 0.65 }));
      const behind = new THREE.LineLoop(g.clone(), new THREE.LineBasicMaterial({ color: colour, depthTest: false, transparent: true, opacity: here ? 0.42 : 0.16 }));
      seen.renderOrder = 3; behind.renderOrder = 2;
      this.marks.add(behind, seen, this.band(points, colour, here ? 1 : c.on ? 0.62 : 0.3));
    }
    if (here && c.kind !== 'seam') {
      const s = this.disc(found.loop, new V(...c.normal));
      if (s) this.marks.add(s);
    }
    this.rings.set(c.id, found);
    const tag = document.createElement('button');
    tag.type = 'button';
    tag.className = 'cut-tag';
    tag.textContent = c.id.slice(1);
    tag.dataset.cut = c.id;
    tag.setAttribute('aria-pressed', here);
    if (!c.on) tag.classList.add('is-off');
    tag.setAttribute('aria-label', this.on.name?.(c) || c.id);
    tag.addEventListener('click', () => this.on.chose?.(c.id));
    this.labels.append(tag);
    this.tags.push({ tag, points: found.loops[0], centre: found.centre });
  }

  // Lines of one pixel are hard to see over clay, so each ring also has a thin band of its own.
  band(points, colour, opacity) {
    const r = this.surface.size * 0.0021;
    const step = Math.max(1, Math.floor(points.length / 160));
    const curve = new THREE.CatmullRomCurve3(points.filter((_, i) => i % step === 0), true, 'chordal');
    const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.min(260, points.length), r, 5, true), new THREE.MeshBasicMaterial({ color: colour, transparent: opacity < 1, opacity }));
    mesh.renderOrder = 4;
    return mesh;
  }

  disc(loop, normal) {
    if (!loop.flat || loop.flat.length < 3) return null;
    const shape = new THREE.Shape(loop.flat.map(([x, y]) => new THREE.Vector2(x, y)));
    const g = new THREE.ShapeGeometry(shape);
    const x = Math.abs(normal.z) < 0.9 ? new V(0, 0, 1).cross(normal).normalize() : new V(1, 0, 0).cross(normal).normalize();
    const y = new V().crossVectors(normal, x);
    const c = this.cuts.find((k) => k.id === this.chosen);
    const m = new THREE.Matrix4().makeBasis(x, y, normal).setPosition(...c.point);
    const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: this.tint.on, transparent: true, opacity: 0.2, side: THREE.DoubleSide, depthTest: false }));
    mesh.applyMatrix4(m);
    mesh.renderOrder = 1;
    return mesh;
  }

  // An arrow to slide the chosen cut along its limb and a knob at its end to tilt it.
  handles() {
    this.grips = [];
    const c = (this.cuts || []).find((k) => k.id === this.chosen);
    if (!c || c.kind === 'seam' || !this.rings.has(c.id)) return;
    const { centre, loop } = this.rings.get(c.id);
    const n = new V(...c.normal);
    const long = Math.max(Math.sqrt(loop.area / Math.PI) * 1.9, this.surface.size * 0.055);
    const r = Math.max(this.surface.size * 0.0085, 0.4);
    const paint = (geometry, grip) => {
      const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: this.tint.on, depthTest: false, transparent: true, opacity: 0.95 }));
      mesh.renderOrder = 6;
      mesh.userData = { grip };
      this.marks.add(mesh);
      this.grips.push(mesh);
      return mesh;
    };
    const stand = new THREE.Quaternion().setFromUnitVectors(new V(0, 1, 0), n);
    const shaft = paint(new THREE.CylinderGeometry(r * 0.32, r * 0.32, long, 8), 'move');
    shaft.quaternion.copy(stand); shaft.position.copy(centre).addScaledVector(n, long / 2);
    const cone = paint(new THREE.ConeGeometry(r * 1.15, r * 2.6, 16), 'move');
    cone.quaternion.copy(stand); cone.position.copy(centre).addScaledVector(n, long);
    const knob = paint(new THREE.SphereGeometry(r * 1.05, 18, 12), 'tilt');
    knob.position.copy(centre).addScaledVector(n, long + r * 4.2);
    this.grip = { id: c.id, centre: centre.clone(), normal: n, long: long + r * 4.2 };
  }

  setHover(found, normal) {
    if (this.ghost) { this.scene.remove(this.ghost); this.clear(this.ghost); this.ghost = null; }
    if (found) {
      this.ghost = new THREE.Group();
      this.ghost.add(this.band(found.points, this.tint.on, 0.85));
      this.scene.add(this.ghost);
    }
    this.draw();
  }

  setLine(points, path) {
    if (this.draft) { this.scene.remove(this.draft); this.clear(this.draft); this.draft = null; }
    if (points?.length) {
      this.draft = new THREE.Group();
      const r = this.surface.size * 0.006;
      points.forEach((p, i) => {
        const dot = new THREE.Mesh(new THREE.SphereGeometry(i ? r : r * 1.35, 14, 10), new THREE.MeshBasicMaterial({ color: this.tint.on, depthTest: false, transparent: true }));
        dot.position.copy(p); dot.renderOrder = 7;
        this.draft.add(dot);
      });
      if (path?.length > 1) {
        const at = path.map((q) => new V(...q));
        const g = new THREE.BufferGeometry().setFromPoints(at);
        const line = new THREE.Line(g, new THREE.LineBasicMaterial({ color: this.tint.on, depthTest: false, transparent: true }));
        line.renderOrder = 6;
        this.draft.add(line);
        if (at.length > 3) {
          const curve = new THREE.CatmullRomCurve3(at.filter((_, i) => i % Math.max(1, Math.floor(at.length / 200)) === 0), false, 'chordal');
          this.draft.add(new THREE.Mesh(new THREE.TubeGeometry(curve, Math.min(300, at.length), this.surface.size * 0.0024, 5, false), new THREE.MeshBasicMaterial({ color: this.tint.on })));
        }
      }
      this.scene.add(this.draft);
    }
    this.draw();
  }

  markPart(id) {
    this.lit = id;
    for (const [pid, { group }] of this.pieces) {
      group.traverse((o) => {
        for (const m of [].concat(o.material || [])) {
          if (!m.emissive) continue;
          m.emissive.copy(pid === id ? this.tint.on : new THREE.Color(0));
          m.emissiveIntensity = pid === id ? 0.2 : 0;
          m.transparent = !!id && pid !== id; m.opacity = !!id && pid !== id ? 0.42 : 1; m.needsUpdate = true;
        }
      });
    }
    this.draw();
  }

  // -------------------------------------------------------------- the pointer
  at(ev) {
    const r = this.dom.getBoundingClientRect();
    return new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  }

  hit(ev, among) {
    this.ray.setFromCamera(this.at(ev), this.camera);
    return this.ray.intersectObjects(among, true)[0] || null;
  }

  listen() {
    let down = null;
    let waiting = false;
    this.dom.addEventListener('pointerdown', (ev) => {
      down = { x: ev.clientX, y: ev.clientY, moved: false };
      if (this.mode !== 'figure' || !this.grips?.length || ev.button) return;
      const grip = this.hit(ev, this.grips);
      if (!grip) return;
      this.drag = { kind: grip.object.userData.grip, ...this.grip, from: this.grip.centre.clone(), start: new V().copy(this.grip.normal), x: ev.clientX, y: ev.clientY };
      this.controls.enabled = false;
      this.dom.setPointerCapture(ev.pointerId);
      ev.stopPropagation();
    }, true);
    this.dom.addEventListener('pointermove', (ev) => {
      if (down && Math.hypot(ev.clientX - down.x, ev.clientY - down.y) > 4) down.moved = true;
      if (waiting) return;
      waiting = true;
      requestAnimationFrame(() => {
        waiting = false;
        if (this.drag) { this.pull(ev, false); return; }
        if (this.mode === 'figure') {
          const grip = this.grips?.length ? this.hit(ev, this.grips) : null;
          this.dom.style.cursor = grip ? 'grab' : this.tool === 'look' ? '' : 'crosshair';
          if (this.tool === 'ring' && !down) this.on.hover?.(grip ? null : this.hit(ev, this.figure.children)?.point || null);
        }
      });
    });
    const release = (ev) => {
      if (this.drag) { this.pull(ev, true); this.drag = null; this.controls.enabled = true; down = null; return; }
      const still = down && !down.moved;
      down = null;
      if (!still || ev.button) return;
      if (this.mode === 'figure') {
        const spot = this.hit(ev, this.figure.children);
        if (this.tool === 'look') { const near = spot && this.nearest(spot.point); this.on.chose?.(near || null); } else if (spot) this.on.pick?.(spot.point, ev); else this.on.miss?.();
      } else this.on.part?.(this.hit(ev, this.parts.children.filter((g) => g.visible))?.object.userData.part || null);
    };
    this.dom.addEventListener('pointerup', release);
    this.dom.addEventListener('pointercancel', () => { down = null; this.drag = null; this.controls.enabled = true; });
    this.dom.addEventListener('pointerleave', () => { if (this.tool === 'ring') this.on.hover?.(null); });
    this.dom.addEventListener('dblclick', (ev) => { if (this.tool === 'look') { const s = this.hit(ev, this.mode === 'figure' ? this.figure.children : this.parts.children); if (s) { this.controls.target.copy(s.point); this.controls.update(); this.draw(); } } });
  }

  nearest(p) {                                          // the ring under the pointer, or just beside it
    let best = null, least = this.surface.size * 0.018;
    for (const [id, { loops }] of this.rings) for (const loop of loops) for (const q of loop) { const d = q.distanceTo(p); if (d < least) { least = d; best = id; } }
    return best;
  }

  screen(p) {
    const q = p.clone().project(this.camera);
    return [(q.x * 0.5 + 0.5) * this.wide, (-q.y * 0.5 + 0.5) * this.high, q.z];
  }

  pull(ev, done) {
    const g = this.drag;
    let point = g.from.clone(), normal = g.start.clone();
    if (g.kind === 'move') {
      const a = this.screen(g.from), b = this.screen(g.from.clone().add(g.start));
      const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
      if (l2 > 1e-6) point.addScaledVector(g.start, ((ev.clientX - g.x) * dx + (ev.clientY - g.y) * dy) / l2);
    } else {                                            // the knob stays under the pointer on a ball around the cut
      this.ray.setFromCamera(this.at(ev), this.camera);
      const ball = new THREE.Sphere(g.from, g.long);
      const touch = this.ray.ray.intersectSphere(ball, new V()) || this.ray.ray.closestPointToPoint(g.from, new V());
      const eye = new V().subVectors(this.camera.position, g.from);
      const way = touch.sub(g.from).normalize();
      if (g.start.dot(eye) < 0) way.sub(eye.normalize().multiplyScalar(2 * way.dot(eye)));      // it was on the far side: keep it there
      if (way.lengthSq() > 0.5) normal = way.normalize();
    }
    this.on.moved?.(g.id, point, normal, done);
  }

  // -------------------------------------------------------------- drawing
  resize() {
    this.wide = this.box.clientWidth || 1; this.high = this.box.clientHeight || 1;
    this.renderer.setSize(this.wide, this.high, false);
    this.camera.aspect = this.wide / this.high;
    this.camera.updateProjectionMatrix();
    this.draw();
  }

  draw() {
    if (this.pending) return;
    this.pending = requestAnimationFrame(() => {
      this.pending = 0;
      const moving = this.controls.update();
      this.renderer.render(this.scene, this.camera);
      if (!this.labels.hidden) this.place();
      if (moving) this.draw();
    });
  }

  place() {                                             // each number beside the nearest point of its ring
    const eye = this.camera.position;
    const taken = [];
    for (const { tag, points } of this.tags || []) {
      let best = points[0], near = Infinity;
      const step = Math.max(1, Math.floor(points.length / 40));
      for (let i = 0; i < points.length; i += step) { const d = points[i].distanceToSquared(eye); if (d < near) { near = d; best = points[i]; } }
      let [x, y] = this.screen(best);
      x += 10; y -= 9;
      for (let k = 0; k < 6 && taken.some(([a, b]) => Math.abs(a - x) < 22 && Math.abs(b - y) < 19); k++) y += 20;
      taken.push([x, y]);
      tag.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
    }
  }
}
export { THREE };
