"""XDG 门户截图。

Wayland 下应用拿不到别的窗口画面，只有门户这条路。GNOME 会弹一次
「允许截图」的系统对话框，选完把文件路径给我们。

要点：先注册超时源再进事件循环。原实现把 GLib.timeout_add 写在 loop.run()
之后，那行代码永远不会执行，等待界面没响应时会一直挂住。
"""
from __future__ import annotations

import os
import secrets
import shutil
import time
import uuid

import gi

gi.require_version("GLib", "2.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import config  # noqa: E402

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
IFACE = "org.freedesktop.portal.Screenshot"
# Response 信号挂在 Request 接口上，不是发起请求的 Screenshot 接口。
# 按 Screenshot 订阅永远匹配不到，只会一路等到 RESPONSE_TIMEOUT。
REQUEST_IFACE = "org.freedesktop.portal.Request"

CALL_TIMEOUT = 8      # D-Bus 调用本身
RESPONSE_TIMEOUT = 240  # 等用户在系统弹窗里点确定


def _request(interactive):
    """发一次截图请求，返回拿到的文件路径；失败返回 None。"""
    context = GLib.MainContext.new()
    context.push_thread_default()
    loop = GLib.MainLoop(context)
    state = {"done": False, "uri": "", "error": ""}
    timeout_id = 0
    subscription = 0

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        token = "snip" + uuid.uuid4().hex
        sender = (bus.get_unique_name() or "").lstrip(":").replace(".", "_")
        request_path = f"{PORTAL_PATH}/request/{sender}/{token}"

        def on_response(_conn, _sender, _path, _iface, _signal, params):
            code, results = params.unpack()
            if code == 0:
                state["uri"] = results.get("uri", "")
            else:
                state["error"] = f"用户取消或门户返回 code {code}"
            state["done"] = True
            loop.quit()
            return False

        subscription = bus.signal_subscribe(
            PORTAL,
            REQUEST_IFACE,
            "Response",
            request_path,
            None,
            Gio.DBusSignalFlags.NONE,
            on_response,
        )

        def on_called(conn, result):
            nonlocal subscription
            try:
                handle = conn.call_finish(result).unpack()[0]
            except GLib.Error as exc:
                # 请求没发出去（比如门户没装）就不用再等 Response 了
                state["error"] = exc.message
                state["done"] = True
                loop.quit()
                return
            # 门户理论上按 handle_token 生成路径，但它也有权给别的句柄。
            # 对不上就按真实句柄重订阅，否则一样是傻等到超时。
            if handle and handle != request_path:
                config.dbg(f"portal: handle {handle} != predicted {request_path}")
                if subscription:
                    try:
                        bus.signal_unsubscribe(subscription)
                    except GLib.Error:
                        pass
                subscription = bus.signal_subscribe(
                    PORTAL,
                    REQUEST_IFACE,
                    "Response",
                    handle,
                    None,
                    Gio.DBusSignalFlags.NONE,
                    on_response,
                )

        options = {
            "handle_token": GLib.Variant("s", token),
            "interactive": GLib.Variant("b", bool(interactive)),
            "modal": GLib.Variant("b", False),
        }
        bus.call(
            PORTAL,
            PORTAL_PATH,
            IFACE,
            "Screenshot",
            GLib.Variant("(sa{sv})", ("", options)),
            GLib.VariantType.new("(o)"),
            Gio.DBusCallFlags.NONE,
            CALL_TIMEOUT * 1000,
            None,
            on_called,
        )

        def on_timeout():
            state["error"] = state["error"] or "等待截图响应超时"
            loop.quit()
            return False

        # 必须在 loop.run() 之前注册，否则这一行要等循环退出才执行
        timeout_id = GLib.timeout_add_seconds(RESPONSE_TIMEOUT, on_timeout)
        loop.run()
    finally:
        if timeout_id:
            GLib.source_remove(timeout_id)
        if subscription:
            try:
                Gio.bus_get_sync(Gio.BusType.SESSION, None).signal_unsubscribe(subscription)
            except GLib.Error:
                pass
        context.pop_thread_default()

    if state["uri"]:
        return _copy_local(state["uri"])
    if state["error"]:
        # 用户点了取消（或门户根本没起来）：不能拿旧截图凑数
        config.dbg(f"portal: {state['error']}")
        return None

    # 个别桌面不返回 uri 但会往图片目录里丢文件；只在请求成功时才兜底找
    return _recent_capture()


def _copy_local(uri):
    """把门户给的 file:// URI 复制进自己的临时目录，返回新路径。"""
    parts = GLib.filename_from_uri(uri)
    source = parts[0] if parts else ""
    if not source or not os.path.exists(source):
        return None
    name = f"snip-shot-{os.getpid()}-{secrets.token_hex(3)}{os.path.splitext(source)[1] or '.png'}"
    target = os.path.join(config.PORTAL_SHOT_DIR, name)
    try:
        shutil.copyfile(source, target)
    except OSError:
        return source
    return target


def _recent_capture():
    """兜底：找 10 秒内新出现的截图文件。"""
    now = time.time()
    best, best_mtime = None, 0.0
    for folder in {config.PORTAL_SHOT_DIR, config.SHOT_DIR}:
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for entry in entries:
            if not entry.lower().endswith((".png", ".jpg", ".jpeg")):
                continue
            path = os.path.join(folder, entry)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if now - mtime < 10 and mtime > best_mtime:
                best, best_mtime = path, mtime
    return best


def screenshot_interactive():
    """让用户自己框一块（没有 --rect 时的默认路径）。"""
    return _request(interactive=True)


def grab_fullscreen():
    """静默抓整屏。--rect 场景用：选区已经在扩展里框好了。"""
    return _request(interactive=False)
