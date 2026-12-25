"""Make two small sample exports, so the import can be tried without a Claude Design project of your own.

    py -3.12 examples\\make_sample_zip.py [folder]

writes into the folder (this one if none is given):

    Sample poster.zip    one project, laid out like a single project's download: its files right at the top of the ZIP
    Sample designs.zip   several projects, each as "<Project name>/project/<files>", like the hand-off bundle

Everything in them is made up. Some names in "Sample designs.zip" are different in the ZIP and the same on Windows:
"Trail map" and "trail map", "Hours: summer" and "Hours? summer", and two logos inside one project.
"""
import sys
import zipfile
from pathlib import Path


def page(title):
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>%s</title>\n'
            '<link rel="stylesheet" href="styles/base.css">\n</head>\n<body>\n<img src="media/logo.svg" alt="" width="96">\n'
            '<h1>%s</h1>\n<p>A made-up page for trying the import.</p>\n</body>\n</html>\n' % (title, title)).encode("utf-8")


def circle(colour):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="%s"/></svg>\n' % colour).encode("utf-8")


def project(title, colour):
    """One small project: a page, and a style sheet and a picture in folders of their own."""
    return {
        "index.html": page(title),
        "styles/base.css": ("body { margin: 3rem; font: 18px/1.5 Georgia, serif }\nh1 { color: %s }\n" % colour).encode("utf-8"),
        "media/logo.svg": circle(colour),
    }


POSTER = project("Poster", "seagreen")
POSTER["index.html"] = POSTER["index.html"].replace(b"\n", b"\r\n")   # one page with Windows line ends

DESIGNS = {
    "Trail map": project("Trail map", "steelblue"),
    "trail map": project("trail map, the other one", "chocolate"),
    "Hours: summer": project("Hours: summer", "goldenrod"),
    "Hours? summer": project("Hours? summer", "slategray"),
    "Two logos": dict(project("Two logos", "indigo"), **{"media/Logo.svg": circle("crimson")}),
}


def several(projects):
    """{project: {file: bytes}} as the entries of one ZIP."""
    return {"%s/project/%s" % (name, f): data for name, files in projects.items() for f, data in files.items()}


def write_zip(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return Path(path)


def main():
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    folder.mkdir(parents=True, exist_ok=True)
    print(write_zip(folder / "Sample poster.zip", POSTER), "- 1 project, %d files" % len(POSTER))
    print(write_zip(folder / "Sample designs.zip", several(DESIGNS)), "- %d projects, %d files" % (len(DESIGNS), len(several(DESIGNS))))


if __name__ == "__main__":
    main()
