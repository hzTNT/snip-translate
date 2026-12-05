# snip-translate

English | [简体中文](README.md)

Adds a translate button to GNOME's screenshot UI: select text on screen, and the translation lands right on top of it.

![GNOME 50](https://img.shields.io/badge/GNOME-50-blue) ![Wayland](https://img.shields.io/badge/session-Wayland-green) ![license](https://img.shields.io/badge/license-MIT-yellow)

![result](docs/hero.png)

## Install

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

Then **log out and back in** — GNOME Shell only scans extension directories at login. No sudo needed; everything goes under `~/.local`, about 51 MB.

## Usage

![The translate button in the toolbar](docs/translate-button.png)

「选区 / 屏幕 / 窗口」in the bottom row are stock. The circled **译** is what this adds.

1. Press `Print` to open the screenshot UI
2. Drag-select some text
3. Click「译」
4. Press `Esc` or click anywhere to dismiss

**Right-click「译」** to flip between Chinese→English and English→Chinese. Default is Chinese→English.

## Features

- **Block-accurate placement**: each translation follows its source block's position and size
- **Direction filtering**: in Chinese→English only Chinese fragments are translated, English passes through; lines with no target content are skipped
- **Line merging**: a paragraph wrapped across lines is merged and translated as one unit, so sentences aren't cut at line breaks
- **Three entry points**: the toolbar button, a standalone window (`snip-translate`), and the CLI (`--file IMG`)

## Layout

| File | Role |
| --- | --- |
| `extension/` | GNOME Shell extension — injects the button, captures the selection, blits the rendered image |
| `ocr.mjs` | tesseract.js worker, emits per-line text and coordinates |
| `main.py` | OCR → merge paragraphs → translate → render the overlay PNG with PIL |
| `translate.py` | Translation backends: Google's free endpoint, MyMemory fallback |
| `install.sh` | Installs dependencies, downloads the model, deploys the launcher and extension |

## How it works

1. The extension patches `ScreenshotUI.prototype.open` and injects a button
2. On click it passes the selection rectangle to `snip-translate --rect`; Python grabs the full screen through the portal and crops it with PIL
3. The translation is rendered as a transparent PNG the same size as the selection; the extension blits it back in place

It renders an image instead of laying out widgets on purpose: Pango breaks lines per character, and a height-locked `St.Label` silently clips the overflow. Drawing it means position and type size are computed once, exactly.

## Limitations

- Only tested on GNOME Shell 50 / Wayland, and it uses private members — a Shell update may break it
- Changing the extension requires a re-login; `disable/enable` does not reload `extension.js`
- Small type, low contrast, and decorative fonts OCR poorly
- Lists, tables, and multi-column layouts may get merged incorrectly
- Translation uses an unofficial free endpoint and may be rate-limited

## More

Install details, configuration, and troubleshooting live in **[Usage](docs/USAGE.en.md)**.

## License

MIT. Third-party: tesseract.js (Apache-2.0), language models (Apache-2.0), GNOME Shell extension APIs (GPL-2.0+, source not copied).
