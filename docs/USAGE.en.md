# Usage

English | [简体中文](USAGE.md)

How to install, use, and troubleshoot. For the feature tour and screenshots, see the [README](../README.en.md).

## Install

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

**You must log out and back in afterwards.** GNOME Shell scans extension directories only at login, and `gnome-extensions disable/enable` does not reload `extension.js` — GJS caches ESM modules and there is no way around it.

After logging back in, press `Print`. A「译」button should appear at the right end of the bottom toolbar.

### What gets installed, and where

| Location | Contents |
| --- | --- |
| `~/.local/share/snip-translate/` | `main.py`, the `snip/` package, `ocr.mjs`, `node_modules/`, `tessdata/` (models), `config.json` |
| `~/.local/bin/snip-translate` | Launcher: prepends node to `PATH`, then `exec python3 …/main.py "$@"` |
| `~/.local/share/gnome-shell/extensions/snip-translate@local/` | `extension.js`, `metadata.json` |
| `~/.local/share/applications/snip-translate.desktop` | 「截译」entry in the app grid |
| `~/.local/share/icons/hicolor/scalable/apps/snip-translate.svg` | Icon for that entry |
| `gsettings org.gnome.shell enabled-extensions` | `snip-translate@local` is appended |
| `~/.config/snip-translate/direction` | Last used direction (shared by the GUI and the extension; created after the first translation) |

The installer runs four steps and is safe to re-run — anything already present is reused:

1. **Dependency check**: `python3` with `gi` and `PIL`, Node.js 18+, `npm`, `curl`. Missing Python packages print
   `sudo apt install python3-gi python3-pil gir1.2-gtk-4.0 gir1.2-adw-1`.
2. **Program files**: `snip/` is replaced wholesale, `main.py` and `ocr.mjs` are copied; a default `config.json` is written when absent.
3. **OCR models**: `chi_sim` + `eng`, about 31 MB. If `tessdata/<lang>.traineddata.gz` already exists in the repo it is copied,
   otherwise downloaded to `$target.part` and renamed (an interrupted download never leaves a half file behind).
4. **node dependencies**: `npm install --omit=dev`, then browser-only files Node never touches are deleted
   (`*.wasm.js`, `zlibjs`, `node-fetch` etc., about 29 MB saved; recognition was verified after deleting them).
   Finally the launcher, desktop entry and icon are written, and the extension is copied and enabled.

Final footprint is about 51 MB (21 MB node_modules + 30 MB tessdata).

## Three ways to use it

### 1. From the screenshot UI (the main path)

```
Print → drag-select a block of text → click「译」
```

The screenshot UI closes and the translation is laid over the original as white-on-dark blocks. Click anywhere or press `Esc` to dismiss.

Good for: foreign-language web pages, English docs, screenshots without subtitles.

### 2. Standalone window

```bash
snip-translate          # empty state: drag an image in, or click "Open image"
snip-translate --last   # translate the newest screenshot (both folders are scanned)
```

What the window offers:

- **Drag and drop**: drop a PNG/JPEG anywhere in the window
- **Open image**: the header button, or the primary button in the empty state
- **Screenshot**: re-capture through the desktop portal (a system "Allow screenshot" dialog appears)
- **Direction menu**: top left — Auto / Chinese→English / English→Chinese / Chinese→Japanese
- **Copy translation**: top right, with a toast on success
- `Esc` closes the window

The direction is remembered, and it is the same value the screenshot button's right-click uses.

Good for: translating the same image repeatedly, or when the image isn't in the clipboard.

### 3. Command line

```bash
snip-translate --file image.png --json              # JSON output
snip-translate --file image.png --json --render     # also render the overlay PNG
snip-translate --file image.png --json --direction en2zh
snip-translate --last --json                       # newest screenshot
snip-translate --last --copy                       # newest screenshot, translation into the clipboard
snip-translate --doctor                            # environment check: deps, models, extension
```

With no arguments at all it opens the window; any argument switches to CLI mode.

`--copy` tries `wl-copy`, `xclip` and `xsel` in that order. When none exists it only prints
「没找到 wl-copy/xclip/xsel，译文未复制」 on stderr; the translation is still printed and the exit code is unchanged.

There is also an internal `--rect x,y,w,h` form (physical pixels) that the extension calls: instead of `--file` it grabs the whole screen through the portal silently and crops to the rectangle. Handy for reproducing a translation:

```bash
snip-translate --rect 800,400,1000,700 --direction zh2en --json --render
```

`--last` looks for the newest image (by mtime) in:

```
~/图片/截图  ~/Pictures/Screenshots  ~/图片  ~/Pictures
```

### `--json` shape

```json
{
  "src": "recognized source text",
  "trans": "translation",
  "lang": "en",
  "direction": "zh2en",
  "image": "/home/u/图片/截图/选区.png",
  "lines": [
    {"text": "source line", "trans": "translated line", "x0": 12, "y0": 30, "x1": 320, "y1": 58}
  ],
  "overlay": "/tmp/snip-overlay-1234-567.png",
  "overlay_size": [760, 260]
}
```

| Field | Meaning |
| --- | --- |
| `src` | Cleaned source text as one string |
| `trans` | Full translation, lines joined with `\n` |
| `lang` | Target language (`en`, `zh-CN`, `ja`) |
| `direction` | Direction actually used; `auto` is resolved to a concrete value |
| `image` | Image that was processed (for `--rect`, the cropped temp file) |
| `lines` | Per-block source, translation and bbox (physical pixels) |
| `overlay` / `overlay_size` | Only with `--render`: overlay path and dimensions |

When there is nothing to translate you get:

```json
{"empty": true, "message": "选区里没有中文/英文", "direction": "zh2en"}
```

On failure: `{"error": "…", "direction": "…"}` and exit code 1. Everything else (including `empty`) exits 0.

## Translation direction

| Value | Meaning | Available in |
| --- | --- | --- |
| `auto` | Guess from the text: >25% Han characters or any kana → Chinese→English, otherwise English→Chinese | GUI menu, CLI, config file |
| `zh2en` | Chinese to English | Everywhere |
| `en2zh` | English to Chinese | Everywhere |
| `zh2ja` | Chinese to Japanese | Everywhere |

Ways to change it:

- **Right-click「译」** — cycles Chinese→English → English→Chinese → Chinese→Japanese with a bubble showing the new direction
- **The GUI's top-left menu** — all four directions
- **Edit the direction file** (the GUI and the extension read the same one):

  ```bash
  echo en2zh > ~/.config/snip-translate/direction
  ```

Nothing is force-translated when the direction doesn't match: selecting Chinese with `en2zh` selected yields the same 「选区里没有中文/英文」 message (it is also the message when a block has no target language at all).

Mixed paragraphs only get their target-language fragments translated; the other language is left untouched: with `zh2en`, `Hello 世界` only has「世界」replaced.

## Configuration

`~/.local/share/snip-translate/config.json` (takes effect on the next translation, no restart):

```json
{
  "ocr_langs": "chi_sim+eng",
  "min_confidence": 55,
  "font": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
}
```

| Key | Default | Meaning |
| --- | --- | --- |
| `ocr_langs` | `chi_sim+eng` | Tesseract language packs. `chi_sim` already covers Latin; `+eng` helps with mixed text. `tessdata/<lang>.traineddata.gz` must exist for each |
| `min_confidence` | `55` | Lines below this confidence are dropped (OCR noise; translating it produces garbage) |
| `font` | auto | Font used to render the translation. When unset it tries `Noto Sans CJK` → `WenQuanYi Micro Hei` → `DejaVu Sans`; if none exists it falls back to PIL's built-in font (CJK renders as boxes), so install `fonts-noto-cjk` or set this explicitly |

Environment variables:

| Variable | Effect |
| --- | --- |
| `SNIP_DEBUG=1` | Debug output on stderr (`[snip] …`) |
| `SNIP_NODE` | Explicit node path; the launcher prefers it, then `PATH`, then `~/.nvm/versions/node/*` |

## How it works

```
screenshot button ─┐
standalone window ─┼─→ snip/pipeline.py ─→ ocr.run ─→ textproc ─→ translator ─→ render
command line ──────┘        │                (node)   (merge/filter)  (HTTP)     (PIL)
                            └─ with --rect: portal.grab_fullscreen + imaging.crop_to_rect first
```

Decisions worth knowing:

- **Two-pass OCR**: recognise the original image first; if it produced lines with mean confidence ≥ 62 that's it. Otherwise retry at 3× and only keep the retry when it scores higher (dividing bboxes back by the factor). Upscaling a sharp screenshot makes it *worse* — measured — so there is no unconditional upscale.
- **Line merging**: merge only when gap < line height × 0.9, the x ranges overlap, the previous line does not end a sentence, and the next one does not start a sentence or a list item. The old 1.15 threshold merged two paragraphs 48 px apart.
- **Translate by fragment**: Chinese→English sends Han runs only, English→Chinese sends non-Han runs only, and everything else passes through. The whole-block fast path requires non-target content ≤ 15%, so `hello 世界` is not sent as one block.
- **Quality gates**: a Chinese→English result containing Han characters, or an English→Chinese result without any, is discarded. A "garbage line" of 4+ words where more than 60% are ≤ 3 letters is dropped too (OCR loves to emit those from textures).
- **Opaque boxes**: the backing box is opaque; semi-transparent lets the original text bleed through and ghost against the translation. Font size starts from median line height × 0.76, capped by the line band, the next block's top, and the remaining canvas.
- **No widget layout**: Pango breaks lines per character and a height-locked `St.Label` clips the overflow, so the translation is drawn with PIL into an identically sized PNG and blitted back.

Module responsibilities are in the [README's layout section](../README.en.md#layout); the process model,
dependency direction, data contract and invariants are in the [architecture notes](ARCHITECTURE.md) (Chinese).

## Development

```bash
python3 -m unittest discover -s tests -t .   # or npm test; offline, no window
npm run models                              # models only, into tessdata/
ruff check .                                # config in pyproject.toml
```

Test coverage:

| File | Covers |
| --- | --- |
| `tests/test_textproc.py` | Cleaning, line merging, direction filtering, quality gates, bbox preservation |
| `tests/test_translator.py` | Chunking, ordering, fallback to source on failure, Google → MyMemory fallback |
| `tests/test_pipeline.py` | `resolve`, JSON key set, empty result, missing image, `--render` fields |
| `tests/test_render.py` | Same dimensions, non-white pixels, empty/zero-width skips, wrap width |
| `tests/test_cli.py` | `--rect` parsing and defaults |
| `tests/test_clipboard.py` | Empty text is not sent, backend order, fallback on failure, no backend returns False |
| `tests/test_doctor.py` | Pass/fail branches per check, ✗ summary, CJK column padding, exit code |

Editing `extension.js` requires a re-login; when working on `snip/`, run `python3 main.py …` directly — the install directory holds a copy, so re-run `install.sh` to sync it.

To exercise OCR alone:

```bash
node ocr.mjs image.png chi_sim+eng        # one JSON line: text / conf / lines
```

## Troubleshooting

### Run the environment check first

```bash
snip-translate --doctor
```

It inspects everything the runtime actually needs and never installs anything:

```
snip-translate 环境自检
  ✓ Python             3.14.4
  ✓ GTK4 / libadwaita  libadwaita 1.9
  ✓ Pillow             12.1.1
  ✓ Node.js            v26.14.0（需要 18+）
  ✓ OCR 模型           chi_sim, eng
  ✓ tesseract.js       ^7.0.0（node_modules 已就绪）
  ✓ 启动器             /home/u/.local/bin/snip-translate
  ✗ 桌面入口           未安装；./install.sh
  ✓ GNOME 扩展         已安装并启用
  ✓ 配置               没有 config.json，用默认值：ocr_langs=chi_sim+eng, min_confidence=55

1 项待处理：桌面入口
```

Exit code 0 when everything is ready, 1 when a row is ✗ — usable from scripts. On a headless box the
GTK row is ✗, but `--file` does not need GTK and keeps working.

### Turn on logging

```bash
touch /tmp/snip-ext-debug
```

The extension then writes to `/tmp/snip-ext.log`:

```
enable
open: start
open: done
inject: button already present, skip
inject: inserted at 0, row children=2, [sx,sy]=[41,32], visible=true
showImage rect=800,550,1051,461 png=/tmp/snip-overlay-...
```

Delete the file to turn logging off again. For the Python side use `SNIP_DEBUG=1 snip-translate …`.

### Common cases

| Symptom | Cause | Fix |
| --- | --- | --- |
| No「译」button in the toolbar | Extension not loaded | `gnome-extensions info snip-translate@local`; any change to `extension.js` requires a re-login |
| Clicking「译」does nothing | No selection | Drag-select some text first |
| 「选区里没有中文/英文」 (nothing translatable) | Wrong direction, or nothing recognisable | Right-click「译」to switch; or reselect tighter around the text |
| 「缺少 OCR 模型：…」 (model missing) or 「OCR 失败：…」 | Missing model, node cannot start, or recognition crashed | Follow the message; check `ls ~/.local/share/snip-translate/tessdata`; re-run `install.sh` |
| 「OCR 超时（120 秒）」 (OCR timed out) | Large image, or the first model load is slow | Select a smaller area, or retry with `SNIP_OCR_TIMEOUT=300` |
| 「没找到可翻译的图片」 (no image to translate) | No `--file` and `--last` found no screenshot | Pass a file, or take a screenshot first |
| 「图片不存在：…」 (image not found) | The `--file` path does not exist or is not a file | Check the path; relative paths are resolved from the current directory |
| 「抓屏失败：门户没有返回图片」 (capture failed) | Portal stuck, or cancelled | Restart the portal (below), reopen the screenshot UI |
| 「找不到启动器：…」 (launcher not found) | Extension deployed but the program is not installed | Run `./install.sh` in the repo |
| Translation blocks offset | HiDPI scaling | Report it with the `showImage rect=...` log line |
| Window stuck on「正在识别与翻译…」 | The OCR subprocess has not returned yet | Check `SNIP_DEBUG=1` output; the first run loads models, so it is slower |

### Portal screenshot hangs

```bash
systemctl --user restart xdg-desktop-portal.service xdg-desktop-portal-gnome.service
```

No re-login needed after this — just press `Print` again.

### OCR can't read the text

Tesseract struggles with small type, low contrast, and decorative fonts. Options:

- Zoom the page past 150% before selecting
- Keep the selection tight to the text, with little background
- Try swapping `ocr_langs` for mixed content (`chi_sim+eng` ↔ `eng+chi_sim`)
- Feed the image to the CLI and inspect `lines`: `snip-translate --file image.png --json`

## Uninstall

```bash
./uninstall.sh
```

It removes the launcher, the desktop entry and icon, `~/.local/share/snip-translate`, the extension directory, and drops `snip-translate@local` from `enabled-extensions` (when the list cannot be read it skips instead of overwriting your other extensions). Log out and back in and the button is gone.

Manual equivalent:

```bash
rm -f  ~/.local/bin/snip-translate
rm -f  ~/.local/share/applications/snip-translate.desktop
rm -f  ~/.local/share/icons/hicolor/scalable/apps/snip-translate.svg
rm -rf ~/.local/share/snip-translate
rm -rf ~/.local/share/gnome-shell/extensions/snip-translate@local
# then remove snip-translate@local from org.gnome.shell enabled-extensions
```
