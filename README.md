# Design Studio

Open your Claude Design projects on your own PC and keep working on them, with Claude Code, Codex or a model you run yourself.

Standalone Claude Design (claude.ai/design) closed on December 14, 2026. Claude Design continues inside Claude, and [Anthropic's guide](https://support.claude.com/en/articles/17440474-move-from-standalone-claude-design-to-claude) says how to move an old project there or download it. Design Studio is for projects you downloaded as ZIPs and want to keep working on as files on your own PC. It opens them unchanged, renders their pages with the page runtime each export already carries (`support.js`), and gives you the editing tools around them: a project chat that changes the files, Tweaks, comments, version history with Undo, print and PDF, PowerPoint and PNG export, and more.

> **Unofficial.** Design Studio is an independent, open-source project. It is not made, endorsed or supported by Anthropic. "Claude" and "Claude Design" are Anthropic's names and are used here only to say what the tool works with. It is modelled on Claude Design: its look and its tools follow claude.ai/design as it was in early December 2026, and its template names and some of its wording come from there, partly from the site's styles and client code. Its code was written for this project, except where the credits below say otherwise.

## What you need

- Windows 10 or 11.
- Python 3.10 or newer (3.12 recommended). The commands below and `Start Design Studio.bat` say `-3.12`: put the version you have there. Standard library only: nothing to `pip install` for the core.
- Microsoft Edge (or Chrome), used headless for thumbnails, page pictures, PDF and PowerPoint export.
- For the AI chat, one of these engines (choose it in **Settings › AI engine**):
  - **Claude Code** 2.1.314 or newer, signed in (`claude auth login`). The studio also finds the copy inside the Claude desktop app. **Settings › AI engine** shows which one it uses and its version. To update it: `claude update`, or `winget upgrade Anthropic.ClaudeCode`, `npm install -g @anthropic-ai/claude-code@latest` or an update of the desktop app, depending on how it was installed.
  - **Codex**: the Codex app from the Microsoft Store, or the Codex CLI (`npm install -g @openai/codex`), signed in.
  - **Your own model** on this PC: an OpenAI-compatible server (llama.cpp's `llama-server`, LM Studio, vLLM), Ollama, or a command.
  - Or the Claude API (`pip install anthropic`), or the request queue (Claude in the desktop app answers).

## Start it

```
git clone https://github.com/RisenPharaoh/design-studio.git
cd design-studio
py -3.12 studio.py --open
```

It listens only on this PC, at `http://127.0.0.1:8765/` (and, for taking pictures of pages, on one more port for each project), unless you turn on phone access. Projects live in `projects/` (not in git). To bring in a Claude Design export, use **Import a Claude Design export…** at the foot of the home page, or:

```
py -3.12 studio.py --import "C:\path\to\Claude Design projects.zip"
```

Is the ZIP from someone else? Read [What to trust](#what-to-trust) before you open its pages.

It reads a single project's download (its files right at the top of the ZIP), the hand-off bundle and other ZIPs with a `project/` folder per project, and folders you zipped yourself.

The ZIP may be your only copy, so an import tells you what it did with it:

- It reads every file back before it calls a project imported.
- Two projects or files in one ZIP that Windows would give one name are both kept, the second as `name (2)`.
- A project whose name is already in your projects folder is not imported. Rename the one you have, or the ZIP, and import again.
- It lists the names it had to change, the files that are in no project and the projects it could not unpack.
- It skips empty folders, the notes a Mac adds (`__MACOSX`, `.DS_Store`) and older copies of a file stored twice, without listing them.

Links inside the pages are not rewritten, so a page that links to a renamed file needs that link changed. Keep the ZIP until you have looked through your projects.

No export at hand? Make two small ones with made-up content, and try them in a folder of their own:

```
py -3.12 examples\make_sample_zip.py trial
py -3.12 studio.py --projects trial\projects --import "trial\Sample designs.zip"
py -3.12 studio.py --projects trial\projects --open
```

`Start Design Studio.bat` starts it with a console window; `launch.pyw` (run with `pythonw`) starts it hidden and opens it in its own app window, which is what a desktop shortcut should run. **Quit** in the top bar stops it.

## What it does

- **Home page**: a composer ("What should we create?") with the design system's templates and Claude Design's kinds (Slides, Document, Animation, 3D object, HTML email, Landing page, Social media, Data visualization and more), then your projects, design systems and templates as a table or grid, with search, groups, favorites and an archive. A **Settings** tab holds the AI engine and the other settings.
- **Editing**: Interact, Select, Text (type straight into the page), Edit (font, colour, spacing, size, with the design system's tokens), Comment (pinned notes and threads), Markup (draw on the page and send it to the AI), and a sketch pad.
- **Chat**: several chats per project, each continuing its own conversation. A message carries the open page, the selected element, comments and attached files; the AI may answer, change files or make new pages, sees the page before and after, and checks its own work. Every text file it changes keeps its earlier version, so Undo steps back one message. Pictures it overwrites or deletes are not kept. Questions come back as a small form; next steps as buttons.
- **Tweaks**: a page's props as controls, as in Claude Design's own panel; changes can be saved into the page.
- **History**: every change to a page or another text file keeps the version before it, with a picture; compare, preview and restore.
- **Output**: print and PDF at true paper size, PNG per page or element, PowerPoint (pictures, or editable text), one standalone HTML file, a hand-off ZIP for developers, the project ZIP, and MP4 video of animations.
- **Phone access**: turn it on to use the studio from a phone on the same Wi-Fi, paired by QR code.

## AI engines

Choose the engine in the home page's **Settings** tab. The choice is saved and lasts across restarts.

| Engine | How it works |
|---|---|
| Claude Code | Runs `claude -p` headless in the project folder, briefed as the project's design assistant (`prompts/assistant.md`). It uses the settings in your own user folder, not a project's (see [What to trust](#what-to-trust)). It reads and changes files itself; the studio shows it the page before and after its edit, measures the page, and lets it fix what it broke. One conversation per chat. |
| Codex | Runs `codex exec --json` the same way, in Codex's `workspace-write` sandbox (it may change files only in the project folder, with no network). Found on PATH, as the npm CLI, or inside the Codex app from the Microsoft Store. |
| My own LLM | A model on this PC only: its address must be 127.0.0.1 or localhost, and the studio sends it nothing else over the network. With an OpenAI-compatible server it works through tool calls the studio runs for it (list, read, edit and write project files, picture a page, the brand audit, ask you a question), up to a step limit per message; a server without tools answers with JSON edits. A key, if your server needs one, is typed in Settings and kept sealed with Windows' DPAPI in `studio-secrets.json` (never in git, never sent back to the browser). |
| Claude API | The `anthropic` SDK: returns its reply and exact file edits. |
| Request queue | The message waits in `.studio/requests/`; Claude in the desktop app answers it, with that app's own settings. |

Every file an engine makes or changes records which engine and model did it: in the project's `.studio/authors.json`, and in an HTML page as a comment after the doctype (`<!-- made-by: engine="codex" model="…" action="edited" … -->`, never shown or printed). The Files tab and History show it.

## What to trust

Open pages only in projects you trust, and pair only your own phones.

- **Opening a page.** A design page is a small program. Once you open it, by clicking it or by using it as a template, it can do what you can do in the studio: read and change every project, change the settings and start programs on this PC. The same goes for an SVG picture you click in **Files**. Importing a ZIP and looking at a project's list of designs open nothing.
- **Looking first.** **Files › Thumbs** makes a picture of every page without opening one. Then rest the mouse on a page's name in **Files** to see its picture; a click opens the page. While the studio only takes a page's picture (thumbnails, PDF, PowerPoint, PNG and what the AI is shown), the page can read its own project's files, read and change what its project's pages have saved, and use the internet and, if you set it up, the Claude API. It can't reach your other projects or the settings. So name a page's files relative to the page: files of another project, and some that are named with the studio's full address, show only in the editor.
- **The AI.** It follows what a project's files say. When the studio runs Claude Code, its file tools change files only in the project, but read files anywhere. Commands and helper programs that you allow in your own Claude Code settings can do more. When the studio runs Claude Code, the settings, hooks, skills and helper programs in the project (in its `.claude` folder and `.mcp.json`) aren't used, because they can run programs. The `deny` and `ask` rules in those settings still hold, and the project's written rules (`CLAUDE.md`, `.claude/CLAUDE.md` and those in `.claude/rules` that aren't limited to certain files, or `AGENTS.md`) are still read. For the same reason, Codex isn't started in a project with something in its own `.codex` folder.
- **Phones.** A paired phone can open and change every project and chat with the AI. The connection isn't encrypted, so use it only on your own Wi-Fi.
- **Other websites** can't use the studio or show it inside their pages. The one exception: a page that knows a file's exact address can load a project's pictures, styles and scripts. A link to the studio that you click still opens it (from a PDF, after one more click).
- **Programs on this PC** can use the studio, because it has no password.

## Your brand

Each project follows its own design system's `CLAUDE.md`, `SKILL.md` and `README.md` (the files Claude Design wrote for its assistant). `studio_brand.py` is where a copy of the studio can be made a particular brand's: which design systems count as the house brand, a brand audit to run on its pages, the lines the AI is given, and the Letter page new projects start from. As shipped it has no house brand.

## Files

- `studio.py`: the local server (standard library only); `studio_ai.py`: the AI engines, the local model's tool loop and the record of who made each file; `studio_engines.py`: Codex, your own model and its sealed key; `studio_brand.py`: the house brand (none as shipped).
- `studio_text.py`: how the text files of a project are read and written. A page saved as UTF-8, UTF-8 with a byte order mark, UTF-16 or windows-1252 keeps its encoding and its line ends when you change it by hand or with the studio's own engines (the Claude API, your own model). When you add a letter its encoding has no place for, or change a UTF-8 page that has a few letters of another encoding in it, the studio saves the whole file as UTF-8 and tells you. Claude Code and Codex write a file themselves: the studio keeps the version before, so Undo gives it back, and says if letters were lost.
- `studio_render.py`: headless rendering; `studio_kinds.py` and `starters/`: the kinds and the files they start from; `studio_pptx.py`, `studio_qr.py`, `studio_research.py`, `studio_skills.py`: PowerPoint, QR codes, a page's web research, skills from GitHub.
- `app/`: the editor (`index.html`, `studio.js`, `studio.css`) and `host-shim.js`, injected into pages shown in the canvas.
- `prompts/assistant.md`: the design assistant's brief.
- `studio-settings.json` (made on first save, not in git): port, engine, model and the engines' settings.
- `projects/` (not in git): your projects. Each keeps its history, chats, comments and requests in its own `.studio/` folder.

## Tests

`tests/test_public.py` starts a second studio in sandbox mode on a temporary folder (its own sample design system and project), drives it through its HTTP API, and never touches your projects, settings or running studio. It uses stand-ins for Claude Code, Codex and a local model server, so no account is needed. Run it from PowerShell (Edge's headless mode does not start from Git Bash):

```
py -3.12 -B tests\test_public.py
```

`tests/test_archives.py` checks import, edit, undo and export on the files alone, byte for byte. It needs no server or browser, takes seconds and runs on any system with Python 3.10 or newer:

```
py -3.12 -B tests\test_archives.py
```

## Contributing

Issues and pull requests are welcome. Keep the core on Python's standard library, keep the editor dependency-free, and add a test for what you change: to `tests/test_archives.py` for ZIPs, to `tests/test_public.py` for the rest.

## License

MIT. See [LICENSE](LICENSE).

## Credits

- QR codes: much of `studio_qr.py` follows [Project Nayuki's QR Code generator library](https://www.nayuki.io/page/qr-code-generator-library) (MIT; its notice is in the file).
- Not included here, loaded from the internet only by the pages and exports that use them: [three.js](https://threejs.org) (MIT) for 3D objects, [d3](https://d3js.org) (ISC) for charts and [Mediabunny](https://mediabunny.dev) (MPL-2.0) for MP4 video. Claude Design's own pages load React the same way.
