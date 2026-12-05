# snip-translate

[English](README.en.md) | 简体中文

给 GNOME 截图界面加一个「译」按钮：框选屏幕上的文字，译文直接盖在原文位置上。

![GNOME 50](https://img.shields.io/badge/GNOME-50-blue) ![Wayland](https://img.shields.io/badge/session-Wayland-green) ![license](https://img.shields.io/badge/license-MIT-yellow)

![效果](docs/hero.png)

## 安装

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

装完**注销重登**（GNOME Shell 只在登录时扫描扩展目录）。不需要 sudo，全部装在 `~/.local`，约 51 MB。

## 用法

![工具栏里的译按钮](docs/translate-button.png)

底部那排「选区 / 屏幕 / 窗口」是系统原生的，红圈里这个 **译** 是本工具加的。

1. `Print` 打开截图界面
2. 拖选一段文字
3. 点「译」
4. `Esc` 或点任意处关闭

**右键点「译」** 在「中→英」和「英→中」之间切换，默认中译英。

## 特性

- **逐块贴合**：译文的坐标和字号都跟着原文块走
- **按方向过滤**：中译英时只翻中文，英文原样保留；整行没有目标语言就跳过
- **跨行合并**：一段话被排到多行时先合并再翻，不在换行处切断句子
- **三种入口**：截图界面按钮、独立窗口 `snip-translate`、命令行 `--file IMG`

## 组成

| 文件 | 作用 |
| --- | --- |
| `extension/` | GNOME Shell 扩展，负责注入按钮、取选区、贴译文图 |
| `ocr.mjs` | tesseract.js，输出行级文本和坐标 |
| `main.py` | OCR → 合并段落 → 翻译 → 用 PIL 把译文渲染成 PNG |
| `translate.py` | 翻译后端，Google 免费端点 + MyMemory 兜底 |
| `install.sh` | 装依赖、下模型、生成启动器、启用扩展 |

## 原理

1. 扩展 patch `ScreenshotUI.prototype.open`，在截图界面注入按钮
2. 点按钮后把选区矩形传给 `snip-translate --rect`，由 Python 调 portal 抓全屏再用 PIL 裁剪
3. 译文渲染成和选区同尺寸的透明 PNG，扩展把它贴回原位

不做文字选择、不做控件排版，就是为了让位置和字号算得准——Pango 的换行点按字符算，`St.Label` 锁高后多出的行会被静默裁掉。

## 限制

- 只测过 GNOME Shell 50 / Wayland，用到的都是私有成员，Shell 升级可能失效
- 改扩展代码必须注销重登，`disable/enable` 不重读 `extension.js`
- 小字号、低对比度、艺术字体识别不稳
- 列表、表格、双栏排版可能被误合并
- 翻译走非官方免费端点，高频调用可能被限流

## 更多

安装细节、配置项、排查方法和常见报错见 **[使用说明](docs/USAGE.md)**。

## 许可

MIT。第三方：tesseract.js（Apache-2.0）、语言模型（Apache-2.0）、GNOME Shell 扩展 API（GPL-2.0+，未复制其源码）。
