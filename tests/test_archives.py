"""The archive workflow on files alone: no server, browser, account or design of your own needed.

    py -3 -B tests\\test_archives.py

It makes small exports (examples/make_sample_zip.py) in a temporary folder, brings them in, edits, undoes, exports and
brings them in again, and compares every file byte for byte. It says nothing about how a page looks. Your projects and
settings are never touched. Runs on any system with Python 3.10 or newer.
"""
import contextlib
import io
import posixpath
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import warnings
import zipfile
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "examples")]
import make_sample_zip as sample  # noqa: E402
import studio  # noqa: E402


class Archives(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="studio-zip-", ignore_cleanup_errors=True)   # (on Windows somebody else may have a file of it open)
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        before = dict(studio.SETTINGS)
        self.addCleanup(lambda: (studio.SETTINGS.clear(), studio.SETTINGS.update(before)))
        studio.SETTINGS.update(_sandbox=True, _projects_dir=str(self.tmp / "projects"))
        studio.SETTINGS.pop("_port", None)   # no studio is running here, so no page pictures are made

    def bring_in(self, name, entries):
        return studio.import_zip(str(sample.write_zip(self.tmp / name, entries)))

    def files(self, project):
        root = studio.project_root(project)
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and studio.STUDIO_DIR not in p.relative_to(root).parts}

    def heading(self, project):
        return self.files(project)["index.html"].split(b"<h1>")[1].split(b"</h1>")[0].decode("utf-8")

    # ---- the round trip: import, edit, import again, undo, export, import the export

    def round_trip(self, name, entries, projects):
        first = self.bring_in(name, entries)
        self.assertEqual((first["added"], first["skipped"]), (list(projects), []))
        for project, original in projects.items():
            self.assertEqual(self.files(project), original)
            text = original["index.html"].decode("utf-8").replace("\r\n", "\n")   # as the editor sees a page
            title = self.heading(project)
            studio.save_file(project, "index.html", text.replace("<h1>%s</h1>" % title, "<h1>Edited</h1>"), "Heading")
            self.assertEqual(self.heading(project), "Edited")

            again = studio.import_zip(str(self.tmp / name))
            self.assertEqual((again["added"], project in again["skipped"]), ([], True))
            self.assertEqual(self.heading(project), "Edited", "a second import must not undo an edit")

            studio.undo(project, "index.html")
            self.assertEqual(self.files(project), original)

            data = studio.export_zip(project)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertEqual({n: z.read(n) for n in z.namelist()}, {"project/" + k: v for k, v in original.items()},
                                 "the export holds the files and nothing of the editor's own")
            back = self.tmp / ("Back from %s.zip" % project)
            back.write_bytes(data)
            studio.import_zip(str(back))
            self.assertEqual(self.files(back.stem), original)

    def test_round_trip_of_one_project_at_the_top_of_the_zip(self):
        self.round_trip("Poster.zip", sample.POSTER, {"Poster": sample.POSTER})

    def test_round_trip_of_one_project_in_a_project_folder(self):
        self.round_trip("Flyer.zip", {"project/" + k: v for k, v in sample.POSTER.items()}, {"Flyer": sample.POSTER})

    def test_round_trip_of_several_projects(self):
        two = {"Trail map": sample.DESIGNS["Trail map"], "Menu": sample.POSTER}
        self.round_trip("Two.zip", sample.several(two), two)

    # ---- where a ZIP keeps its projects

    def test_a_single_projects_download(self):   # the file names of a real one, with made-up contents
        files = {".thumbnail": b"RIFF", "Star map.dc.html": b"<x-dc></x-dc>", "support.js": b"//", "uploads/design.md": b"# Notes",
                 "uploads/project/brief.html": b"<p>a folder of the owner's own</p>"}
        r = self.bring_in("Star map.zip", files)
        self.assertEqual(r["added"], ["Star map"])
        self.assertEqual(self.files("Star map"), files)
        self.assertEqual(r["left"], [])

    def test_each_of_the_exports_own_files_marks_the_top_of_a_project(self):
        for mark in (".thumbnail", "support.js", "_ds_manifest.json", "canvas.json"):
            with self.subTest(mark):
                files = {mark: b"", "uploads/project/brief.html": b"<p>an upload</p>"}
                name = mark.strip("._")
                self.assertEqual(self.bring_in(name + ".zip", files)["added"], [name])
                self.assertEqual(self.files(name), files)

    def test_a_design_system_with_no_page_at_the_top(self):   # all of it is one project, whatever marks it
        files = {"README.md": b"# House style", "colors.css": b"", "assets/logo.svg": b"", "preview/type.html": b"Aa", "kits/app/index.html": b"app"}
        for name, mark in (("Newer", {"_ds_manifest.json": b"{}"}), ("Older", {".thumbnail": b"RIFF"}), ("Bare", {})):
            r = self.bring_in(name + ".zip", {**mark, **files})
            self.assertEqual((r["added"], self.files(name)), ([name], {**mark, **files}))

    def test_a_hand_off_bundle(self):   # what lies beside the project stays in the ZIP, and is named
        files = {"Star map.dc.html": b"<x-dc></x-dc>", "support.js": b"//"}
        beside = {"star-map/README.md": b"read me", "star-map/about.html": b"a page", "star-map/.thumbnail": b"RIFF", "star-map/chats/chat1.html": b"hello"}
        r = self.bring_in("Bundle.zip", {**beside, **{"star-map/project/" + k: v for k, v in files.items()}})
        self.assertEqual((r["added"], self.files("star-map")), (["star-map"], files))
        self.assertEqual(r.get("left"), list(beside))

    def test_a_site_keeps_its_own_folders(self):   # none of these folders is a project of its own
        for inner in ("_ds/house/_ds_manifest.json", "templates/card/support.js", "data/canvas.json", "docs/project/plan.txt", "project/one.html"):
            with self.subTest(inner=inner):
                files = {"index.html": b"home", "css/a.css": b"", inner: b"inner"}
                name = inner.split("/")[0]
                self.assertEqual(self.bring_in(name + " site.zip", files)["added"], [name + " site"])
                self.assertEqual(self.files(name + " site"), files)

    def test_a_site_with_pages_only_in_folders(self):
        files = {"css/a.css": b"", "pages/home.html": b"home", "blog/post.html": b"post"}
        self.assertEqual(self.bring_in("Site.zip", files)["added"], ["Site"])
        self.assertEqual(self.files("Site"), files)

    def test_folders_zipped_by_hand(self):
        green, copper = {"index.html": b"green", "a.css": b""}, {"index.html": b"copper", "project/one.html": b"a page of the site"}
        r = self.bring_in("Mine.zip", {**{"Green/" + k: v for k, v in green.items()}, **{"Copper/" + k: v for k, v in copper.items()}})
        self.assertEqual(r["added"], ["Green", "Copper"])
        self.assertEqual((self.files("Green"), self.files("Copper")), (green, copper))

    def test_several_downloads_zipped_together(self):   # as a Downloads folder may look, with something else lying there
        star, menu = ({".thumbnail": b"RIFF", name + ".dc.html": b"<x-dc></x-dc>", "support.js": b"//"} for name in ("Star map", "Menu"))
        r = self.bring_in("Mine.zip", {"notes.txt": b"n", **{"Star map/" + k: v for k, v in star.items()}, **{"Menu/" + k: v for k, v in menu.items()}})
        self.assertEqual((r["added"], r.get("left")), (["Star map", "Menu"], ["notes.txt"]))
        self.assertEqual((self.files("Star map"), self.files("Menu")), (star, menu))

    def test_two_dated_copies_of_a_project_stay_apart(self):
        old, new = {"index.html": b"<h1>November</h1>", "old.css": b"old"}, {"index.html": b"<h1>December</h1>"}
        r = self.bring_in("Backup.zip", sample.several({"2026-11/Menu": old, "2026-12/Menu": new}))
        self.assertEqual([self.files(p) for p in r["added"]], [old, new])
        self.assertEqual(r["added"], ["Menu", "Menu (2)"])

    def test_a_zip_without_a_page_says_so(self):
        with self.assertRaisesRegex(studio.StudioError, r"No Claude Design project.*in it\.$"):
            self.bring_in("Photos.zip", {"beach.txt": b"no design here"})
        with self.assertRaisesRegex(studio.StudioError, "holds other ZIPs"):
            self.bring_in("Downloads.zip", {"Star map.zip": b"PK"})

    def test_the_sample_that_comes_with_the_studio(self):
        r = studio.import_sample()
        self.assertEqual((r["added"], r["skipped"], r["renamed"], r["failed"], r["left"]), (["Community Kit", "Village fair"], [], [], [], []))
        kit, fair = self.files("Community Kit"), self.files("Village fair")
        self.assertEqual(studio.design_system_for("Village fair"), ("Community Kit", "community-kit"))
        self.assertEqual(fair["_ds/community-kit/colors_and_type.css"], kit["colors_and_type.css"], "the project has its copy of the system")
        for files in (kit, fair):
            for page in [n for n in files if n.endswith(".html")]:
                text, folder = files[page].decode("utf-8"), page.rpartition("/")[0]
                for link in re.findall(r"(?:src|href)=[\"']([^\"'#:{]+)[\"']", text):
                    self.assertTrue(posixpath.normpath(posixpath.join(folder, link)) in files, "%s asks for %s" % (page, link))
        again = studio.import_sample()
        self.assertEqual((again["added"], again["skipped"]), ([], ["Community Kit", "Village fair"]), "what was changed in them since is not touched")

    # ---- names that differ in the ZIP and are one name on Windows

    def test_every_project_of_the_zip_arrives(self):
        r = self.bring_in("Designs.zip", sample.several(sample.DESIGNS))
        self.assertEqual(sorted(self.heading(p) for p in r["added"]),
                         sorted(["Trail map", "trail map, the other one", "Hours: summer", "Hours? summer", "Two logos"]))
        self.assertEqual(r["skipped"], [], "nothing was here before")
        self.assertEqual({x["from"]: x["to"] for x in r["renamed"] if "/" not in x["from"]},
                         {"trail map": "trail map (2)", "Hours: summer": "Hours_ summer", "Hours? summer": "Hours_ summer (2)"})
        again = studio.import_zip(str(self.tmp / "Designs.zip"))
        self.assertEqual((again["added"], again["skipped"]), ([], r["added"]), "a second import finds each one where it is")

    def test_every_file_of_a_project_arrives(self):
        files = {"Q1: plan.html": b"colon", "Q1? plan.html": b"question mark", "Q1_ plan.html": b"its own name",
                 "media/logo.svg": b"small", "media/Logo.svg": b"capital"}
        r = self.bring_in("Names.zip", {"project/" + k: v for k, v in files.items()})
        found = self.files("Names")
        self.assertEqual(sorted(found.values()), sorted(files.values()))
        self.assertEqual(found["Q1_ plan.html"], b"its own name", "a file whose name Windows can hold keeps it")
        self.assertEqual({x["from"]: x["to"] for x in r["renamed"]}, {
            "Names/Q1: plan.html": "Names/Q1_ plan (2).html", "Names/Q1? plan.html": "Names/Q1_ plan (3).html",
            "Names/media/Logo.svg": "Names/media/Logo (2).svg"})

    def test_a_number_never_takes_a_name_that_is_wanted(self):
        r = self.bring_in("Logos.zip", {"project/logo.svg": b"1", "project/Logo.svg": b"2", "project/Logo (2).svg": b"3"})
        self.assertEqual(self.files("Logos"), {"logo.svg": b"1", "Logo (3).svg": b"2", "Logo (2).svg": b"3"})
        self.assertEqual(r["renamed"], [{"from": "Logos/Logo.svg", "to": "Logos/Logo (3).svg"}])

    def test_names_windows_keeps_and_names_that_hide(self):
        self.assertEqual(self.bring_in("Odd.zip", {".drafts/project/con.html": b"kept"})["added"], ["drafts"])
        self.assertEqual(self.files("drafts"), {"_con.html": b"kept"})

    def test_a_file_and_a_folder_of_one_name(self):
        self.bring_in("Names.zip", {"project/notes": b"a file", "project/notes/deep.dc.html": b"in a folder"})
        self.assertEqual(self.files("Names"), {"notes (2)": b"a file", "notes/deep.dc.html": b"in a folder"})

    def test_names_in_other_scripts(self):
        entries = {"project/デザイン v2.dc.html": b"marked as UTF-8", "project/Caf##.dc.html": b"not marked"}
        made = sample.write_zip(self.tmp / "Names.zip", entries)
        made.write_bytes(made.read_bytes().replace(b"Caf##", "Café".encode("utf-8")))   # UTF-8 without the ZIP's mark for it, as some tools write it
        studio.import_zip(str(made))
        self.assertEqual(self.files("Names"), {"デザイン v2.dc.html": b"marked as UTF-8", "Café.dc.html": b"not marked"})

    def test_two_entries_that_come_to_one_name(self):   # as when a second program adds to a ZIP
        entries = {"project/Café.html": b"marked", "project/Caf##.html": b"not marked", "project/a.css": b"plain", "./project/./a.css": b"dotted"}
        made = sample.write_zip(self.tmp / "Twins.zip", entries)
        made.write_bytes(made.read_bytes().replace(b"Caf##", "Café".encode("utf-8")))
        studio.import_zip(str(made))
        self.assertEqual(sorted(self.files("Twins").values()), sorted(entries.values()))

    # ---- what cannot come in is said, and does not stop the rest

    def three(self, name, spoil):
        """Three projects in one ZIP, the bytes of which `spoil` changes in the second."""
        made = self.tmp / name
        with zipfile.ZipFile(made, "w") as z:   # stored, not packed, so what is in the ZIP can be changed in place
            for title in ("First", "Second", "Third"):
                z.writestr(title + "/project/index.html", "<h1>%s page</h1>" % title)
        made.write_bytes(spoil(made.read_bytes()))
        return made

    @staticmethod
    def lock(data):   # the mark of a file with a password, beside its name in the ZIP's two lists
        data, name = bytearray(data), b"Second/project/index.html"
        for at in (data.index(name) - 24, data.rindex(name) - 38):
            data[at] |= 1
        return bytes(data)

    def test_one_bad_project_does_not_stop_the_others(self):
        for name, spoil, why in (("Damaged", lambda d: d.replace(b"Second page", b"Sec*nd page"), "Bad CRC-32"), ("Locked", self.lock, "password")):
            with self.subTest(name), tempfile.TemporaryDirectory(dir=self.tmp, ignore_cleanup_errors=True) as folder:
                studio.SETTINGS["_projects_dir"] = folder
                r = studio.import_zip(str(self.three(name + ".zip", spoil)))
                self.assertEqual((r["added"], [x["name"] for x in r["failed"]]), (["First", "Third"], ["Second"]))
                self.assertIn(why, r["failed"][0]["why"])
                self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["First", "Third"], "nothing half-imported is left")

    def test_a_file_that_is_not_the_same_on_the_disk(self):
        with mock.patch.object(studio.shutil, "copyfileobj", lambda src, dst: dst.write(src.read()[:-1] + b"?")):
            r = self.bring_in("Poster.zip", sample.POSTER)
        self.assertEqual((r["added"], [x["name"] for x in r.get("failed", [])]), ([], ["Poster"]))
        self.assertEqual(list(studio.projects_dir().iterdir()), [])

    def test_a_download_that_was_cut_off_says_so(self):
        whole = sample.write_zip(self.tmp / "Whole.zip", sample.POSTER).read_bytes()
        (self.tmp / "Part.zip").write_bytes(whole[:len(whole) // 2])
        with self.assertRaisesRegex(studio.StudioError, "cannot be opened.*: Part.zip"):
            studio.import_zip(str(self.tmp / "Part.zip"))

    def test_what_is_called_imported_can_be_opened(self):
        # The path fits while the ZIP is unpacked in a folder with a short name, and may not fit in the project's own.
        files = {"index.html": b"<h1>Long</h1>", "_ds/" + "a-long-name-" * 5 + "/fonts/regular.css": b"font"}
        r = self.bring_in("Long.zip", sample.several({("A project with a long name " * 6).strip(): files}))
        if r["added"]:   # where long paths are allowed
            self.assertEqual(self.files(r["added"][0]), files)
        else:
            self.assertIn("may be too long for Windows", r["failed"][0]["why"])
            self.assertEqual(list(studio.projects_dir().iterdir()), [])

    # ---- what the person reads

    def test_the_report(self):
        self.bring_in("Here.zip", {"Menu/project/index.html": b"here before"})
        made = self.three("Mixed.zip", lambda d: d.replace(b"Second page", b"Sec*nd page"))
        with zipfile.ZipFile(made, "a") as z:
            for entry in ("Menu/project/index.html", "Menu/README.md", "Q1?/project/index.html", "Q1?/project/a:b.css"):
                z.writestr(entry, entry)
        self.assertEqual(studio.import_report(studio.import_zip(str(made))), "\n".join((
            "Imported: First, Third, Q1_.",
            "NOT imported: Second (Bad CRC-32 for file 'Second/project/index.html').",
            "Not imported, because a project of that name is already here (it may be a different one): Menu.",
            "Not imported, because they are in no project: Menu/README.md.",
            "Saved under another name (links in the pages still say the old one): Q1? as Q1_, Q1_/a:b.css as Q1_/a_b.css.")))

    def test_the_command_line(self):
        def run(made):
            return subprocess.run([sys.executable, "-B", str(ROOT / "studio.py"), "--projects", str(self.tmp / "cli"), "--import", str(made)],
                                  capture_output=True, timeout=120)
        r = run(sample.write_zip(self.tmp / "Names.zip", {"star/メモ.md": b"beside", "star/project/index.html": b"x"}))
        self.assertEqual((r.returncode, r.stderr), (0, b""), "a name the console cannot show must not stop the report")
        self.assertIn(b"Imported: star.", r.stdout)
        self.assertEqual(run(self.three("Three.zip", lambda d: d.replace(b"Second page", b"Sec*nd page"))).returncode, 1)
        r = run(sample.write_zip(self.tmp / "Photos.zip", {"beach.txt": b"no design here"}))
        self.assertEqual((r.returncode, r.stdout), (1, b""))
        self.assertIn(b"Nothing was imported. No Claude Design project", r.stderr)

    # ---- entries that are not files of a design

    def test_a_zip_made_again_on_a_mac(self):
        r = self.bring_in("Site.zip", {"project/index.html": b"<h1>Site</h1>", "project/.DS_Store": b"\0",
                                       "__MACOSX/project/._index.html": b"\0\5\x16\7"})
        self.assertEqual((r["added"], list(self.files("Site"))), (["Site"], ["index.html"]))

    def test_no_name_leads_out_of_the_projects_folder(self):
        self.bring_in("Names.zip", {"project/index.html": b"in", "project/../../up.html": b"up", "project/C:/root.html": b"root",
                                    "../../project/top.html": b"top"})
        outside = [p for p in self.tmp.rglob("*.html") if (self.tmp / "projects") not in p.parents]
        self.assertEqual(outside, [])

    # ---- addresses that name another computer (\\computer\share): as soon as a program asks Windows about such a file, Windows calls
    #      that computer and may sign in there with the owner's account

    def asked_of_windows(self, do):
        """What do() returns, and the places on other computers it asks Windows about. They are noted here, and nobody is called."""
        asked, real = [], Path.resolve

        def resolve(path, *a, **k):
            if str(path).startswith(("\\\\", "//")):
                asked.append(str(path))
                return path
            return real(path, *a, **k)
        with mock.patch.object(Path, "resolve", resolve):
            return do(), asked

    def test_no_address_in_a_page_leads_to_another_computer(self):
        import studio_ai
        files = {"ds-base.js": "const base = '//127.0.0.1/s'; for (const p of ['styles.css']) x(p);", "index.html": """<link rel="stylesheet" href="\\\\127.0.0.1\\s\\a.css"><img src="%5C%5C127.0.0.1%5Cs%5Ca.png">
<img src="/\\127.0.0.1/s/a.png"><style>@import "\\\\127.0.0.1\\s\\b.css"; p { background: url('\\\\127.0.0.1\\s\\b.png') }</style><div style="background:url(/etc/a.png)"></div>
<div style="background:url(a\0b.png)"></div><script src="ds-base.js"></script>"""}
        self.bring_in("Addresses.zip", {"project/" + k: v.encode("utf-8") for k, v in files.items()})
        out, asked = self.asked_of_windows(lambda: studio.export_standalone("Addresses", "index.html"))
        self.assertEqual(asked, [])
        self.assertEqual(out, files["index.html"].replace(' src="ds-base.js">', ">\n%s\n" % files["ds-base.js"]), "each of them stays as it was")
        root = studio.project_root("Addresses")
        self.assertEqual(self.asked_of_windows(lambda: studio_ai._inside(root, "\\\\127.0.0.1\\s\\a.png"))[1], [], "nor does what the owner's own model asks for")
        self.assertEqual(studio_ai._inside(root, str(root / "index.html")), root / "index.html", "which may name a file of the project in full")

    def test_no_request_leads_to_another_computer(self):   # any website may ask for the studio's own files
        self.bring_in("Any.zip", {"project/index.html": b"<p>x</p>"})
        server = studio.ThreadingHTTPServer(("127.0.0.1", 0), studio.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        studio.SETTINGS["_port"] = server.server_port

        def status(path):
            c = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            try:
                c.request("GET", path)
                return c.getresponse().status
            finally:
                c.close()
        quiet = io.StringIO()
        for path in ("/app///127.0.0.1/s/a.png", "/app/%5C%5C127.0.0.1%5Cs%5Ca.png", "/app/%255C%255C127.0.0.1%255Cs%255Ca.png", "/app/..///127.0.0.1/s/a.png", "/app/C:/Windows/win.ini", "/p/Any///127.0.0.1/s/a.png"):
            with self.subTest(path), contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                self.assertEqual(self.asked_of_windows(lambda: status(path)), (404, []))
                self.assertEqual(status("/app/studio.css"), 200)

    def test_a_file_stored_twice_is_its_newest_copy(self):
        with warnings.catch_warnings(), zipfile.ZipFile(self.tmp / "Twice.zip", "w") as z:
            warnings.simplefilter("ignore", UserWarning)
            for text in ("old", "new"):
                z.writestr("project/index.html", text)
        studio.import_zip(str(self.tmp / "Twice.zip"))
        self.assertEqual(self.files("Twice"), {"index.html": b"new"})


# ---- what the studio does with the files of a page: the single-file export, a page that is not UTF-8, a renamed page

import base64  # noqa: E402 - the imports of the tests below
import json  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402
import time  # noqa: E402
import zlib  # noqa: E402
from html.parser import HTMLParser  # noqa: E402

import studio_ai  # noqa: E402
import studio_text  # noqa: E402


def png(rgb):
    """A small made-up picture."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00" + bytes(rgb) * 4) * 4)) + chunk(b"IEND", b""))


class Tags(HTMLParser):
    """The start tags of a page as a browser reads them: .of("link") is a list of {attribute: value} (None: no value)."""
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def of(self, tag):
        return [a for t, a in self.tags if t == tag]


def data_of(address):
    """What a data: address holds."""
    return base64.b64decode(address.split("base64,", 1)[1])


META = '<meta charset="%s">\n'
BODY = ('<!doctype html>\n<html lang="fr">\n<head>\n%s<title>Café</title>\n</head>\n<body>\n<h1>Crème brûlée</h1>\n'
        '<p>Prix : 5 € — « naïve », “quotes”, œuvre.</p>\n<!-- end -->\n</body>\n</html>\n')
JAPANESE = '<!doctype html>\n<html>\n<head>\n<meta charset="Shift_JIS">\n<title>日本語</title>\n</head>\n<body>\n<h1>こんにちは</h1>\n<!-- end -->\n</body>\n</html>\n'
# A page in each encoding the studio meets, and with Windows line ends: name -> (its bytes, its codec, its byte order mark, its line end)
PAGES = {
    "utf8.html": ((BODY % (META % "utf-8")).encode("utf-8"), "utf-8", b"", "\n"),
    "utf8-crlf.html": ((BODY % (META % "utf-8")).replace("\n", "\r\n").encode("utf-8"), "utf-8", b"", "\r\n"),
    "bom.html": (b"\xef\xbb\xbf" + (BODY % (META % "utf-8")).encode("utf-8"), "utf-8", b"\xef\xbb\xbf", "\n"),
    "windows-1252.html": ((BODY % (META % "windows-1252")).encode("cp1252"), "cp1252", b"", "\n"),
    "windows-1252-crlf.html": ((BODY % (META % "windows-1252")).replace("\n", "\r\n").encode("cp1252"), "cp1252", b"", "\r\n"),
    "windows-1252-unsaid.html": ((BODY % "").encode("cp1252"), "cp1252", b"", "\n"),   # says nothing of its encoding, as a page from Notepad
    "utf16-le.html": (b"\xff\xfe" + (BODY % "").encode("utf-16-le"), "utf-16-le", b"\xff\xfe", "\n"),
    "utf16-be.html": (b"\xfe\xff" + (BODY % "").encode("utf-16-be"), "utf-16-be", b"\xfe\xff", "\n"),
    "shift-jis.html": (JAPANESE.encode("shift_jis"), "shift_jis", b"", "\n"),
}
BYTES = {name: page[0] for name, page in PAGES.items()}
FRENCH = [name for name in PAGES if name != "shift-jis.html"]


def changed(name, old, new):
    """The page `name` with one thing in it changed, as a careful tool leaves it: the same encoding, mark and line ends."""
    data, codec, mark, _ = PAGES[name]
    return mark + data[len(mark):].decode(codec).replace(old, new).encode(codec)


class Files(unittest.TestCase):
    setUp = Archives.setUp
    files = Archives.files
    bring_in = Archives.bring_in

    def project(self, files, name="Demo"):
        root = studio.projects_dir() / name
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return root

    # ---- the single-file export: a picture in a style attribute

    def test_a_picture_in_a_style_attribute_keeps_the_styles_after_it(self):
        photo, tile, logo = png((200, 30, 30)), png((30, 30, 200)), b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>'
        self.project({"photo.png": photo, "tile.png": tile, "logo.svg": logo, "index.html": """<!doctype html><html><head><meta charset="utf-8"></head><body>
<div id="a" style="background-image: url('photo.png'); color: red; width: 100px"></div>
<div id="b" style='background-image: url("photo.png"); color: blue'></div>
<div id="c" style="background-image: url(&quot;photo.png&quot;); color: green"></div>
<div id="d" style="background-image: url(photo.png); color: orange"></div>
<div id="e" style="background: url(photo.png), url('tile.png') no-repeat; color: purple"></div>
<div id="f" style="background: url(logo.svg); color: navy"></div>
<div id="g" style="color: teal; background: url( 'photo.png' )"></div>
</body></html>"""})
        names = {photo: "photo", tile: "tile", logo: "logo"}
        found = {}
        for a in Tags(studio.export_standalone("Demo", "index.html")).of("div"):
            self.assertEqual(sorted(a), ["id", "style"], "what follows the picture is not left over as attributes of the tag")
            found[a["id"]] = re.sub(r"url\((data:[^)]*)\)", lambda m: "url(%s)" % names[data_of(m.group(1))], a["style"])
        self.assertEqual(found, {
            "a": "background-image: url(photo); color: red; width: 100px", "b": "background-image: url(photo); color: blue",
            "c": "background-image: url(photo); color: green", "d": "background-image: url(photo); color: orange",
            "e": "background: url(photo), url(tile) no-repeat; color: purple", "f": "background: url(logo); color: navy",
            "g": "color: teal; background: url(photo)"})

    def test_an_address_that_is_not_a_file_of_the_project_stays_as_it_was(self):
        page = """<!doctype html><html><head><meta charset="utf-8"><style>.x { background: url(missing.png); fill: url(#a) }</style></head><body>
<div style="background: url('missing.png'); color: teal"></div>
<div style="background: url(https://example.com/x.png)"></div>
<div style="background: url(data:image/gif;base64,R0lGODlhAQABAAAAACw=)"></div>
<svg><rect fill="url(#a)" style="fill: url(#a); stroke: red"/></svg>
<script>var s = "url('missing.png')";</script></body></html>"""
        self.project({"index.html": page})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), page)

    def test_a_script_keeps_what_its_tag_says(self):
        self.project({"a & b.js": "var a = '</script>';", "c.js": "var c;", "index.html": """<script type="text/babel" data-x="a > b" src="a &amp; b.js" data-src="c.js"></script><script src=c.js nomodule></script>
<script data-src="c.js"></script><script src="https://example.com/c.js"></script><script src="gone.js">not here</script><script src="c.js">not run</script><script>not a file</script>"""})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), """<script type="text/babel" data-x="a > b" data-src="c.js">\nvar a = '<\\/script>';\n</script><script nomodule>\nvar c;\n</script>
<script data-src="c.js"></script><script src="https://example.com/c.js"></script><script src="gone.js">not here</script><script>\nvar c;\n</script><script>not a file</script>""")

    def test_a_script_that_waits_for_the_page_still_waits(self):   # one without an address of its own runs at once, before the page is there
        self.project({"app.js": """var a = 'url("photo.png")', b = '<img src="photo.png"><link rel="stylesheet" href="x.css">', c = "<img src=\\"photo.png\\">"; // é""", "x.css": "/* x */", "photo.png": png((1, 2, 3)), "index.html": """<script integrity="sha384-x" defer src="app.js" id="s"></script><script src=app.js ASYNC></script>
<script src="app.js" onload="ready()"></script><script type="module" defer src="app.js"></script>"""})
        out = studio.export_standalone("Demo", "index.html")
        first, second, third, module = Tags(out).of("script")
        self.assertEqual((sorted(first), sorted(second), third["onload"]), (["defer", "id", "src"], ["async", "src"], "ready()"))
        for a in (first, second, third):
            self.assertRegex(data_of(a["src"]).decode("utf-8"), (
                r"""^var a = 'url\(data:image/png;base64,[A-Za-z0-9+/=]+\)', b = '<img src="data:image/png;base64,[A-Za-z0-9+/=]+"><link rel="stylesheet" href="data:text/css;charset=utf-8;base64,LyogeCAqLw==">', c = "<img src=\\"data:image/png;base64,[A-Za-z0-9+/=]+\\">"; // é$"""))
        self.assertIn('<script type="module" defer>\nvar a = ', out, "a module waits by itself")

    def test_a_page_that_allows_no_file_in_an_address(self):   # its script would not run at all: better too early than never
        rule = """<meta http-equiv="Content-Security-Policy" content="script-src 'self' 'unsafe-inline'">"""
        self.project({"app.js": "var a;", "x.css": "/* x */", "index.html": rule + """<script defer src="app.js"></script><link rel="stylesheet" href="x.css" media="print" onload="this.media='all'">"""})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), rule + """<script defer>\nvar a;\n</script><style media="print">\n/* x */\n</style>""")

    def test_a_script_does_not_swallow_the_page(self):   # its own words can keep a browser from seeing where it ends
        self.project({"a.js": "var a = '<!--', b = '<script>', c = '</SCRIPT>';", "b.js": "var a = '<!--<script>-->', b = '<!--';", "index.html": """<script src="a.js"></script><script src="b.js"></script>"""})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), """<script>\nvar a = '\\x3c!--', b = '<script>', c = '<\\/SCRIPT>';\n</script><script>\nvar a = '<!--<script>-->', b = '<!--';\n</script>""")

    def test_a_script_that_is_commented_out_stays_as_it_is(self):   # a "-->" in its file would end the comment, and the rest of it show in the page
        page = """<!--[if IE]><script src="old.js"></script><![endif]--><!-- <script src="old.js"></script> --><!--><script src="new.js"></script><!-- and so on -->
<script>var s = "<!--";</script><script src="new.js"></script><script src="new.js">"""
        self.project({"old.js": "while (n --> 0) {}", "new.js": "var n;", "index.html": page})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), page.replace('<script src="new.js"></script>', "<script>\nvar n;\n</script>"))

    def test_what_only_looks_like_a_comment_hides_no_script(self):
        page = """<a title="<!--">x</a><title>Use <!-- so</title><textarea><!-- </textarea><style>/* <!-- */</style><svg><title/></svg><p>1 <b "x</p>
<script src="new.js"></script><p title=">"></p><!-- the end --><script src="new.js"></script>"""
        self.project({"new.js": "var n;", "index.html": page})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), page.replace('<script src="new.js"></script>', "<script>\nvar n;\n</script>"))
        for piece in ("<!-- ", '<a title="<!--">', "<title>", '<b "'):   # a page that never closes them must not take minutes
            self.project({"index.html": piece * 20000})
            began = time.monotonic()
            studio.export_standalone("Demo", "index.html")
            self.assertLess(time.monotonic() - began, 5, piece)

    def test_a_tag_is_read_as_a_browser_reads_it(self):   # a quote too many, no space between two attributes, an element of one's own
        self.project({"photo.png": png((1, 2, 3)), "new.js": "var n;", "x.css": "/* x */", "index.html": """<link rel="stylesheet" href="x.css""><link rel="stylesheet"href="x.css"><title-bar>a</title-bar><style-guide></style-guide><video-card src="photo.png"></video-card>
<script type="module"src="new.js""></script><script src="new.js" src="gone.js"></script><img alt="27" screen" src="photo.png" title="a src=photo.png"><img alt=it's src=photo.png?v=1.2><image-slot src="photo.png"></image-slot>
<p title="src=photo.png" data-a="<script src='new.js'></script>">b</p>"""})
        out = re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "(photo)", studio.export_standalone("Demo", "index.html"))
        self.assertEqual(out, """<style>\n/* x */\n</style><style>\n/* x */\n</style><title-bar>a</title-bar><style-guide></style-guide><video-card src="photo.png"></video-card>
<script type="module"">\nvar n;\n</script><script>\nvar n;\n</script><img alt="27" screen" src="(photo)" title="a src=photo.png"><img alt=it's src=(photo)><image-slot src="(photo)"></image-slot>
<p title="src=photo.png" data-a="<script src='new.js'></script>">b</p>""")

    def test_a_tag_that_a_script_puts_together_stays_so(self):   # its own quotes have a backslash there, the others are the script's
        page = r"""<script>var a = "<img src=\"" + u + "\" alt=\"x\">", b = '<link rel=\'stylesheet\' href=\'' + u + '\'>', c = "<img alt=\"" + n + "\" src=\"photo.png\">";</script><img src="photo.png" alt='a \"b\"'>"""
        self.project({"photo.png": png((1, 2, 3)), "index.html": page})
        out = studio.export_standalone("Demo", "index.html")
        self.assertEqual((re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "photo.png", out), out.count("data:image")), (page, 2))

    def test_a_picture_in_a_script_is_still_a_string(self):   # a quote of its own in it would end the string
        self.project({"photo.png": png((1, 2, 3)), "index.html": """<script>var a = "url('photo.png')", b = 'url("photo.png")';</script>"""})
        out = studio.export_standalone("Demo", "index.html")
        self.assertRegex(out, r"""^<script>var a = "url\(data:image/png;base64,[A-Za-z0-9+/=]+\)", b = 'url\(data:image/png;base64,[A-Za-z0-9+/=]+\)';</script>$""")

    def test_pictures_in_srcset_come_in_too(self):
        photo, tile = png((200, 30, 30)), png((30, 30, 200))
        self.project({"photo.png": photo, "tile.png": tile, "index.html": """<picture><source srcset="photo.png 1x, tile.png 2x" type="image/png">
<img src="photo.png" srcset="photo.png 1x,tile.png 2x, missing.png 3x" alt=""><img srcset="tile.png, photo.png 2x"></picture>"""})
        page = Tags(studio.export_standalone("Demo", "index.html"))
        names = {photo: "photo", tile: "tile"}
        shown = [re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", lambda m: names[data_of(m.group(0))], a["srcset"]) for a in page.of("source") + page.of("img")]
        self.assertEqual(shown, ["photo 1x, tile 2x", "photo 1x,tile 2x, missing.png 3x", "tile, photo 2x"])
        self.assertEqual(data_of(page.of("img")[0]["src"]), photo)

    # ---- the single-file export: a style sheet keeps what its link said

    def test_a_style_sheet_keeps_what_its_link_said(self):
        self.project({"always.css": "/* always */ p { margin: 0 }", "print.css": "/* print */ p { color: #000 }", "narrow.css": "/* narrow */ p { zoom: 2 }",
                      "off.css": "/* off */ p { outline: 3px solid red }", "dark.css": "/* dark */ body { background: #000 }", "index.html": """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="always.css">
<link rel="stylesheet" href="print.css" media="print" id="paper" class="sheet" title="Paper">
<link rel='stylesheet' href='narrow.css' media='(max-width: 600px)'>
<link rel="stylesheet" href="off.css" disabled integrity="sha384-abc">
<link rel="alternate stylesheet" href="dark.css" title="Dark">
</head><body></body></html>"""})
        out = studio.export_standalone("Demo", "index.html")
        page = Tags(out)
        self.assertEqual(page.of("style"), [{}, {"id": "paper", "class": "sheet", "media": "print", "title": "Paper"}, {"media": "(max-width: 600px)"}])
        self.assertEqual([re.sub(r"\s+", " ", x).strip() for x in re.findall(r"<style[^>]*>(.*?)</style>", out, re.S)],
                         ["/* always */ p { margin: 0 }", "/* print */ p { color: #000 }", "/* narrow */ p { zoom: 2 }"])
        off, dark = page.of("link")   # a sheet that is off, or an alternate, can only stay a link: a <style> is always on
        self.assertEqual((off["rel"], "disabled" in off, "integrity" in off), ("stylesheet", True, False), "the checksum of a file it is no longer")
        self.assertEqual((dark["rel"], dark["title"], "disabled" in dark), ("alternate stylesheet", "Dark", False))
        self.assertEqual((data_of(off["href"]), data_of(dark["href"])), (b"/* off */ p { outline: 3px solid red }", b"/* dark */ body { background: #000 }"))

    def test_an_imported_sheet_keeps_its_media_too(self):
        self.project({"base.css": "/* base */", "print.css": "/* print */", "narrow.css": "/* narrow */", "layered.css": "/* layered */", "site.css": (
            "@import url(base.css);\n@import url('print.css') print;\n@import \"narrow.css\" screen and (max-width: 600px);\nbody { margin: 0 }"),
            "layers.css": "@import url(base.css);\n@import url(layered.css) layer(site);\n@import url(print.css) print;\np { margin: 0 }",
            "web.css": "@import url(base.css);\n@import url(fonts.css) screen;\n@import url(print.css) print;", "fonts.css": "@import url(https://example.com/f.css); /* fonts */",
            "index.html": '<link rel="stylesheet" href="site.css">', "layers.html": '<link rel="stylesheet" href="layers.css">', "web.html": '<link rel="stylesheet" href="web.css">'})
        self.assertEqual(self.sheet("index.html"), "/* base */ @media print { /* print */ } @media screen and (max-width: 600px) { /* narrow */ } body { margin: 0 }")
        # One for a layer can only stay an import, and a browser wants every import before the first rule. So the one ahead of it stays one too.
        self.assertEqual(self.sheet("layers.html"), "@import url(/* base */); @import url(/* layered */) layer(site); @media print { /* print */ } p { margin: 0 }")
        self.assertEqual(self.sheet("web.html"), "@import url(/* base */); @import url(@import url(https://example.com/f.css); /* fonts */) screen; @media print { /* print */ }", "nor can one that imports a sheet on the web")

    def sheet(self, page):
        """The text of the export's only <style>, with the sheets that stayed imports written out."""
        css = re.search(r"<style>(.*?)</style>", studio.export_standalone("Demo", page), re.S).group(1)
        return re.sub(r"\s+", " ", re.sub(r"url\((data:text/css;[^)]*)\)", lambda m: "url(%s)" % data_of(m.group(1)).decode("utf-8"), css)).strip()

    def test_a_sheet_comes_in_again_where_it_is_imported_again(self):   # the last rule counts, so a browser takes it there too
        self.project({"t.css": "/* t */", "p.css": "@import url(t.css); /* p */", "main.css": "@import url(t.css); /* main */", "loop.css": "@import url(back.css); /* loop */",
                      "back.css": "@import url(loop.css); /* back */", "twice.css": "@import url(t.css) print; @import url(t.css) screen; @import url(t.css) print;", "index.html": (
            '<link rel="stylesheet" href="p.css" media="print"><link rel="stylesheet" href="main.css" disabled><link rel="stylesheet" href="main.css"><link rel="stylesheet" href="main.css">'
            '<link rel="stylesheet" href="loop.css"><link rel="stylesheet" href="twice.css">')})
        out = studio.export_standalone("Demo", "index.html")
        self.assertEqual([re.sub(r"\s+", " ", x).strip() for x in re.findall(r"<style[^>]*>(.*?)</style>", out, re.S)],
                         ["/* t */ /* p */", "/* t */ /* main */", "/* t */ /* main */", "/* back */ /* loop */", "@media print { /* t */ } @media screen { /* t */ } @media print { /* t */ }"])
        self.assertEqual(re.sub(r"\s+", " ", data_of(Tags(out).of("link")[0]["href"]).decode("utf-8")), "/* t */ /* main */", "a sheet that is off has all it needs in itself")

    def test_the_fonts_of_a_sheet_that_is_imported_again_come_once(self):   # they are most of a file's size
        self.project({"f.woff2": b"a font", "tokens.css": "@font-face { font-family: F; src: url(f.woff2) } /* tokens */", "dark.css": "/* dark */", "button.css": "@import url(tokens.css); /* button */",
                      "index.html": "<link rel=stylesheet href=styles.css disabled><link rel=stylesheet href=button.css media=print><link rel=stylesheet href=styles.css>", "styles.css": "@import 'tokens.css' print; @import 'tokens.css'; @import 'dark.css'; @import 'button.css';"})
        out = re.sub(r"\s+", " ", studio.export_standalone("Demo", "index.html"))
        self.assertRegex(out[out.rindex("<style"):], r"^<style> @media print \{ @font-face \{[^}]*\} /\* tokens \*/ \}\s?@font-face \{[^}]*base64,YSBmb250\) \}\s?/\* tokens \*/\s?/\* dark \*/\s*/\* tokens \*/\s*/\* button \*/ </style>$")

    def test_sheets_that_import_each_other_in_every_way_come_to_an_end(self):   # 2 to the power of 24 ways here
        sheets = {"%s%d.css" % (n, i): "@import url(a%d.css); @import url(b%d.css); /* %s%d */" % (i - 1, i - 1, n, i) for n in "ab" for i in range(1, 25)}
        self.project(dict(sheets, **{"a0.css": "/* the last */", "b0.css": "/* b0 */", "index.html": "<link rel=stylesheet href=a24.css>"}))
        self.assertEqual(studio.export_standalone("Demo", "index.html").count("/* the last */"), 20)

    def test_a_sheet_that_a_script_switches_on_stays_a_link(self):   # a common way to load a sheet without waiting for it
        self.project({"a.css": "/* a */", "index.html": """<link rel="stylesheet" href="a.css" media="print" onload="this.media='all'"><link rel="preload" as="style" href='a.css' onload="this.rel='stylesheet'">
<link rel="preload" as="font" href="a.css" onload="x()">"""})
        first, second, font = Tags(studio.export_standalone("Demo", "index.html")).of("link")
        self.assertEqual((first["media"], first["onload"], data_of(first["href"])), ("print", "this.media='all'", b"/* a */"))
        self.assertEqual((second["rel"], second["onload"], data_of(second["href"])), ("preload", "this.rel='stylesheet'", b"/* a */"))
        self.assertEqual(font["href"], "a.css")

    def test_a_link_in_a_scripts_string_stays_in_it(self):   # a <style> with its lines would end the string, and the script with it
        self.project({"x.css": "/* x */", "app.js": """var a = '<link rel="stylesheet" href="x.css">';""", "index.html": """<script src="app.js"></script><script>var b = "<link rel=stylesheet href=x.css>", c = `<link rel='stylesheet' href='x.css'>`, d = "<link rel=\\"stylesheet\\" href=\\"x.css\\">";</script>
<link rel=stylesheet href=x.css>"""})
        out = studio.export_standalone("Demo", "index.html")
        address = r"data:text/css;charset=utf-8;base64,LyogeCAqLw=="
        self.assertEqual(out, """<script>\nvar a = '<link rel="stylesheet" href="%s">';\n</script><script>var b = "<link rel=stylesheet href=%s>", c = `<link rel='stylesheet' href='%s'>`, d = "<link rel=\\"stylesheet\\" href=\\"%s\\">";</script>
<style>\n/* x */\n</style>""" % ((address,) * 4))

    def test_what_a_style_of_the_page_imports_comes_in(self):
        self.project({"css/site.css": "@import 'in.css'; p { background: url(../a.png) }", "css/in.css": "/* in */", "a.png": png((1, 2, 3)), "index.html": (
            "<style>@import url(css/site.css) screen;\n@import 'gone.css';\np { margin: 0 }</style>\n<script>var s = \"<style>@import url(css/in.css);<\\/style>\";</script>\n<style>p { zoom: 1 }</style>")})
        out = studio.export_standalone("Demo", "index.html")
        first = re.search(r"@import url\((data:text/css;[^)]*)\) screen;\n@import 'gone\.css';\np \{ margin: 0 \}</style>", out)
        self.assertRegex(data_of(first.group(1)).decode("utf-8"), r"^/\* in \*/ p \{ background: url\(data:image/png;base64,[A-Za-z0-9+/=]+\) \}$")
        self.assertRegex(out, r"""<script>var s = "<style>@import url\(data:text/css;[^)"'\n]*\);<\\/style>";</script>""", "a script's string stays one")
        self.assertTrue(out.endswith("<style>p { zoom: 1 }</style>"))

    def test_an_import_further_down_or_in_a_comment_is_none(self):   # nor is it one to a browser
        self.project({"b.css": "/* b */", "a.css": "/* @import 'b.css'; */ p { margin: 0 } @import 'b.css';", "index.html": '<link rel="stylesheet" href="a.css">'})
        self.assertEqual(self.sheet("index.html"), "/* @import 'b.css'; */ p { margin: 0 } @import 'b.css';")

    def test_the_end_of_a_style_in_a_sheet_does_not_end_it(self):
        self.project({"a.css": "/* </style> */ p { margin: 0 }", "index.html": '<link rel="stylesheet" href="a.css"><p>x</p>'})
        self.assertEqual(studio.export_standalone("Demo", "index.html"), "<style>\n/* <\\/style> */ p { margin: 0 }\n</style><p>x</p>")

    def test_pictures_sounds_and_films_a_tag_names_come_in(self):
        a, b, film = png((1, 2, 3)), png((4, 5, 6)), b"film"
        self.project({"a.png": a, "b & c's.png": b, "v.mp4": film, "s.svg": "<svg/>", "index.html": """<body background="a.png"><video src="v.mp4" poster='a.png'></video><audio src=v.mp4></audio>
<img data-src="a.png" src="b &amp; c's.png" alt="a > b"><img src="s.svg#one"><table background="a.png"><tr><td data-href="a.png"></td></tr></table><a href="a.png">x</a>
<div style="background: url(s.svg#two)"></div><img src="{{ a }}.png"><script>var t = "<img src='a.png'>" + '<img src="' + name + '">';</script>"""})
        out = studio.export_standalone("Demo", "index.html")
        page, video = Tags(out), Tags(out).of("video")[0]
        first, second, late = page.of("img")[:3]
        self.assertEqual([data_of(x) for x in (page.of("body")[0]["background"], video["src"], video["poster"], page.of("audio")[0]["src"], first["data-src"], first["src"], page.of("table")[0]["background"])],
                         [a, film, a, film, a, b, a])
        self.assertTrue(second["src"].endswith("#one") and data_of(second["src"][:-4]) == b"<svg/>", second["src"])
        self.assertRegex(page.of("div")[0]["style"], r"^background: url\(data:image/svg\+xml;base64,[A-Za-z0-9+/=]+#two\)$")
        self.assertEqual((late["src"], page.of("td")[0]["data-href"], page.of("a")[0]["href"]), ("{{ a }}.png", "a.png", "a.png"), "a template, a note of the page's own, and a link to another file stay")
        self.assertRegex(out, r"""var t = "<img src='data:image/png;base64,[A-Za-z0-9+/=]+'>" \+ '<img src="' \+ name \+ '">';""")

    # ---- how the encoding of a file is found

    def test_the_rule_for_an_encoding(self):
        for what, data, label in (
                ("a byte order mark", b"\xef\xbb\xbf<p>caf\xc3\xa9</p>", "utf-8"), ("a mark of UTF-16", b"\xff\xfe<\x00p\x00>\x00\xe9\x00", "utf-16le"),
                ("letters that are valid UTF-8", "<p>café</p>".encode("utf-8"), "utf-8"),
                ("valid UTF-8 beats a stale line that names another", '<meta charset="windows-1252"><p>café</p>'.encode("utf-8"), "utf-8"),
                ("a plain page that names its encoding", b'<meta charset="windows-1252"><p>caf</p>', "windows-1252"),
                ("a plain page that names none", b"<p>cafe</p>", "utf-8"),
                ("not UTF-8, and says UTF-8 anyway", '<meta charset="utf-8"><p>café</p>'.encode("cp1252"), "utf-8"),
                ("a mark of UTF-8, and one letter that is not", b"\xef\xbb\xbf<p>caf\xe9</p>", "utf-8"),
                ("mostly UTF-8", "<p>café, thé</p>".encode("utf-8") + b"\xe9", "utf-8"),
                ("no more UTF-8 than not", "<p>café</p>".encode("utf-8") + b"\xe9", "windows-1252"),
                ("not UTF-8, and says nothing", "<p>café</p>".encode("cp1252"), "windows-1252"),
                ("an encoding it names", '<meta charset="shift_jis"><p>日本語</p>'.encode("shift_jis"), "shift_jis"),
                ("a letter that only the bigger encoding has", '<meta charset="gb2312"><p>你好镕</p>'.encode("gbk"), "gb2312"),
                ("an http-equiv line", b'<meta http-equiv="Content-Type" content="text/html; charset=iso-8859-2"><p>\xe8</p>', "iso-8859-2"),
                ("a style sheet's @charset", b'@charset "windows-1251";\n.a::after { content: "\xcf" }', "windows-1251"),
                ("a name it does not know", b'<meta charset="made-up"><p>caf\xe9</p>', "windows-1252"),
                ("a name that is not a text encoding", b'<meta charset="base64"><p>caf\xe9</p>', "windows-1252"),
                ("the five bytes windows-1252 leaves open", b"<p>caf\xe9 \x81</p>", "windows-1252")):
            with self.subTest(what):
                self.assertEqual(studio_text.sniff(data)[1].label, label)

    def test_what_is_read_comes_back_as_it_was(self):
        samples = [b"", b"x", b"\xff", b"\xef\xbb\xbf", b"\xff\xfe", b"\xff\xfe\x00", b"a\r\nb\r\nc", b"a\nb\r\n", b"a\rb\r", b"\x00\x01\xc3", "naïve ✓".encode("utf-8"),
                   b"<meta charset=windows-1252>\xe9\r\n\xe8", "あ".encode("shift_jis") * 3, b"\x81\x8d\x8f\x90\x9d", bytes(range(256)), b"\xef\xbb\xbf\xe9", b"\xc3\xa9\xc3\xa9\xe9",
                   b"<meta charset=utf-8>\xff", b"<meta charset=gbk>\xe9\x46\x80"] + [bytes([i]) for i in range(256)] + list(BYTES.values())
        for data in samples:
            with self.subTest(data[:24]):
                text, layout = studio_text.decode(data)
                raw = studio_text.sniff(data)[0]
                ends = [n for n in (raw.count("\r\n"), raw.count("\n") - raw.count("\r\n"), raw.count("\r") - raw.count("\r\n")) if n]
                if len(ends) <= 1 and not layout.strays:   # one kind of line end: the bytes come back as they were
                    self.assertEqual(studio_text.encode(text, layout), data)
                self.assertEqual(studio_text.decode(studio_text.encode(text, layout))[0], text)   # mixed ones: the same text

    def test_a_browsers_windows_1252(self):   # Python's has no place for five bytes; one of them made every curly quote and euro sign of the page unreadable
        root = self.project({"w.html": b"<p>\x935 \x80\x94 \x81</p>"})
        self.assertEqual(studio.read_text(root / "w.html"), "<p>“5 €” \x81</p>")
        self.assertNotIn("notice", studio.save_file("Demo", "w.html", "<p>“6 €” \x81 €</p>", "Edit"))
        self.assertEqual((root / "w.html").read_bytes(), b"<p>\x936 \x80\x94 \x81 \x80</p>")

    def test_a_utf8_page_with_a_few_letters_of_another_encoding(self):
        old = ('<meta charset="utf-8">\r\n<p>Crème brûlée — 5 €</p>\r\n').encode("utf-8") + "<p>Thé, café</p>\r\n".encode("cp1252")
        root = self.project({"mixed.html": old, "one.css": 'p::after { content: "é → ✓" } /* \xb7'.encode("utf-8")[:-2] + b"\xb7 */"})
        text = studio.read_text(root / "mixed.html")
        self.assertEqual(text, '<meta charset="utf-8">\n<p>Crème brûlée — 5 €</p>\n<p>Thé, café</p>\n', "every letter can be read, and none of the others is spoiled")
        self.assertTrue(studio.save_file("Demo", "mixed.html", text, "Same").get("unchanged"))
        self.assertEqual((root / "mixed.html").read_bytes(), old, "looking at it changes nothing")
        kind, sent = studio_text.served("text/html; charset=utf-8", old)
        self.assertEqual((kind, sent), ("text/html; charset=utf-8", text.replace("\n", "\r\n").encode("utf-8")), "the page is shown as the editor has it")
        self.assertEqual(studio_text.served("image/png", old), ("image/png", old))
        studio_ai._stamp_html(root / "mixed.html", {"engine": "claude-code", "model": "m", "action": "edited", "time": 0, "chat": ""})
        self.assertEqual((root / "mixed.html").read_bytes(), old, "the made-by line waits")
        r = studio.save_file("Demo", "mixed.html", text.replace("5 €", "6 €"), "Edit")
        self.assertEqual((root / "mixed.html").read_bytes(), text.replace("5 €", "6 €").replace("\n", "\r\n").encode("utf-8"))
        self.assertEqual(r["notice"], "mixed.html should be UTF-8, but 2 letters in it were not. The studio read them as Western European ones (windows-1252) and saved "
                                      "the whole file as UTF-8. If they look wrong, Undo brings the old file back.")
        self.assertNotIn("notice", studio.save_file("Demo", "mixed.html", text, "Edit"), "it is said once")
        studio.undo("Demo", "mixed.html")
        studio.undo("Demo", "mixed.html")
        self.assertEqual((root / "mixed.html").read_bytes(), old)
        self.assertEqual(studio.save_file("Demo", "one.css", studio.read_text(root / "one.css") + "\n", "Edit")["notice"],
                         "one.css should be UTF-8, but 1 letter in it was not. The studio read it as a Western European one (windows-1252) and saved the whole file as UTF-8. "
                         "If it looks wrong, Undo brings the old file back.")

    def test_letters_and_lone_bytes_are_counted_one_by_one(self):   # what the module leaves to Python's decoder, by hand
        one = re.compile(rb"([\xc2-\xdf][\x80-\xbf]|\xe0[\xa0-\xbf][\x80-\xbf]|[\xe1-\xec\xee\xef][\x80-\xbf]{2}|\xed[\x80-\x9f][\x80-\xbf]|"
                         rb"\xf0[\x90-\xbf][\x80-\xbf]{2}|[\xf1-\xf3][\x80-\xbf]{3}|\xf4[\x80-\x8f][\x80-\xbf]{2})|[\x80-\xff]")
        parts, rnd = [p.encode("utf-8") for p in "aé€\ufffd\U0001f600"] + [b"\xe9", b"\x80", b"\xe2\x82", b"\xf0\x9f\x98", b"\xed\xa0\x80", b"\xc0\xaf", b"\x81"], random.Random(7)
        for _ in range(500):
            data = b"".join(rnd.choice(parts) for _ in range(rnd.randrange(12)))
            found = [m.group(1) for m in one.finditer(data)]
            self.assertEqual(studio_text._mix(data), (len(found) - found.count(None), found.count(None)), data)
            by_hand = one.sub(lambda m: m.group(1) or m.group(0).decode("cp1252", "studio-unused").encode("utf-8"), data).decode("utf-8")
            self.assertEqual(data.decode("utf-8", "studio-stray"), by_hand, data)

    def test_a_page_in_plain_english_that_names_an_encoding_of_its_own(self):   # its first other letter makes it UTF-8, whatever it says
        for name in ("iso-2022-jp", "utf-16", "hz-gb-2312"):
            was = '<meta charset="%s"><p>%%s</p>' % name
            self.assertEqual(studio_text.to_bytes(was % "café 日", (was % "plain").encode("ascii")), ('<meta charset="utf-8"><p>café 日</p>'.encode("utf-8"), ""))
            self.assertEqual(studio_text.to_bytes(was % "still plain", (was % "plain").encode("ascii")), ((was % "still plain").encode("ascii"), ""))

    def test_letters_that_would_be_read_as_others_make_the_page_utf8(self):   # these two are DF 85 in windows-1252, which is also one letter in UTF-8
        page = '<meta charset="windows-1252"><p>Stra%s</p>'
        data, told = studio_text.to_bytes(page % "ß…", (page % "ß").encode("cp1252"), "s.html")
        self.assertEqual(data.decode("utf-8"), page.replace("windows-1252", "utf-8") % "ß…")
        self.assertEqual(told, "s.html was saved in windows-1252, where its new letters would be read as others. So that no letter is lost, it is now saved as UTF-8 "
                               "(the line in it that names the encoding says so too). Undo brings the old file back.")

    def test_the_line_that_names_the_encoding_changes_with_it(self):
        for before, after in (('<meta charset="windows-1252"><p>x</p>', '<meta charset="utf-8"><p>x</p>'), ("<meta charset=ISO-8859-2>", "<meta charset=utf-8>"),
                              ('<meta http-equiv="Content-Type" content="text/html; charset=shift_jis">', '<meta http-equiv="Content-Type" content="text/html; charset=utf-8">'),
                              ('<?xml version="1.0" encoding="iso-8859-1"?><svg/>', '<?xml version="1.0" encoding="utf-8"?><svg/>'), ('@charset "windows-1251";\na{}', '@charset "utf-8";\na{}'),
                              ('<meta charset="UTF-8">', '<meta charset="UTF-8">'), ("<p>names none</p>", "<p>names none</p>"), ("<p>a</p><meta charset=latin1>", "<p>a</p><meta charset=utf-8>")):
            with self.subTest(before):
                self.assertEqual(studio_text.declare(before), after)
        self.assertEqual(studio_text.declare("x" * 5000 + '<meta charset="latin1">'), "x" * 5000 + '<meta charset="latin1">', "only the first 4 KB of a file say what it is in")

    # ---- a page that is not saved as UTF-8: reading, a change by hand, undo

    def test_every_page_is_read_as_its_letters(self):
        root = self.project(BYTES)
        for name in PAGES:
            with self.subTest(name):
                text = studio.read_text(root / name)
                self.assertNotIn("\ufffd", text)
                self.assertNotIn("\r", text)
                self.assertIn("<!-- end -->", text)
        for name in FRENCH:
            self.assertIn("Crème brûlée", studio.read_text(root / name))
            self.assertIn("5 € — « naïve », “quotes”, œuvre.", studio.read_text(root / name))
        self.assertIn("<h1>こんにちは</h1>", studio.read_text(root / "shift-jis.html"))

    def test_a_change_by_hand_keeps_the_encoding_and_the_line_ends(self):
        root = self.project(BYTES)
        for name, data in BYTES.items():
            with self.subTest(name):
                text = studio.read_text(root / name)
                studio.save_file("Demo", name, text.replace("<!-- end -->", "<!-- end --><!-- edited -->"), "Edit")
                want = changed(name, "<!-- end -->", "<!-- end --><!-- edited -->")
                self.assertEqual((root / name).read_bytes(), want, "everything outside the change is as it was")
                studio.undo("Demo", name)
                self.assertEqual((root / name).read_bytes(), data, "Undo gives back the file as it was")
                studio.redo("Demo", name)
                self.assertEqual((root / name).read_bytes(), want)

    def test_a_change_to_a_letter_is_written_in_the_encoding_of_the_page(self):
        root = self.project(BYTES)
        for name in FRENCH:
            with self.subTest(name):
                studio.save_file("Demo", name, studio.read_text(root / name).replace("Crème brûlée", "Œuf à la crème — 3 €"), "Edit")
                self.assertEqual((root / name).read_bytes(), changed(name, "Crème brûlée", "Œuf à la crème — 3 €"))

    def test_nothing_is_kept_when_nothing_changed(self):
        root = self.project(BYTES)
        for name, data in BYTES.items():
            with self.subTest(name):
                self.assertTrue(studio.save_file("Demo", name, studio.read_text(root / name), "Same").get("unchanged"))
                self.assertEqual((root / name).read_bytes(), data)
                self.assertEqual(studio.history_index("Demo", name), [])

    def test_a_letter_the_encoding_has_no_place_for_is_not_lost(self):
        root = self.project(BYTES)
        added = "<!-- end --><p>✓ done → next 😀</p>"
        r = studio.save_file("Demo", "windows-1252.html", studio.read_text(root / "windows-1252.html").replace("<!-- end -->", added), "Edit")
        self.assertEqual((root / "windows-1252.html").read_bytes().decode("utf-8"), (BODY % (META % "utf-8")).replace("<!-- end -->", added), "now UTF-8, and its own line says so")
        self.assertEqual(r["notice"], 'windows-1252.html was saved in windows-1252, which has no place for "✓", "→", "😀". So that no letter is lost, it is now saved as UTF-8 '
                                      '(the line in it that names the encoding says so too). Undo brings the old file back.')
        self.assertNotIn("notice", studio.save_file("Demo", "windows-1252.html", studio.read_text(root / "windows-1252.html") + "<!-- more -->", "Edit"), "it is said once")
        studio.undo("Demo", "windows-1252.html")
        studio.undo("Demo", "windows-1252.html")
        self.assertEqual((root / "windows-1252.html").read_bytes(), BYTES["windows-1252.html"])
        for name in ("utf16-le.html", "bom.html", "utf8-crlf.html"):   # these have a place for every letter
            with self.subTest(name):
                self.assertNotIn("notice", studio.save_file("Demo", name, studio.read_text(root / name).replace("<!-- end -->", added), "Edit"))
                self.assertEqual((root / name).read_bytes(), changed(name, "<!-- end -->", added))
        # a page that names windows-1252 and is still in plain English has its new letters written as it says, and not as UTF-8
        (root / "plain.html").write_bytes(b'<meta charset="windows-1252"><p>cafe</p>\r\n')
        studio.save_file("Demo", "plain.html", '<meta charset="windows-1252"><p>café</p>\n', "Edit")
        self.assertEqual((root / "plain.html").read_bytes(), b'<meta charset="windows-1252"><p>caf\xe9</p>\r\n')

    def test_history_shows_and_restores_every_version_as_it_was(self):
        root = self.project(BYTES)
        for name, data in BYTES.items():
            with self.subTest(name):
                studio.save_file("Demo", name, studio.read_text(root / name).replace("<!-- end -->", "<!-- end --><!-- edited -->"), "Edit")
                vid = studio.history_index("Demo", name)[-1]["id"]
                self.assertEqual(studio.version_text("Demo", name, vid), studio_text.decode(data)[0])
                self.assertNotIn("\ufffd", studio.version_text("Demo", name, vid))
                self.assertEqual([x for x in studio.diff("Demo", name, vid).splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")],
                                 ["-<!-- end -->", "+<!-- end --><!-- edited -->"], "the line that differs, and no other (also where lines end as in Windows)")
                studio.restore("Demo", name, vid)
                self.assertEqual((root / name).read_bytes(), data)

    def test_tweaks_keep_the_encoding(self):
        props = '<script type="text/plain" data-dc-script data-props="{&quot;t&quot;:{&quot;type&quot;:&quot;text&quot;,&quot;default&quot;:&quot;Café&quot;}}"></script>\n'
        text = (BODY % (META % "windows-1252")).replace("</head>", props + "</head>").replace("<!-- end -->", '/*EDITMODE-BEGIN*/{"title": "Café"}/*EDITMODE-END*/')
        root = self.project({"w.html": text.replace("\n", "\r\n").encode("cp1252")})
        studio.write_prop_defaults("Demo", "w.html", {"t": "Crème — 5 €"})
        studio.write_editmode("Demo", "w.html", {"title": "Œuvre"})
        want = text.replace("Café&quot;}}", "Crème — 5 €&quot;}}").replace('{"title": "Café"}', '{\n  "title": "Œuvre"\n}')
        self.assertEqual((root / "w.html").read_bytes(), want.replace("\n", "\r\n").encode("cp1252"))

    def test_the_single_file_export_of_a_page_that_is_not_utf8(self):
        root = self.project(BYTES)
        for name in PAGES:
            with self.subTest(name):
                out = studio.export_standalone("Demo", name)
                self.assertNotIn("\ufffd", out)
                says = re.findall(r'<meta charset="([^"]*)"', out)
                self.assertEqual(says, [] if "unsaid" in name or name.startswith("utf16") else ["utf-8"], "the file is UTF-8, and where it names an encoding it names this one")
        self.assertIn("Crème brûlée", studio.export_standalone("Demo", "windows-1252-crlf.html"))
        self.assertIn("<h1>こんにちは</h1>", studio.export_standalone("Demo", "shift-jis.html"))

    # ---- the AI: an engine that writes the file itself, and its edits through the studio

    def record(self, name, new):
        """What the studio does once an engine has written `new` as the page `name`: History, the made-by line, what it tells the owner."""
        root = studio.project_root("Demo")
        req = {"id": "r1", "instruction": "Change it", "engine": "claude-code", "chat": "c", "path": name, "model": "m", "model_label": "m"}
        before, files = studio_ai._text_state(root), studio_ai._files_now(root)
        (root / name).write_bytes(new)
        stat = (root / name).stat()
        os.utime(root / name, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10 ** 9))   # a change that the clock sees
        hooks = {"snapshot_content": lambda rel, kept, label: studio.snapshot_content("Demo", rel, kept, label)}
        studio_ai._record_changes(root, req, before, files, hooks)
        return req

    def test_undo_brings_the_page_back_after_an_engine_that_writes_the_file_itself(self):
        root = self.project(BYTES)
        for name, data in BYTES.items():
            with self.subTest(name):
                req = self.record(name, changed(name, "<!-- end -->", "<!-- end --><!-- by the AI -->"))   # one that keeps the encoding
                self.assertNotIn("notes", req)
                self.assertIn("<!-- by the AI -->", studio.read_text(root / name))
                studio.undo("Demo", name)
                self.assertEqual((root / name).read_bytes(), data)

    def test_an_engine_that_reads_a_page_wrongly_is_told_of_it(self):
        root = self.project(BYTES)
        for name in ("windows-1252.html", "utf16-le.html"):
            with self.subTest(name):
                req = self.record(name, BYTES[name].decode("utf-8", "replace").replace("<!-- end -->", "<!-- by the AI -->").encode("utf-8"))   # as it read it
                self.assertRegex(req["notes"][0], "^%s: [0-9]+ letters now show as \ufffd\\. They could not be read when the file was saved again\\. " % re.escape(name))
                self.assertIn("Undo brings it back.", req["notes"][0])
                studio.undo("Demo", name)
                self.assertEqual((root / name).read_bytes(), BYTES[name])
        req = self.record("windows-1252-unsaid.html", (BODY % "").replace("<!-- end -->", "<!-- by the AI -->").encode("utf-8"))   # one that saved it as UTF-8, letters whole
        self.assertEqual(req["notes"], ["windows-1252-unsaid.html was saved in windows-1252 and is now in utf-8. If it names its encoding itself (a charset line), check that it still says the right one."])

    def test_the_made_by_line_is_written_in_the_encoding_of_the_page(self):
        root = self.project(BYTES)
        for name, (data, codec, mark, _) in PAGES.items():
            with self.subTest(name):
                studio_ai._stamp_html(root / name, {"engine": "claude-code", "model": "m", "action": "edited", "time": 0, "chat": ""})
                text = studio.read_text(root / name)
                line = re.search(r'<!-- made-by: engine="claude-code" model="m" action="edited" date="[0-9-]+" chat="" -->\n', text)
                self.assertTrue(line, text[:200])
                self.assertEqual(text.replace(line.group(0), "", 1), studio_text.decode(data)[0], "and nothing else in the page moved")
                now = (root / name).read_bytes()
                self.assertEqual((now.startswith(mark), studio_text.sniff(now)[1][1:]), (True, studio_text.sniff(data)[1][1:]), "the same mark, encoding and line ends")
                self.assertEqual(studio_ai.authors_view(root, [name])["authors"][name]["engine"], "claude-code")

    def test_the_ais_edits_through_the_studio_keep_the_encoding(self):
        root = self.project(BYTES)
        for name, (data, codec, mark, nl) in PAGES.items():
            with self.subTest(name):
                req = {}
                studio_ai._apply_edits(studio.project_root("Demo"), {"edits": [{"path": name, "old": "<!-- end -->", "new": "<!-- end -->\n<!-- one -->"}]}, req)
                self.assertEqual((root / name).read_bytes(), changed(name, "<!-- end -->", "<!-- end -->" + nl + "<!-- one -->"))
                self.assertEqual(req, {})
                ctx = {"root": studio.project_root("Demo"), "req": {"id": "r", "path": name}, "job": {"log": []}, "settings": {}, "images": False}
                shown = studio_ai._llm_tool(ctx, "read_file", {"path": name})[0]   # what the model reads
                self.assertNotIn("\ufffd", shown)
                self.assertIn("<!-- end -->\n<!-- one -->", shown)
                said = studio_ai._llm_tool(ctx, "edit_file", {"path": name, "old": "<!-- one -->", "new": "<!-- two -->"})[0]
                self.assertEqual(said, "Edited %s (%d lines)." % (name, studio.read_text(root / name).count("\n") + 1))
                self.assertEqual((root / name).read_bytes(), changed(name, "<!-- end -->", "<!-- end -->" + nl + "<!-- two -->"))
                studio_ai._llm_tool(ctx, "write_file", {"path": name, "content": "<!-- whole -->\n<p>Cafe</p>\n"})   # a whole file takes the place of this one
                self.assertEqual((root / name).read_bytes(), mark + "<!-- whole -->\n<p>Cafe</p>\n".replace("\n", nl).encode(codec))

    def test_the_ai_says_what_it_did_about_a_letter_the_encoding_has_no_place_for(self):
        root = self.project(BYTES)
        req = {"id": "r", "path": "windows-1252.html"}
        ctx = {"root": studio.project_root("Demo"), "req": req, "job": {"log": []}, "settings": {}, "images": False}
        said = studio_ai._llm_tool(ctx, "edit_file", {"path": "windows-1252.html", "old": "<!-- end -->", "new": "<!-- end --><p>✓</p>"})[0]
        self.assertIn('which has no place for "✓". So that no letter is lost, it is now saved as UTF-8', said)
        self.assertEqual(req["notes"], [said.split(" lines). ", 1)[1]])
        self.assertIn("<p>✓</p>".encode("utf-8"), (root / "windows-1252.html").read_bytes())
        req = {"id": "r2", "path": "windows-1252-crlf.html"}
        before = (root / "windows-1252-crlf.html").read_bytes()
        studio_ai._apply_edits(studio.project_root("Demo"), {"edits": [{"path": "windows-1252-crlf.html", "old": "<!-- end -->", "new": "<!-- end --> → "}]}, req)
        studio_ai._tell_encoding(req, "windows-1252-crlf.html", before, (root / "windows-1252-crlf.html").read_bytes())   # when the files are compared at the end
        self.assertEqual(len(req["notes"]), 1, "it is said once")
        note = req["notes"][0]
        self.assertTrue(note.startswith('windows-1252-crlf.html was saved in windows-1252, which has no place for "→"'), note)
        studio_ai._finish(studio.project_root("Demo"), req, {"log": []}, True, "Done.")   # the owner reads it with the reply
        self.assertEqual((req["result"], "notes" in req), ("Done.\n\n- " + note, False))

    def test_import_edit_undo_and_export_in_every_encoding(self):
        self.assertEqual(self.bring_in("Pages.zip", BYTES)["added"], ["Pages"])
        for name, data in BYTES.items():
            with self.subTest(name):
                studio.save_file("Pages", name, studio.read_text(studio.project_root("Pages") / name).replace("<!-- end -->", "<!-- end --><!-- edited -->"), "Edit")
                self.assertEqual(self.files("Pages")[name], changed(name, "<!-- end -->", "<!-- end --><!-- edited -->"))
                studio.undo("Pages", name)
        self.assertEqual(self.files("Pages"), BYTES)
        back = self.tmp / "Back.zip"
        back.write_bytes(studio.export_zip("Pages"))
        studio.import_zip(str(back))
        self.assertEqual(self.files("Back"), BYTES)

    # ---- a renamed page

    def test_a_renamed_page_takes_its_comments_and_its_review_with_it(self):
        self.project({"Lunch.html": "<h1>Lunch</h1>", "Lunch.html.bak": "old", "menus/Dinner.html": "<h1>Dinner</h1>"})
        studio.save_json(studio.comments_file("Demo"), [{"id": "c1", "file": "Lunch.html", "text": "Bigger"}, {"id": "c2", "file": "menus/Dinner.html", "text": "Price"},
                                                       {"id": "c3", "file": "Lunch.html.bak", "text": "Another file"}])
        studio.set_review("Demo", "Lunch.html", "approved", "good")
        studio.set_review("Demo", "menus/Dinner.html", "needs-review")
        studio.set_review("Demo", "Lunch.html.bak", "changes-requested")
        for r in ({"id": "r1", "status": "done", "path": "Lunch.html", "attachments": ["Lunch.html", "photo.png"], "instruction": "Lunch.html",
                   "changed": [{"path": "Lunch.html", "kind": "changed"}, {"path": "Lunch.html", "kind": "deleted"}, {"path": "menus/Dinner.html", "kind": "new"}]},
                  {"id": "r2", "status": "pending", "path": "Lunch.html"}, {"id": "r3", "status": "done", "path": "Lunch.html.bak"}, {"id": "r4", "status": "done", "path": ""}):
            studio_ai._save_request(studio.project_root("Demo"), r)

        def asked(rid):
            return studio.load_json(studio.studio_path("Demo", "requests", rid + ".json"), {})

        def where():
            return ({c["id"]: c["file"] for c in studio.load_json(studio.comments_file("Demo"), [])},
                    {k: (v["status"], v["note"]) for k, v in studio.load_json(studio.reviews_file("Demo"), {}).items()})
        studio.rename("Demo", "Lunch.html", "Midday.html")
        self.assertEqual(where(), ({"c1": "Midday.html", "c2": "menus/Dinner.html", "c3": "Lunch.html.bak"},
                                   {"Midday.html": ("approved", "good"), "menus/Dinner.html": ("needs-review", ""), "Lunch.html.bak": ("changes-requested", "")}))
        self.assertEqual((asked("r1")["path"], asked("r1")["attachments"], [c["path"] for c in asked("r1")["changed"]], asked("r1")["instruction"]),
                         ("Midday.html", ["Midday.html", "photo.png"], ["Midday.html", "Lunch.html", "menus/Dinner.html"], "Lunch.html"), "what the chat opens; not what was said")
        self.assertEqual([asked(r).get("path") for r in ("r2", "r3", "r4")], ["Midday.html", "Lunch.html.bak", ""])
        studio.rename("Demo", "menus", "carte")   # a folder: every page in it
        self.assertEqual(asked("r1")["changed"][2]["path"], "carte/Dinner.html")
        self.assertEqual((where()[0]["c2"], where()[1]["carte/Dinner.html"]), ("carte/Dinner.html", ("needs-review", "")))
        studio.rename("Demo", "Midday.html", "midday.html")   # only the case of its name
        self.assertEqual((where()[0]["c1"], where()[1]["midday.html"]), ("midday.html", ("approved", "good")))
        self.assertEqual(sorted(where()[1]), ["Lunch.html.bak", "carte/Dinner.html", "midday.html"], "nothing is left under a name the page no longer has")
        self.assertNotIn("Lunch.html", list(where()[0].values()) + list(where()[1]), "a new page of the old name starts with none")

    def test_a_rename_while_a_message_is_open(self):   # one that is being answered, and one that waits for Claude in the desktop app
        root = self.project({"a.html": "<h1>A</h1>", "b.html": "<h1>B</h1>", "photo é.png": "x"})
        os.utime(root / "b.html", (1, 1))   # their times tell the two pages apart
        requests = root / ".studio" / "requests"
        live, waits = [{"id": i, "created": time.time() - 1, "status": "pending", "path": "a.html", "attachments": ["photo é.png"], "instruction": "x", "engine": e, "changed": []}
                       for i, e in (("r1", "own-llm"), ("r2", "queue"))]
        for r in (live, waits):
            studio_ai._save_request(root, r)
            (requests / (r["id"] + ".md")).write_text("- Open page: `a.html`\n- `photo é.png`\n", encoding="utf-8")
        (requests / "r2.files.json").write_text(json.dumps(studio_ai._files_now(root)), encoding="utf-8")
        texts, files = studio_ai._text_state(root), studio_ai._files_now(root)
        with mock.patch.dict(studio_ai.JOBS, {"r1": {"id": "r1", "state": "running"}}):
            for old, new in (("a.html", "t.html"), ("b.html", "a.html"), ("t.html", "b.html"), ("photo é.png", "picture.png")):   # the two pages change names
                studio.rename("Demo", old, new)
            self.assertEqual(json.loads((requests / "r1.json").read_text(encoding="utf-8"))["path"], "a.html", "it is written when it ends, and only then")
            (root / "new.html").write_text("made by the AI", encoding="utf-8")
            studio_ai._record_changes(root, live, texts, files, {})
            studio_ai._finish(root, live, {"log": []}, True, "Done.")
        studio_ai._save_request(root, dict(json.loads((requests / "r2.json").read_text(encoding="utf-8")), status="done", result="Done."))   # as Claude writes it
        studio_ai.settle_queue(root)
        for rid in ("r1", "r2"):
            r = json.loads((requests / (rid + ".json")).read_text(encoding="utf-8"))
            self.assertEqual((r["path"], r["attachments"], [(c["kind"], c["path"]) for c in r["changed"]]), ("b.html", ["picture.png"], [("new", "new.html")]), "the owner renamed them, not the AI")
            self.assertNotIn("looked", r)
            self.assertEqual((requests / (rid + ".md")).read_text(encoding="utf-8"), "- Open page: `b.html`\n- `picture.png`\n", "what the AI reads, if it has yet to")

    def test_a_rename_before_a_message_has_its_turn_or_as_it_ends(self):
        root, seen = self.project({"a.html": "x"}), []
        for rid, turn in (("r1", lambda settings, root, req, *rest: seen.append(req["path"])), ("r2", None)):
            req = {"id": rid, "created": time.time() - 1, "status": "pending", "path": "a.html", "instruction": "x", "engine": "own-llm", "changed": []}
            with mock.patch.dict(studio_ai.JOBS, {rid: {"id": rid, "state": "running"}}):
                studio.rename("Demo", "a.html", "b.html")
                if turn:
                    studio_ai._one_at_a_time(turn, {}, root, req, {"log": []}, [], {})
                else:
                    studio_ai._finish(root, req, {"log": []}, True, "An answer that changed nothing.")
            studio.rename("Demo", "b.html", "a.html")
        self.assertEqual(seen, ["b.html"])
        self.assertEqual(json.loads((root / ".studio" / "requests" / "r2.json").read_text(encoding="utf-8"))["path"], "a.html", "there and back again")
        self.assertEqual(req["path"], "b.html")

    def test_a_renamed_folder_keeps_who_made_its_files(self):
        root = self.project({"menus/d.html": "x", "menus/style.css": "y", "menus.html": "z"})
        studio.save_json(studio_ai.authors_file(root), {n: [{"engine": "claude-code"}] for n in ("menus/d.html", "menus/style.css", "menus.html")})
        studio.rename("Demo", "menus", "carte")
        self.assertEqual(sorted(studio_ai.load_authors(root)), ["carte/d.html", "carte/style.css", "menus.html"])

    def test_a_second_window_does_not_undo_what_the_first_one_did(self):
        self.project({"a.html": "x", "c.html": "y"})
        one, two = {"id": "c1", "file": "c.html", "text": "Bigger"}, {"id": "c2", "file": "a.html", "text": "Blue"}
        studio.change_comments("Demo", [one, two], [])   # both windows have these
        studio.rename("Demo", "c.html", "front.html")    # and the first one goes on
        studio.change_comments("Demo", [dict(two, resolved=True), {"id": "c3", "file": "a.html", "text": "New"}], [])
        there = studio.change_comments("Demo", [{"id": "c1", "file": "c.html", "text": "Much bigger"}], [])   # the second one knows nothing of that
        self.assertEqual([(c["id"], c["file"], c["text"], c.get("resolved")) for c in there],
                         [("c1", "front.html", "Much bigger", None), ("c2", "a.html", "Blue", True), ("c3", "a.html", "New", None)])
        self.assertEqual([c["id"] for c in studio.change_comments("Demo", [], ["c2"])], ["c1", "c3"])
        self.assertEqual([c["id"] for c in studio.change_comments("Demo", "?", None)], ["c1", "c3"])
        self.assertEqual([c["id"] for c in studio.load_json(studio.comments_file("Demo"), [])], ["c1", "c3"])
        # a reply in each window, one of them from before the other; a part of the comment that is deleted; and a new one on the page by its old name
        first, second = {"text": "Yes", "created": 1}, {"text": "No", "created": 2}
        studio.change_comments("Demo", [{"id": "c3", "replies": [second]}], [])
        there = studio.change_comments("Demo", [{"id": "c3", "replies": [first], "resolved": True}, {"id": "c2", "resolved": False}, {"id": "c4", "file": "c.html", "text": "Late"}], [])
        self.assertEqual([(c["id"], c["file"], c.get("replies")) for c in there], [("c1", "front.html", None), ("c3", "a.html", [first, second]), ("c4", "front.html", None)])
        self.assertNotIn("replies", there[0])
        (studio.project_root("Demo") / "c.html").write_text("another page", encoding="utf-8")
        there = studio.change_comments("Demo", [{"id": "c5", "file": "c.html", "text": "On the page that has this name now"}], [])
        self.assertEqual(there[-1]["file"], "c.html")

    def test_a_small_file_that_windows_holds_for_a_moment_is_read_again(self):   # while a new one is put in its place
        self.project({"a.html": "x"})
        f = studio.comments_file("Demo")
        studio.save_json(f, [1])
        with mock.patch.object(studio.time, "sleep"), mock.patch.object(studio.studio_system, "WINDOWS", True):
            with mock.patch.object(Path, "read_text", side_effect=[PermissionError, PermissionError, "[2]"]):
                self.assertEqual(studio.load_json(f, []), [2])
            with mock.patch.object(Path, "read_text", side_effect=PermissionError), self.assertRaises(PermissionError):
                studio.load_json(f, [])   # and not taken for an empty one, which the next save would make it

    def test_a_comments_file_that_somebody_changed_still_opens(self):
        self.project({"a.html": "x"})
        for data, ids in (({}, []), ([None, {"file": "a.html", "text": "one"}, 7, {"file": "a.html", "text": "two", "replies": "?"}], ["no-id-0", "no-id-1"]), ("?", [])):
            studio.save_json(studio.comments_file("Demo"), data)
            self.assertEqual([(c["id"], c.get("replies")) for c in studio.load_comments("Demo")], [(i, None) for i in ids])
            there = studio.change_comments("Demo", [{"id": "new", "file": "a.html", "text": "three"}], [])
            self.assertEqual([c["id"] for c in there], ids + ["new"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
