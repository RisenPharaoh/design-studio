// Injected by Design Studio into pages shown in its canvas (only when the URL has ?studio=1).
// It supplies the host hooks that Claude Design pages call: window.omelette.writeFile
// (image slots and canvases save "<name>.state.json" beside the page), window.omelette.storage
// (kept in the project's data/storage.json) and window.claude.complete (the Claude API, when set up).
(function () {
  var me = document.currentScript;
  var project = me.getAttribute('data-project');
  var page = me.getAttribute('data-page');

  // A PDF is printed some time after the page has drawn. What it drew in 3D is gone from the canvas by then, and the PDF had an empty box, unless
  // the canvas is told to keep it
  if (/[?&]print=1(&|$)/.test(location.search)) {
    var drawing = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (kind, how) {
      return drawing.call(this, kind, /^(experimental-)?webgl/.test(kind) ? Object.assign({}, how, { preserveDrawingBuffer: true }) : how);
    };
  }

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
  //    shown in the studio with an "Ask Claude to fix these" button.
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
  // What the studio does before a page is printed (see ownSheets) comes after what the page does itself then: it may show all of its slides.
  // One that waits for the paper itself changes too late for that. (Two of the studio's own components draw their last picture then, which changes no place.)
  var onPaper = false, atPrint = null, listen = window.addEventListener, mediaOf = window.matchMedia;
  function printLast() { if (atPrint) { window.removeEventListener('beforeprint', atPrint); listen.call(window, 'beforeprint', atPrint); } }
  window.addEventListener = function (type) { var done = listen.apply(this, arguments); if (type === 'beforeprint') printLast(); return done; };
  window.matchMedia = function (query) { if (/print/.test(query) && !/(anim-stage|watercolor-kit)\.js/.test(new Error().stack)) onPaper = true; return mediaOf.apply(this, arguments); };
  listen.call(window, 'load', printLast);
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
    // its own size, whatever the zoom of the canvas it lies on
    var size = function (e) { var r = e.getBoundingClientRect(); return { w: wide(e) || Math.round(r.width), h: high(e) || Math.round(r.height) }; };
    var big = function (e) { var s = size(e); return s.w >= 100 && s.h >= 100; };   // small cards count (a 2.5 x 4 in label is 180 x 288)
    var outermost = function (all) { return all.filter(function (e) { return !all.some(function (o) { return o !== e && o.contains(e); }); }); };
    var find = function (sel) {
      return Array.prototype.slice.call(document.querySelectorAll(sel)).filter(function (e) { return big(e) && !e.closest('#__studio_layer'); });
    };
    var all = find('[data-dc-page], doc-page section.page, doc-page > section, section.page, deck-stage > section:not([data-deck-skip]), phone-frame, browser-window, watercolor-painting, [data-om-exportable-video-with-duration-secs], article, .slide, .page');
    // An article that nothing else marks as a page is also what the cards of an app screen are made of, and cards are part of their
    // screen. One that is all there is counts as the page, whatever articles are in it (a post with its comments). Of several, one looks
    // like a page when it is named as a screen, has a paper or screen size, is as big as a page, or was given both a width and a height
    // (or a least height) in px, as a business card, a ticket or a phone's screen is (a card on a screen takes its size from its column
    // and its text). A width is enough when nothing is written outside of the articles, no heading and no menu. When most of such
    // articles that are not inside another page are none of these, they are cards, and only the named ones count.
    var loose = all.filter(function (e) { return e.tagName === 'ARTICLE' && !e.matches('[data-dc-page], [data-om-exportable-video-with-duration-secs], .slide, .page'); });
    var apart = loose.filter(function (e) { return !all.some(function (o) { return o !== e && o.contains(e); }); });
    var written;
    var beside = function () {   // looked up once: it goes through all the text. What nobody sees (a label for screen readers, a closed dialog) is not written
      if (written !== undefined) return written;
      for (var words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), t; !written && (t = words.nextNode());) {
        var by = t.parentElement;
        if (!/\S/.test(t.data) || by.closest('article, #__studio_layer')) continue;
        var r = by.getBoundingClientRect();
        written = r.width > 2 && r.height > 2 && r.right + window.scrollX > 2 && r.bottom + window.scrollY > 2 && !hidden(by);
      }
      return (written = !!written);
    };
    var measured = function (e) {
      var css = e.computedStyleMap ? e.computedStyleMap() : null, px = function (k) { var v = css && css.get(k); return !!v && v.unit === 'px' && v.value > 0; };
      var w = px('width') || px('flex-basis'), h = px('height');
      return w && (h || px('min-height') || !beside()) || (w || h) && String(css.get('aspect-ratio')) !== 'auto';
    };
    var pageLike = function (e) {
      var s = size(e);
      return e.hasAttribute('data-screen-label') || PAPER_PX.indexOf(s.w + 'x' + s.h) >= 0 || (Math.min(s.w, s.h) >= 300 && s.w * s.h >= 250000) || measured(e);
    };
    var lone = apart.length === 1 && all.every(function (e) { return loose.indexOf(e) >= 0; });
    var cards = !lone && apart.filter(function (e) { return !pageLike(e); }).length * 2 > apart.length ? loose.filter(function (e) { return !e.hasAttribute('data-screen-label'); }) : [];
    all = all.filter(function (e) { return cards.indexOf(e) < 0; });
    // What is a page by its name or its size alone, below, has the cards in it if there are any: one beside them (a "bottom-sheet") is not the screen
    var whole = function (e) { return !cards.length || cards.some(function (c) { return e.contains(c); }); };
    if (!all.length) all = find('[class$="-page"], [class*="-page "], [class$="-sheet"], [class*="-sheet "]').filter(whole);   // e.g. <div class="flyer-page">
    if (all.length) return outermost(all);
    // a flowing document (doc-page with no page sections): its sheet, drawn inside the component
    var dps = Array.prototype.slice.call(document.querySelectorAll('doc-page')).map(function (dp) {
      return dp.shadowRoot && (dp.shadowRoot.querySelector('.sheet') || null);
    }).filter(function (s) { return s && big(s); });
    if (dps.length) return dps;
    // boxes exactly a paper size (a Letter sign written as a plain div)
    var sized = Array.prototype.slice.call(document.body.querySelectorAll('div, section, main, figure')).filter(function (e) {
      var s = size(e);
      return PAPER_PX.indexOf(s.w + 'x' + s.h) >= 0 && !e.closest('#__studio_layer') && whole(e);
    });
    if (sized.length) return outermost(sized);
    // No page markup (social tiles, cards laid out side by side): fixed-size artboards, i.e. boxes whose own
    // style gives a width and a height in px and a shadow, as Claude Design laid out several formats on one canvas.
    all = Array.prototype.slice.call(document.querySelectorAll('[style*="height"][style*="width"][style*="box-shadow"]')).filter(function (e) {
      var st = e.style;
      return /px$/.test(st.width) && /px$/.test(st.height) && big(e) && whole(e);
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
    // ?now=1 (the real-time try of a picture, studio_render.render): the browser takes the picture a moment after the page has
    // loaded, or when its time is up, so there is no time to let the page settle first. A file that never comes keeps the page
    // from ever having loaded: so once when the page itself is there, and once more when all of it is
    if (params.get('now') === '1') {
      if (document.readyState !== 'loading') fn(); else document.addEventListener('DOMContentLoaded', function () { fn(); });
      if (document.readyState !== 'complete') window.addEventListener('load', function () { fn(); });
      return;
    }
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
    if (getComputedStyle(el).visibility !== 'visible') return true;   // handed down from what is around it, unless it says otherwise itself
    for (var n = el; n && n.nodeType === 1; n = n.parentElement) { var cs = getComputedStyle(n); if (cs.display === 'none' || parseFloat(cs.opacity) === 0) return true; }
    return false;
  }
  function straight(el, page) {   // no rotation or skew between the element and its page
    for (var n = el; n && n !== page; n = n.parentElement) { var t = getComputedStyle(n).transform; if (t && t !== 'none') { var m = t.match(/matrix\(([^)]+)\)/); if (!m) return false; var v = m[1].split(',').map(parseFloat); if (Math.abs(v[1]) > 1e-3 || Math.abs(v[2]) > 1e-3) return false; } }
    return true;
  }
  // A picture that PowerPoint shows as the page does. One that round corners cut, its own or those of a card, or a card's edge, stays in the slide's picture
  function plain(el, page) {
    var at = el.getBoundingClientRect();
    for (var n = el; n && n !== page; n = n.parentElement) {
      var cs = getComputedStyle(n), b = n.getBoundingClientRect();
      if (cs.clipPath !== 'none' || cs.filter !== 'none') return false;
      if (n !== el && cs.overflowX === 'visible') continue;
      if (at.left < b.left - 1 || at.top < b.top - 1 || at.right > b.right + 1 || at.bottom > b.bottom + 1) return false;
      var round = Math.max.apply(null, [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomRightRadius, cs.borderBottomLeftRadius].map(function (v) { return parseFloat(v) * (/%/.test(v) ? b.width / 100 : 1); }));
      round = Math.min(round, b.width / 2, b.height / 2);
      if (Math.min(at.left - b.left, b.right - at.right) < round && Math.min(at.top - b.top, b.bottom - at.bottom) < round) return false;
    }
    return true;
  }
  // Whether words can be seen: a box around them can cut them away, as it does with the answer to a closed question or a label for screen readers
  function seen(el, page, box) {
    for (var n = el, out = false; n && n !== page; n = n.parentElement) {
      var cs = getComputedStyle(n);
      if (cs.overflowX !== 'visible' && !(out && cs.position === 'static')) {
        var b = n.getBoundingClientRect();
        box = { left: Math.max(box.left, b.left), top: Math.max(box.top, b.top), right: Math.min(box.right, b.right), bottom: Math.min(box.bottom, b.bottom) };
      }
      out = /absolute|fixed/.test(cs.position) || (out && cs.position === 'static');   // it is not cut by what it does not lie in
    }
    return box.right - box.left > 2 && box.bottom - box.top > 2;
  }
  function lined(n, el, how) { for (; n; n = n.parentElement) { if (getComputedStyle(n).textDecorationLine.indexOf(how) >= 0) return true; if (n === el) break; } return false; }
  // How wide a blank is in the type of an element
  var ruler = document.createElement('canvas').getContext('2d');
  function blank(cs) { ruler.font = [cs.fontStyle, cs.fontWeight, cs.fontSize, cs.fontFamily].join(' '); return ruler.measureText('\u00a0').width + (parseFloat(cs.letterSpacing) || 0); }
  function sameLine(a, b) { return Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > Math.min(a.height, b.height) / 2; }
  // Words that fade or slide in are read, and taken out of the picture, where they end up. An effect that goes by scrolling stays as it is
  function ended() { document.getAnimations().forEach(function (a) { try { if (a.timeline === document.timeline) a.finish(); } catch (e) { /* one without an end */ } }); }
  var LATE = 7500;   // ms: the words of a slide are read this long after the page began, so that what a script adds meanwhile is there. The picture comes at 8,000
  // The slides: the pages. A design without pages has one, its top (?whole=<width>,<height>), as in its picture
  var whole = (params.get('whole') || '').split(',').map(Number);
  function slides() { var pages = studioPages(); return pages.length || !(whole[1] > 0) ? pages : [document.body]; }
  function pptxPlan(page) {
    swapFonts(page);
    var at = page.getBoundingClientRect(), texts = [], images = [], textEls = [], imgEls = [];
    var pr = page === document.body ? { left: 0, top: 0, right: whole[0], bottom: whole[1], width: whole[0], height: whole[1] } : at;
    var zoom = drawn(page, at);   // the slide is as large as the page is drawn, and so is its type
    var all = page.querySelectorAll('*'), floats = Array.prototype.filter.call(all, function (e) { return getComputedStyle(e).cssFloat !== 'none' && !hidden(e); });
    Array.prototype.forEach.call(all, function (el) {
      if (el.closest('svg') || el.closest('#__studio_layer') || hidden(el) || !el.checkVisibility()) return;
      var tag = el.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TEMPLATE') return;
      var cs = getComputedStyle(el);
      if (tag === 'IMG') {
        var r = el.getBoundingClientRect();
        if (r.width < 2 || r.height < 2 || !straight(el, page)) return;
        if (r.right < pr.left || r.left > pr.right || r.bottom < pr.top || r.top > pr.bottom) return;
        var src = el.currentSrc || el.src || '';
        var okType = (src.indexOf(location.origin + '/p/') === 0 && /\.(png|jpe?g|gif)(\?|#|$)/i.test(src)) || /^data:image\/(png|jpe?g|gif)[;,]/i.test(src);
        if (!okType || !plain(el, page)) return;   // PowerPoint's own image types only; anything else stays in the slide's picture
        // only when nothing is painted over it
        var top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        if (top && top !== el && !el.contains(top) && !(top.textContent || '').trim()) return;
        images.push({ src: src.replace(location.origin, ''), x: r.left - pr.left, y: r.top - pr.top, w: r.width, h: r.height,
          nw: el.naturalWidth, nh: el.naturalHeight, fit: cs.objectFit, pos: cs.objectPosition, opacity: effOpacity(el, page) });
        imgEls.push(el);
        return;
      }
      if (!isBlockish(cs)) return;
      // the block's own words: its text nodes and the inline elements inside it. A block among them is read for itself, and what comes
      // after it begins a text box of its own
      var parts = [[]], nodes = [];
      (function walk(node) {
        Array.prototype.forEach.call(node.childNodes, function (c) {
          var part = parts[parts.length - 1];
          if (c.nodeType === 3) { if (c.data.length) { part.push({ text: c.data, el: node, node: c }); nodes.push(c); } return; }
          if (c.nodeType !== 1 || c.tagName === 'SCRIPT' || c.tagName === 'STYLE' || c.closest('svg')) return;
          if (c.tagName === 'BR') { part.push({ br: true }); return; }
          var ccs = getComputedStyle(c);
          if (ccs.display === 'none') return;
          if (!isBlockish(ccs)) walk(c);
          else if (!/^inline/.test(ccs.display) && ccs.cssFloat === 'none' && !/absolute|fixed/.test(ccs.position)) parts.push([]);
        });
      })(el);
      var words = nodes.filter(function (t) { return t.data.trim(); }).map(function (t) { return getComputedStyle(t.parentElement); });
      if (!words.length) return;
      // written downwards, with an outline, or filled with a gradient: it stays in the slide's picture
      if (cs.writingMode !== 'horizontal-tb' || words.some(function (s) { return parseFloat(s.webkitTextStrokeWidth) > 0; }) || words.every(function (s) { return s.backgroundClip === 'text'; })) return;
      if (!straight(el, page)) return;
      var er = el.getBoundingClientRect(), size = drawn(el, er);
      if (Math.abs(size - 1) < 0.03) size = zoom;   // else a part of the page that is itself zoomed
      var px = function (v) { return (parseFloat(v) || 0) * size; };
      var fsz = px(cs.fontSize), lh = cs.lineHeight === 'normal' ? fsz * 1.2 : px(cs.lineHeight), rtl = cs.direction === 'rtl';
      var align = { center: 'ctr', justify: 'just', left: 'l', right: 'r', start: rtl ? 'r' : 'l', end: rtl ? 'l' : 'r' }[cs.textAlign.replace('-webkit-', '')] || 'l';
      var mine = [], stays = false;
      parts.forEach(function (runs) {
        var range = document.createRange(), x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, tops = [], first = null, last = null;
        runs.forEach(function (ru) {
          if (ru.br) { last = null; return; }
          if (!first && !ru.text.trim()) return;   // blanks before the first word: they are left out
          range.selectNodeContents(ru.node);
          if (!first) { range.setStart(ru.node, ru.text.search(/[^ \t\r\n\f]/)); ru.text = ru.text.replace(/^[ \t\r\n\f]+/, ''); }
          var qs = Array.prototype.filter.call(range.getClientRects(), function (q) { return q.width >= 0.5; });
          qs.forEach(function (q) {
            x0 = Math.min(x0, q.left); y0 = Math.min(y0, q.top); x1 = Math.max(x1, q.right); y1 = Math.max(y1, q.bottom);
            if (ru.text.trim() && tops.indexOf(Math.round(q.top)) < 0) tops.push(Math.round(q.top));
          });
          if (!qs.length) return;
          if (last && sameLine(last, qs[0])) ru.gap = qs[0].left - last.right;   // the margins of a link, or a button among the words
          first = first || { run: ru, left: qs[0].left }; last = qs[qs.length - 1];
        });
        if (!isFinite(x0) || x1 < pr.left || x0 > pr.right || y1 < pr.top || y0 > pr.bottom) return;
        if (!seen(el, page, { left: x0, top: y0, right: x1, bottom: y1 })) return;
        var cl = er.left + px(cs.paddingLeft) + px(cs.borderLeftWidth), cr = er.right - px(cs.paddingRight) - px(cs.borderRightWidth);
        var single = tops.length <= 1;
        var kind = cs.display === 'list-item' && !mine.length ? cs.listStyleType : 'none', sign = '';
        if (kind !== 'none') {   // the mark of a list: a number, or a sign that the style names
          var told = getComputedStyle(el, '::marker'), said = /^"\s*([^"\s]{1,2})\s*"$/.exec(told.content) || /^"\s*([^"\s]{1,2})\s*"$/.exec(kind);
          sign = said ? said[1] : { circle: '◦', square: '▪', 'disclosure-closed': '▸', 'disclosure-open': '▾' }[kind] || '•';
          kind = told.content === 'none' ? 'none' : kind === 'decimal' && !said ? 'decimal' : 'disc';
        }
        var bullet = kind === 'none' ? null : kind;
        if (!single) floats.forEach(function (f) {   // a picture that the words flow around
          var b = f.getBoundingClientRect(), fs = getComputedStyle(f);
          if (f === el || f.contains(el) || b.right <= cl || b.left >= cr || b.bottom <= y0 + 1 || b.top >= y1 - 1) return;
          if (b.top > Math.min.apply(null, tops) + lh / 2 || b.bottom + px(fs.marginBottom) < Math.max.apply(null, tops) + 2) stays = true;   // and go on above or below it
          else if (fs.cssFloat === 'right') cr = Math.min(cr, b.left - px(fs.marginLeft)); else cl = Math.max(cl, b.right + px(fs.marginRight));
        });
        // After a checkbox, or with an indent, only the first line starts further in
        if (!single && /l|just/.test(align) && !bullet && !rtl) { cl = Math.max(cl, x0); first.run.gap = first.left - cl; }
        var bx = single ? x0 : cl, bw = single ? (x1 - x0) : (cr - cl);
        if (single) { var slack = Math.max(6, bw * 0.06); if (align === 'ctr') { bx -= slack / 2; } else if (align === 'r') { bx -= slack; } bw += slack; }
        var num = 0;
        if (bullet === 'decimal') { num = parseInt((el.parentElement && el.parentElement.getAttribute('start')) || '1', 10) || 1; for (var sib = el.previousElementSibling; sib; sib = sib.previousElementSibling) if (sib.tagName === 'LI') num++; }
        // what is left free in a line becomes blanks, in the smaller type of the two. A link's line does not reach into them
        var free = 0;
        runs = Array.prototype.concat.apply([], runs.map(function (ru) {
          if (!(ru.gap > 0)) { if (ru.br) free = 0; return [ru]; }
          var as = !lined(ru.el, el, 'line') && parseFloat(getComputedStyle(ru.el).fontSize) < parseFloat(cs.fontSize) ? ru.el : el, room = Math.max(1, blank(getComputedStyle(as)) * size);
          free += ru.gap;
          var n = Math.min(200, Math.max(0, Math.round(free / room)));
          free -= n * room;
          return n ? [{ text: '\u00a0'.repeat(n), el: as }, ru] : [ru];
        }));
        var items = runs.map(function (ru) {
          if (ru.br) return { br: true };
          var s = getComputedStyle(ru.el), text = /pre/.test(s.whiteSpace) ? ru.text : ru.text.replace(/[ \t\r\n\f]+/g, ' ');   // a no-break space stays
          if (s.textTransform === 'lowercase') text = text.toLowerCase();
          if (s.textTransform === 'capitalize') text = text.replace(/(^|[^\p{L}\p{N}'’])(\p{L})/gu, function (_, a, b) { return a + b.toUpperCase(); });
          // a raised or lowered run (®, footnote marks) is given its line's size: PowerPoint shrinks super/subscript itself
          var base = ru.el;
          while (base && base !== el && raised(base)) base = base.parentElement;
          return { text: text, font: s.fontFamily.split(',')[0].replace(/["']/g, '').trim(), size: px(getComputedStyle(base || ru.el).fontSize),
            weight: parseInt(s.fontWeight, 10) || 400, italic: s.fontStyle === 'italic' || s.fontStyle === 'oblique', color: s.webkitTextFillColor,   // none for words that show a gradient: those are in the picture
            spacing: px(s.letterSpacing), caps: s.textTransform === 'uppercase',
            underline: lined(ru.el, el, 'underline'), strike: lined(ru.el, el, 'line-through'), opacity: effOpacity(ru.el, page),
            valign: (function () { for (var n = ru.el; n && n !== el.parentElement; n = n.parentElement) { var va = raised(n); if (va) return va; if (n === el) break; } return ''; })() };
        });
        // collapse spaces at the ends of the block, as the browser does
        for (var a = 0; a < items.length && !items[a].br; a++) { items[a].text = items[a].text.replace(/^[ \t\r\n\f]+/, ''); if (items[a].text) break; }
        for (var z = items.length - 1; z >= 0 && !items[z].br; z--) { items[z].text = items[z].text.replace(/[ \t\r\n\f]+$/, ''); if (items[z].text) break; }
        // the box starts at the block's content top, unless the block's own text starts lower (a block child, such as a
        // display:block label, comes first, or the block sets its text in its middle, as buttons do): then at the text's first
        // line, less its half-leading
        var top = er.top + px(cs.paddingTop) + px(cs.borderTopWidth), line = y0 - Math.max(0, (lh - (single ? y1 - y0 : fsz * 1.15)) / 2);
        if (/flex|grid/.test(cs.display) || y0 - top > lh * 0.6 || (line > top && (cs.display === 'table-cell' || tag === 'BUTTON'))) top = line;
        else if (single) top = Math.min(top, y0);
        mine.push({ x: bx - pr.left, y: top - pr.top, w: bw, h: Math.max(y1 - y0, lh), single: single, rtl: rtl,
          align: align, lineHeight: lh, bullet: bullet, sign: sign, signColor: bullet ? told.color : '', num: num, indent: bullet ? Math.max(fsz * 1.1, px(rtl ? cs.paddingRight : cs.paddingLeft)) : 0,
          runs: items.filter(function (i) { return i.br || i.text; }) });
      });
      if (stays || !mine.length) return;
      Array.prototype.push.apply(texts, mine);
      textEls.push(el);
    });
    return { w: Math.round(pr.width), h: Math.round(pr.height), own: ownBox(page).join(), texts: texts, images: images, textEls: textEls, imgEls: imgEls };
  }
  if (params.get('pptx') === '1') {
    whenSettled(function () {
      setTimeout(function () {
        ended();
        var out = slides().map(function (pg) { var p = pptxPlan(pg); return { w: p.w, h: p.h, own: p.own, texts: p.texts, images: p.images }; });
        var meta = document.createElement('meta');
        meta.name = 'studio-pptx';
        meta.content = JSON.stringify({ pages: out, window: window.innerWidth, height: window.innerHeight, fonts: FONT_SWAP ? 'web' : 'brand' });
        document.head.appendChild(meta);
        reportBack(meta);
      }, Math.max(300, LATE - performance.now()));
    });
  }
  if (params.get('pptxbg') === '1') {
    // the picture under the editable text: the same page with its text glyphs and plain images taken out
    var st = document.createElement('style');
    st.textContent = ':where(*)::before,:where(*)::after{-webkit-text-fill-color:currentcolor}';   // what a style adds is in no text box, so it stays
    var done = [], change = function (el, name, value) {
      done.push([el, name, el.style.getPropertyValue(name), el.style.getPropertyPriority(name)]);
      el.style.setProperty(name, value, 'important');
    };
    var bare = function () {
      done.splice(0).reverse().forEach(function (d) { d[0].style.setProperty(d[1], d[2], d[3]); });   // each time from the page as it was
      if (!st.parentNode) document.head.appendChild(st);
      ended();
      slides().forEach(function (pg) {
        var p = pptxPlan(pg), out = new Set(p.textEls), keep = [];
        // so does what lies in such a block without a text box of its own, as the words in a field do: it would take over the change
        p.textEls.forEach(function (el) {
          Array.prototype.forEach.call(el.querySelectorAll('*'), function (c) { var cs = getComputedStyle(c); if (isBlockish(cs) && !out.has(c)) keep.push([c, cs.webkitTextFillColor === cs.color ? 'currentcolor' : cs.webkitTextFillColor, cs.textShadow]); });
        });
        keep.forEach(function (k) { change(k[0], '-webkit-text-fill-color', k[1]); change(k[0], 'text-shadow', k[2]); });
        p.textEls.forEach(function (el) {
          change(el, '-webkit-text-fill-color', 'transparent');
          change(el, 'text-decoration-color', 'transparent');
          change(el, 'text-shadow', 'none');
          Array.prototype.forEach.call(el.querySelectorAll('*'), function (c) { if (!isBlockish(getComputedStyle(c))) { change(c, '-webkit-text-fill-color', 'transparent'); change(c, 'text-decoration-color', 'transparent'); } });
          if (getComputedStyle(el).display === 'list-item') change(el, 'list-style-type', 'none');
        });
        p.imgEls.forEach(function (el) { change(el, 'visibility', 'hidden'); });
      });
    };
    whenSettled(function () {
      bare();
      document.documentElement.setAttribute('data-pptx-bg', '');
      // ?only=N as well, in this same step and after the text is out. A page that is alone has everything around it hidden, so
      // all of it counts as hidden and its text can no longer be found: two waits of their own did these two in either order.
      if (params.get('only') != null) putAlone();
      window.addEventListener('resize', bare);   // see ?el= below. From 1,200 px on many a website shows words that it hid before, and a script has added some since
    });
  }

  if (params.get('measure') === '1') {
    whenSettled(function () {
      setTimeout(function () {
        // an animation stage clips motion that starts or ends off frame (a camera push, an entrance): not an overflow
        var pages = studioPages().map(function (pg) {
          var r = sizeOf(pg);
          var anim = pg.hasAttribute('data-om-exportable-video-with-duration-secs');
          return { w: Math.round(r.width), h: Math.round(r.height), own: ownBox(pg).join(), scrollH: anim ? Math.round(r.height) : pg.scrollHeight };
        });
        var checks = [];
        try { checks = kindChecks(); } catch (e) { checks = ['The kind checks failed: ' + e.message]; }
        var meta = document.createElement('meta');
        meta.name = 'studio-measure';
        var errors = errs.map(function (x) { return x.kind + ': ' + x.message + (x.where && x.message.indexOf(x.where) < 0 ? ' (' + x.where + ')' : ''); });
        meta.content = JSON.stringify({ pages: pages, high: document.documentElement.scrollHeight, window: window.innerWidth, hooks: measureHooks(), checks: checks, errors: errors });
        document.head.appendChild(meta);
        reportBack(meta);
      }, document.querySelector('three-d-stage') ? 2500 : 0);
    });
  }
  // An element's own size, in whole px, whatever the zoom of what it lies on. A drawing (<svg>) has no offsetWidth, and its clientWidth
  // leaves its border out
  function wide(el) { return el.offsetWidth || (el.clientWidth ? el.clientWidth + edges(el, 'Left', 'Right') : 0); }
  function high(el) { return el.offsetHeight || (el.clientHeight ? el.clientHeight + edges(el, 'Top', 'Bottom') : 0); }
  function edges(el, a, b) { var cs = getComputedStyle(el); return (parseFloat(cs['border' + a + 'Width']) || 0) + (parseFloat(cs['border' + b + 'Width']) || 0); }
  // What an element has from the column, the row or the stage it is in, and would lose once it is alone: its width and its height (with or
  // without its paddings, as its box-sizing says) and its paddings, which in % count from the column. All in px
  function ownBox(el) {
    var cs = getComputedStyle(el);
    return [cs.width, cs.height, cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].map(function (v) { return parseFloat(v) || 0; });
  }
  // Where the parts of an element are in its height, and how high they are, in the element's own px
  function places(el) {
    var at = el.getBoundingClientRect(), k = drawn(el, at);
    return Array.prototype.slice.call(el.querySelectorAll('*'), 0, 2000).map(function (c) {
      var r = c.getBoundingClientRect();
      return r.width || r.height ? [(r.top - at.top) / k, r.height / k] : [0, 0];
    });
  }
  // The height it had (`was`: that, and the places of its parts, as they were in this window). Text in columns takes a hair more or less room
  // when it is drawn larger, and with a hair too little some of it goes to one column more. So where the words make that height it is only the
  // least one. And with a height that is set, the parts that have theirs in % begin to go by it. They did before if the height came from a row
  // or a stage, but not if it came from the words or was only a least one. The browser knows, so see which way leaves them where they were.
  function keepHeight(el, high, was) {
    var cs = getComputedStyle(el), css = el.computedStyleMap && el.computedStyleMap();
    var flows = css && String(css.get('height')) === 'auto' && (cs.columnCount !== 'auto' || cs.columnWidth !== 'auto' || (/column/.test(cs.flexDirection) && cs.flexWrap !== 'nowrap'));
    var least = 'height:auto;min-height:Hpx;max-height:', way = flows ? least + 'none' : 'height:Hpx;min-height:0;max-height:none';
    var set = function (w, h) {
      put(el, w.replace(/H/g, h));
      var over = ownBox(el)[1] - h;   // a table puts its caption on top of the height that it is given
      if (over > 0.5) put(el, w.replace(/H/g, Math.max(0, h - over)));
    };
    var off = function (w) {   // how far its parts are from where they were
      set(w, was.high);
      return places(el).reduce(function (sum, p, i) { return sum + Math.abs(p[0] - was.parts[i][0]) + Math.abs(p[1] - was.parts[i][1]); }, 0);
    };
    var now = flows ? 0 : off(way);
    if (now > 1 && off(least + 'Hpx') < now - 1) way = least + 'Hpx';
    set(way, high);
  }
  // The margin over the first part of an element lies outside of one that has neither a padding nor a border there: the part begins at its
  // top. Once the element is alone it holds that margin in, and everything in it is as much lower (higher, if the margin is below 0). So
  // such a part is looked up before that (null: there is none, or the element is turned), and its margin is taken off after. The margins of
  // its own first parts count with it, so that may take a second look.
  function below(el, part) {   // how far under its top a part begins, in the element's own px, whatever position:relative moves it by
    var at = el.getBoundingClientRect(), cs = getComputedStyle(part);
    return (part.getBoundingClientRect().top - at.top) / drawn(el, at) - (cs.position === 'relative' ? parseFloat(cs.top) || 0 : 0);
  }
  function atItsTop(el) {
    var at = el.getBoundingClientRect(), first = null;
    (function look(n) {   // a wrapper with display:contents has no box: what is in it lies right in the element
      Array.prototype.some.call(n.children, function (c) {
        var r = c.getBoundingClientRect(), cs = getComputedStyle(c);
        if (cs.display === 'contents') look(c);
        else if (r.width && r.height && !/absolute|fixed|sticky/.test(cs.position) && cs.cssFloat === 'none') first = c;
        return first;
      });
    })(el);
    return first && Math.abs(at.width - wide(el) * drawn(el, at)) <= 1 && Math.abs(below(el, first)) < 0.5 ? first : null;
  }
  function backToTop(el, first) {
    for (var i = 0; first && i < 3; i++) {
      put(first, 'transition:none');
      var low = below(el, first);
      if (Math.abs(low) < 0.5) return;
      put(first, 'margin-top:' + ((parseFloat(getComputedStyle(first).marginTop) || 0) - low) + 'px');
    }
  }
  // How many times its own size an element is drawn, `at` being where it is: half of it on a canvas that is zoomed out, say
  function drawn(el, at) {
    var w = wide(el), h = high(el);
    if (!w || !h || (Math.abs(at.width - w) <= 1 && Math.abs(at.height - h) <= 1)) return 1;
    return Math.abs(at.width / w - at.height / h) < 0.03 * at.width / w ? at.width / w : 1;   // one that is turned: see sizeOf
  }
  // The size a page or an element has in its picture: as it is drawn. One that is turned or skewed is pictured upright, so there the
  // box around its drawing says nothing, and its own size counts
  function sizeOf(el) {
    var at = el.getBoundingClientRect(), w = wide(el), h = high(el);
    return w && h && drawn(el, at) === 1 && (Math.abs(at.width - w) > 1 || Math.abs(at.height - h) > 1) ? { width: w, height: h } : at;
  }
  // An element that is alone in a picture has a fixed place in the window (its left and top). Inside a canvas that is moved or
  // zoomed, such a place counts from the canvas; and a component can hold its children in place with !important rules of its
  // own (deck-stage.js does, for its slides). So look where it came out without a transform: how wide, and the move from there.
  function fixedAt(el, x, y) {
    el.style.setProperty('transform-origin', '0 0', 'important');
    el.style.setProperty('transform', 'none', 'important');
    var at = el.getBoundingClientRect(), k = drawn(el, at);
    return { width: at.width, move: Math.abs(at.left - x) < 0.1 && Math.abs(at.top - y) < 0.1 ? '' : 'translate(' + (x - at.left) / k + 'px,' + (y - at.top) / k + 'px) ' };
  }
  function put(el, styles) { styles.split(';').forEach(function (d) { var kv = d.split(':'); el.style.setProperty(kv[0], kv[1], 'important'); }); }
  // What an element is drawn in, from the inside out. What lies in a slot of a component is inside the component.
  function around(el) {
    var out = [];
    for (var n = el; (n = n.assignedSlot || n.parentNode || n.host) && n !== document.documentElement;) if (n.style) out.push(n);
    return out;
  }
  // What is alone in a picture is not where it was, so nothing around it may cut it there. A clip-path does so wherever it is. What
  // scrolls or hides what sticks out does when it holds the element although its place is fixed: a canvas that is moved, zoomed or turned,
  // a card with a glass effect (or the body in such a case, as high as what is left in it). Then the place counts from there and not
  // from the window, which shows at its two corners; and the canvas is taken as it was before it was moved.
  function free(el) {
    var at, off;
    if (gaveIn) return;
    put(el, 'transition:none');   // or it would only be on its way when it is measured
    around(el).forEach(function (n) { put(n, 'transition:none;clip-path:none'); });
    put(el, 'transform:none;left:0;top:0;right:auto;bottom:auto');
    at = el.getBoundingClientRect(); off = Math.abs(at.left) + Math.abs(at.top);
    put(el, 'left:auto;top:auto;right:0;bottom:0');
    at = el.getBoundingClientRect(); off += Math.abs(at.right - window.innerWidth) + Math.abs(at.bottom - window.innerHeight);
    put(el, 'left:0;top:0;right:auto;bottom:auto');
    if (off > 1) around(el).forEach(function (n) {
      put(n, 'transform:none;translate:none;rotate:none;scale:none;perspective:none;will-change:auto;contain:none;content-visibility:visible;overflow:visible');
    });
  }
  // A canvas may have a script that fits it to the window, and set its zoom again whenever that changes: then the place is found again.
  // A script may also put back whatever free() takes off, without end. After 50 times in a moment it gets its way: from then on what lies
  // around stays as it is, and only the place is found.
  var watch = null, gaveIn = false;
  function keep(el, place) {
    var times = 0;
    gaveIn = false;
    place();
    if (watch) watch.disconnect();
    watch = new MutationObserver(function () {
      if (!times) setTimeout(function () { var more = times > 50; times = 0; if (more) place(); }, 16);
      if (++times === 50) gaveIn = true;
      if (times <= 50) place();
    });
    around(el).forEach(function (n) { watch.observe(n, { attributes: true, attributeFilter: ['style', 'class'] }); });
  }
  // All around the part that is alone is hidden. What it holds itself shows unless the page hides it: a menu that is closed, the
  // scene of an animation that is over (it lay over the last one)
  var ALONE = 'body *:not([data-studio-show]):not([data-studio-show] *){visibility:hidden!important}[data-studio-show]{visibility:visible!important}#__studio_layer{display:none!important}';
  function layers(list) {   // of a CSS list: the commas in brackets part nothing
    for (var out = [], deep = 0, from = 0, i = 0; i <= list.length; i++) {
      if (list[i] === '(') deep++; else if (list[i] === ')') deep--;
      else if (i === list.length || (list[i] === ',' && !deep)) { out.push(list.slice(from, i).trim()); from = i + 1; }
    }
    return out;
  }
  function alpha(c) { var m = /(?:\/ |^rgba\(.*, ?)([\d.]+)\)$/.exec(c); return m ? parseFloat(m[1]) : c === 'transparent' ? 0 : 1; }   // how much a color covers
  // What lies behind an element, as CSS declarations: the colors and gradients of what it is drawn in, down to the first color that
  // covers, each where it is around the element. (A picture from a file comes as large as its box: how it is cut there is not taken over.)
  function behind(el) {
    var image = [], place = [], size = [], repeat = [], blend = [], base = 'transparent', at = el.getBoundingClientRect(), k = (wide(el) || at.width) / (at.width || 1);
    around(el).concat(document.documentElement).some(function (n) {
      var cs = getComputedStyle(n), c = cs.backgroundColor, a = alpha(c), r = n.getBoundingClientRect(), x = (r.left - at.left) * k, y = (r.top - at.top) * k;
      var nth = function (list, i) { var all = layers(list); return all[i % all.length]; };
      if (cs.backgroundImage !== 'none') layers(cs.backgroundImage).forEach(function (one, i, all) {
        var s = nth(cs.backgroundSize, i).split(' '), p = nth(cs.backgroundPosition, i).split(' '), z = drawn(n, r) * k, box = [r.width * k, r.height * k];   // (z: how large a px of that box is in the picture)
        var tile = /gradient\(/.test(one) && s[0] !== 'cover' && s[0] !== 'contain' && s.some(function (v) { return v !== 'auto' && v !== '100%'; });   // a pattern: dots, lines
        var part = [s[0], s[1] || 'auto'].map(function (v, side) { return tile && /px$/.test(v) ? parseFloat(v) * z : tile && /%$/.test(v) ? parseFloat(v) / 100 * box[side] : box[side]; });
        image.push(one);
        place.push([x, y].map(function (from, side) { var v = parseFloat(p[side]) || 0; return from + (tile ? /%$/.test(p[side]) ? v / 100 * (box[side] - part[side]) : v * z : 0) + 'px'; }).join(' '));
        size.push(part[0] + 'px ' + part[1] + 'px');
        repeat.push(tile ? nth(cs.backgroundRepeat, i) : 'no-repeat');
        blend.push(i === all.length - 1 && !a ? 'normal' : nth(cs.backgroundBlendMode, i));
      });
      if (a === 1) base = c;
      else if (a) { image.push('linear-gradient(' + c + ',' + c + ')'); place.push('0 0'); size.push('100% 100%'); repeat.push('no-repeat'); blend.push('normal'); }
      return a === 1;
    });
    return 'background-color:' + base + '!important;' + (image.length ? 'background-image:' + image.join(',') + '!important;background-position:' + place.join(',') + '!important;background-size:' +
      size.join(',') + '!important;background-repeat:' + repeat.join(',') + '!important;background-blend-mode:' + blend.join(',') + '!important;' : 'background-image:none!important;');
  }
  // ?only=N: show page N alone at the top left (for slide export); ?present=1 is driven by the studio
  var shown = [];   // the page that is alone now and its first part, each with the style attribute it came with
  function isolate(i, fit) {
    var st = document.getElementById('__studio_isolate');
    if (watch) watch.disconnect();
    if (shown.length) { shown[0][0].removeAttribute('data-studio-show'); st.remove(); }   // the pages are found, and measured, as they are
    shown.forEach(function (s) { s[0].setAttribute('style', s[1]); });
    var pages = studioPages();
    if (!pages.length) return 0;
    i = Math.max(0, Math.min(pages.length - 1, i));
    // One that takes its size from what it is in would shrink to its words once it is alone: it keeps the one it has. In a picture that
    // is the one it had when it was measured (?own=).
    var pg = pages[i], own = boxOf(!fit && params.get('own')) || ownBox(pg), asked = fit ? 0 : parseFloat(params.get('wide')) || 0, first = atItsTop(pg);
    var was = { high: ownBox(pg)[1], parts: places(pg) };
    st = document.createElement('style');
    st.id = '__studio_isolate';
    st.textContent = 'html,body{margin:0!important;overflow:hidden!important;background:' + (fit ? '#111' : '#fff') + '!important}' + ALONE;
    document.head.appendChild(st);
    shown = [pg, first].filter(Boolean).map(function (e) { return [e, e.getAttribute('style') || '']; });
    // a page drawn inside a component (a flowing doc-page's sheet): the component shows, and the sheet is made
    // visible directly (the page's own stylesheet cannot reach inside the component)
    var host = pg.getRootNode && pg.getRootNode().host;
    document.querySelectorAll('[data-studio-show-host]').forEach(function (h) { h.removeAttribute('data-studio-show'); h.removeAttribute('data-studio-show-host'); });
    if (host) { host.setAttribute('data-studio-show', ''); host.setAttribute('data-studio-show-host', ''); pg.style.setProperty('visibility', 'visible', 'important'); }
    pg.setAttribute('data-studio-show', '');
    if (own[0]) put(pg, 'width:' + own[0] + 'px;min-width:0;max-width:none');
    put(pg, 'position:fixed;margin:0;box-shadow:none;z-index:2147483646');
    var place = function () {
      var s = 1, x = 0, y = 0;
      free(pg);
      if (own) {   // the first time only
        if (ownBox(pg).slice(2).join() !== own.slice(2).join()) put(pg, 'padding:' + own.slice(2).join('px ') + 'px');
        backToTop(pg, first);
        if (own[1] && (!fit || Math.abs(ownBox(pg)[1] - own[1]) > 0.5)) keepHeight(pg, own[1], was);   // in Present one that is as high as it was may still grow: a script may add some words
        own = null;
      }
      if (fit) {
        fixedAt(pg, 0, 0);
        var k = drawn(pg, pg.getBoundingClientRect()), w = wide(pg) * k, h = high(pg) * k;
        s = Math.min(window.innerWidth / w, window.innerHeight / h);
        x = (window.innerWidth - w * s) / 2; y = (window.innerHeight - h * s) / 2;
      }
      put(pg, 'left:' + x + 'px;top:' + y + 'px');
      var to = fixedAt(pg, x, y);
      if (asked && Math.abs(asked / to.width - 1) > 0.01) s = asked / to.width;   // one on a canvas that is zoomed, or with a zoom of its own
      put(pg, 'transform:' + to.move + 'scale(' + s + ')');
    };
    keep(pg, place);
    if (!fit) window.addEventListener('resize', place);   // see ?el= below: the window changes just before the picture
    return pages.length;
  }
  window.__studioIsolate = isolate;
  function boxOf(sent) { var box = (sent || '').split(',').map(parseFloat); return box.length === 6 && box.every(isFinite) ? box : null; }
  // What the editor sends along when it asks for the picture of one element: its size, and that and its paddings exactly. Where it is
  // drawn at its own size, that is what it takes up. On a zoomed canvas, or turned, its styles say it (those of words in a line don't, so
  // half a px more): a little less, and its last word goes to the next line.
  window.__studioOwn = function (el) {
    var at = el.getBoundingClientRect(), w = wide(el) || at.width, h = high(el) || at.height, box = ownBox(el);
    if (Math.abs(at.width - w) > 1 || Math.abs(at.height - h) > 1) {
      var more = getComputedStyle(el).boxSizing === 'border-box' ? 0 : 1;
      at = { width: box[0] ? box[0] + more * (box[3] + box[5] + edges(el, 'Left', 'Right')) : w + 0.5,
        height: box[1] ? box[1] + more * (box[2] + box[4] + edges(el, 'Top', 'Bottom')) : h + 0.5 };
    }
    return { w: w, h: h, own: [at.width, at.height].concat(box.slice(2)).join() };
  };
  // ?el=<css selector>: one element alone at the top left, at its own size (Export › PNG of the selected element)
  if (params.get('el')) {
    whenSettled(function () {
      var target = null;
      try { target = document.querySelector(params.get('el')); } catch (e) { target = null; }
      if (!target) { document.documentElement.setAttribute('data-studio-el-missing', ''); return; }
      if (target.hasAttribute('data-studio-show')) return;   // ?now=1 comes twice
      put(target, 'transition:none');
      var at = target.getBoundingClientRect(), zoom = drawn(target, at), own = boxOf(params.get('own')) || window.__studioOwn(target).own.split(',').map(Number);
      var first = atItsTop(target), kind = getComputedStyle(target).display, was = { high: parseFloat(window.__studioOwn(target).own.split(',')[1]), parts: places(target) };
      // Words in a line take up what their letters do. As a block of their own they would get the height of the line, and sit lower
      if (kind === 'inline' && target.getClientRects().length === 1) put(target, 'line-height:' + (own[1] - own[2] - own[4] - edges(target, 'Top', 'Bottom')) + 'px');
      // The cells of a row lose the columns of their table: each keeps its share of the row
      var table = function (n) { while (n && !/^(inline-)?table$/.test(getComputedStyle(n).display)) n = n.parentElement; return n; };
      var cells = Array.prototype.filter.call(/^table-.*(row|group)$/.test(kind) ? target.querySelectorAll('*') : [], function (c) {
        return getComputedStyle(c).display === 'table-cell' && table(c) === table(target);
      }).map(function (c) { var r = c.getBoundingClientRect(); return { cell: c, left: (r.left - at.left) / at.width * own[0], wide: r.width / at.width * own[0], top: (r.top - at.top) / zoom, high: r.height / zoom }; });
      cells.forEach(function (c) { put(c.cell, 'box-sizing:border-box;width:' + c.wide + 'px;min-width:' + c.wide + 'px' + (c.cell.rowSpan > 1 ? '' : ';height:' + c.high + 'px')); });
      // and what is in one cell keeps its place in the height
      if (kind === 'table-cell') put(target, 'align-content:' + ({ middle: 'center', bottom: 'end' }[getComputedStyle(target).verticalAlign] || 'start'));
      put(target, 'box-sizing:border-box;width:' + own[0] + 'px;min-width:0;max-width:none;padding:' + own.slice(2).join('px ') + 'px');
      var st = document.createElement('style');
      // (on the colors it lies on: white words were white on white)
      st.textContent = 'html,body{margin:0!important;overflow:hidden!important;background:transparent!important}html{' + behind(target) + '}' + ALONE;
      document.head.appendChild(st);
      target.setAttribute('data-studio-show', '');
      put(target, 'position:fixed;margin:0;z-index:2147483646');
      backToTop(target, first);
      keepHeight(target, own[1], was);
      // And its place in the row: the gap that a table has around its cells is inside of the row now, and a cell of the row above that reached
      // into this one is gone
      var now = target.getBoundingClientRect(), k = drawn(target, now), least = function (list) { return Math.min.apply(null, list); };
      cells.forEach(function (c) { var r = c.cell.getBoundingClientRect(); c.by = [c.left - (r.left - now.left) / k, (r.top - now.top) / k]; });
      var up = cells.length && least(cells.map(function (c) { return c.top; })) - least(cells.map(function (c) { return c.by[1]; }));
      cells.forEach(function (c) { put(c.cell, 'position:relative;left:' + c.by[0] + 'px;top:' + up + 'px'); });
      // One that is drawn larger or smaller than its own size (by its own transform or by its canvas) is drawn as wide as the picture
      // (?wide=, in whole px, so where that is its own width, the exact one counts). The browser gives the window its frame while the page
      // runs and takes it away for the picture, so look again when it does.
      var asked = parseFloat(params.get('wide')) || window.innerWidth;
      if (Math.abs(asked - own[0]) <= 1) asked = own[0];
      var corner = function () {
        free(target);
        var to = fixedAt(target, 0, 0);
        put(target, 'transform:' + ((to.move + (zoom === 1 || Math.abs(asked - to.width) < 0.1 ? '' : 'scale(' + asked / to.width + ')')) || 'none'));
      };
      keep(target, corner);
      window.addEventListener('resize', corner);
      document.documentElement.setAttribute('data-studio-isolated', '');
    });
  }
  function putAlone() { isolate(parseInt(params.get('only'), 10) || 0, false); document.documentElement.setAttribute('data-studio-isolated', ''); }
  if (params.get('only') != null && params.get('pptxbg') !== '1') whenSettled(putAlone);   // with ?pptxbg=1 it is done there
  // Paper. The browser prints on Letter sheets, and a page that is made of sheets of another size was cut there: an animation lost both
  // its sides, two of three social posts were gone. So each sheet of such a page gets paper of its own size. This is tried right before the
  // browser prints, with the page's rules for paper. It stays only if every word and picture still lies on its sheet, if the boxes around the
  // sheets do nothing but give them a place, and if only a few words stand beside them, which the studio names. Every other page, and
  // one where any of this can't be told, is printed as the browser does it.
  var PICTURE = /^(img|svg|canvas|video|iframe|object|embed)$/i, FIELD = /^(input|select|textarea|meter|progress)$/i;
  // Does the ::before or ::after of something stick out of a sheet? 0: no, 1: a shape does, 2: words do
  function endsOut(p) {
    var at = p.getBoundingClientRect(), k = drawn(p, at), w = wide(p), h = high(p), most = 0;
    [p].concat(Array.prototype.slice.call(p.querySelectorAll('*'))).forEach(function (el) {
      ['::before', '::after'].forEach(function (end) {
        var cs = getComputedStyle(el, end);
        if (cs.position !== 'absolute' || !endShows(el, end)) return;
        for (var box = el; box.parentElement && getComputedStyle(box).position === 'static' && getComputedStyle(box).transform === 'none';) box = box.parentElement;   // what its place counts from
        var r = box.getBoundingClientRect(), x = (r.left - at.left) / k + box.clientLeft + (parseFloat(cs.left) || 0), y = (r.top - at.top) / k + box.clientTop + (parseFloat(cs.top) || 0), more = 3 + parseFloat(cs.fontSize) / 4;
        if (x < -more || y < -more || x + (parseFloat(cs.width) || 0) > w + more || y + (parseFloat(cs.height) || 0) > h + more) most = Math.max(most, /[^"'\s]/.test(cs.content) ? 2 : 1);
      });
    });
    return most;
  }
  function shapesOut(p) {
    var at = p.getBoundingClientRect();
    return p.scrollWidth > wide(p) + 1 || p.scrollHeight > high(p) + 1 || Array.prototype.some.call(p.querySelectorAll('*'), function (el) { var r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && (r.left < at.left - .1 || r.top < at.top - .1 || r.right > at.right + .1 || r.bottom > at.bottom + .1); });
  }
  // The words and pictures on a sheet: is it to be seen, does it lie on the sheet (the box of a word is higher than its letters)
  function inked(p) {
    var at = p.getBoundingClientRect(), k = drawn(p, at), w = wide(p), h = high(p), out = [], range = document.createRange();
    for (var walk = document.createTreeWalker(p, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT), n; (n = walk.nextNode());) {
      var word = n.nodeType === 3;
      if (word ? !/\S/.test(n.data) : !PICTURE.test(n.nodeName) && !FIELD.test(n.nodeName)) continue;
      if (word) range.selectNodeContents(n);
      var r = (word ? range : n).getBoundingClientRect(), more = 3 + (word ? parseFloat(getComputedStyle(n.parentElement).fontSize) / 4 : 0);
      out.push({ by: n.parentElement, box: r, seen: r.width > 0 && r.height > 0,
        on: (r.left - at.left) / k >= -more && (r.top - at.top) / k >= -more && (r.right - at.left) / k <= w + more && (r.bottom - at.top) / k <= h + more });
    }
    return out;
  }
  // The browser takes a PDF nine seconds into the page. An effect that has ended by then has not always been drawn to its end: words that
  // fade in were missing now and then
  if (params.get('print') === '1') listen.call(window, 'beforeprint', function () {
    document.getAnimations().forEach(function (a) { try { if (a.timeline === document.timeline && a.effect.getComputedTiming().endTime <= 9000) a.finish(); } catch (e) { /* one without an end */ } });
  });
  // Where each box on a sheet lies, from its corner
  function boxes(p) {
    var at = p.getBoundingClientRect(), k = drawn(p, at);
    return Array.prototype.map.call(p.querySelectorAll('*'), function (el) { var r = el.getBoundingClientRect(); return r.width || r.height ? [r.left - at.left, r.top - at.top, r.right - at.left, r.bottom - at.top].map(function (v) { return v / k; }) : null; });
  }
  function alike(a, b) { return a.length === b.length && a.every(function (r, i) { return !r || !b[i] ? !r && !b[i] : r.every(function (v, side) { return Math.abs(v - b[i][side]) < 4; }); }); }
  // Does the page say itself how it is printed: the size of its paper, its margins, or what stands in them
  function namesPaper() {
    var found = false, look = function (rules) {
      Array.prototype.forEach.call(rules || [], function (r) {
        if (r.type === 6) found = found || /[{;\s]size\s*:|@(top|bottom|left|right)-/.test(r.cssText) || ['Top', 'Right', 'Bottom', 'Left'].some(function (s) { return parseFloat(r.style['margin' + s]) > 0; });
        try { look(r.styleSheet ? r.styleSheet.cssRules : r.cssRules); } catch (e) { /* from another site: it can't be read */ }
      });
    };
    look(Array.prototype.map.call(document.styleSheets, function (s) { return { styleSheet: s }; }));
    return found;
  }
  // Has it a height of its own: in px (in and vh come as px), or a share of a box that has one
  function tall(el) {
    var h = el && el.computedStyleMap().get('height');
    return !el || h.unit === 'px' || (h.unit === 'percent' && (/^(absolute|fixed)$/.test(getComputedStyle(el).position) || tall(el.parentElement)));
  }
  // A sheet has a height of its own. A box that is as high as its words make it is a column of a website, and one that has grown past
  // its least height or its shape is a document that flows
  function isSheet(el) {
    var cs = getComputedStyle(el), css = el.computedStyleMap(), auto = function (k) { return String(css.get(k)) === 'auto'; }, least = css.get('min-height'), shape = /([\d.]+) \/ ([\d.]+)/.exec(cs.aspectRatio);
    if (el === document.body || el.getRootNode() !== document) return false;
    if (auto('height') && least.unit === 'px' && least.value > 0) return high(el) <= least.value + 1;
    return tall(el) || (/^(absolute|fixed)$/.test(cs.position) && !auto('top') && !auto('bottom')) || (!!shape && high(el) <= wide(el) * shape[2] / shape[1] + 2) || el.hasAttribute('data-screen-label');   // (named as a screen, as the email starting page is)
  }
  // The sheets of this page, the boxes they are in and what stands beside them. Or null: then it is printed as the browser does it
  function sheetsOf() {
    var sheets = studioPages().filter(function (p) { return !hidden(p); }), wraps = [document.body], beside = [];   // (one that is not shown gets no empty sheet)
    if (!sheets.length || !sheets.every(isSheet) || namesPaper() || onPaper) return null;
    if (sheets.length > 1 && sheets.every(function (p) { return wide(p) * high(p) < 200000; })) return null;   // cards or labels, laid out to be cut
    if (sheets.some(function (p) { return Math.max(wide(p), high(p)) > 19200; })) return null;   // 200 in: some programs show no longer paper
    var ink = sheets.map(inked);
    // Words or pictures over its edge would be cut off with the paper, and one that scrolls would show less than its window does
    if (sheets.some(function (p, i) {
      var cs = getComputedStyle(p), flows = /auto|scroll/;
      if (numbered(cs)) return true;
      if ((flows.test(cs.overflowY) && p.scrollHeight > p.clientHeight + 2) || (flows.test(cs.overflowX) && p.scrollWidth > p.clientWidth + 2)) return true;
      return cs.overflowY === 'visible' && (endsOut(p) === 2 || ink[i].some(function (n) {
        return n.seen && !n.on && n.box.right + window.scrollX > 2 && n.box.bottom + window.scrollY > 2 && !hidden(n.by) && seen(n.by, null, n.box);
      }));
    })) return null;
    var rtl = getComputedStyle(sheets[0].parentElement).direction === 'rtl', at = sheets.map(function (p) { return p.getBoundingClientRect(); });
    if (at.some(function (r, i) {   // the order they have in the file is not the one they have on the page
      var b = i ? at[i - 1] : null;
      return b && (r.bottom <= b.top + 1 || (r.top < b.bottom - 1 && (rtl ? r.left >= b.right - 1 : r.right <= b.left + 1)));
    })) return null;
    sheets.forEach(function (p) { for (var a = p.parentElement; a && a !== document.body; a = a.parentElement) if (wraps.indexOf(a) < 0) wraps.push(a); });
    wraps.forEach(function (box) {
      Array.prototype.forEach.call(box.childNodes, function (n) {
        if (n.nodeType === 3 ? !/\S/.test(n.data) : n.nodeType !== 1 || wraps.indexOf(n) >= 0 || sheets.indexOf(n) >= 0 || /^(SCRIPT|STYLE|LINK|TEMPLATE)$/.test(n.tagName) || n.id === '__studio_layer') return;
        // a running header or footer (its place is fixed, and there is nothing in it to press) is printed on every sheet
        if (n.nodeType === 1 && getComputedStyle(n).position === 'fixed' && !n.matches('a, button') && !n.querySelector('a, button, input, select, textarea')) return;
        beside.push(n);
      });
    });
    return { sheets: sheets, ink: ink, wraps: wraps, beside: beside };
  }
  function paints(cs) { return cs.backgroundImage !== 'none' || alpha(cs.backgroundColor) > 0 || ['Top', 'Right', 'Bottom', 'Left'].some(function (s) { return parseFloat(cs['border' + s + 'Width']) > 0; }); }
  // Is there more to see in what stands beside the sheets than words: a picture, a chart, a code, a colored box? What there is to press (a
  // menu, the bar with the print button, a question about cookies) may have a color and small icons
  function moreThanWords(n) {
    var press = 'a[href], button, input, select, textarea, [role="button"], [onclick]', bar = n.matches(press) || !!n.querySelector(press);
    return [n].concat(Array.prototype.slice.call(n.querySelectorAll('*'))).some(function (el) {
      var r = el.getBoundingClientRect(), cs = getComputedStyle(el), least = Math.min(r.width, r.height), most = Math.max(r.width, r.height);
      if (least <= 3 || hidden(el)) return false;   // (a line)
      if (el.localName.indexOf('-') > 0 && !/\S/.test(el.textContent)) return true;   // of a component nothing is known
      if (PICTURE.test(el.nodeName) || /url\(/.test(cs.backgroundImage)) return !bar || most > 48;
      if (bar && (el.closest(press) || el.querySelector(press))) return false;
      return (paints(cs) && (!bar || least > 8)) || (!bar && (endShows(el, '::before') || endShows(el, '::after')));
    });
  }
  // Does it lie on a sheet (a title over a poster, a stamp over an invoice), or is it as large as one (a title slide with a name of its own)?
  // Then it belongs to them. (What stays in the window, with something to press, lies over whatever is there.)
  function belongs(n, sheets) {
    var range = document.createRange(), at = sheets.map(function (p) { return p.getBoundingClientRect(); }), least = Math.min.apply(null, at.map(function (r) { return r.width * r.height; }));
    if (n.nodeType === 1 && getComputedStyle(n).position === 'fixed') return false;
    range.selectNodeContents(n);
    var r = n.nodeType === 1 ? n.getBoundingClientRect() : range.getBoundingClientRect();
    if (r.width * r.height > least / 3) return true;
    for (var walk = document.createTreeWalker(n, NodeFilter.SHOW_TEXT), t = n.nodeType === 3 ? n : walk.nextNode(); t; t = walk.nextNode()) {
      if (!/\S/.test(t.data) || (t.parentElement && hidden(t.parentElement))) continue;
      range.selectNodeContents(t); r = range.getBoundingClientRect();
      if (r.width && at.some(function (s) { return Math.min(r.right, s.right) - Math.max(r.left, s.left) > 3 && Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top) > 3; })) return true;
    }
    return false;
  }
  // Does the ::before or ::after of a box show something
  function endShows(box, end) {
    var cs = getComputedStyle(box, end);
    if (/^(none|normal)$/.test(cs.content) || cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    return /[^"'\s]/.test(cs.content) || (parseFloat(cs.width) > 8 && parseFloat(cs.height) > 8 && paints(cs));
  }
  function words(s) {   // (also those that the style sheet writes, and what is typed in a field)
    return s.beside.map(function (n) {
      if (n.nodeType === 3) return n.data;
      if (hidden(n)) return '';
      return [n.innerText].concat([n].concat(Array.prototype.slice.call(n.querySelectorAll('*'))).map(function (el) {
        if (hidden(el)) return '';
        var typed = /^(input|textarea)$/i.test(el.nodeName) && !/^(checkbox|radio|hidden|button|submit|reset|range|color|file|image)$/.test(el.type) ? el.value : '';
        return ['::before', '::after'].map(function (end) { var said = endShows(el, end) && /^"(.*)"$/.exec(getComputedStyle(el, end).content); return said ? said[1] : ''; }).concat(typed).join(' ');
      })).join(' ');
    }).join(' ').replace(/\s+/g, ' ').trim();
  }
  // The boxes around the sheets are taken away on paper. So all they may say is where the sheets stand, what color the desk has, and what is
  // handed down to all in them. With anything else (a frame, a filter, a counter, a container that rules go by) they have to stay
  var PLACE = new RegExp('^(align|animation|aspect-ratio|background|(-webkit-)?border-.*radius|block-size|bottom|box-(shadow|sizing)|clear|column|cursor|display|flex|float|gap|grid|height|inline-size|inset|justify|left|' +
    'margin|max|min|order$|overflow|overscroll|padding|perspective-origin|place|position$|resize|right|rotate|row-gap|scale|scroll|(-webkit-)?tap|text-size-adjust|top|touch-action|transform|transition|translate|unicode-bidi|(-webkit-)?user-select|vertical-align|width|will-change|z-index|zoom)');
  function numbered(cs) { return cs.display === 'list-item' && (cs.listStyleType !== 'none' || cs.listStyleImage !== 'none'); }   // (its number stands beside it)
  function onlyPlaces(box) {
    var probe = document.createElement('studio-probe'), own = getComputedStyle(box), plain = getComputedStyle(probe);
    if (box.shadowRoot || (box.localName.indexOf('-') > 0 && window.customElements.get(box.localName))) return false;
    box.appendChild(probe);   // it has what is handed down, and nothing else
    var fine = Array.prototype.every.call(own, function (k) { return PLACE.test(k) || own.getPropertyValue(k) === plain.getPropertyValue(k); });
    probe.remove();
    return fine && !/\binset\b/.test(own.boxShadow) && own.columnRuleStyle === 'none' && !numbered(own);
  }
  // Would more be left out than a few words: a photo that the sheets lie on, a frame around them, a picture beside them, a text
  function tooMuch(s) {
    var letters = function (t) { return (t || '').replace(/\s/g, '').length; }, all = function (sel) { return s.sheets.every(function (p) { return p.matches(sel); }); };
    if (s.sheets.some(function (p) { return around(p).some(function (box) { return s.wraps.indexOf(box) < 0; }); })) return true;   // it lies in the boxes of a component
    if (s.wraps.concat(document.documentElement).some(function (box) {
      var cs = getComputedStyle(box), stays = box === document.body || box === document.documentElement;
      return /url\(/.test(cs.backgroundImage) || (stays ? ['Top', 'Right', 'Bottom', 'Left'].some(function (e) { return parseFloat(cs['border' + e + 'Width']) > 0; }) : !onlyPlaces(box)) ||
        ['::before', '::after'].some(function (end) { return endShows(box, end) && !(box === document.body && getComputedStyle(box, end).position === 'fixed'); });   // (that is printed on every sheet)
    })) return true;
    if (s.beside.some(function (n) { return (n.nodeType === 1 && (hidden(n) ? false : moreThanWords(n) || belongs(n, s.sheets))) || (n.nodeType === 3 && belongs(n, s.sheets)); })) return true;
    // A few labels and the legal line, when their author named the sheets as screens or stages; no more than is on them, when a class
    // says "page" or "slide"; next to nothing beside a box that only has the size of a sheet
    return letters(words(s)) > (all('[data-dc-page], [data-screen-label], [data-om-exportable-video-with-duration-secs], phone-frame, watercolor-painting') ? 200
      : all('.page, .slide, browser-window, [class$="-page"], [class$="-sheet"]') ? Math.min(200, Math.max(60, letters(s.sheets.map(function (p) { return p.innerText; }).join('')))) : 60);
  }
  // The color that lies behind a sheet: that of the box it is in (the page's own ground is printed by the browser). '': none, null: it is more
  // than one color, and something of it shows through
  function ground(p) {
    var cs = getComputedStyle(p), up = around(p), at = up.indexOf(document.body);
    var under = (at < 0 ? up : up.slice(0, at)).map(function (n) { return getComputedStyle(n); }).filter(function (c) { return c.backgroundImage !== 'none' || alpha(c.backgroundColor) > 0; })[0];
    if (!under || alpha(cs.backgroundColor) === 1) return '';
    if (alpha(cs.backgroundColor) === 0 && under.backgroundImage === 'none' && alpha(under.backgroundColor) === 1) return under.backgroundColor;
    var image = cs.backgroundImage, covers = image !== 'none' && ((cs.backgroundSize === 'auto' && !/rgba\(|\/ |url\(/.test(image)) || (/cover$/.test(cs.backgroundSize) && /\.jpe?g["')?#]/i.test(image)));   // (a photo has no holes)
    return covers ? '' : null;
  }
  var undo = [], leftOut = '';   // while a page is printed on sheets of its own: what puts it back as it was, and the words that are not printed
  function takeOff() { undo.splice(0).reverse().forEach(function (f) { f(); }); }
  // On paper a page gets the layout of a narrow window, and what goes by the size of the window goes by the paper. The sheets shall look as
  // they do here: rules for some widths, and sizes in vw and vh, stay as they are now. And the rules for paper count at once, to see what
  // they do. Returns what gives them back to the paper, or null when a size can't be held.
  function likePaper() {
    var then = [], held = true, w = window.innerWidth, h = window.innerHeight, UNIT = /(-?[\d.]+)(?:[sld]?v([wh])|v(min|max))\b/g, ANY = /\dv[wh]\b|\d[sld]v[wh]\b|\dvm(in|ax)\b/;
    var media = function (m) {
      var was = m && m.mediaText;
      if (!was) return;
      var paper = layers(was).filter(function (q) { return !/^(only )?(screen|speech)\b|^not (all|print)\b|prefers-color-scheme: ?dark/.test(q); })   // (paper is light)
        .map(function (q) { return q.replace(/^(only )?print\b|^not screen\b/, 'all').replace(/\(prefers-color-scheme: ?light\)/, '(min-width: 0px)'); }).join(',') || 'not all';
      var here = window.matchMedia(paper).matches, goes = /width|height|orientation|ratio/.test(paper) && !/prefers|hover|pointer/.test(paper);
      if (paper === was && !goes) return;
      undo.push(function () { m.mediaText = was; });
      then.push(function () { m.mediaText = !goes ? was : here ? was + ',print' : 'not all'; });
      m.mediaText = paper;
    };
    var units = function (style) {   // one by one: a rule that is written back as a whole can lose what goes by a var()
      if (!style || !ANY.test(style.cssText)) return;
      Array.prototype.slice.call(style).forEach(function (k) {
        var v = style.getPropertyValue(k), rank = style.getPropertyPriority(k), px = /url\(|["']/.test(v) ? v : v.replace(UNIT, function (all, n, side, end) { return n * (side === 'w' ? w : side === 'h' ? h : Math[end](w, h)) / 100 + 'px'; });
        if (px === v) return;
        undo.push(function () { style.setProperty(k, v, rank); });
        style.setProperty(k, px, rank);
      });
      if (ANY.test(style.cssText.replace(/url\([^)]*\)|"[^"]*"/g, ''))) held = false;
    };
    var look = function (of) {
      media(of.media);
      units(of.style);
      try { Array.prototype.forEach.call((of.styleSheet || of).cssRules || [], look); } catch (e) { /* from another site: it can't be read */ }
    };
    Array.prototype.forEach.call(document.styleSheets, look);
    Array.prototype.forEach.call(document.adoptedStyleSheets || [], look);
    document.querySelectorAll('[style*="vw"],[style*="vh"],[style*="vm"]').forEach(function (el) {
      var was = el.getAttribute('style');
      undo.push(function () { el.setAttribute('style', was); });
      units(el.style);
    });
    return held ? function () { then.forEach(function (f) { f(); }); } : null;
  }
  function putOn(s) {
    var css = '', st = document.createElement('style');
    var whole = function (px) { return Math.ceil(px * 0.75 - 0.01) / 0.75; };   // a PDF counts in whole points: a sheet of half a point more showed a thin line at its foot
    var mark = function (el, name, value) { el.setAttribute(name, value); undo.push(function () { el.removeAttribute(name); }); };
    if (s.beside.reduce(function (sum, n) { return sum + (n.nodeType === 3 ? n.data : n.innerText || '').length; }, 0) > 3000) return false;   // a website, with something of the size of a sheet
    var unseen = s.beside.reduce(function (all, n) { return n.nodeType === 1 ? all.concat(n, Array.prototype.slice.call(n.querySelectorAll('*'))) : all; }, []).filter(hidden);
    var was = s.sheets.map(function (p) { return [wide(p), high(p)]; }), sizes = was.map(function (size) { return size.map(whole); }), done = likePaper();
    if (!done) return false;
    // Some pages show more on paper: all of their slides, or a footer. Or their sheets have another size there
    if (studioPages().some(function (p) { return s.sheets.indexOf(p) < 0 && !hidden(p); }) || !unseen.every(hidden) || tooMuch(s) ||
        s.sheets.some(function (p, i) { return hidden(p) || Math.abs(wide(p) - was[i][0]) > 2 || Math.abs(high(p) - was[i][1]) > 2; })) return false;
    var grounds = s.sheets.map(ground), said = words(s), before = s.sheets.map(boxes), tops = s.sheets.map(atItsTop);
    if (grounds.indexOf(null) >= 0) return false;
    s.sheets.forEach(function (p, i) {
      var cs = getComputedStyle(p), w = sizes[i][0], h = sizes[i][1], clips = cs.overflowX !== 'visible' || cs.overflowY !== 'visible';
      var show = { inline: 'block', 'inline-block': 'block', 'inline-flex': 'flex', 'inline-grid': 'grid' }[cs.display] || cs.display;
      if (show === 'block' && !clips) show = 'flow-root';   // or the margin of its first words would push it down, onto the next sheet
      css += '@page studio' + i + '{size:' + w + 'px ' + h + 'px;margin:0}[data-studio-sheet="' + i + '"]{page:studio' + i + ';display:' + show + '!important;' +
        (/^(absolute|fixed|sticky)$/.test(cs.position) ? 'position:relative!important;' : '') +
        'inset:auto!important;float:none!important;transform:none!important;translate:none!important;rotate:none!important;scale:none!important;zoom:1!important;transition:none!important;' +
        'box-sizing:border-box!important;width:' + w + 'px!important;height:' + h + 'px!important;min-width:0!important;max-width:none!important;min-height:0!important;' +
        'max-height:none!important;margin:0!important;break-inside:avoid!important;box-shadow:' +
        ((cs.boxShadow !== 'none' && layers(cs.boxShadow).filter(function (one) { return /\binset\b/.test(one); }).join(',')) || 'none') + '!important;' +   // (a frame that is drawn inside)
        'contain:size!important;' +   // in one piece: a circle over its foot was drawn as if it ended there
        // It ends at its edge: a hair over its foot made one more sheet, a shape over its right edge made the browser print all of it smaller,
        // and one over its top came out on the sheet before. (With round corners only when it has to: they would cut what is in them)
        (!clips && (!/[1-9]/.test(cs.borderRadius) || shapesOut(p) || endsOut(p)) ? 'overflow:clip!important;' : '') +
        (grounds[i] ? 'background-color:' + grounds[i] + '!important;' : '') + '}';
      mark(p, 'data-studio-sheet', i);
    });
    s.wraps.forEach(function (box) { if (box !== document.body) mark(box, 'data-studio-wrap', ''); });
    s.beside.forEach(function (n) {
      if (n.nodeType === 1) {   // (a drawing that only holds gradients and clips for others has to stay, without a size, or they are gone)
        mark(n, n.querySelector('linearGradient, radialGradient, pattern, clipPath, mask, filter, marker, symbol') ? 'data-studio-defs' : 'data-studio-off', '');
        return;
      }
      var text = n.data;   // words of their own between the sheets (no box around them: it would count as one more part)
      n.data = ''; undo.push(function () { n.data = text; });
    });
    st.id = '__studio_sheets';
    st.textContent = css + 'html,body{display:block!important;margin:0!important;padding:0!important;border:0!important;width:auto!important;height:auto!important;' +
      'min-width:0!important;max-width:none!important;min-height:0!important;max-height:none!important;overflow:visible!important;zoom:1!important;transform:none!important}' +
      '[data-studio-wrap]{display:contents!important;zoom:1!important}[data-studio-off]{display:none!important}' +
      ['::before', '::after'].filter(function (end) { return !endShows(document.body, end); }).map(function (end) { return 'body' + end + ','; }).join('') +
      '[data-studio-wrap]::before,[data-studio-wrap]::after{content:none!important}' +   // (one after the last sheet made an empty one)
      '[data-studio-defs]{display:block!important;position:absolute!important;top:0!important;left:0!important;width:0!important;height:0!important;margin:0!important;padding:0!important;border:0!important;overflow:hidden!important}';
    document.head.appendChild(st); undo.push(function () { st.remove(); });
    var more = s.sheets.map(function (p, i) {   // the margin of its first words lay outside of the sheet, and would push them down in it
      var first = tops[i], low = first ? below(p, first) : 0;
      if (Math.abs(low) < 0.5) return '';
      mark(first, 'data-studio-top', i);
      return '[data-studio-top="' + i + '"]{margin-top:' + ((parseFloat(getComputedStyle(first).marginTop) || 0) - low) + 'px!important}';
    }).join('');
    if (more) st.textContent += more;
    // Do the sheets lie under one another now, with nothing between them, each at the edge? Does each box on them lie where it did, and each word
    // and picture on its sheet? (One that does not was cut off on the screen too.)
    var down = 0, edge = document.documentElement.clientWidth;
    if (!s.sheets.every(function (p, i) {
      var r = p.getBoundingClientRect(), top = r.top + window.scrollY - down, left = r.left + window.scrollX;
      down += sizes[i][1];
      return Math.abs(top) < 1.5 && (Math.abs(left) < 1.5 || Math.abs(left + r.width - edge) < 1.5) && Math.abs(r.width - sizes[i][0]) < 1.5 && Math.abs(r.height - sizes[i][1]) < 1.5 &&
        alike(before[i], boxes(p)) && inked(p).every(function (n, k) { return !n.seen || n.on || (s.ink[i][k].seen && !s.ink[i][k].on); });
    })) return false;
    done(); st.media = 'print';
    leftOut = said;
    return true;
  }
  // The studio watches the page for changes. These are none: they are gone again, or not on the screen
  function quietly(f) { return function () { window.__studioQuiet = true; try { f(); } finally { Promise.resolve().then(function () { window.__studioQuiet = false; }); } }; }
  var ownSheets = quietly(function () {
    takeOff(); leftOut = '';
    var s = null, still = document.createElement('style'), x = window.scrollX, y = window.scrollY;
    var runs = document.getAnimations(), at = runs.map(function (a) { return a.currentTime; });
    try { s = sheetsOf(); } catch (e) { /* as the browser does it */ }
    if (!s) return;
    // or a slide that shows on paper would only be on its way when it is looked at, and a scroll bar that came for a moment could stay
    still.textContent = '*,*::before,*::after{transition:none!important}html{overflow:hidden!important;color-scheme:light!important}';   // (paper is light)
    document.head.appendChild(still);
    try { if (!putOn(s)) takeOff(); } catch (e) { takeOff(); }
    if (document.documentElement.offsetWidth >= 0) still.remove();   // (asking for its width lays the page out as it was, before anything may move again)
    window.scrollTo({ left: x, top: y, behavior: 'instant' });
    // An effect that is off on paper would begin anew
    document.getAnimations().forEach(function (a) {
      if (!a.animationName || runs.indexOf(a) >= 0) return;
      var i = runs.findIndex(function (r) { return r.animationName === a.animationName && r.effect.target === a.effect.target && r.effect.pseudoElement === a.effect.pseudoElement; });
      try { if (i >= 0) a.currentTime = at[i]; else a.finish(); } catch (e) { /* one without an end */ }
    });
  });
  atPrint = ownSheets; printLast();   // of a PDF, and of the print dialog
  window.__studioPrintLast = printLast;
  window.addEventListener('afterprint', quietly(takeOff));
  window.__studioLeftOut = function () { return leftOut; };   // the words that were not printed: the studio says it
  window.__studioBeside = function () { ownSheets(); quietly(takeOff)(); return leftOut; };   // or will not be in the PDF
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
    var cur = 0, total = 0;
    var go = function (n) { if (isDeck()) return; total = isolate(n, true); cur = Math.max(0, Math.min(total - 1, n)); try { window.parent.postMessage({ type: '__studio_present_at', index: cur, total: total }, '*'); } catch (e) { /* alone */ } };
    var play = function () { if (window.__animStage) window.__animStage.play(); };
    whenSettled(function () { go(0); play(); });
    window.addEventListener('message', function (e) { if (e.data && e.data.type === '__studio_present_go') go(e.data.index); });
    window.addEventListener('resize', function () { go(cur); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { try { window.parent.postMessage({ type: '__studio_present_end' }, '*'); } catch (x) { /* alone */ } return; }
      if (isDeck() || !total) return;   // a design without pages (an app's screen, a website) stays as it is, and the keys scroll it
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
