# 使用说明

[English](USAGE.en.md) | 简体中文

这份文档讲怎么装、怎么用、出问题怎么查。功能一览和截图看 [README](../README.md)。

## 安装

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

装完**必须注销重登**。GNOME Shell 只在登录时扫描扩展目录，`gnome-extensions disable/enable` 不会重新加载 `extension.js`（GJS 的 ESM 模块有缓存，绕不过去）。

重登后按 `Print`，底部工具栏最右边应该多出一个「译」。

### 装了什么，装在哪

| 位置 | 内容 |
| --- | --- |
| `~/.local/share/snip-translate/` | `main.py`、`snip/` 包、`ocr.mjs`、`node_modules/`、`tessdata/`（模型）、`config.json` |
| `~/.local/bin/snip-translate` | 启动器：把 node 加进 `PATH` 再 `exec python3 …/main.py "$@"` |
| `~/.local/share/gnome-shell/extensions/snip-translate@local/` | `extension.js`、`metadata.json` |
| `~/.local/share/applications/snip-translate.desktop` | 应用列表里的「截译」入口 |
| `~/.local/share/icons/hicolor/scalable/apps/snip-translate.svg` | 上面那个入口的图标 |
| `gsettings org.gnome.shell enabled-extensions` | 追加 `snip-translate@local` |
| `~/.config/snip-translate/direction` | 上次用的方向（GUI 与扩展共用，首次翻译后才有） |

安装脚本分四步，可以反复执行，已有的文件直接复用：

1. **依赖检查**：`python3` + `gi` + `PIL`、Node.js 18+、`npm`、`curl`。缺 Python 依赖会提示
   `sudo apt install python3-gi python3-pil gir1.2-gtk-4.0 gir1.2-adw-1`。
2. **程序文件**：`snip/` 整体覆盖，`main.py`、`ocr.mjs` 覆盖；缺 `config.json` 就写一份默认的。
3. **OCR 模型**：`chi_sim` + `eng`，约 31 MB。仓库里已有 `tessdata/<lang>.traineddata.gz` 就直接复制，
   否则从 GitHub 下载到 `$target.part` 再改名（下载中断不会留下半个文件）。
4. **node 依赖**：`npm install --omit=dev`，然后删掉 Node 用不到的浏览器分支文件
   （`*.wasm.js`、`zlibjs`、`node-fetch` 等，约省 29 MB，删完实测识别正常）；最后写启动器、
   桌面入口和图标，把扩展放进扩展目录并加进 `enabled-extensions`。

装完约 51 MB（node_modules 21 MB + tessdata 30 MB）。

## 三种用法

### 1. 截图界面里翻译（主要用法）

```
Print → 拖选一段文字 → 点「译」
```

截图界面关闭，译文以黑底白字贴在原文位置上。点任意处或按 `Esc` 关掉浮层。

适合：看外文网页、看英文文档、看没有字幕的截图。

### 2. 独立窗口

```bash
snip-translate          # 空状态窗口：拖图进去，或点「打开图片」
snip-translate --last   # 翻译最新的一张截图（两个目录都扫）
```

窗口里的入口：

- **拖放**：把 PNG/JPEG 拖进窗口任意位置
- **打开图片**：右上角按钮或空状态里的主按钮
- **截图翻译**：调系统门户重新框一块（会弹「允许截图」对话框）
- **方向菜单**：左上角，自动 / 中→英 / 英→中 / 中→日
- **复制译文**：右上角，复制成功会 toast 提示
- `Esc` 关窗

方向改过一次就会记住，下次启动、以及截图界面按钮的右键方向都跟着它。

适合：反复翻译同一张图，或者图片不在剪贴板里。

### 3. 命令行

```bash
snip-translate --file 图片.png --json              # 输出 JSON
snip-translate --file 图片.png --json --render     # 额外渲染译文 PNG
snip-translate --file 图片.png --json --direction en2zh
snip-translate --last --json                       # 最新一张截图
snip-translate --last --copy                       # 最新一张截图，译文顺手进剪贴板
snip-translate --doctor                            # 环境自检：依赖、模型、扩展
```

不带任何参数才打开窗口；带任一参数都走命令行。

`--copy` 依次找 `wl-copy`、`xclip`、`xsel`：找到一个就用它，都没有时只在 stderr 提示
「没找到 wl-copy/xclip/xsel，译文未复制」，译文照常打印、退出码不变。

还有一个内部参数 `--rect x,y,w,h`（物理像素），是扩展调用的形式：不走 `--file`，而是自己调门户静默抓全屏再按矩形裁。想复现某次截图翻译时可以手敲：

```bash
snip-translate --rect 800,400,1000,700 --direction zh2en --json --render
```

`--last` 会在这几个目录里找最新的图片（按修改时间）：

```
~/图片/截图  ~/Pictures/Screenshots  ~/图片  ~/Pictures
```

### `--json` 输出

```json
{
  "src": "识别到的原文",
  "trans": "译文",
  "lang": "en",
  "direction": "zh2en",
  "image": "/home/u/图片/截图/选区.png",
  "lines": [
    {"text": "原文一行", "trans": "translated line", "x0": 12, "y0": 30, "x1": 320, "y1": 58}
  ],
  "overlay": "/tmp/snip-overlay-1234-567.png",
  "overlay_size": [760, 260]
}
```

| 字段 | 说明 |
| --- | --- |
| `src` | 清洗后的整段原文 |
| `trans` | 整段译文，行间用 `\n` |
| `lang` | 目标语言（`en`、`zh-CN`、`ja`） |
| `direction` | 实际生效的方向；`auto` 会被落成具体值 |
| `image` | 实际处理的图片路径（`--rect` 时是裁剪后的临时文件） |
| `lines` | 每段的原文、译文与 bbox（物理像素） |
| `overlay` / `overlay_size` | 仅 `--render` 时出现：贴图路径与尺寸 |

没有可翻内容时不返回 `src`/`trans`，而是：

```json
{"empty": true, "message": "选区里没有中文/英文", "direction": "zh2en"}
```

出错时返回 `{"error": "…", "direction": "…"}`，退出码 1；其余情况退出码 0（包括 `empty`）。

## 翻译方向

| 值 | 含义 | 谁能设 |
| --- | --- | --- |
| `auto` | 按识别到的文字猜：汉字超过 25% 或含假名 → 中译英，否则英译中 | GUI 菜单、CLI、配置文件 |
| `zh2en` | 中文译英文 | 全部入口 |
| `en2zh` | 英文译中文 | 全部入口 |
| `zh2ja` | 中文译日文 | 全部入口 |

切换方式：

- **右键点「译」**：按「中→英 → 英→中 → 中→日」循环，按钮上方弹气泡提示
- **独立窗口左上角菜单**：四个方向都能选
- **改方向文件**（GUI 和扩展读的是同一个）：

  ```bash
  echo en2zh > ~/.config/snip-translate/direction
  ```

方向不匹配时不会硬翻。选中中文但方向是 `en2zh`，会提示「选区里没有中文/英文」（整段没有目标语言时是同一句提示）。

中英混排的段落只翻目标语言那部分，另一种语言原样保留：中译英时 `Hello 世界` 只会把「世界」翻掉。

## 配置

`~/.local/share/snip-translate/config.json`（改完下次翻译生效，不用重启）：

```json
{
  "ocr_langs": "chi_sim+eng",
  "min_confidence": 55,
  "font": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
}
```

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `ocr_langs` | `chi_sim+eng` | Tesseract 语言包。`chi_sim` 已含拉丁字符集，`+eng` 对中英混排更稳；对应 `tessdata/<lang>.traineddata.gz` 必须存在 |
| `min_confidence` | `55` | 低于这个置信度的行直接丢弃（OCR 噪声，翻了也是垃圾） |
| `font` | 自动 | 渲染译文字体。留空时依次找 `Noto Sans CJK` → `文泉驿微米黑` → `DejaVu Sans`；都没有就退到 PIL 内置字体（中文会渲染成方块），所以缺字体请装 `fonts-noto-cjk` 或显式指定 |

环境变量：

| 变量 | 作用 |
| --- | --- |
| `SNIP_DEBUG=1` | 往 stderr 打调试信息（`[snip] …`） |
| `SNIP_NODE` | 指定 node 路径；启动器会优先用它，其次 `PATH`，最后扫 `~/.nvm/versions/node/*` |

## 工作原理

```
截图界面按钮 ──┐
独立窗口 ─────┼─→ snip/pipeline.py ─→ ocr.run ─→ textproc ─→ translator ─→ render
命令行 ───────┘        │                  (node)     (合行/过滤)   (HTTP)      (PIL)
                       └─ --rect 时先 portal.grab_fullscreen + imaging.crop_to_rect
```

几个关键决策：

- **OCR 两遍**：先按原图识别；行数有、平均置信度 ≥ 62 就直接用。否则放大 3 倍重试，只有分数更高才采用（并把 bbox 除回倍率）。清晰截图放大反而更糊——实测过，所以不做无条件放大。
- **合行**：gap < 行高 × 0.9、x 方向有重叠、上一行不是句末、下一行不是句子开头/列表项，才合并。阈值原来写 1.15，会把两段间距 48 px 的独立段落并成一段。
- **翻译按片段**：中译英只送汉字片段、英译中只送非汉字片段，其余原样保留；整段只翻一次快路径要求「非目标语言占比 ≤ 15%」，避免把 `hello 世界` 整段送进翻译。
- **质量闸门**：中译英结果里出现汉字、英译中结果里没有汉字，都判定失败并丢弃该行；连续 4 个词以上、且 60% 以上是 ≤ 3 字母短词的「垃圾行」也丢掉（OCR 常把纹理识别成这种）。
- **贴图不透明**：底块不透明，否则原文会从底色里透出来和译文叠成重影。字号从「中位行高 × 0.76」起试，上限是当前行带、下一行顶部、画布剩余高。
- **不做控件排版**：Pango 按字符算换行点，`St.Label` 锁高后多出的行被静默裁掉，所以译文直接用 PIL 画成等大 PNG 再贴回去。

模块职责见 [README 的目录结构](../README.md#目录结构)，进程模型、依赖方向、数据契约和
不能动的约束见 [架构说明](ARCHITECTURE.md)。

## 开发

```bash
python3 -m unittest discover -s tests -t .   # 或 npm test；离线，不开窗口
npm run models                              # 只下模型到 tessdata/，不装扩展
ruff check .                                # 配置见 pyproject.toml
```

测试覆盖：

| 文件 | 覆盖内容 |
| --- | --- |
| `tests/test_textproc.py` | 清洗、合行、方向过滤、质量校验、bbox 保留 |
| `tests/test_translator.py` | 切块、保序、后端失败回原文、Google 失败走 MyMemory |
| `tests/test_pipeline.py` | `resolve`、JSON 键集合、空结果、无图、`--render` 字段 |
| `tests/test_render.py` | 尺寸不变、像素非白、空行/零宽跳过、换行宽度 |
| `tests/test_cli.py` | `--rect` 解析、默认值 |
| `tests/test_clipboard.py` | 空文本不发送、后端顺序、失败回退、无后端返回 False |
| `tests/test_doctor.py` | 各检查项的通过/失败分支、✗ 汇总、中文列宽对齐、退出码 |

改 `extension.js` 要注销重登；改 `snip/` 下代码，开发时直接 `python3 main.py …` 即可，安装目录里是拷贝，要重跑 `install.sh` 才会同步。

想单独调 OCR：

```bash
node ocr.mjs 图片.png chi_sim+eng        # 输出一行 JSON：text / conf / lines
```

## 排查

### 先跑自检

```bash
snip-translate --doctor
```

它把运行时真正会用到的东西挨个查一遍，只读不装：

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

全绿时退出码 0，有 ✗ 时 1，可以直接写进脚本。机器上没装图形界面时 GTK 一项会显示 ✗，
但 `--file` 不需要 GTK，照常能用。

### 打开日志

```bash
touch /tmp/snip-ext-debug
```

之后扩展会往 `/tmp/snip-ext.log` 写：

```
enable
open: start
open: done
inject: button already present, skip
inject: inserted at 0, row children=2, [sx,sy]=[41,32], visible=true
showImage rect=800,550,1051,461 png=/tmp/snip-overlay-...
```

不需要了就把这个文件删掉。Python 侧的调试信息用 `SNIP_DEBUG=1 snip-translate …`。

### 常见情况

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 工具栏没有「译」 | 扩展没加载 | `gnome-extensions info snip-translate@local` 看状态；改过 `extension.js` 必须注销重登 |
| 点「译」没反应 | 没选区域 | 先拖选一段文字 |
| 提示「选区里没有中文/英文」 | 方向不对或选区里没字 | 右键点「译」换方向；或重新框选文字 |
| 提示「缺少 OCR 模型：…」或「OCR 失败：…」 | 模型缺失、node 起不来或识别崩溃 | 按提示处理；`ls ~/.local/share/snip-translate/tessdata`；重跑 `install.sh` |
| 提示「OCR 超时（120 秒）」 | 大图或首次加载模型太慢 | 选区小一点；或 `SNIP_OCR_TIMEOUT=300` 再试 |
| 提示「没找到可翻译的图片」 | 没给 `--file`，`--last` 也没扫到截图 | 指定图片，或先截图 |
| 提示「图片不存在：…」 | `--file` 的路径不存在或不是文件 | 检查路径；相对路径以当前目录为基准 |
| 提示「抓屏失败：门户没有返回图片」 | portal 卡住或用户取消 | 重启 portal（见下）；重开截图界面再试 |
| 提示「找不到启动器：…」 | 扩展部署了但程序没装 | 在仓库里跑 `./install.sh` |
| 译文块位置偏移 | HiDPI 缩放 | 带上日志里的 `showImage rect=...` 那行反馈 |
| 窗口一直显示「正在识别与翻译…」 | OCR 子进程还没返回 | 看 `SNIP_DEBUG=1` 输出；首次跑要加载模型，慢是正常的 |

### portal 截图卡住

```bash
systemctl --user restart xdg-desktop-portal.service xdg-desktop-portal-gnome.service
```

重启后不用注销，直接再按 `Print` 就行。

### OCR 认不出字

Tesseract 对小字号、低对比度、艺术字体都不太行。几个办法：

- 页面放大到 150% 以上再选
- 选区尽量贴着文字边界，别带太多背景
- 中英混排时换 `ocr_langs` 试试（`chi_sim+eng` ↔ `eng+chi_sim`）
- 把图片喂给命令行单独试：`snip-translate --file 图.png --json`，看 `lines` 里到底识别到了什么

## 卸载

```bash
./uninstall.sh
```

它会删掉启动器、桌面入口与图标、`~/.local/share/snip-translate`、扩展目录，并从 `enabled-extensions` 里摘掉 `snip-translate@local`（读不到扩展列表就跳过，不会覆盖你的其它扩展）。注销重登后按钮消失。

手动卸载等价于：

```bash
rm -f  ~/.local/bin/snip-translate
rm -f  ~/.local/share/applications/snip-translate.desktop
rm -f  ~/.local/share/icons/hicolor/scalable/apps/snip-translate.svg
rm -rf ~/.local/share/snip-translate
rm -rf ~/.local/share/gnome-shell/extensions/snip-translate@local
# 再从 org.gnome.shell enabled-extensions 里去掉 snip-translate@local
```
