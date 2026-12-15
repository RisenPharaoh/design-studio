/* three-d-stage.js — Design Studio's 3D viewer (written for Design Studio): studio lighting, a soft ground shadow,
 * orbit controls, a camera that frames the object by itself, and a toolbar that downloads the object as
 * OBJ + MTL or GLB (for Blender, Maya, Cinema 4D, Unity, Unreal). Needs three.js from the page's import map,
 * which comes from the internet (jsDelivr).
 *
 * Page skeleton (a plain .html page; keep the import map exactly):
 *   <script type="importmap">{ "imports": {
 *     "three": "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js",
 *     "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/" } }</script>
 *   <three-d-stage id="viewer" style="width:1280px;height:720px" background="#ffffff" name="Key card"></three-d-stage>
 *   <script type="module" src="three-d-stage.js"></script>
 *   <script type="module">
 *     import * as THREE from 'three';
 *     const stage = document.getElementById('viewer');
 *     await customElements.whenDefined('three-d-stage');
 *     const g = new THREE.Group(); g.name = 'key-card';
 *     const card = new THREE.Mesh(new THREE.BoxGeometry(0.0856, 0.0008, 0.054), new THREE.MeshStandardMaterial({ name: 'brand blue', color: '#0076bf' }));
 *     card.name = 'card'; g.add(card);
 *     stage.setObject(g);
 *   </script>
 *
 * Model in metres, y up, centred, resting on y = 0 (the stage lifts it onto the floor and frames it). Name every
 * mesh and every material: the names become the OBJ's objects and materials and the GLB's nodes.
 * Attributes: background (CSS colour, default the page's --paper or white), name (the download's file name),
 * autorotate (turn slowly until the user drags), no-toolbar, no-floor, empty (the words shown until a model is set;
 * default "Building the model…").
 * Script: stage.setObject(object3d), stage.frame(), stage.downloadOBJ(), stage.downloadGLB(), stage.renderer,
 * stage.scene, stage.camera, stage.controls. The last frame stays readable (preserveDrawingBuffer), so pictures
 * of the page show the model.
 */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';

const CSS = `
  :host { display: block; position: relative; overflow: hidden; width: 1280px; height: 720px; }
  canvas { display: block; width: 100%; height: 100%; outline: none; touch-action: none; }
  .bar { position: absolute; right: 14px; bottom: 14px; display: flex; gap: 6px; font: 12px/1 system-ui, "Segoe UI", sans-serif; }
  .bar button { height: 30px; padding: 0 11px; border-radius: 7px; border: 1px solid rgba(0,0,0,.14); background: rgba(255,255,255,.88);
    color: #2b2b2b; font: inherit; cursor: pointer; backdrop-filter: blur(6px); }
  .bar button:hover { background: #fff; }
  .bar button[aria-pressed="true"] { background: #2f6fd6; color: #fff; border-color: #2f6fd6; }
  :host([no-toolbar]) .bar { display: none; }
  .msg { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; text-align: center; padding: 40px;
    font: 15px/1.5 system-ui, "Segoe UI", sans-serif; color: #777; pointer-events: none; }
  @media print { .bar { display: none; } }`;

class ThreeDStage extends HTMLElement {
  constructor() {
    super();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = '<style>' + CSS + '</style><div class="msg">Building the model&hellip;</div>' +
      '<div class="bar" part="toolbar"><button type="button" data-a="reset" title="Back to the starting view">Reset view</button>' +
      '<button type="button" data-a="turn" aria-pressed="false" title="Turn slowly">Turn</button>' +
      '<button type="button" data-a="obj" title="Download OBJ + MTL (geometry and material colours)">OBJ + MTL</button>' +
      '<button type="button" data-a="glb" title="Download GLB (parts, hierarchy and materials)">GLB</button></div>';
    this._msg = root.querySelector('.msg');
    root.querySelector('.bar').addEventListener('click', e => {
      const a = e.target.closest('button') && e.target.closest('button').dataset.a;
      if (a === 'reset') this.frame();
      else if (a === 'turn') this._setTurn(!this.controls.autoRotate);
      else if (a === 'obj') this.downloadOBJ();
      else if (a === 'glb') this.downloadGLB();
    });
  }

  connectedCallback() {
    if (this.renderer) { if (this._io) this._io.observe(this); return; }   // put back on the page: resume
    if (this.getAttribute('empty')) this._msg.textContent = this.getAttribute('empty');
    const w = this.clientWidth || 1280, h = this.clientHeight || 720;
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.setSize(w, h, false);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.shadowRoot.insertBefore(renderer.domElement, this.shadowRoot.querySelector('.msg'));
    this.renderer = renderer;

    const scene = new THREE.Scene();
    const bg = this.getAttribute('background') || getComputedStyle(document.documentElement).getPropertyValue('--paper').trim() || '#ffffff';
    scene.background = new THREE.Color(bg);
    this.scene = scene;
    this.camera = new THREE.PerspectiveCamera(32, w / h, 0.01, 1000);

    // studio lighting: a soft sky and floor bounce, a key light that casts the shadow, a fill and a rim
    scene.add(new THREE.HemisphereLight(0xffffff, 0xd8d4cc, 1.15));
    this._key = new THREE.DirectionalLight(0xffffff, 2.1);
    this._key.castShadow = true;
    this._key.shadow.mapSize.set(2048, 2048);
    this._key.shadow.bias = -0.0003;
    this._key.shadow.normalBias = 0.02;
    this._key.shadow.radius = 6;
    scene.add(this._key, this._key.target);
    this._fill = new THREE.DirectionalLight(0xfff6ea, 0.55);
    this._rim = new THREE.DirectionalLight(0xe8f1ff, 0.9);
    scene.add(this._fill, this._rim);
    this._floor = new THREE.Mesh(new THREE.CircleGeometry(1, 96), new THREE.ShadowMaterial({ opacity: 0.16 }));
    this._floor.rotation.x = -Math.PI / 2;
    this._floor.receiveShadow = true;
    this._floor.name = '__floor';
    if (!this.hasAttribute('no-floor')) scene.add(this._floor);

    const controls = new OrbitControls(this.camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.autoRotateSpeed = 1.2;
    controls.addEventListener('start', () => this._setTurn(false));
    this.controls = controls;
    this._setTurn(this.hasAttribute('autorotate'));

    this._ro = new ResizeObserver(() => this._resize());
    this._ro.observe(this);
    // Only a stage on screen draws each frame, so a page with many stages stays light. Pausing keeps whatever loop
    // is installed (a page may set its own, such as a post-processing composer) and the same loop resumes.
    const setLoop = renderer.setAnimationLoop.bind(renderer);
    let loop = null, onScreen = true;
    renderer.setAnimationLoop = (fn) => { loop = fn; setLoop(onScreen ? fn : null); };
    this._setLoop = setLoop;
    this._io = new IntersectionObserver((entries) => {
      onScreen = entries[entries.length - 1].isIntersecting;
      setLoop(onScreen ? loop : null);
    });
    this._io.observe(this);
    renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, this.camera); });
    this.camera.position.set(2, 1.6, 2.6);
    controls.update();
  }

  disconnectedCallback() {
    if (this._ro) this._ro.disconnect();
    if (this._io) this._io.disconnect();
    if (this._setLoop) this._setLoop(null);   // paused, not forgotten
  }

  _resize() {
    const w = this.clientWidth, h = this.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  _setTurn(on) {
    if (!this.controls) return;
    this.controls.autoRotate = !!on;
    const b = this.shadowRoot.querySelector('[data-a="turn"]');
    if (b) b.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  setObject(obj) {
    if (this.object) this.scene.remove(this.object);
    this.object = obj;
    obj.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
    // rest it on the floor, centred
    const box = new THREE.Box3().setFromObject(obj);
    const c = box.getCenter(new THREE.Vector3());
    obj.position.x -= c.x; obj.position.z -= c.z; obj.position.y -= box.min.y;
    this.scene.add(obj);
    this._msg.remove();
    this.frame();
    return obj;
  }

  // frame the object: aim at its middle, back off until it fills about 70% of the view, light it to its size
  frame() {
    if (!this.object) return;
    const box = new THREE.Box3().setFromObject(this.object);
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    const r = Math.max(sphere.radius, 1e-3);
    const fov = THREE.MathUtils.degToRad(this.camera.fov);
    const fit = Math.min(fov, 2 * Math.atan(Math.tan(fov / 2) * this.camera.aspect));
    const dist = (r / Math.sin(fit / 2)) * 0.95;
    const dir = new THREE.Vector3(0.62, 0.48, 0.92).normalize();
    this.controls.target.copy(sphere.center);
    this.camera.position.copy(sphere.center).addScaledVector(dir, dist);
    this.camera.near = dist / 100; this.camera.far = dist * 100;
    this.camera.updateProjectionMatrix();
    this.controls.minDistance = r * 0.6; this.controls.maxDistance = dist * 4;
    this.controls.update();
    const k = this._key, s = r * 2.2;
    k.position.copy(sphere.center).add(new THREE.Vector3(r * 2.4, r * 4.2, r * 2.8));
    k.target.position.copy(sphere.center);
    Object.assign(k.shadow.camera, { left: -s, right: s, top: s, bottom: -s, near: r * 0.5, far: r * 12 });
    k.shadow.camera.updateProjectionMatrix();
    this._fill.position.copy(sphere.center).add(new THREE.Vector3(-r * 3, r * 1.5, r * 1.5));
    this._rim.position.copy(sphere.center).add(new THREE.Vector3(-r * 1.5, r * 2.5, -r * 3.5));
    this._floor.scale.setScalar(r * 6);
    this._floor.position.set(sphere.center.x, box.min.y - r * 0.001, sphere.center.z);
  }

  _name() { return (this.getAttribute('name') || (this.object && this.object.name) || 'model').replace(/[^\w\- ]+/g, '').trim() || 'model'; }
  _save(blob, file) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = file;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  // OBJ with one object per named mesh and a usemtl per material, and the MTL with each material's colour
  toOBJ() {
    const base = this._name();
    const lines = ['# ' + base + ' (Design Studio)', 'mtllib ' + base + '.mtl'];
    const mats = new Map();
    let vOff = 1, nOff = 1, uvOff = 1, k = 0;
    const v = new THREE.Vector3(), nrm = new THREE.Vector3(), nm = new THREE.Matrix3();
    this.object.updateMatrixWorld(true);
    this.object.traverse(o => {
      if (!o.isMesh || !o.geometry) return;
      const g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry;
      const pos = g.getAttribute('position'), nor = g.getAttribute('normal'), uv = g.getAttribute('uv');
      if (!pos) return;
      const mat = Array.isArray(o.material) ? o.material[0] : o.material;
      const mname = ((mat && mat.name) || 'material_' + (mats.size + 1)).replace(/\s+/g, '_');
      if (mat && !mats.has(mname)) mats.set(mname, mat);
      lines.push('o ' + ((o.name || 'part_' + (++k)).replace(/\s+/g, '_')), 'usemtl ' + mname);
      nm.getNormalMatrix(o.matrixWorld);
      for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld); lines.push('v ' + v.x.toFixed(6) + ' ' + v.y.toFixed(6) + ' ' + v.z.toFixed(6)); }
      if (uv) for (let i = 0; i < uv.count; i++) lines.push('vt ' + uv.getX(i).toFixed(6) + ' ' + uv.getY(i).toFixed(6));
      if (nor) for (let i = 0; i < nor.count; i++) { nrm.fromBufferAttribute(nor, i).applyMatrix3(nm).normalize(); lines.push('vn ' + nrm.x.toFixed(5) + ' ' + nrm.y.toFixed(5) + ' ' + nrm.z.toFixed(5)); }
      for (let i = 0; i < pos.count; i += 3) {
        const f = [0, 1, 2].map(j => {
          const a = vOff + i + j, t = uv ? uvOff + i + j : '', n = nor ? nOff + i + j : '';
          return a + (uv || nor ? '/' + t : '') + (nor ? '/' + n : '');
        });
        lines.push('f ' + f.join(' '));
      }
      vOff += pos.count; if (uv) uvOff += uv.count; if (nor) nOff += nor.count;
    });
    const mtl = ['# ' + base + ' materials (Design Studio)'];
    mats.forEach((m, name) => {
      const c = m.color || new THREE.Color(0.8, 0.8, 0.8);
      const lin = { r: 0.8, g: 0.8, b: 0.8 };
      c.getRGB(lin, THREE.SRGBColorSpace);   // MTL colours are written as seen (sRGB)
      mtl.push('', 'newmtl ' + name, 'Kd ' + lin.r.toFixed(4) + ' ' + lin.g.toFixed(4) + ' ' + lin.b.toFixed(4),
        'Ka 0 0 0', 'Ks ' + (m.metalness ? '0.5 0.5 0.5' : '0.08 0.08 0.08'),
        'Ns ' + Math.round((1 - (m.roughness == null ? 0.5 : m.roughness)) * 900 + 10),
        'd ' + (m.opacity == null ? 1 : m.opacity).toFixed(3), 'illum 2');
    });
    return { obj: lines.join('\n') + '\n', mtl: mtl.join('\n') + '\n', base };
  }
  downloadOBJ() {
    if (!this.object) return;
    const r = this.toOBJ();
    this._save(new Blob([r.obj], { type: 'text/plain' }), r.base + '.obj');
    setTimeout(() => this._save(new Blob([r.mtl], { type: 'text/plain' }), r.base + '.mtl'), 400);
  }
  async downloadGLB() {
    if (!this.object) return;
    const ex = new GLTFExporter();
    const out = await ex.parseAsync(this.object, { binary: true, onlyVisible: true });
    this._save(new Blob([out], { type: 'model/gltf-binary' }), this._name() + '.glb');
  }
}

if (!customElements.get('three-d-stage')) customElements.define('three-d-stage', ThreeDStage);
