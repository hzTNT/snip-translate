# snip-translate

English | [简体中文](README.md)

Adds a translate button to GNOME's screenshot UI: select text on screen, and the translation lands right on top of it.

![GNOME 50](https://img.shields.io/badge/GNOME-50-blue) ![Wayland](https://img.shields.io/badge/session-Wayland-green) ![license](https://img.shields.io/badge/license-MIT-yellow) ![python](https://img.shields.io/badge/python-3.10%2B-blue)

![result](docs/hero.png)

## Features

- **Block-accurate placement**: every translation block follows the position and size of its source block instead of piling all the text in a corner
- **Direction filtering**: in Chinese→English only Chinese fragments are translated and English passes through; lines with no target content are skipped
- **Line merging**: a paragraph wrapped across lines is merged and translated as one unit, so sentences aren't cut at line breaks
- **Four entry points**: the「译」button in the screenshot UI, the standalone window (drag an image in, open a file, or take a new shot), the CLI's `--file`, and the internal `--rect`
- **Local OCR**: tesseract.js runs on this machine and images never leave it; only the recognised text is sent to the translation endpoint
- **Clean install**: everything lives under `~/.local`, no sudo, and `uninstall.sh` removes all of it

## Install

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

Then **log out and back in** — GNOME Shell only scans extension directories at login. No sudo needed; everything goes under `~/.local`, about 51 MB (31 MB of that is the OCR model). A「截译」entry also appears in the app grid.

Requirements: GNOME Shell 50 / Wayland, Python 3.10+ with `gi` and `PIL`, Node.js 18+, and `curl`. When something is missing, `install.sh` prints the matching `apt install` line.

## Usage

![The translate button in the toolbar](docs/translate-button.png)

### In the screenshot UI

「选区 / 屏幕 / 窗口」in the bottom row are stock. The circled **译** is what this adds.

1. Press `Print` to open the screenshot UI
2. Drag-select some text
3. Click「译」
4. Press `Esc` or click anywhere to dismiss

**Right-click「译」** cycles Chinese→English → English→Chinese → Chinese→Japanese. The default is Chinese→English, and the choice is remembered and shared with the standalone window and the CLI.

### Standalone window

```bash
snip-translate
```

The window opens on an empty state: drag an image onto it, or click "Open image"; "Screenshot" re-captures through the desktop portal. The direction menu offers Auto, Chinese→English, English→Chinese and Chinese→Japanese.

```bash
snip-translate --last          # translate the newest screenshot
```

### Command line

```bash
snip-translate --file image.png --json              # JSON output
snip-translate --file image.png --json --render     # also render the overlay PNG
snip-translate --file image.png --direction en2zh   # pick a direction
snip-translate --last --copy                       # translate the newest screenshot and copy it
snip-translate --doctor                            # environment check: deps, models, extension
```

`--copy` tries `wl-copy`, `xclip` and `xsel` in order; when none is installed it only prints a note on stderr and the translation is still printed.

`--doctor` prints a ✓/✗ table (Python, GTK, Pillow, Node, OCR models, tesseract.js, launcher, desktop entry,
extension). Exit code 0 when everything is ready, otherwise 1 — run it first when a translation fails.

Field reference, exit codes and troubleshooting live in **[Usage](docs/USAGE.en.md)**.

## How it works

1. The extension patches `ScreenshotUI.prototype.open` and injects a button
2. On click it passes the selection rectangle to `snip-translate --rect`; Python grabs the full screen through the portal and crops it with PIL
3. OCR yields per-line text and bboxes; lines are merged into paragraphs, translated per direction, and rendered with PIL into a PNG the same size as the selection
4. The extension blits that PNG back in place

The translation is drawn as an image rather than stacked widgets on purpose: Pango breaks lines per character, and a height-locked `St.Label` silently clips the overflow. Drawing it means position and type size are computed once, exactly matching the final pixels.

## Layout

```
snip-translate/
├── main.py              CLI entry: argument parsing and dispatch only
├── snip/                Python package; lower layers never import upper ones
│   ├── config.py        Paths, config.json, node discovery
│   ├── translator.py    Backends: Google's free endpoint, MyMemory fallback
│   ├── textproc.py      Cleaning, line merging, direction filtering, QC (pure)
│   ├── imaging.py       PIL crop and upscale
│   ├── ocr.py           node ocr.mjs subprocess, per-line text and bboxes
│   ├── render.py        Layout and overlay rendering
│   ├── pipeline.py      Image in, result dict out — shared by CLI and GUI
│   ├── portal.py        xdg-desktop-portal screenshots
│   ├── doctor.py        environment check (--doctor), read-only
│   └── ui.py            GTK4 + libadwaita window
├── ocr.mjs              tesseract.js worker (writes one JSON line to stdout)
├── extension/           GNOME Shell extension: button, selection, blitting
├── tests/               stdlib unittest, 71 cases, runs offline
├── scripts/models.sh    Downloads OCR models into tessdata/
├── scripts/check.sh     compileall + unittest + ruff when available
├── assets/              App icon for the desktop entry
├── install.sh           Deps check → deploy → models → node deps → launcher, desktop entry, extension
├── uninstall.sh         Removes program, desktop entry, icon and extension, unregisters the uuid
├── docs/                Usage, architecture and screenshots
├── package.json         node dependency and npm scripts (models / ocr / test)
├── pyproject.toml       ruff config only
└── LICENSE
```

## Development

```bash
./scripts/check.sh                          # compileall + tests + ruff when available
python3 -m unittest discover -s tests -t .   # or npm test
npm run models                              # models only, no extension install
ruff check .                                # config in pyproject.toml
```

Before changing code read **[Architecture](docs/ARCHITECTURE.md)** (Chinese): process model, module dependencies, data contract and invariants.

Tests do not touch the network or open a window: the translation backends and OCR are monkeypatched, and rendering is checked for pixels and dimensions only.

Editing `extension.js` requires a re-login; `gnome-extensions disable/enable` does not reload it. While working on `snip/`, run `python3 main.py …` straight from the repo — `~/.local/share/snip-translate` holds a copy, so re-run `install.sh` to update an installed one.

## Limitations

- Only tested on GNOME Shell 50 / Wayland, and it uses private members — a Shell update may break it
- Small type, low contrast, and decorative fonts OCR poorly
- Lists, tables, and multi-column layouts may get merged incorrectly
- Translation uses an unofficial free endpoint and may be rate-limited
- Chinese→Japanese (`zh2ja`) has no output check: when Google echoes the Chinese source the result is still shown
- There is no glossary, so proper nouns may be translated differently each time

## License

MIT. Third-party: tesseract.js (Apache-2.0), language models (Apache-2.0), GNOME Shell extension APIs (GPL-2.0+, source not copied).
