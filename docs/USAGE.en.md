# Usage

English | [简体中文](USAGE.md)

How to install, use, and troubleshoot. For what it does, see the [README](../README.en.md).

## Install

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

**You must log out and back in afterwards.** GNOME Shell scans extension directories only at login, and `gnome-extensions disable/enable` does not reload `extension.js` — GJS caches ESM modules and there is no way around it.

After logging back in, press `Print`. A「译」button should appear at the right end of the bottom toolbar.

## Three ways to use it

### 1. From the screenshot UI (the main path)

```
Print → drag-select a block of text → click「译」
```

The screenshot UI closes and the translation is laid over the original as white-on-dark blocks. Click anywhere or press `Esc` to dismiss.

Good for: foreign-language web pages, English docs, screenshots without subtitles.

### 2. Standalone window

```bash
snip-translate          # empty window, drag an image in
snip-translate --last   # translate the newest screenshot (both folders are scanned)
```

The window has an "Open image" button, and you can drag an image straight onto it.

Good for: translating the same image repeatedly, or when the image isn't in the clipboard.

### 3. Command line

```bash
snip-translate --file image.png --json              # JSON output
snip-translate --file image.png --json --render     # also render the overlay PNG
snip-translate --file image.png --json --direction en2zh
```

There is also an internal `--rect x,y,w,h` form, which is what the extension calls: instead of `--file`, it grabs the whole screen through the portal and crops to the rectangle. Handy for reproducing a translation:

```bash
snip-translate --rect 800,400,1000,700 --direction zh2en --json --render
```

The `--json` shape:

```json
{
  "src": "recognized source text",
  "trans": "translation",
  "lang": "zh-CN",
  "lines": [{"text": "...", "trans": "...", "x0": 0, "y0": 0, "x1": 100, "y1": 20}],
  "overlay": "/tmp/snip-overlay-1234.png"
}
```

## Translation direction

The default is Chinese → English. Two ways to change it:

- **Right-click「译」** — cycles between Chinese→English and English→Chinese, with a bubble showing the new direction
- **Edit the config file:**

  ```bash
  echo en2zh > ~/.config/snip-translate/direction
  ```

| Value | Meaning |
| --- | --- |
| `zh2en` | Chinese to English |
| `en2zh` | English to Chinese |

When the direction doesn't match the content, nothing is force-translated. Selecting Chinese with `en2zh` selected yields "no English in the selection", and vice versa.

In mixed Chinese/English paragraphs, only the target language is translated; the other is left untouched.

## Configuration

`~/.local/share/snip-translate/config.json`:

```json
{
  "ocr_langs": "chi_sim+eng"
}
```

| Key | Meaning |
| --- | --- |
| `ocr_langs` | Tesseract language packs. `chi_sim` already covers the Latin character set; adding `+eng` helps with mixed Chinese/English |

Takes effect on the next translation, no restart needed.

## Troubleshooting

### Turn on logging

```bash
touch /tmp/snip-ext-debug
```

The extension then writes to `/tmp/snip-ext.log`:

```
enable
open: start
open: done
inject: pointer=true cast=true row=ok
inject: inserted at 0, row children=2, [sx,sy]=[41,32], visible=true
showImage rect=800,550,1051,461 png=/tmp/snip-overlay-...
```

Delete the file to turn logging off again.

### Common cases

| Symptom | Cause | Fix |
| --- | --- | --- |
| No「译」button in the toolbar | Extension not loaded | Check `gnome-extensions info snip-translate@local`; any change to `extension.js` requires a re-login |
| Clicking「译」does nothing | No selection | Drag-select some text first |
| "no English/Chinese in the selection" | Wrong direction | Right-click「译」to switch |
| "no recognizable text in the image" | Text too small or blurry | Zoom the page in, or select a higher-contrast area |
| "screenshot failed, please retry" | Portal stuck | `systemctl --user restart xdg-desktop-portal xdg-desktop-portal-gnome` |
| Translation blocks offset | HiDPI scaling | Report it with the `showImage rect=...` log line |

### Portal screenshot hangs

```
systemctl --user restart xdg-desktop-portal.service xdg-desktop-portal-gnome.service
```

No re-login needed after this — just press `Print` again.

### OCR can't read the text

Tesseract struggles with small type, low contrast, and decorative fonts. Options:

- Zoom the page past 150% before selecting
- Keep the selection tight to the text, with little background
- Try a different `ocr_langs` for mixed Chinese/English

## Uninstall

```bash
rm -rf ~/.local/share/snip-translate
rm -f ~/.local/bin/snip-translate
rm -f ~/.local/share/applications/snip-translate.desktop
rm -rf ~/.local/share/gnome-shell/extensions/snip-translate@local
```

Then remove `snip-translate@local` from `org.gnome.shell enabled-extensions` and log out and back in.
