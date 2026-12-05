"""GTK4 + libadwaita 界面。

两种入口：点「截图翻译」调门户重截一张，或者拖/选本地图片。识别和翻译都在
后台线程跑，结果通过 GLib.idle_add 回到主线程，界面不会卡住。

窗口用 Gtk.Stack 管四个页面：idle（空状态）/ loading / result / error。
"""
from __future__ import annotations

import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import config, pipeline, portal  # noqa: E402

DIRECTION_LABELS = {
    "auto": "自动",
    "zh2en": "中 → 英",
    "en2zh": "英 → 中",
    "zh2ja": "中 → 日",
}

CSS = """
.snip-source { font-size: 0.86em; opacity: 0.70; }
.snip-trans { font-size: 1.10em; }
.snip-meta { font-size: 0.78em; opacity: 0.55; }
"""

_css_done = False


def _install_css():
    """CSS 只注册一次。注册多次会叠加，字号一次比一次大。"""
    global _css_done
    if _css_done:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    _css_done = True


class TranslateWindow(Adw.ApplicationWindow):
    """主窗口：一个 Stack 管三种状态，结果区只做展示和复制。"""

    def __init__(self, app, direction=None):
        super().__init__(application=app, title="截译")
        self.set_default_size(600, 480)
        self.direction = direction or config.saved_direction()
        self._image = None
        self._last = None
        self._build()
        self._setup_keys()
        self._setup_dnd()
        self._refresh_direction()

    # ---- 构建 -------------------------------------------------------------
    def _build(self):
        header = Adw.HeaderBar()

        self._copy_btn = Gtk.Button(
            icon_name="edit-copy-symbolic", tooltip_text="复制译文", sensitive=False
        )
        self._copy_btn.connect("clicked", self._copy)
        header.pack_end(self._copy_btn)

        capture = Gtk.Button(icon_name="camera-photo-symbolic", tooltip_text="重新截图")
        capture.connect("clicked", self._capture)
        header.pack_end(capture)

        open_btn = Gtk.Button(icon_name="document-open-symbolic", tooltip_text="打开图片")
        open_btn.connect("clicked", self._pick_file)
        header.pack_end(open_btn)

        self._dir_button = Gtk.MenuButton(tooltip_text="翻译方向")
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        for value, label in DIRECTION_LABELS.items():
            button = Gtk.Button(label=label, halign=Gtk.Align.FILL)
            button.add_css_class("flat")
            button.connect("clicked", lambda _b, v=value: self._set_direction(v))
            box.append(button)
        popover.set_child(box)
        self._dir_button.set_popover(popover)
        header.pack_start(self._dir_button)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.add_named(self._build_idle(), "idle")
        self.stack.add_named(self._build_loading(), "loading")
        self.stack.add_named(self._build_result(), "result")
        self.stack.add_named(self._build_error(), "error")
        self.stack.set_visible_child_name("idle")

        self.toasts = Adw.ToastOverlay()
        self.toasts.set_child(self.stack)
        self.toasts.set_vexpand(True)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(self.toasts)
        self.set_content(view)

    def _build_idle(self):
        """没有图片时的首页。别让窗口一开就转圈，那是加载中不是空状态。"""
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
        )
        icon = Gtk.Image(icon_name="scanner-symbolic")
        icon.set_pixel_size(72)
        icon.add_css_class("dim-label")

        label = Gtk.Label(label="把图片拖进来，或点右上角「打开图片」\n截图界面里点「译」可以直接翻译选区")
        label.add_css_class("dim-label")
        label.set_justify(Gtk.Justification.CENTER)

        open_btn = Gtk.Button(label="打开图片")
        open_btn.add_css_class("suggested-action")
        open_btn.set_halign(Gtk.Align.CENTER)
        open_btn.connect("clicked", self._pick_file)

        shoot_btn = Gtk.Button(label="截图翻译")
        shoot_btn.add_css_class("flat")
        shoot_btn.set_halign(Gtk.Align.CENTER)
        shoot_btn.connect("clicked", self._capture)

        box.append(icon)
        box.append(label)
        box.append(open_btn)
        box.append(shoot_btn)
        return box

    def _build_loading(self):
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
            vexpand=True,
        )
        self._spinner = Gtk.Spinner()
        self._spinner.set_size_request(28, 28)
        box.append(self._spinner)
        box.append(Gtk.Label(label="正在识别与翻译…", css_classes=["snip-meta"]))
        return box

    def _build_result(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(18)

        self._src_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self._src_label.add_css_class("snip-source")
        self._trans_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self._trans_label.add_css_class("snip-trans")
        self._meta_label = Gtk.Label(xalign=0, wrap=True)
        self._meta_label.add_css_class("snip-meta")

        box.append(Gtk.Separator())
        box.append(self._src_label)
        box.append(Gtk.Separator())
        box.append(self._trans_label)
        box.append(self._meta_label)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.set_child(box)
        return scroller

    def _build_error(self):
        self._err_label = Gtk.Label(
            wrap=True,
            justify=Gtk.Justification.CENTER,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
            max_width_chars=42,
            vexpand=True,
        )
        return self._err_label

    # ---- 交互 -------------------------------------------------------------
    def _setup_keys(self):
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.add_controller(key)

    def _on_key(self, _ctrl, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _setup_dnd(self):
        """拖图进来。Gdk.FileList 接多选，Gio.File 接单选，两种都注册。"""
        try:
            many = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
            many.connect("drop", self._on_drop_list)
            self.add_controller(many)
        except (TypeError, AttributeError):
            pass
        single = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        single.connect("drop", self._on_drop_file)
        self.add_controller(single)

    def _on_drop_list(self, _target, value, _x, _y):
        try:
            files = value.get_files()
        except AttributeError:
            return False
        return self._open_first(files)

    def _on_drop_file(self, _target, value, _x, _y):
        return self._open_first([value])

    def _open_first(self, files):
        for item in files or []:
            path = item.get_path() if hasattr(item, "get_path") else str(item)
            if path and os.path.isfile(path):
                self._start(path=path)
                return True
        return False

    def _pick_file(self, _button=None):
        dialog = Gtk.FileDialog()
        dialog.set_title("选择要翻译的图片")

        images = Gtk.FileFilter()
        images.set_name("图片")
        for mime in ("image/png", "image/jpeg", "image/webp", "image/bmp"):
            images.add_mime_type(mime)

        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(images)
        dialog.set_filters(filters)
        dialog.set_default_filter(images)

        def done(_dialog, result):
            try:
                gfile = dialog.open_finish(result)
            except GLib.Error:
                return  # 用户取消，什么都不用做
            if gfile:
                self._start(path=gfile.get_path())

        dialog.open(self, None, done)

    def _refresh_direction(self):
        self._dir_button.set_label(DIRECTION_LABELS.get(self.direction, "自动"))

    def _set_direction(self, direction):
        if direction == self.direction:
            return
        self.direction = direction
        config.save_direction(direction)  # 扩展读同一个文件
        self._refresh_direction()
        if self._image:
            self._start(path=self._image)

    def _copy(self, _button=None):
        if not self._last:
            return
        self.get_clipboard().set(self._last.get("trans") or "")
        self.toasts.add_toast(Adw.Toast.new("译文已复制"))

    # ---- 流程 -------------------------------------------------------------
    def _start(self, path=None, rect=None):
        self._image = path
        self._spinner.start()
        self.stack.set_visible_child_name("loading")
        direction = self.direction

        def work():
            try:
                result = pipeline.translate_image(
                    path=path, direction=direction, do_render=False, rect=rect
                )
            except Exception as exc:  # noqa: BLE001 - 任何异常都要变成界面提示
                result = {"error": str(exc)}
            GLib.idle_add(self._done, result)

        threading.Thread(target=work, daemon=True).start()

    def _capture(self, _button=None):
        self._spinner.start()
        self.stack.set_visible_child_name("loading")
        direction = self.direction

        def work():
            try:
                path = portal.screenshot_interactive()
            except Exception as exc:  # noqa: BLE001
                GLib.idle_add(self._done, {"error": str(exc)})
                return
            if not path:
                GLib.idle_add(self._done, {"error": "抓屏失败：门户没有返回图片"})
                return
            try:
                result = pipeline.translate_image(path=path, direction=direction)
            except Exception as exc:  # noqa: BLE001
                result = {"error": str(exc)}
            GLib.idle_add(self._done, result)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, result):
        self._spinner.stop()
        if result.get("error"):
            self._fail(result["error"])
            return False
        if result.get("empty"):
            self._fail(result.get("message") or pipeline.EMPTY_MESSAGE)
            return False

        self._last = result
        self._src_label.set_text(result.get("src") or "")
        self._trans_label.set_text(result.get("trans") or "")
        meta = f"{len(result.get('lines') or [])} 段 · {DIRECTION_LABELS.get(result.get('direction'), '')}"
        self._meta_label.set_text(meta)
        self._copy_btn.set_sensitive(True)
        self.stack.set_visible_child_name("result")
        return False

    def _fail(self, message):
        self._last = None
        self._copy_btn.set_sensitive(False)
        self._err_label.set_text(str(message))
        self.stack.set_visible_child_name("error")


class App(Adw.Application):
    """应用本体。窗口只建一次，第二次 activate 直接 present 已有窗口。

    app id 固定成 io.github.sniptranslate.App（原来是补了个 pid）：.desktop 的
    StartupWMClass 才对得上，从应用列表再点一次也会复用已有窗口而不是开新的。
    """

    def __init__(self):
        super().__init__(
            application_id="io.github.sniptranslate.App",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        _install_css()

    def do_activate(self):
        if self.window is None:
            self.window = TranslateWindow(self)
            self.window.connect("destroy", self._on_window_gone)
        self.window.present()

    def _on_window_gone(self, _window):
        self.window = None


def run(argv=None):
    """启动界面，阻塞到窗口关闭。"""
    return App().run(argv or ["snip-translate"])
