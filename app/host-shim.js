// Injected by Design Studio into pages shown in its canvas (only when the URL has ?studio=1).
// It supplies the host hooks that Claude Design pages call: window.omelette.writeFile
// (image slots and canvases save "<name>.state.json" beside the page), window.omelette.storage
// (kept in the project's data/storage.json) and window.claude.complete (the Claude API, when set up).
(function () {
  var me = document.currentScript;
  var project = me.getAttribute('data-project');
  var page = me.getAttribute('data-page');

  function post(api, body) {
    return fetch('/api/' + api, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Studio': '1' },
      body: JSON.stringify(Object.assign({ project: project, path: page }, body))
    }).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
        return j;
      });
    });
  }

  // ── Errors on the page (script errors, files that failed to load, console.error): kept for Claude's check step and
  //    shown in the studio with a "Send to Claude" button, as Claude Design does.
  var errs = [];
  window.__studioErrors = errs;
  var tellErr = null;
  function noteError(e) {
    if (errs.length >= 40) return;
    var key = e.kind + '|' + e.message + '|' + (e.where || '');
    if (errs.some(function (x) { return x.key === key; })) return;
    e.key = key; errs.push(e);
    clearTimeout(tellErr);
    tellErr = setTimeout(function () {
      try { window.parent.postMessage({ type: '__studio_page_errors', errors: errs.map(function (x) { return { kind: x.kind, message: x.message, where: x.where }; }) }, '*'); } catch (x) { /* alone */ }
    }, 250);
  }
  var short = function (u) { try { var p = new URL(u, location.href); return p.origin === location.origin ? decodeURIComponent(p.pathname.replace(/^\/p\/[^/]+\//, '')) : p.href; } catch (x) { return String(u || ''); } };
  window.addEventListener('error', function (ev) {
    var t = ev.target;
    if (t && t !== window && t.tagName) {   // a file that failed to load
      var src = t.currentSrc || t.src || t.href || '';
      if (!src || /favicon\.ico$/.test(src)) return;
      noteError({ kind: 'missing file', message: t.tagName.toLowerCase() + ' could not load ' + short(src), where: short(src) });
      return;
    }
    noteError({ kind: 'script error', message: String(ev.message || 'Script error'), where: ev.filename ? short(ev.filename) + ':' + ev.lineno : '' });
  }, true);
  window.addEventListener('unhandledrejection', function (ev) {
    var r = ev.reason;
    noteError({ kind: 'script error', message: 'Unhandled promise rejection: ' + (r && r.message ? r.message : String(r)), where: '' });
  });
  var cerr = console.error;
  console.error = function () {
    try { noteError({ kind: 'console.error', message: Array.prototype.map.call(arguments, function (a) { return a && a.message ? a.message : typeof a === 'string' ? a : JSON.stringify(a); }).join(' ').slice(0, 400), where: '' }); } catch (x) { /* ignore */ }
    return cerr.apply(console, arguments);
  };

  // Print copies call window.print() as soon as they load. In the editor that would open the print
  // dialog over the canvas every time; hold it back and let the studio's Print / PDF button print.
  var realPrint = window.print.bind(window);
  window.__studioRealPrint = realPrint;
  window.print = function () {
    try { window.parent.postMessage({ type: '__studio_print_held' }, '*'); } catch (e) { /* not in the studio */ }
  };

  var store = {};
  post('storage', { op: 'get' }).then(function (j) { store = j.data || {}; }).catch(function () {});

  window.omelette = window.omelette || {};
  window.omelette.writeFile = function (name, content) {
    return post('writestate', { name: String(name), content: typeof content === 'string' ? content : String(content) });
  };
  window.omelette.storage = {
    getItem: function (k) { return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
    setItem: function (k, v) { store[k] = v; return post('storage', { op: 'set', key: k, value: v }); },
    removeItem: function (k) { delete store[k]; return post('storage', { op: 'remove', key: k }); }
  };
  // ?hl=<css selector>: outline one element (used when the studio shows Claude the page).
  var hl = new URLSearchParams(location.search).get('hl');
  if (hl) {
    var tries = 0;
    var timer = setInterval(function () {
      var e = null;
      try { e = document.querySelector(hl); } catch (x) { clearInterval(timer); return; }
      if (e) {
        e.style.setProperty('outline', '3px solid #e0402a', 'important');
        e.style.setProperty('outline-offset', '2px', 'important');
        clearInterval(timer);
      } else if (++tries > 80) clearInterval(timer);
    }, 100);
  }

  // ── Pages and measurements, for the studio's checks, Present mode and slide export ──
  // the paper sizes a page can be (72 and 96 px per inch), for designs whose pages carry no page markup
  var PAPER_PX = ['612x792', '792x612', '816x1056', '1056x816', '360x504', '504x360', '288x432', '432x288', '180x288', '288x180',
    '288x792', '660x840', '1920x1080', '1280x720', '1080x1080', '1080x1350', '1080x1920', '900x1200'];
  function studioPages() {
    var big = function (e) { var r = e.getBoundingClientRect(); return r.width >= 100 && r.height >= 100; };   // small cards count (a 2.5 x 4 in label is 180 x 288)
    var outermost = function (all) { return all.filter(function (e) { return !all.some(function (o) { return o !== e && o.contains(e); }); }); };
    var find = function (sel) {
      return Array.prototype.slice.call(document.querySelectorAll(sel)).filter(function (e) { return big(e) && !e.closest('#__studio_layer'); });
    };
    var all = find('[data-dc-page], doc-page section.page, doc-page > section, section.page, deck-stage > section:not([data-deck-skip]), phone-frame, browser-window, watercolor-painting, [data-om-exportable-video-with-duration-secs], article, .slide, .page');
    if (!all.length) all = find('[class$="-page"], [class*="-page "], [class$="-sheet"], [class*="-sheet "]');   // e.g. <div class="flyer-page">
    if (all.length) return outermost(all);
    // a flowing document (doc-page with no page sections): its sheet, drawn inside the component
    var dps = Array.prototype.slice.call(document.querySelectorAll('doc-page')).map(function (dp) {
      return dp.shadowRoot && (dp.shadowRoot.querySelector('.sheet') || null);
    }).filter(function (s) { return s && big(s); });
    if (dps.length) return dps;
    // boxes exactly a paper size (a Letter sign written as a plain div)
    var sized = Array.prototype.slice.call(document.body.querySelectorAll('div, section, main, figure')).filter(function (e) {
      if (e.closest('#__studio_layer')) return false;
      var r = e.getBoundingClientRect();
      return PAPER_PX.indexOf(Math.round(r.width) + 'x' + Math.round(r.height)) >= 0;
    });
    if (sized.length) return outermost(sized);
    // No page markup (social tiles, cards laid out side by side): fixed-size artboards, i.e. boxes whose own
    // style gives a width and a height in px and a shadow, as Claude Design laid out several formats on one canvas.
    all = Array.prototype.slice.call(document.querySelectorAll('[style*="height"][style*="width"][style*="box-shadow"]')).filter(function (e) {
      var st = e.style;
      return /px$/.test(st.width) && /px$/.test(st.height) && big(e);
    });
    return outermost(all);
  }
  window.__studioPages = studioPages;

  function measureHooks() {
    var out = [];
    var cands = Array.prototype.slice.call(document.querySelectorAll('div[style*="--accent"], span[style*="--accent"]'));
    cands.forEach(function (hook) {
      var hb = hook.getBoundingClientRect();
      var pos = getComputedStyle(hook).position;
      if (pos !== 'absolute' || hb.width > 24 || hb.height > 80 || hb.width < 1) return;
      // The headline this bar belongs to: the nearby one whose first line the bar sits beside, just to its right.
      var scope = hook.parentElement;
      for (var up = 1; up < 3 && scope && scope.parentElement && scope !== document.body; up++) scope = scope.parentElement;
      if (!scope) return;
      var cy = (hb.top + hb.bottom) / 2, h = null, bestD = Infinity;
      Array.prototype.forEach.call(scope.querySelectorAll('h1, h2, .headline'), function (c) {
        var r = c.getBoundingClientRect(), f = parseFloat(getComputedStyle(c).fontSize) || 16;
        if (!r.height || r.left < hb.right - 2 || r.left - hb.right > 4 * f) return;
        var lineBottom = Math.min(r.bottom, r.top + f * 1.6);
        var d = cy < r.top ? r.top - cy : (cy > lineBottom ? cy - lineBottom : 0);
        if (d < bestD) { bestD = d; h = c; }
      });
      if (!h || bestD > 2) return;   // beside no headline's first line: not a headline hook
      var cs = getComputedStyle(h), F = parseFloat(cs.fontSize);
      var initial = (h.textContent || '').trim().charAt(0);
      if (!initial) return;
      var probe = document.createElement('span');
      probe.textContent = initial;
      probe.style.cssText = 'font:' + cs.fontStyle + ' ' + cs.fontWeight + ' ' + F + 'px ' + cs.fontFamily + ';letter-spacing:' + cs.letterSpacing + ';position:absolute;visibility:hidden;white-space:pre';
      document.body.appendChild(probe);
      var advance = probe.getBoundingClientRect().width;
      probe.remove();
      var ctx = document.createElement('canvas').getContext('2d');
      ctx.font = cs.fontStyle + ' ' + cs.fontWeight + ' ' + F + 'px ' + cs.fontFamily;
      var m = ctx.measureText(initial);
      var mark = document.createElement('span');
      mark.style.cssText = 'display:inline-block;width:0;height:0';
      h.insertBefore(mark, h.firstChild);
      var baseline = mark.getBoundingClientRect().top;
      mark.remove();
      var top0 = h.getBoundingClientRect().top;
      var page = studioPages().filter(function (pg) { return pg.contains(hook); })[0];
      var inset = h.getBoundingClientRect().left - (page ? page.getBoundingClientRect().left : 0);
      out.push({
        headline: (h.textContent || '').trim().slice(0, 60), font: cs.fontFamily.split(',')[0].replace(/["']/g, '') + ' ' + cs.fontWeight + ' ' + cs.fontStyle, size: F,
        hookTop: +(hb.top - top0).toFixed(1), capLine: +(baseline - m.actualBoundingBoxAscent - top0).toFixed(1),
        hookBottom: +(hb.bottom - top0).toFixed(1), baseline: +(baseline - top0).toFixed(1),
        hookWidth: +hb.width.toFixed(2), advance: +advance.toFixed(2), widthTarget: Math.round(advance / 3 * 2) / 2,
        hookLeft: +(hb.left - (page ? page.getBoundingClientRect().left : 0)).toFixed(1),
        gap: +(inset - hb.width - (hb.left - (page ? page.getBoundingClientRect().left : 0))).toFixed(1)
      });
    });
    return out;
  }

  var params = new URLSearchParams(location.search);
  // ?report=<token>: also send what the page reports (its measure, its PowerPoint text) back to the studio, for when the
  // headless browser's DOM dump comes back empty
  function reportBack(meta) {
    var token = params.get('report');
    if (!token) return;
    try {
      fetch('/api/report?token=' + encodeURIComponent(token), { method: 'POST', keepalive: true,
        headers: { 'X-Studio': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ name: meta.name, content: meta.content }) });
    } catch (e) { /* the DOM dump may still carry it */ }
  }
  function whenSettled(fn) {
    var t0 = Date.now();
    (function wait() {
      var root = document.getElementById('dc-root');
      var ready = root ? root.children.length > 0 : document.readyState === 'complete';
      if ((ready && Date.now() - t0 > 600) || Date.now() - t0 > 6000) {
        (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(function () { setTimeout(fn, 150); });
      } else setTimeout(wait, 100);
    })();
  }
  // What each kind must get right, checked in the render (Claude reads these in its check step).
  function kindChecks() {
    var out = [];
    var deck = document.querySelector('deck-stage');
    if (deck) {
      var secs = Array.prototype.filter.call(deck.children, function (c) { return c.tagName === 'SECTION'; });
      var noNotes = [];
      secs.forEach(function (s, i) {
        var small = 0, where = '';
        Array.prototype.forEach.call(s.querySelectorAll('*'), function (e) {
          var hasText = Array.prototype.some.call(e.childNodes, function (n) { return n.nodeType === 3 && n.data.trim(); });
          if (!hasText) return;
          var cs = getComputedStyle(e);
          if (cs.display === 'none' || cs.visibility === 'hidden') return;
          var f = parseFloat(cs.fontSize);
          if (f < 24 && (!small || f < small)) { small = f; where = (e.textContent || '').trim().slice(0, 40); }
        });
        if (small) out.push('Slide ' + (i + 1) + ' has text at ' + small + ' px ("' + where + '"): slides need 24 px or more.');
        if (!s.getAttribute('data-speaker-notes')) noNotes.push(i + 1);
      });
      if (noNotes.length) out.push('Slides without speaker notes: ' + noNotes.join(', ') + ' (write what the presenter says in data-speaker-notes).');
    }
    var usesAnim = !!window.AnimStage || !!document.querySelector('script[src*="anim-stage"]');
    var root = document.querySelector('[data-om-exportable-video-with-duration-secs]');
    if (usesAnim && !root) out.push('Problem: the animation never started (AnimStage.mount did not run, or threw an error), so it has no timeline and cannot be exported as video.');
    if (root) {
      var dur = parseFloat(root.getAttribute('data-om-exportable-video-with-duration-secs'));
      out.push('Animation: ' + dur + ' s long' + (root.getAttribute('data-anim-scenes') ? ', scenes ' + JSON.parse(root.getAttribute('data-anim-scenes')).map(function (s) { return s.name + ' ' + s.play + ' s'; }).join(', ') : '') + '.');
    }
    var wc = document.querySelector('watercolor-painting');
    if (wc) {
      var err = wc.shadowRoot && wc.shadowRoot.querySelector('.err');
      if (err) out.push('Problem: ' + err.textContent);
      else if (!wc.ops) out.push('Problem: the watercolor sheet has no painting (its paint function never ran, or painted nothing).');
      else out.push('Watercolor: ' + wc.ops + ' brush strokes on a ' + wc.getAttribute('width') + ' x ' + wc.getAttribute('height') + ' sheet.');
    }
    var stage3d = document.querySelector('three-d-stage');
    if (stage3d && !stage3d.object) out.push('Problem: the 3D stage shows no model (stage.setObject never ran, the model script threw an error, or three.js could not load from the internet).');
    if (document.querySelector('meta[name="x-apple-disable-message-reformatting"]') || document.querySelector('article.email')) {
      var bytes = new Blob([document.documentElement.outerHTML]).size;
      if (bytes > 100000) out.push('Problem: the email is ' + Math.round(bytes / 1024) + ' KB; Gmail cuts off mail over about 100 KB.');
      var scripts = Array.prototype.filter.call(document.scripts, function (s) { return !s.hasAttribute('data-studio-injected'); }).length;
      if (scripts) out.push('Problem: the email has ' + scripts + ' script(s); mail programs remove scripts.');
    }
    return out;
  }

  // ── Editable PowerPoint: the text blocks and plain images of each page, so the studio can rebuild them as real
  //    PowerPoint text boxes and pictures over a picture of everything else (?pptx=1 reads them, ?pptxbg=1 hides them).
  var FONT_SWAP = params.get('pptxfont') === 'web';
  // common fonts: each element keeps its kind of type (a sans stack becomes Arial, a serif stack Georgia)
  function swapFonts(page) {
    if (!FONT_SWAP || page.hasAttribute('data-fonts-swapped')) return;
    var list = [page].concat(Array.prototype.slice.call(page.querySelectorAll('*')));
    var want = list.map(function (el) {
      var f = getComputedStyle(el).fontFamily.toLowerCase();
      return /monospace|courier|consolas/.test(f) ? '"Courier New", monospace' : (/(^|,)\s*serif\s*$/.test(f) || /georgia|times|garamond|serif"?\s*$/.test(f.replace(/sans-serif/g, ''))) ? 'Georgia, "Times New Roman", serif' : 'Arial, Helvetica, sans-serif';
    });
    list.forEach(function (el, i) { el.style.setProperty('font-family', want[i], 'important'); });
    page.setAttribute('data-fonts-swapped', '');
  }
  function isBlockish(cs) { return !/^inline$|^contents$/.test(cs.display); }
  // a raised or lowered inline element: <sup>/<sub>, vertical-align super/sub, or a length (vertical-align: 0.45em)
  function raised(n) {
    if (n.tagName === 'SUP') return 'super';
    if (n.tagName === 'SUB') return 'sub';
    var va = getComputedStyle(n).verticalAlign;
    if (va === 'super') return 'super';
    if (va === 'sub') return 'sub';
    var v = parseFloat(va);
    if (/px$|em$|%$/.test(va) && v) return v > 0 ? 'super' : 'sub';
    return '';
  }
  function effOpacity(el, page) { var o = 1; for (var n = el; n && n !== page.parentElement; n = n.parentElement) o *= parseFloat(getComputedStyle(n).opacity) || 0; return o; }
  function hidden(el) {
    for (var n = el; n && n.nodeType === 1; n = n.parentElement) { var cs = getComputedStyle(n); if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return true; }
    return false;
  }
  function straight(el, page) {   // no rotation or skew between the element and its page
    for (var n = el; n && n !== page; n = n.parentElement) { var t = getComputedStyle(n).transform; if (t && t !== 'none') { var m = t.match(/matrix\(([^)]+)\)/); if (!m) return false; var v = m[1].split(',').map(parseFloat); if (Math.abs(v[1]) > 1e-3 || Math.abs(v[2]) > 1e-3) return false; } }
    return true;
  }
  function pptxPlan(page) {
    swapFonts(page);
    var pr = page.getBoundingClientRect(), texts = [], images = [], textEls = [], imgEls = [];
    var all = page.querySelectorAll('*');
    Array.prototype.forEach.call(all, function (el) {
      if (el.closest('svg') || el.closest('#__studio_layer') || hidden(el)) return;
      var tag = el.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TEMPLATE') return;
      var cs = getComputedStyle(el);
      if (tag === 'IMG') {
        var r = el.getBoundingClientRect();
        if (r.width < 2 || r.height < 2 || !straight(el, page)) return;
        var src = el.currentSrc || el.src || '';
        var okType = (src.indexOf(location.origin + '/p/') === 0 && /\.(png|jpe?g|gif)(\?|#|$)/i.test(src)) || /^data:image\/(png|jpe?g|gif)[;,]/i.test(src);
        if (!okType) return;   // PowerPoint's own image types only; anything else stays in the slide's picture
        // only when nothing is painted over it
        var top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        if (top && top !== el && !el.contains(top) && !(top.textContent || '').trim()) return;
        images.push({ src: src.replace(location.origin, ''), x: r.left - pr.left, y: r.top - pr.top, w: r.width, h: r.height,
          nw: el.naturalWidth, nh: el.naturalHeight, fit: cs.objectFit, pos: cs.objectPosition, opacity: effOpacity(el, page) });
        imgEls.push(el);
        return;
      }
      if (!isBlockish(cs)) return;
      // the block's own inline content: its text nodes and the inline elements inside it (blocks inside are separate)
      var runs = [], textNodes = [];
      (function walk(node, style) {
        Array.prototype.forEach.call(node.childNodes, function (c) {
          if (c.nodeType === 3) {
            if (!c.data.length) return;
            runs.push({ text: c.data, el: style }); textNodes.push(c);
          } else if (c.nodeType === 1) {
            if (c.tagName === 'BR') { runs.push({ br: true }); return; }
            if (c.tagName === 'SCRIPT' || c.tagName === 'STYLE' || c.closest('svg')) return;
            var ccs = getComputedStyle(c);
            if (ccs.display === 'none') return;
            if (isBlockish(ccs)) return;
            walk(c, c);
          }
        });
      })(el, el);
      if (!textNodes.some(function (t) { return t.data.trim(); })) return;
      if (!straight(el, page)) return;
      var range = document.createRange(), x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, lines = {};
      textNodes.forEach(function (t) {
        range.selectNodeContents(t);
        Array.prototype.forEach.call(range.getClientRects(), function (q) {
          if (q.width < 0.5) return;
          x0 = Math.min(x0, q.left); y0 = Math.min(y0, q.top); x1 = Math.max(x1, q.right); y1 = Math.max(y1, q.bottom); lines[Math.round(q.top)] = 1;
        });
      });
      if (!isFinite(x0)) return;
      if (x1 < pr.left || x0 > pr.right || y1 < pr.top || y0 > pr.bottom) return;
      var er = el.getBoundingClientRect();
      var padL = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth), padR = parseFloat(cs.paddingRight) + parseFloat(cs.borderRightWidth);
      var padT = parseFloat(cs.paddingTop) + parseFloat(cs.borderTopWidth);
      var fsz = parseFloat(cs.fontSize), lh = cs.lineHeight === 'normal' ? fsz * 1.2 : parseFloat(cs.lineHeight);
      var nLines = Object.keys(lines).length;
      var cl = er.left + padL, cr = er.right - padR;
      var single = nLines <= 1;
      var bx = single ? x0 : cl, bw = single ? (x1 - x0) : (cr - cl);
      var align = cs.textAlign === 'center' ? 'ctr' : (cs.textAlign === 'right' || cs.textAlign === 'end') ? 'r' : cs.textAlign === 'justify' ? 'just' : 'l';
      if (single) { var slack = Math.max(6, bw * 0.06); if (align === 'ctr') { bx -= slack / 2; } else if (align === 'r') { bx -= slack; } bw += slack; }
      var bullet = cs.display === 'list-item' && cs.listStyleType !== 'none' ? (cs.listStyleType === 'decimal' ? 'decimal' : 'disc') : null;
      var num = 0;
      if (bullet === 'decimal') { num = parseInt((el.parentElement && el.parentElement.getAttribute('start')) || '1', 10) || 1; for (var sib = el.previousElementSibling; sib; sib = sib.previousElementSibling) if (sib.tagName === 'LI') num++; }
      var items = runs.map(function (ru) {
        if (ru.br) return { br: true };
        var s = getComputedStyle(ru.el);
        var white = /pre/.test(s.whiteSpace);
        // a raised or lowered run (®, footnote marks) is given its line's size: PowerPoint shrinks super/subscript itself
        var base = ru.el;
        while (base && base !== el && raised(base)) base = base.parentElement;
        return { text: white ? ru.text : ru.text.replace(/\s+/g, ' '), font: s.fontFamily.split(',')[0].replace(/["']/g, '').trim(), size: parseFloat(getComputedStyle(base || ru.el).fontSize),
          weight: parseInt(s.fontWeight, 10) || 400, italic: s.fontStyle === 'italic' || s.fontStyle === 'oblique', color: s.color,
          spacing: s.letterSpacing === 'normal' ? 0 : parseFloat(s.letterSpacing) || 0, caps: s.textTransform === 'uppercase',
          underline: /underline/.test(s.textDecorationLine || s.textDecoration), opacity: effOpacity(ru.el, page),
          valign: (function () { for (var n = ru.el; n && n !== el.parentElement; n = n.parentElement) { var va = raised(n); if (va) return va; if (n === el) break; } return ''; })() };
      });
      // collapse spaces at the ends of the block, as the browser does
      for (var a = 0; a < items.length && !items[a].br; a++) { items[a].text = items[a].text.replace(/^\s+/, ''); if (items[a].text) break; }
      for (var z = items.length - 1; z >= 0 && !items[z].br; z--) { items[z].text = items[z].text.replace(/\s+$/, ''); if (items[z].text) break; }
      // the box starts at the block's content top, unless the block's own text starts lower (a block child, such as a
      // display:block label, comes first): then at the text's first line, less its half-leading
      var top = er.top + padT;
      if (y0 - top > lh * 0.6) top = y0 - Math.max(0, (lh - (single ? y1 - y0 : fsz * 1.15)) / 2);
      else if (single) top = Math.min(top, y0);
      texts.push({ x: bx - pr.left, y: top - pr.top, w: bw, h: Math.max(y1 - y0, lh), single: single,
        align: align, lineHeight: lh, bullet: bullet, num: num, indent: bullet ? Math.max(fsz * 1.1, parseFloat(cs.paddingLeft) || 0) : 0, runs: items.filter(function (i) { return i.br || i.text; }) });
      textEls.push(el);
    });
    return { w: Math.round(pr.width), h: Math.round(pr.height), texts: texts, images: images, textEls: textEls, imgEls: imgEls };
  }
  if (params.get('pptx') === '1') {
    whenSettled(function () {
      setTimeout(function () {
        var out = studioPages().map(function (pg) { var p = pptxPlan(pg); return { w: p.w, h: p.h, texts: p.texts, images: p.images }; });
        var meta = document.createElement('meta');
        meta.name = 'studio-pptx';
        meta.content = JSON.stringify({ pages: out, fonts: FONT_SWAP ? 'web' : 'brand' });
        document.head.appendChild(meta);
        reportBack(meta);
      }, 300);
    });
  }
  if (params.get('pptxbg') === '1') {
    // the picture under the editable text: the same page with its text glyphs and plain images taken out
    whenSettled(function () {
      studioPages().forEach(function (pg) {
        var p = pptxPlan(pg);
        p.textEls.forEach(function (el) {
          el.style.setProperty('-webkit-text-fill-color', 'transparent', 'important');
          el.style.setProperty('text-decoration-color', 'transparent', 'important');
          el.style.setProperty('text-shadow', 'none', 'important');
          Array.prototype.forEach.call(el.querySelectorAll('*'), function (c) { if (!isBlockish(getComputedStyle(c))) { c.style.setProperty('-webkit-text-fill-color', 'transparent', 'important'); c.style.setProperty('text-decoration-color', 'transparent', 'important'); } });
          if (getComputedStyle(el).display === 'list-item') el.style.setProperty('list-style-type', 'none', 'important');
        });
        p.imgEls.forEach(function (el) { el.style.setProperty('visibility', 'hidden', 'important'); });
      });
      document.documentElement.setAttribute('data-pptx-bg', '');
    });
  }

  if (params.get('measure') === '1') {
    whenSettled(function () {
      setTimeout(function () {
        // an animation stage clips motion that starts or ends off frame (a camera push, an entrance): not an overflow
        var pages = studioPages().map(function (pg) {
          var r = pg.getBoundingClientRect();
          var anim = pg.hasAttribute('data-om-exportable-video-with-duration-secs');
          return { w: Math.round(r.width), h: Math.round(r.height), scrollH: anim ? Math.round(r.height) : pg.scrollHeight };
        });
        var checks = [];
        try { checks = kindChecks(); } catch (e) { checks = ['The kind checks failed: ' + e.message]; }
        var meta = document.createElement('meta');
        meta.name = 'studio-measure';
        var errors = errs.map(function (x) { return x.kind + ': ' + x.message + (x.where && x.message.indexOf(x.where) < 0 ? ' (' + x.where + ')' : ''); });
        meta.content = JSON.stringify({ pages: pages, hooks: measureHooks(), checks: checks, errors: errors });
        document.head.appendChild(meta);
        reportBack(meta);
      }, document.querySelector('three-d-stage') ? 2500 : 0);
    });
  }
  // ?only=N: show page N alone at the top left (for slide export); ?present=1 is driven by the studio
  function isolate(i, fit) {
    var pages = studioPages();
    if (!pages.length) return 0;
    i = Math.max(0, Math.min(pages.length - 1, i));
    var st = document.getElementById('__studio_isolate') || document.createElement('style');
    st.id = '__studio_isolate';
    st.textContent = 'html,body{margin:0!important;overflow:hidden!important;background:' + (fit ? '#111' : '#fff') + '!important}' +
      'body *{visibility:hidden!important}[data-studio-show],[data-studio-show] *{visibility:visible!important}' +
      '#__studio_layer{display:none!important}';
    document.head.appendChild(st);
    pages.forEach(function (pg) {
      if (pg.hasAttribute('data-studio-orig-style')) { pg.setAttribute('style', pg.getAttribute('data-studio-orig-style')); }
      pg.removeAttribute('data-studio-show');
    });
    var pg = pages[i];
    // a page drawn inside a component (a flowing doc-page's sheet): the component shows, and the sheet is made
    // visible directly (the page's own stylesheet cannot reach inside the component)
    var host = pg.getRootNode && pg.getRootNode().host;
    document.querySelectorAll('[data-studio-show-host]').forEach(function (h) { h.removeAttribute('data-studio-show'); h.removeAttribute('data-studio-show-host'); });
    if (host) { host.setAttribute('data-studio-show', ''); host.setAttribute('data-studio-show-host', ''); pg.style.setProperty('visibility', 'visible', 'important'); }
    if (!pg.hasAttribute('data-studio-orig-style')) pg.setAttribute('data-studio-orig-style', pg.getAttribute('style') || '');
    var w = pg.offsetWidth, h = pg.offsetHeight;
    var s = 1, x = 0, y = 0;
    if (fit) {
      s = Math.min(window.innerWidth / w, window.innerHeight / h);
      x = (window.innerWidth - w * s) / 2; y = (window.innerHeight - h * s) / 2;
    }
    pg.setAttribute('data-studio-show', '');
    pg.style.setProperty('position', 'fixed', 'important');
    pg.style.setProperty('left', x + 'px', 'important');
    pg.style.setProperty('top', y + 'px', 'important');
    pg.style.setProperty('margin', '0', 'important');
    pg.style.setProperty('box-shadow', 'none', 'important');
    pg.style.setProperty('transform-origin', '0 0', 'important');
    pg.style.setProperty('transform', 'scale(' + s + ')', 'important');
    pg.style.setProperty('z-index', '2147483646', 'important');
    return pages.length;
  }
  window.__studioIsolate = isolate;
  // ?el=<css selector>: one element alone at the top left, at its own size (Export › PNG of the selected element)
  if (params.get('el')) {
    whenSettled(function () {
      var target = null;
      try { target = document.querySelector(params.get('el')); } catch (e) { target = null; }
      if (!target) { document.documentElement.setAttribute('data-studio-el-missing', ''); return; }
      var r = target.getBoundingClientRect();
      target.style.setProperty('width', r.width + 'px', 'important');
      target.style.setProperty('height', r.height + 'px', 'important');
      target.style.setProperty('box-sizing', 'border-box', 'important');
      var st = document.createElement('style');
      st.textContent = 'html,body{margin:0!important;overflow:hidden!important;background:transparent!important}body *{visibility:hidden!important}' +
        '[data-studio-show],[data-studio-show] *{visibility:visible!important}#__studio_layer{display:none!important}';
      document.head.appendChild(st);
      target.setAttribute('data-studio-show', '');
      ['position:fixed', 'left:0', 'top:0', 'margin:0', 'transform:none', 'z-index:2147483646'].forEach(function (d) { var kv = d.split(':'); target.style.setProperty(kv[0], kv[1], 'important'); });
      document.documentElement.setAttribute('data-studio-isolated', '');
    });
  }
  if (params.get('only') != null) {
    whenSettled(function () { isolate(parseInt(params.get('only'), 10) || 0, false); document.documentElement.setAttribute('data-studio-isolated', ''); });
  }
  // Slide decks (deck-stage, and Claude Design's deck starter) post {slideIndexChanged} to their own window on every
  // change: pass it on to the studio, which shows the slide's speaker notes and keeps the presenter view in step.
  window.addEventListener('message', function (e) {
    var d = e.data;
    if (e.source !== window || !d || typeof d !== 'object' || typeof d.slideIndexChanged !== 'number' || d.type) return;
    var deck = document.querySelector('deck-stage');
    var slides = deck ? Array.prototype.filter.call(deck.children, function (c) { return c.tagName === 'SECTION'; }) : [];
    var s = slides[d.slideIndexChanged];
    var out = { type: '__deck_slide', index: d.slideIndexChanged, total: typeof d.deckTotal === 'number' ? d.deckTotal : slides.length,
      skipped: d.deckSkipped || [], notes: s ? (s.getAttribute('data-speaker-notes') || '') : '', label: s ? (s.getAttribute('data-label') || '') : '' };
    try { window.parent.postMessage(out, '*'); } catch (x) { /* alone */ }
    if (params.get('present') === '1') { try { window.parent.postMessage({ type: '__studio_present_at', index: out.index, total: out.total, notes: out.notes }, '*'); } catch (x) { /* alone */ } }
  });
  window.addEventListener('message', function (e) {
    var d = e.data, deck = document.querySelector('deck-stage');
    if (!deck || !d || typeof d !== 'object') return;
    if (d.type === '__studio_present_go' && typeof d.index === 'number' && deck.goTo) deck.goTo(d.index);
  });

  if (params.get('present') === '1') {
    // A deck (deck-stage) presents itself: full screen, its own keys and clicks; the studio only hears where it is.
    var isDeck = function () { return !!document.querySelector('deck-stage'); };
    var cur = 0;
    var go = function (n) { if (isDeck()) return; var total = isolate(n, true); cur = Math.max(0, Math.min(total - 1, n)); try { window.parent.postMessage({ type: '__studio_present_at', index: cur, total: total }, '*'); } catch (e) { /* alone */ } };
    whenSettled(function () { go(0); });
    window.addEventListener('message', function (e) { if (e.data && e.data.type === '__studio_present_go') go(e.data.index); });
    window.addEventListener('resize', function () { go(cur); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { try { window.parent.postMessage({ type: '__studio_present_end' }, '*'); } catch (x) { /* alone */ } return; }
      if (isDeck()) return;
      if (['ArrowRight', 'PageDown', ' ', 'ArrowDown'].indexOf(e.key) >= 0) { e.preventDefault(); go(cur + 1); }
      else if (['ArrowLeft', 'PageUp', 'ArrowUp'].indexOf(e.key) >= 0) { e.preventDefault(); go(cur - 1); }
    });
    document.addEventListener('click', function () { if (!isDeck()) go(cur + 1); });
  }

  window.claude = window.claude || {};
  if (!window.claude.complete) {
    window.claude.complete = function (prompt) {
      return post('complete', { prompt: typeof prompt === 'string' ? prompt : JSON.stringify(prompt) })
        .then(function (j) { return j.text; });
    };
  }
})();
