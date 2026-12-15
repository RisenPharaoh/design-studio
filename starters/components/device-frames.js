/* device-frames.js — Design Studio's device frames (written for Design Studio).
 *
 *   <phone-frame label="Home">…the screen's content…</phone-frame>
 *       A 390 x 844 phone screen (an iPhone's points) in a dark bezel, with a status bar (9:41, signal, wi-fi,
 *       battery), the camera island and the home bar. The element's own box IS the screen, so a picture or export
 *       of it is exactly 390 x 844; the bezel is drawn around it. Your content fills the whole screen: leave
 *       var(--safe-top) (54 px) at the top and var(--safe-bottom) (34 px) at the bottom clear of text.
 *       Attributes: width, height (the screen, px), time ("9:41"), dark (white status bar for dark screens),
 *       bare (no bezel).
 *   <browser-window url="example.com" tab="Your Company">…the page…</browser-window>
 *       A desktop browser window: the element's box is the page area (default 1440 x 900); the title bar with the
 *       window buttons, the tab and the address bar sits above it (40 + 44 px), outside the box, so a picture or
 *       export of the page is exactly its size. Attributes: width, height, url, tab, bare (no chrome).
 *
 * Both are plain web components: load with <script src="device-frames.js"></script>. Write each screen as static
 * HTML inside the element (one text per element) so it can be edited in place. Lay several out in a row with gap.
 */
(() => {
  const PHONE_CSS = `
    :host { display: block; position: relative; flex: none; box-sizing: border-box; overflow: hidden; isolation: isolate;
      width: var(--pf-w, 390px); height: var(--pf-h, 844px); border-radius: 48px; background: var(--paper, #fff);
      box-shadow: 0 0 0 11px #121212, 0 0 0 12px #3a3a3a, 0 26px 60px rgba(0,0,0,.28);
      --safe-top: 54px; --safe-bottom: 34px; }
    :host([bare]) { box-shadow: 0 18px 50px rgba(0,0,0,.18); border-radius: 0; }
    .status { position: absolute; left: 0; right: 0; top: 0; height: 54px; z-index: 50; display: flex; align-items: center; justify-content: space-between;
      padding: 6px 34px 0 46px; box-sizing: border-box; pointer-events: none; font: 600 16px/1 -apple-system, "Segoe UI", system-ui, sans-serif; color: #111; }
    :host([dark]) .status { color: #fff; }
    .island { position: absolute; left: 50%; top: 11px; width: 124px; height: 36px; margin-left: -62px; border-radius: 20px; background: #000; z-index: 51; pointer-events: none; }
    :host([bare]) .island { display: none; }
    .icons { display: flex; gap: 6px; align-items: center; }
    .icons svg { display: block; fill: currentColor; }
    .home { position: absolute; left: 50%; bottom: 8px; width: 136px; height: 5px; margin-left: -68px; border-radius: 3px; background: #111; opacity: .85; z-index: 50; pointer-events: none; }
    :host([dark]) .home { background: #fff; }
    .screen { position: absolute; inset: 0; overflow: hidden; }
    ::slotted(*) { box-sizing: border-box; }`;
  const ICONS = '<svg width="18" height="12" viewBox="0 0 18 12"><rect x="0" y="8" width="3" height="4" rx="1"/><rect x="5" y="5.5" width="3" height="6.5" rx="1"/>' +
    '<rect x="10" y="3" width="3" height="9" rx="1"/><rect x="15" y="0" width="3" height="12" rx="1"/></svg>' +
    '<svg width="16" height="12" viewBox="0 0 16 12"><path d="M8 2.2c2.4 0 4.6.9 6.3 2.5l1.2-1.3A10.6 10.6 0 0 0 8 .4 10.6 10.6 0 0 0 .5 3.4l1.2 1.3A8.9 8.9 0 0 1 8 2.2zm0 3.6c1.4 0 2.7.5 3.7 1.4l1.2-1.3A7.2 7.2 0 0 0 8 4a7.2 7.2 0 0 0-4.9 1.9l1.2 1.3c1-.9 2.3-1.4 3.7-1.4zm0 3.5c.5 0 1 .2 1.3.5L8 11.6 6.7 9.8c.3-.3.8-.5 1.3-.5z"/></svg>' +
    '<svg width="27" height="13" viewBox="0 0 27 13"><rect x=".5" y=".5" width="23" height="12" rx="3.5" fill="none" stroke="currentColor" opacity=".45"/>' +
    '<rect x="2" y="2" width="20" height="9" rx="2.2"/><path d="M25 4.3v4.4c.9-.3 1.5-1.2 1.5-2.2s-.6-1.9-1.5-2.2z" opacity=".5"/></svg>';

  class PhoneFrame extends HTMLElement {
    static get observedAttributes() { return ['width', 'height', 'time']; }
    constructor() {
      super();
      this.attachShadow({ mode: 'open' }).innerHTML = '<style>' + PHONE_CSS + '</style><div class="screen"><slot></slot></div>' +
        '<div class="status"><span class="time">9:41</span><span class="icons">' + ICONS + '</span></div><div class="island"></div><div class="home"></div>';
    }
    connectedCallback() { this._sync(); }
    attributeChangedCallback() { this._sync(); }
    _sync() {
      const w = parseFloat(this.getAttribute('width')) || 390, h = parseFloat(this.getAttribute('height')) || 844;
      this.style.setProperty('--pf-w', w + 'px');
      this.style.setProperty('--pf-h', h + 'px');
      this.shadowRoot.querySelector('.time').textContent = this.getAttribute('time') || '9:41';
      if (this.getAttribute('label') && !this.hasAttribute('data-screen-label')) this.setAttribute('data-screen-label', this.getAttribute('label'));
    }
  }

  const BROWSER_CSS = `
    :host { display: block; position: relative; flex: none; box-sizing: border-box; margin-top: 84px; overflow: visible;
      width: var(--bw-w, 1440px); height: var(--bw-h, 900px); background: var(--paper, #fff);
      box-shadow: 0 0 0 1px rgba(0,0,0,.12), 0 24px 60px rgba(0,0,0,.18); border-radius: 0 0 10px 10px; }
    :host([bare]) { margin-top: 0; border-radius: 0; }
    .chrome { position: absolute; left: 0; right: 0; top: -84px; height: 84px; border-radius: 10px 10px 0 0; background: #e9e8e6;
      box-shadow: 0 0 0 1px rgba(0,0,0,.12); font: 13px/1 -apple-system, "Segoe UI", system-ui, sans-serif; color: #333; pointer-events: none; }
    :host([bare]) .chrome { display: none; }
    .top { height: 40px; display: flex; align-items: flex-end; padding: 0 14px; gap: 14px; }
    .dots { display: flex; gap: 8px; align-self: center; }
    .dots i { width: 12px; height: 12px; border-radius: 50%; background: #ff5f57; display: block; }
    .dots i:nth-child(2) { background: #febc2e; } .dots i:nth-child(3) { background: #28c840; }
    .tab { height: 32px; max-width: 240px; padding: 0 16px; display: flex; align-items: center; gap: 8px; border-radius: 9px 9px 0 0; background: #fff;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .tab b { width: 14px; height: 14px; border-radius: 3px; background: var(--brand, #0076bf); flex: none; }
    .bar { height: 44px; background: #fff; display: flex; align-items: center; gap: 12px; padding: 0 14px; border-bottom: 1px solid rgba(0,0,0,.1); }
    .nav { display: flex; gap: 14px; color: #888; font-size: 16px; }
    .url { flex: 1; height: 30px; border-radius: 15px; background: #f1f0ee; display: flex; align-items: center; padding: 0 14px; color: #555; }
    .url::before { content: ""; width: 9px; height: 11px; margin-right: 8px; border: 1.5px solid #888; border-radius: 2px; box-sizing: border-box; }
    .page { position: absolute; inset: 0; overflow: hidden; border-radius: 0 0 10px 10px; }
    :host([bare]) .page { border-radius: 0; }`;

  class BrowserWindow extends HTMLElement {
    static get observedAttributes() { return ['width', 'height', 'url', 'tab']; }
    constructor() {
      super();
      this.attachShadow({ mode: 'open' }).innerHTML = '<style>' + BROWSER_CSS + '</style>' +
        '<div class="chrome"><div class="top"><span class="dots"><i></i><i></i><i></i></span><span class="tab"><b></b><span class="tabt"></span></span></div>' +
        '<div class="bar"><span class="nav">&#8592; &#8594; &#8635;</span><span class="url"></span></div></div><div class="page"><slot></slot></div>';
    }
    connectedCallback() { this._sync(); }
    attributeChangedCallback() { this._sync(); }
    _sync() {
      const w = parseFloat(this.getAttribute('width')) || 1440, h = parseFloat(this.getAttribute('height')) || 900;
      this.style.setProperty('--bw-w', w + 'px');
      this.style.setProperty('--bw-h', h + 'px');
      this.shadowRoot.querySelector('.url').textContent = this.getAttribute('url') || 'example.com';
      this.shadowRoot.querySelector('.tabt').textContent = this.getAttribute('tab') || this.getAttribute('url') || 'New tab';
      if (this.getAttribute('tab') && !this.hasAttribute('data-screen-label')) this.setAttribute('data-screen-label', this.getAttribute('tab'));
    }
  }

  if (!customElements.get('phone-frame')) customElements.define('phone-frame', PhoneFrame);
  if (!customElements.get('browser-window')) customElements.define('browser-window', BrowserWindow);
})();
