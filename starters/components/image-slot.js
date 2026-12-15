/* image-slot.js — Design Studio's image placeholder (written for Design Studio).
 *
 *   <image-slot id="hero" placeholder="Drop a photo of the lobby" style="width:100%;height:520px"></image-slot>
 *
 * The owner fills it by dropping a photo on it (or clicking to choose one); in Design Studio the photo is kept in
 * ".studio-image-slots.state.json" beside the page (resized to at most 1600 px), so it survives reloads, pictures
 * and exports. Elsewhere the slot only shows what it holds.
 * Attributes: id (required, distinct per slot: the photo is kept under it), placeholder (what belongs there),
 * shape (rect | rounded | circle | pill, default rect), radius (px, for rounded, default 12), fit (cover | contain,
 * default cover), position (object-position, default 50% 50%), src (a starting photo; a dropped one replaces it),
 * hint (where the empty slot's label sits: center, or top-left | top-right | bottom-left | bottom-right when text
 * lies over the slot, as in a hero). On a dark slot set --slot-ink and --slot-line (the label's and the dashed
 * border's colours).
 * Size it with ordinary CSS (it fills its box). Double-click a filled slot in the studio to clear it.
 */
(() => {
  if (customElements.get('image-slot')) return;
  const FILE = '.studio-image-slots.state.json';
  const MAX = 1600;
  const page = decodeURIComponent(location.pathname.split('/').pop() || 'page');
  const canWrite = () => !!(window.omelette && window.omelette.writeFile);
  let store = null, loading = null;
  const subs = new Set();
  function load() {
    if (store) return Promise.resolve(store);
    if (window.__studioImageSlots && typeof window.__studioImageSlots === 'object') { store = window.__studioImageSlots; return Promise.resolve(store); }   // a standalone copy
    if (!loading) loading = fetch(FILE + '?t=' + Date.now()).then(r => (r.ok ? r.json() : {})).catch(() => ({})).then(j => { store = j && typeof j === 'object' ? j : {}; return store; });
    return loading;
  }
  function save() {
    if (!canWrite()) return Promise.resolve();
    return window.omelette.writeFile(FILE, JSON.stringify(store));
  }
  function key(id) { return page + '#' + id; }

  const CSS = `
    :host { display: block; position: relative; overflow: hidden; width: 100%; height: 100%; box-sizing: border-box; background: var(--ecru-soft, #efebe2); }
    img { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
    .empty { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; padding: 16px; text-align: center;
      font: 13px/1.35 system-ui, "Segoe UI", sans-serif; color: var(--slot-ink, rgba(0,0,0,.5)); border: 1.5px dashed var(--slot-line, rgba(0,0,0,.18)); border-radius: inherit; box-sizing: border-box; }
    .empty svg { opacity: .45; }
    :host([hint^="top"]) .empty { justify-content: flex-start; }
    :host([hint^="bottom"]) .empty { justify-content: flex-end; }
    :host([hint$="left"]) .empty { align-items: flex-start; text-align: left; }
    :host([hint$="right"]) .empty { align-items: flex-end; text-align: right; }
    :host([hint*="-"]) .empty { flex-direction: row; gap: 6px; padding: 14px 18px; }
    :host([hint*="-"]) .empty svg { width: 18px; height: 18px; }
    :host(.over) .empty, :host(.over) img { outline: 3px solid #2f6fd6; outline-offset: -3px; }
    :host([data-filled]) .empty { display: none; }
    :host(:not([data-filled])) img { display: none; }
    @media print { .empty { border: 0; } .empty span { display: none; } }`;

  class ImageSlot extends HTMLElement {
    static get observedAttributes() { return ['shape', 'radius', 'fit', 'position', 'src', 'placeholder']; }
    constructor() {
      super();
      this.attachShadow({ mode: 'open' }).innerHTML = '<style>' + CSS + '</style><img alt=""><div class="empty">' +
        '<svg width="34" height="28" viewBox="0 0 34 28"><rect x="1" y="1" width="32" height="26" rx="4" fill="none" stroke="currentColor" stroke-width="2"/>' +
        '<circle cx="11" cy="10" r="3" fill="currentColor"/><path d="M4 24l9-9 6 6 4-4 7 7z" fill="currentColor"/></svg><span class="ph"></span></div>';
      this._img = this.shadowRoot.querySelector('img');
      this._onSub = () => this._render();
    }
    connectedCallback() {
      subs.add(this._onSub);
      this._style();
      load().then(() => this._render());
      if (!this._wired) this._wire();
    }
    disconnectedCallback() { subs.delete(this._onSub); }
    attributeChangedCallback() { this._style(); this._render(); }
    _style() {
      const shape = this.getAttribute('shape') || 'rect';
      const r = shape === 'circle' ? '50%' : shape === 'pill' ? '9999px' : shape === 'rounded' ? (parseFloat(this.getAttribute('radius')) || 12) + 'px' : '0';
      this.style.borderRadius = r;
      this._img.style.objectFit = this.getAttribute('fit') || 'cover';
      this._img.style.objectPosition = this.getAttribute('position') || '50% 50%';
      this.shadowRoot.querySelector('.ph').textContent = this.getAttribute('placeholder') || 'Drop an image';
    }
    _render() {
      const kept = store && this.id ? store[key(this.id)] : null;
      const src = (kept && kept.src) || this.getAttribute('src') || '';
      if (src) { if (this._img.getAttribute('src') !== src) this._img.src = src; this.setAttribute('data-filled', ''); }
      else { this._img.removeAttribute('src'); this.removeAttribute('data-filled'); }
    }
    _wire() {
      this._wired = true;
      const pick = () => {
        if (!canWrite()) return;
        const inp = document.createElement('input');
        inp.type = 'file'; inp.accept = 'image/png,image/jpeg,image/webp,image/avif';
        inp.onchange = () => inp.files[0] && this.fill(inp.files[0]);
        inp.click();
      };
      this.addEventListener('dragover', e => { if (!canWrite()) return; e.preventDefault(); this.classList.add('over'); });
      this.addEventListener('dragleave', () => this.classList.remove('over'));
      this.addEventListener('drop', e => {
        this.classList.remove('over');
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (!f || !canWrite()) return;
        e.preventDefault(); e.stopPropagation();
        this.fill(f);
      });
      this.addEventListener('click', e => { if (!this.hasAttribute('data-filled') && document.documentElement.classList.contains('__studio_pick') === false && e.detail === 1) pick(); });
      this.addEventListener('dblclick', () => { if (this.hasAttribute('data-filled') && canWrite() && store && store[key(this.id)]) { delete store[key(this.id)]; save(); subs.forEach(f => f()); } });
    }
    async fill(file) {
      if (!this.id) { console.warn('image-slot: give the slot an id so the photo can be kept'); return; }
      if (!/^image\/(png|jpeg|webp|avif)$/.test(file.type)) return;
      const bmp = await createImageBitmap(file);
      const s = Math.min(1, MAX / Math.max(bmp.width, bmp.height));
      const c = document.createElement('canvas');
      c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
      c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
      const src = c.toDataURL('image/webp', 0.86);
      await load();
      store[key(this.id)] = { src, name: file.name, at: Date.now() };
      subs.forEach(f => f());
      await save();
    }
  }
  customElements.define('image-slot', ImageSlot);
})();
