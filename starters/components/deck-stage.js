/* deck-stage.js — Design Studio's slide-deck shell (written for Design Studio; it follows the contract Claude
 * Design documents for its own deck starter, so decks from either work in both).
 *
 * Usage:
 *   <style>deck-stage:not(:defined){visibility:hidden}</style>
 *   <deck-stage width="1920" height="1080">
 *     <section data-label="Title" data-speaker-notes="What the presenter says on this slide.">…</section>
 *     <section data-label="Agenda">…</section>
 *   </deck-stage>
 *   <script src="deck-stage.js"></script>
 *
 * - One <section> per slide, written as static HTML (each text in its own element) so it can be edited in place.
 *   Never set position, inset, width or height on a <section>: the component sizes and places every slide.
 * - data-label names the slide (the rail, Present, the PowerPoint export); data-speaker-notes holds what the
 *   presenter says (the studio shows it under the slide and in the presenter view); data-deck-skip leaves a slide
 *   out of Present, print and export without deleting it.
 * - On screen: one slide at a time, scaled to fit, with a thumbnail rail, a counter, arrow keys, Home/End,
 *   N for the notes and R for the rail. Present mode (?present=1): full screen, click or keys to move.
 *   ?layout=list (and the studio's measuring, pictures and slide export) shows every slide stacked at full size.
 * - Print: one slide per sheet, a 1920 x 1080 slide on a 13.33 x 7.5 in sheet (the slide's size / 144 in).
 * - Script: document.querySelector('deck-stage').goTo(n) (0-based), .next(), .prev(), .index, .slides.
 *   The page posts {slideIndexChanged, deckTotal, deckSkipped} to itself and to its host on every change.
 * - The `noscale` attribute shows the current slide at its authored size at the top left (for captures).
 */
(() => {
  if (window.customElements.get('deck-stage')) return;
  const params = new URLSearchParams(location.search);
  const IN_STUDIO = params.has('studio');
  const PRESENT = params.get('present') === '1';
  const FORCE_LIST = params.get('layout') === 'list' || ['measure', 'picture', 'pptx', 'el'].some(k => params.has(k));
  // ?only=N (the studio's one-slide captures: PowerPoint, PNG): the Nth shown slide alone, full size, top left
  const ONLY = params.has('only') ? Math.max(0, parseInt(params.get('only'), 10) || 0) : null;
  const START = params.get('slide');
  const KEY = 'deck-stage:' + location.pathname;
  const SLIDE_LOOK = ['display', 'flex-direction', 'flex-wrap', 'justify-content', 'align-items', 'align-content', 'gap', 'row-gap', 'column-gap',
    'grid-template-columns', 'grid-template-rows', 'grid-template-areas', 'place-items', 'background-color', 'background-image', 'background-size',
    'background-position', 'background-repeat', 'color', 'font-family', 'font-size', 'font-weight', 'font-style', 'line-height', 'letter-spacing',
    'text-align', 'padding-top', 'padding-right', 'padding-bottom', 'padding-left', 'border-top', 'border-right', 'border-bottom', 'border-left'];

  const SHADOW_CSS = `
    :host { display: block; box-sizing: border-box; --deck-w: 1920px; --deck-h: 1080px; }
    :host([data-layout="deck"]) { position: fixed; inset: 0; background: var(--deck-backdrop, #eceae3); z-index: 0; }
    :host([data-layout="deck"][data-present]) { background: #000; }
    .root { position: absolute; inset: 0; display: flex; }
    .rail { flex: none; width: 196px; overflow-y: auto; padding: 14px 12px 40px; box-sizing: border-box;
      background: rgba(255,255,255,.55); border-right: 1px solid rgba(0,0,0,.08); display: flex; flex-direction: column; gap: 12px;
      font: 12px/1.3 system-ui, "Segoe UI", sans-serif; color: #444; }
    :host([data-rail="off"]) .rail, :host([data-present]) .rail { display: none; }
    .thumb { position: relative; display: flex; gap: 6px; align-items: flex-start; cursor: pointer; border: 0; background: none; padding: 0; text-align: left; font: inherit; color: inherit; }
    .thumb .n { width: 16px; flex: none; text-align: right; padding-top: 2px; color: #888; font-variant-numeric: tabular-nums; }
    .thumb .box { position: relative; width: 150px; flex: none; overflow: hidden; border-radius: 3px; background: #fff;
      box-shadow: 0 0 0 1px rgba(0,0,0,.12); }
    .thumb .inner { position: absolute; left: 0; top: 0; transform-origin: 0 0; pointer-events: none; }
    .thumb .inner > * { position: relative !important; inset: auto !important; width: var(--deck-w) !important; height: var(--deck-h) !important; margin: 0 !important; overflow: hidden; box-sizing: border-box; }
    .thumb[aria-current="true"] .box { box-shadow: 0 0 0 2px #2f6fd6; }
    .thumb.skip .box { opacity: .35; }
    .thumb.skip .n::after { content: "skip"; display: block; font-size: 9px; letter-spacing: .04em; color: #b04a2f; }
    .thumb .lbl { display: none; }
    .view { position: relative; flex: 1; overflow: hidden; }
    .frame { position: absolute; left: 0; top: 0; width: var(--deck-w); height: var(--deck-h); transform-origin: 0 0; box-shadow: 0 14px 44px rgba(0,0,0,.18); background: #fff; }
    :host([data-present]) .frame { box-shadow: none; }
    ::slotted(section) { position: absolute !important; inset: 0 !important; width: var(--deck-w) !important; height: var(--deck-h) !important; margin: 0 !important; box-sizing: border-box; overflow: hidden; }
    @media screen { :host([data-layout="deck"]) ::slotted(section:not([data-deck-active])) { display: none !important; } }
    .hud { position: absolute; left: 50%; bottom: 14px; transform: translateX(-50%); display: flex; align-items: center; gap: 4px;
      padding: 4px; border-radius: 999px; background: rgba(28,27,25,.78); color: #fff; font: 12px/1 system-ui, "Segoe UI", sans-serif;
      opacity: 0; transition: opacity .25s; user-select: none; }
    .view:hover .hud, :host([data-hud="on"]) .hud { opacity: 1; }
    :host([data-hud="off"]) .hud { display: none; }
    .hud button { height: 26px; min-width: 26px; padding: 0 9px; border: 0; border-radius: 999px; background: transparent; color: inherit; font: inherit; cursor: pointer; }
    .hud button:hover { background: rgba(255,255,255,.16); }
    .hud .count { padding: 0 8px; font-variant-numeric: tabular-nums; }
    :host([data-present]) .hud .tool { display: none; }
    .notes { position: absolute; left: 24px; right: 24px; bottom: 56px; max-height: 34%; overflow: auto; padding: 14px 18px; border-radius: 10px;
      background: rgba(28,27,25,.88); color: #f3f1ec; font: 15px/1.5 system-ui, "Segoe UI", sans-serif; white-space: pre-wrap; }
    .notes[hidden] { display: none; }
    .menu { position: absolute; z-index: 5; min-width: 150px; padding: 4px; border-radius: 8px; background: #fff; box-shadow: 0 8px 28px rgba(0,0,0,.22);
      font: 13px/1.2 system-ui, "Segoe UI", sans-serif; }
    .menu button { display: block; width: 100%; padding: 7px 10px; border: 0; background: none; text-align: left; font: inherit; border-radius: 5px; cursor: pointer; color: #222; }
    .menu button:hover { background: #eef3fb; }
    .menu button.danger { color: #b3261e; }
    :host([data-layout="only"]) { position: static; padding: 0; background: none; }
    :host([data-layout="only"]) .root { position: static; display: block; }
    :host([data-layout="only"]) .rail, :host([data-layout="only"]) .hud, :host([data-layout="only"]) .notes { display: none; }
    :host([data-layout="only"]) .frame { position: static; transform: none !important; box-shadow: none; }
    :host([data-layout="only"]) ::slotted(section) { position: relative !important; inset: auto !important; }
    :host([data-layout="only"]) ::slotted(section:not([data-deck-active])) { display: none !important; }
    :host([data-layout="list"]) { padding: 40px 0; background: var(--deck-backdrop, #eceae3); }
    :host([data-layout="list"]) .root { position: static; display: block; }
    :host([data-layout="list"]) .rail, :host([data-layout="list"]) .hud, :host([data-layout="list"]) .notes { display: none; }
    :host([data-layout="list"]) .view { overflow: visible; }
    :host([data-layout="list"]) .frame { position: static; transform: none !important; width: auto; height: auto; box-shadow: none; background: none;
      display: flex; flex-direction: column; align-items: center; gap: 40px; }
    :host([data-layout="list"]) ::slotted(section) { position: relative !important; inset: auto !important; flex: none; box-shadow: 0 14px 44px rgba(0,0,0,.16); }
    @media print {
      :host, :host([data-layout]) { position: static !important; display: block !important; padding: 0 !important; background: none !important; }
      .root { position: static !important; display: block !important; }
      .rail, .hud, .notes, .menu { display: none !important; }
      .view { overflow: visible !important; }
      .frame { position: static !important; transform: none !important; width: auto !important; height: auto !important; box-shadow: none !important; background: none !important; display: block !important; }
      ::slotted(section) { position: relative !important; inset: auto !important; display: block !important; zoom: var(--deck-print-zoom, 0.666667);
        break-after: page; break-inside: avoid; box-shadow: none !important; }
      ::slotted(section[data-deck-skip]) { display: none !important; }
    }`;

  class DeckStage extends HTMLElement {
    static get observedAttributes() { return ['width', 'height', 'noscale', 'layout']; }

    constructor() {
      super();
      this._i = 0;
      this._ready = false;
      const root = this.attachShadow({ mode: 'open' });
      root.innerHTML = '<style>' + SHADOW_CSS + '</style><div class="styles"></div>' +
        '<div class="root"><nav class="rail" aria-label="Slides"></nav><div class="view">' +
        '<div class="frame"><slot></slot></div>' +
        '<div class="hud" role="toolbar" aria-label="Slide controls">' +
        '<button class="prev" type="button" title="Previous slide (Left arrow)">&#8249;</button><span class="count">1 / 1</span>' +
        '<button class="next" type="button" title="Next slide (Right arrow)">&#8250;</button>' +
        '<button class="tool notesBtn" type="button" title="Speaker notes (N)">Notes</button>' +
        '<button class="tool railBtn" type="button" title="Slide rail (R)">Slides</button></div>' +
        '<div class="notes" hidden></div></div></div>';
      this._rail = root.querySelector('.rail');
      this._view = root.querySelector('.view');
      this._frame = root.querySelector('.frame');
      this._count = root.querySelector('.count');
      this._notes = root.querySelector('.notes');
      root.querySelector('.prev').onclick = e => { e.stopPropagation(); this.prev(); };
      root.querySelector('.next').onclick = e => { e.stopPropagation(); this.next(); };
      root.querySelector('.notesBtn').onclick = e => { e.stopPropagation(); this.toggleNotes(); };
      root.querySelector('.railBtn').onclick = e => { e.stopPropagation(); this.toggleRail(); };
      this._onResize = () => this._fit();
      this._onKey = e => this._key(e);
      this._onMsg = e => this._message(e);
    }

    get slides() { return Array.prototype.filter.call(this.children, c => c.tagName === 'SECTION'); }
    get index() { return this._i; }
    get _w() { return parseFloat(this.getAttribute('width')) || 1920; }
    get _h() { return parseFloat(this.getAttribute('height')) || 1080; }
    get _layout() { return ONLY !== null ? 'only' : FORCE_LIST || this.getAttribute('layout') === 'list' ? 'list' : 'deck'; }

    connectedCallback() {
      this._size();
      this.setAttribute('data-layout', this._layout);
      if (PRESENT) this.setAttribute('data-present', '');
      // in the studio the bar under the canvas moves between slides and holds the notes, and the canvas is often
      // zoomed far out (the controls would be specks): the floating controls stay hidden there
      if (IN_STUDIO && !PRESENT) this.setAttribute('data-hud', 'off');
      if (window.innerWidth < 900 && !this.hasAttribute('data-rail')) this.setAttribute('data-rail', 'off');
      this._printCss();
      this._copyStyles();
      window.addEventListener('resize', this._onResize);
      window.addEventListener('keydown', this._onKey);
      window.addEventListener('message', this._onMsg);
      if (PRESENT || !IN_STUDIO) this._view.addEventListener('click', e => this._tap(e));
      const own = r => r.type === 'attributes' && (r.target === this || /^data-(deck-active|screen-label)$/.test(r.attributeName) ||
        r.attributeName === 'contenteditable' || r.attributeName === 'spellcheck');
      this._mo = new MutationObserver(recs => {
        if (recs.every(own)) return;   // its own markers, and the studio's text editing switches
        clearTimeout(this._moT); this._moT = setTimeout(() => this._refresh(), 350);
      });
      this._mo.observe(this, { childList: true, subtree: true, attributes: true, characterData: true });
      let start = 0;
      if (ONLY !== null) {   // the Nth slide that is shown (skipped slides are not counted, as in the studio's page list)
        const shown = this.slides.map((s, k) => (s.hasAttribute('data-deck-skip') ? -1 : k)).filter(k => k >= 0);
        start = shown[Math.min(ONLY, shown.length - 1)] || 0;
      } else if (START !== null) start = (parseInt(START, 10) || 1) - 1;
      else { try { start = parseInt(sessionStorage.getItem(KEY), 10) || 0; } catch (e) { /* storage off */ } }
      this._ready = true;
      this.goTo(start, true);
      this._buildRail();
      requestAnimationFrame(() => this._fit());
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => this._fit());
    }

    disconnectedCallback() {
      window.removeEventListener('resize', this._onResize);
      window.removeEventListener('keydown', this._onKey);
      window.removeEventListener('message', this._onMsg);
      if (this._mo) this._mo.disconnect();
    }

    attributeChangedCallback(name) {
      if (!this._ready) return;
      if (name === 'width' || name === 'height') { this._size(); this._printCss(); }
      if (name === 'layout') this.setAttribute('data-layout', this._layout);
      this._fit();
    }

    goTo(n, quiet) {
      const all = this.slides;
      if (!all.length) { this._count.textContent = '0 / 0'; return; }
      n = Math.max(0, Math.min(all.length - 1, n | 0));
      this._i = n;
      all.forEach((s, k) => {
        if (k === n) s.setAttribute('data-deck-active', ''); else s.removeAttribute('data-deck-active');
        if (!s.hasAttribute('data-screen-label') && s.getAttribute('data-label')) s.setAttribute('data-screen-label', s.getAttribute('data-label'));
      });
      try { sessionStorage.setItem(KEY, String(n)); } catch (e) { /* storage off */ }
      this._count.textContent = (n + 1) + ' / ' + all.length;
      this._notes.textContent = all[n].getAttribute('data-speaker-notes') || 'No speaker notes on this slide.';
      Array.prototype.forEach.call(this._rail.children, (t, k) => t.setAttribute('aria-current', k === n ? 'true' : 'false'));
      const cur = this._rail.children[n];
      if (cur && cur.scrollIntoView && this._layout === 'deck') cur.scrollIntoView({ block: 'nearest' });
      this._fit();
      this._announce();
      if (!quiet) this.dispatchEvent(new CustomEvent('slidechange', { detail: { index: n } }));
    }

    next() { this._step(1); }
    prev() { this._step(-1); }
    _step(d) {
      const all = this.slides;
      let n = this._i + d;
      if (PRESENT) while (all[n] && all[n].hasAttribute('data-deck-skip')) n += d;   // Present passes over skipped slides
      if (n >= 0 && n < all.length) this.goTo(n);
    }
    toggleNotes(on) {
      const show = on === undefined ? this._notes.hidden : !!on;
      this._notes.hidden = !show;
    }
    toggleRail(on) {
      const off = on === undefined ? this.getAttribute('data-rail') !== 'off' : !on;
      this.setAttribute('data-rail', off ? 'off' : 'on');
      requestAnimationFrame(() => this._fit());
    }

    _announce() {
      const all = this.slides;
      const msg = { slideIndexChanged: this._i, deckTotal: all.length, deckSkipped: all.map((s, k) => s.hasAttribute('data-deck-skip') ? k : -1).filter(k => k >= 0) };
      try { window.postMessage(msg, '*'); } catch (e) { /* ignore */ }   // the host's page helper passes it on
    }

    _size() {
      this.style.setProperty('--deck-w', this._w + 'px');
      this.style.setProperty('--deck-h', this._h + 'px');
      this.style.setProperty('--deck-print-zoom', String(96 / 144));
    }

    _fit() {
      if (this._layout !== 'deck') return;
      const w = this._w, h = this._h;
      if (this.hasAttribute('noscale')) { this._frame.style.transform = 'none'; this._frame.style.left = '0px'; this._frame.style.top = '0px'; return; }
      const r = this._view.getBoundingClientRect();
      const pad = PRESENT ? 0 : 28;
      const s = Math.max(0.05, Math.min((r.width - pad * 2) / w, (r.height - pad * 2 - (PRESENT ? 0 : 20)) / h));
      this._frame.style.transform = 'scale(' + s + ')';
      this._frame.style.left = Math.round((r.width - w * s) / 2) + 'px';
      this._frame.style.top = Math.round((r.height - h * s) / 2 - (PRESENT ? 0 : 10)) + 'px';
      const tw = 150 / w;
      Array.prototype.forEach.call(this._rail.querySelectorAll('.inner'), el => { el.style.transform = 'scale(' + tw + ')'; });
    }

    // the rail's thumbnails are copies of the slides, drawn with the page's own stylesheets
    _copyStyles() {
      const box = this.shadowRoot.querySelector('.styles');
      box.innerHTML = '';
      document.querySelectorAll('link[rel~="stylesheet"], style').forEach(n => {
        if (n.id === 'deck-stage-print' || n.closest('deck-stage')) return;
        box.appendChild(n.cloneNode(true));
      });
    }
    _buildRail() {
      if (this._layout !== 'deck') return;
      const all = this.slides;
      const tw = 150 / this._w, th = Math.round(this._h * tw);
      this._rail.innerHTML = '';
      all.forEach((s, k) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'thumb' + (s.hasAttribute('data-deck-skip') ? ' skip' : '');
        b.title = (k + 1) + '. ' + (s.getAttribute('data-label') || 'Slide');
        b.setAttribute('aria-current', k === this._i ? 'true' : 'false');
        b.innerHTML = '<span class="n">' + (k + 1) + '</span><span class="box" style="height:' + th + 'px"><span class="inner"></span></span>';
        const inner = b.querySelector('.inner');
        inner.style.transform = 'scale(' + tw + ')';
        const copy = s.cloneNode(true);
        // the page may style slides as "deck-stage > section", which cannot reach a copy: carry the slide's own look over
        const was = s.hasAttribute('data-deck-active');
        if (!was) s.setAttribute('data-deck-active', '');
        const cs = getComputedStyle(s);
        SLIDE_LOOK.forEach(p => { const v = cs.getPropertyValue(p); if (v) copy.style.setProperty(p, v); });
        if (!was) s.removeAttribute('data-deck-active');
        copy.removeAttribute('id');
        copy.querySelectorAll('[id]').forEach(n => n.removeAttribute('id'));
        copy.removeAttribute('data-deck-active');
        inner.appendChild(copy);
        b.onclick = e => { e.stopPropagation(); this.goTo(k); };
        b.oncontextmenu = e => { if (!IN_STUDIO || PRESENT) return; e.preventDefault(); this._menu(k, e); };
        this._rail.appendChild(b);
      });
    }
    _refresh() {
      const n = this.slides.length;
      if (this._i >= n) this.goTo(n - 1, true); else this.goTo(this._i, true);
      this._buildRail();
    }

    // in Design Studio, right-clicking a thumbnail offers the slide operations; the studio changes the file
    _menu(k, e) {
      this.shadowRoot.querySelectorAll('.menu').forEach(m => m.remove());
      const s = this.slides[k];
      const m = document.createElement('div');
      m.className = 'menu';
      const r = this.shadowRoot.querySelector('.root').getBoundingClientRect();
      m.style.left = (e.clientX - r.left + 4) + 'px';
      m.style.top = (e.clientY - r.top + 4) + 'px';
      const items = [['duplicate', 'Duplicate slide'], ['up', 'Move earlier'], ['down', 'Move later'],
        ['skip', s.hasAttribute('data-deck-skip') ? 'Include in Present' : 'Skip in Present'], ['delete', 'Delete slide']];
      items.forEach(([op, label]) => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = label;
        if (op === 'delete') b.className = 'danger';
        if ((op === 'up' && k === 0) || (op === 'down' && k === this.slides.length - 1)) b.disabled = true;
        b.onclick = ev => {
          ev.stopPropagation(); m.remove();
          try { window.parent.postMessage({ type: '__deck_op', op, index: k, total: this.slides.length }, '*'); } catch (x) { /* alone */ }
        };
        m.appendChild(b);
      });
      this.shadowRoot.querySelector('.root').appendChild(m);
      const close = () => { m.remove(); window.removeEventListener('click', close, true); };
      setTimeout(() => window.addEventListener('click', close, true), 0);
    }

    _tap(e) {
      if (this._layout !== 'deck') return;
      const path = e.composedPath ? e.composedPath() : [];
      if (path.some(n => n.classList && (n.classList.contains('hud') || n.classList.contains('notes') || n.classList.contains('rail')))) return;
      if (path.some(n => n.tagName === 'A' || n.tagName === 'BUTTON' || n.tagName === 'INPUT' || n.tagName === 'SELECT' || n.tagName === 'TEXTAREA')) return;
      const r = this._view.getBoundingClientRect();
      if (e.clientX - r.left < r.width / 3) this.prev(); else this.next();
    }

    _key(e) {
      if (this._layout !== 'deck' || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      const k = e.key;
      if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].indexOf(k) >= 0) { e.preventDefault(); this.next(); }
      else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].indexOf(k) >= 0) { e.preventDefault(); this.prev(); }
      else if (k === 'Home') { e.preventDefault(); this.goTo(0); }
      else if (k === 'End') { e.preventDefault(); this.goTo(this.slides.length - 1); }
      else if ((k === 'n' || k === 'N') && !PRESENT) { e.preventDefault(); this.toggleNotes(); }
      else if ((k === 'r' || k === 'R') && !PRESENT) { e.preventDefault(); this.toggleRail(); }
    }

    _message(e) {
      const d = e.data;
      if (!d || typeof d !== 'object') return;
      if (d.type === '__deck_go' && typeof d.index === 'number') this.goTo(d.index);
      else if (d.type === '__deck_step' && typeof d.by === 'number') this._step(d.by);
      else if (d.type === '__deck_rail') this.toggleRail(!!d.on);
      else if (d.type === '__deck_notes') this.toggleNotes(!!d.on);
      else if (d.__omelette_rail_visible !== undefined) this.toggleRail(!!d.__omelette_rail_visible);
    }

    // one slide per sheet; the sheet is the slide's size / 144 in (1920 x 1080 -> 13.33 x 7.5 in), printed at true size
    _printCss() {
      let st = document.getElementById('deck-stage-print');
      if (!st) { st = document.createElement('style'); st.id = 'deck-stage-print'; st.setAttribute('data-omelette-injected', ''); document.head.appendChild(st); }
      const wi = +(this._w / 144).toFixed(4), hi = +(this._h / 144).toFixed(4);
      st.textContent = '@page { size: ' + wi + 'in ' + hi + 'in; margin: 0; } ' +
        '@media print { html, body { margin: 0 !important; padding: 0 !important; background: none !important; height: auto !important; overflow: visible !important; } ' +
        '* { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }';
    }
  }

  window.customElements.define('deck-stage', DeckStage);
})();
