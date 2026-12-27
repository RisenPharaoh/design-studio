/* watercolor-kit.js — Design Studio's code-painted watercolor (written for Design Studio).
 *
 * A painting is a short script of brush calls laid on a sheet of warm paper. Paint only darkens: washes are
 * transparent, overlap and deepen where they cross; whites are bare paper, kept by lifting the paper back before a
 * light wash goes over. Every call is seeded, so a script always paints the same picture, and the sheet can replay
 * it stroke by stroke.
 *
 * Usage (a plain .html page):
 *   <watercolor-painting id="art" width="900" height="1200" seed="7" duration="10"></watercolor-painting>
 *   <script src="watercolor-kit.js"></script>
 *   <script>
 *     document.getElementById('art').paint = p => {
 *       p.wash(p.blob(450, 560, 300, 260, { wobble: 0.25 }), 'aqua', { strength: 0.5, edge: 7, rim: 1.1, grain: 0.15, mottle: 0.7 });
 *       p.lift(p.blob(450, 600, 120, 170, { wobble: 0.06 }), { soft: 4 });        // keep paper for the subject
 *       p.wash(p.blob(450, 600, 116, 166, { wobble: 0.06 }), 'burnt sienna', { strength: 0.9 });
 *       p.line([[340, 470], [450, 430], [560, 470]], { width: 1.4, wobble: 1.2, breaks: 0.3 });
 *       p.spatter(600, 820, 60, 'sepia', { n: 14 });
 *       p.caption('a small watercolour barn');
 *     };
 *   </script>
 *
 * Coordinates are the sheet's own units (width x height); the picture is drawn sharper on screen and at 2x for the
 * PNG download. Shapes (pass them to the brushes):
 *   p.blob(cx, cy, rx, ry, {wobble, rot, seed})  an organic blob: wobble 0.04-0.08 for a body, 0.2-0.3 for a background
 *   p.ellipse(cx, cy, rx, ry, rotDeg)   p.rect(x, y, w, h)   p.poly([[x, y], ...])   p.union([shape, ...])
 *   p.path(c => { c.moveTo(); c.lineTo(); c.quadraticCurveTo(); c.bezierCurveTo(); c.closePath(); })
 * Brushes:
 *   p.wash(shape, pigment, {strength, edge, soft, rim, rimWidth, grain, mottle, blooms: [[x, y, r], ...], seed})
 *     strength 0.3 pale ... 1.4 deep; edge = how far the edge wanders; soft = edge blur; rim = the darker drying
 *     edge; grain = pigment settling in the paper; mottle = cloudy unevenness; blooms = backruns.
 *   p.graded(shape, [[0, 'sky'], [0.7, 'butter'], [1, 'rose']], {axis: 'y', strength})   wet-in-wet sky or ground
 *   p.glaze(shape, pigment, {strength})        a thin, soft veil (shadows: 'shadow violet')
 *   p.lift(shape, {amount, soft})              paper back (whites, highlights, cutting a subject out of a wash)
 *   p.line(points or [points, ...], {width, wobble, breaks, color})   thin wobbly ink; breaks 0-0.5 = lost edges
 *   p.drybrush(points, pigment, {width, strength})   a broken stroke that skips on the grain (trunks, grasses)
 *   p.spatter(x, y, radius, pigment, {n, size})     flicked drops
 *   p.caption(text, {size, spacing, color})         a small letter-spaced lowercase serif caption at the bottom
 * Pigments by name (no hex needed): the brand's brand blue, accent, ecru, gray (read from the design system); aqua,
 * sky, mint, sage, sap green, olive, butter, yellow ochre, raw sienna, burnt sienna, rust, rose, lavender,
 * ultramarine, cerulean, indigo, night, sepia, umber, warm dark, shadow violet, ink. A [r, g, b] array also works.
 * Element: attributes width, height, seed, duration (replay seconds), controls (the Paint again and PNG buttons);
 * .paint = fn, .replay(), .png(scale) -> Promise<Blob>. It replays on load; the studio's pictures, print and
 * ?still show the finished painting at once. WatercolorKit.render(fn, {width, height, seed, scale}) -> canvas.
 */
(() => {
  if (window.WatercolorKit) return;
  const params = new URLSearchParams(location.search);
  const STILL = ['picture', 'measure', 'only', 'export', 'still', 'pptx'].some(k => params.has(k));

  // ---- seeded randomness
  function rng(seed) {
    let a = (seed >>> 0) || 1;
    return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  function gauss(r) { let u = 0; while (!u) u = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r()); }
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  // ---- pigments, as colours seen on white paper (painted with multiply, so they only darken)
  const PIGMENTS = {
    aqua: [168, 214, 214], sky: [170, 202, 232], mint: [184, 222, 196], sage: [160, 184, 150], 'sap green': [104, 146, 84],
    olive: [128, 132, 76], butter: [246, 222, 150], 'yellow ochre': [222, 178, 92], 'raw sienna': [206, 140, 76],
    'burnt sienna': [170, 88, 56], rust: [184, 96, 62], rose: [232, 176, 172], lavender: [196, 182, 222],
    ultramarine: [82, 98, 178], cerulean: [92, 160, 206], indigo: [58, 66, 112], night: [54, 62, 104], sepia: [108, 82, 62],
    umber: [96, 76, 60], 'warm dark': [70, 56, 48], 'shadow violet': [150, 140, 182], ink: [58, 52, 50], cream: [246, 232, 206],
  };
  const BRAND = { 'brand blue': '--brand', accent: '--accent', ecru: '--ecru', gray: '--gray-medium' };
  function hexToRgb(h) { h = h.replace('#', '').trim(); if (h.length === 3) h = h.split('').map(c => c + c).join(''); const n = parseInt(h, 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
  function pigment(name) {
    if (Array.isArray(name)) return name;
    const k = String(name || 'sepia').toLowerCase().replace(/_/g, ' ').trim();
    if (BRAND[k]) {
      const v = getComputedStyle(document.documentElement).getPropertyValue(BRAND[k]).trim();
      if (/^#[0-9a-f]{3,6}$/i.test(v)) return hexToRgb(v);
      return { 'brand blue': [0, 118, 191], accent: [229, 179, 104], ecru: [227, 220, 205], gray: [128, 130, 132] }[k];
    }
    if (PIGMENTS[k]) return PIGMENTS[k];
    if (/^#[0-9a-f]{3,6}$/i.test(k)) return hexToRgb(k);
    console.warn('watercolor-kit: unknown pigment "' + name + '", using sepia');
    return PIGMENTS.sepia;
  }
  const rgba = (c, a) => 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + clamp(a, 0, 1).toFixed(4) + ')';

  // ---- shapes: everything becomes polygons (arrays of [x, y])
  function flattenPath(fn) {
    const polys = []; let cur = null, x = 0, y = 0;
    const c = {
      moveTo(a, b) { cur = [[a, b]]; polys.push(cur); x = a; y = b; },
      lineTo(a, b) { if (!cur) this.moveTo(a, b); cur.push([a, b]); x = a; y = b; },
      quadraticCurveTo(cx, cy, a, b) { if (!cur) this.moveTo(x, y); for (let t = 1; t <= 12; t++) { const s = t / 12, u = 1 - s; cur.push([u * u * x + 2 * u * s * cx + s * s * a, u * u * y + 2 * u * s * cy + s * s * b]); } x = a; y = b; },
      bezierCurveTo(c1x, c1y, c2x, c2y, a, b) { if (!cur) this.moveTo(x, y); for (let t = 1; t <= 16; t++) { const s = t / 16, u = 1 - s; cur.push([u * u * u * x + 3 * u * u * s * c1x + 3 * u * s * s * c2x + s * s * s * a, u * u * u * y + 3 * u * u * s * c1y + 3 * u * s * s * c2y + s * s * s * b]); } x = a; y = b; },
      closePath() { cur = null; },
      arc(cx, cy, r, a0, a1) { const n = 24; for (let i = 0; i <= n; i++) { const a = a0 + (a1 - a0) * i / n; this.lineTo(cx + r * Math.cos(a), cy + r * Math.sin(a)); } },
    };
    fn(c);
    return polys.filter(p => p.length > 2);
  }
  function polysOf(shape) {
    if (!shape) return [];
    if (shape.polys) return shape.polys;
    if (Array.isArray(shape) && Array.isArray(shape[0]) && typeof shape[0][0] === 'number') return [shape];
    return [];
  }
  function bounds(polys, pad) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    polys.forEach(p => p.forEach(([x, y]) => { if (x < x0) x0 = x; if (y < y0) y0 = y; if (x > x1) x1 = x; if (y > y1) y1 = y; }));
    return { x: x0 - pad, y: y0 - pad, w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad };
  }
  // the edge of wet paint: every side splits and wanders a little, more where the paint is loose
  function deform(poly, depth, amp, r) {
    let pts = poly;
    for (let d = 0; d < depth; d++) {
      const out = [];
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i], b = pts[(i + 1) % pts.length];
        out.push(a);
        const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
        if (len < 1.5) continue;
        const nx = -(b[1] - a[1]) / len, ny = (b[0] - a[0]) / len;
        const off = gauss(r) * amp * Math.min(1, len / 40);
        const along = (r() - 0.5) * 0.3;
        out.push([a[0] + (b[0] - a[0]) * (0.5 + along) + nx * off, a[1] + (b[1] - a[1]) * (0.5 + along) + ny * off]);
      }
      pts = out;
      amp *= 0.55;
    }
    return pts;
  }
  function trace(ctx, polys) { ctx.beginPath(); polys.forEach(p => { ctx.moveTo(p[0][0], p[0][1]); for (let i = 1; i < p.length; i++) ctx.lineTo(p[i][0], p[i][1]); ctx.closePath(); }); }
  function densify(points, step) {
    const out = [];
    for (let i = 0; i < points.length - 1; i++) {
      const a = points[i], b = points[i + 1], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / step));
      for (let k = 0; k < n; k++) out.push([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n]);
    }
    out.push(points[points.length - 1]);
    return out;
  }
  function smoothNoise(r, n) { const ph = [r() * 6.28, r() * 6.28, r() * 6.28], fr = [1 + r() * 2, 3 + r() * 3, 7 + r() * 5]; return t => (Math.sin(t * fr[0] + ph[0]) * 0.55 + Math.sin(t * fr[1] + ph[1]) * 0.3 + Math.sin(t * fr[2] + ph[2]) * 0.15) * (n || 1); }

  function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; }

  // ---- the sheet: paper, grain, and the ops a painting script records
  class Sheet {
    constructor(W, H, seed, scale) {
      this.W = W; this.H = H; this.seed = seed; this.scale = scale;
      this.ops = [];
      this._n = 0;
    }
    _seed(o) { return (o && o.seed != null) ? o.seed * 7919 + this.seed : this.seed * 31 + (++this._n) * 104729; }
    // shapes
    blob(cx, cy, rx, ry, o) {
      o = o || {};
      const r = rng(this._seed(o)), wob = o.wobble == null ? 0.08 : o.wobble, rot = (o.rot || 0) * Math.PI / 180;
      const nz = smoothNoise(r), n = Math.max(24, Math.round((rx + ry) / 4));
      const pts = [];
      for (let i = 0; i < n; i++) {
        const a = i / n * Math.PI * 2, k = 1 + nz(a) * wob * 1.6;
        const x = Math.cos(a) * rx * k, y = Math.sin(a) * ry * k;
        pts.push([cx + x * Math.cos(rot) - y * Math.sin(rot), cy + x * Math.sin(rot) + y * Math.cos(rot)]);
      }
      return { polys: [pts] };
    }
    ellipse(cx, cy, rx, ry, rotDeg) { return this.blob(cx, cy, rx, ry, { wobble: 0, rot: rotDeg || 0, seed: 1 }); }
    rect(x, y, w, h) { return { polys: [[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]] }; }
    poly(points) { return { polys: [points.map(p => [p[0], p[1]])] }; }
    path(fn) { return { polys: flattenPath(fn) }; }
    union(list) { return { polys: [].concat(...list.map(polysOf)) }; }
    // brushes (recorded; painted by the renderer)
    wash(shape, pig, o) { this.ops.push({ t: 'wash', shape: polysOf(shape), c: pigment(pig), o: o || {}, seed: this._seed(o), w: 1 }); }
    graded(shape, stops, o) { this.ops.push({ t: 'wash', shape: polysOf(shape), stops: stops.map(s => [s[0], pigment(s[1])]), o: Object.assign({ rim: 0.4, mottle: 0.3 }, o || {}), seed: this._seed(o), w: 1.2 }); }
    glaze(shape, pig, o) { this.ops.push({ t: 'wash', shape: polysOf(shape), c: pigment(pig), o: Object.assign({ strength: 0.35, edge: 2, soft: 2.2, rim: 0.45, rimWidth: 2.5, mottle: 0.35, grain: 0.05, layers: 12 }, o || {}), seed: this._seed(o), w: 0.6 }); }
    lift(shape, o) { this.ops.push({ t: 'lift', shape: polysOf(shape), o: o || {}, seed: this._seed(o), w: 0.4 }); }
    line(points, o) {
      const sets = Array.isArray(points[0]) && Array.isArray(points[0][0]) ? points : [points];
      sets.forEach(pts => { if (pts.length > 1) this.ops.push({ t: 'line', pts, c: pigment((o && o.color) || 'ink'), o: o || {}, seed: this._seed(o), w: 0.5 }); });
    }
    drybrush(points, pig, o) { this.ops.push({ t: 'dry', pts: points, c: pigment(pig), o: o || {}, seed: this._seed(o), w: 0.6 }); }
    spatter(x, y, radius, pig, o) { this.ops.push({ t: 'spatter', x, y, r: radius, c: pigment(pig), o: o || {}, seed: this._seed(o), w: 0.25 }); }
    caption(text, o) { this.ops.push({ t: 'caption', text: String(text).toLowerCase(), c: pigment((o && o.color) || 'sepia'), o: o || {}, seed: 0, w: 0.4 }); }
  }

  // ---- the renderer
  class Painter {
    constructor(sheet, scale) {
      this.s = sheet; this.k = scale;
      this.c = canvas(sheet.W * scale, sheet.H * scale);
      this.ctx = this.c.getContext('2d');
      this.paper = this._paper();
      this.grain = this._grain();
      this.cloud = this._cloud();
    }
    _cloud() {   // soft blotches (alpha) for where paint dried thinner
      const S = 256, c = canvas(S, S), g = c.getContext('2d'), r = rng(this.s.seed * 23 + 11);
      g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high';
      [[6, 0.5], [14, 0.32], [34, 0.2]].forEach(([n, a]) => {
        const o = canvas(n, n), go = o.getContext('2d'), im = go.createImageData(n, n);
        for (let i = 0; i < im.data.length; i += 4) { im.data[i + 3] = Math.round(r() * 255); }
        go.putImageData(im, 0, 0);
        g.globalAlpha = a; g.drawImage(o, 0, 0, S, S);
      });
      const im = g.getImageData(0, 0, S, S), d = im.data;
      for (let i = 3; i < d.length; i += 4) d[i] = Math.round(clamp((d[i] / 255 - 0.3) * 2.4, 0, 1) * 255);
      g.putImageData(im, 0, 0);
      return c;
    }
    _paper() {
      const { W, H } = this.s, k = this.k, c = canvas(W * k, H * k), g = c.getContext('2d'), r = rng(this.s.seed * 13 + 5);
      g.fillStyle = 'rgb(251,246,236)'; g.fillRect(0, 0, c.width, c.height);
      // broad, quiet unevenness in the sheet
      for (let i = 0; i < 18; i++) {
        const x = r() * c.width, y = r() * c.height, rad = (0.15 + r() * 0.35) * Math.max(c.width, c.height);
        const gr = g.createRadialGradient(x, y, 0, x, y, rad);
        gr.addColorStop(0, 'rgba(226,212,186,' + (0.035 + r() * 0.03).toFixed(3) + ')'); gr.addColorStop(1, 'rgba(226,212,186,0)');
        g.fillStyle = gr; g.fillRect(0, 0, c.width, c.height);
      }
      // fine grain and a few fibres
      const img = g.getImageData(0, 0, c.width, c.height), d = img.data;
      for (let i = 0; i < d.length; i += 4) { const n = (r() - 0.5) * 9; d[i] += n; d[i + 1] += n; d[i + 2] += n * 0.9; }
      g.putImageData(img, 0, 0);
      g.globalAlpha = 0.05; g.strokeStyle = 'rgb(150,130,100)'; g.lineWidth = 0.6 * k;
      for (let i = 0; i < W * H / 9000; i++) { const x = r() * c.width, y = r() * c.height, a = r() * 6.28, l = (4 + r() * 10) * k; g.beginPath(); g.moveTo(x, y); g.quadraticCurveTo(x + Math.cos(a + 0.6) * l * 0.6, y + Math.sin(a + 0.6) * l * 0.6, x + Math.cos(a) * l, y + Math.sin(a) * l); g.stroke(); }
      g.globalAlpha = 1;
      return c;
    }
    _grain() {   // where pigment settles: a speckle of the paper's tooth
      const k = this.k, c = canvas(512 * k, 512 * k), g = c.getContext('2d'), r = rng(this.s.seed * 17 + 3);
      const img = g.createImageData(c.width, c.height), d = img.data;
      for (let i = 0; i < d.length; i += 4) { const v = r(); const a = v > 0.62 ? (v - 0.62) * 2.6 : 0; d[i] = d[i + 1] = d[i + 2] = 0; d[i + 3] = Math.round(a * 255); }
      g.putImageData(img, 0, 0);
      const c2 = canvas(c.width, c.height), g2 = c2.getContext('2d');
      g2.filter = 'blur(' + (0.6 * k).toFixed(2) + 'px)'; g2.drawImage(c, 0, 0);
      return c2;
    }
    clear() { this.ctx.globalCompositeOperation = 'source-over'; this.ctx.globalAlpha = 1; this.ctx.drawImage(this.paper, 0, 0); }

    // a wash is painted on its own layer (many slightly different films of paint, then the rim, the cloudiness, the
    // grain and the blooms), then laid on the sheet with multiply
    washLayer(op) {
      if (op._layer) return op._layer;
      const k = this.k, o = op.o, r = rng(op.seed);
      const strength = o.strength == null ? 0.8 : o.strength, edge = o.edge == null ? 3 : o.edge, soft = o.soft == null ? 1.6 : o.soft;
      const rim = o.rim == null ? 1 : o.rim, rimW = o.rimWidth == null ? Math.max(2.5, edge * 0.8) : o.rimWidth;
      const mottle = o.mottle == null ? 0.5 : o.mottle, grain = o.grain == null ? 0.08 : o.grain, layers = o.layers || Math.round(16 + strength * 10);
      const polys = op.shape;
      if (!polys.length) return null;
      const b = bounds(polys, edge * 4 + soft * 3 + 12);
      const L = canvas(b.w * k, b.h * k), g = L.getContext('2d');
      g.setTransform(k, 0, 0, k, -b.x * k, -b.y * k);
      const base = polys.map(p => deform(p, 2, edge * 1.2, r));
      const fillFor = () => {
        if (!op.stops) return rgba(op.c, 1);
        const axisX = o.axis === 'x', bb = bounds(polys, 0);
        const gr = axisX ? g.createLinearGradient(bb.x, 0, bb.x + bb.w, 0) : g.createLinearGradient(0, bb.y, 0, bb.y + bb.h);
        op.stops.forEach(([at, c]) => gr.addColorStop(clamp(at, 0, 1), rgba(c, 1)));
        return gr;
      };
      g.fillStyle = fillFor();
      // many thin films of paint, each edge a little different: the edge stays irregular but reads crisp
      const per = Math.min(0.9, strength * 1.05 / layers * 2.2), jitter = edge * 0.3 + 0.5;
      for (let i = 0; i < layers; i++) {
        g.globalAlpha = per * (0.55 + r() * 0.7);
        trace(g, base.map(p => deform(p, 2, jitter, r)));
        g.fill('nonzero');
      }
      const bb = bounds(polys, 0), area = bb.w * bb.h;
      // a few denser pools where more paint was laid
      g.save(); trace(g, base); g.clip('nonzero');
      const nBlot = Math.round(mottle * Math.min(40, 4 + area / 14000));
      for (let i = 0; i < nBlot; i++) {
        const x = bb.x + r() * bb.w, y = bb.y + r() * bb.h, rad = (0.06 + r() * 0.18) * Math.sqrt(area);
        const col = op.stops ? op.stops[Math.floor(r() * op.stops.length)][1] : op.c;
        g.globalAlpha = (0.05 + r() * 0.1) * strength; g.fillStyle = rgba(col, 1);
        trace(g, [deform(this.s.blob(x, y, rad, rad * (0.6 + r() * 0.6), { wobble: 0.3, seed: Math.floor(r() * 1e6) }).polys[0], 2, rad * 0.15, r)]);
        g.fill();
      }
      g.restore();
      // soften the film a little (the paper was damp)
      const L2 = canvas(L.width, L.height), g2 = L2.getContext('2d');
      g2.filter = 'blur(' + (soft * k).toFixed(2) + 'px)'; g2.drawImage(L, 0, 0); g2.filter = 'none';
      // cloudy unevenness: the paint dried thinner in patches
      if (mottle > 0) {
        const N = this.cloud, sc = Math.max(L.width, L.height) / N.width * (0.9 + r() * 0.5);
        g2.globalCompositeOperation = 'destination-out'; g2.globalAlpha = clamp(mottle * 0.55, 0, 0.8);
        g2.drawImage(N, -r() * N.width * sc * 0.3, -r() * N.height * sc * 0.3, N.width * sc, N.height * sc);
        g2.globalCompositeOperation = 'source-over'; g2.globalAlpha = 1;
      }
      // the drying rim: pigment carried to the edge as the wash dried, crisp and uneven
      if (rim > 0) {
        g2.save(); g2.setTransform(k, 0, 0, k, -b.x * k, -b.y * k);
        trace(g2, base); g2.clip('nonzero');
        g2.lineJoin = 'round'; g2.strokeStyle = rgba(op.stops ? op.stops[Math.floor(op.stops.length / 2)][1] : op.c, 1);
        g2.filter = 'blur(' + (0.7 * k).toFixed(2) + 'px)';
        for (let i = 0; i < 3; i++) {
          g2.globalAlpha = clamp(rim * strength * (0.34 - i * 0.09), 0, 1);
          g2.lineWidth = rimW * (0.7 + i * 0.8);
          trace(g2, base.map(p => deform(p, 1, edge * 0.2, r)));
          g2.stroke();
        }
        g2.restore();
      }
      // granulation: pigment caught in the paper's tooth
      if (grain > 0) {
        const T = canvas(L.width, L.height), gt = T.getContext('2d');
        const ox = Math.floor(r() * 256 * k), oy = Math.floor(r() * 256 * k);
        for (let x = -ox; x < T.width; x += this.grain.width) for (let y = -oy; y < T.height; y += this.grain.height) gt.drawImage(this.grain, x, y);
        gt.globalCompositeOperation = 'source-in';
        gt.fillStyle = op.stops ? (() => { const gg = gt.createLinearGradient(0, 0, 0, T.height); op.stops.forEach(([at, c]) => gg.addColorStop(clamp(at, 0, 1), rgba(c, 1))); return gg; })() : rgba(op.c, 1);
        gt.fillRect(0, 0, T.width, T.height);
        g2.globalCompositeOperation = 'source-atop'; g2.globalAlpha = clamp(grain * 1.4, 0, 1); g2.drawImage(T, 0, 0);
        g2.globalCompositeOperation = 'source-over'; g2.globalAlpha = 1;
      }
      // blooms: wetter paint pushed back into a drying wash, a pale centre with a frilly dark edge
      (o.blooms || []).forEach(([x, y, rad]) => {
        const bl = deform(this.s.blob(x, y, rad, rad * (0.8 + r() * 0.4), { wobble: 0.22, seed: Math.floor(r() * 1e6) }).polys[0], 2, rad * 0.12, r);
        g2.setTransform(k, 0, 0, k, -b.x * k, -b.y * k);
        g2.save(); g2.filter = 'blur(' + (rad * 0.25 * k).toFixed(2) + 'px)';
        g2.globalCompositeOperation = 'destination-out'; g2.globalAlpha = 0.45; g2.fillStyle = '#000'; trace(g2, [bl]); g2.fill();
        g2.restore();
        g2.globalCompositeOperation = 'source-atop'; g2.globalAlpha = 0.35 * strength; g2.strokeStyle = op.stops ? rgba(op.stops[0][1], 1) : rgba(op.c, 1);
        g2.lineWidth = Math.max(1.2, rad * 0.06); trace(g2, [deform(bl, 1, rad * 0.06, r)]); g2.stroke();
        g2.globalCompositeOperation = 'source-over'; g2.globalAlpha = 1; g2.setTransform(1, 0, 0, 1, 0, 0);
      });
      op._layer = { c: L2, x: b.x * k, y: b.y * k };
      return op._layer;
    }
    liftLayer(op) {
      if (op._layer) return op._layer;
      const k = this.k, o = op.o, r = rng(op.seed), soft = o.soft == null ? 3 : o.soft;
      const b = bounds(op.shape, soft * 4 + 8);
      const M = canvas(b.w * k, b.h * k), g = M.getContext('2d');
      g.setTransform(k, 0, 0, k, -b.x * k, -b.y * k);
      g.filter = 'blur(' + (soft * k * 0.6).toFixed(2) + 'px)';
      g.fillStyle = '#000'; trace(g, op.shape.map(p => deform(p, 2, 1.2, r))); g.fill('nonzero');
      g.setTransform(1, 0, 0, 1, 0, 0); g.filter = 'none';
      g.globalCompositeOperation = 'source-in'; g.drawImage(this.paper, -b.x * k, -b.y * k);
      op._layer = { c: M, x: b.x * k, y: b.y * k };
      return op._layer;
    }
    draw(op, p) {
      const g = this.ctx, k = this.k;
      p = p == null ? 1 : clamp(p, 0, 1);
      if (p <= 0) return;
      if (op.t === 'wash') {
        const L = this.washLayer(op); if (!L) return;
        g.globalCompositeOperation = 'multiply'; g.globalAlpha = p < 1 ? 1 - Math.pow(1 - p, 2) : 1;
        g.drawImage(L.c, L.x, L.y);
      } else if (op.t === 'lift') {
        const L = this.liftLayer(op);
        g.globalCompositeOperation = 'source-over'; g.globalAlpha = (op.o.amount == null ? 1 : op.o.amount) * p;
        g.drawImage(L.c, L.x, L.y);
      } else if (op.t === 'line' || op.t === 'dry') {
        this.stroke(op, p);
      } else if (op.t === 'spatter') {
        const r = rng(op.seed), n = op.o.n || 16, size = op.o.size || 2.4;
        g.globalCompositeOperation = 'multiply';
        const m = Math.ceil(n * p);
        for (let i = 0; i < n; i++) {
          const a = r() * 6.28, d = Math.abs(gauss(r)) * op.r * 0.6, sz = size * Math.exp(gauss(r) * 0.5), al = 0.45 + r() * 0.45;
          if (i >= m) continue;
          g.globalAlpha = al; g.fillStyle = rgba(op.c, 1);
          g.beginPath(); g.ellipse((op.x + Math.cos(a) * d) * k, (op.y + Math.sin(a) * d) * k, sz * k, sz * k * (0.8 + r() * 0.3), r() * 3, 0, 6.29); g.fill();
        }
      } else if (op.t === 'caption') {
        const o = op.o, size = o.size || 15, sp = o.spacing == null ? 0.32 : o.spacing;
        g.globalCompositeOperation = 'multiply'; g.globalAlpha = 0.85 * p; g.fillStyle = rgba(op.c, 1);
        g.font = (size * k) + 'px Georgia, "Times New Roman", serif'; g.textBaseline = 'alphabetic';
        const chars = [...op.text], widths = chars.map(ch => g.measureText(ch).width), gap = size * sp * k;
        const total = widths.reduce((a, b) => a + b, 0) + gap * (chars.length - 1);
        let x = (this.s.W * k - total) / 2; const y = (this.s.H - (o.bottom == null ? 48 : o.bottom)) * k;
        chars.forEach((ch, i) => { g.fillText(ch, x, y); x += widths[i] + gap; });
      }
      g.globalAlpha = 1; g.globalCompositeOperation = 'source-over';
    }
    // ink and dry brush: a hand-drawn line, wobbling, swelling and thinning, breaking where the pen lifts
    stroke(op, p) {
      const g = this.ctx, k = this.k, o = op.o, r = rng(op.seed), dry = op.t === 'dry';
      const width = o.width == null ? (dry ? 9 : 1.4) : o.width, wob = o.wobble == null ? (dry ? 0.8 : 1.2) : o.wobble;
      const breaks = o.breaks == null ? (dry ? 0 : 0.25) : o.breaks, strength = o.strength == null ? (dry ? 0.75 : 0.9) : o.strength;
      const pts = densify(op.pts, 2.2), n = pts.length, upto = Math.max(2, Math.floor(n * p));
      const nz = smoothNoise(r), nz2 = smoothNoise(r), gapN = smoothNoise(r);
      g.globalCompositeOperation = 'multiply'; g.strokeStyle = rgba(op.c, 1); g.lineCap = 'round';
      const off = [];
      for (let i = 0; i < n; i++) {
        const a = pts[Math.max(0, i - 1)], b = pts[Math.min(n - 1, i + 1)], len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
        const nx = -(b[1] - a[1]) / len, ny = (b[0] - a[0]) / len, t = i / 18, w = nz(t) * wob;
        off.push([pts[i][0] + nx * w, pts[i][1] + ny * w, nx, ny]);
      }
      if (!dry) {
        for (let i = 1; i < upto; i++) {
          const t = i / (n - 1), taper = Math.min(1, t * 6, (1 - t) * 6) * 0.65 + 0.35;
          if (breaks > 0 && gapN(i / 25) > 1 - breaks * 2.2) continue;
          g.globalAlpha = strength * (0.75 + nz2(i / 9) * 0.25);
          g.lineWidth = Math.max(0.4, width * taper * (0.85 + nz2(i / 14) * 0.3)) * k;
          g.beginPath(); g.moveTo(off[i - 1][0] * k, off[i - 1][1] * k); g.lineTo(off[i][0] * k, off[i][1] * k); g.stroke();
        }
      } else {
        // bristles across the stroke; each skips where the paper's tooth stands up
        const bristles = Math.max(4, Math.round(width / 1.3));
        for (let j = 0; j < bristles; j++) {
          const across = (j / (bristles - 1) - 0.5) * width, bn = smoothNoise(r), keep = 0.25 + r() * 0.3;
          g.lineWidth = (1 + r() * 0.8) * k;
          for (let i = 1; i < upto; i++) {
            const t = i / (n - 1), taper = Math.min(1, t * 4, (1 - t) * 3);
            if (bn(i / 6 + j) < -keep * 2 + 0.6 * (1 - taper) || r() < 0.12) continue;
            const a = off[i - 1], b = off[i], s = across * (0.6 + taper * 0.4);
            g.globalAlpha = strength * (0.35 + r() * 0.45);
            g.beginPath(); g.moveTo((a[0] + a[2] * s) * k, (a[1] + a[3] * s) * k); g.lineTo((b[0] + b[2] * s) * k, (b[1] + b[3] * s) * k); g.stroke();
          }
        }
      }
      g.globalAlpha = 1; g.globalCompositeOperation = 'source-over';
    }
    renderAll() { this.clear(); this.s.ops.forEach(op => this.draw(op, 1)); return this.c; }
  }

  function record(fn, W, H, seed) {
    const sheet = new Sheet(W, H, seed, 1);
    try { fn(sheet); } catch (e) { console.error('watercolor-kit: the painting script failed', e); sheet.error = e; }
    return sheet;
  }
  function render(fn, opts) {
    opts = opts || {};
    const W = opts.width || 900, H = opts.height || 1200, seed = opts.seed == null ? 7 : opts.seed;
    return new Painter(record(fn, W, H, seed), opts.scale || 1).renderAll();
  }

  // ---- the element
  const CSS = `
    :host { display: block; position: relative; flex: none; width: var(--wc-w, 900px); height: var(--wc-h, 1200px); background: rgb(251,246,236); }
    canvas { display: block; width: 100%; height: 100%; }
    .bar { position: absolute; right: 12px; bottom: 12px; display: flex; gap: 6px; opacity: 0; transition: opacity .2s; font: 12px/1 system-ui, "Segoe UI", sans-serif; }
    :host(:hover) .bar { opacity: 1; }
    :host(:not([controls])) .bar { display: none; }
    .bar button { height: 28px; padding: 0 10px; border-radius: 6px; border: 1px solid rgba(0,0,0,.15); background: rgba(255,255,255,.9); color: #333; font: inherit; cursor: pointer; }
    .err { position: absolute; left: 16px; right: 16px; bottom: 16px; padding: 10px 12px; border-radius: 8px; background: #fbe9e7; color: #8a1f11; font: 13px/1.4 system-ui, sans-serif; white-space: pre-wrap; }
    @media print { .bar { display: none; } }`;

  class WatercolorPainting extends HTMLElement {
    static get observedAttributes() { return ['width', 'height', 'seed']; }
    constructor() {
      super();
      this.attachShadow({ mode: 'open' }).innerHTML = '<style>' + CSS + '</style><canvas></canvas>' +
        '<div class="bar"><button type="button" data-a="again" title="Watch it being painted again">Paint again</button>' +
        '<button type="button" data-a="png" title="Download the painting as a PNG, twice the size">PNG</button></div>';
      this._canvas = this.shadowRoot.querySelector('canvas');
      this.shadowRoot.querySelector('.bar').addEventListener('click', e => {
        const a = e.target.closest('button') && e.target.closest('button').dataset.a;
        if (a === 'again') this.replay();
        else if (a === 'png') this.png(2).then(b => { const l = document.createElement('a'); l.href = URL.createObjectURL(b); l.download = (this.getAttribute('name') || 'watercolor') + '.png'; l.click(); setTimeout(() => URL.revokeObjectURL(l.href), 4000); });
      });
      this._print = window.matchMedia('print');
      this._onPrint = e => { if (e.matches) this.finish(); };
    }
    get _W() { return parseFloat(this.getAttribute('width')) || 900; }
    get _H() { return parseFloat(this.getAttribute('height')) || 1200; }
    get _seed() { const s = parseInt(this.getAttribute('seed'), 10); return isNaN(s) ? 7 : s; }
    connectedCallback() { this._size(); this._print.addEventListener('change', this._onPrint); if (this._fn) this._start(); }
    disconnectedCallback() { this._print.removeEventListener('change', this._onPrint); cancelAnimationFrame(this._raf); }
    attributeChangedCallback() { this._size(); if (this._fn && this.isConnected) this._start(); }
    _size() { this.style.setProperty('--wc-w', this._W + 'px'); this.style.setProperty('--wc-h', this._H + 'px'); }
    set paint(fn) { this._fn = fn; if (this.isConnected) this._start(); }
    get paint() { return this._fn; }
    get ops() { return this._sheet ? this._sheet.ops.length : 0; }
    _start() {
      cancelAnimationFrame(this._raf);
      const scale = Math.min(2, Math.max(1, window.devicePixelRatio || 1));
      this._sheet = record(this._fn, this._W, this._H, this._seed);
      this._painter = new Painter(this._sheet, scale);
      this._canvas.width = this._painter.c.width; this._canvas.height = this._painter.c.height;
      const old = this.shadowRoot.querySelector('.err'); if (old) old.remove();
      if (this._sheet.error) { const e = document.createElement('div'); e.className = 'err'; e.textContent = 'The painting script failed: ' + this._sheet.error.message; this.shadowRoot.appendChild(e); }
      if (STILL || this._print.matches) this.finish(); else this.replay();
    }
    finish() {
      if (!this._painter) return;
      cancelAnimationFrame(this._raf);
      this._painter.renderAll();
      this._show();
      this.setAttribute('data-painted', '');
      this.dispatchEvent(new CustomEvent('painted'));
    }
    _show() { const g = this._canvas.getContext('2d'); g.clearRect(0, 0, this._canvas.width, this._canvas.height); g.drawImage(this._painter.c, 0, 0); }
    // replay in painting order: each wash blooms in, each line draws from its start to its end
    replay() {
      if (!this._painter) return;
      cancelAnimationFrame(this._raf);
      const ops = this._sheet.ops, P = this._painter, dur = (parseFloat(this.getAttribute('duration')) || 8) * 1000;
      const total = ops.reduce((a, op) => a + op.w, 0) || 1;
      const starts = []; let acc = 0; ops.forEach(op => { starts.push(acc / total); acc += op.w; });
      const base = canvas(P.c.width, P.c.height), bg = base.getContext('2d');
      P.clear(); bg.drawImage(P.c, 0, 0);
      let done = 0, t0 = null;
      this.removeAttribute('data-painted');
      const step = ts => {
        if (t0 === null) t0 = ts;
        const f = Math.min(1, (ts - t0) / dur);
        while (done < ops.length && (done + 1 >= ops.length ? f >= 1 : f >= starts[done + 1])) {
          P.ctx.drawImage(base, 0, 0); P.draw(ops[done], 1); bg.drawImage(P.c, 0, 0); done++;
        }
        P.ctx.drawImage(base, 0, 0);
        if (done < ops.length) { const a = starts[done], b = done + 1 < ops.length ? starts[done + 1] : 1; P.draw(ops[done], (f - a) / ((b - a) || 1)); }
        this._show();
        if (f < 1) this._raf = requestAnimationFrame(step);
        else { this.setAttribute('data-painted', ''); this.dispatchEvent(new CustomEvent('painted')); }
      };
      this._raf = requestAnimationFrame(step);
    }
    png(scale) {
      const c = new Painter(record(this._fn, this._W, this._H, this._seed), scale || 2).renderAll();
      return new Promise(res => c.toBlob(res, 'image/png'));
    }
  }

  window.WatercolorKit = { render, pigments: Object.keys(PIGMENTS).concat(Object.keys(BRAND)) };
  if (!customElements.get('watercolor-painting')) customElements.define('watercolor-painting', WatercolorPainting);
})();
