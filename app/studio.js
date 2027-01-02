/* Design Studio — the editor screen.
   Plain JavaScript, no build step. Talks to studio.py on the same origin. */
'use strict';
(() => {
  // ------------------------------------------------------------ helpers
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  // On a Mac's keyboard the keys have other names. The code says Ctrl+Z; tooltips, toasts and the list of shortcuts make it ⌘Z there
  const MAC_KEYS = /Mac|iPhone|iPad/.test(navigator.platform);
  const keyNames = text => MAC_KEYS ? String(text).replace(/Ctrl\+Y/g, '⇧⌘Z').replace(/Ctrl\+/g, '⌘') : text;
  $$('[title*="Ctrl+"]').forEach(e => { e.title = keyNames(e.title); });   // those in index.html
  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k === 'title') e.title = keyNames(v);
      else if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
      else if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
      else if (k === 'value') e.value = v;
      else if (k === 'checked') e.checked = !!v;
      else e.setAttribute(k, v === true ? '' : v);
    }
    for (const k of kids.flat()) {
      if (k == null || k === false) continue;
      e.append(k.nodeType ? k : document.createTextNode(String(k)));
    }
    return e;
  }
  const qs = o => Object.entries(o).map(([k, v]) => encodeURIComponent(k) + '=' + encodeURIComponent(v == null ? '' : v)).join('&');
  async function api(path, body) {
    const opt = body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Studio': '1' }, body: JSON.stringify(body)
    };
    const ask = () => fetch('/api/' + path, opt);
    const r = await (body !== undefined ? ask() : ask().catch(() => new Promise(go => setTimeout(go, 400)).then(ask)));   // (a question that got lost on the way is asked once more)
    const j = await r.json().catch(() => ({}));
    if (!r.ok) {
      const older = /^unknown API /.test(j.error);   // the files here are an update's, the studio that runs is the one from before
      const e = new Error(older ? 'Nothing was saved: the studio was updated while it was running. Press Quit, start it again, then do it once more.' : j.error || ('HTTP ' + r.status));
      e.status = r.status; throw e;
    }
    if (j && j.notice) toast(j.notice, false, 12000);   // what the studio did about a letter the file's encoding has no place for
    return j;
  }
  // A file to save. On the PC it comes through a hidden frame: when the studio answers with an error and no file, the editor stays as it is
  // and says so. The frame stays too, because taking it away would stop a file that is still being made.
  function download(address) {
    if (!/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) { location.href = address; return; }   // a phone
    const f = el('iframe', { hidden: true });
    f.onload = () => {   // a file sets off no load
      let said = '';
      try { const t = f.contentDocument.body.textContent; said = JSON.parse(t.slice(t.indexOf('{'), t.lastIndexOf('}') + 1)).error; } catch (e) { /* no answer at all */ }
      toast(said || 'Nothing was exported: the studio does not answer. Is it still running?', true);
      f.remove();
    };
    f.src = address;
    document.body.append(f);
  }
  function toast(msg, err, ms) {
    const t = el('div', { class: 'toast' + (err ? ' err' : ''), text: keyNames(msg) });
    $('#toasts').append(t);
    setTimeout(() => t.remove(), ms || (err ? 7000 : 3200));
  }
  function ago(t) {
    const s = Math.max(0, (Date.now() / 1000) - t);
    if (s < 60) return 'just now';
    if (s < 3600) return Math.round(s / 60) + ' min ago';
    if (s < 86400) return Math.round(s / 3600) + ' h ago';
    if (s < 2 * 86400) return 'yesterday';
    if (s < 7 * 86400) return Math.floor(s / 86400) + ' days ago';
    const d = new Date(t * 1000);
    return d.toLocaleDateString(undefined, d.getFullYear() === new Date().getFullYear() ? { month: 'short', day: 'numeric' } : { month: 'short', day: 'numeric', year: 'numeric' });
  }
  // The system the studio runs on. It can be another one than that of this window, which may be a phone's
  const onWindows = () => ((S.settings || {})._system || 'Windows') === 'Windows';
  // Line icons for the editor's controls (drawn for the studio: 24-unit grid, stroked in the text color)
  const ICONS = {
    plus: 'M12 5v14M5 12h14',
    send: 'M12 19V5M6 11l6-6 6 6',
    mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21',
    history: 'M3.5 12a8.5 8.5 0 1 0 2.5-6M3.5 4.5V9H8M12 7.5V12l3 2',
    compose: 'M12 20h8M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z',
    notes: 'M5 6h14M5 12h14M5 18h9',
    chevron: 'M9 6l6 6-6 6',
    down: 'M6 9l6 6 6-6',
    up: 'M7 10v10H4V10zM7 10l4-7c1.5 0 2.5 1 2.2 2.6L12.6 9H18a2 2 0 0 1 2 2.3l-1.2 6.5A2.5 2.5 0 0 1 16.3 20H7',
    file: 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5',
    image: 'M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15.5 9.5h.01',
    sketch: 'M3 17c3-1 4-6 7-6s2 5 5 5 4-4 6-6',
    clip: 'M20 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8',
    stop: 'M7 7h10v10H7z',
    sun: 'M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6 4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z',
    moon: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z',
    phone: 'M8 2.5h8a2 2 0 0 1 2 2v15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2zM11 18.5h2',
    search: 'M11 4.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM16 16l4.5 4.5',
    grid: 'M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z',
    list: 'M4 7h16M4 12h16M4 17h16',
    star: 'M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.8L12 16.8 6.8 19.6l1-5.8L3.5 9.7l5.9-.8z',
    more: 'M5 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM12 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM19 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z',
    undo: 'M9 7L4.5 11.5 9 16M5 11.5h9a5 5 0 0 1 0 10h-2',
    redo: 'M15 7l4.5 4.5L15 16M19 11.5h-9a5 5 0 0 0 0 10h2',
    external: 'M14 4h6v6M20 4l-8 8M18 14v5H5V6h5',
    chevup: 'M6 15l6-6 6 6',
    left: 'M15 6l-6 6 6 6',
    close: 'M6 6l12 12M18 6L6 18',
    interact: 'M9 11V5.5a1.5 1.5 0 0 1 3 0V11M12 10.5V9a1.5 1.5 0 0 1 3 0v2M15 11a1.5 1.5 0 0 1 3 0v3.5c0 3.5-2 6-5.5 6-2.5 0-4-1-5.5-3.5L5 13.5c-.6-1 .6-2 1.6-1.2L9 14',
    select: 'M5 3.5l13 7-5.5 1.8L10.5 18z',
    text: 'M5 6V4.5h14V6M12 4.5V19.5M9 19.5h6',
    comment: 'M4.5 5.5h15v10h-7l-4.5 4v-4h-3.5z',
    pencil: 'M4 20l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19z',
    reload: 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v5h-5',
    warning: 'M12 4l9 16H3zM12 10v4.5M12 17.5h.01',
    folder: 'M3.5 6.5h6l2 2.5h9v9.5h-17z',
    folderopen: 'M3.5 18.5v-12h6l2 2.5h8V11M3.5 18.5l2.4-7.5H22l-2.4 7.5z',
    page: 'M6 3.5h12v17H6zM9 8h6M9 12h6M9 16h3',
    code: 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 16.5h4',
    check: 'M5 12.5l4.5 4.5L19 7.5',
    line: 'M5 19L19 5',
    arrow: 'M5 19L19 5M10 5h9v9',
    box: 'M5 6h14v12H5z',
    oval: 'M12 5.5c4.4 0 8 2.9 8 6.5s-3.6 6.5-8 6.5-8-2.9-8-6.5 3.6-6.5 8-6.5z',
    note: 'M5 5h14v10l-4 4H5zM15 19v-4h4',
    eyedrop: 'M14.5 6.5l3 3M16 4.5l3.5 3.5 1.5-1.5a2.5 2.5 0 0 0-3.5-3.5zM15 8.5l-9 9V20h2.5l9-9',
    nocolor: 'M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM6.7 17.3L17.3 6.7',
    minus: 'M5 12h14',
  };
  const FILLED = new Set(['more']);   // icons drawn as solid shapes
  // opts: { fill: true } for a solid shape (a favorite star), { sw: 1.5 } for a lighter line (the tool icons)
  function ico(name, size, opts) {
    opts = opts || {};
    const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', size || 15); s.setAttribute('height', size || 15);
    s.setAttribute('fill', opts.fill || FILLED.has(name) ? 'currentColor' : 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', String(opts.sw || 1.7));
    s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round'); s.setAttribute('aria-hidden', 'true');
    s.classList.add('ico');
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', ICONS[name] || ''); s.append(p);
    return s;
  }
  // The icons of the page's own buttons: data-ico="name" puts one in front of the label, data-ico-after="name" behind it,
  // data-ico-size="20" sets its size. The page then holds no glyphs that depend on a font.
  function icoAll(root) {
    for (const b of $$('[data-ico], [data-ico-after]', root)) {
      if (b.dataset.icoDone) continue;
      b.dataset.icoDone = '1';
      const size = +b.dataset.icoSize || 15;
      if (b.dataset.ico) b.prepend(ico(b.dataset.ico, size, { sw: size >= 18 ? 1.5 : 1.7 }));
      if (b.dataset.icoAfter) b.append(ico(b.dataset.icoAfter, Math.min(size, 13)));
    }
  }
  icoAll(document);
  // A row that is pressed to open something works from the keyboard too. A "link" goes to an address in the studio:
  // Tab reaches it and Enter follows it (a row may hold a button of its own: a key pressed on that is its own).
  // A folder is a button that opens and folds: Enter and Space.
  function asLink(node, current) {
    node.tabIndex = 0; node.setAttribute('role', 'link');
    if (current) node.setAttribute('aria-current', 'page');
    node.addEventListener('keydown', e => { if (e.target === node && e.key === 'Enter') { e.preventDefault(); node.click(); } });
    return node;
  }
  function asButton(node, expanded) {
    node.tabIndex = 0; node.setAttribute('role', 'button');
    if (expanded != null) node.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    node.addEventListener('keydown', e => { if (e.target === node && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); node.click(); } });
    return node;
  }
  // Claude's replies as formatted text: paragraphs, headings, lists, tables, quotes, code, bold, italic and links.
  // Built as elements from the text (never as HTML), so nothing in a reply can run or restyle the studio.
  function md(text, onPath) {
    const root = document.createElement('div');
    const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
    const inline = (s, into) => {
      const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*|__[^_\n]+__)|(\*[^*\s][^*\n]*\*|(?<![\w])_[^_\s][^_\n]*_(?![\w]))|(\[[^\]\n]+\]\((https?:\/\/[^)\s]+)\))|(https?:\/\/[^\s<>)]+[^\s<>).,;:!?'"])/g;
      let last = 0, m;
      while ((m = re.exec(s))) {
        if (m.index > last) into.append(s.slice(last, m.index));
        const t = m[0];
        if (m[1]) {
          const code = t.slice(1, -1);
          if (onPath && onPath(code)) into.append(el('button', { class: 'md-path', title: 'Open ' + code, text: code, onclick: () => onPath(code, true) }));
          else into.append(el('code', { text: code }));
        } else if (m[2]) { const b = document.createElement('strong'); inline(t.slice(2, -2), b); into.append(b); }
        else if (m[3]) { const i = document.createElement('em'); inline(t.slice(1, -1), i); into.append(i); }
        else if (m[4]) into.append(el('a', { href: m[5], target: '_blank', rel: 'noopener noreferrer', text: t.slice(1, t.indexOf('](')) }));
        else into.append(el('a', { href: t, target: '_blank', rel: 'noopener noreferrer', text: t }));
        last = m.index + t.length;
      }
      if (last < s.length) into.append(s.slice(last));
      return into;
    };
    let i = 0, para = [];
    const flush = () => { if (para.length) { root.append(inline(para.join(' '), document.createElement('p'))); para = []; } };
    while (i < lines.length) {
      const line = lines[i];
      if (/^\s*```/.test(line)) {   // a code block
        flush(); const body = []; i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
        i++; root.append(el('pre', {}, el('code', { text: body.join('\n') }))); continue;
      }
      const h = line.match(/^(#{1,4})\s+(.*)$/);
      if (h) { flush(); root.append(inline(h[2], el('div', { class: 'md-h md-h' + h[1].length }))); i++; continue; }
      if (/^\s*(\*\s*\*\s*\*|-{3,}|_{3,})\s*$/.test(line)) { flush(); root.append(document.createElement('hr')); i++; continue; }
      if (/^\s*>/.test(line)) {
        flush(); const q = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) q.push(lines[i++].replace(/^\s*>\s?/, ''));
        root.append(inline(q.join(' '), document.createElement('blockquote'))); continue;
      }
      if (/^\s*\|.*\|\s*$/.test(line)) {   // a table
        flush(); const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
        const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
        const table = el('table');
        rows.forEach((r, ri) => {
          if (/^\s*\|?\s*:?-{2,}/.test(r)) return;   // the |---| line
          const tr = el('tr');
          cells(r).forEach(c => tr.append(inline(c, document.createElement(ri === 0 ? 'th' : 'td'))));
          table.append(tr);
        });
        root.append(el('div', { class: 'md-table' }, table)); continue;
      }
      const li = line.match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/);
      if (li) {   // a list, nested by indent
        flush();
        const top = el(/\d/.test(li[2]) ? 'ol' : 'ul');
        const stack = [{ list: top, indent: li[1].length }];
        while (i < lines.length) {
          const m = lines[i].match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/);
          if (!m) {
            if (/^\s{2,}\S/.test(lines[i]) && stack[stack.length - 1].list.lastChild) { inline(' ' + lines[i].trim(), stack[stack.length - 1].list.lastChild); i++; continue; }
            break;
          }
          const ind = m[1].length;
          while (stack.length > 1 && ind < stack[stack.length - 1].indent) stack.pop();
          if (ind > stack[stack.length - 1].indent + 1 && stack[stack.length - 1].list.lastChild) {
            const sub = el(/\d/.test(m[2]) ? 'ol' : 'ul');
            stack[stack.length - 1].list.lastChild.append(sub);
            stack.push({ list: sub, indent: ind });
          }
          stack[stack.length - 1].list.append(inline(m[3], document.createElement('li')));
          i++;
        }
        root.append(top); continue;
      }
      if (!line.trim()) { flush(); i++; continue; }
      para.push(line.trim()); i++;
    }
    flush();
    return root;
  }
  const encPath = p => p.split('/').map(encodeURIComponent).join('/');
  const pageUrl = (project, path) => '/p/' + encodeURIComponent(project) + '/' + encPath(path);
  const isHtml = p => /\.html?$/i.test(p || '');
  const SHOWN_RE = /\.(png|jpe?g|jfif|gif|webp|avif|bmp|ico|svg|pdf|mp4|m4v|webm|mov|mp3|m4a|wav|ogg)$/i;   // what the browser itself can show
  const TEXT_RE = /\.(html?|jsx?|mjs|tsx?|css|json|md|txt|svg|xml|csv|ya?ml|py)$/i;
  const isText = p => TEXT_RE.test(p || '') || /(^|\/)CLAUDE\.md$/.test(p || '');
  const decoder = document.createElement('textarea');
  const decode = s => { decoder.innerHTML = s; return decoder.value; };
  const escapeText = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const norm = s => s.replace(/\s+/g, ' ').trim();
  const short = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);

  // onClose runs however the dialog closes (its buttons, Close, Esc, a click outside), so a question always gets an answer.
  // The keyboard goes into a dialog when it opens (its first field, else its first button, else Close), Tab stays inside
  // it, the parts behind it cannot be reached, and the keyboard returns to the part that opened it when it closes.
  let modalOnClose = null, modalOpener = null;
  let menuAnchor = null, menuAnchorAt = 0;   // the part that opened the last menu, so a dialog that a menu entry opens can give the keyboard back to it
  const BEHIND_MODAL = ['#top', '#home', '#workspace', '#phoneBar'];
  // the parts a person can reach with Tab inside a part of the page, in order (a radio only if it is the one Tab stops on)
  function tabStops(root) {
    return $$('a[href], button, input, select, textarea, summary, [tabindex]', root).filter(e => {
      if (e.disabled || e.tabIndex < 0 || e.type === 'hidden' || e.closest('[hidden]') || !(e.offsetWidth || e.offsetHeight || e.getClientRects().length)) return false;
      if (e.type === 'radio' && e.name) { const same = $$('input[type=radio]', root).filter(x => x.name === e.name); return e.checked || !same.some(x => x.checked); }
      return true;
    });
  }
  function modalFocus() {
    const stops = tabStops($('#modalBody'));
    const field = stops.find(e => /^(INPUT|TEXTAREA)$/.test(e.tagName) && !/^(checkbox|radio|button|submit|file)$/.test(e.type));
    (field || stops.find(e => e.tagName === 'SELECT') || stops[0] || $('#modalClose')).focus();
  }
  function modalTab(e) {
    const list = tabStops($('#modal .modal-box')), i = list.indexOf(document.activeElement);
    if (!list.length) e.preventDefault();
    else if (e.shiftKey && i <= 0) { e.preventDefault(); list[list.length - 1].focus(); }
    else if (!e.shiftKey && (i < 0 || i === list.length - 1)) { e.preventDefault(); list[0].focus(); }
  }
  function modalOpen(title, body, onClose) {
    const prev = modalOnClose; modalOnClose = null;
    if (prev) prev();
    const m = $('#modal');
    const on = document.activeElement;
    if (m.hidden) modalOpener = on && on !== document.body && !on.closest('[hidden]') ? on
      : menuAnchor && menuAnchor.isConnected && Date.now() - menuAnchorAt < 1500 ? menuAnchor : null;   // (from a menu entry: the part that opened the menu)
    $('#modalTitle').textContent = title;
    $('#modal .modal-box').classList.remove('wide', 'narrow');
    const b = $('#modalBody'); b.innerHTML = ''; b.append(body);
    m.hidden = false;
    BEHIND_MODAL.forEach(s => { const e = $(s); if (e) e.inert = true; });
    modalOnClose = onClose || null;
    // (after the caller has had its turn: a dialog that puts the keyboard in a field of its own keeps that)
    setTimeout(() => { if (!m.hidden && !m.contains(document.activeElement)) modalFocus(); }, 0);
  }
  function modalClose() {
    $('#modal').hidden = true;
    BEHIND_MODAL.forEach(s => { const e = $(s); if (e) e.inert = false; });
    const f = modalOnClose; modalOnClose = null;
    const back = modalOpener; modalOpener = null;
    if (back && back.isConnected && !back.closest('[hidden]') && (back.offsetWidth || back.offsetHeight)) { try { back.focus({ preventScroll: true }); } catch (e) { /* it is gone */ } }
    if (f) f();
  }
  function askText(title, value, okLabel, suggestions, note) {
    return new Promise(resolve => {
      const input = el('input', { type: 'text', value: value || '' });
      const list = suggestions && suggestions.length ? el('datalist', { id: 'askTextList' }, suggestions.map(s => el('option', { value: s }))) : null;
      if (list) input.setAttribute('list', 'askTextList');
      const ok = el('button', { class: 'primary', text: okLabel || 'OK', onclick: () => { resolve(input.value); modalClose(); } });
      const cancel = el('button', { text: 'Cancel', onclick: () => { resolve(null); modalClose(); } });
      input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); ok.click(); } if (e.key === 'Escape') cancel.click(); });   // (the same Enter must not answer the next question)
      modalOpen(title, el('div', {}, note ? el('p', { class: 'small muted', text: note }) : null, input, list,
        el('div', { class: 'row end', style: { marginTop: '10px' } }, cancel, ok)), () => resolve(null));
      $('#modal .modal-box').classList.add('narrow');   // a question is a small box
      setTimeout(() => { input.focus(); input.select(); }, 0);
    });
  }
  function askConfirm(title, text, okLabel) {
    return new Promise(resolve => {
      const ok = el('button', { class: 'primary', text: okLabel || 'OK', onclick: () => { resolve(true); modalClose(); } });
      const cancel = el('button', { text: 'Cancel', onclick: () => { resolve(false); modalClose(); } });
      modalOpen(title, el('div', {}, el('p', { text }), el('div', { class: 'row end' }, cancel, ok)), () => resolve(false));
      $('#modal .modal-box').classList.add('narrow');
    });
  }

  // Something was changed and not saved, and the person moves on: true saves it, false drops it, null (Esc, a click outside) is
  // neither, and they stay where they are. The keyboard is on Save: Enter keeps the work.
  function askKeep(title, text, keepLabel) {
    return new Promise(resolve => {
      const keep = el('button', { class: 'primary', text: keepLabel, onclick: () => { resolve(true); modalClose(); } });
      const drop = el('button', { text: 'Discard', onclick: () => { resolve(false); modalClose(); } });
      modalOpen(title, el('div', {}, el('p', { text }), el('div', { class: 'row end' }, drop, keep)), () => resolve(null));
      $('#modal .modal-box').classList.add('narrow');
      keep.focus();
    });
  }

  // ------------------------------------------------------------ state
  const S = {
    projects: [], project: null, files: [], path: null, source: null, mtime: null,
    mode: 'interact', zoom: 'fit', scale: 1,
    sel: null, editing: null, rootName: null, propsMeta: null, preview: null, overrides: {},
    editmodeAvailable: false, editmodeOpen: false,
    comments: [], requests: [], engine: null, manifest: null,
    attachedDoc: null, openFolders: new Set(), codeDirty: false, rightTab: 'ask', leftTab: 'pages',
    pendingSel: null, draft: null, maxHeight: 0,
  };
  const frame = $('#frame');

  // ------------------------------------------------------------ routing
  function parseHash() {
    const parts = location.hash.replace(/^#/, '').split('/');
    if (parts[1] !== 'p' || !parts[2]) return {};
    return { project: decodeURIComponent(parts[2]), path: parts.slice(3).map(decodeURIComponent).join('/') };
  }
  function go(project, path) {
    location.hash = project ? '/p/' + encodeURIComponent(project) + (path ? '/' + encPath(path) : '') : '/';
  }
  window.addEventListener('hashchange', route);
  window.addEventListener('beforeunload', e => { if (S.codeDirty || edDirty() || S.kept || notesDirty()) { e.preventDefault(); e.returnValue = ''; } });   // closing or reloading the window
  // the skip link, first stop of the keyboard: over the bar (at home, the rail) to what the screen is for
  $('#skipLink').onclick = () => {
    const to = !$('#workspace').hidden
      ? (!$('#frameWrap').hidden ? frame : $('#overview .ov-card') || $('#pageList .pl-item'))
      : $('#projectGrid .proof a.title') || $('#homeList .hm-row') || $('#homeList button, #homeList input, #homeList select') || $('#projectFilter');
    if (to) to.focus();
  };
  function clearCommentDraft() { const p = document.getElementById('commentPop'); if (p) p.hidden = true; S.draft = null; }
  // Is something on this page not saved? It is asked about, one after the other. False: the person stays with it.
  async function leaveAll() {
    if (S.editing) await commitTextEdit();   // words being typed on the page are saved as they are
    if (!S.path) return true;
    if (S.codeDirty && !(await askConfirm('Unsaved code', 'The code view has unsaved changes. Leave them?', 'Leave'))) return false;
    if (!(await edLeave()) || !(await notesLeave())) return false;
    S.codeDirty = false;
    return true;
  }
  let asking = false, atStep = 0;
  const stepNow = () => window.navigation && navigation.currentEntry ? navigation.currentEntry.index : 0;
  async function route() {
    if (asking) return;   // a question is open. When it is answered, the address is looked at again
    let { project, path } = parseHash();
    if (S.path && (project !== S.project || path !== S.path)) {   // going home, to another page or another project
      let leave = false;
      asking = true;
      try { leave = await leaveAll(); } finally { asking = false; }
      if (!leave) {   // the address is this page's again: after Back as a step of its own, so that the page it went to is still one step back
        history[stepNow() < atStep ? 'pushState' : 'replaceState'](null, '', '#/p/' + encodeURIComponent(S.project) + '/' + encPath(S.path));
        atStep = stepNow();
        const on = inFrame();
        if (on ? on.project !== S.project || on.path !== S.path : isHtml(S.path)) reloadFrame();   // Back, or a link in the page, had gone ahead
        return;
      }
      ({ project, path } = parseHash());
    }
    atStep = stepNow();
    clearCommentDraft();
    document.body.classList.toggle('home', !project);
    $('#skipLink').textContent = !project ? 'Skip to the projects' : path ? 'Skip to the page' : 'Skip to the pages';
    $('#themeBtn').hidden = false;   // light or dark: one theme for the home page and the editor
    const a = S.pendingAsk && S.pendingAsk.project === project ? S.pendingAsk : null;
    S.pendingAsk = null;   // taken now: if the project fails to open, it is not sent some later time
    if (!project) return showHome();
    try { await openProject(project); } catch (e) {   // a link to a project that is not here: the home page, and a word about it
      S.project = null; S.path = null;
      history.replaceState(null, '', '#/');
      document.body.classList.add('home');
      await showHome();
      toast(e.status === 404 ? 'That project is not here: ' + project : 'That project could not be opened: ' + e.message, true);
      return;
    }
    if (path) await openFile(path); else showNoFile();
    setPhoneView(path ? 'page' : 'designs');   // on a phone: the page that opened, or the list to pick one from
    // Create on the home page with a description: the new page is open, so the description goes to Claude now
    if (a) {
      S.askKind = a.kind || ''; S.askSkill = a.skill || '';
      await sendNow(a.text, { attach: a.attach || [] });   // (what was typed in this project's chat before stays there)
    }
  }

  // ------------------------------------------------------------ home
  // The rail at the left holds the sections (Projects, Design systems, Templates, Settings). The page beside it has a
  // heading with search, a filter and the view, a strip to bring in a ZIP, and the list: projects as a contact sheet
  // (or a table, with sorting, favorites and multi-select). The bar at the foot starts a page: formats to start from,
  // a line of text, the design system, where to save, the model; its picker (formats, templates, skills) rises above it.
  // Light by default; the theme button switches (studio.theme).
  const LS = 'studio.home.';
  const lsGet = (k, d) => { try { const v = localStorage.getItem(LS + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } };
  const lsSet = (k, v) => { try { localStorage.setItem(LS + k, JSON.stringify(v)); } catch (e) { /* private mode */ } };
  const HOME = {
    tab: lsGet('tab', 'projects'), view: lsGet('view', 'grid'), sort: lsGet('sort', { key: 'viewed', dir: -1 }),
    filter: lsGet('filter', ''), ds: lsGet('ds', ''), collapsed: true, intakeFolded: lsGet('intakeFolded', false),
    where: '', tile: { kind: 'blank' }, files: [], sel: new Set(), templates: null, tplDs: null, tplFor: null, allTemplates: null,
    favBusy: new Set(), listTok: 0, src: lsGet('tplsrc', 'templates'),
    skillEx: lsGet('skillex', {}),   // per skill: which of its examples a new design starts from (-1: start fresh)
    settingsSec: lsGet('settingsSec', 'engine'),   // the Settings tab's open section
  };
  // The formats (Slides, Animation, 3D object...): the studio sends their tiles, opening words and starting files
  // (studio_kinds.py). Choosing one types its opening words into the box.
  let KINDS = [];
  api('kinds').then(r => { KINDS = r.kinds || []; if (!$('#home').hidden) { drawGrid(); renderQuick(); } }).catch(() => {});
  // Skills (studio_skills.py): skills from GitHub repositories in the studio's library, offered as templates. Choosing
  // one types "Use the <skill> skill to make " and starts the design as the skill's kind; Claude builds in its style.
  let SKILLS = [];
  let SKILL_GROUPS = [];   // what skills are for, in the order the composer shows them
  const loadSkills = () => api('skills').then(r => { SKILLS = r.skills || []; SKILL_GROUPS = r.categories || []; if (!$('#home').hidden) drawGrid(); }).catch(() => {});
  loadSkills();
  const skillPhrase = s => 'Use the ' + s.name + ' skill to make ';
  // a skill's examples (templates it made, in design systems); the one picked in the strip, or its first; null: start fresh
  const skillExamples = s => (s && (s.examples && s.examples.length ? s.examples : s.example ? [s.example] : [])) || [];
  const pickedExample = s => {
    const exs = skillExamples(s), i = HOME.skillEx[s && s.id];
    return i === -1 ? null : exs[i >= 0 && i < exs.length ? i : 0] || null;
  };
  // the picked example is the starting page when the new design is on the example's design system
  const skillExample = s => {
    const ex = pickedExample(s);
    if (!ex) return null;
    const wp = HOME.where ? S.projects.find(p => p.id === HOME.where) : null;
    return (wp ? wp.designSystem : HOME.ds) === ex.system ? ex : null;
  };
  $$('.hm-src button').forEach(b => { b.onclick = () => {
    HOME.src = b.dataset.src; lsSet('tplsrc', HOME.src);
    if (HOME.src === 'templates' && HOME.tile.kind === 'skill') HOME.tile = { kind: 'blank' };
    HOME.collapsed = false;
    renderComposer();
  }; });
  // a template's picture: the studio's own, else Claude Design's .thumbnail in its folder, else none (no request for a missing file)
  function tplThumb(ds, t) {
    const urls = [];
    if (t.studioThumb !== false) urls.push('url("/api/thumb?' + qs({ project: ds, path: t.path }) + '")');
    if (t.folderThumb !== false) urls.push('url("' + pageUrl(ds, t.path.slice(0, t.path.lastIndexOf('/') + 1) + '.thumbnail') + '")');
    return urls.join(', ') || 'none';
  }
  // the opening words at the start of the box: a kind's, or a skill's ("Use the roblox-ui skill to make ")
  const kindPhrase = text => (KINDS.find(k => text.startsWith(k.phrase.trim())) || {}).phrase
    || (SKILLS.map(skillPhrase).find(p => text.startsWith(p.trim())));
  // a small drawing for each kind's tile (120 x 80; lines in the text color, one accent)
  const S_ = 'fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"';
  const A_ = 'style="fill:var(--ui-cyan)"', H_ = 'style="fill:var(--ui-mark)"', F_ = 'fill="currentColor" opacity=".18"';   // the drawings take the theme's two accents
  const KIND_ART = {
    mobile: `<rect x="44" y="5" width="32" height="70" rx="7" ${S_}/><rect x="54" y="9" width="12" height="3" rx="1.5" fill="currentColor"/><rect x="49" y="20" width="22" height="10" rx="2" ${A_}/><rect x="49" y="34" width="22" height="4" rx="2" ${F_}/><rect x="49" y="42" width="16" height="4" rx="2" ${F_}/><rect x="49" y="60" width="22" height="6" rx="3" ${F_}/>`,
    slides: `<rect x="14" y="12" width="92" height="52" rx="3" ${S_}/><rect x="14" y="12" width="5" height="12" ${H_}/><rect x="24" y="20" width="40" height="6" rx="2" fill="currentColor" opacity=".55"/><rect x="24" y="44" width="10" height="12" ${A_}/><rect x="38" y="36" width="10" height="20" ${A_}/><rect x="52" y="30" width="10" height="26" ${A_}/><rect x="72" y="36" width="24" height="4" rx="2" ${F_}/><rect x="72" y="44" width="20" height="4" rx="2" ${F_}/>`,
    document: `<path d="M38 4h34l10 10v62H38z" ${S_}/><path d="M72 4v10h10" ${S_}/><rect x="45" y="20" width="24" height="5" rx="2" fill="currentColor" opacity=".55"/>${[32, 39, 46, 53, 60].map(y => `<rect x="45" y="${y}" width="${y === 60 ? 18 : 30}" height="3" rx="1.5" ${F_}/>`).join('')}`,
    wireframe: `<rect x="12" y="10" width="96" height="60" rx="3" ${S_} stroke-dasharray="4 3"/><rect x="20" y="18" width="38" height="26" ${S_}/><path d="M20 18l38 26M58 18L20 44" ${S_} opacity=".5"/><rect x="64" y="18" width="36" height="5" rx="2" ${F_}/><rect x="64" y="28" width="30" height="5" rx="2" ${F_}/><rect x="20" y="52" width="80" height="10" rx="2" ${F_}/>`,
    animation: `<rect x="14" y="12" width="92" height="52" rx="3" ${S_}/><path d="M54 28v20l17-10z" ${A_}/><path d="M24 54c10-14 18-14 26-6" ${S_} opacity=".45"/><circle cx="24" cy="54" r="3" ${H_}/><rect x="14" y="70" width="92" height="3" rx="1.5" ${F_}/><rect x="14" y="70" width="38" height="3" rx="1.5" ${A_}/>`,
    ui: `<rect x="10" y="8" width="100" height="64" rx="4" ${S_}/><path d="M10 20h100" ${S_}/><circle cx="17" cy="14" r="2" fill="currentColor" opacity=".5"/><circle cx="24" cy="14" r="2" fill="currentColor" opacity=".5"/><circle cx="31" cy="14" r="2" fill="currentColor" opacity=".5"/><rect x="18" y="28" width="36" height="6" rx="2" fill="currentColor" opacity=".55"/><rect x="18" y="38" width="28" height="4" rx="2" ${F_}/><rect x="18" y="50" width="20" height="8" rx="3" ${A_}/><rect x="62" y="28" width="40" height="36" rx="3" ${F_}/>`,
    resume: `<path d="M38 4h44v72H38z" ${S_}/><circle cx="50" cy="17" r="6" ${A_}/><rect x="60" y="13" width="16" height="4" rx="2" fill="currentColor" opacity=".55"/><rect x="60" y="20" width="12" height="3" rx="1.5" ${F_}/>${[32, 38, 44, 52, 58, 64].map(y => `<rect x="45" y="${y}" width="${y % 12 ? 30 : 22}" height="3" rx="1.5" ${F_}/>`).join('')}`,
    '3d': `<path d="M60 10l28 14v30L60 70 32 54V24z" ${S_}/><path d="M32 24l28 14 28-14M60 38v32" ${S_}/><path d="M60 38l28-14v30L60 70z" ${A_} opacity=".85"/><ellipse cx="60" cy="74" rx="26" ry="3" fill="currentColor" opacity=".12"/>`,
    research: `<path d="M30 6h40v60H30z" ${S_}/>${[16, 23, 30, 37].map(y => `<rect x="37" y="${y}" width="26" height="3" rx="1.5" ${F_}/>`).join('')}<circle cx="72" cy="50" r="12" ${S_}/><path d="M81 59l12 12" fill="none" style="stroke:var(--ui-cyan)" stroke-width="5" stroke-linecap="round"/>`,
    email: `<rect x="18" y="16" width="84" height="50" rx="4" ${S_}/><path d="M18 20l42 28 42-28" ${S_}/><rect x="44" y="52" width="32" height="8" rx="3" ${A_}/>`,
    colortype: `<circle cx="30" cy="30" r="12" ${A_}/><circle cx="54" cy="30" r="12" ${H_}/><circle cx="78" cy="30" r="12" fill="currentColor" opacity=".35"/><text x="18" y="70" font-family="Georgia, serif" font-size="24" fill="currentColor">Aa</text><text x="62" y="70" font-family="Segoe UI, sans-serif" font-size="24" font-weight="600" fill="currentColor" opacity=".6">Aa</text>`,
    diagram: `<rect x="10" y="30" width="26" height="18" rx="4" ${S_}/><rect x="84" y="10" width="26" height="18" rx="4" ${A_}/><rect x="84" y="52" width="26" height="18" rx="4" ${S_}/><path d="M36 39c22 0 22-20 44-20M36 39c22 0 22 22 44 22" ${S_}/><path d="M76 15l6 4-6 4M76 57l6 4-6 4" ${S_}/>`,
    flier: `<path d="M36 4h48v72H36z" ${S_}/><rect x="36" y="4" width="48" height="26" ${A_}/><rect x="42" y="36" width="34" height="7" rx="2" fill="currentColor" opacity=".55"/><rect x="42" y="47" width="26" height="3" rx="1.5" ${F_}/>${[40, 48, 56, 64, 72].map(x => `<path d="M${x} 62v14" ${S_} stroke-dasharray="2 2" opacity=".5"/>`).join('')}`,
    website: `<rect x="10" y="8" width="100" height="64" rx="4" ${S_}/><path d="M10 18h100" ${S_}/><rect x="10" y="18" width="100" height="28" ${F_}/><rect x="18" y="26" width="40" height="6" rx="2" fill="currentColor" opacity=".55"/><rect x="18" y="36" width="18" height="6" rx="3" ${A_}/>${[18, 48, 78].map(x => `<rect x="${x}" y="52" width="24" height="14" rx="2" ${F_}/>`).join('')}`,
    social: `<rect x="14" y="10" width="54" height="60" rx="4" ${S_}/><rect x="14" y="10" width="54" height="38" rx="4" ${A_} opacity=".85"/><rect x="20" y="54" width="34" height="5" rx="2" fill="currentColor" opacity=".55"/><rect x="76" y="6" width="30" height="68" rx="6" ${S_}/><rect x="76" y="6" width="30" height="40" rx="6" ${H_}/><rect x="81" y="52" width="20" height="4" rx="2" fill="currentColor" opacity=".55"/>`,
    watercolor: `<path d="M22 46c4-22 30-30 50-26s32 18 28 34-30 20-48 16-34-6-30-24z" style="fill:var(--ui-cyan)" opacity=".22"/><path d="M40 52c2-12 16-16 26-13s16 10 13 19-17 11-26 9-15-4-13-15z" style="fill:var(--ui-mark)" opacity=".55"/><path d="M30 40c10-8 22-6 30 0" ${S_} opacity=".55"/><circle cx="88" cy="28" r="1.6" fill="currentColor" opacity=".5"/><circle cx="94" cy="34" r="1" fill="currentColor" opacity=".5"/><rect x="40" y="70" width="40" height="2" rx="1" ${F_}/>`,
    dataviz: `<path d="M16 8v58h90" ${S_}/>${[[24, 40], [38, 28], [52, 34], [66, 18], [80, 24], [94, 12]].map(([x, y]) => `<rect x="${x}" y="${y}" width="9" height="${66 - y}" ${A_}/>`).join('')}<path d="M24 34l14-12 14 6 14-16 14 6 14-12" fill="none" style="stroke:var(--ui-mark)" stroke-width="2.5"/>`,
  };
  // what the box says while it is empty: one of these, changing now and then
  const PROMPTS = ['A flyer for the spring craft fair', 'A one-page menu for the harvest supper', 'Slides for the monthly team meeting',
    'A poster for the open day', 'An email about the new opening hours', 'A one-page guide from my notes'];

  // Light unless the theme button was pressed to dark. The page's own parts (the outline round a selected element, the
  // comment pins) are drawn inside the page's frame, so they are given the theme's colors too (themeCss).
  function applyTheme() {
    const dark = localStorage.getItem('studio.theme') === 'dark';
    document.body.classList.toggle('dark', dark);
    $('#themeBtn').replaceChildren(ico(dark ? 'sun' : 'moon', 15));
    $('#themeBtn').title = dark ? 'Light theme' : 'Dark theme';
    refreshLayerTheme();
  }
  $('#themeBtn').onclick = () => { localStorage.setItem('studio.theme', document.body.classList.contains('dark') ? 'light' : 'dark'); applyTheme(); };
  // a color of the theme (a name in studio.css), as the browser works it out now
  const themeColor = name => getComputedStyle(document.body).getPropertyValue(name).trim();
  // The colors of the studio's own marks drawn over a page (the outline round the selected element, the comment pins), as
  // values written into the rules. They are not custom properties on the page's root: the Edit tab lists the page's own
  // tokens, and a name that exists only while the page is open in the studio must never be offered there or written into it.
  function themeCss() {
    const sel = themeColor('--ui-cyan'), selOn = themeColor('--ui-on-cyan'), pin = themeColor('--ui-mark'), pinOn = themeColor('--ui-on-mark'), done = themeColor('--ui-ink-3');
    return '#__studio_layer .hov{outline:1.5px solid ' + sel + ';background:color-mix(in srgb,' + sel + ' 9%,transparent)}'
      + '#__studio_layer .sel{outline:2px solid ' + sel + '}'
      + '#__studio_layer .lbl{background:' + sel + ';color:' + selOn + '}'
      + '#__studio_layer .pin{background:' + pin + ';color:' + pinOn + ';box-shadow:2px 2px 0 ' + pinOn + '}'
      + '#__studio_layer .pin.res{background:' + done + '}'
      + '[contenteditable]{outline:2px dashed ' + pin + '!important;outline-offset:2px}';
  }
  function refreshLayerTheme() {
    try { const st = frame.contentDocument.querySelector('style[data-studio-theme]'); if (st) st.textContent = themeCss(); } catch (e) { /* no page open */ }
  }
  applyTheme();

  // "Dec 5", "11 hours ago": when a project was last opened
  function when(t) {
    if (!t) return '—';
    const s = Date.now() / 1000 - t;
    if (s < 60) return 'Just now';
    if (s < 3600) return Math.round(s / 60) + ' min ago';
    if (s < 86400) { const h = Math.round(s / 3600); return h + ' hour' + (h === 1 ? '' : 's') + ' ago'; }
    if (s < 86400 * 2) return 'Yesterday';
    if (s < 86400 * 7) return Math.floor(s / 86400) + ' days ago';
    const d = new Date(t * 1000);
    return d.toLocaleDateString(undefined, d.getFullYear() === new Date().getFullYear() ? { month: 'short', day: 'numeric' } : { month: 'short', day: 'numeric', year: 'numeric' });
  }
  const viewedOf = p => p.viewed || p.modified / 1e9;
  // the heading and the line under it, for each section of the home page
  const HOME_HEADS = {
    projects: ['Your projects', 'Open one, bring in a ZIP, or describe a new page.'],
    systems: ['Design systems', 'The type, colors and rules your pages follow.'],
    templates: ['Templates', 'Pages a design system offers to start from.'],
    settings: ['Settings', 'Which AI answers, and how it checks its work.'],
  };
  // How many the Templates page lists: those of the chosen design system, or of the first one
  function templatesShown() {
    const ds = HOME.ds || (systemsList()[0] || {}).id, all = HOME.allTemplates || {};
    if (!ds) return '';
    if (all[ds] == null && HOME.countFor !== ds) {
      HOME.countFor = ds;
      api('templates?' + qs({ project: ds })).then(r => { (HOME.allTemplates = HOME.allTemplates || {})[ds] = r.templates.length; HOME.countFor = null; homeCounts(); }).catch(() => { HOME.countFor = null; });
    }
    const was = (HOME.oldTemplates || {})[ds];   // (until the new number is there)
    return all[ds] != null ? all[ds] : was != null ? was : '';
  }
  function homeCounts() {
    const counts = {
      projects: S.projects.filter(p => !p.archived && !p.isDesignSystem).length,
      systems: S.projects.filter(p => p.isDesignSystem && !p.archived).length,
      templates: templatesShown(),
    };
    $$('[data-count]').forEach(b => { b.textContent = String(counts[b.dataset.count] == null ? '' : counts[b.dataset.count]); });
  }

  const DRAFTS = {};   // by project: what is typed in its chat and not sent, and the files added to it
  function keepDraft() {
    const ta = $('#askText');
    if (S.project && ta && $('#pane-ask').dataset.project === S.project) DRAFTS[S.project] = { text: ta.value, files: S.attach };
  }
  async function showHome() {
    keepDraft();
    S.project = null; S.path = null;
    $('#home').hidden = false; $('#workspace').hidden = true; $('#fileActions').hidden = true;
    $('#crumbs').innerHTML = '';
    document.title = 'Design Studio';
    try {
      const r = await api('projects');
      S.projects = r.projects;
      $('#projectsDir').textContent = r.projectsDir;
      $('#projectsDir').title = r.projectsDir;
    } catch (e) { toast(e.message, true); }
    HOME.sel = new Set([...HOME.sel].filter(id => S.projects.some(p => p.id === id && !p.isDesignSystem)));
    HOME.oldTemplates = HOME.allTemplates || HOME.oldTemplates;
    HOME.tplFor = null; HOME.allTemplates = null;   // templates may have changed while a project was open
    renderComposer();
    renderHomeList();
    loadEngine();
  }

  // ---- the composer
  const systemsList = () => S.projects.filter(p => p.isDesignSystem && !p.archived);
  const titleOf = id => (S.projects.find(p => p.id === id) || {}).title || id || '';
  async function renderComposer() {
    const systems = systemsList();
    // the owner chooses the design system (here or in the list's filter) and the choice is kept; only a lone system
    // is taken without asking
    if (!systems.some(p => p.id === HOME.ds)) HOME.ds = systems.length === 1 ? systems[0].id : '';
    const wp = HOME.where ? S.projects.find(p => p.id === HOME.where) : null;
    if (HOME.where && !wp) HOME.where = '';
    $('#homeWhereName').textContent = wp ? wp.title : 'New project';
    $('#homeDs').disabled = !!wp;   // a page in a project you have uses that project's design system
    $('#homeDsName').textContent = wp ? (titleOf(HOME.tplDs) || '…') : (titleOf(HOME.ds) || (systems.length ? 'Choose one' : 'None'));
    $('#homeDs').classList.toggle('hm-need', !wp && !HOME.ds && systems.length > 0);
    if (S.engine) $('#homeEngineName').textContent = ENGINE_NAMES[S.engine.chosen];
    if (S.settings) showModel(S.settings.model);
    $('#homeTpl').hidden = !!HOME.collapsed;   // the picker rises above the bar only while it is wanted
    $('#homeAll').setAttribute('aria-expanded', HOME.collapsed ? 'false' : 'true');
    $('#homeAll').classList.toggle('on', !HOME.collapsed);
    renderQuick(); homeCounts();
    renderFilesList(); updateChosen();
    const want = wp ? wp.id : HOME.ds;
    if (want && HOME.tplFor !== want) {
      HOME.tplFor = want; HOME.templates = null; drawGrid();
      let r = { templates: [], designSystem: null };
      try { r = await api('templates?' + qs({ project: want })); } catch (e) { /* only Blank and the kinds */ }
      if (HOME.tplFor !== want) return;
      HOME.templates = r.templates; HOME.tplDs = r.designSystem; homeCounts();
      if (HOME.tile.kind === 'template' && (HOME.tile.ds !== r.designSystem || !r.templates.some(t => t.path === HOME.tile.t.path))) HOME.tile = { kind: 'blank' };
      updateChosen();
      if (wp) $('#homeDsName').textContent = titleOf(r.designSystem) || 'None';
    }
    if (!want) { HOME.templates = []; HOME.tplFor = null; }
    drawGrid();
  }
  // choosing a format, a template or a skill: its opening words go into the box
  function pickTile(t) {
    const g = $('#homeGrid'), ta = $('#homePrompt'), was = kindPhrase(ta.value);
    if (t.kind === 'type' || t.kind === 'skill') {   // the opening words replace another's and keep what was written after them
      const rest = was ? ta.value.slice(was.trim().length).replace(/^\s+/, '') : ta.value.trim();
      ta.value = t.phrase + rest;
    } else if (was && ta.value.trim() === was.trim()) ta.value = '';   // leaving a kind with nothing added
    HOME.tile = t; const kept = g.scrollTop; drawGrid(); g.scrollTop = kept; updateChosen(); renderQuick();   // the picker stays where it was: the chosen tile stays in view
    ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); ta.dispatchEvent(new Event('input'));
  }
  // the formats asked for most, one press each in the bar; the others are in the picker ("All 17 formats")
  const QUICK_KINDS = ['slides', 'document', 'flier', 'ui', 'website', 'social'];
  function renderQuick() {
    const box = $('#homeQuick'); if (!box) return;
    box.innerHTML = '';
    const chip = (label, on, t, tip) => el('button', { class: 'hm-quickchip' + (on ? ' on' : ''), text: label, 'aria-pressed': on ? 'true' : 'false', title: tip, onclick: () => pickTile(t) });
    box.append(chip('Blank', HOME.tile.kind === 'blank', { kind: 'blank' }, 'A blank Letter page'));
    for (const key of QUICK_KINDS) {
      const k = KINDS.find(x => x.key === key);
      if (k) box.append(chip(k.label, HOME.tile.kind === 'type' && HOME.tile.key === k.key, { kind: 'type', key: k.key, name: k.label, phrase: k.phrase }, k.phrase.trim() + '…'));
    }
    // the button of the picker has the name of what was chosen there, when none of the chips beside it has
    const t = HOME.tile, seen = NARROW_BAR.matches ? QUICK_KINDS.slice(0, 4) : QUICK_KINDS;   // (studio.css shows fewer of them there)
    const other = t.kind === 'template' ? t.t.name : t.kind === 'skill' || (t.kind === 'type' && !seen.includes(t.key)) ? t.name : '';
    $('#homeAll').classList.toggle('picked', !!other);
    $('#homeAll').replaceChildren(el('span', { text: other || 'All ' + (KINDS.length || '') + (KINDS.length ? ' ' : '') + 'formats' }), ico('down', 12));
  }
  const NARROW_BAR = matchMedia('(max-width: 1180px)');
  NARROW_BAR.addEventListener('change', renderQuick);
  function drawGrid() {
    const g = $('#homeGrid'); g.innerHTML = '';
    const pick = pickTile;
    const tile = (on, thumb, name, sub, t, tip) => el('button', { class: 'hm-tile' + (on ? ' on' : ''), title: tip || (name + (sub ? ' · ' + sub : '')), 'aria-pressed': on ? 'true' : 'false', onclick: () => pick(t) },
      thumb, el('span', { class: 'hm-tile-name', text: name }), sub ? el('span', { class: 'hm-tile-sub', text: sub }) : null);
    const kindArt = key => {
      const art = el('span', { class: 'hm-thumb hm-type' + (KIND_ART[key] ? ' art' : ''), text: KIND_ART[key] ? '' : ((KINDS.find(k => k.key === key) || {}).glyph || '✦') });
      if (KIND_ART[key]) art.innerHTML = '<svg viewBox="0 0 120 80" aria-hidden="true">' + KIND_ART[key] + '</svg>';
      return art;
    };
    $$('.hm-src button').forEach(b => { b.classList.toggle('on', b.dataset.src === HOME.src); b.setAttribute('aria-selected', b.dataset.src === HOME.src ? 'true' : 'false'); });
    $('#homeTplLabel').textContent = HOME.src === 'skills' ? 'Skills from GitHub' : 'Formats and templates';
    if (HOME.src === 'skills') {   // skills from GitHub: each a tile, its picture its kind's, and a tile to add more
      // grouped by what each is for (Roblox 3D and motion, UI and web design...), a heading over each group
      const order = c => { const i = SKILL_GROUPS.indexOf(c); return i < 0 ? SKILL_GROUPS.length : i; };
      const sorted = [...SKILLS].sort((a, b) => order(a.category) - order(b.category) || a.name.localeCompare(b.name) || a.repo.localeCompare(b.repo));
      let group = null;
      for (const s of sorted) {
        if ((s.category || 'Other') !== group) {
          group = s.category || 'Other';
          g.append(el('div', { class: 'hm-group', role: 'heading', 'aria-level': '3', text: group + ' · ' + sorted.filter(x => (x.category || 'Other') === group).length }));
        }
        const kind = KINDS.find(k => k.key === s.kind);
        // its example's picture when it has one (a template the skill made, in a design system), else its kind's drawing
        const shown = pickedExample(s) || s.example, many = skillExamples(s).length;
        const art = shown ? el('span', { class: 'hm-thumb', style: { backgroundImage: tplThumb(shown.system, { path: shown.path }) } }) : kindArt(s.kind);
        if (many > 1) art.append(el('span', { class: 'hm-excount', text: many + ' examples', title: many + ' examples: choose one under the picker' }));
        art.classList.add('hm-skill-art');
        g.append(tile(HOME.tile.kind === 'skill' && HOME.tile.skill.id === s.id, art, s.name, (kind ? kind.label + ' · ' : s.label ? s.label + ' · ' : '') + s.repo.split('/')[0],
          { kind: 'skill', skill: s, name: s.name, phrase: skillPhrase(s) }, s.name + ' (github.com/' + s.repo + ')\n' + (s.description || '').slice(0, 300)));
      }
      g.append(el('div', { class: 'hm-group', role: 'heading', 'aria-level': '3', text: 'Add more skills' }));
      g.append(el('button', { class: 'hm-tile hm-addskill', title: 'Add skills from a public GitHub repository', onclick: openSkillImport },
        el('span', { class: 'hm-thumb hm-type' }, ico('plus', 26, { sw: 1.4 })), el('span', { class: 'hm-tile-name', text: 'Add from GitHub' }), el('span', { class: 'hm-tile-sub', text: 'owner/repo' })));
      if (!SKILLS.length) g.append(el('span', { class: 'hm-loading', text: 'No skills yet: add a repository of Claude skills from GitHub.' }));
      rovingTiles(g);
      return;
    }
    g.append(tile(HOME.tile.kind === 'blank', el('span', { class: 'hm-thumb hm-blank' }), 'Blank', '', { kind: 'blank' }));
    if (HOME.templates === null) g.append(el('span', { class: 'hm-loading', text: 'Loading templates…' }));
    else if (!HOME.where && !HOME.ds && systemsList().length) g.append(el('span', { class: 'hm-loading', text: 'Choose a design system to see its templates.' }));
    const ds = HOME.tplDs;
    for (const t of [...(HOME.templates || [])].sort((a, b) => a.name.localeCompare(b.name))) {
      const dir = t.path.slice(0, t.path.lastIndexOf('/') + 1);
      const img = el('span', { class: 'hm-thumb', style: { backgroundImage: tplThumb(ds, t) } });
      g.append(tile(HOME.tile.kind === 'template' && HOME.tile.t.path === t.path, img, t.name, t.section || titleOf(ds), { kind: 'template', t, ds }));
    }
    let formatGroup = null;   // the formats come in groups (studio_kinds.py), a heading over each
    for (const k of KINDS) {
      if (k.group && k.group !== formatGroup) { formatGroup = k.group; g.append(el('div', { class: 'hm-group', role: 'heading', 'aria-level': '3', text: formatGroup })); }
      const art = el('span', { class: 'hm-thumb hm-type' + (KIND_ART[k.key] ? ' art' : ''), text: KIND_ART[k.key] ? '' : k.glyph });
      if (KIND_ART[k.key]) art.innerHTML = '<svg viewBox="0 0 120 80" aria-hidden="true">' + KIND_ART[k.key] + '</svg>';
      g.append(tile(HOME.tile.kind === 'type' && HOME.tile.key === k.key, art, k.label, '', { kind: 'type', key: k.key, name: k.label, phrase: k.phrase }));
    }
    rovingTiles(g);
  }
  // The picker is one stop for Tab (the chosen tile, or the first); the arrow keys move between the tiles, Home and End go to the ends.
  function rovingTiles(grid) {
    const tiles = [...grid.querySelectorAll('.hm-tile')];
    const cur = tiles.find(x => x.classList.contains('on')) || tiles[0];
    tiles.forEach(x => { x.tabIndex = x === cur ? 0 : -1; });
  }
  $('#homeGrid').addEventListener('keydown', e => {
    const tile = e.target.closest && e.target.closest('.hm-tile');
    if (!tile || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return;
    const tiles = [...e.currentTarget.querySelectorAll('.hm-tile')], i = tiles.indexOf(tile), r = tile.getBoundingClientRect();
    let to = null;
    if (e.key === 'ArrowLeft') to = tiles[i - 1]; else if (e.key === 'ArrowRight') to = tiles[i + 1];
    else if (e.key === 'Home') to = tiles[0]; else if (e.key === 'End') to = tiles[tiles.length - 1];
    else {   // up and down: the tile in the next row that stands nearest to this one's left edge
      const down = e.key === 'ArrowDown', top = x => x.getBoundingClientRect().top;
      const rows = tiles.filter(x => down ? top(x) > r.bottom - 2 : x.getBoundingClientRect().bottom < r.top + 2);
      if (rows.length) {
        const row = down ? Math.min(...rows.map(top)) : Math.max(...rows.map(top));
        to = rows.filter(x => Math.abs(top(x) - row) < 4).reduce((a, b) => (Math.abs(b.getBoundingClientRect().left - r.left) < Math.abs(a.getBoundingClientRect().left - r.left) ? b : a));
      }
    }
    if (!to) return;
    e.preventDefault();
    tiles.forEach(x => { x.tabIndex = x === to ? 0 : -1; });
    to.focus(); to.scrollIntoView({ block: 'nearest' });
  });
  function updateChosen() {
    const t = HOME.tile;
    drawSkillExamples();
    $('#homeChosen').textContent = t.kind === 'template' ? 'From the template “' + t.t.name + '”' : t.kind === 'type' ? 'Finish the sentence, then press Create'
      : t.kind === 'skill' ? 'The skill “' + t.name + '” (' + t.skill.repo + ')' + skillStartNote(t.skill) + ': finish the sentence, then press Create' : 'A blank Letter page';
    $('#homeChosen').title = $('#homeChosen').textContent;
  }
  function skillStartNote(s) {
    const ex = pickedExample(s), short = n => String(n || '').replace(/\s*\([^)]*\)\s*$/, '');
    if (skillExample(s)) return ', starting from its example “' + short(ex.name) + '”';
    if (!ex) return skillExamples(s).length ? ', starting fresh' : '';
    return ' (its example “' + short(ex.name) + '” is in ' + titleOf(ex.system) + ')';
  }
  // the strip under the picker: a chosen skill's examples, to choose the one Create starts from, and Start fresh
  function drawSkillExamples() {
    const box = $('#homeSkillEx');
    if (!box) return;
    box.innerHTML = '';
    const t = HOME.tile, exs = HOME.src === 'skills' && t.kind === 'skill' ? skillExamples(t.skill) : [];
    box.hidden = !exs.length;
    if (!exs.length) return;
    const id = t.skill.id, cur = HOME.skillEx[id] === -1 ? -1 : (HOME.skillEx[id] >= 0 && HOME.skillEx[id] < exs.length ? HOME.skillEx[id] : 0);
    const choose = i => { HOME.skillEx[id] = i; lsSet('skillex', HOME.skillEx); drawGrid(); updateChosen(); };
    box.append(el('span', { class: 'hm-skillex-label', text: exs.length > 1 ? exs.length + ' examples of ' + t.name + ': start from' : 'Start from' }));
    exs.forEach((ex, i) => box.append(el('button', { class: 'hm-skillex-item' + (cur === i ? ' on' : ''), 'aria-pressed': cur === i ? 'true' : 'false',
      title: ex.name + ' (in ' + titleOf(ex.system) + ')', onclick: () => choose(i) },
      el('span', { class: 'hm-skillex-thumb', style: { backgroundImage: tplThumb(ex.system, { path: ex.path }) } }),
      el('span', { class: 'hm-skillex-name', text: String(ex.name || '').replace(/\s*\([^)]*\)\s*$/, '') }))));
    box.append(el('button', { class: 'hm-skillex-item fresh' + (cur === -1 ? ' on' : ''), 'aria-pressed': cur === -1 ? 'true' : 'false',
      title: 'Start from the skill’s kind of page, not from an example', onclick: () => choose(-1) },
      el('span', { class: 'hm-skillex-thumb fresh' }, ico('plus', 20, { sw: 1.4 })), el('span', { class: 'hm-skillex-name', text: 'Start fresh' })));
  }
  function renderFilesList() {
    const box = $('#homeFilesList'); box.innerHTML = '';
    HOME.files.forEach((f, i) => box.append(el('span', { class: 'hm-file', title: f.name }, ico('clip', 12), short(f.name, 32),
      el('button', { class: 'x', text: '×', title: 'Remove', 'aria-label': 'Remove ' + f.name, onclick: () => { HOME.files.splice(i, 1); renderFilesList(); } }))));
  }
  // Puts a floating menu (already in the page, so its size is known) next to the part that opened it: under it, or above it
  // when there is more room there, and never past an edge of the window (a menu that is still too long scrolls).
  // anchor: the part (or a point { x, y }); opts.up: above it, whatever the room; opts.gap: the space between.
  function placeMenu(m, anchor, opts) {
    opts = opts || {};
    menuAnchor = anchor.focus ? anchor : null; menuAnchorAt = Date.now();
    const r = anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : { left: anchor.x, right: anchor.x, top: anchor.y, bottom: anchor.y };
    const W = window.innerWidth, H = window.innerHeight, pad = 8, gap = opts.gap == null ? 2 : opts.gap;
    m.style.maxHeight = ''; m.style.top = 'auto'; m.style.bottom = 'auto';
    const width = m.offsetWidth, height = m.offsetHeight;
    const room = { below: H - r.bottom - gap - pad, above: r.top - gap - pad };
    const up = opts.up != null ? opts.up : height > room.below && room.above > room.below;
    const space = Math.max(120, up ? room.above : room.below);
    m.style.left = Math.max(pad, Math.min(W - width - pad, r.left)) + 'px';
    m.style.maxHeight = space + 'px';
    if (up) m.style.bottom = Math.max(pad, H - r.top + gap) + 'px'; else m.style.top = Math.max(pad, r.bottom + gap) + 'px';
    if (anchor.matches && anchor.matches(':focus-visible')) menuKeys(m, anchor, () => m.remove());
  }
  // A menu opened from the keyboard takes it: arrows move, Enter presses, Esc or Tab closes it and gives the keyboard back
  function menuKeys(m, anchor, close) {
    const items = () => [...m.querySelectorAll('button:not(:disabled)')].filter(b => b.offsetWidth);
    if (items()[0]) items()[0].focus();
    m.onkeydown = e => {
      const list = items(), i = list.indexOf(document.activeElement);
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); list[(i + (e.key === 'ArrowDown' ? 1 : list.length - 1)) % list.length].focus(); }
      else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); close(); anchor.focus(); }
    };
  }
  // The Export and the More menu are always in the page, and only shown and hidden
  function shownMenu(btn, m) {
    const close = () => { m.hidden = true; };
    btn.onclick = e => { e.stopPropagation(); m.hidden = !m.hidden; if (!m.hidden && btn.matches(':focus-visible')) menuKeys(m, btn, close); };
    m.addEventListener('click', () => { menuAnchor = btn; menuAnchorAt = Date.now(); }, true);   // a dialog that an entry opens gives the keyboard back to the button
    document.addEventListener('click', close);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !m.hidden) { e.preventDefault(); e.stopPropagation(); close(); btn.focus(); } }, true);
  }
  // a menu under (or, for the bar at the foot, above) the button that opened it; the chosen entry has a tick
  function homeMenu(anchor, items) {
    $$('.menu.floating').forEach(m => m.remove());
    const m = el('div', { class: 'menu floating hm-menu', style: { position: 'fixed' } },
      items.map(it => it.head ? el('div', { class: 'hm-menu-head', text: it.head })
        : el('button', { class: it.on ? 'on' : '', title: it.title || '', onclick: () => { m.remove(); it.run(); } }, el('span', { class: 'tick' }, it.on ? ico('check', 13) : null), it.label)));
    document.body.append(m);
    placeMenu(m, anchor, { up: anchor.getBoundingClientRect().top > window.innerHeight / 2, gap: 5 });
    setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }), 0);
  }
  $('#homeDs').onclick = e => {
    e.stopPropagation();
    const systems = systemsList();
    if (!systems.length) { toast('Import a design system first.', true); return; }
    homeMenu($('#homeDs'), systems.map(p => ({ label: p.title, on: p.id === HOME.ds, run: () => { HOME.ds = p.id; lsSet('ds', p.id); renderComposer(); if (HOME.tab === 'templates') renderHomeList(); } })));
  };
  $('#homeWhere').onclick = e => {
    e.stopPropagation();
    // projects that can take a new page: linked to a system and holding a copy of it (the organized library is
    // linked but keeps each design's own files, so it takes none)
    const mine = S.projects.filter(p => !p.archived && !p.isDesignSystem && p.designSystem && p.dsCopy !== false).sort((a, b) => viewedOf(b) - viewedOf(a));
    const items = [{ label: 'New project', title: 'A new project holds this page and its own copy of the design system', on: !HOME.where, run: () => { HOME.where = ''; renderComposer(); } }, { head: 'A page in a project you have' }];
    for (const p of mine) items.push({ label: p.title + (p.group ? ' · ' + p.group : ''), on: HOME.where === p.id, run: () => { HOME.where = p.id; renderComposer(); } });
    for (const p of systemsList()) items.push({ label: p.title + ' (a new template)', on: HOME.where === p.id, run: () => { HOME.where = p.id; renderComposer(); } });
    homeMenu($('#homeWhere'), items);
  };
  // the model menu, as other dashboards have one: the same setting as the chat's menu (studio-settings.json "model")
  $('#homeModel').onclick = e => {
    e.stopPropagation();
    const cur = (S.settings && S.settings.model) || MODELS[0][0];
    const queue = S.engine && S.engine.chosen === 'queue';
    const items = [];
    if (usesClaudeModel()) {
      items.push({ head: queue ? 'Model (not used by the request queue)' : 'Model' });
      for (const [id, label] of MODELS) items.push({ label, on: id === cur, title: id, run: () => chooseModel(id) });
      if (!MODELS.some(m => m[0] === cur)) items.push({ label: cur, on: true, title: 'Set in studio-settings.json', run: () => {} });
    } else {
      items.push({ head: 'Model' }, { label: engineModelText(), on: true, title: 'Set in Settings, AI engine', run: () => openSettings('engine') });
    }
    items.push({ head: 'Reached through ' + (S.engine ? ENGINE_NAMES[S.engine.chosen] : 'Claude') });
    items.push({ label: 'AI engine settings…', run: () => openSettings('engine') });
    homeMenu($('#homeModel'), items);
  };
  // the picker: opened by "All formats", closed by its Close button, Esc, a press anywhere outside the bar, or Create
  function setPicker(open) { HOME.collapsed = !open; renderComposer(); }
  $('#homeCollapse').onclick = () => setPicker(false);
  $('#homeAll').onclick = () => {
    const keys = $('#homeAll').matches(':focus-visible');
    setPicker(HOME.collapsed);
    const tile = $('#homeGrid .hm-tile.on') || $('#homeGrid .hm-tile');
    if (keys && !HOME.collapsed && tile) tile.focus();   // it lies before the button in the page, so Tab would pass it by
  };
  document.addEventListener('mousedown', e => { if (!HOME.collapsed && !$('#home').hidden && !e.target.closest('#homeComposer, .menu, #modal')) setPicker(false); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !HOME.collapsed && !$('#home').hidden && $('#modal').hidden) { e.stopPropagation(); setPicker(false); $('#homeAll').focus(); } }, true);
  $('#homeAttach').onclick = () => $('#homeFiles').click();
  // Start with a sketch: the drawing goes with the new project's message
  $('#homeSketch').onclick = () => openSketch(file => { HOME.files.push(file); renderFilesList(); const t = $('#homePrompt'); if (!t.value.trim()) t.value = 'Build this from my sketch: '; t.focus(); });
  $('#homeFiles').onchange = e => { HOME.files.push(...e.target.files); e.target.value = ''; renderFilesList(); };
  $('#homeComposer').addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); $('#homeComposer').classList.add('drop'); } });
  $('#homeComposer').addEventListener('dragleave', () => $('#homeComposer').classList.remove('drop'));
  $('#homeComposer').addEventListener('drop', e => { $('#homeComposer').classList.remove('drop'); if (e.dataTransfer && e.dataTransfer.files.length) { e.preventDefault(); HOME.files.push(...e.dataTransfer.files); renderFilesList(); } });
  $('#homePrompt').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); homeCreate(); } });
  $('#homePrompt').addEventListener('input', () => { const t = $('#homePrompt'); t.style.height = 'auto'; t.style.height = Math.min(140, Math.max(38, t.scrollHeight)) + 'px'; t.style.overflowY = t.scrollHeight > 140 ? 'auto' : 'hidden'; });
  let phIdx = 0;   // the example in the empty box changes now and then
  setInterval(() => { const t = $('#homePrompt'); if (t && !$('#home').hidden && !t.value && document.activeElement !== t) t.placeholder = PROMPTS[phIdx = (phIdx + 1) % PROMPTS.length]; }, 4500);   // (after Quit the page is replaced: nothing to change then)
  $('#homeCreate').onclick = () => homeCreate();

  function nameFromPrompt(text) {
    const words = text.split(/\n/)[0].replace(/[\\/:*?"<>|#%]+/g, ' ').split(/\s+/).filter(Boolean).slice(0, 7).join(' ');
    const n = short(words, 48).replace(/[.…,;\s]+$/, '');
    return n ? n.charAt(0).toUpperCase() + n.slice(1) : 'Untitled';
  }
  function uniqueProjectName(base) {
    const taken = new Set(S.projects.flatMap(p => [p.id.toLowerCase(), String(p.title).toLowerCase()]));
    if (!taken.has(base.toLowerCase())) return base;
    for (let i = 2; i < 100; i++) if (!taken.has((base + ' ' + i).toLowerCase())) return base + ' ' + i;
    return base + ' ' + Date.now();
  }
  async function newDesignUnique(project, name, fromProject, fromPath, kind) {
    for (let i = 1; i < 10; i++) {
      try { return await api('designs/new', { project, name: i === 1 ? name : name + ' ' + i, fromProject, fromPath, kind }); }
      catch (e) { if (!/already exists/i.test(e.message)) throw e; }
    }
    throw new Error('A page with that name already exists.');
  }
  // Add skills from a public GitHub repository: look first (its licence, each skill, what would be copied and what
  // left out), then import the ticked ones with the kind each starts as. Only text is copied; scripts never are.
  function guessKind(name) {
    const w = name.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);   // whole words: "build" is not "ui"
    const has = (...xs) => w.some(t => xs.some(x => x.endsWith('*') ? t.startsWith(x.slice(0, -1)) : t === x));
    if (has('code', 'sfx', 'audio', 'sound', 'setup', 'install*', 'orchestrat*', 'test*', 'deploy*', 'git', 'sql', 'api', 'mcp')) return null;   // not a design
    if (has('ui', 'ux', 'interface', 'hud', 'frontend', 'web', 'screen*', 'app', 'apps')) return 'ui';
    if (has('3d', 'model*', 'mesh*', 'voxel*', 'asset*')) return '3d';
    if (has('map*', 'level*', 'diagram*', 'flow*')) return 'diagram';
    if (has('vfx', 'anim*', 'motion', 'gif*')) return 'animation';
    if (has('slide*', 'deck*', 'present*')) return 'slides';
    if (has('poster*', 'flyer*', 'flier*')) return 'flier';
    if (has('canvas', 'art', 'algorithmic', 'paint*', 'watercolor', 'illustrat*')) return 'watercolor';
    if (has('data', 'chart*', 'viz', 'dataviz')) return 'dataviz';
    if (has('game', 'plan*', 'doc*', 'brand*', 'guide*', 'write*')) return 'document';
    return '';
  }
  function openSkillImport() {
    const box = el('div', { class: 'skill-import' });
    const input = el('input', { type: 'text', placeholder: 'owner/name or https://github.com/owner/name', style: { width: '100%' } });
    const look = el('button', { class: 'primary', text: 'Find skills' });
    const out = el('div', { class: 'skill-found' });
    const kb = n => n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' B';
    look.onclick = async () => {
      out.innerHTML = ''; out.append(el('p', { class: 'muted small', text: 'Reading the repository on GitHub…' }));
      let r;
      try { r = await api('skills/github/list', { repo: input.value }); } catch (e) { out.innerHTML = ''; out.append(el('p', { class: 'warn', text: e.message })); return; }
      out.innerHTML = '';
      out.append(el('p', { class: 'small' }, el('b', { text: r.repo }), ' · ', String(r.skills.length) + ' skill' + (r.skills.length === 1 ? '' : 's') + '. Only text files are copied (SKILL.md and its references); scripts and programs are left out and never run.'));
      out.append(el('details', { class: 'small' }, el('summary', { text: r.license ? 'License (read it before using the skills)' : 'No license file found: ask the author before using these' }),
        el('pre', { class: 'skill-licence', text: r.license || '' })));
      const rows = r.skills.map(s => {
        const g = guessKind(s.name);
        const ck = el('input', { type: 'checkbox', checked: g !== null });
        const sel = el('select', { title: 'The page it starts as' }, el('option', { value: '', text: 'Claude makes the page' }), KINDS.map(k => el('option', { value: k.key, text: k.label })));
        sel.value = g || '';
        const row = el('label', { class: 'skill-row' }, ck, el('span', { class: 'skill-info' }, el('b', { text: s.name }),
          el('span', { class: 'muted small', text: ' ' + (s.description || '').slice(0, 180) + ((s.description || '').length > 180 ? '…' : '') }),
          el('span', { class: 'muted small skill-files', text: 'Copies ' + s.copy.length + ' text file' + (s.copy.length === 1 ? '' : 's') + ' (' + kb(s.copyBytes) + ')' + (s.leave ? '; leaves out ' + s.leave + ' (' + s.leaveKinds.slice(0, 6).join(' ') + ')' : '') + (g === null ? '. Not a design skill (code, sound or setup), so not ticked.' : '') })), sel);
        return { s, ck, sel, row };
      });
      rows.forEach(x => out.append(x.row));
      const go_ = el('button', { class: 'primary', text: 'Import the ticked skills' });
      go_.onclick = async () => {
        const pick = rows.filter(x => x.ck.checked);
        if (!pick.length) { toast('Tick at least one skill.'); return; }
        go_.disabled = true; go_.textContent = 'Importing…';
        try {
          const kinds = {}; pick.forEach(x => { kinds[x.s.folder] = x.sel.value; });
          const res = await api('skills/github/import', { repo: r.repo, folders: pick.map(x => x.s.folder), kinds });
          await loadSkills();
          HOME.src = 'skills'; lsSet('tplsrc', 'skills'); renderComposer();
          modalClose();
          toast('Imported ' + res.skills.length + ' skill' + (res.skills.length === 1 ? '' : 's') + ' from ' + r.repo + '.');
        } catch (e) { toast(e.message, true); go_.disabled = false; go_.textContent = 'Import the ticked skills'; }
      };
      out.append(el('div', { class: 'row', style: { marginTop: '10px' } }, go_));
    };
    input.addEventListener('keydown', e => { if (e.key === 'Enter') look.onclick(); });
    box.append(el('p', { class: 'small', text: 'A repository of Claude skills (folders with a SKILL.md). Each skill you import becomes a tile under Skills: Claude builds the page in its style.' }),
      el('div', { class: 'row' }, input, look), out);
    modalOpen('Add skills from GitHub', box);
    $('#modal .modal-box').classList.add('wide');
    setTimeout(() => input.focus(), 50);
  }
  async function homeCreate() {
    const prompt = $('#homePrompt').value.trim();
    const t = HOME.tile;
    const phrased = t.kind === 'type' || t.kind === 'skill';
    const rest = phrased ? prompt.slice(prompt.startsWith(t.phrase.trim()) ? t.phrase.trim().length : 0).replace(/^[\s:]+/, '') : '';
    if (t.kind === 'type' && !rest) { toast('Finish the sentence (what it is for), then Create.'); $('#homePrompt').focus(); return; }
    if (t.kind === 'skill' && !rest) { toast('Finish the sentence (what to make with the ' + t.name + ' skill), then Create.'); $('#homePrompt').focus(); return; }
    // a skill starts as its kind's page (a UI mockup, a 3D object...); a skill with no kind leaves the page to Claude
    const kindKey = t.kind === 'type' ? t.key : t.kind === 'skill' ? (t.skill.kind || undefined) : undefined;
    const skillId = t.kind === 'skill' ? t.skill.id : undefined;
    const example = t.kind === 'skill' ? skillExample(t.skill) : null;   // the skill's example as the starting page
    if (t.kind === 'template' && (HOME.templates === null || t.ds !== HOME.tplDs)) { toast('The templates are still loading; try again in a moment.'); return; }
    const btn = $('#homeCreate');
    if (btn.disabled) return;
    btn.disabled = true;
    let made = null;   // a project this Create made, removed again if a later step fails
    try {
      let project = HOME.where, page = '';
      if (!project) {
        if (!HOME.ds) {
          if (!systemsList().length) throw new Error('Import a design system first.');
          toast('Choose the design system for it first.');
          btn.disabled = false;
          $('#homeDs').click();
          return;
        }
        const base = t.kind === 'template' ? t.t.name : phrased ? nameFromPrompt(rest) : prompt ? nameFromPrompt(prompt) : 'Untitled';
        const r = await api('projects/new', { name: uniqueProjectName(base), designSystem: HOME.ds, starter: t.kind !== 'template' && !example && !(t.kind === 'skill' && !kindKey), kind: example ? undefined : kindKey, skill: skillId });
        project = made = r.project; page = r.page;
      }
      if (t.kind === 'template') page = (await newDesignUnique(project, t.t.name, t.ds, t.t.path)).path;
      else if (example) page = (await newDesignUnique(project, nameFromPrompt(rest), example.system, example.path)).path;
      else if (HOME.where && !(t.kind === 'skill' && !kindKey)) page = (await newDesignUnique(project, phrased ? nameFromPrompt(rest) + ' (' + t.name + ')' : prompt ? nameFromPrompt(prompt) : 'Untitled page', null, null, kindKey)).path;
      const attach = [];
      for (const f of HOME.files) {
        try {
          const r = await fetch('/api/upload?' + qs({ project, dir: 'uploads', name: f.name }), { method: 'POST', headers: { 'X-Studio': '1', 'Content-Type': 'application/octet-stream' }, body: f });
          const j = await r.json();
          if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
          attach.push(j.path);
        } catch (e) { toast('Could not upload ' + f.name + ': ' + e.message, true); }
      }
      // a format's words go as written; the request carries the format's key for Claude's brief
      const text = !prompt ? '' : t.kind === 'blank' ? 'Build this page: ' + prompt : prompt;
      S.pendingAsk = (text || attach.length) ? { project, text: text || 'Look at the attached files.', attach, kind: kindKey || '', skill: skillId || '' } : null;
      $('#homePrompt').value = ''; $('#homePrompt').style.height = ''; HOME.files = []; HOME.where = ''; HOME.tile = { kind: 'blank' };
      HOME.collapsed = true;   // the picker is put away with the page it started
      made = null;
      go(project, page);
      const madeWhat = page ? page.split('/').pop() : 'the project';
      toast(S.pendingAsk ? 'Made ' + madeWhat + '. Claude is on it in the chat.' : 'Made ' + madeWhat + '.');
    } catch (e) {
      toast(e.message, true);
      if (made) { try { await api('projects/delete', { project: made }); } catch (e2) { /* it stays, and shows in the list */ } }
      try { S.projects = (await api('projects')).projects; renderHomeList(); } catch (e3) { /* the next visit reloads it */ }
    }
    btn.disabled = false;
  }

  // ---- the list: Projects, Design systems, Templates
  $$('#homeTabs button').forEach(b => { b.onclick = () => { HOME.tab = b.dataset.tab; lsSet('tab', HOME.tab); HOME.sel.clear(); renderHomeList(); }; });
  $$('.hm-view button').forEach(b => { b.onclick = () => { HOME.view = b.dataset.view; lsSet('view', HOME.view); renderHomeList(); }; });
  $('#homeFilter').onchange = e => {
    HOME.filter = e.target.value; lsSet('filter', HOME.filter); HOME.sel.clear(); renderHomeList();
    // choosing a design system's projects chooses that system for new designs too
    if (HOME.filter.startsWith('ds:') && systemsList().some(s => s.id === HOME.filter.slice(3))) { HOME.ds = HOME.filter.slice(3); lsSet('ds', HOME.ds); renderComposer(); }
  };
  $('#homeBtn').onclick = () => go(null);
  function filterProjects() { HOME.sel.clear(); renderHomeList(); }   // the search box: ticks apply only to what is shown
  $('#projectFilter').addEventListener('input', filterProjects);
  function sortBy(key) {
    HOME.sort = HOME.sort.key === key ? { key, dir: -HOME.sort.dir } : { key, dir: key === 'name' ? 1 : -1 };
    lsSet('sort', HOME.sort); rerenderKeepFocus('#homeList thead .hm-sort[data-key="' + key + '"]');
  }
  function rerenderKeepFocus(sel) {   // the table is rebuilt; the keyboard stays on the same control
    renderHomeList();
    const e = sel && $(sel);
    if (e) e.focus();
  }
  const rowSel = id => '#homeList tr[data-id="' + CSS.escape(id) + '"]';
  function thumbFor(p) {
    const s = el('span', { class: 'hm-rthumb' });
    if (p.thumbnail) s.style.backgroundImage = 'url("' + pageUrl(p.id, p.thumbnail) + '")';
    else if (p.mainThumb) s.style.backgroundImage = 'url("/api/thumb?' + qs({ project: p.id, path: p.mainPage }) + '")';
    else { s.classList.add('none'); if (p.pages) s.style.backgroundImage = 'url("' + PAGE_GLYPH + '")'; }   // its picture is still being made
    return s;
  }
  async function toggleFavorite(p) {
    if (HOME.favBusy.has(p.id)) return;   // a quick double click sends one change
    HOME.favBusy.add(p.id);
    const want = !p.favorite;
    try { await api('projects/meta', { project: p.id, favorite: want }); p.favorite = want; } catch (e) { toast(e.message, true); }
    HOME.favBusy.delete(p.id);
    rerenderKeepFocus(rowSel(p.id) + ' .hm-star, #projectGrid .proof[data-id="' + CSS.escape(p.id) + '"] .star');
  }
  function renderHomeList() {
    $$('#homeTabs button').forEach(b => { b.classList.toggle('on', b.dataset.tab === HOME.tab); b.setAttribute('aria-checked', b.dataset.tab === HOME.tab ? 'true' : 'false'); });
    $$('.hm-view button').forEach(b => { b.classList.toggle('on', b.dataset.view === HOME.view); b.setAttribute('aria-pressed', b.dataset.view === HOME.view ? 'true' : 'false'); });
    const fsel = $('#homeFilter');
    fsel.hidden = HOME.tab !== 'projects';
    const settings = HOME.tab === 'settings';   // the Settings tab has no search, filter or view
    $('#homeSearch').hidden = settings; $('.hm-view').hidden = settings;
    const [title, sub] = HOME_HEADS[HOME.tab] || HOME_HEADS.projects;
    $('#homeTitle').textContent = title; $('#homeSub').textContent = HOME.tab === 'projects' && !S.projects.length ? 'Bring in a ZIP, or try it with the sample.' : sub;
    $('#importBox').hidden = HOME.tab !== 'projects' && HOME.tab !== 'systems';   // bringing a ZIP in: for projects and design systems
    homeCounts();
    if (settings) {
      HOME.listTok++;
      const box = $('#homeList'), grid = $('#projectGrid');
      box.innerHTML = ''; grid.innerHTML = ''; box.hidden = false; grid.hidden = true;
      $('#homeBulk').hidden = true;
      renderSettingsTab(box);
      return;
    }
    if (HOME.tab === 'projects') {
      const groups = [...new Set(S.projects.filter(p => !p.archived && !p.isDesignSystem).map(p => p.group).filter(Boolean))].sort();
      // a design system's projects (and the system itself), so the list can be narrowed to one system
      const systemOpts = systemsList().map(s => ['ds:' + s.id, 'Design system: ' + s.title + ' (' + S.projects.filter(p => !p.archived && p.designSystem === s.id).length + ')']);
      const opts = [['', 'All projects'], ['fav', 'Favorites'], ...systemOpts, ...groups.map(g => ['g:' + g, g]), ['none', 'No group'], ['archived', 'Archived']];
      if (!opts.some(o => o[0] === HOME.filter)) HOME.filter = '';
      fsel.innerHTML = ''; opts.forEach(([v, t]) => fsel.append(el('option', { value: v, text: t })));
      fsel.value = HOME.filter;
    }
    $('#projectFilter').placeholder = HOME.tab === 'projects' ? 'Search projects' : HOME.tab === 'systems' ? 'Search design systems' : 'Search templates';
    const box = $('#homeList'), grid = $('#projectGrid');
    HOME.listTok++;
    box.innerHTML = ''; grid.innerHTML = '';
    box.hidden = false; grid.hidden = true;
    if (HOME.tab === 'projects') renderProjectsTab(box, grid);
    else if (HOME.tab === 'systems') renderSystemsTab(box, grid);
    else renderTemplatesTab(box, grid);
    renderBulk();
  }
  function sortHead(label, key, cls) {
    const on = HOME.sort.key === key;
    return el('th', { class: cls || '', 'aria-sort': on ? (HOME.sort.dir > 0 ? 'ascending' : 'descending') : null }, el('button', { class: 'hm-sort' + (on ? ' on' : ''), 'data-key': key, onclick: () => sortBy(key), title: 'Sort by ' + label.toLowerCase() },
      label, on ? ico(HOME.sort.dir > 0 ? 'chevup' : 'down', 11) : null));
  }
  function projectsShown() {
    const q = $('#projectFilter').value.trim().toLowerCase();
    const f = HOME.filter;
    let list = S.projects.filter(p => {
      if (f === 'archived') { if (!p.archived) return false; } else if (p.archived) return false;
      if (f === 'fav' && !p.favorite) return false;
      if (f.startsWith('g:') && (p.group !== f.slice(2) || p.isDesignSystem)) return false;
      if (f.startsWith('ds:') && p.designSystem !== f.slice(3) && p.id !== f.slice(3)) return false;
      if (f === 'none' && (p.group || p.isDesignSystem)) return false;
      return !q || (p.title + ' ' + p.id + ' ' + (p.group || '') + ' ' + (p.mainPage || '')).toLowerCase().includes(q);
    });
    const { key, dir } = HOME.sort;
    const val = p => key === 'name' ? p.title.toLowerCase() : key === 'group' ? (p.group || '~').toLowerCase() : key === 'pages' ? p.pages
      : key === 'ds' ? (p.isDesignSystem ? p.title : titleOf(p.designSystem) || '~').toLowerCase() : viewedOf(p);
    list.sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * dir || a.title.localeCompare(b.title));
    return list;
  }
  // the design system a project is linked to, as a link that opens the system (a system shows itself)
  function dsLink(p) {
    if (p.isDesignSystem) return el('span', { class: 'muted', text: 'This system' });
    if (!p.designSystem) return el('span', { class: 'muted', text: '—' });
    return el('button', { class: 'link hm-dslink', text: titleOf(p.designSystem), title: 'Open the design system ' + titleOf(p.designSystem),
      onclick: e => { e.stopPropagation(); go(p.designSystem); } });
  }
  function renderProjectsTab(box, grid) {
    const list = projectsShown();
    if (!S.projects.length) {   // the first screen of a new person: an empty proof, and the two ways to begin (a page of one's own needs a design system)
      box.append(el('div', { class: 'hm-empty-sheet' },
        el('div', { class: 'crop' }, el('div', { class: 'tile', text: 'No projects yet' })),
        el('p', { text: 'Bring in a ZIP you saved from Claude Design. New pages are made with the design system that comes in it.' }),
        el('div', { class: 'row' },
          el('button', { class: 'primary', text: 'Bring in a ZIP', onclick: () => { setIntake(false); $('#importPath').focus(); } }),
          el('button', { text: 'Try it with a sample', title: 'Two made-up projects that come with the studio: a village fair, and its design system', onclick: e => { e.currentTarget.disabled = true; bringIn('sample', {}).then(() => { if (!S.projects.length) renderHomeList(); }); } }))));   // (the button again, when it did not work)
      return;
    }
    if (!list.length) { box.append(el('p', { class: 'hm-empty', text: 'Nothing matches.' })); return; }
    if (HOME.view === 'grid') { box.hidden = true; grid.hidden = false; const last = lastOpenedId(); grid.append(el('div', { class: 'grid sheet' }, list.map(p => projCard(p, p.id === last)))); return; }
    const pickable = list.filter(p => !p.isDesignSystem);   // design systems are changed one at a time, from their ⋯ menu
    const allOn = pickable.length > 0 && pickable.every(p => HOME.sel.has(p.id));
    const head = el('tr', {},
      el('th', { class: 'hm-ck' }, el('input', { type: 'checkbox', 'aria-label': 'Select all', checked: allOn, disabled: !pickable.length, onchange: e => { pickable.forEach(p => e.target.checked ? HOME.sel.add(p.id) : HOME.sel.delete(p.id)); rerenderKeepFocus('#homeList thead .hm-ck input'); } })),
      sortHead('Name', 'name', 'hm-name'), sortHead('Last opened', 'viewed', 'hm-col-when'), sortHead('Design system', 'ds', 'hm-col-ds'), sortHead('Group', 'group', 'hm-col-group'), sortHead('Pages', 'pages', 'hm-num'), el('th', { class: 'hm-act' }));
    const rows = list.map(p => {
      const more = el('button', { class: 'hm-icon', title: 'More', 'aria-label': 'More', onclick: e => { e.stopPropagation(); projectMenu(p, more); } }, ico('more', 16));
      const star = el('button', { class: 'hm-icon hm-star' + (p.favorite ? ' on' : ''), title: p.favorite ? 'Remove from favorites' : 'Favorite', 'aria-label': 'Favorite', 'aria-pressed': p.favorite ? 'true' : 'false', onclick: e => { e.stopPropagation(); toggleFavorite(p); } }, ico('star', 15, { fill: !!p.favorite }));
      const pageName = p.mainPage ? p.mainPage.split('/').pop().replace(/\.dc\.html$|\.html?$/i, '') : '';
      const tr = el('tr', { class: 'hm-row' + (HOME.sel.has(p.id) ? ' sel' : ''), tabindex: '0', title: p.id, 'data-id': p.id, onclick: () => go(p.id),
        onkeydown: e => { if (e.target !== e.currentTarget) return;   // Enter on a checkbox, star or ⋯ is theirs, not the row's
          if (e.key === 'Enter') go(p.id); if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) { e.preventDefault(); projectMenu(p, tr); } },
        oncontextmenu: e => { e.preventDefault(); projectMenu(p, tr); } },
        el('td', { class: 'hm-ck', onclick: e => e.stopPropagation() }, p.isDesignSystem ? null : el('input', { type: 'checkbox', 'aria-label': 'Select ' + p.title, checked: HOME.sel.has(p.id), onchange: e => { e.target.checked ? HOME.sel.add(p.id) : HOME.sel.delete(p.id); rerenderKeepFocus(rowSel(p.id) + ' .hm-ck input'); } })),
        el('td', { class: 'hm-name' }, el('span', { class: 'hm-namecell' }, thumbFor(p), el('span', { class: 'hm-ntext' },
          el('span', { class: 'hm-title', text: p.title }),
          p.isDesignSystem ? el('span', { class: 'hm-tag', text: 'Design system' }) : (/^untitled$/i.test(p.title) && pageName ? el('span', { class: 'hm-sub', text: pageName }) : null)))),
        el('td', { class: 'hm-when hm-col-when' }, p.viewed ? el('time', { title: new Date(p.viewed * 1000).toLocaleString(), text: when(p.viewed) }) : el('span', { title: 'Changed ' + new Date(viewedOf(p) * 1000).toLocaleString(), text: 'Not yet' })),
        el('td', { class: 'hm-ds hm-col-ds' }, dsLink(p)),
        el('td', { class: 'hm-group hm-col-group', text: p.group || '—' }),
        el('td', { class: 'hm-num', text: String(p.pages) }),
        el('td', { class: 'hm-act' }, more, star));
      return tr;
    });
    box.append(el('table', { class: 'hm-table' }, el('thead', {}, head), el('tbody', {}, rows)));
  }
  function renderBulk() {
    const bar = $('#homeBulk'); bar.innerHTML = '';
    const ids = HOME.tab === 'projects' ? [...HOME.sel] : [];
    bar.hidden = !ids.length;
    if (!ids.length) return;
    const chosen = ids.map(id => S.projects.find(p => p.id === id)).filter(p => p && !p.isDesignSystem);
    const allArchived = chosen.length > 0 && chosen.every(p => p.archived);
    const each = async (fn, done) => {
      $$('#homeBulk button').forEach(b => { b.disabled = true; });   // one run at a time
      for (const p of chosen) { try { await fn(p); } catch (e) { toast(p.title + ': ' + e.message, true); } }
      HOME.sel.clear(); await showHome(); if (done) toast(done);
    };
    bar.append(el('span', { text: ids.length + ' selected' }),
      el('button', { text: 'Move to group…', onclick: async () => {
        const existing = [...new Set(S.projects.map(x => x.group).filter(g => g && g !== 'Design system'))].sort();
        const v = await askText('Group for ' + ids.length + ' project' + (ids.length === 1 ? '' : 's'), '', 'Move', existing, 'Leave it empty for no group. Design systems keep their own group.');
        if (v !== null) each(p => p.isDesignSystem ? null : api('projects/meta', { project: p.id, group: v }), 'Moved');
      } }),
      el('button', { text: allArchived ? 'Restore' : 'Archive', onclick: () => each(p => api('projects/meta', { project: p.id, archived: !allArchived }), allArchived ? 'Restored' : 'Archived (filter: Archived)') }),
      el('button', { text: 'Favorite', onclick: () => each(p => api('projects/meta', { project: p.id, favorite: true }), 'Added to favorites') }),
      el('button', { class: 'danger', text: 'Delete…', onclick: async () => {
        if (await askConfirm('Delete ' + ids.length + ' project' + (ids.length === 1 ? '' : 's'), 'Move ' + chosen.map(p => '"' + p.title + '"').join(', ') + ' to projects/.trash? Their files stay there until you empty it.', 'Delete')) each(p => api('projects/delete', { project: p.id }), 'Moved to projects/.trash');
      } }),
      el('div', { class: 'spacer' }),
      el('button', { class: 'link', text: 'Clear', onclick: () => { HOME.sel.clear(); renderHomeList(); } }));
  }
  function renderSystemsTab(box, grid) {
    const q = $('#projectFilter').value.trim().toLowerCase();
    const list = S.projects.filter(p => p.isDesignSystem && (!q || p.title.toLowerCase().includes(q))).sort((a, b) => (a.archived ? 1 : 0) - (b.archived ? 1 : 0) || viewedOf(b) - viewedOf(a));
    const using = id => S.projects.filter(p => p.designSystem === id).length;
    box.append(el('div', { class: 'hm-tabhead' }, el('div', { class: 'spacer' }),
      el('button', { class: 'pc-only', text: 'Import a Claude Design export…', onclick: () => { setIntake(false); $('#importBox').scrollIntoView({ behavior: 'smooth', block: 'center' }); $('#importPath').focus(); } })));
    if (!list.length) { box.append(el('p', { class: 'hm-empty', text: q ? 'Nothing matches.' : 'No design system yet. Import a Claude Design export that has one.' })); return; }
    if (HOME.view === 'grid') { box.append(el('div', { class: 'grid sheet' }, list.map(p => projCard(p, false)))); return; }
    box.append(el('table', { class: 'hm-table' },
      el('thead', {}, el('tr', {}, el('th', { class: 'hm-name' }, 'Name'), el('th', { class: 'hm-col-when' }, 'Updated'), el('th', { class: 'hm-num' }, 'Templates'), el('th', { class: 'hm-num' }, 'Projects using it'), el('th', { class: 'hm-act' }))),
      el('tbody', {}, list.map(p => {
        const more = el('button', { class: 'hm-icon', title: 'More', 'aria-label': 'More', onclick: e => { e.stopPropagation(); projectMenu(p, more); } }, ico('more', 16));
        const nT = HOME.allTemplates && HOME.allTemplates[p.id] != null ? String(HOME.allTemplates[p.id]) : '…';
        return el('tr', { class: 'hm-row', tabindex: '0', onclick: () => go(p.id), onkeydown: e => { if (e.target === e.currentTarget && e.key === 'Enter') go(p.id); } },
          el('td', { class: 'hm-name' }, el('span', { class: 'hm-namecell' }, thumbFor(p), el('span', { class: 'hm-ntext' },
            el('span', { class: 'hm-title', text: p.title }), p.archived ? el('span', { class: 'hm-sub', text: 'Archived' }) : null))),
          el('td', { class: 'hm-when hm-col-when', text: when(p.modified / 1e9) }),
          el('td', { class: 'hm-num ds-count', 'data-ds': p.id, text: nT }),
          el('td', { class: 'hm-num', text: String(using(p.id)) }),
          el('td', { class: 'hm-act' }, more));
      }))));
    // template counts, fetched once
    if (!HOME.allTemplates || S.projects.some(x => x.isDesignSystem && HOME.allTemplates[x.id] == null)) {
      HOME.allTemplates = HOME.allTemplates || {};
      S.projects.filter(x => x.isDesignSystem).forEach(p => api('templates?' + qs({ project: p.id })).then(r => { HOME.allTemplates[p.id] = r.templates.length; $$('.ds-count[data-ds="' + CSS.escape(p.id) + '"]').forEach(td => { td.textContent = String(r.templates.length); }); }).catch(() => {}));
    }
  }
  async function renderTemplatesTab(box, grid) {
    const ds = HOME.ds || (systemsList()[0] || {}).id;
    if (!ds) { box.append(el('p', { class: 'hm-empty', text: 'No design system yet.' })); return; }
    box.append(el('p', { class: 'hm-loading', text: 'Loading templates…' }));
    const tok = ++HOME.listTok;
    let r;
    try { r = await api('templates?' + qs({ project: ds })); } catch (e) { if (HOME.tab === 'templates' && tok === HOME.listTok) { box.innerHTML = ''; box.append(el('p', { class: 'hm-empty', text: e.message })); } return; }
    if (HOME.tab !== 'templates' || tok !== HOME.listTok) return;
    box.innerHTML = '';
    const q = $('#projectFilter').value.trim().toLowerCase();
    const list = r.templates.filter(t => !q || (t.name + ' ' + (t.section || '') + ' ' + t.description).toLowerCase().includes(q)).sort((a, b) => a.name.localeCompare(b.name));
    const use = t => { HOME.where = ''; HOME.ds = r.designSystem; HOME.tile = { kind: 'template', t, ds: r.designSystem }; HOME.collapsed = true; renderComposer(); $('#homePrompt').focus(); };
    const open = t => go(r.designSystem, t.path);
    if (!list.length) { box.append(el('p', { class: 'hm-empty', text: 'Nothing matches.' })); return; }
    const thumb = t => el('span', { class: 'hm-rthumb', style: { backgroundImage: 'url("/api/thumb?' + qs({ project: r.designSystem, path: t.path }) + '")' } });
    if (HOME.view === 'grid') {
      box.append(el('div', { class: 'grid sheet' }, list.map(t => proofCard({
        href: '#/p/' + encodeURIComponent(r.designSystem) + '/' + encPath(t.path), title: t.name, tip: t.description || t.name,
        thumb: 'url("/api/thumb?' + qs({ project: r.designSystem, path: t.path }) + '")', slug: t.section || 'Other',
        tag: t.review ? el('span', { class: 'rv ' + t.review, text: REVIEW_NAMES[t.review] }) : null,
        actions: [el('button', { class: 'use', text: 'Use', title: 'Start a new page from this template', onclick: e => { e.stopPropagation(); use(t); } })] }))));
      return;
    }
    box.append(el('table', { class: 'hm-table' },
      el('thead', {}, el('tr', {}, el('th', { class: 'hm-name' }, 'Name'), el('th', { class: 'hm-col-group' }, 'Section'), el('th', { class: 'hm-col-group' }, 'Design system'), el('th', {}, 'Review'), el('th', { class: 'hm-act' }))),
      el('tbody', {}, list.map(t => el('tr', { class: 'hm-row', tabindex: '0', title: t.description || t.name, onclick: () => open(t), onkeydown: e => { if (e.target === e.currentTarget && e.key === 'Enter') open(t); } },
        el('td', { class: 'hm-name' }, el('span', { class: 'hm-namecell' }, thumb(t), el('span', { class: 'hm-ntext' }, el('span', { class: 'hm-title', text: t.name })))),
        el('td', { class: 'hm-group hm-col-group', text: t.section || '—' }),
        el('td', { class: 'hm-group hm-col-group', text: titleOf(r.designSystem) }),
        el('td', {}, t.review ? el('span', { class: 'rv ' + t.review, text: REVIEW_NAMES[t.review] }) : '—'),
        el('td', { class: 'hm-act' }, el('button', { class: 'hm-use', text: 'Use', title: 'Start a new page from this template', onclick: e => { e.stopPropagation(); use(t); } })))))));
  }
  // The project most recently opened, flagged on the contact sheet (nothing is flagged until one has been opened).
  function lastOpenedId() {
    let best = null;
    for (const p of S.projects) if (!p.archived && p.viewed && (!best || p.viewed > best.viewed)) best = p;
    return best ? best.id : null;
  }
  const whenLow = t => { const w = when(t); return /^(Just|Yesterday)/.test(w) ? w.charAt(0).toLowerCase() + w.slice(1) : w; };
  // One proof on the contact sheet: the page's picture on a white sheet with crop marks round it, its name (a link),
  // and a line in mono under it. Projects, design systems and templates all use it. o: { href, title, sub, tip, thumb (a CSS
  // background-image), thumbClass, note (words in place of a picture), flag, tag, slug, actions: [buttons], onMenu(anchor), id }
  function proofCard(o) {
    const pic = el('a', { class: 'crop', href: o.href, tabindex: '-1', 'aria-hidden': 'true' },
      o.flag ? el('span', { class: 'flag', text: o.flag }) : null,
      el('span', { class: 'tile' + (o.thumbClass ? ' ' + o.thumbClass : ''), style: o.thumb ? { backgroundImage: o.thumb } : null }, o.note ? el('span', { class: 'note', text: o.note }) : null));
    const name = el('div', { class: 'name' },
      el('a', { class: 'title', href: o.href, title: o.tip || o.title }, el('span', { text: o.title }), o.sub ? el('span', { class: 'sub', text: o.sub }) : null),
      o.tag || null, ...(o.actions || []));
    return el('article', { class: 'proof' + (o.flag ? ' first' : ''), 'data-id': o.id || null, oncontextmenu: o.onMenu ? (e => { e.preventDefault(); o.onMenu(e.currentTarget); }) : null },
      pic, name, el('div', { class: 'slug', text: o.slug, title: o.slug }));
  }
  function projCard(p, last) {
    let thumb = null, thumbClass = '', note = '';
    if (p.thumbnail) thumb = 'url("' + pageUrl(p.id, p.thumbnail) + '")';
    else if (p.mainThumb) { thumbClass = 'page-thumb'; thumb = 'url("/api/thumb?' + qs({ project: p.id, path: p.mainPage }) + '")'; }
    else { thumbClass = 'empty-thumb'; note = p.pages ? 'No picture yet' : 'Empty project'; }
    const pageName = p.mainPage ? p.mainPage.split('/').pop().replace(/\.dc\.html$|\.html?$/i, '') : '';
    const more = el('button', { class: 'ic-btn pmore', title: 'Rename, group, archive…', 'aria-label': 'More', onclick: e => { e.stopPropagation(); projectMenu(p, more); } }, ico('more', 16));
    const star = p.isDesignSystem ? null : el('button', { class: 'ic-btn star' + (p.favorite ? ' on' : ''), title: p.favorite ? 'Remove from favorites' : 'Favorite', 'aria-label': 'Favorite', 'aria-pressed': p.favorite ? 'true' : 'false',
      onclick: e => { e.stopPropagation(); toggleFavorite(p); } }, ico('star', 15, { fill: !!p.favorite }));
    // The menu also opens with a right-click, or from its button (the card's ⋯) by keyboard.
    return proofCard({ id: p.id, href: '#/p/' + encodeURIComponent(p.id), title: p.title, sub: /^untitled$/i.test(p.title) && pageName ? ' · ' + pageName : '',
      tip: (p.title === p.id ? p.title : p.title + '\n' + p.id) + (!p.isDesignSystem && p.designSystem ? '\nDesign system: ' + titleOf(p.designSystem) : ''),
      thumb, thumbClass, note, flag: last ? 'Last opened' : '', tag: p.archived ? el('span', { class: 'tag', text: 'Archived' }) : null,
      slug: p.isDesignSystem ? 'Design system · ' + p.pages + ' page' + (p.pages === 1 ? '' : 's') + ' · ' + whenLow(viewedOf(p))
        : p.pages + ' page' + (p.pages === 1 ? '' : 's') + ' · ' + (p.group ? p.group + ' · ' : '') + (p.viewed ? 'opened ' : 'changed ') + whenLow(viewedOf(p)),
      actions: [star, more], onMenu: a => projectMenu(p, a) });
  }
  // the strip that brings a ZIP in: one line, folded away when it is not wanted (remembered)
  function renderIntake() {
    const f = !!HOME.intakeFolded, b = $('#importFold');
    $('#importBox').classList.toggle('folded', f);
    b.setAttribute('aria-expanded', f ? 'false' : 'true');
    b.title = f ? 'Show the strip to bring in a ZIP' : 'Fold this strip away'; b.setAttribute('aria-label', b.title);
    b.replaceChildren(ico(f ? 'down' : 'chevup', 15));
  }
  function setIntake(folded) { HOME.intakeFolded = folded; lsSet('intakeFolded', folded); renderIntake(); }
  $('#importFold').onclick = () => setIntake(!HOME.intakeFolded);
  $('#importBox').addEventListener('click', e => { if (HOME.intakeFolded && e.target.closest('.intake-row') && e.target.id !== 'importFold') setIntake(false); });
  renderIntake();
  $('#importBtn').onclick = async () => {
    const zipPath = $('#importPath').value.trim().replace(/^"|"$/g, '');
    if (zipPath) await bringIn('import', { zipPath });
  };
  async function bringIn(how, body) {   // a ZIP of the person's own, or the sample that comes with the studio
    const msg = $('#importMsg');
    msg.hidden = false; msg.textContent = 'Importing…';
    $('#importBtn').disabled = true;   // a second click would unpack the same ZIP at the same time
    try {
      const r = await api(how, body);
      msg.textContent = r.message;
      HOME.allTemplates = null;
      await showHome();
      if (how === 'sample') picturesComing(r.added, 30);
    } catch (e) { msg.textContent = e.message; }
    $('#importBtn').disabled = false;
  }
  function picturesComing(names, tries) {   // they are made one by one in the background: each card gets its own as soon as it is there
    if (names.length && tries) setTimeout(async () => {
      let now;
      try { now = (await api('projects')).projects; } catch (e) { return; }
      if ($('#home').hidden) return;
      const late = names.filter(n => !now.some(p => p.id === n && (p.mainThumb || p.thumbnail)));
      if (late.length < names.length) { S.projects = now; renderHomeList(); }
      picturesComing(late, tries - 1);
    }, 1500);
  }
  $('#importPath').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('#importBtn').click(); } });

  // ------------------------------------------------------------ engine
  // Which AI answers the chat: chosen in the home page's Settings tab (studio-settings.json "engine"). Claude Code,
  // Codex and the owner's own LLM are the three main choices; the Claude API, the request queue and Automatic (the
  // first of Claude Code, the API and the queue that is ready, the studio's default) stay under "Other ways".
  const ENGINE_NAMES = { 'claude-code': 'Claude Code', api: 'Claude API', queue: 'Request queue', codex: 'Codex', 'own-llm': 'My own LLM' };
  const MAIN_ENGINES = ['claude-code', 'codex', 'own-llm'];
  // The Claude models to choose from: one setting (studio-settings.json "model") shown on the home page's composer
  // and in the chat, so a choice in either shows in both
  const MODELS = [['claude-opus-5-6', 'Opus 5.6'], ['claude-sonnet-5-6', 'Sonnet 5.6'], ['claude-haiku-5-5', 'Haiku 5.5'], ['claude-fable-5-2', 'Fable 5.2'],
    ['claude-opus-5-5', 'Opus 5.5'], ['claude-sonnet-5-5', 'Sonnet 5.5']];   // the first is the one that studio.py starts with
  const modelLabel = id => (MODELS.find(m => m[0] === id) || [id, id])[1];
  const usesClaudeModel = () => !S.engine || ['claude-code', 'api', 'queue'].includes(S.engine.chosen);
  function engineModelText() {   // what the composer's chip shows under the engine's name
    if (!S.engine || usesClaudeModel()) return modelLabel((S.settings && S.settings.model) || MODELS[0][0]);
    if (S.engine.chosen === 'codex') return (S.settings && S.settings.codex_model) || 'Default model';
    return (S.engine['own-llm'] && S.engine['own-llm'].label) || 'Local model';
  }
  function showModel(id) {
    id = id || MODELS[0][0];
    $('#homeModelName').textContent = usesClaudeModel() ? modelLabel(id) : engineModelText();
    for (const sel of [$('#modelSel'), $('#modelSet')].filter(Boolean)) {   // the chat's and the one in Settings
      if (![...sel.options].some(o => o.value === id)) sel.append(el('option', { value: id, text: id }));
      sel.value = id;
      if (sel.id === 'modelSel') sel.hidden = !usesClaudeModel();   // the Claude model means nothing to Codex or the owner's own LLM
    }
  }
  async function chooseModel(id) {
    try {
      S.settings = await api('settings', { model: id });
      showModel(S.settings.model || id);
      toast('Model: ' + modelLabel(S.settings.model || id));
    } catch (e) { toast(e.message, true); showModel(S.settings && S.settings.model); return; }
    await loadEngine(true);   // there can be two of Claude Code, and only the newer one knows it
    const needs = S.engine && S.engine.chosen === 'claude-code' && S.engine['claude-code'].needs;
    if (needs) toast(needs, true, 12000);
  }
  api('settings').then(s => { S.settings = s; showModel(s.model); if (!onWindows()) $('#importPath').placeholder = '~/Downloads/Claude Design projects.zip'; }).catch(() => {});
  async function loadEngine(fresh) {
    try { S.engine = await api('engine' + (fresh ? '?fresh=1' : '')); } catch (e) { return; }
    const b = $('#engineBadge');
    b.textContent = 'AI: ' + ENGINE_NAMES[S.engine.chosen];
    b.className = 'badge ' + (S.engine.fallback ? 'warn' : S.engine.chosen === 'queue' ? 'queue' : 'ready');
    b.title = S.engine.fallback ? ENGINE_NAMES[S.engine.setting] + ' is chosen but not ready, so ' + ENGINE_NAMES[S.engine.chosen] + ' answers for now. Click to see why.'
      : 'Messages go to ' + ENGINE_NAMES[S.engine.chosen] + '. Click to change it in Settings.';
    $('#homeEngineName').textContent = ENGINE_NAMES[S.engine.chosen];
    const ta = $('#askText');   // the chat's box names who answers
    if (ta) ta.placeholder = ta.placeholder.replace(/^Message [^…]*…/, 'Message ' + engineWho() + '…');
    showModel(S.settings && S.settings.model);
    showQueue();
  }
  function engineWho(key) {   // who answers now, or with a key, who that is
    key = key || (S.engine && S.engine.chosen);
    return key === 'codex' ? 'Codex' : key === 'own-llm' ? ((S.engine && S.engine['own-llm'] || {}).label || 'your LLM') : 'Claude';
  }
  function openSettings(section) {
    if (section) { HOME.settingsSec = section; lsSet('settingsSec', section); }
    HOME.tab = 'settings'; lsSet('tab', 'settings');
    if (S.project) go(null); else { renderHomeList(); $('#homePage').scrollTo({ top: 0 }); }
  }
  $('#engineBadge').onclick = () => { if (S.project) { setRightTab('ask'); setPhoneView('chat'); } else openSettings('engine'); };

  // ---- the Settings tab: sections down the left, one shown at a time. A new setting gets a section here.
  const SETTINGS_SECTIONS = [
    { id: 'engine', title: 'AI engine', render: renderEnginePanel },
    { id: 'checks', title: 'Model and checks', render: renderChecksSettings },
    { id: 'about', title: 'About', render: renderAboutSettings },
  ];
  function renderSettingsTab(box) {
    if (!SETTINGS_SECTIONS.some(s => s.id === HOME.settingsSec)) HOME.settingsSec = 'engine';
    const nav = el('nav', { class: 'st-nav', 'aria-label': 'Settings sections' },
      SETTINGS_SECTIONS.map(sec => el('button', { class: 'st-navbtn' + (sec.id === HOME.settingsSec ? ' on' : ''), text: sec.title,
        'aria-current': sec.id === HOME.settingsSec ? 'page' : null,
        onclick: () => { HOME.settingsSec = sec.id; lsSet('settingsSec', sec.id); renderHomeList(); } })));
    const sec = SETTINGS_SECTIONS.find(s => s.id === HOME.settingsSec);
    const panel = el('section', { class: 'st-panel', 'aria-label': sec.title });
    if (sec.id === 'engine') panel.addEventListener('input', () => { panel.dataset.typed = '1'; });   // (the other sections save at once)
    box.append(el('div', { class: 'st-page' }, nav, panel));
    sec.render(panel);
  }
  const stRow = (label, control, hint) => el('label', { class: 'st-field' }, el('span', { class: 'st-flabel', text: label }), control, hint ? el('span', { class: 'st-hint', text: hint }) : null);
  const stState = (st, words) => el('span', { class: 'st-state ' + (st.available ? (st.old ? 'wait' : 'ok') : st.state === 'loading' ? 'wait' : 'no'), text: words || (st.available ? (st.old ? 'Too old' : 'Ready') : 'Not ready') });
  const copyCode = text => el('span', { class: 'st-code' }, el('code', { text }), el('button', { class: 'link', text: 'Copy', onclick: e => { e.preventDefault(); navigator.clipboard.writeText(text); toast('Copied'); } }));
  async function saveSettings(change, msg) {
    try { S.settings = await api('settings', change); if (msg) toast(msg); return true; } catch (e) { toast(e.message, true); return false; }
  }
  async function pickEngine(key, box) {
    const ready = () => (S.engine[key] || {}).available;
    if (onPhone() && !ready()) {   // it may have been set up on the PC since this was drawn
      toast('Checking ' + ENGINE_NAMES[key] + ' on the PC…');
      await loadEngine(true);
      if (!ready()) { rerenderEngine(box); toast(ENGINE_NAMES[key] + ' is not ready yet. Set it up on the PC first.', true); return; }
    }
    if (!(await saveSettings({ engine: key }))) return;
    await loadEngine(true);
    const st = S.engine[key] || {};
    toast(key === 'auto' ? 'Automatic: ' + ENGINE_NAMES[S.engine.chosen] + ' answers'
      : st.available ? ENGINE_NAMES[key] + ' answers your messages now' : ENGINE_NAMES[key] + ' is chosen; it is not ready yet, so ' + ENGINE_NAMES[S.engine.chosen] + ' answers until it is', !st.available && key !== 'auto');
    rerenderEngine(box);
  }
  function rerenderEngine(box) {
    if (box && box.isConnected && box.closest('.st-panel')) { renderHomeList(); return; }
    if (box) { box.innerHTML = ''; renderEnginePanel(box); }
  }
  // The engine panel: one control to choose, then each engine's state and how to connect it. Also shown in a dialog
  // from the chat (renderEngineCard, its old name).
  async function renderEnginePanel(box) {
    box.append(el('p', { class: 'st-lead', text: 'Which AI answers your messages in the chat and builds what you describe. The choice is saved and lasts when Design Studio restarts.' }));
    const wait = el('p', { class: 'muted small', text: 'Checking the engines…' });
    box.append(wait);
    await loadEngine(true);
    wait.remove();
    if (!S.engine) { box.append(el('p', { class: 'muted', text: 'The engines could not be checked.' })); return; }
    if (!S.settings) { try { S.settings = await api('settings'); } catch (e) { S.settings = {}; } }
    const E = S.engine, setting = E.setting || 'auto';
    const seg = el('div', { class: 'st-seg', role: 'radiogroup', 'aria-label': 'AI engine Design Studio uses' },
      MAIN_ENGINES.map(k => el('button', { role: 'radio', 'aria-checked': setting === k ? 'true' : 'false',
        class: (setting === k ? 'on' : '') + (setting === 'auto' && E.chosen === k ? ' auto' : ''),
        title: setting === k ? 'In use' : 'Use ' + ENGINE_NAMES[k] + ' for Design Studio',
        onclick: () => { if (S.engine.setting !== k) pickEngine(k, box); } },   // (what is chosen now: it can be changed on the phone while this is shown)
        el('span', { class: 'st-dot ' + (E[k] && E[k].available ? (E[k].old ? 'wait' : 'ok') : E[k] && E[k].state === 'loading' ? 'wait' : 'no') }), ENGINE_NAMES[k])));
    const other = el('select', { 'aria-label': 'Other ways to reach an AI', onchange: () => { if (other.value) pickEngine(other.value, box); } },
      el('option', { value: '', text: 'Other ways…' }),
      el('option', { value: 'auto', text: 'Automatic (the first of Claude Code, the API and the queue that is ready)' }),
      el('option', { value: 'api', text: 'Claude API' + (E.api && E.api.available ? '' : ' (not ready)') }),
      el('option', { value: 'queue', text: 'Request queue (Claude in the desktop app answers)' }));
    if (!MAIN_ENGINES.includes(setting)) other.value = setting;
    box.append(el('div', { class: 'st-choose' }, el('span', { class: 'st-flabel', text: 'Design Studio uses' }), seg, other));
    const now = el('p', { class: 'st-now' });
    if (E.fallback) {
      now.classList.add('warn');
      now.append(el('b', { text: ENGINE_NAMES[setting] + ' is chosen but not ready' }), ' (' + ((E[setting] || {}).note || 'not ready') + '). ',
        ENGINE_NAMES[E.chosen] + ' answers your messages until it is. ', el('span', { class: 'pc-only', text: 'Connect it below' }), el('span', { class: 'phone-only', text: 'Set it up on the PC' }), ', then press Check again.');
    } else {
      now.append('In use now: ', el('b', { text: ENGINE_NAMES[E.chosen] }), setting === 'auto' ? ' (Automatic: the first that is ready)' : '', '.');
    }
    if (S.settings._sandbox) now.append(el('span', { class: 'muted', text: ' This is a test studio: choices last only until it stops.' }));
    box.append(now, el('p', { class: 'small muted phone-only', text: 'On the phone you choose between the AIs that are set up on the PC. Signing in, program paths and your own model\'s address are set there.' }));
    box.append(engineCard('claude-code', box), engineCard('codex', box), engineCard('own-llm', box));
    const more = el('details', { class: 'st-more' }, el('summary', { text: 'Other ways: the Claude API and the request queue' }));
    for (const k of ['api', 'queue']) {
      const st = E[k] || {};
      more.append(el('div', { class: 'st-mini' }, el('b', { text: ENGINE_NAMES[k] }), ' ', stState(st), el('span', { class: 'muted small', text: ' ' + (st.note || '') })));
    }
    more.append(el('p', { class: 'small muted', text: 'Request queue: in the Claude desktop app opened on the Design Studio folder, say "Apply the Design Studio requests."' }));
    box.append(more);
    box.append(el('p', { class: 'small muted st-foot', text: 'Every file an engine makes or changes records which engine and model did it: a made-by comment at the top of a page (never shown or printed), and the label in the Files tab and History. A page\'s web research and a page\'s own calls to Claude still use Claude.' }));
    box.append(el('div', { class: 'row' }, el('button', { text: 'Check again', onclick: async () => { await loadEngine(true); rerenderEngine(box); } })));
  }
  function renderEngineCard(box) { box.innerHTML = ''; renderEnginePanel(box); }
  function engineCard(key, box) {
    const st = S.engine[key] || {}, inUse = S.engine.chosen === key;
    const card = el('div', { class: 'st-card' + (inUse ? ' on' : '') }), ending = onWindows() ? '.exe' : '';
    const head = el('div', { class: 'st-chead' }, el('strong', { text: ENGINE_NAMES[key] }),
      stState(st, st.state === 'loading' ? 'Starting' : st.state === 'stopped' ? 'Not running' : null),
      inUse ? el('span', { class: 'st-inuse', text: 'In use' }) : null, el('div', { class: 'spacer' }),
      S.engine.setting === key ? null : el('button', { class: 'st-use', text: 'Use this', onclick: () => pickEngine(key, box) }));
    card.append(head);
    const body = el('div', { class: 'st-cbody' });
    card.append(body);
    if (key === 'claude-code') {
      body.append(el('p', { class: 'small', text: 'Claude Code on this PC, signed in with your Claude account. It reads and changes the project\'s files itself, sees the page before and after, and checks its own work. ' + (st.note ? 'Now: ' + st.note + '.' : '') }));
      if (st.signIn) body.append(el('div', { class: 'st-act' },
        el('button', { class: 'primary', text: 'Sign in Claude Code…', onclick: async () => { try { await api('claude-signin', {}); toast('A sign-in window opened. Finish signing in in your browser, then press Check again.'); } catch (e) { toast(e.message, true); } } }),
        el('span', { class: 'small muted' }, 'Once only. Or run it yourself: ', copyCode(st.signIn))));
      if (!st.path) body.append(el('p', { class: 'small pc-only', text: 'Claude Code was not found. Install it from claude.com/claude-code, or give the path of claude' + ending + ' below.' }));
      body.append(pathField('claude_path', 'claude' + ending, st.path, box));
    } else if (key === 'codex') {
      body.append(el('p', { class: 'small', text: 'OpenAI\'s Codex CLI on this PC, signed in with your ChatGPT or OpenAI account. Design Studio drives it as it drives Claude Code: it works in the project folder (only there, with no internet), sees the page before and after, and checks its work.' }));
      if (!st.installed) {
        body.append(el('div', { class: 'st-need' }, el('b', { text: 'Codex is not installed on this PC.' }), ' ',
          (onWindows() ? 'Install the Codex app from the Microsoft Store and sign in to it: Design Studio finds the Codex program inside it. Or install' : 'Install') + ' the Codex CLI: Node.js (the LTS version, from nodejs.org), then in ' + (onWindows() ? 'PowerShell ' : 'a terminal '), copyCode('npm install -g @openai/codex'),
          ', then sign in once: ', copyCode('codex login'), el('br'),
          el('span', { class: 'muted', text: 'Design Studio installs nothing itself. Then press Check again.' })));
      } else {
        body.append(el('p', { class: 'small muted', text: 'Found' + (st.from ? ' in ' + st.from : '') + ': ' + (st.version || 'Codex') + (st.note ? ' · ' + st.note : ''), title: st.path }));
        if (st.signIn) body.append(el('div', { class: 'st-act' },
          el('button', { class: 'primary', text: 'Sign in Codex…', onclick: async () => { try { await api('codex-signin', {}); toast('A window opened for Codex\'s sign-in. Finish it, then press Check again.'); } catch (e) { toast(e.message, true); } } }),
          el('span', { class: 'small muted' }, 'Once only. Or run it yourself: ', copyCode(st.signIn))));
      }
      const model = el('input', { type: 'text', value: (S.settings && S.settings.codex_model) || '', placeholder: 'Codex\'s default', spellcheck: false });
      body.append(el('div', { class: 'st-grid' },
        stRow('Model', model, 'Leave empty for Codex\'s own default.'),
        pathField('codex_path', 'codex' + ending, st.path, box, true)),
        el('div', { class: 'st-act' }, el('button', { text: 'Save', onclick: async () => { if (await saveSettings({ codex_model: model.value.trim() }, 'Saved')) { await loadEngine(true); rerenderEngine(box); } } })));
    } else {
      body.append(ownLlmForm(st, box));
    }
    return card;
  }
  function pathField(key, exe, found, box, bare) {
    const inp = el('input', { type: 'text', value: (S.settings && S.settings[key]) || '', placeholder: found ? 'Found by itself: ' + found : (onWindows() ? 'C:\\…\\' : '/…/') + exe, spellcheck: false });
    const row = stRow('Program path', inp, 'Only if Design Studio does not find ' + exe + ' by itself.');
    const save = el('button', { text: 'Save path', onclick: async () => { if (await saveSettings({ [key]: inp.value.trim() }, 'Saved')) { await loadEngine(true); rerenderEngine(box); } } });
    return bare ? el('div', {}, row, save) : el('details', { class: 'st-adv' }, el('summary', { text: 'Program path' }), row, save);
  }
  // My own LLM: where it runs (an OpenAI-compatible server such as llama.cpp's, Ollama, or a command), its key (typed
  // here, kept sealed on this PC and never shown again), Start, Test, and how it works (tools, pictures, steps).
  const LLM_PRESETS = [
    ['', 'Fill in for…'],
    ['llama', 'llama.cpp server (127.0.0.1:8080)', { kind: 'openai', url: 'http://127.0.0.1:8080/v1' }],
    ['ollama', 'Ollama (127.0.0.1:11434)', { kind: 'ollama', url: 'http://127.0.0.1:11434' }],
    ['lmstudio', 'LM Studio (127.0.0.1:1234)', { kind: 'openai', url: 'http://127.0.0.1:1234/v1' }],
  ];
  function ownLlmForm(st, box) {
    const f = Object.assign({ kind: 'openai', url: '', model: '', name: '', command: '', start: '', context: 32768, tools: true, images: true, max_steps: 40 }, (S.settings && S.settings.own_llm) || {});
    const wrap = el('div');
    wrap.append(el('p', { class: 'small', text: 'A model you run on this PC. Design Studio sends it nothing over the network: its address must be 127.0.0.1 or localhost. With tools on, it works as Claude Code does: it lists, reads and changes the project\'s files, pictures the page to check its work, runs the brand check and can ask you questions, up to the step limit per message.' }));
    if (st.note) wrap.append(el('p', { class: 'small ' + (st.available ? 'muted' : 'st-warn'), text: 'Now: ' + st.note }));
    const kind = el('select', {}, [['openai', 'OpenAI-compatible server (llama.cpp, LM Studio, vLLM…)'], ['ollama', 'Ollama'], ['command', 'A command on this PC']].map(([v, t]) => el('option', { value: v, text: t })));
    kind.value = f.kind;
    const url = el('input', { type: 'text', value: f.url, placeholder: 'http://127.0.0.1:8080/v1', spellcheck: false });
    const model = el('input', { type: 'text', value: f.model, placeholder: (st.models && st.models[0]) || 'the model\'s name', spellcheck: false });
    const name = el('input', { type: 'text', value: f.name, placeholder: 'How the studio names it, e.g. Qwen4-35B-A3B' });
    const command = el('input', { type: 'text', value: f.command, placeholder: 'The command that answers a prompt read from its input', spellcheck: false });
    const start = el('input', { type: 'text', value: f.start, placeholder: 'Optional: the command that starts your model', spellcheck: false });
    const context = el('input', { type: 'number', min: 2048, step: 1024, value: f.context });
    const steps = el('input', { type: 'number', min: 1, max: 200, value: f.max_steps });
    const tools = el('input', { type: 'checkbox', checked: f.tools !== false });
    const images = el('input', { type: 'checkbox', checked: f.images !== false });
    const preset = el('select', { 'aria-label': 'Fill in the address for a kind of server', onchange: () => {
      const p = LLM_PRESETS.find(x => x[0] === preset.value);
      if (p && p[2]) { kind.value = p[2].kind; url.value = p[2].url; show(); }
      preset.value = '';
    } }, LLM_PRESETS.map(([v, t]) => el('option', { value: v, text: t })));
    const urlRow = stRow('Address', url, 'Its base address on this PC, e.g. http://127.0.0.1:8080/v1');
    const cmdRow = stRow('Command', command, 'Gets the whole conversation as text on its input; what it prints is the answer. No tools.');
    const ctxRow = stRow('Context (tokens)', context, st.serverContext ? 'The server says ' + Number(st.serverContext).toLocaleString() + '; that is used.' : 'How much text the model takes at once.');
    const toolRow = el('label', { class: 'st-check' }, tools, ' Let it use tools (read, change and picture files itself, like Claude Code). Needs an OpenAI-compatible server with tool calling.');
    function show() {
      urlRow.hidden = kind.value === 'command'; cmdRow.hidden = kind.value !== 'command';
      toolRow.hidden = kind.value !== 'openai';
    }
    show(); kind.onchange = show;
    const key = el('input', { type: 'password', autocomplete: 'off', placeholder: st.hasKey ? 'A key is saved (hidden). Type a new one to replace it.' : 'Leave empty if it needs none', spellcheck: false });
    const kept = onWindows() ? '' : 'Kept on this computer in a file that only you may read, but not encrypted. Never shown again.';
    const keyRow = el('div', { class: 'st-keyrow' }, stRow('API key', key, st.hasKey ? kept || 'Kept sealed on this PC for your Windows account; never shown again.' : 'Only if your server asks for one. ' + (kept || 'Kept sealed on this PC; never shown again.')),
      el('button', { text: 'Save key', onclick: async () => {
        if (!key.value.trim()) { toast('Type the key first, or press Remove key.', true); return; }
        try { await api('engine/key', { key: key.value }); key.value = ''; toast('Key saved'); await loadEngine(true); rerenderEngine(box); } catch (e) { toast(e.message, true); }
      } }),
      st.hasKey ? el('button', { class: 'danger', text: 'Remove key', onclick: async () => { try { await api('engine/key', { key: '' }); toast('Key removed'); await loadEngine(true); rerenderEngine(box); } catch (e) { toast(e.message, true); } } }) : null);
    const out = el('p', { class: 'small st-test', hidden: true });
    const save = async () => {
      const own_llm = { kind: kind.value, url: url.value.trim(), model: model.value.trim(), name: name.value.trim(), command: command.value.trim(),
        start: start.value.trim(), context: Number(context.value) || 32768, max_steps: Number(steps.value) || 40, tools: tools.checked, images: images.checked };
      return saveSettings({ own_llm });
    };
    wrap.append(el('div', { class: 'st-grid' },
      stRow('Kind', kind), el('div', { class: 'st-field' }, el('span', { class: 'st-flabel', text: 'Quick fill' }), preset),
      urlRow, cmdRow, stRow('Model', model, 'Its name on the server. A server that holds one model (llama.cpp) answers to any.'),
      stRow('Name', name, 'Shown in the chat and on the files it makes.'),
      stRow('Start command', start, 'Optional. Adds a Start button for when it is not running.'), ctxRow,
      stRow('Steps per message', steps, 'Tool calls it may make for one message before it stops.')),
      toolRow, el('label', { class: 'st-check' }, images, ' Show it pictures (the page, and pictures you attach). Needs a model that takes images.'),
      keyRow,
      el('div', { class: 'st-act' },
        el('button', { class: 'primary', text: 'Save', onclick: async () => { if (await save()) { toast('Saved'); await loadEngine(true); rerenderEngine(box); } } }),
        el('button', { text: 'Test', title: 'Save, then ask it one short question and show the answer', onclick: async ev => {
          const b = ev.currentTarget; b.disabled = true;
          if (!(await save())) { b.disabled = false; return; }
          out.hidden = false; out.className = 'small st-test'; out.textContent = 'Asking it a short question…';
          try {
            const r = await api('engine/test', {});
            out.textContent = r.ok ? 'It answered in ' + r.seconds + ' s: "' + r.answer + '"' : 'It did not answer: ' + r.error;
            out.classList.add(r.ok ? 'ok' : 'err');
          } catch (e) { out.textContent = e.message; out.classList.add('err'); }
          b.disabled = false;
        } }),
        f.start && !st.available ? el('button', { text: 'Start it', title: f.start, onclick: async () => {
          try { await api('engine/start', {}); toast('Starting your LLM… it may take a little while to load. Press Check again in a moment.'); } catch (e) { toast(e.message, true); }
        } }) : null),
      out);
    return wrap;
  }
  function renderChecksSettings(box) {
    const s = S.settings || {};
    box.append(el('p', { class: 'st-lead pc-only', text: 'How the AI is shown its work. These apply to Claude Code, Codex and your own LLM.' }));
    const model = el('select', { id: 'modelSet', onchange: () => chooseModel(model.value) }, MODELS.map(([id, label]) => el('option', { value: id, text: label })));
    model.value = s.model || MODELS[0][0];
    const before = el('input', { type: 'checkbox', checked: s.show_claude_pictures !== false, onchange: () => saveSettings({ show_claude_pictures: before.checked }, 'Saved') });
    const after = el('input', { type: 'checkbox', checked: s.check_after_edit !== false, onchange: () => saveSettings({ check_after_edit: after.checked }, 'Saved') });
    const rounds = el('select', { onchange: () => saveSettings({ check_rounds: Number(rounds.value) }, 'Saved') }, [1, 2, 3, 4].map(n => el('option', { value: n, text: String(n) })));
    rounds.value = String(s.check_rounds || 3);
    box.append(el('div', { class: 'st-card' }, el('div', { class: 'st-cbody' },
      stRow('Claude model', model, 'For Claude Code and the Claude API; the same choice as the chat\'s menu.'),
      el('label', { class: 'st-check' }, before, ' Show the AI the open page before it works.'),
      el('label', { class: 'st-check' }, after, ' Show the AI the page after it changes it, measured and brand-checked, so it fixes what it broke.'),
      el('div', { class: 'pc-only' }, stRow('Pictures of the result per message, at most', rounds, 'Claude Code and Codex look again after each fix, up to this many times.')),
      el('p', { class: 'small muted phone-only', text: 'The other settings of this page are changed on the PC.' }))));
  }
  function renderAboutSettings(box) {
    const s = S.settings || {};
    box.append(el('div', { class: 'st-card' }, el('div', { class: 'st-cbody' },
      el('p', { class: 'small' }, 'Projects folder: ', el('code', { text: $('#projectsDir').textContent || '…' })),
      el('p', { class: 'small' }, 'Settings are kept in ', el('code', { text: 'studio-settings.json' }), ' in the Design Studio folder. A key for your own LLM is kept apart, ' + (onWindows() ? 'sealed' : 'but not encrypted') + ', in ', el('code', { text: 'studio-secrets.json' }), '.'),
      el('p', { class: 'small' }, 'Running on port ' + (s._port || '…') + (s._sandbox ? ': a test studio, whose settings are not saved.' : '.')))));
  }

  // ------------------------------------------------------------ project and files
  async function openProject(project) {
    $('#home').hidden = true; $('#workspace').hidden = false;
    if (S.project === project) return;
    if (!S.projects.some(p => p.id === project)) { try { S.projects = (await api('projects')).projects; } catch (e) { /* titles fall back to folder names */ } }
    keepDraft();
    S.project = project; S.path = null; S.sel = null; S.manifest = null;
    S.openFolders = new Set();
    const [t, c, meta] = await Promise.all([api('tree?' + qs({ project })), api('comments?' + qs({ project })),
      api('projectmeta?' + qs({ project })).catch(() => ({ sections: {} }))]);
    // the home page's Last opened: written after the project's file was read, not at the same moment (Windows refuses a read of a
    // file that is being replaced, and the studio would answer that read with an error)
    api('projects/meta', { project, viewed: true }).catch(() => {});
    S.files = t.files; S.filesOrigin = t.origin || ''; S.comments = []; gotComments(c.comments || []); S.meta = meta;
    S.attach = (DRAFTS[project] || {}).files || []; S.reqSeen = {};
    await loadReviews();
    renderTree(); renderSystem(); refreshRequests();
    if (S.rightTab === 'ask') renderAsk();
    loadEngine();
  }
  async function reloadTree() {
    const [t, meta] = await Promise.all([api('tree?' + qs({ project: S.project })), api('projectmeta?' + qs({ project: S.project })).catch(() => S.meta)]);
    S.files = t.files; S.filesOrigin = t.origin || ''; S.meta = meta; renderTree(); renderPages(); if (!S.path) renderOverview();
  }
  // A renamed page's comments, review status and chat messages are moved on the server: take them from there
  async function reloadPageNotes() {
    try { gotComments((await api('comments?' + qs({ project: S.project }))).comments || []); await loadReviews(); } catch (e) { /* the lists stay as they are */ }
    refreshRequests();
  }
  function renderCrumbs() {
    const c = $('#crumbs'); c.innerHTML = '';
    const proj = S.projects.find(p => p.id === S.project);
    c.append(el('a', { href: '#/p/' + encodeURIComponent(S.project), text: proj ? proj.title : S.project, title: proj ? proj.title : S.project }));   // (the whole name, when the bar is too narrow for it)
    if (S.path) {
      const cut = S.path.lastIndexOf('/');
      c.append(el('span', { class: 'sep', text: '/' }), el('span', { class: 'file', title: S.path },
        cut > 0 ? el('span', { class: 'dir', text: S.path.slice(0, cut + 1) }) : null, S.path.slice(cut + 1)));
    }
    document.title = (S.path ? S.path.split('/').pop() + ' · ' : '') + 'Design Studio';
  }
  function buildTree(files) {
    const root = { dirs: {}, files: [] };
    for (const f of files) {
      const parts = f.path.split('/');
      let n = root;
      for (let i = 0; i < parts.length - 1; i++) n = n.dirs[parts[i]] = n.dirs[parts[i]] || { dirs: {}, files: [], path: parts.slice(0, i + 1).join('/') };
      n.files.push(f);
    }
    return root;
  }
  function renderTree() {
    const filter = $('#fileFilter').value.trim().toLowerCase();
    const files = filter ? S.files.filter(f => f.path.toLowerCase().includes(filter)) : S.files;
    if (S.path) { const parts = S.path.split('/'); for (let i = 1; i < parts.length; i++) S.openFolders.add(parts.slice(0, i).join('/')); }
    const box = $('#fileTree');
    const was = document.activeElement && box.contains(document.activeElement) ? (document.activeElement.closest('[data-path]') || {}).dataset : null;   // the keyboard stays on the same row
    box.innerHTML = '';
    box.append(renderDir(buildTree(files), !!filter));
    if (was && was.path) { const again = [...box.querySelectorAll('.node')].find(n => n.dataset.path === was.path); if (again) again.focus(); }
  }
  function renderDir(node, expandAll) {
    const ul = el('ul', { class: 'tree' });
    for (const name of Object.keys(node.dirs).sort((a, b) => a.localeCompare(b))) {
      const d = node.dirs[name];
      const open = expandAll || S.openFolders.has(d.path);
      const li = el('li');
      const fnode = asButton(el('div', { class: 'node', title: 'Drop files here to upload them into ' + d.path, 'data-path': d.path + '/', onclick: () => { open ? S.openFolders.delete(d.path) : S.openFolders.add(d.path); renderTree(); } },
        el('span', { class: 'ico' }, ico(open ? 'folderopen' : 'folder', 14)), el('span', { class: 'name', text: name })), open);
      fnode.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); e.stopPropagation(); fnode.classList.add('drop'); } });
      fnode.addEventListener('dragleave', () => fnode.classList.remove('drop'));
      fnode.addEventListener('drop', e => { e.preventDefault(); e.stopPropagation(); fnode.classList.remove('drop'); uploadInto(e.dataTransfer.files, d.path); });
      li.append(fnode);
      if (open) li.append(renderDir(d, expandAll));
      ul.append(li);
    }
    const pages = node.files.filter(f => isHtml(f.path)), rest = node.files.filter(f => !isHtml(f.path));
    for (const f of [...pages, ...rest]) {
      const name = f.path.split('/').pop();
      const more = el('button', { class: 'more', title: 'More', 'aria-label': 'More', onclick: e => { e.stopPropagation(); fileMenu(f.path, more); } }, ico('more', 15));
      const node = asLink(el('div', {
        class: 'node' + (isHtml(f.path) ? ' page' : '') + (f.path === S.path ? ' cur' : ''), 'data-path': f.path,
        title: f.path, onclick: () => { hideHoverThumb(); go(S.project, f.path); }
      }, el('span', { class: 'ico' }, ico(isHtml(f.path) ? 'page' : (isText(f.path) ? 'code' : 'file'), 14)), el('span', { class: 'name', text: name }),
        f.author ? el('span', { class: 'who who-' + (f.author.engine || ''), text: f.author.short, title: f.author.label }) : null, more), f.path === S.path);
      if (!isHtml(f.path)) node.title = f.path + '\n' + (f.author ? f.author.label : (S.filesOrigin || ''));
      if (isHtml(f.path)) {
        node.addEventListener('mouseenter', () => showHoverThumb(f.path, node));
        node.addEventListener('mouseleave', hideHoverThumb);
        node.addEventListener('focus', () => showHoverThumb(f.path, node));   // the picture of the page shows for the keyboard too
        node.addEventListener('blur', hideHoverThumb);
      }
      ul.append(el('li', {}, node));
    }
    return ul;
  }
  $('#fileFilter').addEventListener('input', renderTree);
  function fileMenu(path, anchor) {
    $$('.menu.floating').forEach(m => m.remove());
    const m = el('div', { class: 'menu floating', style: { position: 'fixed' } },
      // In the design system only templates are grouped by section; its specimen cards and other pages are not.
      isHtml(path) && (!S.projects.some(p => p.id === S.project && p.isDesignSystem) || (S.manifest && (S.manifest.templates || []).some(t => t.path === path)))
        ? el('button', { text: 'Move to section…', title: 'Sections group the pages on the project page', onclick: async () => {
        m.remove();
        const sections = (S.meta && S.meta.sections) || {};
        const existing = [...new Set(Object.values(sections))].sort();
        const v = await askText('Section', sections[path] || '', 'Move', existing,
          'Pages in the same section sit together on the project page. Leave it empty for none.' + (existing.length ? ' Sections now: ' + existing.join(', ') + '.' : ''));
        if (v === null) return;
        try { const r2 = await api('pages/section', { project: S.project, path, section: v }); S.meta = Object.assign(S.meta || {}, { sections: r2.sections }); renderPages(); if (!S.path) renderOverview(); } catch (e) { toast(e.message, true); }
      } }) : null,
      el('button', { text: 'Duplicate', onclick: async () => { m.remove(); try { const x = await api('duplicate', { project: S.project, path }); await reloadTree(); if (S.path === path) go(S.project, x.path); toast('Duplicated as ' + x.path); } catch (e) { toast(e.message, true); } } }),
      el('button', { text: 'Rename…', onclick: async () => {
        m.remove(); let v = await askText('Rename', path, 'Rename'); if (!v || v === path) return;
        const end = (path.match(/(\.dc)?\.html?$/i) || [''])[0];
        if (end && !isText(v) && !SHOWN_RE.test(v)) v += end;   // typed without its ending: without one it is no page any more, and gone from the list
        if (S.path === path && !(await leaveAll())) return;   // while the page still has its name
        try { const x = await api('rename', { project: S.project, path, newPath: v }); await reloadPageNotes(); await reloadTree(); if (S.path === path) go(S.project, x.path); } catch (e) { toast(e.message, true); }
      } }),
      el('button', { class: 'danger', text: 'Delete', onclick: async () => {
        m.remove(); if (!(await askConfirm('Delete', 'Move ' + path + ' to the project\'s trash (.studio/trash)?', 'Delete'))) return;
        if (S.path === path) { S.ed = null; S.kept = null; S.editing = null; S.codeDirty = false; KB.editingNotes = false; }   // what was not saved on it goes with it
        try { await api('delete', { project: S.project, path }); await reloadTree(); if (S.path === path) go(S.project); toast('Moved to trash'); } catch (e) { toast(e.message, true); }
      } }));
    document.body.append(m);
    placeMenu(m, anchor);
    setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }), 0);
  }

  // left tabs
  $$('#leftTabs button').forEach(b => b.onclick = () => {
    S.leftTab = b.dataset.tab;
    $$('#leftTabs button').forEach(x => x.classList.toggle('on', x === b));
    ['pages', 'system', 'files'].forEach(t => { $('#pane-' + t).hidden = S.leftTab !== t; });
    if (S.leftTab === 'system') renderSystem();
    if (S.leftTab === 'pages') renderPages();
  });
  async function renderSystem() {
    const box = $('#systemList');
    if (!S.manifest) {
      box.textContent = 'Loading…';
      try { S.manifest = await api('manifest?' + qs({ project: S.project })); } catch (e) { box.textContent = e.message; return; }
    }
    const m = S.manifest; box.innerHTML = '';
    if (!m.cards.length && !m.templates.length) { box.append(el('p', { class: 'muted', text: 'This project has no design-system manifest.' })); return; }
    if (m.templates.length) {
      box.append(el('h3', { text: 'Templates (' + m.templates.length + ')' }));
      for (const t of m.templates) {
        box.append(asLink(el('div', { class: 'sys-item', onclick: () => go(S.project, t.path) },
          el('div', { class: 'thumb', style: { backgroundImage: thumbCss(t.path) } }),
          el('div', { class: 'row' }, el('strong', { text: t.name }), reviewChip(t.path), el('div', { class: 'spacer' }),
            el('button', { class: 'link', text: 'New copy', title: 'Duplicate as a new page', onclick: async e => {
              e.stopPropagation();
              try { const x = await api('duplicate', { project: S.project, path: t.path }); await reloadTree(); go(S.project, x.path); toast('New page: ' + x.path); } catch (er) { toast(er.message, true); }
            } })),
          t.description ? el('div', { class: 'd', text: t.description }) : null)));
      }
    }
    // Reusable parts the system offers to templates
    const base = (m.manifest || '').replace(/_ds_manifest\.json$/, '');
    if (S.files.some(f => f.path === base + 'watercolor.css')) {
      const snippet = '<!-- in <helmet> -->\n<link rel="stylesheet" href="../../watercolor.css">\n<!-- first child of the page -->\n<div class="wash" data-swatch="{{ swatch }}" data-height="{{ washHeight }}" data-fade="{{ washFade }}" data-show="{{ showWatercolor }}" aria-hidden="true"></div>';
      box.append(el('h3', { text: 'Components' }),
        asLink(el('div', { class: 'sys-item', onclick: () => go(S.project, base + 'watercolor.css') },
          el('div', { class: 'row' }, el('strong', { text: 'Watercolor wash' }), el('div', { class: 'spacer' }),
            el('button', { class: 'link', text: 'Copy code', title: 'Copy the two lines that add it to a template', onclick: e => { e.stopPropagation(); navigator.clipboard.writeText(snippet); toast('Copied. Paste into a template in the Code tab, or ask Claude in the chat to add a watercolor wash.'); } })),
          el('div', { class: 'd', text: 'Partial or full-bleed watercolor with an eased fade to paper. Swatch, size, fade and on/off can be Tweaks.' }))));
    }
    const groups = {};
    for (const c of m.cards) (groups[c.group || 'Cards'] = groups[c.group || 'Cards'] || []).push(c);
    for (const g of Object.keys(groups)) {
      box.append(el('h3', { text: g }));
      for (const c of groups[g]) box.append(asLink(el('div', { class: 'sys-item', onclick: () => go(S.project, c.path) },
        el('div', { class: 'row' }, el('span', { text: c.name || c.path }), el('div', { class: 'spacer' }), reviewChip(c.path)), c.subtitle ? el('div', { class: 'd', text: c.subtitle }) : null)));
    }
  }

  // ------------------------------------------------------------ thumbnails (made from the built page)
  S.thumbBust = Date.now();
  const thumbUrl = path => '/api/thumb?' + qs({ project: S.project, path, v: S.thumbBust });
  const PAGE_GLYPH = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="52" viewBox="0 0 40 52">'
    + '<rect x="1" y="1" width="38" height="50" rx="3" fill="#ffffff" stroke="#00000022"/><rect x="7" y="9" width="3" height="9" fill="#B8115B"/>'
    + '<rect x="13" y="10" width="19" height="3" rx="1.5" fill="#00000030"/><rect x="13" y="15" width="13" height="2" rx="1" fill="#00000020"/>'
    + '<rect x="7" y="25" width="26" height="2" rx="1" fill="#0000001a"/><rect x="7" y="30" width="26" height="2" rx="1" fill="#0000001a"/>'
    + '<rect x="7" y="35" width="18" height="2" rx="1" fill="#0000001a"/></svg>');
  const folderThumb = path => pageUrl(S.project, (path.includes('/') ? path.slice(0, path.lastIndexOf('/') + 1) : '') + '.thumbnail');
  // The studio's own thumbnail on top; the folder's Claude Design thumbnail shows if there is none yet.
  // the page's picture, Claude Design's .thumbnail, and last a drawn sheet (seen only while neither exists yet)
  const thumbCss = path => 'url("' + thumbUrl(path) + '"), url("' + folderThumb(path) + '"), url("' + PAGE_GLYPH + '")';
  let hoverBox = null;
  function showHoverThumb(path, node) {
    hideHoverThumb();
    const r = node.getBoundingClientRect();
    const img = el('img', { src: thumbUrl(path) });
    img.onerror = () => { if (!img.dataset.f) { img.dataset.f = 1; img.src = folderThumb(path); } else hideHoverThumb(); };
    hoverBox = el('div', { class: 'hover-thumb', style: { left: (r.right + 8) + 'px', top: Math.min(window.innerHeight - 230, r.top) + 'px' } }, img);
    document.body.append(hoverBox);
  }
  function hideHoverThumb() { if (hoverBox) { hoverBox.remove(); hoverBox = null; } }
  $('#thumbsBtn').onclick = async () => {
    if (!S.project) return;
    try {
      const st = await api('thumbs/all', { project: S.project });
      $('#thumbsMsg').textContent = 'Making thumbnails: 0 of ' + st.total + '…';
      const poll = setInterval(async () => {
        const s = await api('thumbs/status?' + qs({ project: S.project }));
        $('#thumbsMsg').textContent = s.running ? 'Making thumbnails: ' + s.done + ' of ' + s.total + '…'
          : 'Thumbnails made for ' + s.done + ' page' + (s.done === 1 ? '' : 's') + (s.failed ? ' (' + s.failed + ' failed)' : '') + '.';
        if (!s.running) { clearInterval(poll); S.thumbBust = Date.now(); if (S.leftTab === 'system') renderSystem(); setTimeout(() => { $('#thumbsMsg').textContent = ''; }, 6000); }
      }, 1500);
    } catch (e) { toast(e.message, true); }
  };

  // ------------------------------------------------------------ uploads in the Files tab
  async function uploadInto(files, dir) {
    if (!files || !files.length || !S.project) return;
    toast('Uploading ' + files.length + ' file' + (files.length === 1 ? '' : 's') + ' into ' + dir + '…');
    const paths = await uploadFiles(files, dir);
    if (!paths.length) return;
    S.openFolders.add(dir); renderTree();
    toast('Uploaded: ' + paths.join(', '));
  }
  $('#uploadBtn').onclick = () => $('#uploadInput').click();
  $('#uploadInput').onchange = async () => { const f = $('#uploadInput').files; await uploadInto(f, 'uploads'); $('#uploadInput').value = ''; };
  const treeBox = $('#fileTree');
  treeBox.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); treeBox.classList.add('drop'); } });
  treeBox.addEventListener('dragleave', e => { if (e.target === treeBox) treeBox.classList.remove('drop'); });
  treeBox.addEventListener('drop', e => { e.preventDefault(); treeBox.classList.remove('drop'); uploadInto(e.dataTransfer.files, 'uploads'); });

  // ------------------------------------------------------------ designs: grouping, overview, Designs tab, picker
  const SNAPSHOT_RE = /-print-[0-9a-z]{6,7}\.dc\.html$/i;
  const prettyName = path => {
    const t = (S.manifest && S.manifest.templates || []).find(x => x.path === path);
    if (t && t.name) return t.name;
    const stem = path.split('/').pop().replace(/\.dc\.html$|\.html?$/i, '');
    // A design kept in a folder of its own (as in an organized library) is named by its folder: "Room Types Guide",
    // not "RoomTypes". Not for shared folders such as preview/ or for a folder holding several designs.
    const cut = path.lastIndexOf('/');
    if (cut > 0 && !S.projects.some(p => p.id === S.project && p.isDesignSystem)) {
      const dir = path.slice(0, cut), folder = dir.slice(dir.lastIndexOf('/') + 1);
      if (!/^(preview|ui_kits|revamp|templates|export|assets|uploads|pages)$/i.test(folder)) {
        const designs = (S.files || []).filter(f => isHtml(f.path) && f.path.slice(0, f.path.lastIndexOf('/')) === dir && !/-print(-[0-9a-z]{6,7})?(\.dc\.html|\.html?)$/i.test(f.path));
        const stems = new Set(designs.map(f => f.path.split('/').pop().replace(/\.dc\.html$|\.html?$/i, '')));
        if (stems.size === 1) return folder;
      }
    }
    return stem;
  };
  const PRINT_RE = /-print(\.dc\.html|\.html?)$/i;
  function designGroups() {
    let pages = S.files.filter(f => isHtml(f.path) && !SNAPSHOT_RE.test(f.path) && !/(^|\/)(export|debug|scratch|pdf_text)\//.test(f.path) && !f.path.startsWith('_ds/') && !f.path.startsWith('skills/'));   // skills/: a skill's text, not designs
    // A page's print copy ("X-print.dc.html", made by Claude Design's print button) rides on its page's card.
    const byPath = new Map(pages.map(f => [f.path, Object.assign({}, f)]));
    for (const f of byPath.values()) {
      if (!PRINT_RE.test(f.path)) continue;
      const parent = byPath.get(f.path.replace(PRINT_RE, '$1'));
      if (parent) { parent.print = f.path; f.isPrintCopy = true; }
    }
    pages = [...byPath.values()].filter(f => !f.isPrintCopy);
    const counts = {};
    pages.forEach(f => { const n = prettyName(f.path); counts[n] = (counts[n] || 0) + 1; });
    pages.forEach(f => { f.dupName = counts[prettyName(f.path)] > 1; });
    const isDs = S.projects.some(p => p.id === S.project && p.isDesignSystem);
    const byTime = list => list.sort((a, b) => (b.mtime || 0) - (a.mtime || 0));
    const byName = list => list.sort((a, b) => prettyName(a.path).localeCompare(prettyName(b.path)));
    // Sections the owner set (project page ⋯ → Move to section), each a group of its own, in name order.
    const sections = (S.meta && S.meta.sections) || {};
    const bySection = (list, prefix, rest, sort) => {
      const named = new Map();
      for (const f of list) { const s = sections[f.path] == null ? '' : String(sections[f.path]); if (s) { if (!named.has(s)) named.set(s, []); named.get(s).push(f); } }
      const out = [...named.keys()].sort((a, b) => a.localeCompare(b)).map(s => ({ title: prefix ? prefix + ' · ' + s : s, section: s, items: sort(named.get(s)),
        collapsed: /specimen cards/i.test(s) }));   // reference cards fold away, as in the design system itself
      const left = list.filter(f => !sections[f.path]);
      if (left.length) out.push({ title: named.size ? rest[1] : rest[0], items: sort(left) });
      return out;
    };
    if (!isDs) return bySection(pages, '', ['Pages', 'Other pages'], byTime);
    const tpl = new Set((S.manifest && S.manifest.templates || []).map(t => t.path));
    const templates = pages.filter(f => tpl.has(f.path));
    const cards = pages.filter(f => /^(preview|ui_kits|revamp|starters)\//.test(f.path));   // starters: a kind's starting file, with {base} left in
    const used = new Set([...templates, ...cards].map(f => f.path));
    const other = pages.filter(f => !used.has(f.path));
    return [
      ...bySection(templates, 'Templates', ['Templates', 'Other templates'], byName),
      { title: 'Other pages', items: byTime(other) },
      { title: 'Specimen cards and kits', items: cards, collapsed: true },
    ].filter(g => g.items.length);
  }
  // Under a card's name: its folder (or file name when two designs share a name), when it changed, its print copy.
  function designMeta(f, compact) {
    const bits = [];
    // Two designs with one name: say where each is (its folder), or its file name when they share a folder.
    if (f.dupName) bits.push(f.path.includes('/') && !compact ? f.path.slice(0, f.path.lastIndexOf('/')) + ' · ' + f.path.split('/').pop() : f.path.split('/').pop());
    else if (!compact && f.path.includes('/')) bits.push(f.path.slice(0, f.path.lastIndexOf('/')));
    if (f.mtime) bits.push(ago(f.mtime));
    const out = [bits.join(' · ')];
    if (f.print) out.push(' · ', el('a', { href: '#/p/' + encodeURIComponent(S.project) + '/' + encPath(f.print), class: 'print-link',
      title: 'The print copy of this page (' + f.print + ')', text: 'print copy', onclick: e => e.stopPropagation() }));
    return out;
  }
  async function ensureManifest() {
    if (!S.manifest) { try { S.manifest = await api('manifest?' + qs({ project: S.project })); } catch (e) { S.manifest = { cards: [], templates: [] }; } }
  }
  // Project overview: every page as a proof on the table, with crop marks round its picture
  async function renderOverview() {
    const box = $('#overview');
    box.hidden = false; box.innerHTML = '';
    await ensureManifest();
    const proj = S.projects.find(p => p.id === S.project);
    box.append(el('div', { class: 'ov-head' },
      el('h1', { text: proj ? proj.title : S.project }),
      el('div', { class: 'spacer' }),
      el('button', { class: 'primary', onclick: () => openPicker(S.project) }, ico('plus', 14), 'New page')));
    const groups = designGroups();
    if (!groups.length) box.append(el('p', { class: 'muted', text: 'No pages yet. Start one with “New page”.' }));
    groups.forEach((g, gi) => {
      const grid = el('div', { class: 'ov-grid' });
      if (gi === 0) grid.append(el('button', { class: 'ov-card ov-new', onclick: () => openPicker(S.project) },
        el('div', { class: 'ov-thumb ov-plus' }, ico('plus', 28, { sw: 1.4 })), el('div', { class: 'ov-name', text: 'New page' }),
        el('div', { class: 'ov-meta', text: 'From a template, a blank page, or a description' })));
      for (const f of g.items) {
        const more = el('span', { class: 'cmore', role: 'button', title: 'Section, rename, duplicate, delete', 'aria-label': 'More', onclick: e => { e.stopPropagation(); fileMenu(f.path, more); } }, ico('more', 16));
        grid.append(el('button', { class: 'ov-card', title: f.path, onclick: () => go(S.project, f.path), oncontextmenu: e => { e.preventDefault(); fileMenu(f.path, e.currentTarget); } }, more,
          el('div', { class: 'ov-thumb', style: { backgroundImage: thumbCss(f.path) } }),
          el('div', { class: 'ov-name' }, el('span', { text: prettyName(f.path) }), reviewChip(f.path)),
          el('div', { class: 'ov-meta' }, designMeta(f, false))));
      }
      const sec = el('section', { class: 'ov-sec' }, el('h3', { text: g.title + ' · ' + g.items.length }), grid);
      if (g.collapsed) {
        grid.hidden = true;
        sec.querySelector('h3').append(' ', el('button', { class: 'link', text: 'show', onclick: e => { grid.hidden = !grid.hidden; e.target.textContent = grid.hidden ? 'show' : 'hide'; } }));
      }
      box.append(sec);
    });
  }
  // Designs tab: the same list, compact, for switching while a page is open
  async function renderPages() {
    const box = $('#pageList'); if (!box) return;
    await ensureManifest();
    const q = ($('#pageFilter').value || '').toLowerCase();
    const was = document.activeElement && box.contains(document.activeElement) ? (document.activeElement.closest('[data-path]') || {}).dataset : null;   // the keyboard stays on the same row
    box.innerHTML = '';
    box.append(el('button', { class: 'pl-new', onclick: () => openPicker(S.project) }, ico('plus', 14), 'New page'));
    const groups = designGroups(), order = groups.flatMap(g => g.items.map(f => f.path));   // the numbers follow the list as it stands
    for (const g of groups) {
      const items = g.items.filter(f => !q || prettyName(f.path).toLowerCase().includes(q) || f.path.toLowerCase().includes(q));
      if (!items.length) continue;
      const list = el('div');
      for (const f of items) {
        list.append(asLink(el('div', { class: 'pl-item' + (f.path === S.path ? ' cur' : ''), title: f.path, 'data-path': f.path, onclick: () => go(S.project, f.path) },
          el('span', { class: 'pl-no', text: String(order.indexOf(f.path) + 1).padStart(2, '0') }),
          el('div', { class: 'pl-thumb', style: { backgroundImage: thumbCss(f.path) } }),
          el('div', { class: 'pl-text' }, el('div', { class: 'pl-name', text: prettyName(f.path) }),
            el('div', { class: 'pl-meta' }, reviewChip(f.path), ' ', designMeta(f, true))),
          isHtml(f.path) ? el('button', { class: 'pl-open', title: 'Open ' + prettyName(f.path) + ' full size in its own window', 'aria-label': 'Open in its own window',
            onclick: e => { e.stopPropagation(); openPageWindow(S.project, f.path); } }, ico('external', 14)) : null), f.path === S.path));
      }
      const head = el('h3', { text: g.title + ' · ' + items.length });
      if (g.collapsed && !q) { list.hidden = true; head.append(' ', el('button', { class: 'link', text: 'show', onclick: e => { list.hidden = !list.hidden; e.target.textContent = list.hidden ? 'show' : 'hide'; } })); }
      box.append(head, list);
    }
    if (was && was.path) { const again = [...box.querySelectorAll('.pl-item')].find(n => n.dataset.path === was.path); if (again) again.focus(); }
  }
  $('#pageFilter').addEventListener('input', renderPages);

  // The New page picker: a dialog with the design system's templates, a blank page, or a description for Claude
  async function openPicker(project) {
    if (!S.projects.length) { try { S.projects = (await api('projects')).projects; } catch (e) { /* ignore */ } }
    // Archived projects are not offered (unless the open project is one); the default is the newest project in use.
    const targets = S.projects.filter(p => !p.archived || p.id === project)
      .sort((a, b) => (b.isDesignSystem ? 1 : 0) - (a.isDesignSystem ? 1 : 0) || a.title.localeCompare(b.title));
    if (!targets.length) { toast('Import a Claude Design export first.', true); return; }
    const newest = [...targets].filter(p => !p.isDesignSystem).sort((a, b) => (b.modified || 0) - (a.modified || 0))[0];
    let target = project || (newest || targets[0]).id;
    const body = el('div', { class: 'picker' });
    const where = el('select', { onchange: () => { target = where.value; load(); } },
      targets.map(p => el('option', { value: p.id, text: p.title + (p.isDesignSystem ? ' (design system)' : p.group ? ' · ' + p.group : '') })));
    where.value = target;
    const search = el('input', { type: 'search', placeholder: 'Find a template' });
    const grid = el('div', { class: 'pk-grid' });
    const hint = el('p', { class: 'small muted' });
    body.append(el('div', { class: 'row pk-top' }, el('span', { class: 'small', text: 'Save in' }), where, el('div', { class: 'spacer' }), search), hint, grid);
    modalOpen('New page', body);
    $('#modal .modal-box').classList.add('wide');
    let data = { templates: [] };
    const card = (thumbStyle, name, desc, chip, onclick, extra) => el('button', { class: 'ov-card pk-card' + (extra || ''), onclick },
      el('div', { class: 'ov-thumb', style: thumbStyle }), el('div', { class: 'ov-name' }, el('span', { text: name }), chip || null),
      el('div', { class: 'ov-meta pk-desc', text: desc }));
    function draw() {
      const q = search.value.toLowerCase();
      grid.innerHTML = '';
      grid.append(
        card({}, 'Blank page', 'A Letter page with the basics: a headline, some text, a place for the logo and the © line.', null, () => askName(null, 'Untitled page'), ' pk-blank'),
        card({}, 'Ask Claude to make it', 'Say what you need ("a flyer for the spring craft fair") and Claude builds it as a new page.', null, () => describe(), ' pk-claude'));
      const list = data.templates.filter(t => !q || (t.name + ' ' + t.description + ' ' + (t.section || '')).toLowerCase().includes(q));
      // The design system's sections ("Front desk", "Dining"…) head the templates, in name order; the rest last.
      const order = [...new Set(list.map(t => t.section || ''))].sort((a, b) => (a ? 0 : 1) - (b ? 0 : 1) || a.localeCompare(b));
      const headed = order.length > 1 || order[0];
      for (const sec of order) {
        if (headed) grid.append(el('h4', { class: 'pk-sec', text: sec || 'Other templates' }));
        for (const t of list.filter(x => (x.section || '') === sec).sort((a, b) => a.name.localeCompare(b.name))) {
          const thumb = { backgroundImage: tplThumb(data.designSystem, t) };
          grid.append(card(thumb, t.name, t.description, t.review ? el('span', { class: 'rv ' + t.review, text: REVIEW_NAMES[t.review] }) : null, () => askName(t, t.name + ' copy')));
        }
      }
    }
    let loadTok = 0;
    async function load() {
      const tok = ++loadTok, want = target;   // switching "Save in" quickly: only the last choice's list shows
      grid.innerHTML = '<p class="muted">Loading templates…</p>';
      let got;
      try { got = await api('templates?' + qs({ project: want })); } catch (e) { got = { templates: [] }; }
      if (tok !== loadTok) return;
      data = got;
      const isDs = (S.projects.find(p => p.id === target) || {}).isDesignSystem;
      hint.textContent = data.designSystem
        ? data.templates.length + ' templates from ' + ((S.projects.find(p => p.id === data.designSystem) || {}).title || data.designSystem) + '. ' + (isDs ? 'A new template gets its own folder in templates/.' : 'The new page goes in this project and uses its copy of the design system.')
        : 'This project is not linked to a design system; only a blank page is possible.';
      draw();
    }
    search.addEventListener('input', draw);
    function describe() {
      modalClose();
      const open = () => {
        S.ctx.page = false; openChat('Make a new page: ', { page: false });
        const ta = $('#askText'); ta.setSelectionRange(ta.value.length, ta.value.length);
        toast('Describe the page; Claude makes it as a new page in this project.');
      };
      if (S.project !== target) { go(target); setTimeout(open, 1200); } else open();
    }
    function askName(t, suggestion) {
      const input = el('input', { type: 'text', value: suggestion });
      const ok = el('button', { class: 'primary', text: 'Create', onclick: async () => {
        try {
          const r = await api('designs/new', { project: target, name: input.value, fromProject: t ? data.designSystem : null, fromPath: t ? t.path : null });
          modalClose();
          S.manifest = null;
          if (S.project === target) { await reloadTree(); }
          go(target, r.path);
          toast('New page made: ' + r.path.split('/').pop());
        } catch (e) { toast(e.message, true); }
      } });
      input.addEventListener('keydown', e => { if (e.key === 'Enter') ok.click(); });
      body.innerHTML = '';
      body.append(el('p', { text: t ? 'New page from the template “' + t.name + '”.' : 'New blank page.' }),
        el('div', { class: 'field' }, el('label', { text: 'Name' }), input),
        el('div', { class: 'row end' }, el('button', { text: 'Back', onclick: () => { body.innerHTML = ''; openPicker(target); } }), ok));
      setTimeout(() => { input.focus(); input.select(); }, 0);
    }
    load();
  }
  $('#newDesignBtn').onclick = () => openPicker(S.project);
  $('#homeNewDesignBtn').onclick = () => openPicker(null);

  // ------------------------------------------------------------ opening a file
  // No page open: the project's own screen, or (missing) a word that the file asked for is not there
  function showNoFile(missing) {
    if (S.markup) endMarkup();
    S.path = null; renderCrumbs(); renderTree(); renderPages();
    $('#frameWrap').hidden = true; $('#empty').hidden = true; $('#fileActions').hidden = true;
    $('#canvasBar').hidden = true; $('#tools').classList.add('idle');   // the tools work on a page: while none is open they are quiet (a tool chosen now is still the tool of the next page)
    const marks = $('#sheetMarks'); if (marks) marks.hidden = true;
    const sizer = $('#sizer'); if (sizer) { sizer.style.width = '1px'; sizer.style.height = '1px'; }   // no page: nothing to scroll to
    if (missing) {
      $('#overview').hidden = true;
      $('#empty').hidden = false;
      $('#empty').replaceChildren(el('div', { class: 'empty-note' }, el('strong', { text: 'This file is not here.' }),
        el('p', { class: 'muted', text: missing.path + ' could not be read: ' + missing.message + '.' }),
        el('button', { text: 'Back to the pages', onclick: () => go(S.project) })));
    } else renderOverview();
    $('#pageSize').textContent = '';
    renderRight();
  }
  function noView(path) {   // what stands where the page would be
    if (S.markup) endMarkup();
    S.ed = null; KB.kind = null; KB.deck = null; KB.anim = null; KB.editingNotes = false;
    $('#kindBar').hidden = true; $('#frameWrap').hidden = true; $('#canvasBar').hidden = true; $('#tools').classList.add('idle');
    const marks = $('#sheetMarks'); if (marks) marks.hidden = true;
    const sizer = $('#sizer'); if (sizer) { sizer.style.width = '1px'; sizer.style.height = '1px'; }
    const name = path.split('/').pop();
    $('#empty').hidden = false;
    $('#empty').replaceChildren(el('div', { class: 'empty-note' }, el('strong', { text: 'This file opens in its own program.' }),
      el('p', { class: 'muted', text: name + ' is not a page or a picture, so it cannot be shown here. Save it, then open it from your Downloads folder.' }),
      el('button', { text: 'Save the file', onclick: () => el('a', { href: pageUrl(S.project, path), download: name }).click() })));
  }
  async function openFile(path) {
    if (S.editing) await commitTextEdit();
    if (path !== S.path) { S.ed = null; if (S.kept) keptGone(); }   // (asked about before: see leaveAll)
    const tok = S.openTok = (S.openTok || 0) + 1;   // a later open wins over a slower earlier one
    S.path = path; S.sel = null; S.pendingSel = null; S.rootName = null; S.propsMeta = null; S.preview = null; S.overrides = {};
    S.editmodeAvailable = false; S.editmodeOpen = false; S.maxHeight = 0; S.source = null; S.codeDirty = false;
    S.mtime = null;   // the previous page's save time must not be compared with this page's
    S.since = Date.now();
    clearCommentDraft();
    renderCrumbs(); renderTree(); renderPages();
    $('#overview').hidden = true; $('#canvasBar').hidden = false; $('#tools').classList.remove('idle');
    $('#fileActions').hidden = !isHtml(path);
    $('#reviewSel').value = (S.reviews[path] || {}).status || '';
    try {
      if (isText(path)) {
        const r = await api('file?' + qs({ project: S.project, path }));
        if (tok !== S.openTok) return;
        S.source = r.content; S.mtime = r.mtime; S.codeBase = r.mtime;
      } else {
        const m = (await api('mtime?' + qs({ project: S.project, path }))).mtime;
        if (tok !== S.openTok) return;
        S.mtime = m;
      }
    } catch (e) {
      if (tok === S.openTok) { toast(e.message, true); showNoFile({ path, message: e.message }); }   // a file that is not there: said where the page would be, not the page that was open before
      return;
    }
    if (!isText(path) && !SHOWN_RE.test(path)) { noView(path); renderRight(); return; }
    $('#empty').hidden = true; $('#frameWrap').hidden = false;
    loadFrame();
    if (!isHtml(path) && isText(path)) setRightTab('code');
    renderRight();
  }
  // Another page in the frame. (Not by the frame's own address: each would be a step for the browser's Back button, which then went back
  // and forth between the last two pages.)
  const show = url => frame.contentWindow.location.replace(url);
  // the project and the page that are in the frame now
  function inFrame() {
    try {
      const at = frame.contentWindow.location, m = at.origin === location.origin && at.pathname.match(/^\/p\/([^/]+)\/(.+)$/);
      return m ? { project: decodeURIComponent(m[1]), path: m[2].split('/').map(decodeURIComponent).join('/') } : null;
    } catch (e) { return null; /* another site */ }
  }
  function loadFrame() {
    S.attachedDoc = null;
    keepEd();
    const url = pageUrl(S.project, S.path) + (isHtml(S.path) ? '?studio=1' + (S.deckList ? '&layout=list' : '') + '&t=' + Date.now() : '?t=' + Date.now());
    KB.deck = null; KB.anim = null;
    if (!notesDirty()) { KB.editingNotes = false; $('#kindBar').hidden = true; }   // (words that are not saved outlive a page that is read again, and somebody may be typing them)
    S.pageErrors = []; $('#pageErrors').hidden = true;
    if (S.previewing) { S.previewing = null; const vb = $('#versionBar'); if (vb) vb.hidden = true; }
    S.ed = null;   // the page's elements are about to be replaced (KB and S.ed are set up before route() opens a page)
    if (S.markup) endMarkup();
    frame.style.width = (isHtml(S.path) ? 1200 : 1000) + 'px';
    frame.style.height = '800px';
    show(url);
  }
  frame.addEventListener('load', () => {
    if (!S.path) return;
    // A link followed inside the page (Interact mode) opened another file: make the studio follow it,
    // or a text edit or save would land in the page that was open before.
    const on = inFrame();
    if (on && (on.project !== S.project || on.path !== S.path)) {
      if (asking) return;   // Back moved the frame too: the address says already where to go, once the question is answered
      if (frame.contentWindow.performance.timeOrigin < S.since) return;   // no link: it set off before this page was chosen, and is ready only now
      history.replaceState(null, '', '#/p/' + encodeURIComponent(on.project) + '/' + encPath(on.path));   // (the link was the step already)
      route();
      return;
    }
    if (isHtml(S.path)) {
      const doc = frame.contentDocument;
      if (S.ed && S.ed.el.ownerDocument !== doc) { keepEd(); S.ed = null; }   // Back or Forward read it again by themselves
      attachFrame();
      if (S.sel && S.sel.ownerDocument !== doc) {   // it went with the page that was here before. (Read twice in a row, and the first of them has it already)
        if (!S.pendingSel) S.pendingSel = selKey(S.sel);
        S.sel = null;
      }
      restorePendingSel();   // (a page that Claude Design's runtime draws has its parts later: __dc_booted)
      S.text = null;
      if (!S.previewing) { readText(doc); awaitKept(doc); }
      if (!S.sel) { renderInspect(); if (!S.kept) renderEdit(); renderAskTarget(); }   // no buttons that work on something that is gone. (What was being changed comes back in a moment)
    }
    sizeFrame(true);
    setTimeout(() => sizeFrame(true), 600);
    setTimeout(() => sizeFrame(false), 1800);
  });
  $('#reloadBtn').onclick = async () => { if (S.path && await notesLeave()) reloadFrame(); };
  // The page was saved a moment ago: it is read again, unless another one is open by then
  function reloadSoon(project, path) { setTimeout(() => { if (S.project === project && S.path === path && !S.previewing) reloadFrame(); }, 200); }

  function reloadFrame() {
    if (S.sel) S.pendingSel = selKey(S.sel);
    S.propsMeta = null; S.editmodeAvailable = false;
    loadFrame();
  }

  // ------------------------------------------------------------ sizing and zoom
  function sizeFrame(reset) {
    const doc = frame.contentDocument;
    if (!doc || !doc.documentElement) return;
    const pv = S.preview || metaPreview();   // what the page runtime told, or what the file says
    const w = S.device || (pv && pv.width) || (isHtml(S.path) ? 1200 : 1000);
    frame.style.width = w + 'px';
    if (reset) { frame.style.height = ((!S.device && pv && pv.height) || 600) + 'px'; S.maxHeight = 0; S.grows = 0; }
    const de = doc.documentElement;
    const h = Math.min(16000, Math.max((pv && pv.height) || 0, de.scrollHeight || 0, doc.body ? doc.body.scrollHeight : 0, 300));
    // A page whose height follows the window (100vh plus padding) would grow forever: stop after a few steps.
    if (h > S.maxHeight && (S.grows || 0) < 8) { S.maxHeight = h; S.grows = (S.grows || 0) + 1; frame.style.height = h + 'px'; }
    showPaper(w);
    applyZoom();
  }
  // The canvas bar names the paper: "2 pages · Letter 8.5 × 11 in", and warns when a page runs past it.
  const PAPERS = { '612x792': 'Letter 8.5 × 11 in', '816x1056': 'Letter 8.5 × 11 in', '360x504': '5 × 7 in', '504x360': '7 × 5 in',
    '288x432': '4 × 6 in', '432x288': '6 × 4 in', '288x792': '4 × 11 in', '1056x816': 'Letter landscape', '180x288': '2.5 × 4 in',
    '660x840': '22 × 28 in poster', '1920x1080': 'slide, 16:9', '1280x720': 'stage, 16:9', '390x844': 'phone screen',
    '1440x900': 'desktop screen', '1440x1024': 'desktop screen', '1600x1000': 'board', '1280x800': 'board',
    '1080x1080': 'square post', '1080x1350': 'portrait post', '1080x1920': 'story', '1200x630': 'link-share image',
    '900x1200': 'watercolor sheet, 3:4' };   // the same names as the measure (studio_render.PAPERS)
  const LETTER_H = { 612: 792, 816: 1056 };
  function showPaper(w) {
    const box = $('#pageSize');
    const deck = frameDoc() && frameDoc().querySelector('deck-stage');
    S.onePage = false;
    if (deck) {
      const n = [...deck.children].filter(c => c.tagName === 'SECTION').length;
      box.classList.remove('warn'); box.title = 'Each slide is ' + (deck.getAttribute('width') || 1920) + ' × ' + (deck.getAttribute('height') || 1080) + ' px; print puts each on its own sheet.';
      box.textContent = n + ' slide' + (n === 1 ? '' : 's') + ' · ' + (deck.getAttribute('width') || 1920) + ' × ' + (deck.getAttribute('height') || 1080);
      return;
    }
    let pages = [];
    try { pages = (frame.contentWindow.__studioPages && frame.contentWindow.__studioPages()) || []; } catch (e) { /* not a studio page */ }
    const sizes = pages.map(p => { const r = p.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; });
    box.classList.remove('warn'); box.title = '';
    if (!sizes.length) { box.textContent = w + ' × ' + Math.round(parseFloat(frame.style.height)) + ' px'; return; }
    // one sheet (a sign, a card, a poster, a watercolor) that is the whole document: Fit shows all of it
    S.onePage = sizes.length === 1 && sizes[0][1] / sizes[0][0] <= 1.6 && (parseFloat(frame.style.height) || 0) <= sizes[0][1] * 1.3;
    const long = sizes.map((s, i) => [i + 1, s[0] in LETTER_H ? s[1] - LETTER_H[s[0]] : 0]).filter(x => x[1] > 1);
    const names = [...new Set(sizes.map(s => PAPERS[s[0] + 'x' + s[1]] || (s[0] + ' × ' + s[1] + ' px')))];
    box.textContent = sizes.length + ' page' + (sizes.length === 1 ? '' : 's') + ' · ' + (names.length > 2 ? names.length + ' sizes' : names.join(', '));
    box.title = [...new Set(sizes.map(s => s[0] + ' × ' + s[1] + ' px' + (PAPERS[s[0] + 'x' + s[1]] ? ' (' + PAPERS[s[0] + 'x' + s[1]] + ')' : '')))].join('\n');
    if (long.length) {
      box.classList.add('warn');
      box.textContent = 'Page ' + long.map(x => x[0]).join(', ') + ' taller than Letter';
      box.title = long.map(x => 'Page ' + x[0] + ' is ' + x[1] + ' px past 11 in, so it would print on more than one sheet.').join(' ');
    }
  }
  // The page lies on the table like a printer's proof: the sheet, crop marks round it, and a line in mono above it that
  // says what it is (the slide, or the file) and when it was saved. The marks and the line are the studio's, outside the page.
  const MARK = 14, CAP = 22, GAP = 16;   // px: the marks' distance from the sheet, the line's height, the room round the marks
  function applyZoom() {
    const stage = $('#stage');
    const w = parseFloat(frame.style.width) || 1000, h = parseFloat(frame.style.height) || 800;
    const padX = 2 * (MARK + GAP), padY = 2 * (MARK + GAP) + CAP;
    let s = S.zoom === 'fit' ? Math.min(1, (stage.clientWidth - padX) / w, S.onePage ? (stage.clientHeight - padY) / h : 1) : S.zoom;
    s = Math.max(0.1, Math.min(4, s || 1));
    S.scale = s;
    const wrap = $('#frameWrap');
    wrap.style.transform = 'scale(' + s + ')';
    const left = Math.max(MARK + GAP, (stage.clientWidth - w * s) / 2), top = GAP + MARK + CAP;
    wrap.style.left = left + 'px';
    wrap.style.top = top + 'px';
    let sizer = $('#sizer');
    if (!sizer) { sizer = el('div', { id: 'sizer', style: { position: 'absolute', left: 0, top: 0, width: '1px', height: '1px', pointerEvents: 'none' } }); stage.append(sizer); }
    sizer.style.width = (left + w * s + MARK + GAP) + 'px'; sizer.style.height = (top + h * s + MARK + GAP) + 'px';
    drawSheetMarks(left, top, w * s, h * s);
    $('#zoomLabel').textContent = Math.round(s * 100) + '%';
  }
  function drawSheetMarks(left, top, w, h) {
    let m = $('#sheetMarks');
    if (!m) { m = el('div', { id: 'sheetMarks', class: 'crop-marks', 'aria-hidden': 'true' }, el('span', { class: 'edge' }), el('span', { class: 'cap-l' }), el('span', { class: 'cap-r' })); $('#stage').append(m); }
    m.hidden = $('#frameWrap').hidden;
    if (m.hidden) return;
    Object.assign(m.style, { left: (left - MARK) + 'px', top: (top - MARK - CAP) + 'px', width: (w + 2 * MARK) + 'px', height: (h + 2 * MARK + CAP) + 'px' });
    const deck = KB.kind === 'deck' && KB.deck && KB.deck.total && !S.deckList ? KB.deck : null;
    const t = Number(S.mtime) / 1e6;
    m.children[1].textContent = deck ? 'Slide ' + (deck.index + 1) + ' of ' + deck.total + (deck.label ? ' · ' + deck.label : '') : S.path ? S.path.split('/').pop() : '';
    const on = new Date(t), today = new Date();   // of another day, the day: a time alone reads as today's
    m.children[2].textContent = !(t > 0 && isHtml(S.path)) ? '' : 'Saved ' + (on.toDateString() === today.toDateString() ? on.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
      : on.toLocaleDateString([], { month: 'short', day: 'numeric', year: on.getFullYear() === today.getFullYear() ? undefined : 'numeric' }));
  }
  window.addEventListener('resize', () => applyZoom());
  $$('#zoomBar button').forEach(b => b.onclick = () => zoom(b.dataset.zoom));
  function zoom(how) {
    const steps = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1, 1.25, 1.5, 2, 3];
    if (how === 'fit') S.zoom = 'fit';
    else if (how === 'label') S.zoom = 1;
    else {
      const cur = S.scale;
      S.zoom = how === 'in' ? (steps.find(x => x > cur + 0.001) || 3) : ([...steps].reverse().find(x => x < cur - 0.001) || 0.25);
    }
    applyZoom();
  }

  // ------------------------------------------------------------ the page inside the canvas
  const LAYER_CSS = `
#__studio_layer{position:absolute;left:0;top:0;width:0;height:0;z-index:2147483646;pointer-events:none}
#__studio_layer .sb{position:absolute;pointer-events:none;box-sizing:border-box}
#__studio_layer .hov{outline-offset:1px}
#__studio_layer .sel{outline-offset:3px}
#__studio_layer .lbl{position:absolute;left:-2px;top:-5px;transform:translateY(-100%);font:600 11px/1.5 "Cascadia Mono",Consolas,monospace;padding:1px 7px;white-space:nowrap}
#__studio_layer .pin{position:absolute;width:22px;height:22px;margin:-22px 0 0 -2px;border-radius:2px 2px 2px 0;font:600 11px/22px "Cascadia Mono",Consolas,monospace;text-align:center;pointer-events:auto;cursor:pointer}
html.__studio_pick, html.__studio_pick *{cursor:crosshair!important}
html.__studio_text *{cursor:text!important}
@media print{#__studio_layer{display:none!important}}`;   // (the colors of these marks are themeCss())

  // The keyboard in the page (Tab brought it there): a ring round the sheet, since the page's own parts draw their own and the
  // frame itself shows nothing. A click in the page needs no ring. (The browser does not say that an iframe has the focus
  // in a way a style can use, so it is a class.)
  let tabbed = false;
  const sheetRing = on => $('#frameWrap').classList.toggle('keys', on);
  document.addEventListener('keydown', e => { if (e.key === 'Tab') tabbed = true; }, true);
  document.addEventListener('mousedown', () => { tabbed = false; sheetRing(false); }, true);
  window.addEventListener('blur', () => setTimeout(() => sheetRing(tabbed && document.activeElement === frame), 0));
  window.addEventListener('focus', () => sheetRing(false));
  function attachFrame() {
    let doc, win;
    try { doc = frame.contentDocument; win = frame.contentWindow; } catch (e) { return; }
    if (!doc || !doc.documentElement || S.attachedDoc === doc) return;
    S.attachedDoc = doc;
    const st = doc.createElement('style'); st.setAttribute('data-studio', ''); st.textContent = LAYER_CSS;
    (doc.head || doc.documentElement).append(st);
    const th = doc.createElement('style'); th.setAttribute('data-studio', ''); th.setAttribute('data-studio-theme', ''); th.textContent = themeCss();
    (doc.head || doc.documentElement).append(th);
    const layer = doc.createElement('div'); layer.id = '__studio_layer';
    layer.innerHTML = '<div class="sb hov" hidden></div><div class="sb sel" hidden><div class="lbl"></div></div><div class="pins"></div>';
    doc.documentElement.append(layer);
    const inLayer = t => layer.contains(t);
    const picking = () => S.mode === 'select' || S.mode === 'text' || S.mode === 'comment';

    doc.addEventListener('mouseover', e => {
      if (!picking() || inLayer(e.target) || S.editing) return hideHover();
      boxTo(layer.querySelector('.hov'), e.target);
    }, true);
    doc.addEventListener('mouseleave', hideHover, true);
    doc.addEventListener('contextmenu', fitSlideMenu);
    doc.addEventListener('mousedown', () => { tabbed = false; sheetRing(false); }, true);
    const swallow = e => {
      if (!picking() || inLayer(e.target)) return;
      if (S.editing && S.editing.el.contains(e.target)) return;
      e.preventDefault(); e.stopPropagation();
    };
    ['mousedown', 'mouseup', 'pointerdown', 'pointerup', 'submit', 'auxclick'].forEach(t => doc.addEventListener(t, swallow, true));
    doc.addEventListener('click', e => {
      if (inLayer(e.target)) return;
      if (S.editing && !S.editing.el.contains(e.target)) commitTextEdit();
      if (!picking()) return;
      if (S.editing && S.editing.el.contains(e.target)) return;
      e.preventDefault(); e.stopPropagation();
      const t = e.target.nodeType === 1 ? e.target : e.target.parentElement;
      if (S.mode === 'select') select(t);
      else if (S.mode === 'text') startTextEdit(t, e);
      else if (S.mode === 'comment') openCommentDraft(t, e);
    }, true);
    doc.addEventListener('dblclick', e => {
      if (S.mode !== 'select' || inLayer(e.target)) return;
      e.preventDefault(); e.stopPropagation();
      startTextEdit(e.target.nodeType === 1 ? e.target : e.target.parentElement, e);
    }, true);
    doc.addEventListener('keydown', e => {
      if (S.editing) return;
      const t = e.target;
      if (S.mode === 'interact' && t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      onKey(e);
    }, true);
    let raf = 0, since = 0, times = 0;
    const redrawn = () => {   // a script has drawn the part anew that is selected, or that is being changed (the link around it)
      const ed = S.ed, gone = e => !!e && e.ownerDocument === doc && !e.isConnected, old = ed && gone(ed.el) ? ed.el : null;
      if ((!old && !gone(S.sel)) || !S.text || S.text.doc !== doc) return;
      const now = (e, seat, place) => (seat ? partNow(place || placeOf(e, seat), doc) : null), be = e => { S.sel = e; seats.set(e, seatOf(e)); };
      if (gone(S.sel) && S.sel !== old) {
        const n = now(S.sel, seats.get(S.sel)) || (old ? null : ed && ed.el);
        if (n) be(n); else if (!old) { S.sel = null; renderInspect(); renderEdit(); renderAskTarget(); }
        if (!old) return;
      }
      if (Date.now() - since > 2000) { since = Date.now(); times = 0; }
      const t = ++times > 20 && edDirty() ? null : now(old, ed.seat, ed.place && ed.place.src !== null ? ed.place : null);   // (one that does so because of the change would never end)
      if (t) {   // the same change on the new one. The Edit tab stays as it is: somebody may be typing in it
        if (S.sel === old || gone(S.sel)) be(t);
        Object.assign(ed, { el: t, orig: t.getAttribute('style'), origAttrs: {}, place: null, seat: seatOf(t) });
        Object.entries(ed.changes).forEach(([p, v]) => { if (v === null) t.style.removeProperty(p); else t.style.setProperty(p, v); });
        Object.entries(ed.attrs).forEach(([a, v]) => { ed.origAttrs[a] = t.getAttribute(a); if (v === null) t.removeAttribute(a); else t.setAttribute(a, v); });
        return;
      }
      keepEd(); S.ed = null; S.sel = null;
      if (S.kept && t === null) keptGone(); else if (S.kept) awaitKept(doc);
      if (!S.kept) { renderInspect(); renderEdit(); renderAskTarget(); }
    };
    const refresh = () => { if (raf) return; raf = win.requestAnimationFrame(() => { raf = 0; redrawn(); refreshBoxes(); sizeFrame(false); }); };
    // Changes the studio makes to its own outline layer must not count as page changes (that would loop).
    const pageChanged = records => !win.__studioQuiet && records.some(r => !layer.contains(r.target) && r.target !== layer && !(r.target.nodeType === 1 && r.target.hasAttribute('data-studio')));   // (nor what printing does)
    try { new win.MutationObserver(records => { if (pageChanged(records)) refresh(); }).observe(doc.documentElement, { childList: true, subtree: true, attributes: true, characterData: true }); } catch (e) { /* ignore */ }
    win.addEventListener('resize', () => win.requestAnimationFrame(refreshBoxes));
    applyModeClass();
    renderPins();
    if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(() => { sizeFrame(false); refreshBoxes(); });
  }
  function layerOf() { const d = frame.contentDocument; return d && d.getElementById('__studio_layer'); }
  function hideHover() { const l = layerOf(); if (l) l.querySelector('.hov').hidden = true; }
  function boxTo(box, target) {
    const win = frame.contentWindow;
    if (!target || !target.getBoundingClientRect) { box.hidden = true; return; }
    const r = target.getBoundingClientRect();
    box.hidden = false;
    Object.assign(box.style, { left: (r.left + win.scrollX) + 'px', top: (r.top + win.scrollY) + 'px', width: r.width + 'px', height: r.height + 'px' });
  }
  function refreshBoxes() {
    const l = layerOf(); if (!l) return;
    const sb = l.querySelector('.sel');
    if (S.sel && S.sel.isConnected) {
      boxTo(sb, S.sel);
      sb.querySelector('.lbl').textContent = describe(S.sel);
    } else sb.hidden = true;
    positionPins();
  }
  function applyModeClass() {
    const d = frame.contentDocument; if (!d || !d.documentElement) return;
    d.documentElement.classList.toggle('__studio_pick', S.mode === 'select' || S.mode === 'comment');
    d.documentElement.classList.toggle('__studio_text', S.mode === 'text');
    if (S.mode === 'interact') hideHover();
  }
  function setMode(m) {
    if (m === 'markup' && !(S.path && isHtml(S.path))) { toast('Open a page to mark it up.'); return; }   // (the button would stay on, and draw nothing)
    if (S.previewing && m !== 'interact') { toast('This is an earlier version, read only. Go back to the current version to edit.'); m = 'interact'; }
    if (S.editing && m !== 'text') commitTextEdit();
    if (m === 'markup') startMarkup(); else if (S.markup) endMarkup(true);
    S.mode = m;
    $$('#modes button').forEach(b => b.classList.toggle('on', b.dataset.mode === m));
    applyModeClass();
  }
  $$('#modes button').forEach(b => b.onclick = () => setMode(b.dataset.mode));

  // messages from the page (the runtime and older prototypes post these)
  window.addEventListener('message', e => {
    if (e.source !== frame.contentWindow || !e.data || typeof e.data !== 'object') return;
    const d = e.data;
    if (d.type === '__dc_booted') {
      S.rootName = d.rootName; S.propsMeta = d.propsMeta || null; S.preview = d.preview || null;
      if (Object.keys(S.overrides).length) pushProps();   // unsaved Tweaks survive a reload of the page
      sizeFrame(true); renderTweaks(); restorePendingSel();
    } else if (d.type === '__studio_print_held') {
      if (S.printHeldFor !== S.path) { S.printHeldFor = S.path; toast('This page opens the print dialog by itself; that is held back here. Use Print / PDF to print it.'); }
    } else if (d.type === '__edit_mode_available') {
      S.editmodeAvailable = true; renderTweaks();
    } else if (d.type === '__edit_mode_dismissed') {
      S.editmodeOpen = false; frame.contentWindow.postMessage({ type: '__deactivate_edit_mode' }, '*'); renderTweaks();
    } else if (d.type === '__edit_mode_set_keys' && d.edits) {
      api('editmode', { project: S.project, path: S.path, edits: d.edits })
        .then(r => { S.mtime = String(r.mtime); return refreshSource(); }).then(() => toast('Tweaks saved to the page'))
        .catch(er => toast(er.message, true));
    }
  });

  // ------------------------------------------------------------ selection
  function describe(n) {
    let s = n.tagName.toLowerCase();
    const cls = (n.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean)[0];
    if (cls) s += '.' + cls;
    return s;
  }
  function cssPath(n) {
    const parts = [];
    const doc = n.ownerDocument;
    while (n && n.nodeType === 1 && n !== doc.body && n !== doc.documentElement) {
      let i = 1, sib = n;
      while ((sib = sib.previousElementSibling)) if (sib.tagName === n.tagName) i++;
      parts.unshift(n.tagName.toLowerCase() + ':nth-of-type(' + i + ')');
      n = n.parentElement;
    }
    return 'body > ' + parts.join(' > ');
  }
  function selKey(n) { return { tpl: n.getAttribute('data-dc-tpl'), tag: n.tagName, path: cssPath(n) }; }
  function findByKey(k) {
    const doc = frame.contentDocument; if (!doc || !k) return null;
    let n = null;
    try { n = doc.querySelector(k.path); } catch (e) { n = null; }
    if (n && n.tagName === k.tag) return n;
    if (k.tpl != null) { const m = doc.querySelectorAll('[data-dc-tpl="' + k.tpl + '"]'); if (m.length === 1 && m[0].tagName === k.tag) return m[0]; }
    return null;
  }
  // A comment's element: where it was, if the words there are still the same; or else the one place that has its words now.
  function findNote(c, seen) {   // seen: a Map that is kept while one after the other is looked for
    const t = findByKey(c.key), doc = frame.contentDocument, same = e => norm(e.innerText || '').slice(0, 160) === c.elText;
    if (!doc || !c.elText || !c.tag || c.twins || (t && same(t))) return t;
    // first by the bare letters: what a part looks like, line by line, takes the browser long to say
    const bare = s => s.toUpperCase().normalize('NFD').replace(/[\s\u0300-\u036f]+/g, ''), want = bare(c.elText);   // (in capitals a ß is SS)
    let all = seen && seen.get(c.tag);
    if (!all) { all = [...doc.getElementsByTagName(c.tag)].map(e => [e, bare(e.textContent || '')]); if (seen) seen.set(c.tag, all); }
    const now = all.filter(([e, s]) => s.includes(want) && same(e));
    return now.length === 1 ? now[0][0] : t;
  }
  // ---- a part of the page, after the file was changed
  // What belongs to a part (a change that is not applied, speaker notes) has to find it again in a page that was read again, and must not land
  // on another. What a part looks like, or its number, doesn't tell which it is: the next one was taken for it. Its place in the text of the
  // file does. S.text is { doc, src }: the page on the screen, and the version of the file it was made of. (S.source can be a newer one, or an older
  // one while edits in the code are not saved.)
  async function readText(doc) {
    const { project, path } = S, tag = doc.querySelector('script[data-studio-injected]'), saved = tag && tag.dataset.saved;
    let cur = null;
    try { cur = await api('file?' + qs({ project, path })); } catch (e) { /* the file is gone, or the studio */ }
    if (!cur || String(cur.mtime) !== saved || frame.contentDocument !== doc || S.project !== project || S.path !== path) return;   // (another version by now: the page is read again in a moment)
    S.text = { doc, src: cur.content };
    restorePendingSel();
    if (!KB.editingNotes) return;
    if (KB.notesPlace) KB.notesOf = notesAt(cur.content);
    slidePlace();
    renderKindBar();
  }
  // Where what stands from s to e in one version of the file begins in another, or -1 if that can't be told. A change in one place leaves all
  // that is before it and behind it as it was, so that is certain. After changes in several places it has to stand between the same words.
  function follow(was, now, s, e) {
    const note = /<!-- made-by:[^]*?-->\s*/, m = note.exec(was), m2 = note.exec(now);   // the line that says who changed the page last is no change of the page
    if (m && s >= m.index) { s -= m[0].length; e -= m[0].length; }
    const at = m || m2 ? place(was.replace(note, ''), now.replace(note, ''), s, e) : place(was, now, s, e);
    return at >= 0 && m2 && at >= m2.index ? at + m2[0].length : at;
  }
  function place(was, now, s, e) {
    if (was === now) return s;
    const open = openTagEnd(was, s), close = was.lastIndexOf('<', e - 1), name = s + /^<[^\s>/]*/.exec(was.slice(s, s + 99))[0].length, own = was.slice(s, e);
    const more = now.length - was.length, most = Math.min(was.length, now.length);
    let head = 0, foot = 0;
    while (head < most && was[head] === now[head]) head++;
    while (foot < most && was[was.length - 1 - foot] === now[now.length - 1 - foot]) foot++;
    // between the same two words as before, on both sides or, if it has words of its own that are nowhere else, on one
    const between = () => {
      const ix = indexSource(was), texts = ix.textIdx.map(i => ix.toks[i]), once = (src, part) => { const at = src.indexOf(part); return at >= 0 && at === src.lastIndexOf(part) ? at : -1; };
      const before = texts.filter(t => t.e <= s).slice(-2), a = before.length ? before[0].s : 0, end = from => { const l = texts.filter(t => t.s >= from).slice(0, 2); return l.length ? l[l.length - 1].e : was.length; };
      const spans = [[a, end(open)]], letters = texts.filter(t => t.s >= s && t.e <= e).map(t => was.slice(t.s, t.e)).join('').replace(/\s/g, '').length, found = new Set();
      if (letters >= 8 && once(was, own) >= 0 && once(now, own) >= 0) spans.push([a, e], [s, end(e)]);
      for (const [x, z] of spans) {
        const part = was.slice(x, z), at = z - x < 50000 && once(was, part) >= 0 ? once(now, part) : -1;
        if (at >= 0) found.add(at + s - x);
      }
      return found.size === 1 ? [...found][0] : -1;
    };
    // Before the change or behind it: there it is certain. Unless one just like it came or went with the change: then its neighbors have to tell
    const first = e <= head, last = s >= was.length - foot;
    if (first || last) {
      const at = first ? s : s + more, from = Math.min(head, most - foot), rest = Math.min(foot, most - head);
      const gone = was.slice(from, was.length - rest).split(own).length - 1 - (s >= from && e <= was.length - rest ? 1 : 0), came = now.slice(from, now.length - rest).split(own).length - 1 - (at >= from && at + e - s <= now.length - rest ? 1 : 0);
      return (first && last && more) || gone > 0 || came > 0 ? (between() === at ? at : -1) : at;
    }
    // Inside of it, or in its own tag: it still ends where it did. (The same change can often be seen in two ways: both are looked at.)
    const same = [[head, was.length - Math.min(foot, most - head)], [Math.min(head, most - foot), was.length - foot]];   // the same up to the one, and from the other on
    const endOf = () => { const ix = indexSource(now), k = ix.toks.findIndex(t => t.t === 'start' && t.s === s); return k >= 0 && ix.end[k] >= 0 ? ix.toks[ix.end[k]].e : -1; };
    const named = a => name < a || (name === a && /[\s/>]/.test(now[name]));   // its name is as it was: what changed begins behind it
    for (const [a, z] of same) if (((open <= a && close >= z) || (named(a) && open >= z)) && endOf() === e + more) return s;
    return between();   // changed in several places
  }
  const partsOf = (doc, tag) => [...doc.getElementsByTagName(tag)].filter(e => !e.closest('#__studio_layer'));
  const seatOf = el => { const parts = partsOf(el.ownerDocument, el.tagName); return { kind: el.tagName, words: norm(el.textContent || ''), nth: parts.indexOf(el), of: parts.length }; };
  const seats = new WeakMap();   // of the parts that were selected
  const savedOf = doc => { const tag = doc.querySelector('script[data-studio-injected]'); return (tag && tag.dataset.saved) || null; };   // which version of the file the page was made of
  function placeOf(el, seat = seatOf(el)) {   // seat: which one it was on the page, while it was there
    const src = S.text && S.text.doc === el.ownerDocument ? S.text.src : null, loc = src !== null ? edLocate(src, el) : null;
    return { src, saved: savedOf(el.ownerDocument), ...seat, s: loc ? loc.s : -1, e: loc ? loc.e : -1 };
  }
  // That part in the page as it is now. null: it can't be told which it is; undefined: it is not there yet
  function partNow(was, doc) {
    const now = S.text.src, parts = partsOf(doc, was.kind), same = e => !!e && norm(e.textContent || '') === was.words, nth = parts.length === was.of && same(parts[was.nth]) ? parts[was.nth] : undefined;
    if (was.src === null) return was.saved && was.saved === savedOf(doc) ? nth : null;   // the file had not been read yet: it has to be the same version of it
    if (was.s < 0) return was.src === now ? nth : null;   // a script makes it: known only in a page that is the same
    const at = follow(was.src, now, was.s, was.e);
    if (at < 0) return null;
    const ix = indexSource(now), tag = was.kind.toLowerCase(), k = ix.toks.filter((t, i) => t.t === 'start' && t.name === tag && ix.end[i] >= 0).findIndex(t => t.s === at);
    const is = e => { const loc = e && edLocate(now, e); return !!loc && loc.s === at; };
    if (is(parts[k]) && !parts[k].hasAttribute('data-dc-tpl')) return parts[k];
    const alike = parts.filter(same), here = (alike.length ? alike : parts.slice(0, 300)).filter(is);
    return here.length < 2 ? here[0] : here.includes(nth) ? nth : null;   // (a template draws several of it)
  }
  function edPlace() { if (S.ed && (!S.ed.place || S.ed.place.src === null)) S.ed.place = placeOf(S.ed.el, S.ed.el.isConnected ? seatOf(S.ed.el) : S.ed.seat); }
  // The field of the Edit tab that has the keyboard. It has it again after the page was read again, with what was typed there
  function typing() {
    const all = $$('#pane-edit input, #pane-edit textarea'), f = document.activeElement, nth = all.indexOf(f);
    return nth < 0 || /^(range|color|checkbox)$/.test(f.type) ? null : { nth, of: all.length, value: f.value, from: f.selectionStart, to: f.selectionEnd, more: S.fieldWas !== f.value };
  }
  $('#pane-edit').addEventListener('focusin', e => { S.fieldWas = e.target.value; });
  function goOnTyping(t) {
    const all = $$('#pane-edit input, #pane-edit textarea'), f = all[t.nth], was = S.fieldWas;
    if (!f || all.length !== t.of) return;
    f.focus();
    const says = t.more ? t.value : f.value;   // (where nothing was typed it shows what the page has now: a line's height goes along with the size of its type, and is no change)
    f.value = ''; f.value = says;   // (that brings the cursor to its end: a number has no other place for it)
    if (t.from != null) f.setSelectionRange(t.from, t.to);
    if (t.more) f.dispatchEvent(new Event('input'));
    S.fieldWas = t.more ? was : says;
  }
  // A change that is not applied outlives a page that is read again: Reload, Undo, a change on disk, all slides or one
  function keepEd() {
    const field = S.ed && typing();
    if (!edDirty() && !(field && field.more)) return;
    edPlace();
    S.kept = { project: S.project, path: S.path, place: S.ed.place, changes: S.ed.changes, attrs: S.ed.attrs, field, of: S.ed.of || S.ed };
  }
  function keptGone() {
    const k = S.kept;
    S.kept = null; S.pendingSel = null; S.lost = (S.lost || 0) + 1;
    const list = Object.entries({ ...k.changes, ...k.attrs }).map(([p, v]) => p + ' ' + (v === null ? 'removed' : v));
    if (k.field && k.field.more && !list.some(x => x.includes(k.field.value))) list.push(k.field.value);
    toast('The page was changed there meanwhile, so what you had not applied could not be put back: ' + list.join(', '), true, 12000);
    if (!S.sel) renderEdit();
  }
  function awaitKept(doc) {   // a script may draw it a moment later
    const k = S.kept, tries = [...doc.scripts].some(s => !s.hasAttribute('data-studio-injected')) ? [400, 1200, 3000, 8000] : [400, 1500];
    const look = (last, more) => {
      if (S.kept !== k || frame.contentDocument !== doc || S.previewing) return;
      restorePendingSel();
      if (S.kept !== k || !last) return;
      if (more && !(S.text && S.text.doc === doc)) setTimeout(() => look(true, more - 1), 500);   // on a busy PC the answer that readText waits for takes longer
      else keptGone();
    };
    if (k) tries.forEach((ms, i) => setTimeout(() => look(i === tries.length - 1, 40), ms));
  }
  async function keptBack() { for (let i = 0; i < 100 && S.kept && !S.previewing; i++) await new Promise(r => setTimeout(r, 100)); }   // the page is being read again
  // Before something goes on that needs the change. True: it can't yet. The change is not back, or it was given up just now, and the word about that is on the screen
  async function keptWaits() {
    const lost = S.lost;
    await keptBack();
    if (S.kept && !S.previewing) { toast('The page is still being read, so your change is not back yet. Try again in a moment.', true); return true; }
    return S.lost !== lost;
  }
  function restorePendingSel() {
    const k = S.kept && !S.previewing && S.kept.project === S.project && S.kept.path === S.path ? S.kept : null, doc = frame.contentDocument;
    const n = !k && S.pendingSel && findByKey(S.pendingSel);
    if (n) { S.pendingSel = null; select(n, true); }
    if (!k || !S.text || S.text.doc !== doc) return;   // (readText comes back to it)
    const t = k.place ? partNow(k.place, doc) : null;
    if (t === null) return keptGone();
    if (!t) return;
    const field = typing() || k.field;   // (what was typed meanwhile too)
    S.kept = null; S.pendingSel = null; S.ed = null; S.sel = t; edBegin(t); S.ed.of = k.of;
    Object.entries(k.changes).forEach(([p, v]) => edSet(p, v));
    Object.entries(k.attrs).forEach(([a, v]) => edAttr(a, v));
    select(t, true); renderEdit();
    if (field && S.rightTab === 'edit') goOnTyping(field);
  }
  function select(n, quiet) {
    if (!n || n.id === '__studio_layer') return;
    if (S.kept || (S.ed && S.ed.el !== n && edDirty())) {   // unsaved Edit changes first
      const was = placeOf(n), project = S.project, path = S.path;
      (S.kept ? keptBack().then(() => true) : edLeave()).then(async ok => {
        if (!ok) return;
        for (let i = 0; i < 30 && !(S.text && S.text.doc === frame.contentDocument); i++) await new Promise(r => setTimeout(r, 100));
        if (S.project !== project || S.path !== path) return;
        const t = n.isConnected && n.ownerDocument === frame.contentDocument ? n : S.text && partNow(was, S.text.doc);   // (the page may have been read again meanwhile)
        if (t) select(t, quiet); else renderEdit();
      });
      return;
    }
    if (S.pendingSel) S.pendingSel = selKey(n);   // the page is read again in a moment, as after Apply: this one stays selected then, not the one before
    S.sel = n; seats.set(n, seatOf(n)); S.ctx.sel = true; refreshBoxes(); renderInspect(); renderAskTarget();
    if (!quiet && S.rightTab !== 'ask' && S.rightTab !== 'inspect' && S.rightTab !== 'edit') setRightTab('inspect');
    if (S.rightTab === 'edit') renderEdit();
  }
  function clearSel() {
    if (S.kept || edDirty()) { edLeave().then(ok => { if (ok) clearSel(); }); return; }
    S.sel = null; S.ed = null; S.pendingSel = null; refreshBoxes(); renderInspect(); renderAskTarget(); if (S.rightTab === 'edit') renderEdit();
  }

  // ------------------------------------------------------------ source mapping
  const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr', 'param', 'keygen']);
  const RAW = new Set(['script', 'style', 'textarea', 'title']);
  function tokenize(src) {
    const toks = [];
    let i = 0;
    const n = src.length, lower = src.toLowerCase();
    const pushText = (s, e) => {
      const last = toks[toks.length - 1];
      if (last && last.t === 'text' && last.e === s) last.e = e; else toks.push({ t: 'text', s, e });
    };
    while (i < n) {
      const lt = src.indexOf('<', i);
      if (lt === -1) { pushText(i, n); break; }
      if (lt > i) pushText(i, lt);
      if (src.startsWith('<!--', lt)) { const end = src.indexOf('-->', lt + 4); const e = end === -1 ? n : end + 3; toks.push({ t: 'comment', s: lt, e }); i = e; continue; }
      const c = src[lt + 1] || '';
      if (c === '!' || c === '?') { const end = src.indexOf('>', lt); const e = end === -1 ? n : end + 1; toks.push({ t: 'decl', s: lt, e }); i = e; continue; }
      if (c === '/') {
        const m = /^<\/([a-zA-Z][\w:.-]*)\s*>/.exec(src.slice(lt, lt + 120));
        if (m) { toks.push({ t: 'end', name: m[1].toLowerCase(), s: lt, e: lt + m[0].length }); i = lt + m[0].length; continue; }
        pushText(lt, lt + 1); i = lt + 1; continue;
      }
      if (/[a-zA-Z]/.test(c)) {
        let j = lt + 1;
        while (j < n && /[\w:.-]/.test(src[j])) j++;
        const name = src.slice(lt + 1, j).toLowerCase();
        let q = null;
        for (; j < n; j++) { const ch = src[j]; if (q) { if (ch === q) q = null; } else if (ch === '"' || ch === "'") q = ch; else if (ch === '>') break; }
        const e = Math.min(n, j + 1);
        toks.push({ t: 'start', name, s: lt, e, self: src[j - 1] === '/' });
        i = e;
        if (RAW.has(name)) { const close = lower.indexOf('</' + name, e); const ce = close === -1 ? n : close; if (ce > e) toks.push({ t: 'raw', s: e, e: ce }); i = ce; }
        continue;
      }
      pushText(lt, lt + 1); i = lt + 1;
    }
    return toks;
  }
  // An index of a page source, built once per version: tokens, each start tag's matching end tag,
  // and the non-blank text tokens, so finding an element stays fast on long pages.
  let idxCache = { src: null };
  function indexSource(src) {
    if (idxCache.src === src) return idxCache;
    const toks = tokenize(src);
    const end = new Array(toks.length).fill(-1);
    const stacks = {};
    for (let i = 0; i < toks.length; i++) {
      const t = toks[i];
      if (t.t === 'start') {
        if (VOID.has(t.name) || t.self) { end[i] = i; continue; }
        (stacks[t.name] = stacks[t.name] || []).push(i);
      } else if (t.t === 'end') {
        const st = stacks[t.name];
        if (st && st.length) end[st.pop()] = i;
      }
    }
    const textIdx = [];
    for (let i = 0; i < toks.length; i++) { const t = toks[i]; if (t.t === 'text' && src.slice(t.s, t.e).trim()) textIdx.push(i); }
    idxCache = { src, toks, end, textIdx, decoded: new Map() };
    return idxCache;
  }
  function segsIn(ix, src, from, to) {
    let lo = 0, hi = ix.textIdx.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (ix.textIdx[m] <= from) lo = m + 1; else hi = m; }
    const out = [];
    for (let j = lo; j < ix.textIdx.length && ix.textIdx[j] < to; j++) {
      const i = ix.textIdx[j], t = ix.toks[i];
      const raw = src.slice(t.s, t.e);
      let text = ix.decoded.get(i);
      if (text === undefined) { text = raw.includes('&') ? decode(raw) : raw; ix.decoded.set(i, text); }
      out.push({ s: t.s, e: t.e, raw, text });
    }
    return out;
  }
  // Replace the text in a raw source segment, keeping entities (&copy;, &middot;...) and spacing
  // that the edit did not touch.
  function rawPieces(raw) {
    const out = [];
    let i = 0;
    while (i < raw.length) {
      if (raw[i] === '&') {
        const m = /^&(#\d+|#x[0-9a-f]+|[a-z][a-z0-9]*);/i.exec(raw.slice(i, i + 12));
        if (m) { out.push({ raw: m[0], text: decode(m[0]) }); i += m[0].length; continue; }
      }
      out.push({ raw: raw[i], text: raw[i] });
      i++;
    }
    return out;
  }
  function spliceRaw(raw, newText) {
    const lead = raw.match(/^\s*/)[0];
    const trail = raw.slice(lead.length).match(/\s*$/)[0];
    const core = raw.slice(lead.length, raw.length - trail.length);
    const nt = newText.replace(/^\s+|\s+$/g, '');
    const P = rawPieces(core);
    let a = 0, pos = 0;
    while (a < P.length && nt.startsWith(P[a].text, pos)) { pos += P[a].text.length; a++; }
    let b = P.length, end = nt.length;
    while (b > a && end - P[b - 1].text.length >= pos && nt.slice(end - P[b - 1].text.length, end) === P[b - 1].text) { end -= P[b - 1].text.length; b--; }
    return lead + P.slice(0, a).map(x => x.raw).join('') + escapeText(nt.slice(pos, end)) + P.slice(b).map(x => x.raw).join('') + trail;
  }
  function textNodesOf(n) {
    const out = [];
    const w = n.ownerDocument.createTreeWalker(n, NodeFilter.SHOW_TEXT, {
      acceptNode: t => (t.data.trim() && !/^(SCRIPT|STYLE)$/.test(t.parentNode.nodeName)) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT
    });
    while (w.nextNode()) out.push(w.currentNode);
    return out;
  }
  function templateOffset(src, toks, n) {
    const id = n.getAttribute('data-dc-tpl');
    if (id == null) return null;
    let tsrc = null;
    try { const w = frame.contentWindow; tsrc = w.__dcTemplateSource && w.__dcTemplateSource(w.__dcRootName ? w.__dcRootName() : S.rootName); } catch (e) { tsrc = null; }
    if (!tsrc) return null;
    let off = src.indexOf(tsrc);
    if (off < 0) { const tt = tsrc.trim(); off = src.indexOf(tt); tsrc = tt; }
    if (off < 0) return null;
    let k = -1;
    for (const t of toks) {
      if (t.s < off) continue;
      if (t.s >= off + tsrc.length) break;
      if (t.t === 'start' && ++k === +id) return t.name === n.tagName.toLowerCase() ? t.s : null;
    }
    return null;
  }
  // Find where element n sits in the page source. texts: its text as rendered (to match), or null.
  function locate(src, n, texts) {
    if (!src || !n) return null;
    // {{ }} values render as <span class="sc-interp"> with no template id: use the element around them.
    if (!texts && !n.hasAttribute('data-dc-tpl') && n.closest && n.closest('[data-dc-tpl]')) n = n.closest('[data-dc-tpl]');
    const ix = indexSource(src);
    const tag = n.tagName.toLowerCase();
    const want = texts ? texts.map(norm) : null;
    const exact = [], partial = [], all = [];
    for (let k = 0; k < ix.toks.length; k++) {
      const t = ix.toks[k];
      if (t.t !== 'start' || t.name !== tag) continue;
      const ei = ix.end[k];
      if (ei < 0) continue;
      const cand = { s: t.s, e: ix.toks[ei].e };
      if (!want) { all.push(cand); continue; }
      const segs = ei > k ? segsIn(ix, src, k, ei) : [];
      if (segs.length < want.length) continue;
      if (segs.length === want.length) {
        if (segs.every((x, i) => norm(x.text) === want[i])) exact.push({ ...cand, segs });
      } else {
        // Conditional content (sc-if): the rendered texts are part of the source's, in order.
        const sub = [];
        let j = 0;
        for (const x of segs) { if (j < want.length && norm(x.text) === want[j]) { sub.push(x); j++; } }
        if (j === want.length) partial.push({ ...cand, segs: sub });
      }
    }
    const off = templateOffset(src, ix.toks, n);
    const pick = list => (list.length === 1 ? list[0] : (off != null ? list.find(c => c.s === off) || null : null));
    if (!want) return pick(all);
    return pick(exact) || (exact.length ? null : pick(partial));
  }
  const lineOf = (src, off) => src.slice(0, off).split('\n').length;

  // ------------------------------------------------------------ text editing in place
  function textHost(t) {
    let n = t;
    for (let i = 0; i < 4 && n && n.nodeType === 1; i++) {
      if (Array.from(n.childNodes).some(c => c.nodeType === 3 && c.data.trim())) return n;
      n = n.parentElement;
    }
    return t;
  }
  function startTextEdit(t, ev) {
    if (!t || t.id === '__studio_layer') return;
    if (S.editing) commitTextEdit();
    const n = textHost(t);
    const before = textNodesOf(n).map(x => x.data);
    if (!before.length) { select(n); toast('That element has no text to edit. Select it and ask Claude instead.'); return; }
    if (n.namespaceURI !== 'http://www.w3.org/1999/xhtml') { select(n); toast('The words in a drawing can\'t be typed over here. Change them in the Code tab, or ask Claude.'); return; }   // (no browser edits SVG)
    S.editing = { el: n, before, project: S.project, path: S.path };
    n.setAttribute('contenteditable', 'plaintext-only');
    if (n.contentEditable !== 'plaintext-only') n.setAttribute('contenteditable', 'true');
    n.focus();
    try {
      const doc = frame.contentDocument, win = frame.contentWindow;
      const r = doc.caretRangeFromPoint && ev ? doc.caretRangeFromPoint(ev.clientX, ev.clientY) : null;
      if (r) { const sel = win.getSelection(); sel.removeAllRanges(); sel.addRange(r); }
    } catch (e) { /* ignore */ }
    S.sel = n; seats.set(n, seatOf(n)); refreshBoxes(); renderInspect(); renderAskTarget();
    const onKeyEdit = e => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); commitTextEdit(); }
      else if (e.key === 'Escape') { e.preventDefault(); cancelTextEdit(); }
    };
    n.addEventListener('keydown', onKeyEdit);
    n.addEventListener('blur', () => setTimeout(() => { if (S.editing && S.editing.el === n) commitTextEdit(); }, 50), { once: true });
    S.editing.off = () => n.removeEventListener('keydown', onKeyEdit);
  }
  function cancelTextEdit() {
    const ed = S.editing; if (!ed) return;
    S.editing = null; ed.off && ed.off();
    ed.el.removeAttribute('contenteditable');
    const nodes = textNodesOf(ed.el);
    if (nodes.length === ed.before.length) nodes.forEach((x, i) => { x.data = ed.before[i]; });
    else reloadFrame();
  }
  async function commitTextEdit() {
    const ed = S.editing; if (!ed) return;
    const project = ed.project, path = ed.path;   // the page the text was typed on, even if another opens meanwhile
    S.editing = null; ed.off && ed.off();
    ed.el.removeAttribute('contenteditable');
    const after = textNodesOf(ed.el).map(x => x.data);
    if (JSON.stringify(after) === JSON.stringify(ed.before)) return;
    let why = '';
    try {
      const cur = await api('file?' + qs({ project, path }));
      const src = cur.content;
      if (after.length !== ed.before.length) throw new Error('the edit changed the element\'s structure');
      const loc = locate(src, ed.el, ed.before);
      if (!loc) throw new Error('this text was not found once in the source');
      if (loc.segs.length !== after.length) throw new Error('the text is built from data');
      let out = src;
      for (let i = loc.segs.length - 1; i >= 0; i--) {
        if (after[i] === ed.before[i]) continue;
        const seg = loc.segs[i];
        if (seg.raw.includes('{{')) throw new Error('this text comes from data, not from the page');
        out = out.slice(0, seg.s) + spliceRaw(seg.raw, after[i]) + out.slice(seg.e);
      }
      const r = await api('file', { project, path, content: out, label: 'Text edit: ' + short(norm(after.join(' ')), 50), baseMtime: cur.mtime });
      toast('Text saved');
      if (S.project !== project || S.path !== path) return;   // saved; the owner has moved on to another page
      S.mtime = String(r.mtime); S.source = out;
      renderCode(); if (S.rightTab === 'history') renderHistory();
      S.pendingSel = selKey(ed.el);
      reloadSoon(project, path);
    } catch (e) {
      why = e.message;
      if (S.project !== project || S.path !== path) { toast('Your text edit on ' + path.split('/').pop() + ' was not saved: ' + why, true); return; }
      // Text that is a Tweak (a string prop) is changed there instead.
      const meta = S.propsMeta || sourceProps() || {};
      const was = norm(ed.before.join(' '));
      const key = Object.keys(meta).find(k => {
        if (k === '$preview' || !meta[k] || typeof meta[k] !== 'object') return false;
        const cur = k in S.overrides ? S.overrides[k] : meta[k].default;
        return typeof cur === 'string' && norm(cur) === was;
      });
      if (key) {
        S.overrides[key] = norm(after.join(' '));
        pushProps(); setRightTab('tweaks');
        toast('This text is the "' + key + '" tweak. It shows your change now; press Save to page to keep it.');
        return;
      }
      const nodes = textNodesOf(ed.el);
      if (nodes.length === ed.before.length) nodes.forEach((x, i) => { x.data = ed.before[i]; });
      const instr = 'Change the text of the selected element from "' + was + '" to "' + norm(after.join(' ')) + '".';
      S.sel = ed.el;
      openChat(instr);
      if (nodes.length !== ed.before.length) reloadFrame();   // pieces of it are gone or new: the page is shown as it is in the file
      toast('Could not change this text directly (' + why + '). The change is ready to send to Claude in the Chat tab.', true);
    }
  }

  // ------------------------------------------------------------ comments
  function curComments() { return S.comments.filter(c => c.file === S.path); }
  function openCommentDraft(t, ev) {
    const fr = frame.getBoundingClientRect(), cv = $('#canvas').getBoundingClientRect();
    const r = t.getBoundingClientRect();
    const win = frame.contentWindow;
    const words = e => norm(e.innerText || '').slice(0, 160), mine = words(t);
    S.draft = {
      key: selKey(t), tag: t.tagName.toLowerCase(), elText: mine, twins: [...t.ownerDocument.getElementsByTagName(t.tagName)].filter(e => e !== t && words(e) === mine).length,
      fx: r.width ? (ev.clientX - r.left) / r.width : 0, fy: r.height ? (ev.clientY - r.top) / r.height : 0,
      x: ev.clientX + win.scrollX, y: ev.clientY + win.scrollY
    };
    const pop = $('#commentPop');
    pop.style.left = Math.min(cv.width - 290, Math.max(8, fr.left - cv.left + ev.clientX * S.scale + 12)) + 'px';
    pop.style.top = Math.min(cv.height - 140, Math.max(48, fr.top - cv.top + ev.clientY * S.scale)) + 'px';
    pop.hidden = false;
    $('#commentText').value = '';
    $('#commentText').focus();
  }
  $('#commentCancel').onclick = () => { $('#commentPop').hidden = true; S.draft = null; };
  $('#commentText').addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) $('#commentSave').click();
    if (e.key === 'Escape') $('#commentCancel').click();
  });
  $('#commentSave').onclick = async () => {
    const text = $('#commentText').value.trim();
    if (!text || !S.draft) return;
    const c = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), file: S.path, text, created: Date.now() / 1000, resolved: false, ...S.draft };
    S.comments.push(c);
    $('#commentPop').hidden = true; S.draft = null;
    await saveComments();
    renderPins(); renderComments(); setRightTab('comments');
  };
  let commentSaves = 0, commentsGo = Promise.resolve();   // one after the other: two at once could arrive the other way round, and Resolve, then Reopen was only Resolve
  const sentParts = new Map();   // a comment's id: the parts of it that went out since the last answer that counted
  // The comments as the server has them now. One that is here already stays the same object: buttons on the page hold on to it.
  function gotComments(list) {
    const mine = new Map(S.comments.map(c => [c.id, c]));
    S.comments = list.map(c => Object.assign(mine.get(c.id) || {}, c));
    S.savedComments = new Map(S.comments.map(c => [c.id, JSON.stringify(c)]));
    sentParts.clear();
  }
  // Only what changed here is sent, and of a comment that was there already only the parts that did. Another window of the project may
  // have added a comment, replied to one, resolved one or renamed a page since. A part that is on its way goes again with the next save,
  // also when it is back to what it was: Resolve, then Reopen before the answer came.
  async function saveComments() {
    const project = S.project, was = S.savedComments, nth = ++commentSaves, put = [];
    for (const c of S.comments) {
      const old = was.has(c.id) ? JSON.parse(was.get(c.id)) : null;
      const on = sentParts.get(c.id) || new Set();
      const part = old ? Object.fromEntries(Object.entries(c).filter(([k, v]) => on.has(k) || JSON.stringify(v) !== JSON.stringify(old[k]))) : c;
      if (!old || Object.keys(part).length) { put.push({ ...part, id: c.id }); Object.keys(part).forEach(k => on.add(k)); sentParts.set(c.id, on); }
    }
    const gone = [...was.keys()].filter(id => !S.comments.some(c => c.id === id));
    const before = commentsGo;
    let done;
    commentsGo = new Promise(r => { done = r; });
    try {
      await before;
      const r = await api('comments/change', { project, put, gone });
      if (S.project === project && nth === commentSaves) gotComments(r.comments);   // when another save has begun since, its answer counts
      return true;
    } catch (e) { toast(e.message, true); } finally { done(); }
  }
  function renderPins() {
    const l = layerOf(); if (!l) return;
    const box = l.querySelector('.pins'); box.innerHTML = '';
    curComments().forEach((c, i) => {
      const pin = frame.contentDocument.createElement('div');
      pin.className = 'pin' + (c.resolved ? ' res' : '');
      pin.textContent = String(i + 1);
      pin.title = c.text;
      pin.dataset.id = c.id;
      pin.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); setRightTab('comments'); const card = $('#cm-' + c.id); if (card) { card.scrollIntoView({ block: 'nearest' }); card.style.outline = '2px solid ' + themeColor('--ui-mark'); setTimeout(() => { card.style.outline = ''; }, 1200); } });
      box.append(pin);
    });
    positionPins();
  }
  function positionPins() {
    const l = layerOf(); if (!l) return;
    const win = frame.contentWindow;
    const list = curComments(), seen = new Map();
    l.querySelectorAll('.pin').forEach(pin => {
      const c = list.find(x => x.id === pin.dataset.id); if (!c) return;
      const t = findNote(c, seen);
      let x = c.x, y = c.y;
      if (t) { const r = t.getBoundingClientRect(); x = r.left + win.scrollX + c.fx * r.width; y = r.top + win.scrollY + c.fy * r.height; }
      pin.style.left = x + 'px'; pin.style.top = y + 'px';
    });
  }

  // ------------------------------------------------------------ right panel
  const MORE_TABS = { inspect: 'Inspect', history: 'History', code: 'Code', check: 'Check' };
  $$('#rightTabs [data-tab]').forEach(b => b.onclick = () => { $('#moreTabMenu').hidden = true; setRightTab(b.dataset.tab); });
  shownMenu($('#moreTabBtn'), $('#moreTabMenu'));
  function setRightTab(tab) {
    S.rightTab = tab;
    $$('#rightTabs > [data-tab]').forEach(x => x.classList.toggle('on', x.dataset.tab === tab));
    $('#moreTabBtn').classList.toggle('on', tab in MORE_TABS);
    $('#moreTabBtn').replaceChildren(MORE_TABS[tab] || 'More', ico('down', 12));
    $$('#right > .pane').forEach(p => { p.hidden = p.id !== 'pane-' + tab; });
    renderRightTab(tab);
  }
  function renderRight() { renderRightTab(S.rightTab); }
  function renderRightTab(tab) {
    ({ ask: renderAsk, edit: renderEdit, tweaks: renderTweaks, inspect: renderInspect, comments: renderComments, history: renderHistory, code: renderCode, check: renderCheck }[tab] || (() => {}))();
  }
  function needPage(pane) {
    if (S.path && isHtml(S.path)) return false;
    pane.innerHTML = '';
    pane.append(el('p', { class: 'muted', text: S.path ? 'This tool works on pages (.html).' : 'Open a page first.' }));
    return true;
  }

  // ---- Chat with Claude (the project's design assistant)
  S.chats = []; S.chatId = null; S.ctx = { page: true, sel: true, comments: false }; S.attach = []; S.reqSeen = {};
  const chatKey = () => 'ds-chat:' + S.project;
  function renderAsk() {
    const pane = $('#pane-ask');
    if (pane.dataset.project !== S.project || !pane.querySelector('#askText')) {
      pane.dataset.project = S.project || '';
      pane.innerHTML = '';
      S.chatId = localStorage.getItem(chatKey()) || null;
      const ta = el('textarea', { id: 'askText', rows: 3, placeholder: 'Message ' + engineWho() + '… Ask a question, describe a change, or ask for a new page. Drop files here to attach them.' });
      ta.value = (DRAFTS[S.project] || {}).text || '';
      ta.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.altKey) { e.preventDefault(); sendAsk(); } });
      // a screenshot pasted into the message is attached like a dropped file
      ta.addEventListener('paste', async e => {
        const files = [...(e.clipboardData ? e.clipboardData.files : [])];
        if (!files.length) return;
        e.preventDefault();
        await attachFiles(files.map((f, i) => f.name && f.name !== 'image.png' ? f : new File([f], 'pasted-' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19) + (i ? '-' + i : '') + '.png', { type: f.type || 'image/png' })));
      });
      const fileIn = el('input', { type: 'file', multiple: true, hidden: true, onchange: async () => { await attachFiles(fileIn.files); fileIn.value = ''; } });
      ta.addEventListener('input', () => { ta.style.height = 'auto'; ta.style.height = Math.min(200, Math.max(44, ta.scrollHeight)) + 'px'; });
      const modelSel = el('select', { id: 'modelSel', title: 'The Claude model that answers (for Claude Code and the API); the same choice as the home page\'s', onchange: e => chooseModel(e.target.value) },
        MODELS.map(([id, label]) => el('option', { value: id, text: label })));
      api('settings').then(s => { S.settings = s; showModel(s.model); }).catch(() => {});
      const mic = el('button', { class: 'ic-btn mic', title: 'Dictate the message (speech to text in this browser)', 'aria-label': 'Dictate', onclick: () => dictate(ta, mic) }, ico('mic'));
      const sketch = () => openSketch(async file => { await attachFiles([file]); openChat('Build this from my sketch (attached): ', { replace: false }); });
      const plus = el('button', { class: 'ic-btn bordered', title: 'Add to the message: files, a screenshot or a sketch', 'aria-label': 'Add to the message', onclick: () => {
        $$('.menu.floating').forEach(m => m.remove());
        const m = el('div', { class: 'menu floating', style: { position: 'fixed', minWidth: '230px' } },
          el('button', { onclick: () => { m.remove(); fileIn.click(); } }, ico('clip'), ' Attach files…'),
          el('button', { onclick: () => { m.remove(); sketch(); } }, ico('sketch'), ' Sketch a layout…'),
          el('div', { class: 'menu-note', text: keyNames('Or paste a screenshot (Ctrl+V), or drop files on the chat.') }));
        document.body.append(m);
        placeMenu(m, plus, { up: true, gap: 6 });
        setTimeout(() => document.addEventListener('mousedown', function off(ev) { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener('mousedown', off); } }), 0);
      } }, ico('plus'));
      pane.append(
        el('div', { class: 'chat-head' },
          el('span', { class: 'chat-sel-wrap', title: 'Chats in this project' }, ico('history', 14),
            el('select', { id: 'chatSel', 'aria-label': 'Chat history', onchange: e => { S.chatId = e.target.value || null; saveChatId(); renderChatLog(); } })),
          el('button', { class: 'ic-btn', title: 'New chat', 'aria-label': 'New chat', onclick: newChat }, ico('compose')),
          el('button', { class: 'ic-btn', title: 'Rules for this project: standing guidance for Claude, sent with every message', 'aria-label': 'Project rules', onclick: editInstructions }, ico('notes'))),
        el('div', { id: 'askEngine', class: 'chat-engine' }),
        el('div', { id: 'chatLog', class: 'chat-log' }),
        el('div', { class: 'composer' },
          el('div', { id: 'chatCtx', class: 'chips' }),
          ta,
          el('div', { class: 'composer-bar' },
            plus, fileIn, mic, modelSel,
            el('div', { class: 'spacer' }),
            el('button', { class: 'primary send-btn', id: 'askSend', title: 'Send (Enter); Shift+Enter for a new line', onclick: sendAsk }, 'Send'))));
      if (!pane.dataset.dropReady) {   // the pane stays; its drop handlers are added once, not per project
        pane.dataset.dropReady = '1';
        pane.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); pane.classList.add('drop'); } });
        pane.addEventListener('dragleave', e => { if (e.target === pane) pane.classList.remove('drop'); });
        pane.addEventListener('drop', async e => { if (!e.dataTransfer.files.length) return; e.preventDefault(); pane.classList.remove('drop'); await attachFiles(e.dataTransfer.files); });
      }
      loadChats();
    }
    showQueue();
    renderChatContext();
    renderChatLog();
  }
  function showQueue() {   // which Claude answers: said once, in a line of the chat, only when messages do not go straight to Claude
    const eng = $('#askEngine');
    if (!eng) return;
    eng.innerHTML = '';
    eng.hidden = !(S.engine && S.engine.chosen === 'queue');
    if (S.engine && S.engine.chosen === 'queue') {
      eng.append(el('span', { class: 'eng-dot' }),
        el('span', { class: 'eng-txt', title: 'Messages wait until Claude in the desktop app answers them. Say there: "Apply the Design Studio requests." Or sign in to Claude Code to have Claude answer here directly.', text: 'Request queue' }),
        el('button', { class: 'link', text: 'Copy prompt', title: 'Copy "Apply the Design Studio requests." to say to Claude in the desktop app', onclick: () => { navigator.clipboard.writeText('Apply the Design Studio requests.'); toast('Copied: say it to Claude in the desktop app'); } }),
        el('button', { class: 'link', text: 'Change', onclick: () => { const b = el('div'); renderEngineCard(b); modalOpen('How Claude answers', b); } }));
    }
  }
  function saveChatId() { if (S.chatId) localStorage.setItem(chatKey(), S.chatId); else localStorage.removeItem(chatKey()); }
  async function editInstructions() {
    let text = '';
    try { text = (await api('instructions?' + qs({ project: S.project }))).text || ''; } catch (e) { toast(e.message, true); return; }
    const ta = el('textarea', { rows: 10, style: { width: '100%' }, placeholder: 'For example: Write for guests, warm and short. Every price needs a date. Use the 2026 rates sheet in uploads/. Ask before adding a new page.' });
    ta.value = text;
    modalOpen('Project rules', el('div', {},
      el('p', { class: 'small muted', text: 'Claude reads these rules with every message in this project, on top of the design system\'s rules. Keep them short and lasting; one-off requests go in the chat.' }),
      ta,
      el('div', { class: 'row end', style: { marginTop: '8px' } }, el('button', { text: 'Cancel', onclick: modalClose }),
        el('button', { class: 'primary', text: 'Save', onclick: async () => {
          try { await api('instructions', { project: S.project, text: ta.value }); modalClose(); toast(ta.value.trim() ? 'Project rules saved' : 'Project rules cleared'); } catch (e) { toast(e.message, true); }
        } }))));
    setTimeout(() => ta.focus(), 0);
  }
  // Claude's reply may end with a ```questions block (a short form to answer) and a ```next block (suggested next
  // steps); both are taken out of the text and shown as a form and as chips
  function parseReply(text) {
    let questions = null, next = null;
    text = String(text || '').replace(/```questions\s*([\s\S]*?)```/i, (m, body) => { try { questions = JSON.parse(body); } catch (e) { return m; } return ''; });
    text = text.replace(/```next\s*([\s\S]*?)```/i, (m, body) => { try { const a = JSON.parse(body); if (Array.isArray(a)) next = a.filter(x => typeof x === 'string').slice(0, 4); } catch (e) { return m; } return ''; });
    if (questions && !Array.isArray(questions.questions)) questions = null;
    return { text: text.trim(), questions, next };
  }
  function answeredKey(r) { return 'ds-answered:' + S.project + ':' + r.id; }
  function questionsCard(r, q) {
    const done = localStorage.getItem(answeredKey(r));
    const card = el('div', { class: 'q-card' + (done ? ' done' : '') });
    if (q.intro) card.append(el('div', { class: 'q-intro', text: q.intro }));
    const answers = {};
    // what is picked so far is kept here too, not only in the form: the chat is drawn again now and then, and a new form must
    // start where the old one was (an answer that was picked and then lost is sent as "you decide")
    const mine = ((S.qState = S.qState || {})[r.id] = (S.qState || {})[r.id] || {});
    q.questions.slice(0, 6).forEach((it, qi) => {
      const id = it.id || 'q' + qi, opts = Array.isArray(it.options) ? it.options.slice(0, 8) : [];
      const box = el('div', { class: 'q-item' }, el('div', { class: 'q-text', text: it.text || it.question || '' }));
      const saved = mine[id] = mine[id] || { chosen: [], other: '' };
      const chosen = new Set(saved.chosen.filter(o => opts.includes(o)));
      const keep = () => { saved.chosen = [...chosen]; };
      const other = it.other === false ? null : el('input', { type: 'text', placeholder: opts.length ? 'Other…' : 'Your answer', disabled: !!done, value: saved.other });
      if (other) other.addEventListener('input', () => { saved.other = other.value; });
      const chips = el('div', { class: 'chips' }, opts.map(o => {
        const c = el('button', { class: 'chip' + (chosen.has(o) ? ' on' : ''), text: String(o) + (o === it.default ? ' (suggested)' : ''), disabled: !!done, onclick: () => {
          if (!it.multi) { chosen.clear(); [...chips.children].forEach(x => x.classList.remove('on')); }
          if (chosen.has(o)) { chosen.delete(o); c.classList.remove('on'); } else { chosen.add(o); c.classList.add('on'); }
          keep();
        } });
        return c;
      }));
      box.append(chips);
      if (other) box.append(other);
      answers[id] = () => {
        const parts = [...chosen].map(String);
        if (other && other.value.trim()) parts.push(other.value.trim());
        return { q: it.text || it.question || id, a: parts.length ? parts.join(', ') : null, def: it.default };
      };
      card.append(box);
    });
    if (done) { card.append(el('div', { class: 'small muted', text: 'Answered.' })); return card; }
    const send = defaults => {
      const lines = Object.values(answers).map(f => { const x = f(); return '- ' + x.q + ' ' + (x.a && !defaults ? x.a : (x.def ? x.def + ' (your suggestion)' : 'you decide')); });
      localStorage.setItem(answeredKey(r), '1'); delete S.qState[r.id];
      sendNow((defaults ? 'Decide for me and go ahead. ' : '') + 'Answers to your questions:\n' + lines.join('\n'), { page: !!r.path });
    };
    card.append(el('div', { class: 'row end' },
      el('button', { text: 'Decide for me', title: 'Take the suggested answer for each and go ahead', onclick: () => send(true) }),
      el('button', { class: 'primary', text: 'Send answers', onclick: () => send(false) })));
    return card;
  }
  function nextChips(list) {
    return el('div', { class: 'next-chips' }, list.map(t => el('button', { class: 'chip', text: t, title: 'Send this to Claude', onclick: () => sendNow(t) })));
  }
  // feedback on a reply: good or not, why; the latest ratings go with later messages as lessons
  const FEEDBACK = {
    good: [['asked', 'Did what I asked'], ['brand', 'Nailed the brand'], ['design', 'Looks great'], ['time', 'Saved me time']],
    bad: [['asked', 'Not what I asked'], ['brand', 'Ignored the brand'], ['layout', 'Broken layout'], ['design', 'Poor design'], ['writing', 'Weak writing'], ['facts', 'Wrong or invented facts']],
  };
  function feedbackRow(r) {
    const f = (S.feedback || {})[r.id];
    const row = el('div', { class: 'fb-row' });
    const open = rating => {
      const f = (S.feedback || {})[r.id];   // read now: the row can be older than what was saved last
      const chosen = new Set(f && f.rating === rating ? f.reasons : []);
      const note = el('input', { type: 'text', placeholder: rating === 'good' ? 'What to keep doing (optional)' : 'What to do instead (optional)', value: f && f.rating === rating ? f.note || '' : '' });
      const chips = el('div', { class: 'chips' }, FEEDBACK[rating].map(([k, label]) => {
        const c = el('button', { class: 'chip' + (chosen.has(k) ? ' on' : ''), text: label, onclick: () => { if (chosen.has(k)) chosen.delete(k); else chosen.add(k); c.classList.toggle('on'); } });
        return c;
      }));
      modalOpen(rating === 'good' ? 'What went well?' : 'What went wrong?', el('div', {},
        el('p', { class: 'small muted', text: 'Claude reads your latest ratings with every later message in this project, so the next replies learn from them.' }),
        chips, note,
        el('div', { class: 'row end', style: { marginTop: '8px' } }, el('button', { text: 'Cancel', onclick: modalClose }),
          el('button', { class: 'primary', text: 'Save', onclick: async () => {
            try {
              const d = await api('feedback', { project: S.project, id: r.id, rating, reasons: [...chosen], note: note.value });
              (S.feedback = S.feedback || {})[r.id] = d; modalClose(); renderChatLog(); toast('Thanks, Claude will take that into account');
            } catch (e) { toast(e.message, true); }
          } }))));
    };
    row.append(
      el('button', { class: 'ic-btn fb' + (f && f.rating === 'good' ? ' on' : ''), title: f && f.rating === 'good' ? 'You liked this reply' : 'Good reply', 'aria-label': 'Good reply', onclick: () => open('good') }, ico('up', 14)),
      el('button', { class: 'ic-btn fb down' + (f && f.rating === 'bad' ? ' on' : ''), title: f && f.rating === 'bad' ? 'You marked this reply as not good' : 'Not good', 'aria-label': 'Not good', onclick: () => open('bad') }, ico('up', 14)));
    return row;
  }
  // speech to text into a message box (the browser's own recognition; Edge sends the audio to its speech service)
  let listening = null;
  function dictate(ta, btn) {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!R) { toast('Voice input is not available in this browser.', true); return; }
    if (listening) { listening.stop(); return; }
    const rec = new R();
    rec.lang = navigator.language || 'en-US'; rec.interimResults = true; rec.continuous = true;
    const start = ta.value && !/\s$/.test(ta.value) ? ta.value + ' ' : ta.value;
    rec.onresult = e => { let t = ''; for (let i = 0; i < e.results.length; i++) t += e.results[i][0].transcript; ta.value = start + t; };
    rec.onerror = e => { if (e.error !== 'aborted') toast('Voice input: ' + (e.error === 'not-allowed' ? 'the microphone is blocked for this page' : e.error), true); };
    rec.onend = () => { listening = null; btn.classList.remove('on'); btn.title = 'Dictate the message'; ta.focus(); };
    listening = rec; btn.classList.add('on'); btn.title = 'Listening… click to stop';
    try { rec.start(); } catch (e) { listening = null; btn.classList.remove('on'); toast('Voice input could not start: ' + e.message, true); }
  }
  async function loadChats() {
    if (!S.project) return;
    try { S.chats = (await api('chats?' + qs({ project: S.project }))).chats || []; } catch (e) { return; }
    if (S.chatId && !S.chats.some(c => c.id === S.chatId)) S.chatId = null;
    if (!S.chatId && S.chats.length) S.chatId = S.chats[0].id;
    saveChatId();
    const sel = $('#chatSel'); if (!sel) return;
    sel.innerHTML = '';
    if (!S.chats.length) sel.append(el('option', { value: '', text: 'New chat' }));
    for (const c of S.chats) sel.append(el('option', { value: c.id, text: short(c.title || 'Chat', 48) + ' · ' + ago(c.updated) }));
    sel.value = S.chatId || '';
    renderChatLog();
  }
  async function newChat() {
    try { const c = await api('chats/new', { project: S.project }); S.chatId = c.id; saveChatId(); await loadChats(); $('#askText').focus(); } catch (e) { toast(e.message, true); }
  }
  // ---- uploads (also used by the Files tab)
  async function uploadFiles(files, dir) {
    const out = [];
    for (const f of files) {
      try {
        const r = await fetch('/api/upload?' + qs({ project: S.project, dir: dir || 'uploads', name: f.name }),
          { method: 'POST', headers: { 'X-Studio': '1', 'Content-Type': 'application/octet-stream' }, body: f });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
        out.push(j.path);
      } catch (e) { toast('Could not upload ' + f.name + ': ' + e.message, true); }
    }
    if (out.length) await reloadTree();
    return out;
  }
  async function attachFiles(files) {
    if (!files || !files.length) return;
    toast('Uploading ' + files.length + ' file' + (files.length === 1 ? '' : 's') + '…');
    const paths = await uploadFiles(files, 'uploads');
    S.attach.push(...paths);
    renderChatContext();
    if (paths.length) toast('Attached: ' + paths.map(p => p.split('/').pop()).join(', '));
  }
  // ---- what the next message carries
  function renderAskTarget() { renderChatContext(); }
  function renderChatContext() {
    const box = $('#chatCtx'); if (!box) return;
    box.innerHTML = '';
    const chip = (label, title, on, toggle) => el('span', { class: 'chip ctx' + (on ? '' : ' off'), title },
      el('span', { text: label }), el('button', { class: 'x', text: on ? '×' : '+', title: on ? 'Leave out' : 'Include', onclick: toggle }));
    const page = S.path && isHtml(S.path);
    if (page) box.append(chip('Page: ' + S.path.split('/').pop(), 'The open page goes with the message', S.ctx.page, () => { S.ctx.page = !S.ctx.page; renderChatContext(); }));
    if (page && S.ctx.page && S.sel && S.sel.isConnected) {
      box.append(chip('<' + describe(S.sel) + '> ' + short(norm(S.sel.textContent || ''), 28), 'The selected element goes with the message', S.ctx.sel, () => { S.ctx.sel = !S.ctx.sel; renderChatContext(); }));
    }
    const nOpen = page ? curComments().filter(c => !c.resolved).length : 0;
    if (page && S.ctx.page && nOpen) box.append(chip(nOpen + ' open comment' + (nOpen === 1 ? '' : 's'), 'The page\'s open comments go with the message', S.ctx.comments, () => { S.ctx.comments = !S.ctx.comments; renderChatContext(); }));
    S.attach.forEach((p, i) => box.append(el('span', { class: 'chip ctx file', title: p },
      el('span', { class: 'chip-text' }, ico('clip', 12), el('span', { class: 'chip-name', text: p.split('/').pop() })), el('button', { class: 'x', text: '×', title: 'Remove from this message (the file stays in uploads)', 'aria-label': 'Remove ' + p.split('/').pop() + ' from this message', onclick: () => { S.attach.splice(i, 1); renderChatContext(); } }))));
  }
  function selectionPayload(n) {
    if (!n) return null;
    const loc = edLocate(S.source || '', n);
    const clone = n.cloneNode(true);
    clone.removeAttribute && clone.removeAttribute('contenteditable');
    return {
      tag: n.tagName.toLowerCase(), classes: n.getAttribute('class') || '', tpl: n.getAttribute('data-dc-tpl'),
      text: norm(n.textContent || '').slice(0, 600), path: cssPath(n).replace(/:nth-of-type\(1\)/g, ''),
      source: loc ? S.source.slice(loc.s, loc.e) : '', html: loc ? '' : (clone.outerHTML || '').slice(0, 4000),
      line: loc ? lineOf(S.source, loc.s) : null, css: cssPath(n),
    };
  }
  function openChat(text, opts) {
    opts = opts || {};
    setRightTab('ask');
    if (opts.comments) S.ctx.comments = true;
    if (opts.page !== false) S.ctx.page = true;
    S.ctx.sel = true;
    renderChatContext();
    // A button's words go into the box. Is something typed there already, they come after it; with replace: false they stay out.
    const ta = $('#askText'), typed = ta.value.trim();
    if (text != null && !typed) ta.value = text;
    else if (text != null && opts.replace !== false && !typed.includes(text.trim())) ta.value = typed + '\n\n' + text;
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  }
  // A message that a button sends by itself. What is typed in the box, and the files added to it, are for a message of the person's own:
  // they are put aside, and back again.
  async function sendNow(text, opts) {
    setRightTab('ask');   // (made here, if this project's chat was not looked at yet)
    const project = S.project, ta = $('#askText'), typed = ta.value, files = S.attach;
    ta.value = ''; S.attach = (opts || {}).attach || [];
    openChat(text, opts);
    await sendAsk();
    if (!typed.trim() && !files.length) return;
    if (S.project !== project) { DRAFTS[project] = { text: typed, files }; return; }   // another project is open by now
    const box = $('#askText'), more = box.value.trim();   // something when the message did not go out (the reason was said), or was typed since
    box.value = more ? (typed.trim() + '\n\n' + more).trim() : typed;
    S.attach = files.concat(S.attach); renderChatContext();
  }
  async function sendAsk() {
    const ta = $('#askText');
    const instruction = ta.value.trim();
    if (!instruction && !S.attach.length) return;
    const page = S.ctx.page && S.path && isHtml(S.path) ? S.path : '';
    const selection = page && S.ctx.sel && S.sel && S.sel.isConnected ? selectionPayload(S.sel) : null;
    const comments = page && S.ctx.comments ? curComments().filter(c => !c.resolved).map(c => ({
      id: c.id, text: c.text + ((c.replies || []).length ? '\n' + c.replies.map(rp => '  Reply: ' + rp.text).join('\n') : ''), tag: c.tag, elText: c.elText })) : [];
    $('#askSend').disabled = true;
    try {
      if (page && S.source != null) await refreshSource();
      const r = await api('ai', { project: S.project, chat: S.chatId, path: page, instruction: instruction || 'Look at the attached files.', selection, comments, attachments: S.attach, kind: S.askKind || undefined, skill: S.askSkill || undefined });
      S.askKind = ''; S.askSkill = '';
      S.chatId = r.chat.id; saveChatId();
      ta.value = ''; S.attach = []; S.ctx.comments = false;
      renderChatContext();
      const log = $('#chatLog'); if (log) log.dataset.toEnd = '1';   // show the new message and Claude's progress
      await loadChats();
      await refreshRequests();
    } catch (e) { toast(e.message, true); }
    $('#askSend').disabled = false;
  }
  async function refreshRequests() {
    if (!S.project) return;
    const project = S.project;
    let list;
    try { list = (await api('requests?' + qs({ project }))).requests || []; } catch (e) { return; }
    if (S.project !== project) return;   // the person went to another project (or home) while the list was on its way: it is not theirs now
    S.requests = list;
    if (S.feedbackFor !== S.project) { S.feedbackFor = S.project; try { S.feedback = (await api('feedback?' + qs({ project: S.project }))).feedback || {}; } catch (e) { S.feedback = {}; } }
    for (const r of S.requests) {
      if (r.status === 'pending' && r.engine !== 'queue') {
        try { r.job = await api('job?' + qs({ id: r.id })); } catch (e) { r.job = null; }
      }
      const prev = S.reqSeen[r.id];
      if (prev && prev !== r.status && (r.status === 'done' || r.status === 'error')) {
        if ((r.changed || []).some(c => c.kind !== 'changed')) reloadTree();
        if (r.status === 'done') toast(engineWho(r.engine).replace(/^your/, 'Your') + ' replied' + ((r.changed || []).length ? ' and changed ' + r.changed.length + ' file' + (r.changed.length === 1 ? '' : 's') : ''));
      }
      S.reqSeen[r.id] = r.status;
    }
    renderChatLog();
  }
  function renderRequests() { renderChatLog(); }
  const IMG_RE = /\.(png|jpe?g|webp|gif|svg|avif)$/i;
  // What Claude did, as one line above its reply ("Read ×4 · Edited · Checked the picture"), with the full log
  // folded under it. STEP_WORDS are the same words as the server's steps_of (studio_ai.py): a reply keeps them in its
  // file. STEP_DONE is only how they read once the reply is finished.
  const STEP_WORDS = { Read: 'Reading', Edit: 'Editing', MultiEdit: 'Editing', Write: 'Writing', Bash: 'Running', PowerShell: 'Running',
    Glob: 'Listing files', LS: 'Listing files', Grep: 'Searching files', WebSearch: 'Searching the web', WebFetch: 'Reading the web', TodoWrite: 'Planning',
    RenderPage: 'Checking the picture', BrandCheck: 'Checking the brand', AskOwner: 'Asking you' };
  function stepsFromLog(log) {
    const out = [];
    for (const line of log || []) {
      const w = line.startsWith('→ ') ? STEP_WORDS[line.slice(2).split(' ')[0]] : /^Showing (Claude|Codex) the result/.test(line) ? 'Checking the picture' : null;
      if (!w) continue;
      if (out.length && out[out.length - 1].what === w) out[out.length - 1].n++; else out.push({ what: w, n: 1 });
    }
    return out.slice(0, 12);
  }
  const STEP_DONE = { Reading: 'Read', Editing: 'Edited', Writing: 'Wrote', Running: 'Ran', 'Listing files': 'Listed files', 'Searching files': 'Searched files',
    'Searching the web': 'Searched the web', 'Reading the web': 'Read the web', Planning: 'Planned', 'Checking the picture': 'Checked the picture',
    'Checking the brand': 'Checked the brand', 'Asking you': 'Asked you' };
  const stepsText = (steps, done) => steps.map(s => ((done && STEP_DONE[s.what]) || s.what) + (s.n > 1 ? ' ×' + s.n : '')).join(' · ');
  function stepsDetails(log, live, steps, id) {
    const d = el('details', { class: 'steps' + (live ? ' live' : '') },
      el('summary', {}, ico('chevron', 11), el('span', { text: live ? 'Details' : (stepsText(steps || [], true) || 'What Claude did') })),
      el('div', { class: 'steps-log', text: (log || []).slice(live ? -14 : -60).join('\n') || 'No details were kept for this reply.' }));
    S.openSteps = S.openSteps || new Set();   // the chat redraws while Claude works: keep what the owner opened
    d.open = S.openSteps.has(id);
    d.addEventListener('toggle', () => { if (d.open) S.openSteps.add(id); else S.openSteps.delete(id); });
    return d;
  }
  // Puts a freshly built chat (out) in place of the one shown (box), touching only the messages that differ. The chat is built
  // again every few seconds, and every half second while Claude works; a message that has not changed is kept as it is, so
  // a pick in a form, a selection of text, the keyboard's place and a press on Stop are not lost. A reply that is still
  // working keeps its Stop button and changes only its line of words. Returns whether anything was changed.
  function reconcileChat(box, out) {
    const keyOf = n => n.getAttribute('data-k') || '';
    const olds = [...box.children], news = [...out.children];
    let changed = false, i = 0;
    for (; i < news.length; i++) {
      const o = olds[i], n = news[i];
      if (!o || keyOf(o) !== keyOf(n)) break;
      if (o.outerHTML === n.outerHTML) continue;
      changed = true;
      if (!patchWorking(o, n)) o.replaceWith(n);
    }
    if (i < news.length || olds.length > news.length) {
      changed = true;
      olds.slice(i).forEach(x => x.remove());
      box.append(...news.slice(i));
    }
    return changed;
  }
  function patchWorking(o, n) {
    if (!o.querySelector('.working .stop-btn') || !n.querySelector('.working .stop-btn')) return false;
    const ot = o.querySelector('.working-txt'), nt = n.querySelector('.working-txt');
    if (ot && nt) ot.textContent = nt.textContent;
    const od = o.querySelector('.steps'), nd = n.querySelector('.steps');
    if (od && nd) { if (od.outerHTML !== nd.outerHTML) od.replaceWith(nd); } else if (od) od.remove(); else if (nd) o.append(nd);
    return true;
  }
  function renderChatLog() {
    const box = $('#chatLog'); if (!box) return;
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    const out = el('div');   // the chat is built apart and put in only where it differs from what is shown (see reconcileChat)
    const list = S.requests.filter(r => r.chat && r.chat === S.chatId).sort((a, b) => a.created - b.created);
    if (!list.length) {
      out.append(el('div', { class: 'chat-empty', 'data-k': 'empty' },
        el('p', { text: 'Ask about this project, or ask for a change.' }),
        el('p', { class: 'small muted', text: 'Examples: "Make the headline bolder." · "Add a Spanish version of this sign as a new page." · "Use the attached photo in the hero." · "Which templates still miss the copyright line?"' }),
        el('p', { class: 'small muted', text: 'Select an element first (V) to aim a change at it.' })));
      reconcileChat(box, out);
      return;
    }
    for (const r of list) {
      const meta = el('div', { class: 'meta' });
      if (r.path) meta.append(el('button', { class: 'chip', text: r.path.split('/').pop(), title: 'Open ' + r.path, onclick: () => go(S.project, r.path) }));
      if (r.selection) meta.append(el('span', { class: 'chip', text: '<' + r.selection.tag + '> ' + short(r.selection.text || '', 30) }));
      if ((r.comments || []).length) meta.append(el('span', { class: 'chip', text: r.comments.length + ' comment' + (r.comments.length === 1 ? '' : 's') }));
      const files = el('div', { class: 'att' });
      for (const a of r.attachments || []) {
        files.append(IMG_RE.test(a)
          ? el('a', { href: pageUrl(S.project, a), target: '_blank', title: a }, el('img', { src: pageUrl(S.project, a), loading: 'lazy' }))
          : el('a', { href: pageUrl(S.project, a), target: '_blank', class: 'chip' }, ico('clip', 12), a.split('/').pop()));
      }
      out.append(el('div', { class: 'msg owner', 'data-k': r.id + ':owner', title: new Date(r.created * 1000).toLocaleString() }, el('div', { class: 'bubble', text: r.instruction }),
        meta.childNodes.length ? meta : null, files.childNodes.length ? files : null));
      const running = r.job && r.job.state === 'running';
      const reply = el('div', { class: 'msg claude', 'data-k': r.id + ':reply' });
      if (r.status === 'pending' && r.engine === 'queue') {
        reply.append(el('div', { class: 'working' }, el('span', { class: 'spin' }), el('span', { text: 'Waiting for Claude in the desktop app' }),
          el('button', { class: 'link', text: 'Copy prompt', title: 'Say "Apply the Design Studio requests." to Claude in the desktop app', onclick: () => { navigator.clipboard.writeText('Apply the Design Studio requests.'); toast('Copied: say it to Claude in the desktop app'); } }),
          el('button', { class: 'link', text: 'Cancel', onclick: () => setReq(r.id, 'cancelled') }),
          el('button', { class: 'link', text: 'Mark done', onclick: () => setReq(r.id, 'done') })));
      } else if (r.status === 'pending' || running) {
        const stopping = r.job && r.job.stopping;
        const log = (r.job && r.job.log) || [];
        const steps = stepsFromLog(log);
        reply.append(el('div', { class: 'working' }, el('span', { class: 'spin' }),
          el('span', { class: 'working-txt', text: stopping ? 'Stopping…' : steps.length ? stepsText(steps) + '…' : (log[log.length - 1] || 'Claude is working…').replace(/^→ /, '') }),
          stopping ? null : el('button', { class: 'stop-btn', title: 'Stop Claude now; what it already changed is kept, with History', onclick: async ev => {
            ev.currentTarget.disabled = true;
            try { await api('requests/stop', { project: S.project, id: r.id }); toast('Stopping Claude…'); refreshRequests(); } catch (e) { toast(e.message, true); }
          } }, ico('stop', 11), 'Stop')));
        if (log.length) reply.append(stepsDetails(log, true, null, r.id + ':live'));
      } else if (r.status === 'cancelled') {
        reply.append(el('div', { class: 'note', text: 'Canceled.' }));
      } else {
        const pr = parseReply(r.result);
        const stoppedByOwner = r.status === 'error' && /^Stopped by the owner/.test(r.result || '');
        const log = r.log || (r.job && r.job.log) || [];
        const steps = r.steps || stepsFromLog(log);
        if (steps.length || (r.status === 'error' && log.length)) reply.append(stepsDetails(log, false, steps, r.id));
        const body = pr.text || (r.status === 'error' ? 'Something went wrong.' : pr.questions ? 'A few questions first:' : 'Done.');
        reply.append(stoppedByOwner ? el('div', { class: 'note stopped', text: body })
          : el('div', { class: 'prose' + (r.status === 'error' ? ' err' : '') }, md(body, (p, open) => { const f = (S.files || []).find(x => x.path === p || x.path.endsWith('/' + p)); if (open && f) go(S.project, f.path); return !!f; })));
        if (pr.questions) reply.append(questionsCard(r, pr.questions));
        if (pr.next && pr.next.length && r === S.requests.filter(x => x.chat === r.chat).reduce((a, b) => ((b.created || 0) > (a.created || 0) ? b : a), r)) reply.append(nextChips(pr.next));   // only under the latest reply
        // one row under the reply: rate it, the files it touched, the pictures Claude was shown
        const foot = r.status === 'done' && r.engine !== 'queue' ? feedbackRow(r) : el('div', { class: 'fb-row' });
        const ch = r.changed || [];
        const VERB = { new: 'Created', changed: 'Edited', deleted: 'Deleted' };
        for (const c of ch.slice(0, 12)) {
          const name = c.path.split('/').pop();
          const tip = c.path + (c.kind === 'changed' ? (c.kept === false ? ': no earlier version kept' : ': its earlier version is in History') : c.kind === 'deleted' && c.kept ? ': in the project\'s .studio/trash folder' : '');
          foot.append(c.kind === 'deleted' ? el('span', { class: 'fchip del', title: tip }, ico('file', 12), el('span', { text: VERB[c.kind] + ' ' + name }))
            : el('button', { class: 'fchip' + (c.kept === false ? ' warn' : ''), title: 'Open ' + tip, onclick: () => go(S.project, c.path) }, ico('file', 12), el('span', { text: (VERB[c.kind] || 'Changed') + ' ' + name })));
        }
        if (ch.length > 12) foot.append(el('span', { class: 'fchip', text: '+' + (ch.length - 12) + ' more', title: ch.slice(12).map(c => c.path).join('\n') }));
        const pics = el('div', { class: 'pics', hidden: true });
        if (['claude-code', 'codex', 'own-llm'].includes(r.engine)) {   // made when first opened, so a reply that has no pictures asks for none
          foot.append(el('button', { class: 'fchip', title: 'The pictures of the page Claude was shown, before and after', onclick: () => {
            if (!pics.childNodes.length) for (const which of ['before', 'after']) {
              const src = '/api/reqimg?' + qs({ project: S.project, id: r.id, which });
              const img = el('img', { src, alt: which });
              const a = el('a', { href: src, target: '_blank' }, el('span', { text: which === 'before' ? (r.engine === 'claude-code' ? 'Claude' : r.engine === 'codex' ? 'Codex' : 'It') + ' saw' : 'After' }), img);
              img.onerror = () => a.remove();
              pics.append(a);
            }
            pics.hidden = !pics.hidden;
          } }, ico('image', 12), 'Pictures'));
        }
        if (foot.childNodes.length) reply.append(foot);
        reply.append(pics);
        // Comments this message carried: one click marks them resolved
        const sent = (r.status === 'done' && r.path) ? r.comments || [] : [];   // one from before v0.1.3 has no id: its words say which it was, without the replies under them (sendAsk)
        const openFor = () => S.comments.filter(c => c.file === r.path && !c.resolved && sent.some(m => m.id ? m.id === c.id : m.text.split('\n  Reply: ')[0] === c.text));
        const stillOpen = openFor();
        if (stillOpen.length) {
          reply.append(el('button', { class: 'link small', text: 'Mark the ' + stillOpen.length + ' comment' + (stillOpen.length === 1 ? '' : 's') + ' it addressed as resolved', onclick: async () => {
            openFor().forEach(c => { c.resolved = true; });
            if (await saveComments()) toast('Comments resolved');
            renderPins(); renderChatLog();
          } }));
        }
      }
      out.append(reply);
    }
    if (!reconcileChat(box, out)) return;   // nothing changed: nothing is touched, so a pressed button, a pick, a selection and the scroll stay
    // Stay at the end while the reply's pictures load (they arrive after this and would push new messages out of view);
    // scrolling up by hand lets go.
    const stick = nearBottom || !box.dataset.scrolled || box.dataset.toEnd === '1';
    delete box.dataset.toEnd;
    if (stick) { box.scrollTop = box.scrollHeight; box.dataset.scrolled = '1'; }
    box._stick = stick;
    if (!box._stickWired) {
      box._stickWired = true;
      box.addEventListener('scroll', () => { box._stick = box.scrollHeight - box.scrollTop - box.clientHeight < 80; }, { passive: true });
    }
    box.querySelectorAll('img').forEach(img => { if (!img.complete) img.addEventListener('load', () => { if (box._stick) box.scrollTop = box.scrollHeight; }, { once: true }); });
  }
  async function setReq(id, status) {
    if (status === 'done') S.reqSeen[id] = 'done';   // by the person's own button: that is no reply of Claude's
    try { await api('requests/update', { project: S.project, id, status }); if (status === 'done') toast('Marked done'); refreshRequests(); } catch (e) { toast(e.message, true); }
  }

  // ---- Tweaks
  function allProps() {   // a component's props as its file has them, with the size it says it is shown at ($preview)
    const m = /<script\b[^>]*\bdata-dc-script\b[^>]*?\bdata-props=(["'])([\s\S]*?)\1/i.exec(S.source || '');
    try { return m ? JSON.parse(decode(m[2])) : null; } catch (e) { return null; }
  }
  function sourceProps() {
    const all = allProps();
    if (all) delete all.$preview;
    return all;
  }
  function sourceEditmode() {
    if (!S.source) return undefined;
    const m = /\/\*EDITMODE-BEGIN\*\/([\s\S]*?)\/\*EDITMODE-END\*\//.exec(S.source);
    if (!m) return undefined;
    try { return JSON.parse(m[1]); } catch (e) { return null; }
  }
  function renderTweaks() {
    const pane = $('#pane-tweaks');
    if (S.rightTab !== 'tweaks') return;
    if (needPage(pane)) return;
    pane.innerHTML = '';
    const meta = S.propsMeta || sourceProps();
    const keys = meta ? Object.keys(meta).filter(k => k !== '$preview' && meta[k] && typeof meta[k] === 'object') : [];
    if (keys.length) {
      const sections = {};
      for (const k of keys) (sections[meta[k].section || 'Settings'] = sections[meta[k].section || 'Settings'] || []).push(k);
      const body = el('div', { class: 'tw-body' });
      for (const sec of Object.keys(sections)) {
        body.append(el('div', { class: 'tw-sect', text: sec }));
        for (const k of sections[sec]) body.append(propControl(k, meta[k]));
      }
      pane.append(body);
      const dirty = Object.keys(S.overrides).length;
      pane.append(el('div', { class: 'tw-foot' },
        el('span', { class: 'tw-state', id: 'tweaksState', text: dirty ? dirty + ' change' + (dirty === 1 ? '' : 's') + ' shown, not saved' : 'The page\'s saved values' }),
        el('div', { class: 'spacer' }),
        el('button', { id: 'tweaksReset', text: 'Reset', disabled: !dirty, onclick: () => { S.overrides = {}; pushProps(); renderTweaks(); } }),
        el('button', { id: 'tweaksSave', class: 'primary', text: 'Save to page', disabled: !dirty, onclick: saveProps })));
      if (!S.propsMeta) pane.append(el('p', { class: 'small muted', text: 'The page has not reported its props yet; these come from the file.' }));
    }
    const em = sourceEditmode();
    if (em !== undefined) {
      pane.append(el('h3', { text: 'Page tweaks (EDITMODE block)' }));
      if (S.editmodeAvailable) pane.append(el('label', { class: 'switch', style: { marginBottom: '8px' } },
        el('input', { type: 'checkbox', checked: S.editmodeOpen, onchange: e => {
          S.editmodeOpen = e.target.checked;
          frame.contentWindow.postMessage({ type: S.editmodeOpen ? '__activate_edit_mode' : '__deactivate_edit_mode' }, '*');
        } }), 'Show the page\'s own Tweaks panel (changes save automatically)'));
      if (em === null) pane.append(el('p', { class: 'small muted', text: 'The block is not plain JSON; edit it in the Code tab.' }));
      else {
        const vals = { ...em };
        for (const k of Object.keys(em)) {
          const v = em[k];
          let input;
          if (typeof v === 'boolean') input = el('input', { type: 'checkbox', checked: v, onchange: e => { vals[k] = e.target.checked; } });
          else if (typeof v === 'number') input = el('input', { type: 'number', value: v, step: 'any', oninput: e => { vals[k] = parseFloat(e.target.value); } });
          else if (typeof v === 'string') input = /^#[0-9a-f]{3,8}$/i.test(v)
            ? el('div', { class: 'row' }, el('input', { type: 'color', value: v.length === 4 ? '#' + v[1] + v[1] + v[2] + v[2] + v[3] + v[3] : v.slice(0, 7), oninput: e => { vals[k] = e.target.value; e.target.nextSibling.textContent = e.target.value; } }), el('span', { class: 'small', text: v }))
            : el('input', { type: 'text', value: v, oninput: e => { vals[k] = e.target.value; } });
          else input = el('input', { type: 'text', value: JSON.stringify(v), oninput: e => { try { vals[k] = JSON.parse(e.target.value); } catch (er) { /* keep */ } } });
          pane.append(el('div', { class: 'field' }, el('label', { text: k }), input));
        }
        pane.append(el('div', { class: 'row end' }, el('button', { class: 'primary', text: 'Save page tweaks', onclick: async () => {
          try { const r = await api('editmode', { project: S.project, path: S.path, edits: vals }); S.mtime = String(r.mtime); await refreshSource(); reloadFrame(); toast('Saved'); } catch (e) { toast(e.message, true); }
        } })));
      }
    }
    if (!keys.length && em === undefined) pane.append(el('p', { class: 'muted', text: 'This page has no Tweaks. Ask Claude to add some (for example "add a tweak to hide the second page").' }));
  }
  function propControl(k, m) {
    const cur = k in S.overrides ? S.overrides[k] : m.default;
    const set = v => { S.overrides[k] = v; pushProps(); renderTweaks(); };
    // While typing or dragging: show the value in the page at once, without redrawing the panel (which would steal focus).
    const live = v => {
      S.overrides[k] = v; clearTimeout(propControl.t); propControl.t = setTimeout(pushProps, 120);
      // the panel is not redrawn while typing, so its Save and Reset buttons and count follow here
      const n = Object.keys(S.overrides).length, save = $('#tweaksSave'), reset = $('#tweaksReset'), state = $('#tweaksState');
      if (save) save.disabled = !n;
      if (reset) reset.disabled = !n;
      if (state) state.textContent = n + ' change' + (n === 1 ? '' : 's') + ' shown, not saved';
    };
    const label = m.label || k.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, c => c.toUpperCase());
    const ed = m.editor || m.tsType || typeof m.default;
    const changed = k in S.overrides;
    // one row: the label (a dot when changed and not saved), the value or a switch at the right, the control below
    const row = (right, below) => el('div', { class: 'tw-row' + (changed ? ' changed' : '') },
      el('div', { class: 'tw-lbl' }, el('span', { text: label, title: k }), right || null), below || null);
    if (ed === 'boolean') {
      const sw = el('button', { class: 'tw-toggle', role: 'switch', 'aria-checked': cur ? 'true' : 'false', 'aria-label': label, 'data-on': cur ? '1' : '0', onclick: () => set(!cur) }, el('i'));
      return row(sw);
    }
    if (ed === 'enum' && Array.isArray(m.options)) {
      const opts = m.options.map(o => (o && typeof o === 'object' ? { v: o.value, t: String(o.label || o.value) } : { v: o, t: String(o) }));
      if (opts.length <= 3 && opts.every(o => o.t.length <= 12)) {   // a few short choices: side by side
        return row(null, el('div', { class: 'seg tw-seg' }, opts.map(o => el('button', { class: o.v === cur ? 'on' : '', text: o.t, onclick: () => set(o.v) }))));
      }
      const s = el('select', { onchange: e => set(opts[e.target.selectedIndex].v) }, opts.map(o => el('option', { text: o.t })));
      s.selectedIndex = Math.max(0, opts.findIndex(o => o.v === cur));
      return row(null, s);
    }
    if (ed === 'int' || ed === 'number' || ed === 'float') {
      const parse = v => (ed === 'int' ? parseInt(v, 10) : parseFloat(v));
      const num = el('input', { type: 'number', class: 'tw-num', value: cur, step: ed === 'int' ? 1 : 'any', min: m.min, max: m.max, 'aria-label': label,
        oninput: e => { const n = parse(e.target.value); if (!isNaN(n)) { live(n); if (range) range.value = n; } } });
      const range = m.min != null && m.max != null ? el('input', { type: 'range', class: 'tw-slider', value: cur, min: m.min, max: m.max, step: ed === 'int' ? 1 : 'any', 'aria-label': label,
        oninput: e => { const n = parse(e.target.value); live(n); num.value = n; } }) : null;
      return row(el('span', { class: 'tw-val' }, num, m.unit ? el('span', { class: 'tw-unit', text: m.unit }) : null), range);
    }
    if (ed === 'color') {
      const hex = el('span', { class: 'tw-val', text: String(cur || '').toUpperCase() });
      const inp = el('input', { type: 'color', value: cur, oninput: e => { live(e.target.value); chip.firstChild.style.background = e.target.value; hex.textContent = e.target.value.toUpperCase(); } });
      const chip = el('label', { class: 'ed-chip', title: 'Choose a color' }, el('span', { style: { background: cur } }), inp);
      return row(el('span', { class: 'tw-colr' }, hex, chip));
    }
    if (typeof cur === 'string' || ed === 'text' || ed === 'string') {
      const long = (cur || '').length > 50 || /\n/.test(cur || '');
      return row(null, el(long ? 'textarea' : 'input', { type: 'text', rows: long ? 3 : null, value: cur == null ? '' : cur, oninput: e => live(e.target.value), onchange: e => live(e.target.value) }));
    }
    return row(null, el('input', { type: 'text', value: JSON.stringify(cur), onchange: e => { try { set(JSON.parse(e.target.value)); } catch (er) { toast('Not valid JSON', true); } } }));
  }
  function pushProps() {
    try {
      const w = frame.contentWindow;
      if (w.__dcSetProps) w.__dcSetProps(S.rootName || (w.__dcRootName && w.__dcRootName()), Object.keys(S.overrides).length ? { ...S.overrides } : null);
    } catch (e) { toast('The page did not accept the change: ' + e.message, true); }
  }
  async function saveProps() {
    try {
      const r = await api('props', { project: S.project, path: S.path, values: S.overrides });
      S.mtime = String(r.mtime); S.overrides = {};
      await refreshSource(); reloadFrame(); toast('Tweaks saved to the page');
    } catch (e) { toast(e.message, true); }
  }

  // ---- Inspect
  function rgbToHex(c) {
    const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/.exec(c || '');
    if (!m) return c || '';
    if (m[4] !== undefined && parseFloat(m[4]) === 0) return 'transparent';
    return '#' + [m[1], m[2], m[3]].map(x => (+x).toString(16).padStart(2, '0')).join('').toUpperCase();
  }
  function renderInspect() {
    const pane = $('#pane-inspect');
    if (S.rightTab !== 'inspect') return;
    if (needPage(pane)) return;
    pane.innerHTML = '';
    const n = S.sel;
    if (!n || !n.isConnected) { pane.append(el('p', { class: 'muted', text: 'Choose Select (V) and click anything on the page.' })); return; }
    const chain = [];
    for (let p = n; p && p.nodeType === 1 && p.tagName !== 'BODY' && p.tagName !== 'HTML' && chain.length < 7; p = p.parentElement) chain.unshift(p);
    const here = (up = 0) => { let e = n.isConnected || !S.sel ? n : S.sel; while (up-- > 0 && e.parentElement) e = e.parentElement; return e; };   // (a script may have drawn it anew)
    pane.append(el('div', { class: 'crumb-chips' }, chain.map((p, i) => el('button', { class: p === n ? 'on' : '', text: describe(p), onclick: () => select(here(chain.length - 1 - i)) }))));
    const cs = frame.contentWindow.getComputedStyle(n);
    const r = n.getBoundingClientRect();
    const fam = (cs.fontFamily || '').split(',')[0].replace(/["']/g, '');
    const loc = edLocate(S.source || '', n);
    const kv = el('div', { class: 'kv' });
    const add = (k, v) => kv.append(el('div', { text: k }), v && v.nodeType ? v : el('div', { text: v }));
    add('Element', '<' + n.tagName.toLowerCase() + '>');
    if (n.getAttribute('class')) add('Classes', n.getAttribute('class'));
    add('Size', Math.round(r.width) + ' × ' + Math.round(r.height) + ' px  (' + (r.width / 72).toFixed(2) + ' × ' + (r.height / 72).toFixed(2) + ' in at 72/in)');
    add('Font', fam + ' ' + cs.fontWeight + (cs.fontStyle !== 'normal' ? ' ' + cs.fontStyle : ''));
    add('Size / line', cs.fontSize + ' / ' + cs.lineHeight + (cs.letterSpacing !== 'normal' ? ' · tracking ' + cs.letterSpacing : ''));
    add('Color', el('div', {}, el('span', { class: 'swatch', style: { background: cs.color } }), rgbToHex(cs.color)));
    add('Background', el('div', {}, el('span', { class: 'swatch', style: { background: cs.backgroundColor } }), rgbToHex(cs.backgroundColor)));
    if (cs.textTransform !== 'none') add('Transform', cs.textTransform);
    add('Source', loc ? 'line ' + lineOf(S.source, loc.s) : (n.getAttribute('data-dc-tpl') != null ? 'built by the template (not found as plain markup)' : 'not found in the file (made by script)'));
    pane.append(kv);
    const txt = norm(n.innerText || '');
    if (txt) pane.append(el('h3', { text: 'Text' }), el('div', { class: 'small', style: { whiteSpace: 'pre-wrap' }, text: short(txt, 600) }));
    pane.append(el('div', { class: 'row', style: { marginTop: '12px', flexWrap: 'wrap' } },
      el('button', { text: 'Edit text', onclick: () => { setMode('text'); startTextEdit(here(), null); } }),
      el('button', { text: 'Ask Claude…', onclick: () => openChat(null) }),
      el('button', { text: 'Comment', onclick: () => { const rr = here().getBoundingClientRect(); openCommentDraft(here(), { clientX: rr.left + 8, clientY: rr.top + 8 }); } }),
      loc ? el('button', { text: 'Show in code', onclick: () => showInCode(loc.s, loc.e) }) : null));
  }
  function showInCode(s, e) {
    setRightTab('code');
    const ta = $('#codeArea');
    ta.focus(); ta.setSelectionRange(s, Math.min(e, s + 4000));
    const line = lineOf(ta.value, s);
    ta.scrollTop = Math.max(0, (line - 4) * 17.4);
  }

  // ---- Comments panel
  function renderComments() {
    const pane = $('#pane-comments');
    if (S.rightTab !== 'comments') return;
    if (needPage(pane)) return;
    pane.innerHTML = '';
    const list = curComments();
    const open = list.filter(c => !c.resolved);
    pane.append(el('div', { class: 'cm-head' },
      el('span', { class: 'small muted nowrap', text: open.length + ' open · ' + (list.length - open.length) + ' resolved' }), el('div', { class: 'spacer' }),
      el('button', { text: 'Resolve all', disabled: !open.length, title: 'Mark every open comment on this page resolved', onclick: async () => {
        open.forEach(c => { c.resolved = true; });
        if (await saveComments()) toast(open.length + ' comment' + (open.length === 1 ? '' : 's') + ' resolved');
        renderPins(); renderComments();
      } }),
      el('button', { class: open.length ? 'primary' : '', text: 'Ask Claude about these comments', title: 'Ask Claude to look at the open comments on this page', disabled: !open.length, onclick: () => {
        openChat('Address the open comments on this page.', { comments: true, replace: false });
      } })));
    if (!list.length) pane.append(el('p', { class: 'muted', text: 'Choose Comment (C) and click the page to pin a note.' }));
    list.forEach((c, i) => {
      pane.append(el('div', { class: 'comment' + (c.resolved ? ' resolved' : ''), id: 'cm-' + c.id },
        el('div', { class: 'who', text: '#' + (i + 1) + ' · on <' + c.tag + '> ' + short(c.elText || '', 50) + ' · ' + ago(c.created) }),
        el('div', { class: 'txt', text: c.text }),
        (c.replies || []).length ? el('div', { class: 'replies' }, c.replies.map(rp => el('div', { class: 'reply' }, el('span', { class: 'small muted', text: ago(rp.created) + ' · ' }), el('span', { text: rp.text })))) : null,
        c.resolved ? null : (() => {
          const inp = el('input', { type: 'text', class: 'reply-in', placeholder: 'Reply…' });
          const send = async () => {
            const t = inp.value.trim(); if (!t) return;
            inp.value = '';   // a second press while this one is on its way finds nothing to send
            (c.replies = c.replies || []).push({ text: t, created: Date.now() / 1000 });
            await saveComments(); renderComments();
          };
          inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); send(); } });
          return el('div', { class: 'row reply-row' }, inp, el('button', { text: 'Reply', onclick: send }));
        })(),
        el('div', { class: 'row' },
          el('button', { class: 'link', text: c.resolved ? 'Reopen' : 'Resolve', onclick: async () => { c.resolved = !c.resolved; await saveComments(); renderPins(); renderComments(); } }),
          el('button', { class: 'link', text: 'Show', onclick: () => { const t = findNote(c); if (t) { select(t, true); t.scrollIntoView({ block: 'center' }); } else toast('That element is not on the page any more.'); } }),
          el('button', { class: 'link', text: 'Ask Claude', onclick: () => {
            const t = findNote(c); if (t) select(t, true);
            openChat(c.text);
          } }),
          el('div', { class: 'spacer' }),
          el('button', { class: 'link danger', text: 'Delete', onclick: async () => { S.comments = S.comments.filter(x => x.id !== c.id); await saveComments(); renderPins(); renderComments(); } }))));
    });
  }

  // ---- Edit: the selected element's look, changed visually. Changes show at once on the
  //      canvas; Apply writes them into the element's inline style (and src, alt or href) in the file, kept in History.
  S.ed = null;
  const ED_TEXT_TAGS = /^(H[1-6]|P|SPAN|A|LI|TD|TH|LABEL|BUTTON|B|STRONG|EM|I|SMALL|BLOCKQUOTE|FIGCAPTION|DT|DD)$/;
  function edWin() { return frame.contentWindow; }
  function edCS() { return S.ed && S.ed.el.isConnected ? edWin().getComputedStyle(S.ed.el) : null; }
  function edDirty() { return !!S.ed && (Object.keys(S.ed.changes).length > 0 || Object.keys(S.ed.attrs).length > 0); }
  function edBegin(n) {
    if (S.ed && S.ed.el === n) return;
    S.ed = n ? { el: n, orig: n.getAttribute('style'), origAttrs: {}, changes: {}, attrs: {}, place: null, seat: seatOf(n) } : null;
  }
  // The selection is moving on: keep or drop unsaved edits. False when the person stays with them. (It is asked once, whoever wants to know)
  let leaving = null;
  function edLeave() { return leaving || (leaving = edAsk().finally(() => { leaving = null; })); }
  async function edAsk() {
    if (await keptWaits()) return false;
    if (!edDirty()) return true;
    const keep = await askKeep('Save your edits?', 'You changed the look of <' + describe(S.ed.el) + '> and have not applied it. Apply the changes to the page?', 'Apply');
    if (keep === null) return false;
    if (keep) { if (await keptWaits()) return false; await edApply(); } else { S.kept = null; edDiscard(true); }   // (while the question was open, the page may have been read again)
    return !edDirty();
  }
  function edSet(prop, value) {
    if (!S.ed) { if (S.kept) S.kept.changes[prop] = value === null || value === '' ? null : String(value); return; }   // (the page is being read again: it comes back with the rest)
    edPlace();
    const el = S.ed.el;
    if (value === null || value === '') { S.ed.changes[prop] = null; el.style.removeProperty(prop); }
    else { S.ed.changes[prop] = String(value); el.style.setProperty(prop, String(value)); }
    refreshBoxes(); edStatus();
  }
  function edAttr(name, value) {
    if (!S.ed) { if (S.kept) S.kept.attrs[name] = value; return; }
    edPlace();
    if (!(name in S.ed.origAttrs)) S.ed.origAttrs[name] = S.ed.el.getAttribute(name);
    S.ed.attrs[name] = value;
    if (value === null) S.ed.el.removeAttribute(name); else S.ed.el.setAttribute(name, value);
    refreshBoxes(); edStatus();
  }
  function edDiscard(quiet) {
    S.drops = (S.drops || 0) + 1;   // an Apply that still waits for its turn has nothing to write any more
    if (S.kept && !quiet) { S.kept = null; if (!S.sel) renderEdit(); toast('Edits discarded'); return; }   // the page is being read again, and comes without them
    if (!S.ed) return;
    const el = S.ed.el;
    if (S.ed.orig === null) el.removeAttribute('style'); else el.setAttribute('style', S.ed.orig);
    Object.entries({ ...S.ed.origAttrs, ...S.ed.wrote }).forEach(([a, v]) => { if (v === null) el.removeAttribute(a); else el.setAttribute(a, v); });
    S.ed.changes = {}; S.ed.attrs = {};
    refreshBoxes();
    if (!quiet) { renderEdit(); toast('Edits discarded'); }
  }
  function edStatus() {
    const s = $('#edState'); if (!s) return;
    const n = Object.keys(S.ed ? S.ed.changes : {}).length + Object.keys(S.ed ? S.ed.attrs : {}).length;
    s.textContent = n ? n + ' change' + (n === 1 ? '' : 's') + ' shown, not applied' : 'No changes';
    $('#edApply').disabled = !n; $('#edDiscard').disabled = !n;
  }
  function parseStyle(s) {
    const out = [];
    let depth = 0, cur = '';
    for (const ch of (s || '')) {
      if (ch === '(') depth++; else if (ch === ')') depth--;
      if (ch === ';' && depth <= 0) { if (cur.trim()) out.push(cur); cur = ''; } else cur += ch;
    }
    if (cur.trim()) out.push(cur);
    return out.map(d => { const i = d.indexOf(':'); return i < 0 ? null : [d.slice(0, i).trim().toLowerCase(), d.slice(i + 1).trim()]; }).filter(Boolean);
  }
  // the element's place in the source: by its text, by template position, or as the n-th element of its tag
  function edLocate(src, n) {
    const texts = textNodesOf(n).map(x => x.data);
    let loc = texts.length ? locate(src, n, texts) : null;
    if (!loc && n.closest('[data-dc-tpl]')) loc = locate(src, n, null);
    if (loc) return loc;
    const tag = n.tagName.toLowerCase(), ix = indexSource(src);
    const starts = [];
    for (let k = 0; k < ix.toks.length; k++) { const t = ix.toks[k]; if (t.t === 'start' && t.name === tag && ix.end[k] >= 0) starts.push({ s: t.s, e: ix.toks[ix.end[k]].e, k }); }
    const doms = partsOf(n.ownerDocument, n.tagName), at = doms.length === starts.length ? starts[doms.indexOf(n)] : null;
    if (!at) return null;
    // The page has as many of its kind as the file, so it is the one in its place there. Unless a script made it: then its words are others, and nothing else says it is the same
    const open = src.slice(at.s, openTagEnd(src, at.s)), says = a => { const m = new RegExp('\\s' + a + '\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\'|([^\\s>]+))', 'i').exec(open); return m ? decode(m[1] || m[2] || m[3] || '') : ''; };
    // what the file can have there: a new address is not in it before it is applied, and the one that was written last may be
    const ed = S.ed && S.ed.el === n ? S.ed : { attrs: {} }, can = a => [a in ed.attrs ? ed.origAttrs[a] : n.getAttribute(a)].concat(ed.wrote && a in ed.wrote ? ed.wrote[a] : []);
    const alike = a => can(a).some(v => says(a) === (v || '')), there = segsIn(ix, src, at.k, ix.end[at.k]).map(x => norm(x.text)).filter(Boolean).join('\n');
    if (texts.map(norm).filter(Boolean).join('\n') === there) return there || (alike('id') && alike('src')) ? at : null;
    return (says('id') || says('class')) && alike('id') && alike('class') ? at : null;   // (a number that counts up)
  }
  function openTagEnd(src, s) {
    let q = null;
    for (let i = s; i < src.length; i++) { const c = src[i]; if (q) { if (c === q) q = null; } else if (c === '"' || c === "'") q = c; else if (c === '>') return i + 1; }
    return -1;
  }
  let applying = null;
  const edPart = () => { const now = S.ed || S.kept; return now && (now.of || now); };   // the part, also when the page has been read again
  // What is written is what was shown when Apply was pressed, not what is changed by the time its turn comes: it waits until the one before
  // is written. A double click is one
  function edApply() {
    const now = S.ed || S.kept, part = edPart(), want = now && { ch: { ...now.changes }, at: { ...now.attrs }, drops: S.drops }, what = JSON.stringify(want), before = applying;
    if (before && before.part === part && before.what === what) return before.done;
    const me = applying = { part, what }, turn = () => (edPart() === part ? edWrite(want) : undefined);   // (unless another part is at hand by then)
    return me.done = (before ? before.done.then(turn, turn) : edWrite(want)).finally(() => { if (applying === me) applying = null; });
  }
  async function edWrite(want) {
    if (S.kept && await keptWaits()) return;   // the page is being read again: as soon as the change is back
    if (!edDirty() || S.drops !== want.drops) return;
    const left = (all, of) => Object.fromEntries(Object.entries(of).filter(([k]) => k in all));   // (the one before has written some of it)
    const project = S.project, path = S.path, ed = S.ed, el = ed.el, ch = left(ed.changes, want.ch), at = left(ed.attrs, want.at);
    if (!Object.keys(ch).length && !Object.keys(at).length) return;
    const vals = Object.values(ch).concat(Object.values(at)).filter(v => v != null);
    const mine = e => e && (e === ed || e.of === (ed.of || ed));   // this change, also when the page has been read again
    if (vals.some(v => /\{\{|\}\}|"/.test(v) && !/^[^"]*$/.test(v.replace(/"/g, '')))) { toast('A value contains characters the file cannot hold; use Apply via Claude.', true); return; }
    try {
      const cur = await api('file?' + qs({ project, path }));
      if (S.ed !== ed) return S.project === project && S.path === path && (mine(S.ed) || mine(S.kept)) ? edWrite(want) : undefined;   // the page was read again meanwhile. Or the change was dropped
      if (S.drops !== want.drops) return;
      const src = cur.content, was = ed.place;
      let loc = null;
      if (was && was.src !== null && was.s >= 0 && was.src !== src) {   // the file was changed, and the page is not read again yet
        const s = follow(was.src, src, was.s, was.e);
        if (s < 0) throw new Error('the page was changed there a moment ago');
        loc = { s };
      } else loc = edLocate(src, el);
      if (!loc) throw new Error('this element was not found once in the source (it may be made by a script or a template)');
      const te = openTagEnd(src, loc.s);
      let tag = src.slice(loc.s, te);
      if (/\{\{/.test(tag)) throw new Error('this element\'s attributes come from data, not from the page');
      const sm = tag.match(/\sstyle\s*=\s*("([^"]*)"|'([^']*)')/i);
      const decls = parseStyle(sm ? (sm[2] != null ? sm[2] : sm[3]) : '');
      Object.keys(ch).forEach(p => {
        const i = decls.findIndex(d => d[0] === p);
        if (ch[p] == null) { if (i >= 0) decls.splice(i, 1); }
        else if (i >= 0) decls[i][1] = ch[p]; else decls.push([p, ch[p]]);
      });
      const styleText = decls.map(d => d[0] + ': ' + d[1].replace(/"/g, "'") + ';').join(' ');
      tag = setAttr(tag, 'style', styleText ? styleText : null);
      Object.keys(at).forEach(a => { tag = setAttr(tag, a, at[a]); });
      const out = src.slice(0, loc.s) + tag + src.slice(te);
      const r = await api('file', { project, path, content: out, label: 'Edit: <' + el.tagName.toLowerCase() + '> ' + Object.keys(ch).concat(Object.keys(at)).slice(0, 4).join(', '), baseMtime: cur.mtime });
      if (S.project !== project || S.path !== path) return;
      S.mtime = String(r.mtime); S.source = out; renderCode(); if (S.rightTab === 'history') renderHistory();
      // What is in the file now is no change any more, but what was changed while it was written is. The page may have been read again meanwhile, or be about to
      const now = mine(S.ed) ? S.ed : mine(S.kept) ? S.kept : null;
      const rest = (all, done) => Object.fromEntries(Object.entries(all).filter(([k, v]) => v !== done[k]));
      if (now) { now.changes = rest(now.changes, ch); now.attrs = rest(now.attrs, at); now.wrote = { ...now.wrote, ...at }; }
      if (now && now === S.kept && !Object.keys(now.changes).length && !Object.keys(now.attrs).length && !(now.field && now.field.more)) S.kept = null;
      if (S.ed === ed) { ed.orig = el.getAttribute('style'); ed.place = null; S.pendingSel = selKey(el); }
      toast('Edits applied to the page');
      reloadSoon(project, path);
    } catch (e) {
      const ask = await askConfirm('Apply via Claude', 'The studio could not write this change itself: ' + e.message + '. Ask Claude to make it?', 'Ask Claude');
      if (ask) edViaClaude();
    }
  }
  function edViaClaude() {
    if (!S.ed) return;
    const lines = Object.entries(S.ed.changes).map(([p, v]) => '- ' + p + ': ' + (v == null ? '(remove it)' : v))
      .concat(Object.entries(S.ed.attrs).map(([a, v]) => '- attribute ' + a + ': ' + (v == null ? '(remove it)' : v)));
    select(S.ed.el, true);
    openChat('Change the selected element\'s look as follows, keeping the brand rules:\n' + lines.join('\n'), { page: true });
  }
  async function edStructure(op) {   // duplicate or delete the selected element in the source
    if (!S.ed) return;
    const el = S.ed.el, project = S.project, path = S.path;
    if (op !== 'delete' && !(await edLeave())) return;   // a copy is made of what is in the file
    if (op === 'delete' && !(await askConfirm('Delete element', 'Delete <' + describe(el) + '> from the page? History keeps the version before.', 'Delete'))) return;
    try {
      const cur = await api('file?' + qs({ project, path }));
      const loc = edLocate(cur.content, el);
      if (!loc) throw new Error('this element was not found once in the source');
      const src = cur.content, block = src.slice(loc.s, loc.e);
      const indent = (src.slice(0, loc.s).match(/[ \t]*$/) || [''])[0];
      const INSERTS = { text: '<p style="margin: 12px 0; font-family: var(--font-sans); font-size: 16px; color: var(--gray-dark);">New text.</p>', box: '<div style="width: 200px; height: 120px; background: var(--ecru, #e3dccd); border-radius: 6px;"></div>',
        image: '<img src="" alt="" style="display: block; width: 320px; height: 200px; object-fit: cover; background: var(--ecru, #e3dccd);">', divider: '<hr style="border: 0; border-top: 1px solid var(--gray-border, #d9dcdd); margin: 16px 0;">' };
      const out = op === 'duplicate' ? src.slice(0, loc.e) + '\n' + indent + block + src.slice(loc.e)
        : INSERTS[op] ? src.slice(0, loc.e) + '\n' + indent + INSERTS[op] + src.slice(loc.e)
        : src.slice(0, loc.s).replace(/[ \t]*$/, '') + src.slice(loc.e).replace(/^[ \t]*\r?\n/, '');
      const r = await api('file', { project, path, content: out, label: (op === 'duplicate' ? 'Duplicate' : op === 'delete' ? 'Delete' : 'Insert ' + op + ' after') + ' <' + el.tagName.toLowerCase() + '>', baseMtime: cur.mtime });
      S.mtime = String(r.mtime); S.source = out; renderCode();
      S.ed = null; if (op === 'delete') S.sel = null; else S.pendingSel = selKey(el);
      toast(op === 'duplicate' ? 'Element duplicated' : op === 'delete' ? 'Element deleted' : 'Inserted a new ' + op + ' after it'); reloadSoon(project, path);
    } catch (e) { toast((op === 'duplicate' ? 'Duplicate' : 'Delete') + ' failed: ' + e.message, true); }
  }
  // tokens of the design system: colors and fonts defined on :root (written as var(--name), not raw values)
  function edTokens() {
    const out = { colors: [], fonts: [] };
    try {
      const cs = edWin().getComputedStyle(edWin().document.documentElement);
      for (let i = 0; i < cs.length; i++) {
        const name = cs[i]; if (!name.startsWith('--') || name.startsWith('--studio-')) continue;   // (the studio's own names are never a page's colors)
        const v = cs.getPropertyValue(name).trim();
        if (/^#[0-9a-f]{3,8}$/i.test(v) || /^rgba?\(/i.test(v)) { if (!out.colors.some(c => c[1].toLowerCase() === v.toLowerCase())) out.colors.push([name, v]); }
        else if (/^--font/.test(name)) out.fonts.push([name, v]);
      }
    } catch (e) { /* no page */ }
    return out;
  }
  const toHex6 = c => {
    const s = String(c).trim();
    const h = s.match(/^#([0-9a-f]{3}|[0-9a-f]{6})([0-9a-f]{2})?$/i);   // #rgb, #rrggbb, #rrggbbaa
    if (h) return '#' + (h[1].length === 3 ? h[1].split('').map(x => x + x).join('') : h[1]).toLowerCase();
    const m = s.match(/\d+(\.\d+)?/g); if (!m || m.length < 3) return '#000000';
    return '#' + m.slice(0, 3).map(x => Math.min(255, Math.round(+x)).toString(16).padStart(2, '0')).join('');
  };
  function renderEdit() {
    const pane = $('#pane-edit');
    if (S.rightTab !== 'edit') return;
    if (needPage(pane)) return;
    pane.innerHTML = '';
    if (S.previewing) { pane.append(el('p', { class: 'muted', text: 'This is an earlier version (read only).' })); return; }
    if (!S.sel || !S.sel.isConnected) {
      pane.append(el('p', { class: 'muted', text: 'Select an element on the page (Select mode, V) to change its look: type, color, size, spacing, layout, border, effects.' }),
        el('button', { text: 'Select an element', onclick: () => setMode('select') }));
      return;
    }
    edBegin(S.sel);
    const n = S.ed.el, cs = edCS(), tok = edTokens();
    const val = p => (p in S.ed.changes ? S.ed.changes[p] : null);
    const shown = p => (val(p) != null ? val(p) : cs.getPropertyValue(p));
    const px = p => { const v = parseFloat(shown(p)); return isNaN(v) ? '' : Math.round(v * 100) / 100; };
    const unset = p => el('button', { class: 'link ed-x', text: '×', title: 'Unset ' + p + ' (use the page\'s styles)', onclick: () => { edSet(p, null); renderEdit(); } });
    const row = (label, ...ctl) => el('div', { class: 'ed-row' }, el('label', { text: label }), el('div', { class: 'ed-ctl' }, ...ctl));
    const num = (p, unit, opts) => {
      opts = opts || {};
      const i = el('input', { type: 'number', step: opts.step || 1, min: opts.min, max: opts.max, value: px(p), title: p });
      i.oninput = () => edSet(p, i.value === '' ? null : i.value + (unit || ''));
      return el('span', { class: 'ed-num' }, i, unit ? el('span', { class: 'u', text: unit }) : null, n.style.getPropertyValue(p) || val(p) ? unset(p) : null);
    };
    const pick = (p, options) => {
      const s = el('select', { title: p }, options.map(o => el('option', { value: o[0], text: o[1] })));
      const cur = shown(p).trim();
      if (!options.some(o => o[0] === cur)) s.prepend(el('option', { value: cur, text: cur || '(page)' }));
      s.value = cur; s.onchange = () => edSet(p, s.value);
      return s;
    };
    const seg = (p, options) => el('div', { class: 'seg ed-seg' }, options.map(([v, label, title]) => el('button', { class: shown(p).trim() === v ? 'on' : '', text: label, title: title || v, onclick: () => { edSet(p, v); renderEdit(); } })));
    const color = p => {
      const raw = shown(p).trim(), c = /^var\(/.test(raw) ? cs.getPropertyValue(p).trim() : raw;   // (a name of the page's own means nothing out here)
      const isNone = /^(transparent|rgba\([^)]*,\s*0\))$/.test(c);
      const hex = toHex6(c), chosen = val(p);
      const tokName = (chosen && (chosen.match(/^var\((--[\w-]+)\)$/) || [])[1]) || ((tok.colors.find(([, v]) => !isNone && toHex6(v) === hex && !/rgba\([^)]*,\s*0(\.\d+)?\)/.test(v)) || [])[0]);
      const inp = el('input', { type: 'color', value: hex, title: 'Choose any color' });
      const chip = el('label', { class: 'ed-chip' + (isNone ? ' none' : ''), title: p }, el('span', { style: { background: isNone ? '' : c } }), inp);
      inp.oninput = () => { edSet(p, inp.value); chip.firstChild.style.background = inp.value; chip.classList.remove('none'); txt.textContent = inp.value.toUpperCase(); };
      const txt = el('span', { class: 'ed-cval', text: isNone ? 'None' : tokName ? tokName.replace(/^--/, '') : hex.toUpperCase(), title: c });
      const swatches = el('div', { class: 'ed-swatches' }, tok.colors.slice(0, 20).map(([name, v]) => el('button', { class: 'sw' + (tokName === name ? ' on' : ''), title: name.replace(/^--/, '') + '  ' + v, style: { background: v }, onclick: () => { edSet(p, 'var(' + name + ')'); renderEdit(); } })));
      const drop = window.EyeDropper ? el('button', { class: 'ed-ico', title: 'Pick a color from the screen', 'aria-label': 'Pick a color from the screen', onclick: async () => {
        try { const r = await new window.EyeDropper().open(); edSet(p, r.sRGBHex); renderEdit(); } catch (e) { /* cancelled */ }
      } }, ico('eyedrop', 14)) : null;
      return el('div', { class: 'ed-color' }, el('div', { class: 'ed-crow' }, chip, txt, el('div', { class: 'spacer' }), drop,
        isNone ? null : el('button', { class: 'ed-ico', title: 'No color (transparent)', 'aria-label': 'No color (transparent)', onclick: () => { edSet(p, 'transparent'); renderEdit(); } }, ico('nocolor', 14)),
        n.style.getPropertyValue(p) || val(p) ? unset(p) : null), tok.colors.length ? swatches : null);
    };
    const sec = (title, ...body) => { const d = el('details', { class: 'ed-sec', open: true }, el('summary', { text: title }), ...body); return d; };
    const hasText = textNodesOf(n).some(t => t.data.trim()) || ED_TEXT_TAGS.test(n.tagName);
    pane.append(el('div', { class: 'ed-head' },
      el('div', { class: 'row' }, el('b', { text: '<' + describe(n) + '>' }), el('div', { class: 'spacer' }),
        el('button', { class: 'link', text: 'Up one level', disabled: !n.parentElement || n.parentElement.tagName === 'BODY', onclick: () => { if (n.parentElement) select(n.parentElement, true); renderEdit(); } }),
        el('button', { class: 'link', text: 'Clear', onclick: () => { clearSel(); renderEdit(); } })),
      el('div', { class: 'row' }, el('span', { id: 'edState', class: 'small muted' }), el('div', { class: 'spacer' }),
        el('button', { id: 'edDiscard', text: 'Discard', onclick: () => edDiscard() }),
        el('button', { id: 'edApply', class: 'primary', text: 'Apply', title: 'Write the changes into the page (kept in History)', onclick: edApply }))));
    if (hasText) {
      const first = f => String(f).split(',')[0].replace(/["']/g, '').trim();
      const curFam = first(cs.fontFamily);
      const fonts = tok.fonts.map(([name, v]) => ['var(' + name + ')', first(v) + '  ·  ' + name.replace(/^--(font-)?/, '')]);
      const match = val('font-family') || (fonts.find(o => first(o[1].split('  ·  ')[0]) === curFam) || [])[0];
      if (!match) fonts.unshift(['', curFam || '(page font)']);
      const fsel = el('select', { title: 'font-family: ' + cs.fontFamily }, fonts.map(o => el('option', { value: o[0], text: o[1] })));
      fsel.value = match || ''; fsel.onchange = () => fsel.value && edSet('font-family', fsel.value);
      pane.append(sec('Type',
        row('Font', fsel),
        row('Weight', pick('font-weight', [['300', 'Light 300'], ['400', 'Regular 400'], ['500', 'Medium 500'], ['600', 'Semibold 600'], ['700', 'Bold 700']])),
        row('Size', num('font-size', 'px', { min: 4 })), row('Line height', num('line-height', 'px', { step: 0.5 })), row('Letter spacing', num('letter-spacing', 'px', { step: 0.1 })),
        row('Align', seg('text-align', [['left', 'L'], ['center', 'C'], ['right', 'R'], ['justify', 'J']])),
        row('Style', seg('font-style', [['normal', 'Normal'], ['italic', 'Italic']])),
        row('Case', seg('text-transform', [['none', 'Aa', 'as written'], ['uppercase', 'AA', 'capitals'], ['lowercase', 'aa', 'lower case'], ['capitalize', 'Ab', 'each word capitalized']])),
        row('Decoration', seg('text-decoration-line', [['none', 'None'], ['underline', 'Underline'], ['line-through', 'Strike']])),
        row('Color', color('color'))));
    }
    const grad = (() => {
      const gi = shown('background-image').trim();
      const gm = gi.match(/^linear-gradient\((?:(-?[\d.]+)deg,\s*)?(rgba?\([^)]*\)|#[0-9a-f]+)[^,]*,\s*(rgba?\([^)]*\)|#[0-9a-f]+)/i);
      if (!gm) return el('button', { class: 'ed-add', text: '+ Add gradient', disabled: /url\(/.test(gi), title: /url\(/.test(gi) ? 'This element has a background picture' : 'A two-color linear gradient over the background', onclick: () => { edSet('background-image', 'linear-gradient(180deg, #ffffff, ' + toHex6(cs.backgroundColor === 'rgba(0, 0, 0, 0)' ? '#e3dccd' : cs.backgroundColor) + ')'); renderEdit(); } });
      const a = el('input', { type: 'number', value: gm[1] != null ? Math.round(+gm[1]) : 180, min: 0, max: 360, title: 'angle' });
      const c1 = el('input', { type: 'color', value: toHex6(gm[2]) }), c2 = el('input', { type: 'color', value: toHex6(gm[3]) });
      const go = () => { [c1, c2].forEach(c => { if (c.previousSibling) c.previousSibling.style.background = c.value; }); edSet('background-image', 'linear-gradient(' + a.value + 'deg, ' + c1.value + ', ' + c2.value + ')'); };
      [a, c1, c2].forEach(x => { x.oninput = go; });
      return el('div', { class: 'ed-crow' }, el('span', { class: 'ed-num' }, a, el('span', { class: 'u', text: '°' })),
        el('label', { class: 'ed-chip', title: 'From' }, el('span', { style: { background: gm[2] } }), c1), el('label', { class: 'ed-chip', title: 'To' }, el('span', { style: { background: gm[3] } }), c2),
        el('div', { class: 'spacer' }), el('button', { class: 'ed-ico', title: 'Remove the gradient', 'aria-label': 'Remove the gradient', onclick: () => { edSet('background-image', 'none'); renderEdit(); } }, ico('minus', 14)));
    })();
    pane.append(sec('Fill', row('Background', color('background-color')), row('Gradient', grad)));
    const sizeMode = p => {
      const v = shown(p).trim(), inline = (val(p) || n.style.getPropertyValue(p) || '').trim();
      const mode = inline === '100%' ? 'fill' : inline === 'auto' || !inline ? 'hug' : 'fixed';
      return el('div', { class: 'ed-crow' }, el('div', { class: 'seg ed-seg fit' },
        [['hug', 'Hug', 'auto: fits its content'], ['fixed', 'Fixed', 'a set size in px'], ['fill', 'Fill', '100% of its container']].map(([m, label, title]) => el('button', { class: mode === m ? 'on' : '', text: label, title, onclick: () => {
          edSet(p, m === 'hug' ? 'auto' : m === 'fill' ? '100%' : Math.round(parseFloat(v) || 100) + 'px'); renderEdit();
        } }))), mode === 'fixed' ? num(p, 'px', { min: 0 }) : el('span', { class: 'u nowrap', text: Math.round(parseFloat(v) || 0) + ' px' }));
    };
    pane.append(sec('Size', row('Width', sizeMode('width')), row('Height', sizeMode('height'))));
    const disp = shown('display').trim();
    const layout = [row('Display', pick('display', [['block', 'Block'], ['flex', 'Flex (auto layout)'], ['grid', 'Grid'], ['inline-block', 'Inline block'], ['inline', 'Inline'], ['none', 'Hidden']]))];
    if (/flex/.test(disp)) layout.push(
      row('Direction', seg('flex-direction', [['row', '→ Row'], ['column', '↓ Column']])),
      row('Wrap', seg('flex-wrap', [['nowrap', 'No wrap'], ['wrap', 'Wrap']])),
      row('Gap', num('gap', 'px', { min: 0 })),
      row('Align', pick('align-items', [['stretch', 'Stretch'], ['flex-start', 'Start'], ['center', 'Center'], ['flex-end', 'End'], ['baseline', 'Baseline']])),
      row('Justify', pick('justify-content', [['flex-start', 'Start'], ['center', 'Center'], ['flex-end', 'End'], ['space-between', 'Space between'], ['space-around', 'Space around']])));
    if (/grid/.test(disp)) layout.push(row('Gap', num('gap', 'px', { min: 0 })));
    const par = n.parentElement && edWin().getComputedStyle(n.parentElement).display;
    if (/flex/.test(par || '')) layout.push(row('Grow', num('flex-grow', '', { min: 0 })), row('Align self', pick('align-self', [['auto', 'Auto'], ['flex-start', 'Start'], ['center', 'Center'], ['flex-end', 'End'], ['stretch', 'Stretch']])));
    pane.append(sec('Layout', ...layout));
    const sides = base => el('div', { class: 'ed-sides' }, ['top', 'right', 'bottom', 'left'].map(s => el('span', { title: base + '-' + s }, el('span', { class: 'u', text: s[0].toUpperCase() }), num(base + '-' + s, 'px'))));
    pane.append(sec('Spacing', row('Padding', sides('padding')), row('Margin', sides('margin'))));
    const pos = shown('position').trim();
    const posBody = [row('Position', pick('position', [['static', 'In flow'], ['relative', 'Relative (nudged from its place)'], ['absolute', 'Absolute (in its positioned parent)'], ['fixed', 'Fixed (to the window)'], ['sticky', 'Sticky (while scrolling)']]))];
    if (pos !== 'static') posBody.push(row('Offsets', el('div', { class: 'ed-sides' }, ['top', 'right', 'bottom', 'left'].map(s => el('span', { title: s }, el('span', { class: 'u', text: s[0].toUpperCase() }), num(s, 'px'))))), row('Layer', num('z-index', '')));
    posBody.push(row('Overflow', seg('overflow', [['visible', 'Visible'], ['hidden', 'Hidden', 'clip what runs past'], ['auto', 'Scroll']])));
    pane.append(sec('Position', ...posBody));
    const noBorder = ['top', 'right', 'bottom', 'left'].every(s => cs.getPropertyValue('border-' + s + '-style') === 'none' || parseFloat(cs.getPropertyValue('border-' + s + '-width')) === 0) && !val('border-style') && !val('border-width');
    pane.append(sec('Border', ...(noBorder ? [row('', el('button', { class: 'ed-add', text: '+ Add border', onclick: () => { edSet('border-width', '1px'); edSet('border-style', 'solid'); edSet('border-color', tok.colors.some(([nm]) => nm === '--gray-border') ? 'var(--gray-border)' : '#d9dcdd'); renderEdit(); } }))] : [
      row('Width', num('border-width', 'px', { min: 0 })),
      row('Style', seg('border-style', [['none', 'None'], ['solid', 'Solid'], ['dashed', 'Dashed'], ['dotted', 'Dotted']])),
      row('Color', color('border-color'))]),
      row('Radius', num('border-radius', 'px', { min: 0 }))));
    const shadow = (() => {
      const bs = (shown('box-shadow') || 'none').trim();
      if (bs === 'none') return el('button', { class: 'ed-add', text: '+ Add shadow', onclick: () => { edSet('box-shadow', '0px 8px 24px 0px rgba(0, 0, 0, 0.18)'); renderEdit(); } });
      const first = bs.split(/,(?![^(]*\))/)[0];
      const cm = first.match(/rgba?\(([^)]*)\)/), rgbParts = cm ? cm[1].split(',').map(x => parseFloat(x)) : [0, 0, 0, 1];
      const parts = first.replace(/rgba?\([^)]*\)/, '').match(/-?\d+(\.\d+)?px/g) || [];
      const f = (i, label) => { const inp = el('input', { type: 'number', value: parts[i] ? parseFloat(parts[i]) : 0, title: label }); return [inp, el('label', { class: 'ed-pre' }, el('span', { class: 'u', text: label }), inp)]; };
      const [x, xl] = f(0, 'X'), [y, yl] = f(1, 'Y'), [b, bl] = f(2, 'Blur'), [s, sl] = f(3, 'Spread');
      const c = el('input', { type: 'color', value: toHex6('rgb(' + rgbParts.slice(0, 3).join(',') + ')') });
      const o = el('input', { type: 'number', value: Math.round((rgbParts[3] != null ? rgbParts[3] : 1) * 100), min: 0, max: 100, title: 'opacity %' });
      const ins = el('input', { type: 'checkbox', checked: /\binset\b/.test(first) });
      const chip = el('label', { class: 'ed-chip', title: 'Shadow color' }, el('span', { style: { background: c.value } }), c);
      const go = () => { const h = c.value; chip.firstChild.style.background = h; const rgb = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)).join(', '); edSet('box-shadow', (ins.checked ? 'inset ' : '') + x.value + 'px ' + y.value + 'px ' + b.value + 'px ' + s.value + 'px rgba(' + rgb + ', ' + (o.value / 100) + ')'); };
      [x, y, b, s, c, o].forEach(i => { i.oninput = go; }); ins.onchange = go;
      return el('div', { class: 'ed-shadow' }, el('div', { class: 'ed-grid4' }, xl, yl, bl, sl),
        el('div', { class: 'ed-crow' }, chip, el('span', { class: 'ed-num' }, o, el('span', { class: 'u', text: '%' })), el('label', { class: 'small ed-check' }, ins, 'Inset'),
          el('div', { class: 'spacer' }), el('button', { class: 'ed-ico', title: 'Remove the shadow', 'aria-label': 'Remove the shadow', onclick: () => { edSet('box-shadow', 'none'); renderEdit(); } }, ico('minus', 14))));
    })();
    const opv = Math.round(parseFloat(shown('opacity') || '1') * 100);
    const op = el('input', { type: 'range', min: 0, max: 100, value: opv });
    const opn = el('input', { type: 'number', min: 0, max: 100, value: opv, title: 'opacity %' });
    op.oninput = () => { opn.value = op.value; edSet('opacity', String(op.value / 100)); };
    opn.oninput = () => { op.value = opn.value; edSet('opacity', String(Math.max(0, Math.min(100, +opn.value)) / 100)); };
    const blur = el('input', { type: 'number', min: 0, value: (String(shown('filter')).match(/blur\(([\d.]+)px\)/) || [0, 0])[1] });
    blur.oninput = () => edSet('filter', +blur.value ? 'blur(' + blur.value + 'px)' : 'none');
    pane.append(sec('Effects', row('Opacity', el('div', { class: 'ed-range' }, op, el('span', { class: 'ed-num' }, opn, el('span', { class: 'u', text: '%' })))), row('Shadow', shadow),
      row('Blur', el('span', { class: 'ed-num' }, blur, el('span', { class: 'u', text: 'px' })))));
    if (n.tagName === 'IMG') {
      const src = el('input', { type: 'text', value: n.getAttribute('src') || '' });
      src.onchange = () => edAttr('src', src.value);
      const files = el('select', {}, el('option', { value: '', text: 'Choose a project image…' }));
      (S.files || []).filter(f => /\.(png|jpe?g|gif|webp|svg)$/i.test(f.path)).slice(0, 300).forEach(f => files.append(el('option', { value: f.path, text: f.path })));
      files.onchange = () => { if (!files.value) return; const rel = relPath(S.path, files.value); src.value = rel; edAttr('src', rel); };
      const alt = el('input', { type: 'text', value: n.getAttribute('alt') || '', placeholder: 'What the image shows' });
      alt.onchange = () => edAttr('alt', alt.value);
      pane.append(sec('Image', row('Source', src), row('', files), row('Alt text', alt), row('Fit', seg('object-fit', [['cover', 'Cover'], ['contain', 'Contain'], ['fill', 'Stretch']]))));
    }
    const link = n.closest('a');
    if (link) {
      const href = el('input', { type: 'text', value: link.getAttribute('href') || '', placeholder: 'https://…' });
      href.onchange = async () => {   // the address belongs to the link around the words: what is changed on the words comes first
        const to = href.value, on = S.ed && S.ed.el, link = on && on.closest('a');   // (as it is now: a script may have drawn it anew)
        if (!link) return;
        if (link !== on) {
          if (edDirty() && !(await edLeave())) { href.value = link.getAttribute('href') || ''; return; }
          if (!link.isConnected || link.ownerDocument !== frame.contentDocument) return;
          S.ed = null; edBegin(link);
        }
        edAttr('href', to);
        if (link === on) return;
        const go = () => { if (S.ed && S.ed.el === link) select(link, true); };   // draws this tab anew: not under a button that is being pressed (Apply)
        if ($('#pane-edit button:active')) document.addEventListener('pointerup', () => setTimeout(go), { once: true }); else go();
      };
      pane.append(sec('Link', row('Address', href)));
    }
    pane.append(el('div', { class: 'ed-actions row' },
      el('button', { text: 'Duplicate element', onclick: () => edStructure('duplicate') }),
      (() => { const s = el('select', { title: 'Insert a new element after the selected one' }, [['', 'Insert after…'], ['text', 'Text'], ['image', 'Image'], ['box', 'Box'], ['divider', 'Divider']].map(([v, l]) => el('option', { value: v, text: l }))); s.onchange = () => { const what = s.value; s.value = ''; if (what) edStructure(what); }; return s; })(),
      el('button', { class: 'danger', text: 'Delete element', onclick: () => edStructure('delete') }),
      el('div', { class: 'spacer' }),
      el('button', { text: 'Apply via Claude', title: 'Ask Claude to make these changes (when the studio cannot write them itself, or to keep the brand rules)', onclick: edViaClaude })));
    edStatus();
  }
  // a path from one file to another, for an image src
  function relPath(fromFile, toFile) {
    const a = fromFile.split('/').slice(0, -1), b = toFile.split('/');
    let i = 0; while (i < a.length && i < b.length - 1 && a[i] === b[i]) i++;
    return '../'.repeat(a.length - i) + b.slice(i).join('/');
  }

  // ---- Drawing: Markup on the page and the Sketch pad share it (pen, line, arrow, box, oval, note; colors; undo)
  // the pens: names in studio.css that look the same in both themes, so a mark shows on a light page and on a dark one
  const PEN_COLORS = [['--ui-pen-1', 'Magenta'], ['--ui-pen-2', 'Blue'], ['--ui-pen-3', 'Amber'], ['--ui-pen-4', 'Green'], ['--ui-paper-ink', 'Ink']];
  class Draw {
    constructor(canvas, opts) {
      this.c = canvas; this.g = canvas.getContext('2d'); this.items = []; this.tool = 'pen'; this.color = themeColor('--ui-pen-1'); this.width = 3;
      this.bg = (opts && opts.bg) || null; this.onchange = (opts && opts.onchange) || (() => {});
      this.cur = null;
      const pt = e => { const r = this.c.getBoundingClientRect(); return [(e.clientX - r.left) * this.c.width / r.width, (e.clientY - r.top) * this.c.height / r.height]; };
      canvas.addEventListener('pointerdown', async e => {
        if (e.button !== 0) return;
        const p = pt(e);
        if (this.tool === 'note') {
          const text = await askText('Note', '', 'Add', null, 'A short note to pin on the drawing.');
          if (text) { this.items.push({ t: 'note', x: p[0], y: p[1], text, color: this.color }); this.render(); this.onchange(); }
          return;
        }
        canvas.setPointerCapture(e.pointerId);
        this.cur = { t: this.tool, color: this.color, w: this.width, pts: [p], a: p, b: p };
        this.items.push(this.cur);
      });
      canvas.addEventListener('pointermove', e => {
        if (!this.cur) return;
        const p = pt(e);
        if (this.cur.t === 'pen') this.cur.pts.push(p); else this.cur.b = p;
        this.render();
      });
      canvas.addEventListener('pointerup', () => { if (this.cur) { this.cur = null; this.onchange(); } });
    }
    undo() { this.items.pop(); this.render(); this.onchange(); }
    clear() { this.items = []; this.render(); this.onchange(); }
    render(g, k) {
      g = g || this.g; k = k || 1;
      g.save(); g.setTransform(k, 0, 0, k, 0, 0);
      g.clearRect(0, 0, this.c.width, this.c.height);
      if (this.bg) { g.fillStyle = this.bg; g.fillRect(0, 0, this.c.width, this.c.height); }
      for (const it of this.items) Draw.paint(g, it);
      g.restore();
    }
    static paint(g, it) {
      g.strokeStyle = it.color; g.fillStyle = it.color; g.lineWidth = it.w || 3; g.lineCap = 'round'; g.lineJoin = 'round';
      const [ax, ay] = it.a || [0, 0], [bx, by] = it.b || [0, 0];
      if (it.t === 'pen') { g.beginPath(); it.pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]))); g.stroke(); }
      else if (it.t === 'line' || it.t === 'arrow') {
        g.beginPath(); g.moveTo(ax, ay); g.lineTo(bx, by); g.stroke();
        if (it.t === 'arrow') {
          const ang = Math.atan2(by - ay, bx - ax), L = 10 + (it.w || 3) * 3;
          g.beginPath(); g.moveTo(bx, by); g.lineTo(bx - L * Math.cos(ang - 0.45), by - L * Math.sin(ang - 0.45)); g.lineTo(bx - L * Math.cos(ang + 0.45), by - L * Math.sin(ang + 0.45)); g.closePath(); g.fill();
        }
      } else if (it.t === 'rect') { g.strokeRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay)); }
      else if (it.t === 'oval') { g.beginPath(); g.ellipse((ax + bx) / 2, (ay + by) / 2, Math.abs(bx - ax) / 2 || 1, Math.abs(by - ay) / 2 || 1, 0, 0, Math.PI * 2); g.stroke(); }
      else if (it.t === 'note') {
        g.font = '600 16px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif';
        const lines = String(it.text).split('\n'), w = Math.max(...lines.map(l => g.measureText(l).width)) + 20, h = lines.length * 20 + 14;
        g.fillStyle = themeColor('--ui-paper'); g.strokeStyle = it.color; g.lineWidth = 2;
        g.beginPath(); g.rect(it.x, it.y, w, h); g.fill(); g.stroke();
        g.fillStyle = themeColor('--ui-paper-ink'); lines.forEach((l, i) => g.fillText(l, it.x + 10, it.y + 24 + i * 20));
      }
    }
  }
  function drawToolbar(d, extra) {
    const tools = [['pen', 'pencil', 'Pen'], ['line', 'line', 'Line'], ['arrow', 'arrow', 'Arrow'], ['rect', 'box', 'Box'], ['oval', 'oval', 'Oval'], ['note', 'note', 'Note']];
    const bar = el('div', { class: 'draw-bar' });
    const seg = el('div', { class: 'seg' }, tools.map(([t, g, title]) => el('button', { class: d.tool === t ? 'on' : '', title, 'aria-label': title, onclick: e => { d.tool = t; [...seg.children].forEach(b => b.classList.toggle('on', b === e.currentTarget)); } }, ico(g, 15))));
    const colors = el('div', { class: 'draw-colors' }, PEN_COLORS.map(([name, label]) => { const c = themeColor(name); return el('button', { class: 'sw' + (d.color === c ? ' on' : ''), style: { background: c }, title: label, 'aria-label': label,
      onclick: e => { d.color = c; [...colors.children].forEach(b => b.classList.toggle('on', b === e.currentTarget)); } }); }));
    const w = el('select', { title: 'Line width' }, [2, 3, 5, 8].map(v => el('option', { value: v, text: v + ' px', selected: v === d.width })));
    w.onchange = () => { d.width = +w.value; };
    bar.append(seg, colors, w, el('button', { text: 'Undo', onclick: () => d.undo() }), el('button', { text: 'Clear', onclick: () => d.clear() }), ...(extra || []));
    return bar;
  }

  // Markup: draw on the page as it shows, then send the picture to Claude with a note
  S.markup = null;
  function startMarkup() {
    if (!S.path || !isHtml(S.path)) { toast('Open a page to mark it up.'); return; }
    if (S.markup) return;
    const w = parseFloat(frame.style.width), h = parseFloat(frame.style.height);
    const cv = el('canvas', { id: 'markupCanvas', width: w, height: h, style: { position: 'absolute', left: 0, top: 0, width: w + 'px', height: h + 'px', cursor: 'crosshair', zIndex: 5, touchAction: 'none' } });
    $('#frameWrap').append(cv);
    const d = new Draw(cv);
    const bar = drawToolbar(d, [el('span', { class: 'mk-hint', text: 'Draw on the page, then send the picture with a note.' }), el('div', { class: 'spacer' }),
      el('button', { text: 'Done', title: 'Stop marking up (the drawing is dropped)', onclick: () => endMarkup() }),   // (not endMarkup itself: it would be given the click as its argument, and Markup would stay the chosen tool)
      el('button', { class: 'primary', text: 'Ask Claude…', onclick: () => sendMarkup(d) })]);
    bar.id = 'markupBar';
    bar.prepend(el('span', { class: 'mk-label', text: 'Markup' }));
    $('#stage').before(bar);   // above the page, under the bar of the canvas
    S.markup = { cv, d, bar };
  }
  function endMarkup(fromMode) {
    if (!S.markup) return;
    S.markup.cv.remove(); S.markup.bar.remove(); S.markup = null;
    if (!fromMode && S.mode === 'markup') setMode('interact');
  }
  async function sendMarkup(d) {
    if (!d.items.length) { toast('Draw on the page first: circle, point or note what to change.'); return; }
    const note = el('textarea', { rows: 4, style: { width: '100%' }, placeholder: 'What should Claude do with what you marked? For example: make the circled heading bigger, move the logo where the arrow points.' });
    const go = el('button', { class: 'primary', text: 'Send', onclick: async () => {
      go.disabled = true;
      try {
        const w = d.c.width, h = d.c.height;
        const extra = {};
        if (S.deckList) extra.layout = 'list';
        if (KB.kind === 'deck' && KB.deck && !S.deckList) extra.slide = KB.deck.index + 1;
        if (KB.kind === 'anim') extra.still = KB.t.toFixed(2);
        const res = await fetch('/api/pagepic?' + qs({ project: S.project, path: S.path, w, h, ...extra }), { headers: { 'X-Studio': '1' } });
        if (!res.ok) throw new Error('the page could not be pictured');
        const img = await createImageBitmap(await res.blob());
        const k = Math.min(1, 2400 / w), out = el('canvas', { width: Math.round(w * k), height: Math.round(h * k) }), g = out.getContext('2d');
        g.drawImage(img, 0, 0, out.width, out.height);
        g.save(); g.scale(k, k); for (const it of d.items) Draw.paint(g, it); g.restore();
        const blob = await new Promise(r => out.toBlob(r, 'image/png'));
        const name = 'markup-' + S.path.split('/').pop().replace(/(\.dc)?\.html?$/i, '') + '-' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19) + '.png';
        const paths = await uploadFiles([new File([blob], name, { type: 'image/png' })], 'uploads');
        if (!paths.length) throw new Error('the picture could not be saved');
        modalClose(); endMarkup();
        sendNow('I marked up the page (attached: ' + name + '; my drawing is in color over the page). ' + (note.value.trim() || 'Make the changes I marked.'), { page: true, attach: paths });
      } catch (e) { toast('Markup not sent: ' + e.message, true); go.disabled = false; }
    } });
    modalOpen('Ask Claude about your markup', el('div', {}, el('p', { class: 'small muted', text: 'Claude gets a picture of the page with your drawing on it, the page itself and your note.' }), note,
      el('div', { class: 'row end', style: { marginTop: '8px' } }, el('button', { text: 'Cancel', onclick: modalClose }), go)));
    setTimeout(() => note.focus(), 0);
  }

  // Sketch: draw a layout by hand; the picture goes to Claude as the starting point (home composer and chat)
  function openSketch(onUse) {
    const cv = el('canvas', { width: 1200, height: 800, class: 'sketch-canvas' });
    const d = new Draw(cv, { bg: themeColor('--ui-paper') });
    d.color = themeColor('--ui-paper-ink'); d.width = 3; d.render();
    const box = el('div', { class: 'sketch' },
      el('p', { class: 'small muted', text: 'Draw the layout: boxes for pictures and blocks, lines for text, arrows and notes for what goes where. Claude builds from it.' }),
      drawToolbar(d), cv,
      el('div', { class: 'row end', style: { marginTop: '8px' } }, el('button', { text: 'Cancel', onclick: modalClose }),
        el('button', { class: 'primary', text: 'Use this sketch', onclick: async () => {
          if (!d.items.length) { toast('Draw something first.'); return; }
          const blob = await new Promise(r => cv.toBlob(r, 'image/png'));
          modalClose();
          onUse(new File([blob], 'sketch-' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19) + '.png', { type: 'image/png' }));
        } })));
    modalOpen('Sketch', box);
    $('#modal .modal-box').classList.add('wide');
  }

  // ---- History
  async function renderHistory() {
    const pane = $('#pane-history');
    if (S.rightTab !== 'history') return;
    if (!S.path || !isText(S.path)) { pane.innerHTML = ''; pane.append(el('p', { class: 'muted', text: 'Open a page first.' })); return; }
    pane.innerHTML = '';
    let versions = [];
    try { versions = (await api('history?' + qs({ project: S.project, path: S.path }))).versions; } catch (e) { pane.textContent = e.message; return; }
    const maker = el('p', { class: 'small ver-maker' });
    pane.append(maker, el('p', { class: 'small muted ver-intro', text: 'Each version is the page as it was before the change it names. Every change, by you, by an AI or on disk, keeps one; Undo restores the newest.' }));
    api('authors?' + qs({ project: S.project, path: S.path })).then(a => { maker.textContent = a.label === 'Unknown' ? 'Who made this page is not recorded.' : a.label; maker.title = 'Who made this page (from .studio/authors.json, or the made-by comments in it)'; }).catch(() => maker.remove());
    if (!versions.length) { pane.append(el('p', { class: 'muted', text: 'No earlier versions yet.' })); return; }
    const html = isHtml(S.path);
    for (const v of versions) {
      // "Before: Edit: <h1> font-size" reads as the change it came before
      const what = String(v.label || 'Saved').replace(/^Before:\s*/, '').replace(/^Before (Claude|Codex|local LLM):\s*/, (m, w) => (w === 'local LLM' ? 'Local LLM' : w) + ': ');
      let thumb = null;
      if (html) {   // made by the server on first view, then kept beside the version
        thumb = el('button', { class: 'ver-thumb', title: 'Preview this version on the canvas', onclick: () => previewVersion(v) },
          el('img', { loading: 'lazy', alt: '', src: '/api/verthumb?' + qs({ project: S.project, path: S.path, id: v.id }) }));
        thumb.firstChild.onerror = () => thumb.classList.add('none');
      }
      pane.append(el('div', { class: 'ver' + (html ? ' with-thumb' : '') }, thumb,
        el('div', { class: 'l' },
          el('div', { class: 'ver-label', text: what, title: v.label }),
          el('div', { class: 'ver-when', text: ago(v.time) + ' · ' + Math.max(1, Math.round(v.size / 1024)) + ' KB', title: new Date(v.time * 1000).toLocaleString() }),
          el('div', { class: 'ver-acts' },
            html ? el('button', { text: 'Preview', title: 'See this version on the canvas before restoring it', onclick: () => previewVersion(v) }) : null,
            el('button', { text: 'Changes', title: 'What changed between this version and the page now', onclick: () => showDiff(v) }),
            el('button', { text: 'Restore', title: 'Make this version the page again (the page now is kept as a version too)', onclick: async () => {
              try { const r = await api('restore', { project: S.project, path: S.path, id: v.id }); S.mtime = String(r.mtime); await refreshSource(); reloadFrame(); renderHistory(); toast('Restored'); } catch (e) { toast(e.message, true); }
            } })))));
    }
  }
  // an earlier version shown on the canvas, read only, with a bar to go back or restore it
  async function previewVersion(v) {
    if (!(await edLeave()) || !(await notesLeave())) return;
    if (S.editing) commitTextEdit();
    S.previewing = v;
    show(pageUrl(S.project, S.path) + '?studio=1&v=' + encodeURIComponent(v.id) + '&t=' + Date.now());
    let bar = $('#versionBar');
    if (!bar) { bar = el('div', { id: 'versionBar' }); $('#stage').before(bar); }
    bar.innerHTML = '';
    bar.hidden = false;
    bar.append(el('span', {}, el('b', { text: 'Version preview: ' }), v.label + ' · ' + ago(v.time) + ' (read only)'), el('div', { class: 'spacer' }),
      el('button', { text: 'Back to current version', onclick: endVersionPreview }),
      el('button', { class: 'primary', text: 'Restore this version', onclick: async () => {
        try { const r = await api('restore', { project: S.project, path: S.path, id: v.id }); S.mtime = String(r.mtime); endVersionPreview(); await refreshSource(); renderHistory(); toast('Restored'); } catch (e) { toast(e.message, true); }
      } }));
    setMode('interact');
  }
  function endVersionPreview() {
    S.previewing = null;
    const bar = $('#versionBar'); if (bar) bar.hidden = true;
    reloadFrame();
  }
  async function showDiff(v) {
    try {
      const d = (await api('diff?' + qs({ project: S.project, path: S.path, id: v.id }))).diff;
      const pre = el('pre', { class: 'diff' });
      if (!d.trim()) pre.textContent = 'No difference from the current file.';
      for (const line of d.split('\n')) pre.append(el('span', { class: line.startsWith('+') && !line.startsWith('+++') ? 'a' : (line.startsWith('-') && !line.startsWith('---') ? 'r' : ''), text: line + '\n' }));
      modalOpen('Changes since "' + v.label + '" (red: then, green: now)', pre);
    } catch (e) { toast(e.message, true); }
  }

  // ---- Code
  function renderCode() {
    const ta = $('#codeArea');
    if (!S.path || S.source == null) { ta.value = ''; ta.disabled = true; $('#codeState').textContent = S.path ? 'Not a text file' : 'Open a file first'; return; }
    ta.disabled = false;
    if (!S.codeDirty) { ta.value = S.source; S.codeBase = S.mtime; }   // the version these edits start from
    $('#codeState').textContent = S.codeDirty ? 'Unsaved changes' : (S.source.length / 1024).toFixed(1) + ' KB · ' + S.source.split('\n').length + ' lines';
  }
  $('#codeArea').addEventListener('input', () => { S.codeDirty = true; $('#codeState').textContent = 'Unsaved changes'; });
  $('#codeArea').addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveCode(); }
    if (e.key === 'Tab') { e.preventDefault(); const t = e.target, s = t.selectionStart; t.setRangeText('  ', s, t.selectionEnd, 'end'); S.codeDirty = true; }
  });
  $('#codeSave').onclick = saveCode;
  $('#codeRevert').onclick = () => { S.codeDirty = false; renderCode(); };
  async function saveCode() {
    if (!S.path || S.source == null) return;
    const content = $('#codeArea').value, { project, path, openTok } = S;
    try {
      // Against the version the edits started from: if the file changed since (Claude, another save), the server says so.
      const r = await api('file', { project, path, content, label: 'Code edit', baseMtime: S.codeBase || S.mtime });
      toast('Saved');
      if (S.project !== project || S.path !== path || S.openTok !== openTok) return;   // another file is open by now, or this one once more
      S.mtime = S.codeBase = String(r.mtime); S.source = content;
      S.codeDirty = S.codeDirty && $('#codeArea').value !== content;   // what was typed meanwhile is not in the file yet. (After Revert, nothing is waiting)
      renderCode();
      if (isHtml(path)) reloadFrame();
    } catch (e) { toast(e.message, true); }
  }
  async function refreshSource() {
    if (!S.path || !isText(S.path)) return;
    const r = await api('file?' + qs({ project: S.project, path: S.path }));
    const tweaks = () => { try { return JSON.stringify([sourceEditmode(), sourceProps()]); } catch (e) { return ''; } }, was = tweaks();
    S.source = r.content; S.mtime = r.mtime;
    renderCode();
    if (S.rightTab === 'tweaks' && tweaks() !== was) renderTweaks();   // after Undo its fields had the values that were taken back. (Only then: values that are typed and not saved stay)
  }

  // ---- Check
  function renderCheck() {
    const pane = $('#pane-check');
    if (S.rightTab !== 'check') return;
    if (needPage(pane)) return;
    pane.innerHTML = '';
    const faithful = el('input', { type: 'checkbox' });
    const out = el('div');
    const mout = el('div', { class: 'measure' });
    const run = async () => {
      out.textContent = 'Checking…';
      try {
        const r = await api('check?' + qs({ project: S.project, path: S.path, faithful: faithful.checked ? 1 : 0 }));
        out.innerHTML = '';
        if (!r.problems.length) out.append(el('div', { class: 'pass', text: 'All checks pass (' + r.mode + ' mode).' }));
        for (const p of r.problems) out.append(el('div', { class: 'problem', text: p }));
        if (r.problems.length) out.append(el('div', { class: 'row', style: { marginTop: '8px' } }, el('button', { text: 'Ask Claude to fix these', onclick: () => {
          openChat('Fix these brand check problems on this page: ' + r.problems.join('; ') + '.');
        } })));
      } catch (e) { out.textContent = e.message; }
    };
    const about = el('p', { class: 'small muted', text: (S.brand && S.brand.checkAbout) || 'The brand audit of the project\'s design system. It reads the file, not the rendered page.' });
    const faithfulText = el('span', { text: (S.brand && S.brand.faithfulLabel) || 'Faithful mode' });
    if (!S.brand) api('brand').then(b => { S.brand = b; about.textContent = b.checkAbout; faithfulText.textContent = b.faithfulLabel; }).catch(() => {});
    pane.append(about,
      el('label', { class: 'switch small', style: { marginBottom: '8px' } }, faithful, faithfulText),
      el('div', { class: 'row' }, el('button', { class: 'primary', text: 'Run the check', onclick: run }),
        el('button', { text: 'Measure the page', title: 'Measure the page size and every headline hook in the render', onclick: async () => {
          mout.textContent = 'Measuring…';
          try { const r = await api('measure?' + qs({ project: S.project, path: S.path })); mout.textContent = r.text || 'Nothing to measure (no pages or hooks found).'; } catch (e) { mout.textContent = e.message; }
        } })),
      el('div', { style: { marginTop: '10px' } }, out), mout);
    faithful.addEventListener('change', run);
    run();   // it reads only the file and takes a moment, so it runs as the tab opens
  }

  // ------------------------------------------------------------ header actions
  $('#undoBtn').onclick = doUndo;
  async function doUndo() {
    if (!S.path) return;
    try {
      const r = await api('undo', { project: S.project, path: S.path });
      S.mtime = String(r.mtime); await refreshSource(); reloadFrame();
      toast('Undone: ' + r.restored.label.replace(/^Before( Claude)?: /, ''));
      if (S.rightTab === 'history') renderHistory();
    } catch (e) { toast(e.message, true); }
  }
  $('#redoBtn').onclick = doRedo;
  async function doRedo() {
    if (!S.path) return;
    try {
      const r = await api('redo', { project: S.project, path: S.path });
      S.mtime = String(r.mtime); await refreshSource(); reloadFrame();
      toast('Redone: ' + r.restored.label.replace(/^Redo: /, ''));
      if (S.rightTab === 'history') renderHistory();
    } catch (e) { toast(e.message, true); }
  }
  $('#printBtn').onclick = () => {
    const tall = frame.style.height, pv = S.preview || metaPreview();
    try {
      const w = frame.contentWindow;
      frame.style.height = ((pv && pv.height) || 800) + 'px';   // the frame is as high as the whole page: one sized by its window (100vh) got sheets several times as high as paper
      if (w.__studioPrintLast) w.__studioPrintLast();
      w.focus(); (w.__studioRealPrint || w.print).call(w);
      const beside = w.__studioLeftOut ? w.__studioLeftOut() : '';
      if (beside) toast('Each page gets a sheet of its own size. What stands beside them is not printed: ' + short(beside, 240), false, 9000);
    } catch (e) { toast(e.message, true); }
    frame.style.height = tall;
  };
  shownMenu($('#exportBtn'), $('#exportMenu'));
  // a page that is not made of sheets (a website): a picture of it is its top, of the size NO_PAGES in studio_render.py
  const noSheets = () => { const d = frameDoc(); try { return !(d && d.querySelector('deck-stage')) && !frame.contentWindow.__studioPages().length; } catch (e) { return false; } };
  const onlyTop = () => noSheets() && frameDoc().documentElement.scrollHeight > 1600;
  const ONLY_TOP = 'Only the top of this page, 1200 × 1600 px, goes on the slide. The PDF has the whole page.';
  $$('#exportMenu button').forEach(b => b.onclick = () => {
    $('#exportMenu').hidden = true;
    const k = b.dataset.export;
    if (k === 'standalone') download('/api/export/standalone?' + qs({ project: S.project, path: S.path }));
    else if (k === 'zip') download('/api/export/zip?' + qs({ project: S.project }));
    else if (k === 'pptx') { if (onlyTop()) toast(ONLY_TOP, false, 9000); toast('Making the slides: each page is rendered, about two seconds a page…'); download('/api/export/pptx?' + qs({ project: S.project, path: S.path })); }
    else if (k === 'pptx-edit') {
      let fonts = 'brand';
      const opt = (v, title, note) => el('label', { class: 'vx-opt' },
        el('input', { type: 'radio', name: 'pxf', checked: v === 'brand', onchange: () => { fonts = v; } }),
        el('div', {}, el('b', { text: title }), el('small', { text: note })));
      modalOpen('PowerPoint, editable text', el('div', {}, onlyTop() ? el('p', { class: 'small', text: ONLY_TOP }) : '',
        el('p', { class: 'small muted', text: 'Each slide\'s text becomes PowerPoint text boxes you can retype and restyle, and its plain images become pictures you can move; everything else (colors, watercolor, shapes) stays as the slide\'s picture behind them. Speaker notes go into PowerPoint\'s notes.' }),
        opt('brand', 'Brand fonts', 'The design system\'s own fonts, as designed. The PC that opens the file needs those fonts installed (they are in the design system\'s fonts folder); otherwise PowerPoint shows a stand-in and text may wrap differently.'),
        opt('web', 'Common fonts', 'Arial and Georgia: the slides are laid out in them before export, so the text fits and looks the same on any PC, but it is not the brand type.'),
        el('div', { class: 'row end' }, el('button', { text: 'Cancel', onclick: modalClose }),
          el('button', { class: 'primary', text: 'Export', onclick: () => {
            modalClose();
            toast('Making the editable slides: each page is read and rendered, a few seconds a page…');
            download('/api/export/pptx?' + qs({ project: S.project, path: S.path, editable: 1, fonts }));
          } }))));
    }
    else if (k === 'png') openPngExport();
    else if (k === 'video') openVideoExport();
    else if (k === 'pdf') {
      let beside = '';
      try { beside = frame.contentWindow.__studioBeside(); } catch (e) { /* not a page of the studio's */ }
      if (beside) toast('Each page gets a sheet of its own size. What stands beside them is not in the PDF: ' + short(beside, 240), false, 9000);
      toast('Making the PDF from the page\'s own print styles…'); download('/api/export/pdf?' + qs({ project: S.project, path: S.path })); }
    else if (k === 'handoff') { toast('Making the package for developers: the page, its assets, a picture of each page and HANDOFF.md…'); download('/api/export/handoff?' + qs({ project: S.project, path: S.path })); }
    else if (k === 'element') {
      if (!S.sel || !S.sel.isConnected) { setMode('select'); toast('Select an element on the page (Select mode is on), then choose this again.'); return; }
      let pick = S.sel;
      while (pick.ownerSVGElement) pick = pick.ownerSVGElement;   // a line of an icon has no picture of its own: the icon has
      // forty letters of its text at most, and never half an emoji: an address with one in it can't be made
      const name = (pick.getAttribute('data-screen-label') || pick.getAttribute('data-label') || [...norm(pick.textContent || '')].slice(0, 40).join('') || describe(pick));
      toast('Making a PNG of <' + describe(pick) + '>, twice its size…');
      // its own size, whatever the zoom of the deck or canvas it lies on, and the width of the window that gave it that size
      const page = frame.contentWindow, { w, h, own } = page.__studioOwn(pick);
      download('/api/export/element?' + qs({ project: S.project, path: S.path, css: cssPath(pick), w: Math.ceil(w), h: Math.ceil(h), own, window: page.innerWidth, name }));
    }
    else if (k === 'tab') window.open(pageUrl(S.project, S.path), '_blank');
    else if (k === 'print') $('#printBtn').click();
    else if (k === 'cover') {
      toast('Making the cover from the built page…');
      api('thumbnail', { project: S.project, path: S.path, cover: true })
        .then(() => { S.thumbBust = Date.now(); toast('This page is now the project cover.'); })
        .catch(e => toast(e.message, true));
    }
  });
  $('#quitBtn').onclick = async () => {
    const open = S.path && (S.codeDirty || edDirty() || S.kept || notesDirty());
    if (!(await askConfirm('Quit Design Studio', 'Stop Design Studio? ' + (open ? 'What is not saved yet is asked about next.' : 'Your work is saved.') + ' Start it again the way you started it.', 'Quit'))) return;
    if (!(await leaveAll())) return;
    try { await api('shutdown', {}); } catch (e) { /* it is stopping */ }
    // what replaces the editor: a sheet in the look's own colors (so it reads in the dark theme too), with the same mark as the brand
    const mark = (document.querySelector('#top .brand svg') || {}).outerHTML || '';
    document.body.className = document.body.className.replace(/\bhome\b/, '').trim();
    document.body.innerHTML = '<div class="stopped">' + mark + '<h1>Design Studio has stopped.</h1><p>Your work is saved. You can close this window.</p></div>';
  };
  // ------------------------------------------------------------ phone
  const onPhone = () => document.body.classList.contains('remote');
  // Another AI may be chosen on the phone while a window is open on the PC, or the other way round: each says who answers, a few seconds later
  async function followSettings() {
    const was = S.settings;
    if (document.hidden || !was || !(S.engine && S.engine.setting)) return;
    const now = await api('settings').catch(() => null);
    if (!now || S.settings !== was) return;   // the studio doesn't answer, or something was chosen here meanwhile
    S.settings = now;
    if (now.engine === S.engine.setting && now.model === S.engine.model) return;   // as this window shows it (S.settings can be newer: every setting saved here brings all of them)
    await loadEngine();
    if (!S.project && HOME.tab === 'settings' && !$('.st-panel[data-typed]')) renderHomeList();   // (what was typed there and not saved stays)
  }
  document.addEventListener('visibilitychange', followSettings);
  setInterval(followSettings, 10000);
  // On the PC, the Phone dialog turns phone access on, shows a one-time pairing code (a QR code and the code to type)
  // and lists the paired phones. On a phone (the studio's phone listener says so), what only the PC may do is hidden,
  // and on a narrow screen the editor shows one part at a time: Designs, Page or Chat.
  function setPhoneView(v) {
    document.body.dataset.pv = v;
    $$('#phoneBar button').forEach(b => b.classList.toggle('on', b.dataset.pv === v));
    if (v === 'page') requestAnimationFrame(() => applyZoom());
  }
  $$('#phoneBar button').forEach(b => b.onclick = () => setPhoneView(b.dataset.pv));
  setPhoneView('page');
  api('phone/status').then(st => {
    if (st.remote) { document.body.classList.add('remote'); return; }
    const b = $('#phoneBtn');
    b.prepend(ico('phone', 15));
    b.hidden = false;
    b.onclick = openPhone;
  }).catch(() => {});

  async function openPhone() {
    const box = el('div', { class: 'phone-dlg' });
    let st = null, pairing = null, made = 0, paired = null, timer = null;
    const svgOf = text => document.importNode(new DOMParser().parseFromString(text, 'image/svg+xml').documentElement, true);
    async function newCode() {
      const r = await api('phone/pair', {});
      st = r; pairing = r.pairing; made = Date.now(); paired = null;
    }
    function draw() {
      box.replaceChildren();
      if (!st.on) {
        box.append(...[
          el('p', { text: 'Open Design Studio on your phone while the phone is on the same Wi-Fi as this PC. Only phones you pair here can open it, and you can forget a phone at any time.' }),
          el('p', { class: 'small muted', text: 'Use your own Wi-Fi, not a public one: the connection between the phone and this PC is not encrypted.' }),
          st.network ? null : el('p', { class: 'phone-warn', text: 'This PC is not on a network right now.' }),
          el('div', { class: 'row end' }, el('button', { class: 'primary', text: 'Turn on phone access', onclick: async () => {
            try { await api('phone/on', {}); await newCode(); draw(); } catch (e) { toast(e.message, true); }
          } }))].filter(Boolean));
        return;
      }
      const left = el('div', { class: 'phone-pair' });
      if (paired) {
        left.append(el('p', { class: 'phone-ok', text: paired + ' is paired. It opens Design Studio from now on.' }),
          el('button', { text: 'Pair another phone', onclick: async () => { await newCode(); draw(); } }));
      } else if (!pairing || !pairing.link) {
        left.append(el('p', { class: 'phone-warn', text: 'This PC is not on a network right now, so a phone cannot reach it.' }),
          el('button', { text: 'Try again', onclick: async () => { await newCode(); draw(); } }));
      } else if (Date.now() - made > pairing.expires * 1000) {
        left.append(el('p', { class: 'muted', text: 'That code has run out.' }),
          el('button', { class: 'primary', text: 'Make a new code', onclick: async () => { await newCode(); draw(); } }));
      } else {
        const code = pairing.code.slice(0, 4) + ' ' + pairing.code.slice(4);
        left.append(el('div', { class: 'phone-qr' }, svgOf(pairing.qr)),
          el('p', { text: 'Scan this with your phone\u2019s camera.' }),
          el('p', { class: 'small muted' }, 'Or open ', el('b', { text: pairing.address }), ' on the phone and type ', el('b', { class: 'phone-code', text: code }), '.'),
          el('p', { class: 'small muted', text: 'The code works once, within 10 minutes.' }),
          el('button', { text: 'New code', onclick: async () => { await newCode(); draw(); } }));
      }
      const list = el('div', { class: 'phone-list' }, el('div', { class: 'hm-label', text: 'Paired phones' }));
      if (!st.devices.length) list.append(el('p', { class: 'small muted', text: 'None yet.' }));
      for (const d of st.devices) {
        list.append(el('div', { class: 'phone-dev' },
          el('div', {}, el('b', { text: d.name }), el('div', { class: 'small muted', text: 'Paired ' + ago(d.added) + ' \u00b7 last used ' + ago(d.seen) })),
          el('button', { text: 'Forget', title: 'This phone will need a new code to open Design Studio again', onclick: async () => {
            st = await api('phone/forget', { id: d.id }); draw();
          } })));
      }
      list.append(
        el('details', { class: 'small' }, el('summary', { text: 'The phone cannot connect?' }),
          el('ul', {},
            el('li', { text: 'Check that the phone is on the same Wi-Fi as this PC, not on mobile data.' }),
            onWindows() ? el('li', { text: 'When phone access was first turned on, Windows may have asked whether Python can use the network. Allow it for private networks (Windows Security, Firewall, Allow an app).' })
              : el('li', { text: 'If this computer has a firewall, it must let Python take calls from your network. (On a Mac: System Settings, Network, Firewall.)' }),
            onWindows() ? el('li', { text: 'In Windows Settings, Network, your Wi-Fi should be a private network.' }) : null)),
        el('div', { class: 'row end' }, el('button', { text: 'Turn off phone access', onclick: async () => {
          st = await api('phone/off', {}); pairing = null; draw();
        } })));
      box.append(el('div', { class: 'phone-cols' }, left, list));
    }
    try {
      st = await api('phone/status');
      if (st.on) await newCode();
    } catch (e) { toast(e.message, true); return; }
    draw();
    modalOpen('Open Design Studio on your phone', box, () => clearInterval(timer));
    timer = setInterval(async () => {   // a phone that pairs while the dialog is open shows up in it
      try {
        const n = await api('phone/status');
        if (n.devices.length > st.devices.length && pairing) paired = n.devices[n.devices.length - 1].name;
        const changed = n.devices.length !== st.devices.length || n.on !== st.on;
        st = Object.assign(st, n);
        if (changed || (pairing && Date.now() - made > pairing.expires * 1000)) draw();
      } catch (e) { /* the studio is busy; try again next time */ }
    }, 3000);
  }
  $('#modalClose').onclick = modalClose;
  $('#modal').addEventListener('click', e => { if (e.target.id === 'modal') modalClose(); });

  // ------------------------------------------------------------ keyboard
  function onKey(e) {
    const k = e.key.toLowerCase();
    // while a page is marked up, Ctrl+Z takes back a line of the drawing, not a version of the page (which would drop the drawing)
    if ((e.ctrlKey || e.metaKey) && k === 'z' && !e.shiftKey) { e.preventDefault(); if (S.markup) S.markup.d.undo(); else doUndo(); return; }
    if ((e.ctrlKey || e.metaKey) && (k === 'y' || (k === 'z' && e.shiftKey))) { e.preventDefault(); if (!S.markup) doRedo(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === '?') { e.preventDefault(); showShortcuts(); return; }
    if (k === 'n' && !S.editing && KB.kind !== 'deck') { e.preventDefault(); openPicker(S.project); return; }   // (in a deck N shows the speaker notes)
    if (KB.kind === 'anim' && KB.anim && (k === ' ' || k === 'home')) {   // the timeline's keys: Space plays or pauses, Home rewinds
      e.preventDefault();
      if (k === ' ') { if (KB.playing) stopTimeline(); else playTimeline(); }
      else { stopTimeline(); seekAnim(0); }
      return;
    }
    if (k === 'escape' && slideMenu()) { slideMenu().remove(); return; }
    if (k === 'v') setMode('select');
    else if (k === 't') setMode('text');
    else if (k === 'c') setMode('comment');
    else if (k === 'm') setMode('markup');
    else if (k === 'i') setMode('interact');
    else if (k === 'e') { setRightTab('edit'); if (!S.sel) setMode('select'); }
    else if (k === 'escape') { if (S.sel) clearSel(); else setMode('interact'); }
    else if (k === '+' || k === '=') zoom('in');
    else if (k === '-') zoom('out');
    else if (k === '0') zoom('fit');
    else if (k === 'arrowup' && S.sel && S.sel.parentElement && S.sel.parentElement.tagName !== 'BODY') { e.preventDefault(); select(S.sel.parentElement); }
    else return;
    e.preventDefault();
  }
  document.addEventListener('keydown', e => {
    const t = e.target;
    if (!$('#modal').hidden) {   // a dialog is open: Esc closes it, Tab stays inside it, and no shortcut acts behind it
      if (e.key === 'Escape') { e.preventDefault(); modalClose(); }
      else if (e.key === 'Tab') modalTab(e);
      return;
    }
    if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
    if (e.key === '?' && !e.ctrlKey && !e.metaKey) { e.preventDefault(); showShortcuts(); return; }
    if (e.key.toLowerCase() === 'n' && !e.ctrlKey && !e.metaKey && !e.altKey && !S.editing) { e.preventDefault(); openPicker(S.project); return; }
    if (!S.path) return;
    onKey(e);
  });
  $('#modal').addEventListener('mousedown', e => { if (e.target === $('#modal')) modalClose(); });   // a click outside the box
  function showShortcuts() {
    const rows = [
      ['N', 'New page (template picker)'], ['V', 'Select an element'], ['E', 'Edit the selected element\'s look'], ['T', 'Edit text in place'], ['C', 'Pin a comment'],
      ['M', 'Markup: draw on the page, then ask Claude'], ['Space / Home', 'Animation timeline: play or pause / rewind'],
      ['I or Esc', 'Interact with the page'], ['↑', 'Select the parent element'], ['+  −  0', 'Zoom in, out, fit'],
      ['Ctrl+Z / Ctrl+Y', 'Undo / Redo the page'], ['Ctrl+S', 'Save in the code view'], ['Enter / Shift+Enter', 'Send a chat message / new line'],
      ['Esc', 'Close a dialog, stop editing text'], ['?', 'This list'],
    ];
    modalOpen('Keyboard shortcuts', el('table', { class: 'keys' }, rows.map(([k, d]) => el('tr', {}, el('td', {}, el('kbd', { text: keyNames(k) })), el('td', { text: d })))));
  }

  // ------------------------------------------------------------ watching the disk
  let checking = false;
  // While Claude is working, look for its changes every half second so they appear as it makes them.
  const claudeWorking = () => S.requests.some(r => r.status === 'pending' && r.engine !== 'queue');
  (function tick() { setTimeout(async () => { await watch(); tick(); }, claudeWorking() ? 500 : 1500); })();
  async function watch() {
    if (!S.project || document.hidden || checking) return;
    checking = true;
    try {
      if (S.path && !S.editing) {
        const r = await api('mtime?' + qs({ project: S.project, path: S.path }));
        if (S.mtime && r.mtime !== S.mtime) {
          S.mtime = r.mtime;
          await refreshSource();   // (it leaves code that is not saved as it is)
          if (S.codeDirty) toast('The file changed on disk. Your unsaved code edits were kept; Revert to see the new version.', true);
          if (isHtml(S.path)) {
            reloadFrame();
            api('thumbnail', { project: S.project, path: S.path, background: true }).catch(() => {});
          }
          if (!claudeWorking()) toast('Updated from disk');
          if (S.rightTab === 'history') renderHistory();
        }
      }
      const live = claudeWorking() || (S.rightTab === 'ask' && S.requests.some(r => r.status === 'pending'));
      if (live || (Date.now() / 1000) % 10 < 1.6) await refreshRequests();
    } catch (e) { /* the server may be restarting */ }
    checking = false;
  }

  // ------------------------------------------------------------ preview size
  $('#deviceSel').onchange = e => { S.device = parseInt(e.target.value, 10) || 0; S.maxHeight = 0; sizeFrame(true); setTimeout(() => sizeFrame(false), 400); };

  // ------------------------------------------------------------ review states: approved, needs review, changes requested
  S.reviews = {};
  const REVIEW_NAMES = { approved: 'Approved', 'needs-review': 'Needs review', 'changes-requested': 'Changes requested' };
  async function loadReviews() {
    if (!S.project) return;
    try { S.reviews = (await api('reviews?' + qs({ project: S.project }))).reviews || {}; } catch (e) { S.reviews = {}; }
  }
  function reviewChip(path) {
    const r = S.reviews[path];
    return r ? el('span', { class: 'rv ' + r.status, text: REVIEW_NAMES[r.status] || r.status, title: r.note || '' }) : null;
  }
  async function setReview(path, status) {
    try { S.reviews = (await api('reviews', { project: S.project, path, status })).reviews || {}; } catch (e) { toast(e.message, true); return; }
    $('#reviewSel').value = (S.reviews[S.path] || {}).status || '';
    renderPages();   // its label is in the list of pages too
    if (S.leftTab === 'system') renderSystem();
    toast(status ? 'Marked ' + REVIEW_NAMES[status].toLowerCase() : 'Review state cleared');
  }
  $('#reviewSel').onchange = e => S.path && setReview(S.path, e.target.value);

  // ------------------------------------------------------------ projects: new, duplicate, rename, delete
  $('#newProjectBtn').onclick = async () => {
    const systems = S.projects.filter(p => p.isDesignSystem);
    if (!systems.length) { toast('Import a design system first.', true); return; }
    const name = el('input', { type: 'text', placeholder: 'Project name, e.g. Spring Brunch Flyer' });
    const ds = el('select', {}, systems.map(p => el('option', { value: p.id, text: p.title })));
    const ok = el('button', { class: 'primary', text: 'Create', onclick: async () => {
      try {
        const r = await api('projects/new', { name: name.value, designSystem: ds.value });
        modalClose(); go(r.project, r.page);
        toast('Project made. Ask Claude in the chat to build the page, or edit the page.');
      } catch (e) { toast(e.message, true); }
    } });
    modalOpen('New project', el('div', {},
      el('div', { class: 'field' }, el('label', { text: 'Name' }), name),
      el('div', { class: 'field' }, el('label', { text: 'Design system' }), ds),
      el('p', { class: 'small muted', text: 'The project gets its own copy of the design system (tokens, fonts, logos, watercolor, rules for Claude) and a starter Letter page.' }),
      el('div', { class: 'row end' }, el('button', { text: 'Cancel', onclick: modalClose }), ok)));
    setTimeout(() => name.focus(), 0);
  };
  function projectMenu(p, anchor) {
    $$('.menu.floating').forEach(m => m.remove());
    const m = el('div', { class: 'menu floating', style: { position: 'fixed' } },
      el('button', { text: 'Rename…', onclick: async () => {
        m.remove(); const v = await askText('Rename project', p.title, 'Rename', null, 'The name shown in the studio. The folder on disk keeps its name, so nothing inside moves.');
        if (!v || v === p.title) return; try { await api('projects/meta', { project: p.id, title: v }); showHome(); } catch (e) { toast(e.message, true); }
      } }),
      p.isDesignSystem ? null : el('button', { text: 'Move to group…', onclick: async () => {
        m.remove();
        const existing = [...new Set(S.projects.map(x => x.group).filter(g => g && g !== 'Design system'))].sort();
        const v = await askText('Group', p.group || '', 'Move', existing, 'The home page shows a group with its filter (and in the Group column). Leave it empty for no group.' + (existing.length ? ' Groups now: ' + existing.join(', ') + '.' : ''));
        if (v === null) return; try { await api('projects/meta', { project: p.id, group: v }); showHome(); } catch (e) { toast(e.message, true); }
      } }),
      el('button', { text: p.archived ? 'Restore from the archive' : 'Archive', title: p.archived ? 'Back to its group' : p.isDesignSystem ? 'Not offered for new pages any more; it stays on this page, and nothing is deleted' : 'Hidden from the list (the Archived filter shows it); nothing is deleted', onclick: async () => {
        m.remove(); try { await api('projects/meta', { project: p.id, archived: !p.archived }); showHome(); toast(p.archived ? 'Restored' : p.isDesignSystem ? 'Archived: new pages do not offer it any more' : 'Archived: the Archived filter shows it'); } catch (e) { toast(e.message, true); }
      } }),
      el('button', { text: 'Duplicate…', onclick: async () => { m.remove(); const v = await askText('Name of the copy', p.title + ' copy', 'Duplicate'); if (!v) return; try { await api('projects/duplicate', { project: p.id, name: v }); showHome(); } catch (e) { toast(e.message, true); } } }),
      el('button', { class: 'danger', text: 'Delete', onclick: async () => { m.remove(); if (!(await askConfirm('Delete project', 'Move "' + p.title + '" to projects/.trash? Its files stay there until you empty it.', 'Delete'))) return; try { await api('projects/delete', { project: p.id }); showHome(); toast('Moved to projects/.trash'); } catch (e) { toast(e.message, true); } } }));
    document.body.append(m);
    placeMenu(m, anchor);
    setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }), 0);
  }

  // ------------------------------------------------------------ decks and animations, under the canvas
  // A deck (deck-stage) shows its slide's speaker notes here, with the slide operations and the presenter view;
  // an animation (anim-stage, or any page with Claude Design's exportable-video contract) shows its timeline.
  const SEEK_EVENT = 'data-om-seek-to-time-frame', VIDEO_ATTR = 'data-om-exportable-video-with-duration-secs';
  const KB = { kind: null, deck: null, anim: null, editingNotes: false, playing: false, raf: 0, t: 0 };
  S.deckList = false;
  // The size a page says it is shown at: a plain page in <meta name="studio-preview">, a component in its $preview. The page runtime
  // tells that one too, but not every design system has the runtime, and the left of a wide page was cut off without it.
  function metaPreview() {
    const m = (S.source || '').match(/<meta\s+name=["']studio-preview["']\s+content=["'](\d{2,5})\s*[x×]\s*(\d{2,5})["']/i);
    if (m) return { width: +m[1], height: +m[2] };
    const p = (allProps() || {}).$preview;
    return p && +p.width && +p.height ? { width: +p.width, height: +p.height } : null;
  }
  function frameDoc() { try { return frame.contentDocument; } catch (e) { return null; } }
  function animRoot() { const d = frameDoc(); if (!d) return null; const all = [...d.querySelectorAll('[' + VIDEO_ATTR + ']')]; return all.find(e => !e.querySelector('[' + VIDEO_ATTR + ']')) || null; }
  function detectKind() {
    const d = frameDoc();
    const deck = d && d.querySelector('deck-stage');
    const anim = animRoot();
    const was = KB.kind;
    KB.kind = deck ? 'deck' : anim ? 'anim' : null;
    $('#exportMenu [data-export="video"]').hidden = KB.kind !== 'anim';
    if (KB.kind !== 'anim') stopTimeline();
    if (KB.kind === 'anim') {
      const fresh = !KB.anim;
      readAnim();
      if (fresh && KB.anim) {
        // a newly opened animation plays once and rests on its last frame; after a reload it stays where it was
        if (KB.playedFor !== S.path) { KB.playedFor = S.path; KB.t = 0; if (!KB.playing) playTimeline(true); }
        else if (!KB.playing) setTimeout(() => seekAnim(KB.t), 50);
      }
    }
    if (KB.kind !== was || KB.kind) renderKindBar();
    if (!KB.kind) $('#kindBar').hidden = !notesDirty();   // (what is typed there can still be copied)
  }
  // (KB.deck is reset when a page starts loading, in loadFrame: the deck's first message can arrive before 'load')
  frame.addEventListener('load', () => { setTimeout(detectKind, 60); setTimeout(detectKind, 900); });
  window.addEventListener('message', e => {
    if (e.source !== frame.contentWindow || !e.data || typeof e.data !== 'object') return;
    const d = e.data;
    if (d.type === '__studio_page_errors' && Array.isArray(d.errors)) { S.pageErrors = d.errors; showPageErrors(); }
    else if (d.type === '__deck_slide') {
      KB.deck = d; KB.kind = 'deck';
      if (KB.editingNotes && !notesDirty()) notesOf(d);   // the box goes along with the slide; words that are not saved stay with theirs (see readText)
      renderKindBar();
      if (S.deckList && KB.stepped) showSlide(d.index);
      KB.stepped = false;
    }
    else if (d.type === '__deck_op') deckOp(d.op, d.index);
  });

  // errors the page reported (script errors, files that did not load): a badge, and a way to hand them to Claude
  function errorText(list) { return list.map(e => '- ' + e.kind + ': ' + e.message + (e.where && e.message.indexOf(e.where) < 0 ? ' (' + e.where + ')' : '')).join('\n'); }
  function showPageErrors() {
    const b = $('#pageErrors'), list = S.pageErrors || [];
    b.hidden = !list.length;
    if (!list.length) return;
    b.replaceChildren(ico('warning', 14), list.length + ' error' + (list.length === 1 ? '' : 's'));
  }
  $('#pageErrors').onclick = () => {
    const list = S.pageErrors || [];
    modalOpen('Errors on this page', el('div', {},
      el('p', { class: 'small muted', text: 'The page reported these while it loaded. A missing file usually means a wrong path or a file that was renamed; a script error stops part of the page from working.' }),
      el('pre', { class: 'err-list', text: errorText(list) }),
      el('div', { class: 'row end' },
        el('button', { text: 'Copy', onclick: () => { navigator.clipboard.writeText(errorText(list)); toast('Copied'); } }),
        el('button', { class: 'primary', text: 'Ask Claude to fix these', title: 'Ask Claude to fix these errors; the page goes with them', onclick: () => {
          modalClose();
          sendNow('The page ' + S.path.split('/').pop() + ' shows these errors in the browser. Find the cause and fix them:\n' + errorText(list), { page: true });
        } }))));
  };

  function renderKindBar() {
    const bar = $('#kindBar');
    if (!KB.kind || !S.path) { bar.hidden = !(S.path && notesDirty()); return; }
    const was = $('#kindBar textarea'), at = was && document.activeElement === was ? [was.selectionStart, was.selectionEnd] : null;
    bar.hidden = false;
    bar.innerHTML = '';
    if (KB.kind === 'deck') renderDeckBar(bar); else renderAnimBar(bar);
    const box = $('#kindBar textarea');
    if (at && box) { box.focus(); box.setSelectionRange(at[0], at[1]); }   // drawn again while somebody types in it
    applyZoom();
  }
  // The slide that the notes in the box are for, by its place in the file (see follow). KB.notesOf: its number now, or -1 if that can't be told
  function notesOf(d) { KB.notesOf = d.index; KB.notesWere = KB.notesText = d.notes || ''; KB.notesPlace = null; slidePlace(); }
  function slidePlace() {
    const src = S.text && S.text.doc === frame.contentDocument ? S.text.src : null, at = src !== null && KB.notesOf >= 0 && (deckSections(src) || [])[KB.notesOf];
    if (at) KB.notesPlace = { src, s: at.s, e: at.e };
  }
  function notesAt(src) {
    const p = KB.notesPlace, s = p ? follow(p.src, src, p.s, p.e) : -1;
    return s < 0 ? -1 : (deckSections(src) || []).findIndex(x => x.s === s);
  }
  function notesDirty() { return !!KB.editingNotes && KB.notesText !== KB.notesWere; }
  async function notesLeave() {   // the slide, or the page, is about to change. False when the person stays with the notes
    if (!notesDirty()) return true;
    const keep = await askKeep('Save your notes?', 'You changed the speaker notes' + (KB.notesOf < 0 ? '' : ' of slide ' + (KB.notesOf + 1)) + ' and have not saved them.', 'Save');
    if (keep === null || (keep && !(await saveDeckNotes(KB.notesText)))) return false;
    KB.editingNotes = false;
    return true;
  }
  // The menu of a slide is drawn by the page, as small as the page is shown here. It gets the size of the studio's own menus.
  function slideMenu() { const d = frameDoc(), deck = d && d.querySelector('deck-stage'); return deck && deck.shadowRoot ? deck.shadowRoot.querySelector('.menu') : null; }
  function fitSlideMenu() {
    const m = slideMenu(), k = 1 / S.scale; if (!m) return;
    const room = m.parentElement;
    m.style.transformOrigin = '0 0'; m.style.transform = 'scale(' + k + ')';
    m.style.left = Math.max(0, Math.min(parseFloat(m.style.left) || 0, room.clientWidth - m.offsetWidth * k - 4)) + 'px';
    m.style.top = Math.max(0, Math.min(parseFloat(m.style.top) || 0, room.clientHeight - m.offsetHeight * k - 4)) + 'px';
  }
  document.addEventListener('pointerdown', () => { const m = slideMenu(); if (m) m.remove(); }, true);
  // With all slides in view, the one that Previous or Next went to is brought into view (the page itself never scrolls here)
  function showSlide(i) {
    const d = frameDoc(), s = d && d.querySelectorAll('deck-stage > section')[i], stage = $('#stage');
    if (s) stage.scrollTop += frame.getBoundingClientRect().top + s.getBoundingClientRect().top * S.scale - stage.getBoundingClientRect().top - 16;
  }

  // ---- decks
  function renderDeckBar(bar) {
    const d = KB.deck || { index: 0, total: 0, notes: '', label: '', skipped: [] };
    const step = async by => {
      if (!(await notesLeave())) return;
      KB.stepped = true;
      try { frame.contentWindow.postMessage({ type: '__deck_step', by }, '*'); } catch (e) { /* not loaded */ }
    };
    const layout = async list => { if (S.deckList !== list && await notesLeave()) { S.deckList = list; reloadFrame(); } };
    const skipped = (d.skipped || []).includes(d.index);
    bar.append(el('div', { class: 'kb-row' },
      el('button', { class: 'ic-btn bordered', title: 'Previous slide', 'aria-label': 'Previous slide', onclick: () => step(-1) }, ico('left', 14)),
      el('span', { class: 'kb-title', text: d.total ? 'Slide ' + (d.index + 1) + ' of ' + d.total : 'Slides' }),
      el('button', { class: 'ic-btn bordered', title: 'Next slide', 'aria-label': 'Next slide', onclick: () => step(1) }, ico('chevron', 14)),
      el('span', { class: 'kb-sub', text: (d.label ? d.label : '') + (skipped ? ' · skipped in Present' : '') }),
      el('div', { class: 'spacer' }),
      el('div', { class: 'seg' },
        el('button', { text: 'One at a time', class: S.deckList ? '' : 'on', title: 'The deck as it presents: one slide, the rail of thumbnails (R), arrow keys', onclick: () => layout(false) }),
        el('button', { text: 'All slides', class: S.deckList ? 'on' : '', title: 'Every slide stacked at full size', onclick: () => layout(true) })),
      el('button', { text: KB.editingNotes ? 'Cancel' : 'Edit notes', title: 'The speaker notes of this slide (what the presenter says)', onclick: () => {
        KB.editingNotes = !KB.editingNotes; notesOf(d); renderKindBar();
        const box = $('#kindBar textarea'); if (box) box.focus();
      } }),
      el('button', { text: 'Presenter view', title: 'A window with the current and next slide, the notes and a timer, in step with Present', onclick: openPresenter })));
    if (KB.editingNotes) {
      const of = KB.notesOf, ta = el('textarea', { placeholder: 'What the presenter says on this slide, written out in full.', 'aria-label': of < 0 ? 'Speaker notes' : 'Speaker notes of slide ' + (of + 1), oninput: () => { KB.notesText = ta.value; } });
      ta.value = KB.notesText;
      if (of !== d.index) bar.append(el('p', { class: 'small kb-of', text: of < 0 ? 'The slide that these notes are for was changed or moved meanwhile. They are not saved.' : 'These are the notes of slide ' + (of + 1) + '. They are not saved yet.' }));
      bar.append(ta, el('div', { class: 'row end', style: { marginTop: '6px' } },
        el('button', { class: 'primary', text: 'Save notes', onclick: async () => {
          if (!(await saveDeckNotes(ta.value))) return;
          KB.editingNotes = false; renderKindBar(); toast('Notes saved');
        } })));
    } else {
      bar.append(el('div', { class: 'kb-notes' + (d.notes ? '' : ' kb-none'), text: d.notes || 'No speaker notes on this slide. Edit notes to add them, or ask Claude to write them.' }));
    }
  }
  // the top-level <section> elements of the first <deck-stage> in the source, each with the comment written just above it
  function deckSections(src) {
    const open = /<deck-stage\b[^>]*>/i.exec(src);
    if (!open) return null;
    const from = open.index + open[0].length;
    const closeRel = src.slice(from).search(/<\/deck-stage\s*>/i);
    if (closeRel < 0) return null;
    const to = from + closeRel;
    const re = /<!--[\s\S]*?-->|<(\/?)section\b[^>]*>/gi;
    re.lastIndex = from;
    const out = [];
    let depth = 0, cur = null, lastComment = null, m;
    while ((m = re.exec(src)) && m.index < to) {
      if (m[0].startsWith('<!--')) { if (depth === 0) lastComment = { s: m.index, e: m.index + m[0].length }; continue; }
      if (!m[1]) {
        if (depth === 0) {
          const between = lastComment ? src.slice(lastComment.e, m.index) : null;
          cur = { s: m.index, openE: m.index + m[0].length, block: lastComment && /^\s*$/.test(between) ? lastComment.s : m.index };
        }
        depth++;
      } else if (depth > 0) {
        depth--;
        if (depth === 0 && cur) { cur.e = m.index + m[0].length; out.push(cur); cur = null; lastComment = null; }
      }
    }
    return out;
  }
  const attrEsc = s => String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  function setAttr(openTag, name, value) {
    const re = new RegExp('\\s' + name + '(=("[^"]*"|\'[^\']*\'|[^\\s>]*))?', 'i');
    const stripped = openTag.replace(re, '');
    if (value === null) return stripped;
    const bit = value === '' ? ' ' + name : ' ' + name + '="' + attrEsc(value) + '"';
    return stripped.replace(/\s*(\/?)>$/, bit + '$1>');
  }
  async function saveSource(project, path, mutate, label) {
    const cur = await api('file?' + qs({ project, path }));
    const out = mutate(cur.content);
    if (out == null || out === cur.content) return null;
    const r = await api('file', { project, path, content: out, label: typeof label === 'function' ? label() : label, baseMtime: cur.mtime });
    if (S.project === project && S.path === path) { S.mtime = String(r.mtime); S.source = out; renderCode(); if (S.rightTab === 'history') renderHistory(); }
    return r;
  }
  function deckSlideTo(n) { try { frame.contentWindow.sessionStorage.setItem('deck-stage:' + frame.contentWindow.location.pathname, String(n)); } catch (e) { /* ignore */ } }
  async function saveDeckNotes(text) {
    let index = KB.notesOf;
    try {
      await saveSource(S.project, S.path, src => {
        index = notesAt(src);
        const secs = deckSections(src);
        const s = secs && secs[index];
        if (!s) throw new Error('the slide they are for was changed or taken away meanwhile. They are still in the box, so you can copy them');
        const tag = src.slice(s.s, s.openE);
        return src.slice(0, s.s) + setAttr(tag, 'data-speaker-notes', text.trim() ? text.trim() : null) + src.slice(s.openE);
      }, () => 'Speaker notes, slide ' + (index + 1));
      const live = frameDoc() && frameDoc().querySelectorAll('deck-stage > section')[index];   // and in the page that is open: it stays where it is
      if (live && text.trim()) live.setAttribute('data-speaker-notes', text.trim()); else if (live) live.removeAttribute('data-speaker-notes');
      if (KB.deck && KB.deck.index === index) KB.deck.notes = text.trim();
      return true;
    } catch (e) { toast('The notes were not saved: ' + e.message, true); return false; }
  }
  async function deckOp(op, index) {
    const names = { duplicate: 'Duplicate slide', up: 'Move slide earlier', down: 'Move slide later', skip: 'Skip or include slide', delete: 'Delete slide' };
    if (!names[op] || !(await notesLeave())) return;
    if (op === 'delete' && !(await askConfirm('Delete slide', 'Delete slide ' + (index + 1) + '? History keeps the version before.', 'Delete'))) return;
    let goTo = index;
    try {
      await saveSource(S.project, S.path, src => {
        const secs = deckSections(src);
        if (!secs || !secs[index]) throw new Error('that slide was not found in the source');
        const s = secs[index], block = src.slice(s.block, s.e);
        const indent = (src.slice(0, s.block).match(/[ \t]*$/) || [''])[0];
        if (op === 'duplicate') { goTo = index + 1; return src.slice(0, s.e) + '\n\n' + indent + block + src.slice(s.e); }
        if (op === 'delete') {
          let a = s.block; while (a > 0 && /[ \t]/.test(src[a - 1])) a--;
          if (src.slice(a - 2, a) === '\n\n') a -= 1;
          goTo = Math.max(0, index - 1);
          return src.slice(0, a) + src.slice(s.e);
        }
        if (op === 'skip') {
          const tag = src.slice(s.s, s.openE);
          return src.slice(0, s.s) + setAttr(tag, 'data-deck-skip', /\sdata-deck-skip\b/i.test(tag) ? null : '') + src.slice(s.openE);
        }
        const o = op === 'up' ? secs[index - 1] : secs[index + 1];
        if (!o) return null;
        const a = op === 'up' ? o : s, b = op === 'up' ? s : o;
        goTo = op === 'up' ? index - 1 : index + 1;
        return src.slice(0, a.block) + src.slice(b.block, b.e) + src.slice(a.e, b.block) + src.slice(a.block, a.e) + src.slice(b.e);
      }, names[op] + ' ' + (index + 1));
      deckSlideTo(goTo); reloadFrame(); toast(names[op].replace('slide', 'slide ' + (index + 1)) + ': done');
    } catch (e) { toast(names[op] + ' failed: ' + e.message, true); }
  }
  function presentChannel() { return new BroadcastChannel('ds-present:' + S.project + ':' + S.path); }
  function openPresenter() {
    if (!S.path) return;
    window.open('/app/presenter.html?' + qs({ project: S.project, path: S.path, slide: (KB.deck ? KB.deck.index : 0) + 1 }), 'ds-presenter-' + S.project, 'width=1200,height=760');
  }

  // ---- animations: the timeline (trim and speed scenes, play, scrub) and the video export
  function readAnim() {
    const root = animRoot();
    if (!root) { KB.anim = null; return; }
    const total = parseFloat(root.getAttribute(VIDEO_ATTR)) || 0;
    let scenes = null;
    try { scenes = JSON.parse(root.getAttribute('data-anim-scenes') || 'null'); } catch (e) { scenes = null; }
    if (!Array.isArray(scenes) || !scenes.length) scenes = [{ name: 'Animation', label: 'Animation', dur: total, play: total, fixed: true }];
    let loop = true;
    const m = (S.source || '').match(/window\.OM_PLAYBACK\s*=\s*'([^']*)'/);
    if (m) { try { loop = JSON.parse(m[1]).loop !== false; } catch (e) { /* keep */ } }
    KB.anim = { total, scenes, loop, editable: !!m && !scenes[0].fixed };
    KB.t = Math.min(KB.t, total);
  }
  function seekAnim(t) {
    const root = animRoot();
    if (!root || !KB.anim) return;
    KB.t = Math.max(0, Math.min(KB.anim.total, t));
    try { root.dispatchEvent(new frame.contentWindow.CustomEvent(SEEK_EVENT, { detail: { time: KB.t, sync: true } })); } catch (e) { /* page gone */ }
    paintPlayhead();
  }
  function paintPlayhead() {
    const ph = $('#kindBar .ph'), tm = $('#kindBar .time');
    if (!KB.anim) return;
    if (ph) ph.style.left = (KB.t / (KB.anim.total || 1) * 100) + '%';
    if (tm) tm.textContent = KB.t.toFixed(2) + ' / ' + KB.anim.total.toFixed(2) + ' s';
  }
  function stopTimeline() { KB.playing = false; if (KB.raf) cancelAnimationFrame(KB.raf); KB.raf = 0; const b = $('#kbPlay'); if (b) b.textContent = 'Play'; }
  function playTimeline(once) {
    if (!KB.anim) return;
    if (KB.t >= KB.anim.total - 0.001) KB.t = 0;
    KB.playing = true;
    let last = null;
    const step = ts => {
      if (!KB.playing || !KB.anim) return;
      if (last !== null) {
        let t = KB.t + (ts - last) / 1000;
        if (t >= KB.anim.total) { if (KB.anim.loop && once !== true) t = t % (KB.anim.total || 1); else { seekAnim(KB.anim.total); stopTimeline(); return; } }
        seekAnim(t);
      }
      last = ts;
      KB.raf = requestAnimationFrame(step);
    };
    KB.raf = requestAnimationFrame(step);
    const b = $('#kbPlay'); if (b) b.textContent = 'Pause';
  }
  function renderAnimBar(bar) {
    const a = KB.anim;
    if (!a) { bar.hidden = true; return; }
    bar.append(el('div', { class: 'kb-row' },
      el('button', { id: 'kbPlay', text: KB.playing ? 'Pause' : 'Play', title: 'Play the animation here', onclick: () => { if (KB.playing) stopTimeline(); else playTimeline(); } }),
      el('span', { class: 'time' }),
      el('span', { class: 'kb-title', text: 'Timeline' }),
      el('span', { class: 'kb-sub', text: a.editable ? 'Drag an edge to change a scene\'s length' : 'Scrub and play it here',
        title: a.editable ? 'Drag a scene\'s right edge to make it longer or shorter (the same motion, slower or faster). Double-click a scene to type its length; right-click it for double or half speed.' : 'This animation has no scene list the studio can edit; scrub and play it here.' }),
      el('div', { class: 'spacer' }),
      el('label', { class: 'small', title: 'Play it in a loop' }, el('input', { type: 'checkbox', checked: a.loop, disabled: !a.editable, onchange: e => saveAnimPlayback({ loop: e.target.checked }) }), ' Loop'),
      el('button', { text: 'Export video', title: 'An MP4 of the animation', onclick: openVideoExport })));
    const tl = el('div', { class: 'tl', title: 'Click or drag to move through the animation' });
    let p = 0;
    a.scenes.forEach((s, i) => {
      const left = p / a.total * 100, w = s.play / a.total * 100;
      const stretched = Math.abs(s.play - s.dur) > 0.005;
      const sc = el('div', { class: 'sc' + (stretched ? ' stretched' : ''), style: { left: left + '%', width: w + '%' },
        title: s.label + ': ' + s.play.toFixed(2) + ' s' + (stretched ? ' (written as ' + s.dur + ' s; plays at ' + (s.dur / s.play).toFixed(2) + '× speed)' : '') },
        el('span', { text: s.label }), el('span', { class: 'len', text: s.play.toFixed(1) + ' s' }));
      if (a.editable) sc.oncontextmenu = e => {
        e.preventDefault(); e.stopPropagation();
        $$('.menu.floating').forEach(m => m.remove());
        const m = el('div', { class: 'menu floating', style: { position: 'fixed' } },
          el('button', { text: 'Double speed (halves this scene\'s length)', onclick: () => { m.remove(); setSceneLength(i, Math.max(0.2, s.play / 2)); } }),
          el('button', { text: 'Half speed (doubles this scene\'s length)', onclick: () => { m.remove(); setSceneLength(i, Math.min(60, s.play * 2)); } }),
          el('button', { text: 'Written length (' + s.dur + ' s)', disabled: Math.abs(s.play - s.dur) < 0.005, onclick: () => { m.remove(); setSceneLength(i, s.dur); } }),
          el('button', { text: 'Ask Claude to change this scene…', onclick: () => { m.remove(); openChat('In the animation, change the "' + s.label + '" scene (' + s.play.toFixed(1) + ' s): '); } }));
        document.body.append(m);
        placeMenu(m, { x: e.clientX, y: e.clientY }, { gap: 4 });
        setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }), 0);
      };
      if (a.editable) sc.ondblclick = async e => {
        e.stopPropagation();
        const v = await askText('Length of "' + s.label + '"', String(+s.play.toFixed(2)), 'Set', null, 'Seconds. The scene keeps the same motion, played slower or faster (written as ' + s.dur + ' s). Leave it at ' + s.dur + ' for its written speed.');
        const n = parseFloat(v);
        if (v !== null && n > 0) setSceneLength(i, n);
      };
      tl.append(sc);
      p += s.play;
      if (a.editable) {
        const grip = el('div', { class: 'grip', style: { left: (p / a.total * 100) + '%' }, title: 'Drag to change the length of ' + s.label });
        grip.addEventListener('pointerdown', e => dragGrip(e, i, tl, grip));
        tl.append(grip);
      }
    });
    tl.append(el('div', { class: 'ph' }));
    const scrub = e => { const r = tl.getBoundingClientRect(); stopTimeline(); seekAnim((e.clientX - r.left) / r.width * a.total); };
    tl.addEventListener('pointerdown', e => {
      if (e.target.classList.contains('grip')) return;
      const from = e.clientX;
      scrub(e);
      tl.onpointermove = ev => {
        if (!ev.buttons) { tl.onpointermove = null; return; }
        if (!tl.hasPointerCapture(ev.pointerId)) {   // taken only for a drag: with it, a double click on a scene reached the line and not the scene
          if (Math.abs(ev.clientX - from) < 4) return;
          tl.setPointerCapture(ev.pointerId);
        }
        scrub(ev);
      };
    });
    tl.addEventListener('pointerup', () => { tl.onpointermove = null; });
    bar.append(tl);
    paintPlayhead();
  }
  function dragGrip(e, i, tl, grip) {
    e.preventDefault(); e.stopPropagation();
    const a = KB.anim, r = tl.getBoundingClientRect();
    const start = a.scenes.slice(0, i).reduce((x, s) => x + s.play, 0);
    const pxPerSec = r.width / a.total;
    grip.setPointerCapture(e.pointerId);
    let len = a.scenes[i].play;
    const move = ev => {
      len = Math.max(0.2, Math.min(60, (ev.clientX - r.left) / pxPerSec - start));
      len = Math.round(len * 20) / 20;
      grip.style.left = ((start + len) / a.total * 100) + '%';
      grip.title = a.scenes[i].label + ': ' + len.toFixed(2) + ' s';
    };
    const up = () => { grip.removeEventListener('pointermove', move); grip.removeEventListener('pointerup', up); if (Math.abs(len - a.scenes[i].play) > 0.01) setSceneLength(i, len); };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', up);
  }
  function setSceneLength(i, len) {
    const durs = {};
    KB.anim.scenes.forEach((s, k) => { const v = k === i ? len : s.play; if (Math.abs(v - s.dur) > 0.005) durs[s.name] = +v.toFixed(3); });
    saveAnimPlayback({ durs });
  }
  async function saveAnimPlayback(change) {
    let pbText = null;
    try {
      await saveSource(S.project, S.path, src => {
        const m = src.match(/(window\.OM_PLAYBACK\s*=\s*')([^']*)(')/);
        if (!m) throw new Error('the page has no OM_PLAYBACK line');
        let pb = {};
        try { pb = JSON.parse(m[2]) || {}; } catch (e) { pb = {}; }
        Object.assign(pb, change);
        if (pb.durs && !Object.keys(pb.durs).length) delete pb.durs;
        pbText = JSON.stringify(pb);
        return src.replace(m[0], m[1] + pbText.replace(/'/g, "\\'") + m[3]);
      }, 'Timeline: ' + (change.durs ? 'scene lengths' : 'loop'));
      if (pbText) { try { frame.contentWindow.postMessage({ type: '__anim_playback', playback: pbText }, '*'); } catch (e) { /* ignore */ } }
      setTimeout(() => { readAnim(); renderKindBar(); seekAnim(KB.t); }, 80);
    } catch (e) { toast('The timeline was not saved: ' + e.message, true); }
  }

  // PNG export: exact pixels for screens and social posts, 2× or 3× for print pieces (a 2.5 × 4 in label at 1× is too coarse to print).
  const SCREEN_SIZES = /^(1920x1080|1280x720|1280x800|1080x1080|1080x1350|1080x1920|1200x628|1200x630|1500x500|1584x396|390x844|393x852|375x812|1440x900|1366x768)$/;
  function openPngExport() {
    let pages = [], sizes;
    const deck = frameDoc() && frameDoc().querySelector('deck-stage');
    if (deck) {   // a deck is exported slide by slide at the deck's own size, whatever layout the canvas shows
      const n = [...deck.children].filter(c => c.tagName === 'SECTION' && !c.hasAttribute('data-deck-skip')).length;
      sizes = Array(n).fill((deck.getAttribute('width') || 1920) + 'x' + (deck.getAttribute('height') || 1080));
    } else {
      try { pages = (frame.contentWindow.__studioPages && frame.contentWindow.__studioPages()) || []; } catch (e) { /* not a studio page */ }
      sizes = pages.map(p => { const r = p.getBoundingClientRect(); return Math.round(r.width) + 'x' + Math.round(r.height); });
    }
    const screen = sizes.length && sizes.every(z => SCREEN_SIZES.test(z) || +z.split('x')[0] >= 1000);
    let scale = screen ? 1 : 2;
    const top = !sizes.length;   // a page that is not made of sheets (a website): its picture is the top of it, of the size NO_PAGES in studio_render.py
    if (top) sizes = ['1200x1600'];
    const first = sizes[0] ? sizes[0].split('x').map(Number) : null;
    const px = f => first ? ' · ' + first[0] * f + ' × ' + first[1] * f + ' px' + (new Set(sizes).size > 1 ? ' for the first page' : sizes.length > 1 ? ' each' : '') : '';
    const opt = (v, title, note) => el('label', { class: 'vx-opt' },
      el('input', { type: 'radio', name: 'pngs', checked: v === scale, onchange: () => { scale = v; } }),
      el('div', {}, el('b', { text: title }), el('small', { text: note + px(v) })));
    modalOpen('PNG images', el('div', {},
      el('p', { class: 'small muted', text: top ? 'Only the top of this page, ' + first.join(' × ') + ' px, as one PNG in a ZIP. The PDF has the whole page.'
        : sizes.length + (deck ? (sizes.length === 1 ? ' slide' : ' slides') : (sizes.length === 1 ? ' page' : ' pages')) + ', one PNG each, in a ZIP.' }),
      opt(1, 'Exact size (1×)', 'One pixel per page pixel: what social posts and screens are made at'),
      opt(2, 'Sharp (2×)', 'For print at home and for retina screens'),
      opt(3, 'Extra sharp (3×)', 'For print shops; larger files'),
      el('div', { class: 'row end' }, el('button', { text: 'Cancel', onclick: modalClose }),
        el('button', { class: 'primary', text: 'Export', onclick: () => {
          modalClose();
          toast('Making the pictures at ' + scale + '×: about two seconds a page…');
          download('/api/export/png?' + qs({ project: S.project, path: S.path, scale }));
        } }))));
  }

  // MP4 export: the page is opened unseen at its own size, every frame is drawn by seeking the stage (the same event
  // the timeline uses), copied into an SVG picture, and encoded with the browser's video encoder (WebCodecs) into an
  // MP4 file by Mediabunny (loaded from jsDelivr, MPL-2.0).
  const MEDIABUNNY = 'https://cdn.jsdelivr.net/npm/mediabunny@1.66.5/+esm';
  async function openVideoExport() {
    const root = animRoot();
    if (!root) { toast('This page has no animation stage to export.', true); return; }
    stopTimeline();
    const W = root.offsetWidth, H = root.offsetHeight, total = parseFloat(root.getAttribute(VIDEO_ATTR)) || 0;
    if (!(total > 0)) { toast('The animation says it lasts 0 seconds.', true); return; }
    let mb;
    try { mb = await import(MEDIABUNNY); } catch (e) { toast('The video encoder could not load: it comes from the internet (cdn.jsdelivr.net).', true); return; }
    const opts = [];
    for (const s of [0.5, 1, 1.5, 2]) {
      const w = Math.round(W * s / 2) * 2, h = Math.round(H * s / 2) * 2;
      let ok = false;
      try { ok = await mb.canEncodeVideo('avc', { width: w, height: h }); } catch (e) { ok = false; }
      opts.push({ s, w, h, ok });
    }
    if (!opts.some(o => o.ok)) { toast('This browser cannot encode MP4 video (WebCodecs H.264).', true); return; }
    let pick = (opts.find(o => o.s === 1 && o.ok) || opts.find(o => o.ok)).s;
    let fps = 30;
    const list = el('div', {}, opts.map(o => el('label', { class: 'vx-opt' },
      el('input', { type: 'radio', name: 'vxs', checked: o.s === pick, disabled: !o.ok, onchange: () => { pick = o.s; } }),
      el('div', {}, el('b', { text: (o.s === 1 ? 'Original size, ' : '') + o.w + ' × ' + o.h }),
        el('small', { text: !o.ok ? 'Too large for this browser\'s video encoder.' : o.s === 1 ? 'The size the animation was made at.' : o.s < 1 ? 'Smaller file, faster export.' : 'Sharper, larger file, slower export.' })))));
    const fpsSel = el('select', {}, [24, 30, 60].map(f => el('option', { value: f, text: f + ' frames a second', selected: f === 30 })));
    fpsSel.onchange = () => { fps = +fpsSel.value; };
    const prog = el('div', { class: 'vx-prog', hidden: true }, el('i'));
    const msg = el('p', { class: 'small muted', text: total.toFixed(1) + ' s of animation. The page plays frame by frame unseen; nothing else changes.' });
    let cancel = false;
    const go = el('button', { class: 'primary', text: 'Export', onclick: async () => {
      go.disabled = true; prog.hidden = false;
      try {
        const blob = await renderVideo(mb, pick, fps, (k, n) => { prog.firstChild.style.width = (k / n * 100) + '%'; msg.textContent = 'Frame ' + k + ' of ' + n + '…'; }, () => cancel);
        if (!blob) { msg.textContent = 'Stopped.'; go.disabled = false; return; }
        const a = el('a', { href: URL.createObjectURL(blob), download: S.path.split('/').pop().replace(/(\.dc)?\.html?$/i, '') + '.mp4' });
        document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 8000);
        modalClose(); toast('Video saved to your downloads (' + Math.round(blob.size / 1024) + ' KB)');
      } catch (e) { msg.textContent = 'The export failed: ' + e.message; go.disabled = false; }
    } });
    modalOpen('Export video', el('div', {}, list, el('div', { class: 'field' }, el('label', { text: 'Frame rate' }), fpsSel), prog, msg,
      el('div', { class: 'row end' }, el('button', { text: 'Cancel', onclick: () => { cancel = true; modalClose(); } }), go)));
  }
  async function renderVideo(mb, scale, fps, onProgress, cancelled) {
    const ifr = el('iframe', { style: { position: 'fixed', left: '-20000px', top: '0', width: '2400px', height: '1600px', border: '0' } });
    document.body.append(ifr);
    let cap = null;
    try {
      ifr.src = pageUrl(S.project, S.path) + '?studio=1&export=1&t=' + Date.now();
      await new Promise((res, rej) => { ifr.onload = res; setTimeout(() => rej(new Error('the page did not load')), 30000); });
      const win = ifr.contentWindow, doc = win.document;
      if (doc.fonts && doc.fonts.ready) await doc.fonts.ready;
      await new Promise(r => setTimeout(r, 400));
      const all = [...doc.querySelectorAll('[' + VIDEO_ATTR + ']')];
      const root = all.find(e => !e.querySelector('[' + VIDEO_ATTR + ']'));
      if (!root) throw new Error('no animation stage on the page');
      const total = Math.min(300, parseFloat(root.getAttribute(VIDEO_ATTR)) || 0);
      const W = root.offsetWidth, H = root.offsetHeight;
      const cw = Math.round(W * scale / 2) * 2, ch = Math.round(H * scale / 2) * 2;
      cap = await makeCapturer(win, root);
      const canvas = document.createElement('canvas'); canvas.width = cw; canvas.height = ch;
      const g = canvas.getContext('2d');
      const output = new mb.Output({ format: new mb.Mp4OutputFormat({ fastStart: 'in-memory' }), target: new mb.BufferTarget() });
      const src = new mb.CanvasSource(canvas, { codec: 'avc', quality: new mb.Quality('high') });
      output.addVideoTrack(src, { frameRate: fps });
      await output.start();
      const n = Math.max(1, Math.round(total * fps));
      for (let i = 0; i < n; i++) {
        if (cancelled()) { await output.cancel(); return null; }
        const t = i / fps;
        root.dispatchEvent(new win.CustomEvent(SEEK_EVENT, { detail: { time: t, frame: i, fps, sync: true } }));
        const img = await cap(cw, ch);
        g.fillStyle = '#ffffff'; g.fillRect(0, 0, cw, ch);
        g.drawImage(img, 0, 0, cw, ch);
        await src.add(t, 1 / fps);
        if (i % 3 === 0 || i === n - 1) onProgress(i + 1, n);
      }
      await output.finalize();
      return new Blob([output.target.buffer], { type: 'video/mp4' });
    } finally { if (cap) cap.dispose(); ifr.remove(); }
  }
  window.__studioRenderVideo = renderVideo;   // for the test sweep
  // Copies the stage into a self-contained SVG picture: computed styles on every element, fonts and images inlined.
  async function makeCapturer(win, root) {
    const doc = win.document;
    const dataUrls = new Map();
    const toData = url => {
      if (!url || /^data:/.test(url)) return Promise.resolve(url);
      if (!dataUrls.has(url)) dataUrls.set(url, fetch(url).then(r => r.blob()).then(b => new Promise(res => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(b); })).catch(() => ''));
      return dataUrls.get(url);
    };
    const urlRe = /url\(\s*(["']?)([^"')]+)\1\s*\)/g;
    async function inlineUrls(css, base) {
      const urls = [...new Set([...css.matchAll(urlRe)].map(m => m[2]))];
      for (const u of urls) { const abs = new URL(u, base).href; const d = await toData(abs); css = css.split(u).join(d); }
      return css;
    }
    let fonts = '';
    async function walk(sheet) {
      let rules; try { rules = sheet.cssRules; } catch (e) { return; }
      for (const r of rules) {
        if (r.type === 3 && r.styleSheet) await walk(r.styleSheet);
        else if (r.type === 5) fonts += await inlineUrls(r.cssText, sheet.href || doc.baseURI) + '\n';
      }
    }
    for (const sh of doc.styleSheets) await walk(sh);
    // defaults: a fresh element of each tag in an empty document; inherited properties are always written
    const sandbox = el('iframe', { class: 'vx-sandbox', style: { position: 'fixed', left: '-30000px', top: '0', width: '100px', height: '100px', border: '0' } });
    document.body.append(sandbox);
    const sdoc = sandbox.contentDocument; sdoc.open(); sdoc.write('<!DOCTYPE html><html><body></body></html>'); sdoc.close();
    const defaults = new Map();
    const defaultOf = tag => {
      if (!defaults.has(tag)) {
        const e = sdoc.createElement(tag); sdoc.body.appendChild(e);
        const cs = sandbox.contentWindow.getComputedStyle(e), m = {};
        for (let i = 0; i < cs.length; i++) m[cs[i]] = cs.getPropertyValue(cs[i]);
        e.remove(); defaults.set(tag, m);
      }
      return defaults.get(tag);
    };
    const INHERITED = /^(color|font|font-family|font-size|font-style|font-weight|font-stretch|font-variant.*|font-feature-settings|font-kerning|line-height|letter-spacing|word-spacing|text-align|text-indent|text-transform|text-shadow|white-space|word-break|overflow-wrap|hyphens|visibility|direction|writing-mode|list-style.*|-webkit-text-fill-color|-webkit-text-stroke.*|text-rendering|-webkit-font-smoothing|tab-size|quotes|border-collapse|border-spacing|caption-side|fill|stroke|stroke-width)$/;
    const SKIP = /^(transition|animation|will-change|cursor|pointer-events|user-select|-webkit-user-select|caret-color|outline-offset|-webkit-tap-highlight-color|scroll-.*|overscroll-.*|content-visibility|contain-intrinsic.*)/;
    async function styleText(src, tag, pseudo) {
      const cs = win.getComputedStyle(src, pseudo || null), def = defaultOf(tag);
      let out = '';
      for (let i = 0; i < cs.length; i++) {
        const p = cs[i];
        if (SKIP.test(p)) continue;
        let v = cs.getPropertyValue(p);
        if (!INHERITED.test(p) && def[p] === v) continue;
        if (v.indexOf('url(') >= 0) v = await inlineUrls(v, doc.baseURI);
        out += p + ':' + v + ';';
      }
      return out;
    }
    const W = root.offsetWidth, H = root.offsetHeight;
    const capture = async function (cw, ch) {
      let pseudoCss = '', k = 0;
      async function copy(node) {
        if (node.nodeType === 3) return doc.createTextNode(node.data);
        if (node.nodeType !== 1) return null;
        const tag = node.tagName.toLowerCase();
        if (tag === 'script' || tag === 'style' || tag === 'link' || tag === 'template' || tag === 'noscript') return null;
        let out;
        if (tag === 'canvas') { out = doc.createElement('img'); try { out.src = node.toDataURL(); } catch (e) { /* tainted */ } }
        else out = doc.createElement(tag === 'html' || tag === 'body' ? 'div' : tag);
        if (tag === 'img') { const d = await toData(node.currentSrc || node.src); if (d) out.setAttribute('src', d); }
        if (node.namespaceURI === 'http://www.w3.org/2000/svg') out = node.cloneNode(true);
        let st = await styleText(node, tag === 'canvas' ? 'img' : tag);
        if (node === root) st += 'position:relative;left:0;top:0;margin:0;transform:none;box-shadow:none;zoom:1;';
        out.setAttribute('style', st);
        for (const ps of ['::before', '::after']) {
          const pc = win.getComputedStyle(node, ps);
          if (pc.content && pc.content !== 'none' && pc.content !== 'normal') { const cls = '__vx' + (++k); out.classList.add(cls); pseudoCss += '.' + cls + ps + '{' + (await styleText(node, 'span', ps)) + '}'; }
        }
        if (node.namespaceURI !== 'http://www.w3.org/2000/svg') for (const c of node.childNodes) { const x = await copy(c); if (x) out.appendChild(x); }
        return out;
      }
      const clone = await copy(root);
      const wrap = doc.createElement('div');   // serialized with xmlns="http://www.w3.org/1999/xhtml"
      wrap.setAttribute('style', 'width:' + W + 'px;height:' + H + 'px;overflow:hidden;position:relative;');
      const style = doc.createElement('style'); style.textContent = fonts + pseudoCss;
      wrap.appendChild(style); wrap.appendChild(clone);
      const xml = new XMLSerializer().serializeToString(wrap);
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + cw + '" height="' + ch + '" viewBox="0 0 ' + W + ' ' + H + '"><foreignObject x="0" y="0" width="' + W + '" height="' + H + '">' + xml + '</foreignObject></svg>';
      const img = new Image();
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
      await img.decode();
      return img;
    };
    capture.dispose = () => sandbox.remove();
    return capture;
  }

  // ------------------------------------------------------------ present
  // Open a page full size in its own window, to use it: the studio asks the browser for an app window (as the studio's
  // own window); without one, a pop-up window here.
  async function openPageWindow(project, path) {
    if (!path || !isHtml(path)) { toast('Open a page first.'); return; }
    try {
      const r = await api('openwin', { project, path });
      if (r.opened) { toast(prettyName(path) + ' opened in its own window.'); return; }
    } catch (e) { /* a studio started before v1.42.0, or no browser to start: a pop-up window instead */ }
    window.open(pageUrl(project, path), '_blank', 'popup,width=1500,height=950');
  }
  $('#openWinBtn').onclick = () => openPageWindow(S.project, S.path);

  $('#presentBtn').onclick = () => {
    if (!S.path || !isHtml(S.path)) { toast('Open a page to present it.'); return; }
    const start = KB.kind === 'deck' && KB.deck ? '&slide=' + (KB.deck.index + 1) : '';
    const ifr = el('iframe', { src: pageUrl(S.project, S.path) + '?studio=1&present=1' + start + '&t=' + Date.now(), title: 'Presenting' });
    const hud = el('div', { class: 'hud', text: 'Loading…' });
    const ov = el('div', { id: 'presentOv' }, ifr, hud, el('button', { class: 'x', text: 'Close (Esc)', onclick: () => end() }));
    document.body.append(ov);
    let cur = 0, total = 0;
    // the presenter view (its own window) follows the slides and can move them
    const chan = presentChannel();
    chan.onmessage = ev => { const d = ev.data || {}; if (typeof d.go === 'number') ifr.contentWindow.postMessage({ type: '__studio_present_go', index: d.go }, '*'); else if (d.hello) chan.postMessage({ at: cur, total }); };
    const onMsg = e => {
      if (e.source !== ifr.contentWindow || !e.data) return;
      if (e.data.type === '__studio_present_at') {
        cur = e.data.index; total = e.data.total;
        // a design without pages (an app's screen, a website) is shown as it is
        hud.textContent = total ? (KB.kind === 'deck' ? 'Slide ' : 'Page ') + (cur + 1) + ' of ' + total + ' · arrows to move · Esc to stop' : 'Esc to stop';
        chan.postMessage({ at: cur, total });
      }
      else if (e.data.type === '__studio_present_end') end();
    };
    const onKey = e => {
      e.stopPropagation();   // while presenting, no editor shortcut acts behind the slides
      if (e.key === 'Escape') { e.preventDefault(); end(); }
      else if (['ArrowRight', 'PageDown', ' ', 'ArrowDown'].includes(e.key)) { e.preventDefault(); ifr.contentWindow.postMessage({ type: '__studio_present_go', index: cur + 1 }, '*'); }
      else if (['ArrowLeft', 'PageUp', 'ArrowUp'].includes(e.key)) { e.preventDefault(); ifr.contentWindow.postMessage({ type: '__studio_present_go', index: cur - 1 }, '*'); }
    };
    const onFs = () => { if (!document.fullscreenElement) end(); };
    function end() {
      chan.postMessage({ ended: true }); chan.close();
      window.removeEventListener('message', onMsg); document.removeEventListener('keydown', onKey, true); document.removeEventListener('fullscreenchange', onFs);
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      ov.remove();
    }
    window.addEventListener('message', onMsg);
    document.addEventListener('keydown', onKey, true);
    if (ov.requestFullscreen) ov.requestFullscreen().then(() => document.addEventListener('fullscreenchange', onFs)).catch(() => {});
    ifr.addEventListener('load', () => { try { ifr.contentWindow.focus(); } catch (e) { /* ignore */ } });
  };

  // ------------------------------------------------------------ start
  if (!window.missed || !window.missed.now) try { sessionStorage.removeItem('studio.missed'); } catch (e) { /* nothing is kept here */ }   // (index.html counts there how often a file did not come)
  setMode('interact');
  loadEngine();
  route();
})();
