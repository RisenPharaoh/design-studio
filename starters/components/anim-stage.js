/* anim-stage.js — Design Studio's animation engine (written for Design Studio; it speaks the seek-event contract
 * Claude Design documents for exportable video, so the studio's timeline and video export drive it).
 *
 * The whole animation is ONE set of elements on one stage, drawn as a pure function of one authored-time clock T.
 * Nothing mounts or unmounts at a scene boundary: an element that crosses scenes simply moves.
 *
 * Usage (a plain .html page):
 *   <div id="stage" style="width:1280px;height:720px">…every element, written as static HTML…</div>
 *   <script>window.OM_SCENES = '[{"name":"Opening","dur":2.5},{"name":"Details","dur":3},{"name":"Close","dur":2}]';</script>
 *   <script>window.OM_PLAYBACK = '{"loop":true}';</script>
 *   <script src="anim-stage.js"></script>
 *   <script>
 *     const MOTION = { enter: AnimStage.ease.out, draw: AnimStage.ease.inOut, pop: AnimStage.ease.back };
 *     AnimStage.mount('#stage', (T, CUES, M) => {
 *       M.tween('#title', { opacity: [0, 1], y: [24, 0] }, CUES.Opening + 0.3, 0.8, MOTION.enter);
 *       M.shot('#closing', CUES.Close, CUES.end);
 *     });
 *   </script>
 *
 * OM_SCENES is the outline: each scene's name and its AUTHORED length in seconds. Write it first, as one line of
 * JSON in a plain inline <script> (the studio's timeline reads and rewrites it there). CUES.<Name> is the authored
 * second a scene starts; CUES.end is the authored total. Key every motion to T and CUES, never to your own clock.
 * OM_PLAYBACK holds what the timeline edits: {"loop":true,"durs":{"Details":4.5}} plays the Details scene's same
 * authored slice over 4.5 s instead of 3 (trim or speed); remove a name to play it at its authored length.
 *
 * The motion function runs on every frame with (T, CUES, M):
 *   M.tween(sel, props, start, dur, ease)  props: opacity, x, y, scale, scaleX, scaleY, rotate (deg), blur (px),
 *                                          each [from, to]; before `start` the from value holds (unless an earlier
 *                                          tween already set it), after start + dur the to value holds.
 *   M.shot(sel, from, to)                  visible only from `from` to `to` (an authored hard cut).
 *   M.captions(sel, [[start, end, text], …]) one caption at a time, fading in and out.
 *   M.type(sel, text, start, dur)          types the text out.     M.count(sel, from, to, start, dur, digits)
 *   M.camera(sel, [{t, x, y, scale}, …], ease)  a slow push-in or pan on a group (keep something always moving).
 *   M.at(start, dur, ease) -> 0..1          M.lerp(a, b, p)        M.set(sel, props)
 *   AnimStage.ease: linear, in, out, inOut, back, backIn, elastic, expoOut, sine.
 *
 * The stage carries data-om-exportable-video-with-duration-secs and listens for the "data-om-seek-to-time-frame"
 * event ({time} in playback seconds): the studio's timeline and its video export seek with it. Standalone, the page
 * shows its own play, scrub and loop controls. ?still=2.5 holds that playback second; ?picture=1 (the studio's
 * pictures) shows the last frame.
 */
(function () {
  'use strict';
  var params = new URLSearchParams(location.search);
  var IN_STUDIO = params.has('studio');
  var EXPORTING = params.has('export');
  var ATTR = 'data-om-exportable-video-with-duration-secs';
  var SEEK = 'data-om-seek-to-time-frame';

  var ease = {
    linear: function (p) { return p; },
    in: function (p) { return p * p * p; },
    out: function (p) { return 1 - Math.pow(1 - p, 3); },
    inOut: function (p) { return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; },
    back: function (p) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); },
    backIn: function (p) { var c1 = 1.70158, c3 = c1 + 1; return c3 * p * p * p - c1 * p * p; },
    elastic: function (p) { if (p === 0 || p === 1) return p; return Math.pow(2, -10 * p) * Math.sin((p * 10 - 0.75) * (2 * Math.PI) / 3) + 1; },
    expoOut: function (p) { return p === 1 ? 1 : 1 - Math.pow(2, -10 * p); },
    sine: function (p) { return -(Math.cos(Math.PI * p) - 1) / 2; }
  };
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function parse(v, fallback) {
    if (v == null) return fallback;
    if (typeof v === 'string') { try { return JSON.parse(v); } catch (e) { console.warn('anim-stage: could not read', v); return fallback; } }
    return v;
  }

  // authored scenes and playback lengths -> cue table and the map between playback time and authored time
  function timeline(scenesIn, playbackIn) {
    var scenes = (parse(scenesIn, []) || []).filter(function (s) { return s && s.name && s.dur > 0; });
    if (!scenes.length) scenes = [{ name: 'Scene', dur: 5 }];
    var pb = parse(playbackIn, {}) || {};
    var durs = pb.durs || {};
    var cues = {}, list = [], a = 0, p = 0;
    scenes.forEach(function (s) {
      var pd = durs[s.name] > 0 ? +durs[s.name] : +s.dur;
      cues[s.name] = a;
      list.push({ name: s.name, label: s.label || s.name, a0: a, adur: +s.dur, p0: p, pdur: pd });
      a += +s.dur; p += pd;
    });
    cues.end = a;
    return { scenes: list, cues: cues, authored: a, total: Math.min(300, p), loop: pb.loop !== false };
  }
  function toAuthored(tl, t) {
    t = clamp(t, 0, tl.total);
    for (var i = 0; i < tl.scenes.length; i++) {
      var s = tl.scenes[i];
      if (t < s.p0 + s.pdur || i === tl.scenes.length - 1) return s.a0 + clamp((t - s.p0) / (s.pdur || 1), 0, 1) * s.adur;
    }
    return tl.authored;
  }

  function Motion(root) {
    this.root = root;
    this.cache = {};
    this.state = new Map();
    this.T = 0;
  }
  Motion.prototype.els = function (sel) {
    if (!sel) return [];
    if (sel.nodeType === 1) return [sel];
    if (!this.cache[sel]) this.cache[sel] = Array.prototype.slice.call(this.root.querySelectorAll(sel));
    return this.cache[sel];
  };
  Motion.prototype.slot = function (el) {
    var s = this.state.get(el);
    if (!s) { s = {}; this.state.set(el, s); }
    return s;
  };
  Motion.prototype.at = function (start, dur, fn) { return (fn || ease.linear)(clamp((this.T - start) / (dur || 1e-6), 0, 1)); };
  Motion.prototype.lerp = function (a, b, p) { return a + (b - a) * p; };
  Motion.prototype.tween = function (sel, props, start, dur, fn) {
    var T = this.T, self = this;
    var p = (fn || ease.inOut)(clamp((T - start) / (dur || 1e-6), 0, 1));
    this.els(sel).forEach(function (el) {
      var s = self.slot(el);
      Object.keys(props).forEach(function (k) {
        var v = props[k];
        if (!Array.isArray(v)) v = [v, v];
        if (T < start && (k in s)) return;   // an earlier tween owns this value until this one starts
        s[k] = v[0] + (v[1] - v[0]) * p;
      });
    });
  };
  Motion.prototype.set = function (sel, props) {
    var self = this;
    this.els(sel).forEach(function (el) { var s = self.slot(el); Object.keys(props).forEach(function (k) { s[k] = props[k]; }); });
  };
  Motion.prototype.shot = function (sel, from, to) {
    // a shot that runs to the end stays on for the very last frame
    var on = this.T >= from && (to == null || this.T < to || (to >= this._end - 1e-9 && this.T >= this._end));
    var self = this;
    this.els(sel).forEach(function (el) { self.slot(el).visible = on; });
  };
  Motion.prototype.captions = function (sel, list) {
    var T = this.T, text = '', op = 0;
    for (var i = 0; i < list.length; i++) {
      var c = list[i];
      if (T >= c[0] && T < c[1]) { text = c[2]; op = Math.min(1, (T - c[0]) / 0.25, (c[1] - T) / 0.25); break; }
    }
    var self = this;
    this.els(sel).forEach(function (el) { var s = self.slot(el); s.text = text; s.opacity = op; });
  };
  Motion.prototype.type = function (sel, text, start, dur) {
    var n = Math.round(clamp((this.T - start) / (dur || 1e-6), 0, 1) * text.length);
    var self = this;
    this.els(sel).forEach(function (el) { self.slot(el).text = text.slice(0, n); });
  };
  Motion.prototype.count = function (sel, from, to, start, dur, digits) {
    var v = from + (to - from) * ease.out(clamp((this.T - start) / (dur || 1e-6), 0, 1));
    var t = v.toLocaleString('en-US', { minimumFractionDigits: digits || 0, maximumFractionDigits: digits || 0 });
    var self = this;
    this.els(sel).forEach(function (el) { self.slot(el).text = t; });
  };
  Motion.prototype.camera = function (sel, keys, fn) {
    if (!keys || !keys.length) return;
    var T = this.T, a = keys[0], b = keys[keys.length - 1];
    for (var i = 1; i < keys.length; i++) { if (T <= keys[i].t) { a = keys[i - 1]; b = keys[i]; break; } }
    var p = T <= a.t ? 0 : T >= b.t ? 1 : (fn || ease.sine)((T - a.t) / ((b.t - a.t) || 1e-6));
    var v = function (k, d) { var x = a[k] == null ? d : a[k], y = b[k] == null ? d : b[k]; return x + (y - x) * p; };
    this.set(sel, { x: v('x', 0), y: v('y', 0), scale: v('scale', 1) });
  };
  Motion.prototype.apply = function () {
    this.state.forEach(function (s, el) {
      if ('opacity' in s) el.style.opacity = String(+s.opacity.toFixed(4));
      if ('x' in s || 'y' in s || 'scale' in s || 'scaleX' in s || 'scaleY' in s || 'rotate' in s) {
        var sc = s.scale == null ? 1 : s.scale;
        el.style.transform = 'translate(' + (s.x || 0).toFixed(2) + 'px,' + (s.y || 0).toFixed(2) + 'px) rotate(' + (s.rotate || 0).toFixed(3) + 'deg) scale(' +
          (sc * (s.scaleX == null ? 1 : s.scaleX)).toFixed(4) + ',' + (sc * (s.scaleY == null ? 1 : s.scaleY)).toFixed(4) + ')';
      }
      if ('blur' in s) el.style.filter = s.blur > 0.01 ? 'blur(' + s.blur.toFixed(2) + 'px)' : 'none';
      if ('visible' in s) el.style.visibility = s.visible ? '' : 'hidden';
      if ('text' in s && el.textContent !== s.text) el.textContent = s.text;
    });
  };

  var TRANSPORT_CSS =
    '.anim-transport{display:flex;align-items:center;gap:10px;margin:14px auto 0;font:13px/1 system-ui,"Segoe UI",sans-serif;color:#333;user-select:none}' +
    '.anim-transport button{height:30px;min-width:76px;border:1px solid rgba(0,0,0,.18);border-radius:6px;background:#fff;font:inherit;cursor:pointer}' +
    '.anim-transport .track{position:relative;flex:1;height:30px;cursor:pointer}' +
    '.anim-transport .scene{position:absolute;top:4px;bottom:4px;border-radius:4px;background:rgba(0,0,0,.07);overflow:hidden;font-size:11px;line-height:22px;padding:0 6px;color:#555;white-space:nowrap;box-sizing:border-box;border-right:2px solid #fff}' +
    '.anim-transport .head{position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:#d0402a;pointer-events:none}' +
    '.anim-transport output{width:74px;text-align:right;font-variant-numeric:tabular-nums}' +
    '@media print{.anim-transport{display:none}}';

  function mount(selector, motionFn, opts) {
    opts = opts || {};
    var root = typeof selector === 'string' ? document.querySelector(selector) : selector;
    if (!root) throw new Error('anim-stage: no element matches ' + selector);
    var tl = timeline(opts.scenes || window.OM_SCENES, opts.playback || window.OM_PLAYBACK);
    var M = new Motion(root);
    var now = 0, playing = !IN_STUDIO && !EXPORTING, last = null, held = false, raf = 0;
    root.setAttribute(ATTR, String(+tl.total.toFixed(3)));
    root.setAttribute('data-anim-scenes', JSON.stringify(tl.scenes.map(function (s) { return { name: s.name, label: s.label, dur: s.adur, play: s.pdur }; })));

    var ui = null;
    if (!IN_STUDIO && !EXPORTING && !params.has('picture') && opts.controls !== false) ui = transport();

    function draw(t) {
      now = clamp(t, 0, tl.total);
      M.T = toAuthored(tl, now);
      M._end = tl.authored;
      M.state.clear();
      motionFn(M.T, tl.cues, M);
      M.apply();
      var label = (root.getAttribute('data-label') || 'Animation') + ' ' + now.toFixed(1) + 's';
      if (Math.floor(now) !== Math.floor(draw.lastLabel || -1)) { root.setAttribute('data-screen-label', label); draw.lastLabel = now; }
      if (ui) ui.update();
    }
    function tick(ts) {
      raf = 0;
      if (playing && !held) {
        if (last !== null) now += (ts - last) / 1000;
        if (now >= tl.total) {
          if (tl.loop) now = now % (tl.total || 1);
          else { now = tl.total; playing = false; }
        }
        draw(now);
      }
      last = ts;
      if (playing) raf = requestAnimationFrame(tick);
    }
    function play() { if (now >= tl.total) now = 0; playing = true; held = false; last = null; if (!raf) raf = requestAnimationFrame(tick); if (ui) ui.update(); }
    function pause() { playing = false; if (ui) ui.update(); }

    // the host (studio timeline, video export) seeks: pause and draw exactly that moment
    root.addEventListener(SEEK, function (e) {
      var d = e.detail || {};
      var t = typeof d.time === 'number' ? d.time : (typeof d.frame === 'number' && d.fps ? d.frame / d.fps : 0);
      playing = false; held = true;
      draw(t);
    });
    // the studio's timeline can change playback lengths live (before it saves them to OM_PLAYBACK)
    window.addEventListener('message', function (e) {
      var d = e.data;
      if (!d || d.type !== '__anim_playback') return;
      tl = timeline(opts.scenes || window.OM_SCENES, d.playback);
      root.setAttribute(ATTR, String(+tl.total.toFixed(3)));
      root.setAttribute('data-anim-scenes', JSON.stringify(tl.scenes.map(function (s) { return { name: s.name, label: s.label, dur: s.adur, play: s.pdur }; })));
      if (ui) ui.rebuild();
      draw(Math.min(now, tl.total));
    });

    function transport() {
      var st = document.createElement('style'); st.textContent = TRANSPORT_CSS; document.head.appendChild(st);
      var bar = document.createElement('div');
      bar.className = 'anim-transport';
      bar.style.width = root.offsetWidth + 'px';
      bar.innerHTML = '<button type="button" class="pp">Pause</button><div class="track"></div><output>0.0 s</output><label><input type="checkbox" class="lp"> Loop</label>';
      root.insertAdjacentElement('afterend', bar);
      var pp = bar.querySelector('.pp'), track = bar.querySelector('.track'), out = bar.querySelector('output'), lp = bar.querySelector('.lp');
      var head = document.createElement('div'); head.className = 'head';
      function rebuild() {
        track.innerHTML = '';
        tl.scenes.forEach(function (s) {
          var d = document.createElement('div'); d.className = 'scene';
          d.style.left = (s.p0 / tl.total * 100) + '%'; d.style.width = (s.pdur / tl.total * 100) + '%';
          d.textContent = s.label; d.title = s.label + ' · ' + s.pdur.toFixed(1) + ' s';
          track.appendChild(d);
        });
        track.appendChild(head);
        lp.checked = tl.loop;
      }
      rebuild();
      pp.onclick = function () { if (playing) pause(); else play(); };
      lp.onchange = function () { tl.loop = lp.checked; };
      var scrub = function (e) { var r = track.getBoundingClientRect(); playing = false; held = false; draw(clamp((e.clientX - r.left) / r.width, 0, 1) * tl.total); };
      track.addEventListener('pointerdown', function (e) { track.setPointerCapture(e.pointerId); scrub(e); track.onpointermove = scrub; });
      track.addEventListener('pointerup', function () { track.onpointermove = null; });
      return {
        rebuild: rebuild,
        update: function () {
          head.style.left = (now / (tl.total || 1) * 100) + '%';
          out.value = now.toFixed(1) + ' s';
          pp.textContent = playing ? 'Pause' : 'Play';
        }
      };
    }

    // standalone: fit a stage that is wider than the window
    if (!IN_STUDIO && !EXPORTING && !params.has('picture')) {
      var fit = function () {
        var w = root.offsetWidth, avail = document.documentElement.clientWidth - 32;
        var s = w > avail ? avail / w : 1;
        root.style.zoom = s < 1 ? String(s) : '';
        if (ui) ui.update();
      };
      window.addEventListener('resize', fit); fit();
    }

    var still = params.get('still');
    if (still === null && params.has('picture')) still = String(tl.total);
    if (still !== null) { playing = false; held = true; draw(parseFloat(still) || 0); }
    else draw(0);
    window.matchMedia('print').addEventListener('change', function (e) { if (e.matches) draw(tl.total); });   // print shows the last frame
    if (playing) raf = requestAnimationFrame(tick);

    var api = {
      play: play, pause: pause,
      seek: function (t) { playing = false; draw(t); },
      get time() { return now; }, get duration() { return tl.total; },
      get cues() { return tl.cues; }, get scenes() { return tl.scenes; }, root: root
    };
    window.__animStage = api;
    return api;
  }

  window.AnimStage = { mount: mount, ease: ease, timeline: timeline };
})();
