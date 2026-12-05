# snip-translate

[English](README.en.md) | 简体中文

给 GNOME 截图界面加一个「译」按钮：框选屏幕上的文字，译文直接盖在原文位置上。

![GNOME 50](https://img.shields.io/badge/GNOME-50-blue) ![Wayland](https://img.shields.io/badge/session-Wayland-green) ![license](https://img.shields.io/badge/license-MIT-yellow) ![python](https://img.shields.io/badge/python-3.10%2B-blue)

![效果](docs/hero.png)

## 特性

- **逐块贴合**：每个译文块的坐标、字号都跟着原文走，不是把整段话堆在角落
- **按方向过滤**：中译英时只翻中文片段，英文原样保留；整行没有目标语言就跳过
- **跨行合并**：一段话被排到多行时先合并再翻，不在换行处切断句子
- **四个入口**：截图界面的「译」按钮、独立窗口（拖图 / 打开图片 / 重新截图）、命令行 `--file`、内部 `--rect`
- **纯本地识别**：OCR 在本地跑 tesseract.js，图片不出机器；只有识别出的文字会发给翻译端点
- **装得干净**：全在 `~/.local`，不需要 sudo，`uninstall.sh` 一键删干净

## 安装

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

装完**注销重登**（GNOME Shell 只在登录时扫描扩展目录）。不需要 sudo，全部装在 `~/.local`，约 51 MB（其中 31 MB 是 OCR 模型）。装完应用列表里会多一个「截译」，从那里也能直接开窗口。

依赖：GNOME Shell 50 / Wayland、Python 3.10+ 且带 `gi` 与 `PIL`、Node.js 18+、`curl`。缺什么 `install.sh` 会直接告诉你对应的 `apt install` 命令。

## 用法

![工具栏里的译按钮](docs/translate-button.png)

### 截图界面

底部那排「选区 / 屏幕 / 窗口」是系统原生的，红圈里这个 **译** 是本工具加的。

1. `Print` 打开截图界面
2. 拖选一段文字
3. 点「译」
4. `Esc` 或点任意处关闭

**右键点「译」** 在「中→英 → 英→中 → 中→日」之间循环，默认中译英（方向会记住，和独立窗口、命令行共用同一个配置文件）。

### 独立窗口

```bash
snip-translate
```

窗口默认停在空状态：可以把图片拖进去，也可以点「打开图片」；点「截图翻译」会调系统门户重新截一张。方向菜单里有「自动 / 中→英 / 英→中 / 中→日」。

```bash
snip-translate --last          # 直接翻译最新一张截图
```

### 命令行

```bash
snip-translate --file 图片.png --json              # 输出 JSON
snip-translate --file 图片.png --json --render     # 额外渲染译文贴图 PNG
snip-translate --file 图片.png --direction en2zh   # 指定方向
snip-translate --last --copy                       # 翻译最新截图并复制译文
snip-translate --doctor                            # 环境自检：依赖、模型、扩展
```

`--copy` 依次尝试 `wl-copy` / `xclip` / `xsel`；都没有时只在 stderr 提示一句，不影响译文输出。

`--doctor` 打一张带 ✓/✗ 的检查表（Python、GTK、Pillow、Node、OCR 模型、tesseract.js、启动器、桌面入口、扩展），
全绿时退出码 0，否则 1 —— 翻译不出来时先跑它。

字段说明、退出码和排查方法见 **[使用说明](docs/USAGE.md)**。

## 工作原理

1. 扩展 patch `ScreenshotUI.prototype.open`，在截图界面注入按钮
2. 点按钮后把选区矩形传给 `snip-translate --rect`：Python 调 portal 抓全屏，再用 PIL 裁出选区
3. OCR 出每行文字和 bbox，合并成段落、按方向翻译，最后用 PIL 把译文渲染成和选区等大的 PNG
4. 扩展把这张 PNG 原位贴回截图上

译文是画出来的图片，不是叠控件：Pango 按字符算换行点，`St.Label` 锁高后多出的行会被静默裁掉。自己画意味着位置和字号只算一次，且与最终像素完全一致。

## 目录结构

```
snip-translate/
├── main.py              CLI 入口：只做参数解析与分发
├── snip/                Python 包，下层不 import 上层
│   ├── config.py        路径、config.json、node 定位
│   ├── translator.py    翻译后端：Google 免费端点 + MyMemory 兜底
│   ├── textproc.py      清洗、合行、方向过滤、质量校验（纯函数）
│   ├── imaging.py       PIL 裁剪与放大
│   ├── ocr.py           node ocr.mjs 子进程，行级文本 + bbox
│   ├── render.py        排版并渲染译文贴图
│   ├── pipeline.py      图 → 结果 dict，CLI 与 GUI 共用
│   ├── portal.py        xdg-desktop-portal 截图
│   ├── doctor.py        环境自检（--doctor），只读
│   └── ui.py            GTK4 + libadwaita 窗口
├── ocr.mjs              tesseract.js worker（只往 stdout 写一行 JSON）
├── extension/           GNOME Shell 扩展：按钮、选区、贴图
├── tests/               标准库 unittest，71 个用例，离线可跑
├── scripts/models.sh    下载 OCR 模型到 tessdata/
├── scripts/check.sh     compileall + unittest + 有 ruff 就 lint
├── assets/              应用图标（desktop entry 用）
├── install.sh           依赖检查 → 部署 → 模型 → node 依赖 → 启动器、桌面入口、扩展
├── uninstall.sh         删程序、桌面入口、图标、扩展，并从 enabled-extensions 摘掉自己
├── docs/                使用说明、架构说明与截图
├── package.json         node 依赖与 npm 脚本（models / ocr / test）
├── pyproject.toml       仅 ruff 配置
└── LICENSE
```

## 开发

```bash
./scripts/check.sh                          # compileall + 单测 + 有 ruff 就 lint
python3 -m unittest discover -s tests -t .   # 或 npm test
npm run models                              # 只下模型，不装扩展
ruff check .                                # 配置见 pyproject.toml
```

想改代码先看 **[架构说明](docs/ARCHITECTURE.md)**：进程模型、模块依赖、数据契约和不能动的约束都在那里。

测试不联网、不开窗口：翻译后端和 OCR 都被 monkeypatch 掉，渲染只验证像素与尺寸。

改 `extension.js` 必须注销重登，`gnome-extensions disable/enable` 不会重读。改 `snip/` 下代码时直接跑仓库里的 `python3 main.py …`；`~/.local/share/snip-translate` 里是拷贝，装好的那份要重跑 `install.sh` 才会更新。

## 限制

- 只测过 GNOME Shell 50 / Wayland，用到的都是私有成员，Shell 升级可能失效
- 小字号、低对比度、艺术字体识别不稳
- 列表、表格、双栏排版可能被误合并
- 翻译走非官方免费端点，高频调用可能被限流
- 中日（`zh2ja`）没有译文校验：Google 把中文原样返回时也会显示，识别不出来
- 公共端点没有术语表，专有名词每次译法可能不同

## 许可

MIT。第三方：tesseract.js（Apache-2.0）、语言模型（Apache-2.0）、GNOME Shell 扩展 API（GPL-2.0+，未复制其源码）。
