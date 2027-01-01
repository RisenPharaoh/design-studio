"""What people do in the editor, with a real mouse and real keys: nothing that is typed or changed is lost without a question, the buttons do
what they say, and nothing on the screen is cut off.

It uses the second studio and the browser of tests/test_look.py (a sandbox on a temporary folder, and the PC's Edge or Chrome without a
window). Your projects, settings and running studio are never touched.

Run it from PowerShell (Edge's headless mode does not start from Git Bash), or in any terminal on a Mac or on Linux, in about four minutes:
    py -3 -B tests\\test_editor.py
    python3 -B tests/test_editor.py
"""
import json
import re
import sys
import time
import unittest

from test_look import DS, PROJECT, Browser, S, call, quote, start_studio, stop_studio

SHEET = ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>Fair poster</title><style>body{margin:0;width:800px;font:20px/1.4 Arial}.band{background:#1d5c3a;color:#fff;padding:20px}"
         "li{margin:12px 0}</style></head><body>\n<div class=\"band\"><h1>Village fair</h1><p class=\"when\">Saturday 14 June</p></div>\n"
         "<ul>\n<li>Cakes and jam</li>\n<li>Tug of war</li>\n<li>Live music</li>\n</ul>\n<p class=\"foot\">Free entry</p>\n</body></html>\n")
LONG = "Letter to stall holders about parking.html"   # a name of an ordinary length: 42 letters


class Hands(Browser):
    """The browser of the look's tests, with a mouse and a few more keys."""
    VK = dict(Browser.VK, **{"z": 90, "y": 89, "a": 65, "n": 78, "c": 67, "Delete": 46, "ArrowRight": 39, " ": 32})

    def middle(self, css, inside=False):
        """Where the middle of the first element that matches is in the window. inside: of the page that is open in the editor, which may just be read again."""
        self.wait("(d => d && d.querySelector(%s))(%s)" % (json.dumps(css), "document.querySelector('#frame').contentDocument" if inside else "document"), "something that matches " + css, 20)
        return self.js("""(() => {
          const f = document.querySelector('#frame'), e = (%s ? f.contentDocument : document).querySelector(%s);
          if (!e) throw new Error('nothing matches ' + %s);
          e.scrollIntoView({ block: 'nearest' });
          const r = e.getBoundingClientRect(), o = %s ? f.getBoundingClientRect() : { left: 0, top: 0 }, k = %s ? f.getBoundingClientRect().width / f.offsetWidth : 1;
          return [o.left + (r.left + r.width / 2) * k, o.top + (r.top + r.height / 2) * k];
        })()""" % (json.dumps(inside), json.dumps(css), json.dumps(css), json.dumps(inside), json.dumps(inside)))

    def mouse(self, kind, x, y, **more):
        self.cmd("Input.dispatchMouseEvent", type=kind, x=x, y=y, **more)

    def click(self, css, inside=False, times=1, button="left"):
        x, y = self.middle(css, inside) if isinstance(css, str) else css
        self.mouse("mouseMoved", x, y)
        for n in range(1, times + 1):
            self.mouse("mousePressed", x, y, button=button, clickCount=n)
            self.mouse("mouseReleased", x, y, button=button, clickCount=n)
        time.sleep(0.3)

    def drag(self, *points):
        self.mouse("mouseMoved", *points[0])
        self.mouse("mousePressed", *points[0], button="left", clickCount=1)
        for x, y in points[1:]:
            self.mouse("mouseMoved", x, y, button="left", buttons=1)
            time.sleep(0.02)
        self.mouse("mouseReleased", *points[-1], button="left", clickCount=1)
        time.sleep(0.15)

    def words(self, text):
        self.cmd("Input.insertText", text=text)

    def press(self, name, ctrl=False, text=None):
        """A key, with Ctrl (on a Mac with ⌘) or with the letter it types."""
        mac = sys.platform == "darwin"
        code = dict(key=name, modifiers=0 if not ctrl else 4 if mac else 2, **self.number(self.VK.get(name) or 191))
        more = {"text": text} if text else {"commands": ["selectAll"]} if mac and ctrl and name == "a" else {}   # there it comes from the browser's menu, and here is none
        self.cmd("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **dict(code, **more))
        self.cmd("Input.dispatchKeyEvent", type="keyUp", **code)
        time.sleep(0.3)

    def button(self, words, within="body"):
        """Press the button that says exactly this."""
        self.js("(() => { const b = [...document.querySelectorAll(%s + ' button')].find(x => x.textContent.trim() === %s && x.offsetWidth); if (!b) throw new Error('no button ' + %s); b.click(); })()"
                % (json.dumps(within), json.dumps(words), json.dumps(words)))
        time.sleep(0.2)

    def dialog(self):
        """What the open box asks, "" if there is none. The keyboard is in it then: it gets there a moment after the box."""
        if self.js("document.querySelector('#modal').hidden"):
            return ""
        self.wait("document.querySelector('#modal').hidden || document.querySelector('#modal').contains(document.activeElement)", "the keyboard in the box", 10)
        return self.js("document.querySelector('#modalTitle').textContent")

    def toasts(self):
        return self.js("[...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' | ')")

    def tool(self, name):
        self.js("document.querySelector('#modes [data-mode=%s]').click()" % name)

    def tab(self, name):
        self.js("document.querySelector('#rightTabs [data-tab=%s]').click()" % name)

    def open(self, page):
        """A page from the list at the left, as a person opens it (each is a step for the browser's Back)."""
        self.js("[...document.querySelectorAll('#pageList .pl-item')].find(x => x.querySelector('.pl-name').textContent.trim() === %s).click()" % json.dumps(page))
        self.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && decodeURIComponent(d.location.pathname).endsWith(%s) && d.getElementById('__studio_layer'); })()" % json.dumps("/" + page + ".html"), page)
        time.sleep(0.8)

    def at(self):
        """Where the address says we are, and which page is in the frame."""
        return self.js("[decodeURIComponent(location.hash).split('/').slice(3).join('/'), document.querySelector('#frameWrap').hidden ? '' : decodeURIComponent(document.querySelector('#frame').contentWindow.location.pathname).split('/').slice(3).join('/')]")

    def state(self):
        return self.js("(document.querySelector('#edState') || {}).textContent || ''")


class Editor(unittest.TestCase):
    """A project of its own for every test, so that each can be run alone."""

    @classmethod
    def setUpClass(cls):
        start_studio()
        if not S["browser"]:
            stop_studio()
            raise unittest.SkipTest("No Edge or Chrome found.")
        cls.b = Hands()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.b.close()
        finally:
            stop_studio()

    def project(self, **pages):
        name = "Editor %d" % len(call("GET", "/api/projects")["projects"])
        call("POST", "/api/projects/new", {"name": name, "designSystem": DS})
        self.folder = S["tmp"] / "projects" / name
        for rel, text in dict({"Fair poster.html": SHEET}, **pages).items():
            (self.folder / rel).write_text(text, encoding="utf-8")
        return name

    def there(self, page="Fair poster.html"):
        for _ in range(40):
            try:
                return (self.folder / page).read_text(encoding="utf-8")
            except PermissionError:   # Windows, while the studio puts the new file in its place
                time.sleep(0.05)
        return (self.folder / page).read_text(encoding="utf-8")

    def until(self, what, why, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if what():
                return
            time.sleep(0.1)
        self.fail("waited %d s for: %s. The open box: %r. The studio said: %r" % (secs, why, self.b.dialog(), self.b.toasts()))

    def answered(self, project, page, result, **more):
        """A message about a page, with its reply, as an AI engine leaves it in the project."""
        made = call("POST", "/api/ai", {"project": project, "path": page, "instruction": "Please.", "chat": None})["request"]
        f = self.folder / ".studio" / "requests" / (made["id"] + ".json")
        f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), status="done", engine="claude-code", result=result, steps=[], **more)), encoding="utf-8")
        return made["id"]


class NothingIsLost(Editor):
    def framed(self, css):
        """Is that part the one with the frame around it?"""
        return "(() => { const d = document.querySelector('#frame').contentDocument, s = d.querySelector('#__studio_layer .sel').getBoundingClientRect(), r = d.querySelector(%s).getBoundingClientRect(); return ['left', 'top', 'right', 'bottom'].every(k => Math.abs(s[k] - r[k]) < 12); })()" % json.dumps(css)

    def change(self, b, css, press="Italic", tab="edit"):
        """Select a part of the page and change its look in the Edit tab, without Apply."""
        b.tool("select")
        there = self.framed(css)
        for _ in range(3):   # (where a click takes the whole part first, the next one goes into it)
            b.click(css, inside=True)
            if b.js(there):
                break
        if not tab:
            return
        b.tab(tab)
        b.wait("document.querySelector('#pane-edit #edApply')", "the Edit tab")
        if press:
            b.button(press, "#pane-edit")

    def test_a_change_that_is_not_applied_is_asked_about(self):
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        b.click(".foot", inside=True)
        self.assertEqual(b.dialog(), "Save your edits?")
        b.key("Escape")   # neither: it stays as it is
        self.assertIn("1 change", b.js("document.querySelector('#edState').textContent"))
        b.click(".foot", inside=True)
        b.key("Enter")    # the keyboard is on Apply: Enter keeps the work (it was on Cancel, which dropped it)
        self.until(lambda: "font-style: italic" in self.there(), "the change in the file")
        self.assertRegex(self.there(), r'<li style="font-style: italic;">Cakes')

    ITALIC = "getComputedStyle([...document.querySelector('#frame').contentDocument.querySelectorAll('li')].find(x => x.textContent === 'Cakes and jam')).fontStyle"

    def test_a_change_outlives_a_page_that_is_read_again(self):
        """Claude saves the page, Reload, Undo, words typed elsewhere: a change that was shown and not applied was gone, without a word."""
        b, project = self.b, self.project()
        call("POST", "/api/file", {"project": project, "path": "Fair poster.html", "content": SHEET.replace("Free entry", "Free entry for all"), "label": "Longer"})
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        again = "(() => { const d = document.querySelector('#frame').contentDocument; return d && d.getElementById('__studio_layer') && !d.__seen; })()"

        def shown(after):
            b.wait(again, "the page, read again after " + after)
            time.sleep(0.8)
            self.assertEqual((b.state(), b.js(self.ITALIC)), ("1 change shown, not applied", "italic"), after)
            b.js("document.querySelector('#frame').contentDocument.__seen = true")
        b.js("document.querySelector('#frame').contentDocument.__seen = true")
        b.js("document.querySelector('#reloadBtn').click()")
        shown("Reload")
        (self.folder / "Fair poster.html").write_text(self.there().replace("<ul>", "<ul>\n<li>Raffle</li>"), encoding="utf-8")   # and its part is the second one now
        shown("a change on disk")
        b.tool("text")
        b.click(".when", inside=True)
        b.press("a", ctrl=True)
        b.words("Sunday")
        b.key("Enter")
        self.until(lambda: "Sunday" in self.there(), "the words that were typed")
        shown("words typed elsewhere")
        b.js("document.querySelector('#undoBtn').click()")
        shown("Undo")
        b.js("document.querySelector('#edApply').click()")
        self.until(lambda: "font-style: italic" in self.there(), "the change in the file")
        self.assertRegex(self.there(), r'<li>Raffle</li>\s*<li style="font-style: italic;">Cakes and jam')

    GONE = "/changed there meanwhile, so what you had not applied could not be put back/.test(document.querySelector('#toasts').textContent)"

    def test_a_change_never_goes_to_another_part(self):
        """The part was taken off the page meanwhile, by Claude, by Undo or in another program. The one that had moved into its place took the
        change, and Apply wrote it there. A part without words was mixed up with the next one even when nothing was taken away."""
        b = self.b
        boxes = "".join('<div style="width:90px;height:90px;background:%s"></div>\n' % c for c in ("red", "blue", "green"))
        project = self.project(**{"Fair poster.html": SHEET.replace("<ul>", boxes + '<img src="cakes.png" class="pic"><img src="dogs.png" class="pic">\n<ul>').replace("li{", ".pic{display:block;width:200px;height:90px;margin:40px}li{")})
        b.editor("Fair poster.html", project)
        frame = "document.querySelector('#frame').contentDocument"
        looks = "[...%s.querySelectorAll('li, p, img, div')].filter(e => !e.closest('#__studio_layer, [data-studio]') && /italic|contain|200px/.test(e.style.cssText)).map(e => e.style.background || e.getAttribute('src') || e.textContent).join()" % frame
        clear = "document.querySelector('#toasts').replaceChildren()"
        self.change(b, "li:nth-child(2)")
        (self.folder / "Fair poster.html").write_text(self.there().replace("<li>Tug of war</li>\n", ""), encoding="utf-8")
        b.wait(self.GONE, "what was dropped")
        self.assertEqual((b.js(looks), b.state()), ("", ""), "no other part has it")
        b.js(clear)
        self.change(b, "div[style*=blue]", press=None)
        b.js("(() => { const i = document.querySelector('#pane-edit input[title=width]'); i.value = 200; i.dispatchEvent(new Event('input')); })()")
        (self.folder / "Fair poster.html").write_text(self.there().replace('<div style="width:90px;height:90px;background:red">', '<div style="width:90px;height:90px;background:pink"></div>\n<div style="width:90px;height:90px;background:red">'), encoding="utf-8")
        b.wait("%s.querySelectorAll('div[style*=pink]').length === 1 && %s === 'blue'" % (frame, looks), "the change on the same box, in the page with one more")
        self.assertEqual(b.state(), "1 change shown, not applied")
        b.button("Discard", "#pane-edit")
        # by the studio's own buttons: a paragraph that Undo takes away again, and the copy of a picture
        self.change(b, "p.when", press=None)
        b.js("(() => { const s = [...document.querySelectorAll('#pane-edit select')].find(x => /Insert after/.test(x.textContent)); s.value = 'text'; s.dispatchEvent(new Event('change')); })()")
        b.wait("/New text/.test(%s.body.textContent)" % frame, "a new paragraph")
        time.sleep(1)
        b.click("li:nth-child(1)", inside=True)   # (what stands at the selected part is not in the way then)
        self.change(b, "p.when + p")
        b.js("document.querySelector('#undoBtn').click()")
        b.wait(self.GONE, "what was dropped after Undo")
        self.assertEqual(b.js(looks), "")
        b.js(clear)
        self.change(b, "img[src^=cakes]", press=None)
        b.button("Duplicate element", "#pane-edit")
        b.wait("%s.querySelectorAll('img[src^=cakes]').length === 2" % frame, "a second picture")
        time.sleep(1)
        b.click("li:nth-child(1)", inside=True)
        self.change(b, "img[src^=cakes] + img[src^=cakes]", press="Contain")
        b.js("document.querySelector('#undoBtn').click()")
        b.wait(self.GONE, "what was dropped with the copy")
        self.assertEqual(b.js(looks), "")
        self.assertNotRegex(self.there(), "italic|contain")

    def meanwhile(self, b, *swaps):
        """Somebody else changes the file: the text of it, and that the page was read again."""
        text = self.there()
        for a, z in swaps:
            self.assertEqual(text.count(a), 1, a)
            text = text.replace(a, z)
        b.js("document.querySelector('#toasts').replaceChildren(); document.querySelector('#frame').contentDocument.__old = true")
        (self.folder / "Fair poster.html").write_text(text, encoding="utf-8")
        b.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && !d.__old && d.getElementById('__studio_layer'); })()", "the page, read again")
        time.sleep(0.8)

    def test_a_part_that_looks_like_another_is_not_taken_for_it(self):
        """The same button on three cards, boxes and pictures without words, prices that move up by one: a change went to whatever looked the same."""
        cards = "".join('<div class="card"><h3>%s</h3><p>What you get for it, in a few words.</p><a class="btn%s" href="#join">Learn more</a></div>\n' % x for x in (("Basic", " featured"), ("Family", ""), ("Club", "")))
        shots = "".join('<div class="shot"><img src="%s.png"></div>\n' % x for x in ("dog", "cat", "hen"))
        prices = "<table>" + "".join("<tr><td>%s</td>\n<td>$%d</td></tr>\n" % x for x in (("Tea", 4), ("Cake", 5), ("Soup", 6))) + "</table>\n"
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("li{", ".shot{padding:20px;width:200px;height:60px}td{padding:6px 60px}.btn{display:inline-block;padding:9px}li{").replace("<ul>", cards + shots + prices + "<ul>")})
        b.editor("Fair poster.html", project)
        red = "[...document.querySelector('#frame').contentDocument.querySelectorAll('body *')].filter(e => !e.closest('#__studio_layer') && /31px/.test(e.style.cssText)).map(e => e.outerHTML + ' in ' + e.parentElement.firstElementChild.outerHTML).join()"

        def mark(css):   # a change that is easy to find again
            b.click("h1", inside=True)
            self.change(b, css, press=None)
            b.js("(() => { const i = document.querySelector('#pane-edit input[title=\"margin-left\"], #pane-edit input[title=width]'); i.value = 31; i.dispatchEvent(new Event('input')); })()")

        def then(where):   # it is on this part, or on none, and that is said
            if where:
                b.wait("%s.includes(%s)" % (red, json.dumps(where)), "the change on its own part")
                self.assertEqual(b.state(), "1 change shown, not applied")
                b.button("Discard", "#pane-edit")
            else:
                b.wait(self.GONE, "what was dropped")
                self.assertEqual(b.js(red), "")
        mark(".card:nth-of-type(2) .btn")   # Basic's, which loses its color to Family's
        self.meanwhile(b, ('btn featured" href="#join">Learn more</a></div>\n<div class="card"><h3>Family</h3><p>What you get for it, in a few words.</p><a class="btn"', 'btn" href="#join">Learn more</a></div>\n<div class="card"><h3>Family</h3><p>What you get for it, in a few words.</p><a class="btn featured"'))
        then(None)
        mark(".card:nth-of-type(3) .btn")   # and here only its own tag changes
        self.meanwhile(b, ("btn featured", "btn"))
        then("<h3>Family</h3>")
        mark("table tr:nth-child(2) td:nth-child(2)")   # what Cake costs is what Tea costs now
        self.meanwhile(b, ("$6", "$7"), ("$5", "$6"), ("$4", "$5"))
        then(None)
        mark("table tr:nth-child(2) td:nth-child(2)")
        self.meanwhile(b, ("<td>Tea</td>", "<td>Green tea</td>"))
        then("<td>Cake</td>")
        mark(".shot:nth-of-type(6)")   # the hen moves to the front
        self.meanwhile(b, ('<div class="shot"><img src="hen.png"></div>\n', ""), ('<div class="shot"><img src="dog.png">', '<div class="shot"><img src="hen.png"></div>\n<div class="shot"><img src="dog.png">'))
        then(None)
        mark(".shot:nth-of-type(6)")
        self.meanwhile(b, ("<h1>Village fair</h1>", "<h1>The village fair</h1>"), ("Free entry", "Free entry for all"))   # two places, and neither is near
        then('dog.png')
        self.assertNotIn("31px", self.there())

    def test_a_page_that_a_script_draws(self):
        """A list that comes a second after the page, and one that is drawn anew: the change was gone or said to be, or came back under the next one."""
        late = "<script>setTimeout(() => { document.querySelector('ul').innerHTML = ['Anna', 'Ben', 'Cleo'].map(n => '<li>' + n + ' bakes</li>').join(''); }, 900); document.addEventListener('keyup', () => { const l = document.querySelector('ol'); l.innerHTML = l.innerHTML; });</script>"
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("</ul>", "</ul>\n<ol><li>Tea</li><li>Cake</li></ol>").replace("</body>", late + "</body>")})
        b.editor("Fair poster.html", project)
        frame = "document.querySelector('#frame').contentDocument"
        looks = "[...%s.querySelectorAll('li, p')].filter(e => /italic|underline/.test(e.style.cssText)).map(e => e.textContent).join()" % frame
        b.wait("/Ben bakes/.test(%s.body.textContent)" % frame, "the list of the script")
        time.sleep(0.5)
        self.change(b, "ul li:nth-child(2)")
        b.js("%s.__old = true; document.querySelector('#reloadBtn').click()" % frame)   # nothing has changed: a script makes it, and it comes back all the same
        b.wait("!%s.__old && %s === 'Ben bakes'" % (frame, looks), "the change on the part that came later")
        self.assertEqual(b.state(), "1 change shown, not applied")
        b.button("Discard", "#pane-edit")
        self.change(b, "ol li:nth-child(2)")
        b.js("%s.dispatchEvent(new KeyboardEvent('keyup'))" % frame)   # the script draws the list anew
        b.wait("%s === 'Cake'" % looks, "the change on the new one")
        b.js("document.querySelector('#edApply').click()")
        self.until(lambda: '<li>Tea</li><li style="font-style: italic;">Cake</li>' in self.there(), "it in the file")
        # one that draws the list anew because of the change would go on for ever
        time.sleep(1.5)
        b.js("(() => { const d = %s, l = d.querySelector('ol'), o = new d.defaultView.MutationObserver(() => { l.innerHTML = '<li>Tea</li><li>Cake</li>'; o.takeRecords(); }); o.observe(l, { subtree: true, attributes: true }); })()" % frame)
        self.change(b, "ol li:nth-child(1)", press=None)
        b.js("(() => { const s = [...document.querySelectorAll('#pane-edit button')].find(x => x.title === 'underline' || x.textContent.trim() === 'Underline'); s.click(); })()")
        b.wait(self.GONE, "that it gave up")
        self.assertEqual(b.state(), "", "the Edit tab does not say that something is shown")
        b.click(".foot", inside=True)
        self.assertEqual(b.state(), "No changes")

    def test_a_change_outlives_a_slow_answer(self):   # on a busy PC it was given up after 1.5 seconds, though nobody had touched its part
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        self.slowly(b, 2500)
        self.meanwhile(b, ("Free entry", "Free entry for all"))
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, shown again", 14)

    @staticmethod
    def slowly(b, ms, what=r"/api/file\?"):
        """From now on the studio takes its time with these answers, as on a busy PC. (0: no longer.)"""
        b.js("(() => { const was = window.__fetch = window.__fetch || window.fetch; window.fetch = (u, o) => %d && new RegExp(%s).test(String(u)) ? new Promise(r => setTimeout(r, %d)).then(() => was(u, o)) : was(u, o); })()"
             % (ms, json.dumps(what), ms))

    @staticmethod
    def hold(b, what=r"/api/file\?"):
        """From now on these requests wait until let_go: what is done in between doesn't depend on how fast the computer is."""
        b.js("(() => { const was = window.__fetch = window.__fetch || window.fetch, go = new Promise(r => { window.__go = r; }); window.__held = 0;"
             " window.fetch = (u, o) => new RegExp(%s).test(String(u)) ? (window.__held++, go.then(() => was(u, o))) : was(u, o); })()" % json.dumps(what))

    @staticmethod
    def held(b):
        b.wait("window.__held", "the request that is held")

    @staticmethod
    def let_go(b):
        b.js("window.fetch = window.__fetch; window.__go()")

    def reload(self, b):
        b.js("document.querySelector('#frame').contentDocument.__old = true; document.querySelector('#reloadBtn').click()")
        b.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && !d.__old && d.getElementById('__studio_layer'); })()", "the page, read again")

    @staticmethod
    def field(b, name, value):
        """Type into a field of the Edit tab."""
        b.js("(() => { const i = document.querySelector('#pane-edit input[title=%s]'); i.scrollIntoView({ block: 'center' }); i.focus(); i.select(); })()" % name)
        b.words(value)

    LI = "document.querySelector('#frame').contentDocument.querySelector('li:nth-child(%d)').style.cssText"

    def test_what_is_typed_and_pressed_while_the_page_is_read_again(self):   # the tab looked alive, and typing, Apply and Discard did nothing
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        self.slowly(b, 2500)
        self.reload(b)
        self.field(b, "line-height", "60")
        b.press("Tab")
        b.click("#edApply")
        self.until(lambda: '<li style="font-style: italic; line-height: 60px;">Cakes and jam</li>' in self.there(), "both changes in the file")
        self.slowly(b, 0)
        b.wait("document.querySelector('#frame').contentDocument.readyState === 'complete' && %s === 'font-style: italic; line-height: 60px;'" % (self.LI % 1), "the page with them")
        time.sleep(1.5)
        self.assertEqual((b.dialog(), b.state()), ("", "No changes"))
        self.change(b, "li:nth-child(2)")
        self.slowly(b, 2500)
        self.reload(b)
        b.button("Discard", "#pane-edit")
        time.sleep(4)
        self.assertEqual((b.js(self.LI % 2), b.state()), ("", "No changes"))
        self.assertEqual(self.there().count("style="), 1)

    def test_a_field_that_only_has_the_keyboard_is_no_change(self):   # the height that the line had before went into the file, though nobody had typed it
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)", press=None)
        self.field(b, "font-size", "48")
        b.press("Tab")
        there = b.js("document.activeElement.title")
        self.assertEqual(there, "line-height")
        self.meanwhile(b, ("Free entry", "Free entry for all"))
        b.wait("(document.querySelector('#edState') || {}).textContent.startsWith('1 change shown')", "the change, shown again")
        self.assertEqual((b.js(self.LI % 1), b.js("document.activeElement.title")), ("font-size: 48px;", there))
        self.assertEqual(b.js("document.activeElement.value"), "67.2", "and the field shows what the page has now")

    def test_reload_right_after_apply(self):   # "The studio could not write this change itself: Cannot read properties of null", and it had not
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        for what in (r"/api/file\?", r"/api/file$"):   # while it reads the file, and while it writes it
            self.slowly(b, 1500, what)
            b.js("document.querySelector('#edApply').click()")
            time.sleep(0.3)
            self.reload(b)
            self.until(lambda: "font-style: italic" in self.there(), "the change in the file")
            self.slowly(b, 0)
            b.wait("(document.querySelector('#edState') || {}).textContent === 'No changes'", "the tab without it")
            time.sleep(1)
            self.assertEqual((b.dialog(), b.state()), ("", "No changes"), what)
            (self.folder / "Fair poster.html").write_text(SHEET, encoding="utf-8")
            b.wait("!%s" % (self.LI % 1), "the page as it was")
            time.sleep(1)
            b.button("Italic", "#pane-edit")

    def test_two_clicks_on_apply_are_one(self):   # the second found the file changed, by the first
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        self.slowly(b, 400, "/api/file")
        b.js("(a => { a.click(); a.click(); })(document.querySelector('#edApply'))")
        self.until(lambda: "font-style: italic" in self.there(), "the change in the file")
        time.sleep(2)
        self.assertEqual((b.dialog(), self.there().count("style=")), ("", 1))

    def test_what_is_changed_while_apply_is_at_work(self):   # it was gone, without a word
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        self.slowly(b, 1500, "/api/file$")
        b.js("document.querySelector('#edApply').click()")
        time.sleep(0.4)
        self.field(b, "font-size", "48")
        self.until(lambda: "font-style: italic" in self.there(), "the first change in the file")
        b.wait("(document.querySelector('#edState') || {}).textContent.startsWith('1 change shown') && /font-size: 48px/.test(%s)" % (self.LI % 1), "the second one, still shown")
        self.slowly(b, 0)
        b.click("#edApply")
        self.until(lambda: '<li style="font-style: italic; font-size: 48px;">Cakes and jam</li>' in self.there(), "both in the file")

    def test_quit_with_a_change_that_is_not_back_yet(self):   # "Your work is saved", it said, and the change was gone
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        self.hold(b)
        self.reload(b)
        b.js("document.querySelector('#quitBtn').click()")
        self.assertIn("not saved yet", b.js("document.querySelector('#modalBody').textContent"))
        b.button("Quit", "#modal")
        b.wait("/still being read/.test(document.querySelector('#toasts').textContent)", "a word about it", 20)
        self.assertEqual(call("GET", "/api/ping")["app"], "design-studio", "it still runs")
        self.let_go(b)
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, shown again", 20)

    def test_the_next_part_waits_for_the_change_before(self):   # a click while the page was being read again, and the first change came back onto what was selected then
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        b.js("document.querySelector('#frame').contentDocument.__old = true; document.querySelector('#reloadBtn').click()")
        b.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && !d.__old && d.getElementById('__studio_layer') && d.querySelector('.foot'); })()", "the page")
        b.click(".foot", inside=True)
        b.wait("!document.querySelector('#modal').hidden", "the question about the first")
        b.button("Discard", "#modal")
        time.sleep(0.5)
        b.button("Italic", "#pane-edit")
        self.assertEqual(b.js("[...document.querySelector('#frame').contentDocument.querySelectorAll('li, p')].filter(e => /italic/.test(e.style.cssText)).map(e => e.textContent).join()"), "Free entry")

    def test_an_address_that_is_being_typed(self):   # it was thrown away when the page was read again, with an error of the script
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("Free entry", '<a href="old.html">Book a stall</a>')})
        b.editor("Fair poster.html", project)
        self.change(b, ".foot a", press=None)
        b.js("(() => { const i = [...document.querySelectorAll('#pane-edit input')].find(x => x.value === 'old.html'); i.focus(); i.select(); })()")
        b.words("new.html")
        self.meanwhile(b, ("Cakes and jam", "Cakes and tea"))
        b.wait("document.activeElement.closest('#pane-edit') && document.activeElement.value === 'new.html'", "the field, with the keyboard still in it")
        b.words("#map")
        b.click("#edApply")
        self.until(lambda: 'href="new.html#map"' in self.there(), "it in the file")

    def test_another_picture(self):   # its new address could never be applied: the file was searched for a picture that has it already
        box = '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"><rect width="120" height="80" fill="%s"/></svg>'
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<ul>", '<img src="red.svg" alt="A box" width="120" height="80">\n<ul>'), "red.svg": box % "red", "blue.svg": box % "blue"})
        b.editor("Fair poster.html", project)
        self.change(b, "img", press=None)
        b.js("(() => { const s = [...document.querySelectorAll('#pane-edit select')].find(x => [...x.options].some(o => o.value === 'blue.svg')); s.value = 'blue.svg'; s.dispatchEvent(new Event('change')); })()")
        self.assertEqual(b.state(), "1 change shown, not applied")
        b.click("#edApply")
        self.until(lambda: 'src="blue.svg"' in self.there(), "it in the file")
        self.assertEqual((b.dialog(), re.findall("<img [^>]*>", self.there())), ("", ['<img alt="A box" width="120" height="80" src="blue.svg">']))

    BOX = '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"><rect width="120" height="80" fill="%s"/></svg>'

    def with_pictures(self):
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<ul>", '<img src="red.svg" alt="A box" width="120" height="80">\n<ul>'), **{c + ".svg": self.BOX % c for c in ("red", "blue", "green")}})
        b.editor("Fair poster.html", project)
        self.change(b, "img", press=None)
        return b

    def picture(self, b, name):
        b.js("(n => { const s = [...document.querySelectorAll('#pane-edit select')].find(x => [...x.options].some(o => o.value === n)); s.value = n; s.dispatchEvent(new Event('change')); })(%s)" % json.dumps(name))

    def test_another_picture_and_then_something_else(self):   # the picture was written, and then it was "not found once in the source"
        b = self.with_pictures()
        self.picture(b, "blue.svg")
        b.js("[...document.querySelectorAll('#pane-edit button')].find(x => x.textContent.trim() === 'Duplicate element').click()")
        self.assertEqual(b.dialog(), "Save your edits?")
        b.button("Apply", "#modal")
        self.until(lambda: self.there().count('src="blue.svg"') == 2, "the picture twice in the file")
        self.assertEqual(b.dialog(), "")

    def test_another_picture_while_the_last_one_is_written(self):   # "The studio could not write this change itself"
        b = self.with_pictures()
        self.hold(b, "/api/file$")
        self.picture(b, "blue.svg")
        b.js("document.querySelector('#edApply').click()")
        self.held(b)
        self.picture(b, "green.svg")
        b.js("document.querySelector('#edApply').click()")
        self.let_go(b)
        self.until(lambda: 'src="green.svg"' in self.there(), "the last one in the file")
        time.sleep(1.5)
        self.assertEqual((b.dialog(), b.state()), ("", "No changes"))

    def test_another_picture_that_a_script_has_moved(self):   # the one that stands in its place in the file has the new address already, and is another picture
        two = '<section><img src="red.svg" alt="One" width="120" height="80"><img src="blue.svg" alt="Two" width="120" height="80"></section>\n<script>document.querySelector("section").append(document.querySelector("img"))</script>\n<ul>'
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<ul>", two), **{c + ".svg": self.BOX % c for c in ("red", "blue")}})
        b.editor("Fair poster.html", project)
        self.change(b, "img[alt=Two]", press=None)
        self.picture(b, "red.svg")
        b.js("document.querySelector('#edApply').click()")
        b.wait("!document.querySelector('#modal').hidden || /applied/.test(document.querySelector('#toasts').textContent)", "an answer", 15)
        self.assertEqual((b.dialog(), b.state()), ("Apply via Claude", "1 change shown, not applied"))

    def test_apply_writes_what_was_shown_when_it_was_pressed(self):   # what was changed after it, and never applied, was written along with it, also after Discard
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        apply, li = "document.querySelector('#edApply').click()", r'<li style="([^"]*)">Cakes and jam</li>'
        self.change(b, "li:nth-child(1)")
        self.hold(b, "/api/file$")
        b.js(apply)
        self.held(b)
        b.button("AA", "#pane-edit")
        b.js(apply)
        b.button("Underline", "#pane-edit")
        self.let_go(b)
        self.until(lambda: "uppercase" in self.there(), "the second in the file")
        time.sleep(2.5)
        self.assertEqual((re.findall(li, self.there()), b.state()), (["font-style: italic; text-transform: uppercase;"], "1 change shown, not applied"))
        b.click("#edDiscard")
        self.hold(b)   # while the first one still reads the file, and with another one that waits: neither is written after Discard
        b.button("Underline", "#pane-edit")
        b.js(apply)
        self.held(b)
        b.button("Strike", "#pane-edit")
        b.js(apply)
        b.js("document.querySelector('#edDiscard').click()")
        b.button("Strike", "#pane-edit")
        self.let_go(b)
        time.sleep(2.5)
        self.assertEqual((re.findall(li, self.there()), b.state()), (["font-style: italic; text-transform: uppercase;"], "1 change shown, not applied"))

    def test_apply_writes_what_it_was_pressed_for(self):   # while it read the file, another part's change took the place of the first, and was written
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)

        def to(css):   # to another part, without the change
            b.click(css, inside=True)
            self.assertEqual(b.dialog(), "Save your edits?")
            b.button("Discard", "#modal")
            b.wait("%s && document.querySelector('#modal').hidden" % self.framed(css), "that part, selected")
            b.button("Italic", "#pane-edit")
        self.change(b, "li:nth-child(1)")
        self.hold(b)
        b.js("document.querySelector('#edApply').click()")
        self.held(b)
        to(".foot")
        self.let_go(b)
        time.sleep(3)
        self.assertEqual((self.there(), b.state(), b.dialog()), (SHEET, "1 change shown, not applied", ""))
        self.hold(b, "/api/file$")   # and while the first is being written, the second one's turn comes after it
        b.js("document.querySelector('#edApply').click()")
        self.held(b)
        to("li:nth-child(1)")
        b.js("document.querySelector('#edApply').click()")
        self.let_go(b)
        self.until(lambda: self.there().count("font-style: italic") == 2, "both in the file")
        self.assertEqual(b.dialog(), "")

    def test_apply_waits_its_turn(self):   # what was changed after the first Apply, and applied while that one was at work, stayed as it was, without a word
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        apply, li = "document.querySelector('#edApply').click()", r'<li style="([^"]*)">Cakes and jam</li>'
        self.change(b, "li:nth-child(1)")
        self.hold(b, "/api/file$")
        b.js(apply)
        self.held(b)
        b.button("AA", "#pane-edit")
        b.js(apply)
        self.let_go(b)
        self.until(lambda: re.findall(li, self.there()) == ["font-style: italic; text-transform: uppercase;"], "both changes of the part in the file")
        b.wait("(document.querySelector('#edState') || {}).textContent === 'No changes'", "the tab without them")
        time.sleep(1.5)   # (the page is read again after each of the two)
        self.assertEqual(b.state(), "No changes", "and the part is still selected")
        was = self.there()   # three parts: the third one's change is not written in the second one's turn
        self.hold(b, "/api/file$")
        for css in (".foot", "li:nth-child(2)", "li:nth-child(3)"):
            b.click(css, inside=True)
            if css != ".foot":
                self.assertEqual(b.dialog(), "Save your edits?", css)
                b.button("Discard", "#modal")
            b.wait("%s && document.querySelector('#modal').hidden" % self.framed(css), "that part, selected")
            b.button("Italic", "#pane-edit")
            if css != "li:nth-child(3)":
                b.js(apply)
                self.held(b)
        self.let_go(b)
        self.until(lambda: self.there() != was, "the first in the file")
        time.sleep(3)
        self.assertEqual((self.there().replace(' style="font-style: italic;">Free', '>Free'), b.state()), (was, "1 change shown, not applied"))

    def test_a_page_that_is_read_twice_in_a_row(self):   # as after two changes: the selection went with the first of the two, and the Edit tab was empty
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(2)", press=None)
        b.js("""(() => { const f = document.querySelector('#frame'), again = () => document.querySelector('#reloadBtn').click(); window.__read = 0;
          f.addEventListener('load', () => { window.__read++; }); f.addEventListener('load', again, { capture: true, once: true }); again(); })()""")
        b.wait("window.__read === 2", "the page, read twice")
        b.wait("(document.querySelector('#edState') || {}).textContent === 'No changes'", "the Edit tab with the part", 10)
        self.assertTrue(b.js(self.framed("li:nth-child(2)")))

    def test_reload_before_the_file_was_read(self):   # "The page was changed there meanwhile", it said, and nobody had
        b, project = self.b, self.project(**{"Other.html": SHEET})
        b.editor("Other.html", project)
        self.slowly(b, 5000)
        b.open("Fair poster")
        self.change(b, "li:nth-child(1)")
        self.reload(b)
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, shown again", 20)
        self.assertEqual(b.toasts(), "")

    def test_code_that_is_typed_while_a_save_runs(self):   # "Saved", it said, and the code was as it had been sent
        b, project = self.b, self.project(**{"Other.html": SHEET.replace("Free entry", "Another page")})
        b.editor("Fair poster.html", project)
        b.tab("code")
        code, save = "document.querySelector('#codeArea').value", "document.querySelector('#codeSave').click()"
        b.wait("/Free entry/.test(%s)" % code, "the code")
        b.js("(a => { a.focus(); a.setSelectionRange(0, 0); })(document.querySelector('#codeArea'))")
        b.words("<!-- one -->")
        self.hold(b, "/api/file$")
        b.js(save)
        b.words("<!-- two -->")
        self.let_go(b)
        self.until(lambda: self.there().startswith("<!-- one --><!doctype"), "the first in the file")
        b.wait("document.querySelector('#toasts').textContent.includes('Saved')", "the word about it")
        time.sleep(0.5)
        self.assertEqual(b.js("[%s.slice(0, 25), document.querySelector('#codeState').textContent]" % code), ["<!-- one --><!-- two --><", "Unsaved changes"])
        self.hold(b, "/api/file$")
        b.js(save)   # and another page is opened before it is done
        b.js("[...document.querySelectorAll('#pageList .pl-item')].find(x => x.querySelector('.pl-name').textContent.trim() === 'Other').click()")
        self.assertEqual(b.dialog(), "Unsaved code")
        b.button("Leave", "#modal")
        b.wait("/Another page/.test(%s)" % code, "the other page's code")
        self.let_go(b)
        self.until(lambda: self.there().startswith("<!-- one --><!-- two --><!doctype"), "both in the file")
        time.sleep(1.5)
        self.assertIn("Another page", b.js(code), "that page keeps its own")

    def test_code_while_the_file_changes(self):   # the next save took back what was in the file by then, without a word
        b, project = self.b, self.project(**{"Other.html": SHEET.replace("Free entry", "Another page")})
        b.editor("Fair poster.html", project)
        b.tab("code")
        code, save = "document.querySelector('#codeArea').value", "document.querySelector('#codeSave').click()"

        def types(words):
            b.js("(a => { a.focus(); a.setSelectionRange(0, 0); })(document.querySelector('#codeArea'))")
            b.words(words)

        def opens(page, entry):
            b.js("[...document.querySelectorAll('#pageList .pl-item')].find(x => x.querySelector('.pl-name').textContent.trim() === %s).click()" % json.dumps(page))
            if b.dialog():
                b.button("Leave", "#modal")
            b.wait("new RegExp(%s).test(%s)" % (json.dumps(entry), code), "that page's code")
        b.wait("/Free entry/.test(%s)" % code, "the code")
        types("<!-- one -->")
        self.hold(b, "/api/file$")   # away and back while it is being saved
        b.js(save)
        opens("Other", "Another page")
        opens("Fair poster", "Free entry")
        self.let_go(b)
        b.wait("%s.startsWith('<!-- one -->')" % code, "what was saved", 15)
        self.assertNotEqual(b.js("document.querySelector('#codeState').textContent"), "Unsaved changes")
        types("<!-- two -->")   # another program saves the file, and Revert shows what it has in it now
        time.sleep(0.2)
        (self.folder / "Fair poster.html").write_text("<!-- three -->" + SHEET, encoding="utf-8")
        b.wait("/Revert to see the new version/.test(document.querySelector('#toasts').textContent)", "the word about it", 15)
        self.assertTrue(b.js("%s.startsWith('<!-- two -->')" % code), "what was typed is still there")
        b.js("document.querySelector('#codeRevert').click()")
        self.assertTrue(b.js("%s.startsWith('<!-- three -->')" % code))
        types("<!-- four -->")
        b.js(save)
        self.until(lambda: self.there().startswith("<!-- four --><!-- three --><!doctype"), "both in the file")

    def test_revert_while_the_code_is_saved(self):   # the text from before came back as "Unsaved changes", and the next save took back what was saved
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        b.tab("code")
        code = "document.querySelector('#codeArea').value"
        b.wait("/Free entry/.test(%s)" % code, "the code")
        b.js("(a => { a.focus(); a.setSelectionRange(0, 0); })(document.querySelector('#codeArea'))")
        b.words("<!-- one -->")
        self.hold(b, "/api/file$")
        b.js("document.querySelector('#codeSave').click()")
        self.held(b)
        b.js("document.querySelector('#codeRevert').click()")
        self.let_go(b)
        b.wait("%s.startsWith('<!-- one -->')" % code, "what was saved", 15)
        self.assertNotEqual(b.js("document.querySelector('#codeState').textContent"), "Unsaved changes")
        self.assertTrue(self.there().startswith("<!-- one --><!doctype"))

    def test_a_number_that_is_being_typed(self):   # the letters after it were shortcuts, and the size stayed at its first digit
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)", press=None)
        b.js("(() => { const i = document.querySelector('#pane-edit input[title=font-size]'); i.scrollIntoView({ block: 'center' }); i.focus(); i.select(); })()")
        b.words("4")
        self.meanwhile(b, ("Free entry", "Free entry for all"))
        b.words("8")
        b.wait("[...document.querySelector('#frame').contentDocument.querySelectorAll('li')].map(e => e.style.fontSize).join() === '48px,,'", "the whole number")
        b.click("#edApply")
        self.until(lambda: '<li style="font-size: 48px;">Cakes and jam</li>' in self.there(), "it in the file")

    def test_what_a_script_made_is_not_taken_for_the_file(self):
        """The file has one paragraph, and a script puts another before it. Apply on that one wrote into the paragraph of the file, and said it was done;
        a change on the one of the file moved to the other when the page was read again."""
        made = "<div id='box'></div>\n<script>document.getElementById('box').innerHTML = '<h2>Gates open at ten</h2>';</script>\n<h2>Bring a friend</h2>"
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<ul>", made + "\n<ul>")})
        b.editor("Fair poster.html", project)
        looks = "[...document.querySelector('#frame').contentDocument.querySelectorAll('h2')].filter(e => /italic/.test(e.style.cssText)).map(e => e.textContent).join()"
        self.change(b, "#box + script + h2")
        self.meanwhile(b, ("<h1>Village fair</h1>", "<h1>Our village fair</h1>"))
        b.wait("%s === 'Bring a friend'" % looks, "the change on its own part")
        b.button("Discard", "#pane-edit")
        there = self.there()
        self.change(b, "#box h2")
        b.click("#edApply")
        b.wait("!document.querySelector('#modal').hidden", "a word about it")
        self.assertEqual(b.dialog(), "Apply via Claude")
        b.key("Escape")
        self.assertEqual(self.there(), there)
        b.button("Discard", "#pane-edit")

    # another page is in the frame than the one that got the mark
    MARK = "document.querySelector('#frame').contentWindow.__before = true"
    ANEW = "(() => { const w = document.querySelector('#frame').contentWindow; return !w.__before && w.document.readyState === 'complete' && w.document.getElementById('__studio_layer'); })()"

    def test_a_click_right_after_apply(self):   # when the page had been read again, the part before was selected again; and after Esc, too
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        head = "(document.querySelector('#pane-edit .ed-head b') || {}).textContent || ''"
        for n, (then, is_so) in enumerate((("d.querySelector('.foot').click()", "/^<p.foot>/.test(%s)" % head), ("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))", "!document.querySelector('#pane-edit .ed-head')"))):
            with self.subTest(then):
                self.change(b, "li:nth-child(%d)" % (n + 1))
                b.js(self.MARK)
                b.js("""(async () => { const d = document.querySelector('#frame').contentDocument, said = document.querySelector('#toasts'); said.textContent = ''; document.querySelector('#edApply').click();
                  while (!/Edits applied/.test(said.textContent)) await new Promise(r => setTimeout(r, 4));
                  %s; })()""" % then)
                b.wait(is_so, "that it is done at once")
                b.wait(self.ANEW, "the page, read again")
                time.sleep(0.6)
                self.assertTrue(b.js(is_so), "still so when the page has been read again")

    def test_a_part_that_is_drawn_anew_every_second(self):   # nothing could be selected any more, and a number that was typed stayed at its first digit
        text = "<div id='box'><h3>Fair day</h3><h4>Saturday on the green</h4></div>"
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<ul>", text + "\n<script>setInterval(() => { document.getElementById('box').innerHTML = '<h3>Fair day</h3><h4>Saturday on the green</h4>'; }, 700);</script>\n<ul>")})
        b.editor("Fair poster.html", project)
        self.change(b, "#box h4", tab=None)
        time.sleep(1.6)   # it is another one by now, and still selected
        self.assertTrue(b.js("!document.querySelector('#frame').contentDocument.querySelector('#__studio_layer .sel').hidden && " + self.framed("#box h4")))
        b.tab("edit")
        b.wait("/^<h4>/.test((document.querySelector('#pane-edit .ed-head b') || {}).textContent || '')", "it in the Edit tab")
        time.sleep(1.6)
        b.button("Italic", "#pane-edit")
        now = "(() => { const e = document.querySelector('#frame').contentDocument.querySelector('#box h4'); return e.style.fontStyle + e.style.fontSize; })()"
        time.sleep(1.6)
        b.wait("%s === 'italic'" % now, "the change on the new one")
        b.js("(() => { const i = document.querySelector('#pane-edit input[title=font-size]'); i.scrollIntoView({ block: 'center' }); i.focus(); i.select(); })()")
        b.words("4")
        time.sleep(1.6)
        b.words("8")
        b.wait("%s === 'italic48px'" % now, "the whole number")
        b.click(".foot", inside=True)
        self.assertEqual(b.dialog(), "Save your edits?")
        b.js(self.MARK)
        b.key("Enter")
        self.until(lambda: re.search(r"<h4 style=.font-style: italic; font-size: 48px;.>Saturday", self.there()), "both in the file")
        b.wait(self.ANEW, "the page, read again")
        b.click(".foot", inside=True)
        b.wait("/^<p.foot>/.test((document.querySelector('#pane-edit .ed-head b') || {}).textContent || '')", "the next part, selected")

    def test_the_page_changes_while_the_question_is_open(self):
        """Apply did nothing then, and said nothing: the change waited for the page that was being read again."""
        b, project = self.b, self.project(**{"Programme.html": SHEET})
        b.editor("Fair poster.html", project)
        other = "[...document.querySelectorAll('#pageList .pl-item')].find(x => x.querySelector('.pl-name').textContent.trim() === 'Programme').click()"
        self.change(b, "li:nth-child(1)")
        b.js(other)
        b.wait("!document.querySelector('#modal').hidden", "the question")
        (self.folder / "Fair poster.html").write_text(self.there().replace("Free entry", "Free entry for all").replace("<ul>", "<ul>\n<li>Raffle</li>"), encoding="utf-8")
        b.wait("/for all/.test(document.querySelector('#frame').contentDocument.body.textContent)", "the page, read again")
        b.key("Enter")
        self.until(lambda: "font-style: italic" in self.there(), "the change in the file")
        self.assertRegex(self.there(), r'<li style="font-style: italic;">Cakes')
        self.until(lambda: b.at() == ["Programme.html"] * 2, "the other page")
        # the part that was clicked then is selected, in the page as it is now
        b.open("Fair poster")
        self.change(b, "li:nth-child(4)", press="Italic")   # Live music
        b.click(".foot", inside=True)
        b.wait("!document.querySelector('#modal').hidden", "the question")
        (self.folder / "Fair poster.html").write_text(self.there().replace("<h1>Village fair</h1>", "<h1>Our village fair</h1>"), encoding="utf-8")
        b.wait("/Our village/.test(document.querySelector('#frame').contentDocument.body.textContent)", "the page, read again")
        time.sleep(1)
        b.button("Discard", "#modal")
        time.sleep(0.5)
        self.assertEqual(b.state(), "No changes")
        b.button("Italic", "#pane-edit")
        self.assertEqual(b.js("[...document.querySelector('#frame').contentDocument.querySelectorAll('li, p')].filter(e => /italic/.test(e.style.cssText)).map(e => e.textContent).join()"), "Cakes and jam,Free entry for all")
        b.button("Discard", "#pane-edit")
        b.js("location.hash = location.hash.replace(/[^/]*$/, 'Programme.html')")
        self.until(lambda: b.at() == ["Programme.html"] * 2, "the other page")
        # and when the part is gone: it is said, and written to no other
        b.open("Fair poster")
        self.change(b, "li:nth-child(3)")   # Tug of war
        b.js(other)
        b.wait("!document.querySelector('#modal').hidden", "the question")
        (self.folder / "Fair poster.html").write_text(self.there().replace("<li>Tug of war</li>\n", ""), encoding="utf-8")
        b.wait(self.GONE, "what was dropped")
        b.key("Enter")
        self.until(lambda: b.at() == ["Programme.html"] * 2, "the other page")
        self.assertEqual(self.there().count("font-style"), 1)

    def test_forward_under_the_question(self):   # the browser read the page again by itself: the change was not shown any more, and Apply wrote it later
        b, project = self.b, self.project(**{"Programme.html": SHEET})
        b.go("#/p/" + quote(project), "document.querySelector('#pageList .pl-item')")
        b.open("Fair poster")
        b.open("Programme")
        self.change(b, "li:nth-child(1)")
        b.js("history.back()")
        b.wait("!document.querySelector('#modal').hidden", "the question")
        time.sleep(1)
        b.js("history.forward()")
        time.sleep(1.5)
        b.key("Escape")
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, still shown")
        self.assertEqual(b.at(), ["Programme.html"] * 2)

    def test_one_click_is_enough(self):   # Apply was drawn anew under the mouse when the address was left, and Insert after kept its last choice
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("Free entry", '<a href="old.html">Book <span>a stall</span></a>')})
        b.editor("Fair poster.html", project)
        for part, address in ((".foot a", "one.html"), (".foot span", "two.html")):
            self.change(b, part)
            b.button("Discard", "#pane-edit")
            b.js("(() => { const i = [...document.querySelectorAll('#pane-edit input')].find(x => /\\.html$/.test(x.value)); i.id = 'address'; i.scrollIntoView({ block: 'center' }); i.focus(); i.select(); })()")
            b.words(address)
            b.click("#edApply")
            self.until(lambda: 'href="%s"' % address in self.there(), "the address, after one click", 6)
            time.sleep(1)
        self.change(b, "li:nth-child(1)")
        pick = "[...document.querySelectorAll('#pane-edit select')].find(x => /Insert after/.test(x.textContent))"
        b.js("(() => { const s = %s; s.value = 'text'; s.dispatchEvent(new Event('change')); })()" % pick)
        self.assertEqual(b.dialog(), "Save your edits?")
        b.key("Escape")
        self.assertEqual((b.js(pick + ".value"), "New text" in self.there()), ("", False))

    def test_back_with_a_change(self):
        """The browser's Back moves the page in the frame too, before anybody has answered: Apply wrote nothing, Esc dropped the change, and the
        address and the page on the screen did not agree any more."""
        b, project = self.b, self.project(**{"Programme.html": SHEET})
        b.go("#/p/" + quote(project), "document.querySelector('#pageList .pl-item')")
        b.open("Fair poster")
        b.open("Programme")
        self.change(b, "li:nth-child(1)")
        b.js("history.back()")
        b.wait("!document.querySelector('#modal').hidden", "the question")
        time.sleep(1)
        b.key("Escape")   # stay
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, still shown")
        self.assertEqual(b.at(), ["Programme.html"] * 2)
        b.js("history.back()")   # the page before is still one step back
        b.wait("!document.querySelector('#modal').hidden", "the question again")
        time.sleep(1)
        b.key("Enter")   # Apply
        self.until(lambda: "font-style: italic" in self.there("Programme.html"), "the change in the file")
        self.until(lambda: b.at() == ["Fair poster.html"] * 2, "the page that Back went to")
        self.assertEqual(self.there(), SHEET)

    def test_a_link_in_the_page_with_a_change(self):
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("Free entry", '<a href="Programme.html">Programme</a>'), "Programme.html": SHEET})
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        b.tool("interact")
        b.click(".foot a", inside=True)
        b.wait("!document.querySelector('#modal').hidden", "the question")
        time.sleep(0.5)
        b.key("Escape")
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, still shown")
        self.assertEqual(b.at(), ["Fair poster.html"] * 2)

    def test_a_page_that_is_ready_late_is_no_link(self):   # it was taken for one that somebody had clicked in it, and the studio went back to it
        second = SHEET.replace("Village fair", "Second page")
        b, project = self.b, self.project(**{"Second.html": second})
        b.editor("Fair poster.html", project)
        self.slowly(b, 2000, r"/api/file\?.*Second")
        b.js("document.querySelector('#frame').addEventListener('load', () => { window.__late = (window.__late || 0) + 1; }); document.querySelector('#reloadBtn').click()")
        b.js("[...document.querySelectorAll('#pageList .pl-item')].find(x => x.querySelector('.pl-name').textContent.trim() === 'Second').click()")
        b.wait("window.__late", "the first page, which is ready now")
        self.assertEqual(b.at()[0], "Second.html")
        b.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && d.querySelector('h1') && d.querySelector('h1').textContent === 'Second page'; })()", "the second page", 15)
        time.sleep(0.5)
        self.assertEqual(b.at(), ["Second.html", "Second.html"])
        self.assertIn("Second.html", b.js("document.querySelector('#crumbs').textContent"))

    def test_back_after_a_link_in_the_page(self):   # Back moves the page in the frame by itself then
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("Free entry", '<a href="Programme.html">Programme</a>'), "Programme.html": SHEET})
        b.go("#/p/" + quote(project), "document.querySelector('#pageList .pl-item')")
        b.open("Fair poster")
        b.tool("interact")
        b.click(".foot a", inside=True)
        self.until(lambda: b.at() == ["Programme.html"] * 2, "the page that the link leads to")
        time.sleep(1.5)
        self.change(b, "li:nth-child(1)")
        b.js("history.back()")
        b.wait("!document.querySelector('#modal').hidden", "the question")
        time.sleep(1)
        b.key("Escape")
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied' && %s === 'italic'" % self.ITALIC, "the change, still shown")
        self.assertEqual(b.at(), ["Programme.html"] * 2)
        b.js("document.querySelector('#edApply').click()")
        self.until(lambda: "font-style: italic" in self.there("Programme.html"), "the change in the file")
        self.assertNotIn("italic", self.there())

    def test_a_preview_of_a_version_asks_first(self):
        b, project = self.b, self.project()
        call("POST", "/api/file", {"project": project, "path": "Fair poster.html", "content": SHEET.replace("Free entry", "Free entry for all"), "label": "Longer"})
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        there = self.there()
        for answer in ("Escape", "Discard"):
            b.tab("history")
            b.wait("[...document.querySelectorAll('#pane-history button')].some(x => x.textContent === 'Preview')", "the versions")
            b.button("Preview", "#pane-history")
            self.assertEqual(b.dialog(), "Save your edits?")
            if answer == "Escape":
                b.key("Escape")
                time.sleep(0.5)
                b.tab("edit")
                self.assertEqual((b.state(), b.js(self.ITALIC)), ("1 change shown, not applied", "italic"))
        b.button("Discard", "#modal")
        b.wait("document.querySelector('#versionBar') && !document.querySelector('#versionBar').hidden", "the preview")
        time.sleep(1)
        b.button("Back to current version")
        b.wait("document.querySelector('#versionBar').hidden && /for all/.test(document.querySelector('#frame').contentDocument.body.textContent)", "the page")
        time.sleep(1)
        self.assertEqual((b.js(self.ITALIC), self.there()), ("normal", there))

    def test_the_question_comes_before_the_page_is_renamed(self):   # afterwards there was no file to save it in
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        b.js("document.querySelector('#leftTabs [data-tab=files]').click()")
        b.js("[...document.querySelectorAll('#fileTree .node')].find(n => n.dataset.path === 'Fair poster.html').querySelector('.more').click()")
        b.button("Rename…", ".menu.floating")
        b.wait("!document.querySelector('#modal').hidden", "the box")
        b.js("document.querySelector('#modal input').value = 'Poster'")
        b.key("Enter")
        b.wait("document.querySelector('#modalTitle').textContent === 'Save your edits?'", "the question")
        self.assertEqual(b.dialog(), "Save your edits?")
        self.assertTrue((self.folder / "Fair poster.html").is_file())
        b.key("Enter")
        self.until(lambda: (self.folder / "Poster.html").is_file(), "the page under its new name")
        self.assertIn("font-style: italic", self.there("Poster.html"))
        # and Quit asks too
        b.wait("/Poster.html/.test(document.querySelector('#crumbs').textContent)", "the renamed page")
        b.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && decodeURIComponent(d.location.pathname).endsWith('/Poster.html') && d.getElementById('__studio_layer'); })()", "it in the frame")
        time.sleep(0.8)
        self.change(b, "li:nth-child(3)")
        b.js("document.querySelector('#quitBtn').click()")
        self.assertIn("not saved yet", b.js("document.querySelector('#modalBody').textContent"))
        b.button("Quit", "#modal")
        self.assertEqual(b.dialog(), "Save your edits?")
        b.key("Escape")
        self.assertEqual(call("GET", "/api/ping")["app"], "design-studio", "it still runs")

    def test_an_address_and_a_look_are_both_written(self):   # of a link, and of the words in it
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("Free entry", '<a href="old.html"><span>Book a stall</span></a>')})
        b.editor("Fair poster.html", project)
        self.change(b, ".foot span")
        b.js("(() => { const i = [...document.querySelectorAll('#pane-edit input')].find(x => x.value === 'old.html'); i.value = 'new.html'; i.dispatchEvent(new Event('change')); })()")
        self.assertEqual(b.dialog(), "Save your edits?")
        b.key("Enter")
        self.until(lambda: "font-style: italic" in self.there(), "the look of the words")
        b.wait("(document.querySelector('#edState') || {}).textContent === '1 change shown, not applied'", "the address, shown")
        time.sleep(0.6)
        b.js("document.querySelector('#edApply').click()")
        self.until(lambda: 'href="new.html"' in self.there(), "the address")

    def test_words_being_typed_go_where_they_were_typed(self):   # with Back to the project's page they went nowhere
        b, project = self.b, self.project()
        b.go("#/p/" + quote(project), "document.querySelector('#pageList .pl-item')")
        b.open("Fair poster")
        b.tool("text")
        b.click(".when", inside=True)
        b.press("a", ctrl=True)
        b.words("Sunday")
        b.js("history.back()")
        self.until(lambda: ">Sunday<" in self.there(), "the words in the file")
        self.until(lambda: b.at() == ["", ""], "the project's page")

    def test_leaving_the_page_asks_too(self):   # to another page, and to the project's own page: the change was dropped without a word
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        was = b.js("location.hash")
        b.js("location.hash = '#/p/%s'" % quote(project))
        b.wait("!document.querySelector('#modal').hidden", "the question")
        b.key("Escape")
        self.assertEqual((b.js("location.hash"), b.js("document.querySelector('#frameWrap').hidden")), (was, False), "it stays on the page")
        self.assertIn("1 change", b.js("document.querySelector('#edState').textContent"))
        b.js("location.hash = '#/p/%s/%s'" % (quote(project), quote("New page.dc.html")))
        b.wait("!document.querySelector('#modal').hidden", "the question")
        b.button("Discard", "#modal")
        b.wait("/New page/.test(document.querySelector('#crumbs .file').textContent)", "the other page")
        self.assertEqual(self.there(), SHEET)

    def test_the_edit_tab_goes_on_after_apply(self):   # on a page without Claude Design's runtime it went dead: the next change did nothing
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        self.change(b, "li:nth-child(1)")
        b.js("document.querySelector('#edApply').click()")
        b.wait("document.querySelector('#edState') && document.querySelector('#edState').textContent === 'No changes' && document.querySelector('#frame').contentDocument.querySelector('li[style]')", "the page as it was saved")
        time.sleep(1)
        b.js("(() => { const i = document.querySelector('#pane-edit input[title=font-size]'); i.value = 44; i.dispatchEvent(new Event('input')); document.querySelector('#edApply').click(); })()")
        self.until(lambda: "font-size: 44px" in self.there(), "the second change in the file")
        self.assertIn('<li style="font-style: italic; font-size: 44px;">Cakes', self.there())

    def test_ctrl_z_takes_back_a_line_of_the_drawing(self):   # it took back a version of the page, and the drawing was gone with it
        b, project = self.b, self.project()
        call("POST", "/api/file", {"project": project, "path": "Fair poster.html", "content": SHEET.replace("Free entry", "Free entry for all"), "label": "Longer"})
        b.editor("Fair poster.html", project)
        b.tool("markup")
        b.wait("document.querySelector('#markupCanvas')", "the drawing over the page")
        x, y = b.middle("h1", inside=True)
        ink = "(() => { const c = document.querySelector('#markupCanvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n; })()"
        b.drag((x, y), (x + 40, y + 10), (x + 80, y))
        one = b.js(ink)
        b.drag((x, y + 60), (x + 40, y + 70), (x + 80, y + 60))
        self.assertGreater(b.js(ink), one)
        b.press("z", ctrl=True)
        self.assertEqual(b.js(ink), one, "the last line is gone, and only that")
        self.assertIn("Free entry for all", self.there())
        b.js("location.hash = '#/p/%s'" % quote(project))   # and the bar of the drawing goes with the page
        b.wait("document.querySelector('#frameWrap').hidden && !document.querySelector('#markupCanvas')", "the project's page without it")

    def test_a_message_that_is_not_sent_stays(self):   # a button that sends its own words, or puts some in the box, took what was typed there
        b, project = self.b, self.project()
        self.answered(project, "Fair poster.html", 'Done.\n\n```next\n["Add the raffle prizes"]\n```')
        call("POST", "/api/comments/change", {"project": project, "put": [{"id": "big", "file": "Fair poster.html", "text": "Bigger please", "resolved": False, "created": time.time(), "tag": "h1", "elText": ""}]})
        b.editor("Fair poster.html", project)
        b.wait("document.querySelector('#chatLog .next-chips .chip')", "the suggestion")
        b.js("document.querySelector('#askText').value = 'And a map of the field'")
        b.js("document.querySelector('#chatLog .next-chips .chip').click()")
        self.until(lambda: len(call("GET", "/api/requests?project=" + quote(project))["requests"]) == 2, "the message to go out")
        b.wait("document.querySelector('#askText').value === 'And a map of the field'", "the draft, back in the box")
        sent = max(call("GET", "/api/requests?project=" + quote(project))["requests"], key=lambda r: r["created"])
        self.assertEqual(sent["instruction"], "Add the raffle prizes", "only the button's own words went out")
        b.tab("comments")
        b.wait("document.getElementById('cm-big')", "the comment")
        b.button("Ask Claude", "#cm-big")
        self.assertEqual(b.js("document.querySelector('#askText').value"), "And a map of the field\n\nBigger please")

    def test_a_message_stays_with_its_project(self):   # the files were gone after a visit home, and the words after a visit to another project
        b, project, other = self.b, self.project(), self.project()
        b.editor("Fair poster.html", project)
        chip = "[...document.querySelectorAll('#chatCtx .chip')].some(x => /list\\.txt/.test(x.textContent))"
        b.js("(async () => { const f = document.querySelector('#pane-ask input[type=file]'), d = new DataTransfer(); d.items.add(new File(['Cakes'], 'list.txt')); f.files = d.files; f.dispatchEvent(new Event('change')); })()")
        b.wait(chip, "the file")
        b.js("document.querySelector('#askText').value = 'And a map'")
        for route in ("#/", "#/p/" + quote(other)):
            b.js("location.hash = %s" % json.dumps(route))
            time.sleep(1.5)
        self.assertEqual(b.js("document.querySelector('#askText').value"), "", "not in the other project")
        b.js("location.hash = '#/p/%s/%s'" % (quote(project), quote("Fair poster.html")))
        b.wait("document.querySelector('#askText').value === 'And a map' && " + chip, "both")
        # a page that is started from the home page sends its own words only
        b.js("location.hash = '#/'")
        b.wait("!document.querySelector('#home').hidden", "the home page")
        b.click("#homeWhere")
        b.js("[...document.querySelectorAll('.menu button')].find(x => x.textContent.trim().startsWith(%s)).click()" % json.dumps(project))
        b.js("document.querySelector('#homePrompt').value = 'A flyer for the raffle'; document.querySelector('#homePrompt').dispatchEvent(new Event('input', { bubbles: true }))")
        b.js("document.querySelector('#homeCreate').click()")
        self.until(lambda: any("raffle" in r["instruction"] for r in call("GET", "/api/requests?project=" + quote(project))["requests"]), "the message about the new page", 40)
        sent = next(r for r in call("GET", "/api/requests?project=" + quote(project))["requests"] if "raffle" in r["instruction"])
        self.assertNotIn("And a map", sent["instruction"])
        self.assertFalse(sent.get("attachments"), "nor the file")
        b.wait("document.querySelector('#askText').value === 'And a map' && " + chip, "both, still there")

    def test_a_rating_opens_as_it_was_saved_last(self):
        b, project = self.b, self.project()
        self.answered(project, "Fair poster.html", "Done.")
        b.editor("Fair poster.html", project)
        up = "document.querySelector('#chatLog .fb-row [aria-label=\"Good reply\"]').click()"
        b.wait("document.querySelector('#chatLog .fb-row [aria-label=\"Good reply\"]')", "the reply")
        for reason, note in (("Did what I asked", ""), ("Saved me time", "keep the date big")):
            b.js(up)
            b.wait("!document.querySelector('#modal').hidden", "the box")
            b.js("[...document.querySelectorAll('#modal .chip.on')].forEach(c => c.click())")
            b.button(reason, "#modal")
            b.js("document.querySelector('#modal input').value = %s" % json.dumps(note))
            b.button("Save", "#modal")
            b.wait("document.querySelector('#modal').hidden", "the box to close")
        b.js(up)
        self.assertEqual(b.js("[[...document.querySelectorAll('#modal .chip.on')].map(c => c.textContent), document.querySelector('#modal input').value]"), [["Saved me time"], "keep the date big"])
        b.key("Escape")

    def test_the_text_tool_shows_what_is_in_the_file(self):   # a line that it could not take away stayed empty on the screen
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        b.tool("text")
        b.click("li:nth-child(2)", inside=True)
        b.press("a", ctrl=True)
        b.press("Delete")
        b.key("Enter")
        b.wait("/Chat tab/.test(document.querySelector('#toasts').textContent)", "the reason")
        b.wait("document.querySelector('#frame').contentDocument.querySelectorAll('li')[1].textContent === 'Tug of war'", "the words that are in the file")
        self.assertEqual(self.there(), SHEET)


class SlidesAndAnimations(Editor):
    def slides(self):
        project = self.project()
        path = call("POST", "/api/designs/new", {"project": project, "name": "Slides", "kind": "slides"})["path"]
        self.b.editor(path, project)
        self.b.wait("/Slide 1 of/.test(document.querySelector('#kindBar').textContent)", "the bar of the slides")
        time.sleep(1)
        return path

    def test_notes_that_are_typed_are_not_lost(self):   # "All slides" and another page dropped them, and Next wrote them onto the wrong slide
        b, page = self.b, self.slides()
        typed, box = "Say hello first.", "document.querySelector('#kindBar textarea')"
        b.button("Edit notes", "#kindBar")
        b.js("%s.select()" % box)
        b.words(typed)
        b.button("All slides", "#kindBar")
        self.assertEqual(b.dialog(), "Save your notes?")
        b.key("Escape")
        self.assertEqual(b.js(box + ".value"), typed, "they are still in the box")
        b.click("#kindBar [title='Next slide']")
        self.assertEqual(b.dialog(), "Save your notes?")
        b.key("Enter")
        b.wait("/Slide 2 of/.test(document.querySelector('#kindBar').textContent)", "the next slide")
        notes = [x for x in self.there(page).split("<section")[1:]]
        self.assertIn('data-speaker-notes="%s"' % typed, notes[0].split(">")[0], "saved on the slide they were written for")
        self.assertNotIn(typed, "".join(notes[1:]))
        # without a change the box goes along with the slide
        b.button("Edit notes", "#kindBar")
        b.click("#kindBar [title='Previous slide']")
        b.wait(box + " && %s.value === %s" % (box, json.dumps(typed)), "the notes of the first slide in the box")
        # a slide that is changed in the page itself: the words stay, and say whose they are
        b.js("%s.select()" % box)
        b.words("Say hello twice.")
        b.js("document.querySelector('#frame').contentDocument.querySelector('deck-stage').next()")
        b.wait("/notes of slide 1/.test(document.querySelector('#kindBar').textContent)", "whose notes they are")
        b.button("Save notes", "#kindBar")
        b.wait("!" + box, "the box to close")
        self.assertIn('data-speaker-notes="Say hello twice."', self.there(page).split("<section")[1].split(">")[0])

    def test_notes_belong_to_a_slide_and_not_to_a_number(self):   # they replaced the notes of whatever slide had the number by then
        b, page = self.b, self.slides()
        b.button("Edit notes", "#kindBar")
        b.js("document.querySelector('#kindBar textarea').select()")
        b.words("Typed for the title.")
        text = self.there(page)
        at = text.index("<section")
        (self.folder / page).write_text(text[:at] + '<section data-label="Agenda" data-speaker-notes="Of the agenda"><h2>Agenda</h2></section>\n  ' + text[at:], encoding="utf-8")
        b.wait("/notes of slide 2/.test(document.querySelector('#kindBar').textContent)", "where they belong now")
        b.button("Save notes", "#kindBar")
        self.until(lambda: "Typed for the title." in self.there(page), "the notes in the file")
        parts = [x.split(">")[0] for x in self.there(page).split("<section")[1:]]
        self.assertIn("Of the agenda", parts[0])
        self.assertIn("Typed for the title.", parts[1])
        # moving a slide asks first
        b.wait("!document.querySelector('#kindBar textarea')", "the box to close")
        b.button("Edit notes", "#kindBar")
        b.js("document.querySelector('#kindBar textarea').select()")
        b.words("Something else.")
        b.js("document.querySelector('#frame').contentWindow.parent.postMessage({}, '*'); document.querySelector('#frame').contentWindow.eval(\"parent.postMessage({ type: '__deck_op', op: 'down', index: 0, total: 4 }, '*')\")")
        b.wait("document.querySelector('#modalTitle').textContent === 'Save your notes?' && !document.querySelector('#modal').hidden", "the question")
        self.assertEqual([x.split(">")[0] for x in self.there(page).split("<section")[1:]], parts, "nothing is moved yet")
        b.key("Escape")

    def test_notes_of_a_slide_that_is_gone_go_to_no_other(self):   # slides without a name, and with a picture only: the next one got them
        b, page = self.b, self.slides()
        text = self.there(page)
        head, tail = text.split("<section")[0], text.rsplit("</section>", 1)[1]
        for three in (["<section><h2>%s</h2></section>" % w for w in ("Welcome", "The budget", "Questions")], ['<section><img src="%s.png"></section>' % w for w in ("one", "two", "three")]):
            (self.folder / page).write_text(head + "".join(three) + tail, encoding="utf-8")
            b.wait("/Slide . of 3/.test(document.querySelector('#kindBar').textContent) && document.querySelector('#frame').contentDocument.body.innerHTML.includes(%s)" % json.dumps(three[1][9:-10]), "the three slides")   # (there were three before)
            time.sleep(1)
            b.js("document.querySelector('#frame').contentDocument.querySelector('deck-stage').goTo(1)")
            b.wait("/Slide 2 of 3/.test(document.querySelector('#kindBar').textContent)", "the second")
            b.button("Edit notes", "#kindBar")
            b.words("What it costs.")
            (self.folder / page).write_text(head + three[0] + three[2] + tail, encoding="utf-8")
            b.wait("/Slide 2 of 2/.test(document.querySelector('#kindBar').textContent) && document.querySelector('#kindBar textarea')", "the page without it")
            b.js("document.querySelector('#toasts').replaceChildren()")
            b.button("Save notes", "#kindBar")
            b.wait("/The notes were not saved/.test(document.querySelector('#toasts').textContent)", "a word about it")
            self.assertEqual(b.js("document.querySelector('#kindBar textarea').value"), "What it costs.", "they are still in the box")
            self.assertNotIn("What it costs.", self.there(page))
            b.button("Cancel", "#kindBar")
        # and when it is no deck at all any more: the box stays, with the words
        b.button("Edit notes", "#kindBar")
        b.words("What it costs.")
        (self.folder / page).write_text(SHEET, encoding="utf-8")
        b.wait("/Tug of war/.test(document.querySelector('#frame').contentDocument.body.textContent)", "the page that is no deck")
        time.sleep(1.5)
        self.assertEqual(b.js("(() => { const t = document.querySelector('#kindBar textarea'); return t && t.offsetWidth ? t.value : null; })()"), "What it costs.")
        b.button("Cancel", "#kindBar")

    def test_notes_while_the_file_changes(self):
        """Somebody else saves the deck while notes are being typed, or while the code has changes that are not saved: the keyboard went to the page,
        where the letters are shortcuts, and the notes went to the slide that had the number in the older version of the file."""
        b, page = self.b, self.slides()
        b.button("Edit notes", "#kindBar")
        b.js("document.querySelector('#kindBar textarea').select()")
        b.words("Say hello ")
        (self.folder / page).write_text(self.there(page).replace("</head>", "<!-- somebody else --></head>"), encoding="utf-8")
        b.wait("/somebody else/.test(document.querySelector('#frame').contentDocument.head.innerHTML)", "the page, read again")
        time.sleep(1.2)
        b.words("to all.")
        self.assertEqual(b.js("document.querySelector('#kindBar textarea').value"), "Say hello to all.")
        b.button("Save notes", "#kindBar")
        self.until(lambda: 'data-speaker-notes="Say hello to all."' in self.there(page).split("<section")[1].split(">")[0], "the notes on the first slide")
        time.sleep(1.5)
        b.tab("code")
        b.wait("document.querySelector('#pane-code textarea')", "the code")
        b.js("(() => { const t = document.querySelector('#pane-code textarea'); t.value += ' '; t.dispatchEvent(new Event('input', { bubbles: true })); })()")
        text = self.there(page)
        at = text.index("<section")
        (self.folder / page).write_text(text[:at] + '<section data-label="Agenda" data-speaker-notes="Of the agenda"><h2>Agenda</h2></section>\n  ' + text[at:], encoding="utf-8")
        b.wait("/unsaved code edits were kept/.test(document.querySelector('#toasts').textContent) && document.querySelector('#frame').contentDocument.querySelector('[data-label=Agenda]')", "the page, read again")
        time.sleep(1.5)
        b.js("document.querySelector('#frame').contentDocument.querySelector('deck-stage').goTo(1)")
        b.wait("/Slide 2 of/.test(document.querySelector('#kindBar').textContent)", "the title, which is the second now")
        b.button("Edit notes", "#kindBar")
        b.js("document.querySelector('#kindBar textarea').select()")
        b.words("Say hello twice.")
        b.button("Save notes", "#kindBar")
        self.until(lambda: "Say hello twice." in self.there(page), "the notes in the file")
        parts = [x.split(">")[0] for x in self.there(page).split("<section")[1:]]
        self.assertIn("Of the agenda", parts[0])
        self.assertIn("Say hello twice.", parts[1])

    def test_all_slides_go_along_with_next(self):
        b, _ = self.b, self.slides()
        b.button("All slides", "#kindBar")
        b.wait("document.querySelector('#frame').contentDocument.querySelector('deck-stage').getAttribute('data-layout') === 'list' && /Slide 1 of/.test(document.querySelector('#kindBar').textContent)", "all of them")
        time.sleep(1.5)
        for n in (2, 3):
            b.click("#kindBar [title='Next slide']")
            b.wait("/Slide %d of/.test(document.querySelector('#kindBar').textContent)" % n, "slide %d" % n)
        time.sleep(0.3)
        self.assertTrue(b.js("""(() => { const f = document.querySelector('#frame'), o = f.getBoundingClientRect(), k = o.width / f.offsetWidth, st = document.querySelector('#stage').getBoundingClientRect(),
          r = f.contentDocument.querySelectorAll('deck-stage > section')[2].getBoundingClientRect(), y = o.top + (r.top + r.height / 2) * k; return y > st.top && y < st.bottom; })()"""), "the middle of slide 3 is in view")

    def test_the_menu_of_a_slide_can_be_read_and_closed(self):   # it was 54 px wide, and Esc left it open
        b, _ = self.b, self.slides()
        menu = "document.querySelector('#frame').contentDocument.querySelector('deck-stage').shadowRoot.querySelector('.menu')"
        spot = b.js("(() => { const f = document.querySelector('#frame'), o = f.getBoundingClientRect(), k = o.width / f.offsetWidth, r = f.contentDocument.querySelector('deck-stage').shadowRoot.querySelectorAll('.thumb')[2].getBoundingClientRect(); return [o.left + (r.left + 40) * k, o.top + (r.top + 30) * k]; })()")
        b.click(spot, button="right")
        size = b.js("(() => { const f = document.querySelector('#frame'), k = f.getBoundingClientRect().width / f.offsetWidth, r = %s.getBoundingClientRect(), d = f.contentDocument.documentElement; return [r.width * k, r.bottom <= d.clientHeight, r.right <= d.clientWidth]; })()" % menu)
        self.assertGreater(size[0], 120)
        self.assertEqual(size[1:], [True, True], "all of it is in view")
        b.key("Escape")
        self.assertIsNone(b.js(menu + " && 'open'"))

    def test_an_animation_plays_in_present_and_its_scenes_open(self):
        b, project = self.b, self.project()
        page = call("POST", "/api/designs/new", {"project": project, "name": "Titles", "kind": "animation"})["path"]
        b.editor(page, project)
        b.wait("document.querySelector('#kindBar .tl .sc')", "the timeline")
        time.sleep(1.5)
        b.click("#kindBar .tl .sc", times=2)   # the box was promised by the line's own hint, and never opened
        self.assertRegex(b.dialog(), "^Length of ")
        b.key("Escape")
        b.js("document.querySelector('#presentBtn').click()")
        shown = ("(() => { const f = [...document.querySelectorAll('iframe')].find(x => /present=1/.test(x.src)), d = f && f.contentDocument;"
                 " return !!d && [...d.querySelectorAll('h1, h2, .headline, #stage *')].some(e => e.textContent.trim() && !e.children.length && +getComputedStyle(e).opacity > 0.5); })()")
        b.wait(shown, "words of the animation: it stood on its empty first moment")
        b.key("Escape")


class WhereThingsAre(Editor):
    def test_back_goes_back_page_by_page(self):   # it went to and fro between the last two
        b, project = self.b, self.project(**{"Programme.html": SHEET, "Stall map.html": SHEET})
        b.go("#/p/" + quote(project), "document.querySelector('#pageList .pl-item')")
        for page in ("Fair poster", "Programme", "Stall map"):
            b.js("[...document.querySelectorAll('#pageList .pl-item')].find(x => x.querySelector('.pl-name').textContent.startsWith(%s)).click()" % json.dumps(page))
            b.wait("(() => { const d = document.querySelector('#frame').contentDocument; return d && decodeURIComponent(d.location.pathname).includes(%s) && d.getElementById('__studio_layer'); })()" % json.dumps(page), page)
        for page in ("Programme.html", "Fair poster.html", ""):
            b.js("history.back()")
            self.until(lambda: b.at()[0] == page, "one step back, to " + (page or "the project's own page"))
            time.sleep(1.5)
            self.assertEqual(b.at()[0], page, "and it stays there")
        self.assertTrue(b.js("document.querySelector('#frameWrap').hidden"), "the project's own page is there")

    def test_a_copy_is_opened_only_of_a_page_that_is_open(self):   # every copy was, and so a page ran that nobody had opened yet
        runs = SHEET.replace("</body>", "<script>fetch('/api/file', {method: 'POST', headers: {'X-Studio': '1'}, body: JSON.stringify({project: decodeURIComponent(location.pathname.split('/')[2]),"
                                        " path: 'it-ran.txt', content: 'x'})})</script></body>")
        b, project = self.b, self.project(**{"Programme.html": runs})
        b.go("#/p/" + quote(project), "document.querySelector('#overview .ov-card')")
        card = "[...document.querySelectorAll('#overview .ov-card')].find(x => x.title === %s)"
        b.js((card % "'Programme.html'") + ".querySelector('.cmore').click()")
        b.button("Duplicate", ".menu.floating")
        b.wait(card % "'Programme-v2.html'", "the copy, beside the others")
        time.sleep(1)
        self.assertEqual(b.at(), ["", ""], "nothing is open")
        self.assertIn("Duplicated as Programme-v2.html", b.toasts())
        self.assertFalse((self.folder / "it-ran.txt").exists())
        b.open("Fair poster")
        b.js("document.querySelector('#leftTabs [data-tab=files]').click()")
        b.js("[...document.querySelectorAll('#fileTree .node')].find(n => n.dataset.path === 'Fair poster.html').querySelector('.more').click()")
        b.button("Duplicate", ".menu.floating")
        self.until(lambda: b.at() == ["Fair poster-v2.html"] * 2, "the copy of the page that was open")

    def test_a_comment_stays_with_the_words_it_was_written_on(self):   # when a part before it was deleted, its pin went to the next one
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        b.tool("comment")
        b.click("li:nth-child(2)", inside=True)
        b.words("Where is this?")
        b.press("Enter", ctrl=True)
        b.wait("document.querySelector('#frame').contentDocument.querySelector('#__studio_layer .pin')", "the pin")
        call("POST", "/api/file", {"project": project, "path": "Fair poster.html", "content": SHEET.replace("<li>Cakes and jam</li>\n", ""), "label": "Without cakes"})
        b.editor("Fair poster.html", project)
        near = b.js("""(() => { const d = document.querySelector('#frame').contentDocument, p = d.querySelector('#__studio_layer .pin'), y = parseFloat(p.style.top);
          return [...d.querySelectorAll('li')].find(li => { const r = li.getBoundingClientRect(); return y >= r.top && y <= r.bottom; }).textContent; })()""")
        self.assertEqual(near, "Tug of war")
        # words that the page shows in capitals: a \u00df is SS there
        (self.folder / "Fest.html").write_text(SHEET.replace("li{", "h2{text-transform:uppercase}li{").replace("<ul>", "<h2>Stra\u00dfenfest am Teich</h2>\n<ul>"), encoding="utf-8")
        b.editor("Fest.html", project)
        b.tool("comment")
        b.click("h2", inside=True)
        b.words("Which street?")
        b.press("Enter", ctrl=True)
        b.wait("document.querySelector('#frame').contentDocument.querySelector('#__studio_layer .pin')", "the pin")
        (self.folder / "Fest.html").write_text(self.there("Fest.html").replace("<h2>", "<h2>Something new</h2>\n<h2>", 1), encoding="utf-8")
        b.editor("Fest.html", project)
        self.assertEqual(b.js("""(() => { const d = document.querySelector('#frame').contentDocument, y = parseFloat(d.querySelector('#__studio_layer .pin').style.top);
          return [...d.querySelectorAll('h2')].find(c => { const r = c.getBoundingClientRect(); return y >= r.top && y <= r.bottom; }).textContent; })()"""), "Stra\u00dfenfest am Teich")
        # but words that several parts have say nothing: there it stays in its place
        rows = "<table>" + "".join("<tr><td>%s</td><td>%s</td></tr>" % x for x in (("10:00", "Opening"), ("10:00", "Cakes"))) + "</table>"
        (self.folder / "Times.html").write_text(SHEET.replace("<ul>", rows + "<ul>"), encoding="utf-8")
        b.editor("Times.html", project)
        b.tool("comment")
        b.click("td", inside=True)
        b.words("Half past?")
        b.press("Enter", ctrl=True)
        b.wait("document.querySelector('#frame').contentDocument.querySelector('#__studio_layer .pin')", "the pin")
        (self.folder / "Times.html").write_text(self.there("Times.html").replace("10:00", "10:30", 1), encoding="utf-8")
        b.editor("Times.html", project)
        self.assertEqual(b.js("""(() => { const d = document.querySelector('#frame').contentDocument, y = parseFloat(d.querySelector('#__studio_layer .pin').style.top);
          return [...d.querySelectorAll('td')].find(c => { const r = c.getBoundingClientRect(); return y >= r.top && y <= r.bottom; }).textContent; })()"""), "10:30")

    def test_a_comment_on_a_large_box(self):   # the editor stood still for ten seconds: the words of the box were read again for each part of the page
        cards = "".join("<div><div>Stall %d</div><div>Cakes</div></div>" % n for n in range(3000))
        b, project = self.b, self.project(**{"Stalls.html": SHEET.replace("<ul>", "<div id='all' style='padding:60px;background:#eee'>" + cards + "</div><ul>")})
        b.editor("Stalls.html", project)
        b.tool("comment")
        took = b.js("""(() => { const f = document.querySelector('#frame'), d = f.contentDocument, e = d.querySelector('#all'), r = e.getBoundingClientRect(), t = performance.now();
          for (const kind of ['mousemove', 'mousedown', 'mouseup', 'click']) e.dispatchEvent(new f.contentWindow.MouseEvent(kind, { bubbles: true, cancelable: true, clientX: r.left + 20, clientY: r.top + 20, button: 0 }));
          return document.querySelector('#commentPop').hidden ? -1 : performance.now() - t; })()""")
        self.assertTrue(0 <= took < 2500, "%d ms" % took)
        b.key("Escape")

    def test_a_page_renamed_without_its_ending_is_still_a_page(self):   # it was gone from the list of pages
        b, project = self.b, self.project()
        b.go("#/p/" + quote(project), "document.querySelector('#overview .ov-card')")
        b.js("document.querySelector('#leftTabs [data-tab=files]').click()")
        b.js("[...document.querySelectorAll('#fileTree .node')].find(n => n.dataset.path === 'Fair poster.html').querySelector('.more').click()")
        b.button("Rename…", ".menu.floating")
        b.wait("!document.querySelector('#modal').hidden", "the box")
        b.js("document.querySelector('#modal input').value = 'Poster no. 2'")
        b.key("Enter")
        self.until(lambda: (self.folder / "Poster no. 2.html").is_file(), "the page under its new name")
        b.wait("[...document.querySelectorAll('#pageList .pl-name')].some(x => x.textContent.startsWith('Poster no. 2'))", "it in the list")

    def test_a_file_that_no_browser_shows_is_said_to_be_one(self):   # it was downloaded without a word, under the page that was open before
        b, project = self.b, self.project()
        (self.folder / "Rules.docx").write_bytes(b"PK\x03\x04 not a page")
        b.editor("Fair poster.html", project)
        b.js("location.hash = '#/p/%s/Rules.docx'" % quote(project))
        b.wait("!document.querySelector('#empty').hidden", "what it says")
        self.assertIn("Rules.docx", b.js("document.querySelector('#empty').textContent"))
        self.assertTrue(b.js("document.querySelector('#frameWrap').hidden"), "the page from before is not left on the screen")
        (self.folder / "From my phone.jfif").write_bytes(b"\xff\xd8\xff\xe0 a picture")   # what Windows calls some of the pictures that come from a phone
        b.js("location.hash = '#/p/%s/%s'" % (quote(project), quote("From my phone.jfif")))
        b.wait("!document.querySelector('#frameWrap').hidden && document.querySelector('#empty').hidden", "the picture's place")

    def test_the_print_dialog_leaves_the_page_as_it_is(self):   # sheets as high as the window came out as high as the whole page, and the view grew
        text = "<!doctype html><title>Deck</title><style>body{margin:0}.slide{width:100vw;height:100vh}</style>" + "".join("<div class='slide'>Part %d</div>" % n for n in range(3))
        b, project = self.b, self.project(**{"Deck.html": text})
        b.editor("Deck.html", project)
        time.sleep(1.5)   # a page that goes by the height of its window takes until then to come to rest
        look = "[document.querySelector('#pageSize').textContent, document.querySelector('#frame').style.height, document.querySelector('#frame').contentDocument.body.outerHTML]"
        before = b.js(look)
        b.js("(() => { const w = document.querySelector('#frame').contentWindow; window.__sizes = null; w.addEventListener('beforeprint', () => setTimeout(() => { window.__sizes = w.document.querySelector('#__studio_sheets').textContent.match(/\\{size:[^;]+/g); })); })()")   # (the studio comes after the page's own)
        b.js("document.querySelector('#exportMenu [data-export=print]').click()")
        b.wait("window.__sizes", "the sheets")
        self.assertEqual(b.js("window.__sizes"), ["{size:1200px 800px"] * 3)
        b.js("document.querySelector('#frame').contentWindow.dispatchEvent(new Event('afterprint'))")   # (a browser without a window has no dialog that closes)
        time.sleep(1.5)
        self.assertEqual(b.js(look), before)

    def test_the_pdf_and_the_print_dialog_say_what_they_leave_out(self):
        """And they leave the page in the editor as it is: its rules for paper, for some widths and in vw count on the screen for a moment."""
        post = ("<!doctype html><title>Post</title><style>@keyframes in{from{opacity:0}}.page{width:1080px;height:1080px;background:#1d5c3a;color:#fff;font-size:4vw}h1{animation:in .3s both}"
                "@media (min-width:900px){h1{letter-spacing:2px}}@media print{*{animation:none!important}.page{margin:0}button{display:none}}</style>"
                "<main style='padding:40px'><div class='page'><h1 style='margin-top:5vw'>Village fair, on the green, with cakes and a tug of war</h1></div><p>Made by the committee</p><button>Print it</button></main>")
        b, project = self.b, self.project(**{"Post.html": post})
        look = """(() => { const w = document.querySelector('#frame').contentWindow, d = w.document, rules = [], all = of => { rules.push((of.media ? of.media.mediaText : '') + (of.cssText || '')); [...((of.styleSheet || of).cssRules || [])].forEach(all); };
          [...d.styleSheets].forEach(all); return [d.body.outerHTML, d.head.outerHTML, rules.join(), [...d.querySelectorAll('h1, p, browser-window, phone-frame')].map(e => JSON.stringify(e.getBoundingClientRect())).join(), d.getAnimations().map(a => a.playState + a.currentTime).join()]; })()"""
        screens = call("POST", "/api/designs/new", {"project": project, "name": "Screens", "kind": "ui"})["path"]   # side by side only as long as there is no scroll bar
        for page, says in (("Post.html", True), ("Fair poster.html", False), (screens, False)):
            b.editor(page, project)
            time.sleep(1.2)
            before = b.js(look)
            b.js("document.querySelector('#exportMenu [data-export=pdf]').click()")
            b.wait("/Making the PDF/.test(document.querySelector('#toasts').textContent)", "a word about it")
            self.assertEqual(before, b.js(look), page)
            self.assertEqual("not in the PDF: Made by the committee" in b.toasts(), says, page)
            b.js("document.querySelector('#exportMenu [data-export=print]').click()")
            b.js("document.querySelector('#frame').contentWindow.dispatchEvent(new Event('afterprint'))")
            self.assertEqual("not printed: Made by the committee" in b.toasts(), says, page)
            self.assertNotIn("Print it", b.toasts(), "(which the page itself does not print)")
            self.assertEqual(before, b.js(look), page)

    def test_words_in_a_drawing_say_why_they_stay(self):   # there was a box around them, and typing did nothing
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<ul>", '<svg width="300" height="60"><text x="10" y="40" font-size="30">Stall map</text></svg><ul>')})
        b.editor("Fair poster.html", project)
        b.tool("text")
        b.click("svg text", inside=True)
        self.assertIn("words in a drawing", b.toasts())
        self.assertFalse(b.js("!!document.querySelector('#frame').contentDocument.querySelector('[contenteditable]')"))

    def test_the_panels_say_what_is_so(self):
        b, project = self.b, self.project(**{"Fair poster.html": SHEET.replace("<style>", '<link rel="stylesheet" href="_ds/sample-design-system/colors_and_type.css"><style>', 1)})
        b.editor("Fair poster.html", project)
        # the state of the review is in the list of pages too
        b.js("(() => { const s = document.querySelector('#reviewSel'); s.value = 'changes-requested'; s.dispatchEvent(new Event('change')); })()")
        b.wait("[...document.querySelectorAll('#pageList .rv')].some(x => x.textContent === 'Changes requested')", "the state in the list")
        self.assertEqual(b.js("[...document.querySelectorAll('#pageList .rv')].filter(x => x.scrollWidth > x.clientWidth + 1).map(x => x.textContent)"), [], "cut off")
        # Inspect finds one of several parts of a kind in the file
        b.tool("select")
        b.click("li:nth-child(2)", inside=True)
        b.js("document.querySelector('#moreTabMenu [data-tab=inspect]').click()")
        self.assertRegex(b.js("document.querySelector('#pane-inspect .kv').textContent"), r"Sourceline \d+")
        # the sample beside a color of the design system shows that color
        b.tab("edit")
        b.wait("document.querySelector('#pane-edit .ed-swatches .sw')", "the colors")
        b.js("[...document.querySelectorAll('#pane-edit .ed-swatches .sw')].find(x => x.title.startsWith('brand ')).click()")
        self.assertEqual(b.js("getComputedStyle(document.querySelector('#pane-edit .ed-chip span')).backgroundColor"), "rgb(31, 111, 178)")
        b.js("document.querySelector('#edDiscard').click()")

    def test_undo_gives_the_tweaks_their_values_back(self):
        page = SHEET.replace("</body>", "<script>const TWEAK_DEFAULTS = /*EDITMODE-BEGIN*/{\"title\": \"Village fair\", \"color\": \"#1d5c3a\"}/*EDITMODE-END*/;</script>\n</body>")
        b, project = self.b, self.project(**{"Fair poster.html": page})
        b.editor("Fair poster.html", project)
        b.tab("tweaks")
        field = "[...document.querySelectorAll('#pane-tweaks input[type=text]')][0]"
        b.wait(field, "the page's tweaks")
        b.js("(() => { const c = document.querySelector('#pane-tweaks input[type=color]'); c.value = '#aa3311'; c.dispatchEvent(new Event('input', { bubbles: true })); })()")
        self.assertIn("#aa3311", b.js("document.querySelector('#pane-tweaks').textContent"), "the code beside the color")
        b.js("(() => { const i = %s; i.value = 'Harvest fair'; i.dispatchEvent(new Event('input', { bubbles: true })); })()" % field)
        b.button("Save page tweaks", "#pane-tweaks")
        self.until(lambda: "Harvest fair" in self.there(), "the new value in the file")
        time.sleep(1)
        b.js("document.querySelector('#undoBtn').click()")
        self.until(lambda: "Harvest fair" not in self.there(), "the old value in the file")
        b.wait("%s && %s.value === 'Village fair'" % (field, field), "the old value in its field")
        # a value that is typed and not saved outlives a change to the rest of the page
        time.sleep(1.5)
        b.js("(() => { const i = %s; i.value = 'Autumn fair'; i.dispatchEvent(new Event('input', { bubbles: true })); })()" % field)
        (self.folder / "Fair poster.html").write_text(self.there().replace("Free entry", "Free entry for all"), encoding="utf-8")
        b.wait("/Free entry for all/.test(document.querySelector('#frame').contentDocument.body.textContent)", "the page as it is now")
        self.assertEqual(b.js(field + ".value"), "Autumn fair")

    def test_keys_work_after_a_click_in_the_page(self):
        b, project = self.b, self.project()
        b.editor("Fair poster.html", project)
        b.click("h1", inside=True)
        b.press("?", text="?")
        self.assertRegex(b.dialog(), "(?i)shortcuts|keyboard")
        b.key("Escape")
        b.click("h1", inside=True)
        b.press("n", text="n")
        self.assertEqual(b.dialog(), "New page")
        b.key("Escape")

    def test_markup_needs_a_page(self):   # its button stayed on, and drew nothing on the page that was opened next
        b, project = self.b, self.project()
        b.go("#/p/" + quote(project), "document.querySelector('#overview .ov-card')")
        b.tool("markup")
        self.assertIn("Open a page", b.toasts())
        self.assertFalse(b.js("document.querySelector('#modes [data-mode=markup]').classList.contains('on')"))

    def test_nothing_is_cut_off(self):
        b, project = self.b, self.project(**{LONG: SHEET, "Committee slides.html": SHEET})
        self.answered(project, "Fair poster.html", 'Yes.\n\n```next\n["Also make a version of this poster for the board beside the church door"]\n```',
                      changed=[{"path": LONG, "kind": "changed", "kept": True}])
        b.editor("Fair poster.html", project)
        b.wait("document.querySelector('#chatLog .fchip svg')", "the file under the reply")
        self.assertEqual(b.js("""(() => {
          const out = [], log = document.querySelector('#chatLog').getBoundingClientRect();
          document.querySelectorAll('#chatLog .fchip, #chatLog .next-chips .chip').forEach(c => {
            const r = c.getBoundingClientRect();
            if (r.right > log.right + 1 || r.left < log.left - 1) out.push('out of the column: ' + c.textContent);
            [...c.children].forEach(k => { const s = k.getBoundingClientRect(); if (s.left < r.left - 1 || s.right > r.right + 1) out.push('cut: ' + c.textContent); });
          });
          return out; })()"""), [], "a button under a reply")
        # the files, each with its whole name to point at
        b.js("document.querySelector('#leftTabs [data-tab=files]').click()")
        self.assertEqual(b.js("[...document.querySelectorAll('#fileTree .node[data-path$=\".html\"]')].filter(n => !n.title.includes(n.dataset.path)).map(n => n.dataset.path)"), [])
        self.assertEqual(b.js("(() => { const n = [...document.querySelectorAll('#fileTree .node')].find(x => x.dataset.path === 'Committee slides.html').querySelector('.name'); return n.scrollWidth <= n.clientWidth; })()"), True)
        self.assertGreater(b.js("document.querySelector('#fileFilter').getBoundingClientRect().width"), 150)
        # the bar at the top: a long name of the project leaves room for the page's
        call("POST", "/api/projects/meta", {"project": project, "title": "Harvest supper and barn dance of the whole village"})
        b.size(1366, 768)
        try:
            b.editor(LONG, project)
            self.assertEqual(b.js("(() => { const f = document.querySelector('#crumbs .file').getBoundingClientRect(), a = document.querySelector('#crumbs a').getBoundingClientRect(), u = document.querySelector('#undoBtn').getBoundingClientRect(); return [f.width >= 100, a.width >= %d, f.right <= u.left]; })()" % (100 if sys.platform == "win32" else 60)), [True] * 3)   # (the type of some Linux is wider)
        finally:
            b.size(1440, 900)
        b.editor("Fair poster.html", project)
        # a message lies on no button, and lets a click through
        b.js("document.querySelector('#exportMenu [data-export=element]').click()")
        b.wait("document.querySelector('#toasts .toast')", "a message")
        self.assertEqual(b.js("(() => { const z = document.querySelector('#zoomBar [data-zoom=in]'), r = z.getBoundingClientRect(); return z.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); })()"), True)
        # the box for a new page, on a phone too
        for width in (1440, 390):
            b.size(width, 844)
            try:
                b.js("document.querySelector('#newDesignBtn').click()")
                b.wait("document.querySelector('#modal .pk-claude .pk-desc')", "the box")
                time.sleep(0.4)
                self.assertEqual(b.js("(() => { const m = document.querySelector('#modal .modal-box'); return [m.scrollLeft, m.scrollWidth <= m.clientWidth + 1, [...m.querySelectorAll('.pk-blank .pk-desc, .pk-claude .pk-desc')].every(d => d.scrollHeight <= d.clientHeight + 1)]; })()"),
                                 [0, True, True], "at %d px" % width)
                b.key("Escape")
            finally:
                b.size(1440, 900)


class HomePage(Editor):
    def test_a_file_that_does_not_come_is_asked_for_again(self):   # the window stayed empty, without a word
        b, home = self.b, "http://127.0.0.1:%d/#/" % S["port"]
        there = "document.querySelector('#projectGrid .proof')"
        b.home()
        b.cmd("Network.enable")
        try:
            b.cmd("Network.setBlockedURLs", urls=["*/app/studio.js"])
            b.load(home)
            b.wait("sessionStorage.getItem('studio.missed')", "that it was missed")
            b.cmd("Network.setBlockedURLs", urls=[])
            b.wait(there, "the home page, by itself")
            self.assertIsNone(b.js("sessionStorage.getItem('studio.missed')"))
            b.cmd("Network.setBlockedURLs", urls=["*/app/studio.css"])
            b.load(home)
            b.wait("/did not load/.test(document.body.textContent)", "a word about it, after a few times")
            b.cmd("Network.setBlockedURLs", urls=[])
            b.click("button")
            b.wait(there, "the home page, after Try again")
        finally:
            b.cmd("Network.setBlockedURLs", urls=[])
            b.cmd("Network.disable")
        lost = b.cmd("Page.addScriptToEvaluateOnNewDocument", source="(() => { const was = window.fetch, lost = {}; window.fetch = (u, o) => { const k = String(u).split('?')[0]; if ((o || {}).method || lost[k]) return was(u, o); lost[k] = 1; return Promise.reject(new TypeError('lost')); }; })()")
        try:
            b.load(home)
            b.wait(there, "the home page, though every first question got lost")
        finally:
            b.cmd("Page.removeScriptToEvaluateOnNewDocument", identifier=lost["identifier"])

    def test_the_formats_open_only_when_they_are_asked_for(self):   # an older version kept its own strip open under the name that this one read
        b = self.b
        b.home()
        b.js("localStorage.setItem('studio.home.collapsed', 'false')")
        b.load("http://127.0.0.1:%d/#/" % S["port"])
        b.wait("document.querySelector('#projectGrid .proof')", "the projects")
        self.assertTrue(b.js("document.querySelector('#homeTpl').hidden"))

    def test_the_templates_follow_the_design_system(self):
        other = "Second system"
        for name in (DS, other):
            folder = S["tmp"] / "projects" / name
            folder.mkdir(exist_ok=True)
            (folder / "_ds_manifest.json").write_text(json.dumps({"namespace": "X", "cards": [], "templates": []}), encoding="utf-8")
            (folder / "colors_and_type.css").write_text(":root { --brand: #1f6fb2; }", encoding="utf-8")
            (folder / "templates" / "one").mkdir(parents=True, exist_ok=True)
            (folder / "templates" / "one" / "One.html").write_text('<!doctype html><!-- @template name="Notice of the %s" description="A notice" --><title>N</title><p>Notice</p>' % name, encoding="utf-8")
        b = self.b
        b.home()
        b.js("[...document.querySelectorAll('#homeTabs button')].find(x => x.textContent.startsWith('Templates')).click()")
        for name in (other, DS):
            b.click("#homeDs")
            b.js("[...document.querySelectorAll('.menu button')].find(x => x.textContent.trim() === %s).click()" % json.dumps(name))
            b.wait("[...document.querySelectorAll('#homeList .title')].map(x => x.textContent).join() === %s" % json.dumps("Notice of the " + name), "its templates")

    def test_the_first_screen_offers_what_can_be_done(self):   # it offered to describe a page, which needs a design system
        b = self.b
        b.home()
        b.js("""(() => { const was = window.fetch;
          window.fetch = (u, o) => /api\\/projects(\\?|$)/.test(String(u)) ? was(u, o).then(r => r.json()).then(j => new Response(JSON.stringify(Object.assign(j, { projects: [] })))) : was(u, o); })()""")
        b.js("location.hash = '#/p/%s'" % quote(PROJECT))
        time.sleep(1)
        b.js("location.hash = '#/'")
        b.wait("document.querySelector('#homeList .hm-empty-sheet')", "the first screen")
        self.assertNotIn("describe a page", b.js("document.querySelector('.hm-empty-sheet').textContent"))
        self.assertNotIn("describe", b.js("document.querySelector('#homeSub').textContent"))
        self.assertEqual(b.js("[...document.querySelectorAll('.hm-empty-sheet button')].map(x => x.textContent)"), ["Bring in a ZIP", "Try it with a sample"])
        b.js("document.body.classList.add('remote')")   # a paired phone may do neither
        self.assertEqual(b.js("[...document.querySelectorAll('.hm-empty-sheet button')].filter(x => x.offsetWidth).length"), 0)


class Sample(Editor):
    """The projects of examples/sample, which the first screen offers: each word can be clicked and read, and each link leads somewhere."""
    PICK = """(() => { const d = document.querySelector('#frame').contentDocument, w = d.defaultView, bad = [], tw = d.createTreeWalker(d.body, 4);
      const num = c => (c.match(/[\\d.]+/g) || []).map(Number), lum = c => { const v = num(c).slice(0, 3).map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
      while (tw.nextNode()) { const t = tw.currentNode, p = t.parentElement;
        if (!t.data.trim() || !p || /^(SCRIPT|STYLE|TITLE)$/i.test(p.tagName) || p.closest('#__studio_layer')) continue;
        let off = false; for (let e = p; e && e.nodeType === 1; e = e.parentElement) { const c = w.getComputedStyle(e); if (c.visibility === 'hidden' || c.display === 'none' || +c.opacity === 0) off = true; }
        const g = d.createRange(); g.selectNodeContents(t); const r = [...g.getClientRects()].find(x => x.width > 1 && x.height > 1);
        if (off || !r) continue;
        const under = d.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2), h = under[0];
        if (h && h !== p && !p.contains(h)) bad.push('cannot be clicked: ' + t.data.trim().slice(0, 30));
        const on = under.map(e => w.getComputedStyle(e)).find(c => c.backgroundImage !== 'none' || (num(c.backgroundColor)[3] ?? 1) > 0.99), ground = on && on.backgroundImage === 'none' ? on.backgroundColor : '';   // what it stands on
        if (ground && !p.ownerSVGElement) { const a = lum(w.getComputedStyle(p).color), b = lum(ground), k = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); if (k < 3) bad.push('hard to read: ' + t.data.trim().slice(0, 30) + ' ' + k.toFixed(1)); }
      }
      d.querySelectorAll('a[href^="#"]').forEach(a => { const to = a.getAttribute('href').slice(1); if (to && !d.getElementById(to)) bad.push('leads nowhere: ' + a.textContent); });
      if (!document.querySelector('#pageErrors').hidden) bad.push('errors: ' + document.querySelector('#pageErrors').textContent);
      return bad; })()"""

    def test_every_word_can_be_clicked_and_read(self):
        b = self.b
        self.assertEqual(call("POST", "/api/sample", {})["added"], ["Community Kit", "Village fair"])
        pages = [("Village fair", p.name) for p in sorted((S["tmp"] / "projects" / "Village fair").glob("*.html"))]
        pages += [("Community Kit", p.relative_to(S["tmp"] / "projects" / "Community Kit").as_posix()) for p in sorted((S["tmp"] / "projects" / "Community Kit").rglob("*.html"))]
        self.assertEqual(len(pages), 13)
        for project, page in pages:
            with self.subTest(page):
                b.editor(page, project)
                self.assertEqual(b.js(self.PICK), [])
        # a slide keeps its layout on paper: words in the middle of it stood at its top
        b.editor("Committee slides.html", "Village fair")
        b.cmd("Emulation.setEmulatedMedia", media="print")
        try:
            time.sleep(0.8)
            self.assertGreater(b.js("(() => { const s = document.querySelector('#frame').contentDocument.querySelector('deck-stage > section'); return s.querySelector('h1').getBoundingClientRect().top - s.getBoundingClientRect().top; })()"), 100)
        finally:
            b.cmd("Emulation.setEmulatedMedia", media="")


if __name__ == "__main__":
    unittest.main()
