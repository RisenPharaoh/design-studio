"""The archive workflow on files alone: no server, browser, account or design of your own needed.

    py -3.12 -B tests\\test_archives.py

It makes small exports (examples/make_sample_zip.py) in a temporary folder, brings them in, edits, undoes, exports and
brings them in again, and compares every file byte for byte. It says nothing about how a page looks. Your projects and
settings are never touched. Runs on any system with Python 3.10 or newer.
"""
import contextlib
import io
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
        folder = tempfile.TemporaryDirectory(prefix="studio-zip-")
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
            with self.subTest(name), tempfile.TemporaryDirectory(dir=self.tmp) as folder:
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
