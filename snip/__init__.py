"""snip-translate 的内部实现。

模块自下而上，下层不 import 上层：

    config      路径、配置、node 定位 —— 只有这里算「东西在哪」
    translator  翻译后端（纯 urllib，可单测）
    textproc    文本清洗、合行、方向过滤（纯函数，可单测）
    imaging     PIL 图像工具：裁剪、放大
    render      PIL 排版出图（可单测）
    ocr         node + tesseract.js 子进程
    pipeline    图片进、结果出：OCR → 清洗 → 翻译 → 渲染
    portal      xdg-desktop-portal 截图（唯一依赖 Gio/GLib 的非 UI 代码）
    clipboard  系统剪贴板（wl-copy / xclip / xsel，失败返回 False）
    doctor      --doctor 的环境自检（只读）
    ui          GTK/Adw 窗口
"""

__version__ = "1.2.0"
