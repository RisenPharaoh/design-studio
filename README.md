# Design Studio

Open your Claude Design projects on your own computer (Windows, Mac or Linux) and keep working on them, with Claude Code, Codex or a model you run yourself.

Standalone Claude Design (claude.ai/design) closed on December 14, 2026. Claude Design continues inside Claude, and [Anthropic's guide](https://support.claude.com/en/articles/17440474-move-from-standalone-claude-design-to-claude) says how to move an old project there or download it. Design Studio is for projects you downloaded as ZIPs and want to keep working on as files on your own computer. It opens them unchanged, renders their pages with the page runtime each export already carries (`support.js`), and gives you the editing tools around them: a project chat that changes the files, Tweaks, comments, version history with Undo, print and PDF, PowerPoint and PNG export, and more.

![The home page: projects as a contact sheet, and the bar that starts a new page](docs/home.png)

![A page in the editor: the tools beside it, and the look of the selected words at the right](docs/editor.png)

The projects in the pictures are made up. The village fair comes with the studio, so you can try it without a ZIP of your own.

> **Unofficial.** Design Studio is an independent, open-source project. It is not made, endorsed or supported by Anthropic. "Claude" and "Claude Design" are Anthropic's names and are used here only to say what the tool works with. The versions up to v0.1.3 were modelled on Claude Design: the look, the tools and some of the wording, partly from the site's styles and client code. This one has a look of its own and much new wording. Its layout and tools still follow Claude Design's. Its code was written for this project, except where the credits below say otherwise.

## What you need

- Windows 10 or 11, a Mac, or Linux. Windows is where it is made and used every day. On a Mac and on Linux it is new: GitHub runs its tests there too (see [Tests](#tests)), but nobody is known to have worked with it there yet. If something doesn't work, please [say so](https://github.com/RisenPharaoh/design-studio/issues).
- Python 3.10 or newer, from [python.org](https://www.python.org/downloads/). Standard library only: nothing to `pip install` for the core.
  - **Windows:** `py -3` in the commands below is the newest Python 3 on your PC.
  - **Mac and Linux:** write `python3` where a command says `py -3`, and `/` for `\`. `python3 --version` says which one you have. The one from Apple's developer tools is too old (3.9).
- Microsoft Edge or Chrome, used headless for thumbnails, page pictures, PDF and PowerPoint export. On Linux, Chromium will do too, but no browser that came as a snap (Ubuntu's Chromium does) or as a Flatpak: those can't put their pictures where the studio looks for them. The editor is made for these browsers, so on a Mac and on Linux the studio opens in one of them, if it finds one. If you have only just installed it, open it once yourself first. At its first start a Mac asks whether to open it, and Chrome shows its welcome, and the studio's window waits behind both. Nobody has tried the studio in Safari or Firefox.
- For the AI chat, one of these engines (choose it in **Settings › AI engine**):
  - **Claude Code** 2.1.314 or newer, signed in (`claude auth login`). Opus 5.6 and Sonnet 5.6 need 2.1.354 or newer (with an older one, Opus 5.5 and Sonnet 5.5 do the work), Fable 5.2 needs 2.1.321. The studio also finds the copy inside the Claude desktop app, and takes it if the other one is too old for the model you chose. **Settings › AI engine** shows which one it uses and its version. To update it: `claude update`, or `winget upgrade Anthropic.ClaudeCode`, `npm install -g @anthropic-ai/claude-code@latest` or an update of the desktop app, depending on how it was installed.
  - **Codex**: the Codex app (from the Microsoft Store, or the one for the Mac), or the Codex CLI (`npm install -g @openai/codex`), signed in.
  - **Your own model** on this computer: an OpenAI-compatible server (llama.cpp's `llama-server`, LM Studio, vLLM), Ollama, or a command.
  - Or the Claude API (`pip install anthropic`), or the request queue (Claude in the desktop app answers).

## Start it

Press **Code › Download ZIP** on GitHub and unpack the ZIP. Then:

- **Windows:** double-click `Start Design Studio.bat`.
- **Mac:** double-click `Start Design Studio.command`. The Mac may say that it can't check this file, because it came as a download. Then start the studio in the Terminal app: type `cd` and a space, drag the studio's folder into the window, press Return, type `python3 studio.py --open` and press Return again. Or, if you trust the file, let the Mac open it, as [Apple describes](https://support.apple.com/en-us/102445).
- **Linux:** open a terminal in the unpacked folder and run `python3 studio.py --open`.

Or, if you have Git, type this in PowerShell (on a Mac and on Linux in a terminal, with `python3` instead of `py -3`):

```
git clone https://github.com/RisenPharaoh/design-studio.git
cd design-studio
py -3 studio.py --open
```

**No ZIP from Claude Design at hand?** Press **Try it with a sample** on the first screen. It brings in two made-up projects from `examples/sample`: a village fair with a poster, slides, a website and an animation, and the design system they follow, so you can look around, change them and start pages of your own.

It listens only on this computer, at `http://127.0.0.1:8765/` (and, for taking pictures of pages, on one more port for each project), unless you turn on phone access. Projects live in `projects/` (not in git). To bring in a Claude Design export, paste its path into **Bring in a ZIP** at the top of the home page (the strip can be folded away, and stays folded). To copy a file's path, right-click the file: Windows has **Copy as path** there (Windows 10 only while you hold Shift), and a Mac has **Copy … as Pathname** while you hold Option. On Linux, a ZIP you downloaded is usually `~/Downloads/` followed by its name, and you can type it like that. Or bring it in from a terminal:

```
py -3 studio.py --import "C:\path\to\Claude Design projects.zip"
```

Is the ZIP from someone else? Read [What to trust](#what-to-trust) before you open its pages.

On a Mac, Safari unpacks a ZIP by itself when it has downloaded it, and puts the ZIP in the Trash. Then right-click the folder in Finder, choose **Compress**, and bring in the ZIP that this makes.

It reads a single project's download (its files right at the top of the ZIP), the hand-off bundle and other ZIPs with a `project/` folder per project, and folders you zipped yourself.

The ZIP may be your only copy, so an import tells you what it did with it:

- It reads every file back before it calls a project imported.
- Two projects or files in one ZIP that Windows would give one name are both kept, the second as `name (2)`. It does so on a Mac and on Linux too, so that a project can move from one system to another.
- A project whose name is already in your projects folder is not imported. Rename the one you have, or the ZIP, and import again.
- It lists the names it had to change, the files that are in no project and the projects it could not unpack.
- It skips empty folders, the notes a Mac adds (`__MACOSX`, `.DS_Store`) and older copies of a file stored twice, without listing them.

Links inside the pages are not rewritten, so a page that links to a renamed file needs that link changed. Keep the ZIP until you have looked through your projects.

The studio was built with ZIPs from standalone Claude Design. Those that Claude makes now are laid out a little differently (the page runtime lies in a folder `_runtime`), and nobody has tried one here yet. If you do, please [say how it went](https://github.com/RisenPharaoh/design-studio/issues).

To see what an import does with awkward names, make two small ZIPs with made-up content, and try them in a folder of their own:

```
py -3 examples\make_sample_zip.py trial
py -3 studio.py --projects trial\projects --import "trial\Sample designs.zip"
py -3 studio.py --projects trial\projects --open
```

**With a double-click.** On Windows, `Start Design Studio.bat` starts it with a console window; `launch.pyw` (run with `pythonw`) starts it hidden and opens it in its own app window, which is what a desktop shortcut should run. On a Mac, `Start Design Studio.command` starts it in a Terminal window.

**Hidden, on a Mac and on Linux:** `python3 launch.pyw` starts it in the background and opens it in its own app window. You can close the terminal then.

**Quit** (at the foot of the rail on the home page, at the top right in the editor) stops it.

## What it does

- **Home page**: the sections (Projects, Design systems, Templates, Settings) stand in a rail at the left. Your projects lie on a light table as a contact sheet, each a proof with crop marks, its picture and a line saying how many pages it has and when it was opened; a table with sorting, groups, favorites and an archive is one press away, and so are search and a filter. **Bring in a ZIP** brings a Claude Design export in. The bar at the foot starts a page: a line of text, a format (17 of them: Slides, Document, Flier, App screens, Landing page, Social media, Animation, 3D object and more), a template or a skill, the design system, where to save it, and the model. Light by default; the sun or moon button switches to dark.
- **Editing**: the page lies on the table as a sheet with crop marks, and a line above it says what it is and when it was saved. A strip of tools stands beside it, each with its key: Interact (I), Select (V), Text (T, type straight into the page), Comment (C, pinned notes and threads) and Markup (M, draw on the page and send it to the AI). Edit (E: font, color, spacing, size, with the design system's tokens) is a tab on the right. A sketch pad, to draw a layout by hand, opens from the start bar and from the chat's plus button.
- **Chat**: several chats per project, each continuing its own conversation. A message carries the open page, the selected element, comments and attached files; the AI may answer, change files or make new pages, sees the page before and after, and checks its own work. Every text file it changes keeps its earlier version, so Undo steps back one message. Pictures it overwrites or deletes are not kept. Questions come back as a small form; next steps as buttons.
- **Tweaks**: a page's props as controls; changes can be saved into the page.
- **History**: every change to a page or another text file keeps the version before it, with a picture; compare, preview and restore.
- **Output**: print and PDF at true size (a slide, a poster or a social post gets paper of its own size), PNG per page or element, PowerPoint (pictures, or editable text), one HTML file (charts, 3D and React still need the internet), a ZIP for developers, the project ZIP, and MP4 video of animations. What a symlink in the project leads to outside of it is in neither ZIP.
- **Phone access**: turn it on to use the studio from a phone on the same Wi-Fi, paired by QR code.

## AI engines

Choose the engine in the home page's **Settings** tab. The choice is saved and lasts across restarts.

| Engine | How it works |
|---|---|
| Claude Code | Runs `claude -p` headless in the project folder, briefed as the project's design assistant (`prompts/assistant.md`). It uses the settings in your own user folder, not a project's (see [What to trust](#what-to-trust)). It reads and changes files itself; the studio shows it the page before and after its edit, measures the page, and lets it fix what it broke. One conversation per chat. |
| Codex | Runs `codex exec --json` the same way, in Codex's `workspace-write` sandbox (it may change files only in the project folder, with no network). Found on PATH, as the npm CLI, or inside the Codex app from the Microsoft Store. |
| My own LLM | A model on this PC only: its address must be 127.0.0.1 or localhost, and the studio sends it nothing else over the network. With an OpenAI-compatible server it works through tool calls the studio runs for it (list, read, edit and write project files, picture a page, the brand audit, ask you a question), up to a step limit per message; a server without tools answers with JSON edits. A key, if your server needs one, is typed in Settings and kept in `studio-secrets.json` (never in git, never sent back to the browser): on Windows sealed with DPAPI, on a Mac and on Linux [not encrypted](#what-to-trust). |
| Claude API | The `anthropic` SDK: returns its reply and exact file edits. |
| Request queue | The message waits in `.studio/requests/`; Claude in the desktop app answers it, with that app's own settings. |

For Claude Code and the Claude API you choose the model in the menu under the chat's box or on the home page: Opus 5.6 (where it starts), Sonnet 5.6, Haiku 5.5, Fable 5.2, Opus 5.5 or Sonnet 5.5. Opus 5.6 and Fable 5.2 need an account whose data Anthropic may keep for 30 days; with zero data retention, choose another one.

Every file an engine makes or changes records which engine and model did it: in the project's `.studio/authors.json`, and in an HTML page as a comment after the doctype (`<!-- made-by: engine="codex" model="…" action="edited" … -->`, never shown or printed). The Files tab and History show it.

## What to trust

Open pages only in projects you trust, and pair only your own phones.

- **Opening a page.** A design page is a small program. Once you open it, by clicking it or by using it as a template, it can do what you can do in the studio: read and change every project, change the settings and start programs on this PC. The same goes for an SVG picture you click in **Files**. Importing a ZIP and looking at a project's list of designs open nothing.
- **Looking first.** **Files › Thumbs** makes a picture of every page without opening one. Then rest the mouse on a page's name in **Files** to see its picture; a click opens the page. While the studio only takes a page's picture (thumbnails, PDF, PowerPoint, PNG and what the AI is shown), the page can read its own project's files, read and change what its project's pages have saved, and use the internet and, if you set it up, the Claude API. It can't reach your other projects, the settings, or what a symlink (on Windows also a junction) in the project leads to outside of it. So name a page's files relative to the page: files of another project, and some that are named with the studio's full address, show only in the editor. On Linux, the pictures that **Thumbs** makes show no 3D, because the part of Chrome that draws it there (SwiftShader) isn't recommended for pages from strangers. When you save or export a page, the studio does use that part.
- **The AI.** It follows what a project's files say. When the studio runs Claude Code, its file tools change files only in the project, but read files anywhere. Commands and helper programs that you allow in your own Claude Code settings can do more. When the studio runs Claude Code, the settings, hooks, skills and helper programs in the project (in its `.claude` folder and `.mcp.json`) aren't used, because they can run programs. The `deny` and `ask` rules in those settings still hold, and the project's written rules (`CLAUDE.md`, `.claude/CLAUDE.md` and those in `.claude/rules` that aren't limited to certain files, or `AGENTS.md`) are still read. For the same reason, Codex isn't started in a project with something in its own `.codex` folder.
- **Phones.** A paired phone can open and change every project and chat with the AI. It can also switch between the AI engines that are set up on the computer, and choose the Claude model. All other settings are changed on the computer. The connection isn't encrypted, so use it only on your own Wi-Fi.
- **Other websites** can't use the studio or show it inside their pages. The one exception: a page that knows a file's exact address can load a project's pictures, styles and scripts. A link to the studio that you click still opens it (from a PDF, after one more click).
- **Programs on this computer** can use the studio, because it has no password. So can those of other people who are signed in to the computer at the same time. While the studio runs, they can change your projects, get the key of your own model and start programs in your name. So don't run it on a computer that others are working on, too.
- **The key of your own model.** A program you run can read it, on every system. On Windows it is sealed besides: only your account on that PC can open it, so a copy of the file is of no use to anybody. On a Mac and on Linux the studio doesn't encrypt it. Your computer lets only you read the file (`studio-secrets.json`), but whoever gets at your disk or a backup has the key, unless those are encrypted (FileVault on a Mac). Most servers on your own computer need no key at all.

## Your brand

Each project follows its own design system's `CLAUDE.md`, `SKILL.md` and `README.md` (the files Claude Design wrote for its assistant). `studio_brand.py` is where a copy of the studio can be made a particular brand's: which design systems count as the house brand, a brand audit to run on its pages, the lines the AI is given, and the Letter page new projects start from. As shipped it has no house brand.

## Files

- `studio.py`: the local server (standard library only); `studio_ai.py`: the AI engines, the local model's tool loop and the record of who made each file; `studio_engines.py`: Codex, your own model and its key; `studio_brand.py`: the house brand (none as shipped).
- `studio_text.py`: how the text files of a project are read and written. A page saved as UTF-8, UTF-8 with a byte order mark, UTF-16 or windows-1252 keeps its encoding and its line ends when you change it by hand or with the studio's own engines (the Claude API, your own model). When you add a letter its encoding has no place for, or change a UTF-8 page that has a few letters of another encoding in it, the studio saves the whole file as UTF-8 and tells you. Claude Code and Codex write a file themselves: the studio keeps the version before, so Undo gives it back, and says if letters were lost.
- `studio_system.py`: what differs between Windows, a Mac and Linux.
- `studio_render.py`: headless rendering; `studio_kinds.py` and `starters/`: the formats and the files they start from; `examples/sample`: the sample projects; `studio_pptx.py`, `studio_qr.py`, `studio_research.py`, `studio_skills.py`: PowerPoint, QR codes, a page's web research, skills from GitHub.
- `app/`: the editor (`index.html`, `studio.js`, `studio.css`), the presenter's window (`presenter.html`) and `host-shim.js`, injected into pages shown in the canvas. All colors are written once, in the two lists at the top of `studio.css` (light and dark, the same names in both); the type is Bahnschrift, Segoe UI and Cascadia Mono, which Windows has; a Mac and Linux show the studio in their own.
- `prompts/assistant.md`: the design assistant's brief.
- `studio-settings.json` (made on first save, not in git): port, engine, model and the engines' settings.
- `projects/` (not in git): your projects. Each keeps its history, chats, comments and requests in its own `.studio/` folder.

## Tests

`tests/test_public.py` starts a second studio in sandbox mode on a temporary folder (its own sample design system and project), drives it through its HTTP API, and never touches your projects, settings or running studio. It uses stand-ins for Claude Code, Codex and a local model server, so no account is needed. On Windows, run it from PowerShell (Edge's headless mode does not start from Git Bash); on a Mac and on Linux any terminal will do (`python3 -B tests/test_public.py`):

```
py -3 -B tests\test_public.py
```

`tests/test_archives.py` checks import, edit, undo and export on the files alone, byte for byte. It needs no server or browser, takes seconds and runs on any system with Python 3.10 or newer:

```
py -3 -B tests\test_archives.py
```

`tests/test_systems.py` checks what differs between Windows, a Mac and Linux. What your own system can do it does for real: it starts a copy of the studio with `launch.pyw` (on a Mac and on Linux with the start file too), stops a program with all that it started, keeps a key. Of the other two systems it looks at what would be run there. It needs no browser and takes seconds:

```
py -3 -B tests\test_systems.py
```

`tests/test_look.py` checks how the studio looks and how it answers the keyboard: it opens the home page, a project and a page in Edge or Chrome without a window and fails on a script error or a missing control; it reads `app/studio.css` to check that light and dark have the same colors, that every pair of text and ground reaches 4.5 to 1 (3 to 1 for a control's border and a focus ring), that the error color is never taken for the mark, that no color is written outside the two lists and that no type is smaller than 11 px; and it drives the editor through the browser's debugging port, with real key presses, to check that a dialog takes the keyboard and gives it back, that a menu stays inside the window, that a form of questions keeps its picks, that comments from two windows both stay, and that the Edit tab offers only a page's own colors. On Windows, run it from PowerShell too:

```
py -3 -B tests\test_look.py
```

`tests/test_editor.py` uses the editor like a person does, mostly with real clicks and keys: changes, notes and messages that are not saved are asked about or stay where they are, Back goes back page by page, comments stay with their words, slides and animations do what their buttons say, and no name or button is cut off. On Windows, run it from PowerShell too:

```
py -3 -B tests\test_editor.py
```

GitHub runs all of them on Windows, on a Mac and on Linux, for every pull request and every change to `main` (`.github/workflows/tests.yml`). To try something there first, push it to a branch whose name begins with `try/`.

## Contributing

Issues and pull requests are welcome. Keep the core on Python's standard library, keep the editor dependency-free, and add a test for what you change: to `tests/test_archives.py` for ZIPs, to `tests/test_look.py` for how it looks, to `tests/test_editor.py` for what people do in the editor, to `tests/test_systems.py` for what only one system does, to `tests/test_public.py` for the rest. A new color goes into both lists in `app/studio.css`, with its name in each, and a new pair of colors into the contrast test.

## License

MIT. See [LICENSE](LICENSE).

## Credits

- QR codes: much of `studio_qr.py` follows [Project Nayuki's QR Code generator library](https://www.nayuki.io/page/qr-code-generator-library) (MIT; its notice is in the file).
- Not included here, loaded from the internet only by the pages and exports that use them: [three.js](https://threejs.org) (MIT) for 3D objects, [d3](https://d3js.org) (ISC) for charts and [Mediabunny](https://mediabunny.dev) (MPL-2.0) for MP4 video. Claude Design's own pages load React the same way.
