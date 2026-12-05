# 使用说明

[English](USAGE.en.md) | 简体中文

这份文档讲怎么装、怎么用、出问题怎么查。功能介绍看 [README](../README.md)。

## 安装

```bash
git clone https://github.com/hzTNT/snip-translate.git
cd snip-translate
./install.sh
```

装完**必须注销重登**。GNOME Shell 只在登录时扫描扩展目录，`gnome-extensions disable/enable` 不会重新加载 `extension.js`（GJS 的 ESM 模块有缓存，绕不过去）。

重登后按 `Print`，底部工具栏最右边应该多出一个「译」。

## 三种用法

### 1. 截图界面里翻译（主要用法）

```
Print → 拖选一段文字 → 点「译」
```

截图界面关闭，译文以黑底白字贴在原文位置上。点任意处或按 `Esc` 关掉浮层。

适合：看外文网页、看英文文档、看没有字幕的截图。

### 2. 独立窗口

```bash
snip-translate          # 打开空窗口，拖图片进去
snip-translate --last   # 翻译最新的一张截图（两个目录都扫）
```

窗口里有「打开图片」按钮，也可以把图片直接拖进窗口。

适合：反复翻译同一张图，或者图片不在剪贴板里。

### 3. 命令行

```bash
snip-translate --file 图片.png --json              # 输出 JSON
snip-translate --file 图片.png --json --render     # 额外渲染译文 PNG
snip-translate --file 图片.png --json --direction en2zh
```

还有一个内部参数 `--rect x,y,w,h`，是扩展调用的形式：不走 `--file`，而是自己调 portal 抓全屏再按矩形裁。想复现某次截图翻译时可以手敲：

```bash
snip-translate --rect 800,400,1000,700 --direction zh2en --json --render
```

`--json` 输出的结构：

```json
{
  "src": "识别到的原文",
  "trans": "译文",
  "lang": "zh-CN",
  "lines": [{"text": "...", "trans": "...", "x0": 0, "y0": 0, "x1": 100, "y1": 20}],
  "overlay": "/tmp/snip-overlay-1234.png"
}
```

## 翻译方向

默认「中 → 英」。切换方式：

- **右键点「译」**：在「中 → 英」和「英 → 中」之间循环，按钮上方弹气泡提示
- **改配置文件**：

  ```bash
  echo en2zh > ~/.config/snip-translate/direction
  ```

| 值 | 含义 |
| --- | --- |
| `zh2en` | 中文译英文 |
| `en2zh` | 英文译中文 |

方向不匹配时不会硬翻。选中中文但方向是 `en2zh`，会提示「选区里没有英文」；反之提示「选区里没有中文」。

中英混排的段落，只翻目标语言那部分，另一种语言原样保留。

## 配置

`~/.local/share/snip-translate/config.json`：

```json
{
  "ocr_langs": "chi_sim+eng"
}
```

| 键 | 说明 |
| --- | --- |
| `ocr_langs` | Tesseract 语言包。`chi_sim` 已包含拉丁字符集，加 `+eng` 对中英混排更稳 |

改完不用重启任何东西，下次翻译就生效。

## 排查

### 打开日志

```bash
touch /tmp/snip-ext-debug
```

之后扩展会往 `/tmp/snip-ext.log` 写：

```
enable
open: start
open: done
inject: pointer=true cast=true row=ok
inject: inserted at 0, row children=2, [sx,sy]=[41,32], visible=true
showImage rect=800,550,1051,461 png=/tmp/snip-overlay-...
```

不需要了就把这个文件删掉。

### 常见情况

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 工具栏没有「译」 | 扩展没加载 | `gnome-extensions info snip-translate@local` 看状态；改过 `extension.js` 必须注销重登 |
| 点「译」没反应 | 没选区域 | 先拖选一段文字 |
| 提示「选区里没有英文/中文」 | 方向不对 | 右键点「译」切换 |
| 提示「图里没有找到可识别的文字」 | 字太小或太糊 | 放大页面再选，或选对比度高的区域 |
| 提示「截屏失败，请重试」 | portal 卡住 | `systemctl --user restart xdg-desktop-portal xdg-desktop-portal-gnome` |
| 译文块位置偏移 | HiDPI 缩放 | 反馈一下，带上 `showImage rect=...` 那行日志 |

### portal 截图卡住

```
systemctl --user restart xdg-desktop-portal.service xdg-desktop-portal-gnome.service
```

重启后不用注销，直接再按 `Print` 就行。

### OCR 认不出字

Tesseract 对小字号、低对比度、艺术字体都不太行。几个办法：

- 页面放大到 150% 以上再选
- 选区尽量贴着文字边界，别带太多背景
- 中英混排时换 `ocr_langs` 试试

## 卸载

```bash
rm -rf ~/.local/share/snip-translate
rm -f ~/.local/bin/snip-translate
rm -f ~/.local/share/applications/snip-translate.desktop
rm -rf ~/.local/share/gnome-shell/extensions/snip-translate@local
```

然后从 `org.gnome.shell enabled-extensions` 里去掉 `snip-translate@local`，注销重登。
