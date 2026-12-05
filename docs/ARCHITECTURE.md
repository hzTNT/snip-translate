# 架构说明

这份文档写给要改代码的人：进程怎么分工、数据长什么样、哪些约束不能动。
用户向的用法在 [USAGE.md](USAGE.md)。

## 进程模型

    GNOME Shell（扩展进程）
      └─ extension.js  patch ScreenshotUI，注入「译」按钮
           │  Gio.Subprocess（argv 传方向 + 物理像素选区）
           ▼
    ~/.local/bin/snip-translate（sh 启动器，把 node 补进 PATH）
      └─ python3 main.py --json --render --rect …
           ├─ snip/portal.py    D-Bus 门户静默抓整屏（Gio 主循环，仅 --rect 需要）
           ├─ snip/imaging.py   PIL 裁剪 / 放大重试
           ├─ snip/ocr.py       subprocess → node ocr.mjs（tesseract.js）
           │                       └─ 独立进程，跑完即退，平时不占内存
           ├─ snip/textproc.py  清洗 → 合行 → 逐行翻译 → 质量闸门
           ├─ snip/translator.py HTTPS（Google → MyMemory 回退）
           └─ snip/render.py    PIL 画不透明底块 + 白字，导出 PNG

图形界面（不带参数启动）在同一进程里多一层 GTK：`snip/ui.py` 直接调用
`snip/pipeline.py`，和命令行走完全相同的代码路径，所以两边结果一致。

## 模块依赖

    config   ← 被所有模块引用，自己不 import 任何 snip 模块
    translator ← config
    textproc   ← config（只用到 dbg）
    imaging    ← 无
    ocr        ← config, imaging
    render     ← config, textproc（只借 HAN_CHAR 判断标点）
    portal     ← config
    pipeline   ← config, imaging, ocr, render, textproc, translator（portal 惰性 import）
    ui         ← config, pipeline, portal
    clipboard  ← 标准库
    doctor     ← config（只读，不碰 pipeline）

依赖是单向的：`pipeline` 是唯一把各模块串起来的地方，`ui` 和 `main` 都只碰它。
加功能时优先在 pipeline 里接，不要把编排逻辑塞回 ui 或 main。

## 一次截图翻译的时序

1. 用户框选后点「译」，扩展取 `ui._getSelectedGeometry(false/true)` 拿到逻辑/物理两块矩形。
2. `ui.close()` 关掉截图界面，`Gio.Subprocess` 起启动器，参数带 `--rect` 物理矩形。
3. Python 侧 `portal.grab_fullscreen()` 走门户静默抓全屏——Wayland 下拿不到别的窗口画面。
   门户弹一次系统授权框；用户取消则返回 None，直接报「抓屏失败」，不会拿旧截图凑数。
4. `imaging.crop_to_rect` 按矩形裁剪；小于 4px 直接当空选区。
5. `ocr.run` 先按原图识别，行均置信度 < 62 才放大 3 倍重试，并且只有分数更高时才采用。
6. `textproc.merge_lines` 把 OCR 的碎片行合成段落：间距 < 行高×0.9、横向重叠、
   上行不以句末标点收尾、下行不以引号/括号开头。
7. `translate_lines` 逐行翻译：先删汉字之间的空格，再按方向只翻目标片段；
   整段非目标语言 ≤ 15% 时走整段快路径。译文过质量闸门才保留。
8. `render_overlay` 把译文写进 PNG，`render` 返回路径与画布尺寸。
9. 扩展收到 JSON，用 `St.TextureCache` 把 PNG 贴回原位置；失败则退化成文本浮层。

## 数据契约

`--json` 输出就是 `pipeline.translate_image()` 的返回值，字段表见
[USAGE.md 的「--json 输出」](USAGE.md#--json-输出)。三条形态：

- 成功：`src / trans / lang / direction / lines / image`，加 `--render` 时多 `overlay` 与 `overlay_size`
- 空选区：`{"empty": true, "message": …, "direction": …}`，退出码 0
- 出错：`{"error": …}`，退出码 1

扩展只读 `error / empty / overlay / overlay_size` 四个字段，其余字段给人和调试用。
改字段时先看扩展会不会被破坏。

## 不能动的约束

- **底块必须不透明**。半透明会让原文从底色里透出来，和译文叠成重影；这是视觉上最刺眼的问题。
- **不要把译文做成 GTK 控件**。Pango 按字符换行、`St.Label` 锁高裁剪，译文一长就被切掉；
  画成图片才能精确控制换行、字号和底块。
- **OCR 不默认放大**。清晰截图放大后 LANCZOS 反而让字符变糊，实测错字更多。
- **汉字之间的空格要先删**。tesseract 中文模型常输出「戬 图 取 词」，不删的话每行只翻一两个字。
- **方向由扩展保存**（`~/.config/snip-translate/direction`），GUI 和 CLI 也读同一个文件，
  三处行为才不会打架。
- **扩展的按钮引用要判存活**。截图界面每次关闭都会销毁按钮，`this._btn` 仍非空，
  第二次打开会误判「已注入」。用 `get_parent()` 判活，并监听 `destroy`。
- **启动器找不到时不能同步抛错**。`Gio.Subprocess.new` 抛错会让浮层永远停在「识别中…」，
  必须接住并提示先跑 `install.sh`。

## 测试策略

`tests/` 用标准库 unittest，不联网、不开窗：

- OCR 与翻译后端全部 mock，测的是切分、合行、闸门这些纯逻辑；
- 渲染测尺寸与像素（底块确实盖住了原文），不比对整张图；
- CLI 只测参数解析，不真的启动门户；
- 环境自检把 `subprocess.run` 和 `config.BASE` 换掉，测的是判定逻辑与排版，不是这台机器。

跑法：`./scripts/check.sh`（compileall + unittest + 有 ruff 就 lint）。
71 个用例在 100 毫秒内跑完，改一行就能立刻验证。

## 加东西的位置

| 想做的事 | 改哪里 |
| --- | --- |
| 加翻译后端 | `translator._translate_chunk` 里加一个分支，失败继续回退 |
| 加语言方向 | `pipeline.DIRECTIONS` + `ui.DIRECTION_LABELS` + 扩展 `DIRECTIONS` |
| 换字体 / 调字号 | `render.FONT_CANDIDATES`、`base = median * 0.76`、`LINE_RATIO` |
| 调合并松紧 | `textproc.merge_lines` 里的 `0.9` 倍行高 |
| 加环境检查项 | `snip/doctor.py` 加一个 `check_*`，再挂进 `collect()`，顺手补一条测试 |
| 改 OCR 重试门槛 | `ocr.RETRY_CONF`（当前 62） |
| 加 CLI 开关 | `main.build_parser` + `pipeline.translate_image` 参数 |

## 已知取舍

- 选区在 HiDPI 下要乘缩放比，扩展传的是物理像素；缩放比变了（换显示器）需要重新框选。
- `zh2ja` 没有质量闸门（`translation_ok` 对日语直接放行），Google 返回原文时无法识别。
- 门户截图每次都要用户授权一次，做不到「连续截图」的无感体验。
- 翻译走公共端点，断网或限流时会退化成原文，此时质量闸门会把整段判空。
