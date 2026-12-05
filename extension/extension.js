// 截图翻译 —— GNOME Shell 扩展
//
// 职责边界很清楚：扩展只做两件事
//   1. 在系统截图界面里插一个字典按钮
//   2. 把 Python 端渲染好的 PNG 贴到选区位置上
//
// 排版（字号、换行、块高）全部在 PIL 里算完，扩展不参与。
// 之前用 St.Label 逐行贴合踩了太多坑：测量语义不一致、超框静默裁切、
// PANGO 换行点算不准。改成贴图之后，所见即所得。

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Screenshot from 'resource:///org/gnome/shell/ui/screenshot.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const LOG_PATH = '/tmp/snip-ext.log';
// 想看日志就 `touch /tmp/snip-ext-debug`，平时不写盘
const DEBUG_FLAG = '/tmp/snip-ext-debug';

// 右键按这个顺序循环。改这里要同步 docs/USAGE.md 的方向表
const DIRECTIONS = [
    {id: 'zh2en', label: '中→英'},
    {id: 'en2zh', label: '英→中'},
    {id: 'zh2ja', label: '中→日'},
];

function log(msg) {
    if (!GLib.file_test(DEBUG_FLAG, GLib.FileTest.EXISTS))
        return;
    try {
        const file = Gio.File.new_for_path(LOG_PATH);
        const stream = file.append_to(Gio.FileCreateFlags.NONE, null);
        stream.write_all(
            `${GLib.DateTime.new_now_local().format('%H:%M:%S')} ${msg}\n`, null);
        stream.close(null);
    } catch (e) {
        // 日志写不进去不影响功能
    }
}

function directionPath() {
    return GLib.build_filenamev(
        [GLib.get_user_config_dir(), 'snip-translate', 'direction']);
}

function launcherPath() {
    return GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'snip-translate']);
}

export default class SnipTranslateExtension extends Extension {
    enable() {
        this._btn = null;
        this._dirTip = null;
        this._dirTipId = 0;
        this._dir = this._loadDirection();
        this._overlay = null;
        this._grab = null;

        // Main.screenshotUI 是懒创建的，扩展 enable 时可能还不存在，
        // 所以 patch 原型上的 open，而不是实例。
        this._proto = Screenshot.ScreenshotUI.prototype;
        this._origOpen = this._proto.open;

        const self = this;
        this._proto.open = async function (...args) {
            log('open: start');
            const ui = this;
            try {
                await self._origOpen.apply(this, args);
                log('open: done');
            } finally {
                // 等一帧再插。open() 里刚做完 stage 截图和布局，
                // 立刻 insert 可能插进一个还没排版的容器里，尺寸为 0 看不见。
                GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                    try {
                        self._inject(ui);
                    } catch (e) {
                        logError(e, 'snip-translate: inject failed');
                        log(`inject threw: ${e}`);
                    }
                    return GLib.SOURCE_REMOVE;
                });
            }
        };
        log('enable');
    }

    disable() {
        if (this._proto && this._origOpen) {
            this._proto.open = this._origOpen;
            this._proto = null;
            this._origOpen = null;
        }
        if (this._btn) {
            this._btn.destroy();
            this._btn = null;
        }
        this._clearDirTip();
        this._hideOverlay();
        log('disabled');
    }

    _loadDirection() {
        try {
            const [ok, data] = GLib.file_get_contents(directionPath());
            if (ok) {
                const v = new TextDecoder().decode(data).trim();
                if (DIRECTIONS.some(d => d.id === v))
                    return v;
            }
        } catch (e) {
            // 首次运行没有配置文件
        }
        return 'zh2en';
    }

    _saveDirection() {
        try {
            GLib.mkdir_with_parents(GLib.path_get_dirname(directionPath()), 0o755);
            GLib.file_set_contents(directionPath(), this._dir);
        } catch (e) {
            logError(e, 'snip-translate: save direction failed');
        }
    }

    // 按钮塞进 _showPointerButtonContainer 的 index 0。
    // _bottomRowContainer 用的是 Clutter.BinLayout，两个子项都铺满整行，
    // 直接插进去会被压在底下看不见。
    _inject(ui) {
        if (!ui) {
            log('inject: ui is null');
            return;
        }
        // 截图界面每次关闭都会连带销毁按钮。这里不能只看引用是否为空：
        // 销毁后的 actor 仍然是个非空对象，第二次打开会被误判成「已注入」。
        if (this._btn) {
            let alive = false;
            try {
                alive = this._btn.get_parent() !== null;
            } catch (e) {
                alive = false;
            }
            if (alive) {
                log('inject: button already present, skip');
                return;
            }
            this._btn = null;
        }

        const row = ui._showPointerButtonContainer || ui._shotCastContainer;
        log(`inject: pointer=${!!ui._showPointerButtonContainer} cast=${!!ui._shotCastContainer} row=${row ? 'ok' : 'NULL'}`);
        if (!row)
            return;

        // 用文字而不是图标：accessories-dictionary-symbolic 在 Yaru/Adwaita 的
        // symbolic 目录里都解析不到，St.Icon 会渲染成空白，按钮看得见位置却看不见内容。
        const btn = new St.Button({
            style_class: 'screenshot-ui-shot-cast-button',
            can_focus: true,
            child: new St.Label({
                text: '译',
                y_align: Clutter.ActorAlign.CENTER,
                style: 'font-size: 13px; font-weight: 600; padding: 0 2px;',
            }),
        });

        btn.connect('clicked', () => {
            this._translate(ui).catch(e => logError(e, 'snip-translate: translate failed'));
        });

        // 右键循环切换方向，不额外占工具栏位置
        btn.connect('button-press-event', (_a, ev) => {
            if (ev.get_button() !== 3)
                return Clutter.EVENT_PROPAGATE;
            this._cycleDirection(btn);
            return Clutter.EVENT_STOP;
        });
        btn.tooltip_text = `翻译选区（右键切换方向：${this._dirLabel()}）`;

        btn.connect('destroy', () => {
            if (this._btn === btn)
                this._btn = null;
        });

        row.insert_child_at_index(btn, 0);
        log(`inject: inserted at 0, row children=${row.get_n_children()}, `
            + `[sx,sy]=${JSON.stringify(btn.get_size().map(Math.round))}, `
            + `visible=${btn.visible}`);
        this._btn = btn;
    }

    _dirLabel() {
        const d = DIRECTIONS.find(x => x.id === this._dir);
        return d ? d.label : '中→英';
    }

    _cycleDirection(btn) {
        const idx = DIRECTIONS.findIndex(d => d.id === this._dir);
        const next = DIRECTIONS[(idx + 1) % DIRECTIONS.length];
        if (!next)
            return;

        this._dir = next.id;
        this._saveDirection();
        if (btn)
            btn.tooltip_text = `翻译选区（右键切换方向：${next.label}）`;
        this._flashDir(btn, next.label);
    }

    _clearDirTip() {
        if (this._dirTip) {
            this._dirTip.remove_all_transitions();
            this._dirTip.destroy();
            this._dirTip = null;
        }
        if (this._dirTipId) {
            GLib.source_remove(this._dirTipId);
            this._dirTipId = 0;
        }
    }

    // 方向提示挂在 uiGroup 上用绝对坐标定位，不参与截图 UI 的布局，
    // 这样不会把工具栏其它按钮顶开
    _flashDir(btn, text) {
        if (!btn)
            return;

        this._clearDirTip();

        const tip = new St.Label({
            text,
            style: 'color: #ffffff;' +
                'background-color: rgba(20,21,26,0.94);' +
                'border-radius: 9px;' +
                'padding: 3px 9px;' +
                'font-size: 13px;' +
                'font-weight: 500;',
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.START,
        });

        const layer = Main.layoutManager.uiGroup ?? Main.uiGroup;
        layer.add_child(tip);
        this._dirTip = tip;

        const [bx, by] = btn.get_transformed_position();
        const [bw, bh] = btn.get_size();
        const [, th] = tip.get_preferred_height(-1);
        tip.set_position(
            Math.round(bx + bw + 8),
            Math.round(by + (bh - th) / 2));

        tip.set_pivot_point(0.5, 0.5);
        tip.set_scale(0.7, 0.7);
        tip.set_opacity(0);
        tip.ease({
            scale_x: 1.0,
            scale_y: 1.0,
            opacity: 255,
            duration: 140,
            mode: Clutter.AnimationMode.EASE_OUT_BACK,
        });

        this._dirTipId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, () => {
            this._dirTipId = 0;
            if (this._dirTip === tip) {
                this._dirTip = null;
                tip.ease({
                    opacity: 0,
                    duration: 120,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    onComplete: () => tip.destroy(),
                });
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    async _translate(ui) {
        // rect 是逻辑坐标，给浮层定位用；phys 是物理像素，给 Python 那边裁剪用。
        const rect = ui._getSelectedGeometry(false);
        const phys = ui._getSelectedGeometry(true);
        if (!rect || !phys || phys[2] < 8 || phys[3] < 8) {
            log('translate: bad geometry');
            return;
        }

        ui.close();
        this._runTranslate(rect, phys);
    }

    _runTranslate(rect, phys) {
        this._showOverlay(rect, '识别中…');

        // 截图交给 Python 用 portal 抓全屏再裁：shell 这边的 composite_to_stream
        // 在 GNOME 50 上裁出来的图是空白小图，pass 纹理和几何对不齐。
        let proc;
        try {
            proc = Gio.Subprocess.new(
                [launcherPath(), '--json', '--render',
                    '--direction', this._dir,
                    '--rect', phys.map(v => Math.round(v)).join(',')],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
        } catch (e) {
            // 启动器不存在时 Gio 会同步抛错；不接住的话浮层永远停在「识别中…」
            logError(e, 'snip-translate: spawn failed');
            this._showOverlay(rect, '找不到启动器：' + launcherPath() + '\n先运行仓库里的 install.sh');
            return;
        }

        proc.communicate_utf8_async(null, null, (p, res) => {
            let data;
            try {
                const [, out] = p.communicate_utf8_finish(res);
                data = JSON.parse((out || '').trim());
            } catch (e) {
                this._showOverlay(rect, `翻译失败：${e.message}`);
                return;
            }

            if (data.error) {
                this._showOverlay(rect, `翻译失败：${data.error}`);
                return;
            }
            if (data.empty) {
                this._showOverlay(rect, data.message || '没有可翻译的内容');
                return;
            }

            // 正常情况下后端总是返回渲染好的 PNG；
            // 只有 PIL 那步炸了才会走到纯文本面板。
            if (data.overlay)
                this._showImage(rect, data.overlay);
            else
                this._showOverlay(rect, data.trans || data.src || '（无结果）');
        });
    }

    // 把和选区同尺寸的透明 PNG 贴上去。
    // 两级加载：St.Image 走图标主题读文件；不行再让 TextureCache 造 actor。
    _showImage(rect, overlayPath) {
        this._hideOverlay();

        const [sx, sy, sw, sh] = rect;
        const x = Math.round(sx);
        const y = Math.round(sy);
        const w = Math.max(1, Math.round(sw));
        const h = Math.max(1, Math.round(sh));

        const overlay = new St.Widget({
            reactive: true,
            style: 'background-color: rgba(0,0,0,0.01);',
        });
        overlay.set_size(global.stage.width, global.stage.height);
        overlay.set_position(0, 0);

        const holder = new St.Widget({x, y, width: w, height: h});
        overlay.add_child(holder);

        this._overlay = overlay;
        this._mount(overlay);

        const file = Gio.File.new_for_path(overlayPath);
        log(`showImage rect=${x},${y},${w},${h} png=${overlayPath}`);

        // GNOME 50 的 St 没有 Image 构造器（试过会抛 "Image is not a constructor"），
        // 能用的只有 TextureCache.load_file_async —— 它返回一个 ClutterActor，
        // 加载在内部异步完成，直接 add_child 即可，没有 finish 回调。
        try {
            const cache = St.TextureCache.get_default();
            const actor = cache.load_file_async(file, w, h, 1, 1.0);
            if (!actor)
                throw new Error('null actor');
            holder.add_child(actor);
        } catch (e) {
            log(`load_file_async failed: ${e.message}`);
            log('image load failed');
        }
    }

    // 整块文本面板：用于「识别中…」、错误提示，以及渲染失败时的降级
    _showOverlay(rect, text) {
        this._hideOverlay();

        const [x, y, w, h] = rect;
        const width = Math.max(w, 240);

        const overlay = new St.Widget({
            reactive: true,
            style: 'background-color: rgba(0,0,0,0.01);',
        });
        overlay.set_size(global.stage.width, global.stage.height);
        overlay.set_position(0, 0);
        this._overlay = overlay;

        const panel = new St.BoxLayout({
            vertical: true,
            reactive: true,
            style: 'background-color: rgba(18,19,24,0.96);' +
                'border-radius: 12px; padding: 12px 14px;' +
                'border: 1px solid rgba(255,255,255,0.10);',
        });
        panel.set_width(width);
        // 面板自己吞掉点击，避免点译文就把浮层关了
        panel.connect('button-press-event', () => Clutter.EVENT_STOP);

        const label = new St.Label({
            text,
            style: 'color: #ffffff; font-size: 15px;',
        });
        label.clutter_text.set_line_wrap(true);
        label.clutter_text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR);
        label.set_width(width - 28);
        panel.add_child(label);

        const bar = new St.BoxLayout({
            style: 'margin-top: 8px;',
            x_align: Clutter.ActorAlign.END,
        });
        const copyBtn = new St.Button({
            style_class: 'screenshot-ui-shot-cast-button',
            can_focus: false,
            child: new St.Icon({
                icon_name: 'edit-copy-symbolic',
                icon_size: 14,
            }),
        });
        copyBtn.connect('clicked', () => {
            St.Clipboard.get_default().set_text(
                St.ClipboardType.CLIPBOARD, this._lastText || '');
            copyBtn.child.icon_name = 'object-select-symbolic';
            GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1200, () => {
                copyBtn.child.icon_name = 'edit-copy-symbolic';
                return GLib.SOURCE_REMOVE;
            });
        });
        bar.add_child(copyBtn);
        panel.add_child(bar);

        overlay.add_child(panel);
        this._mount(overlay);

        // 优先放在选区下方；放不下就翻到上方
        const [, natH] = panel.get_preferred_height(width);
        let py = y + h + 8;
        if (py + natH > global.stage.height - 8)
            py = Math.max(8, y - natH - 8);
        panel.set_position(x, py);

        this._lastText = text;
    }

    // 挂到 uiGroup、抢模态、绑定关闭手势
    _mount(overlay) {
        const group = Main.layoutManager.uiGroup ?? Main.uiGroup;
        group.add_child(overlay);
        this._grab = Main.pushModal(overlay);

        overlay.connect('button-press-event', () => {
            this._hideOverlay();
            return Clutter.EVENT_STOP;
        });
        overlay.connect('key-press-event', (_a, ev) => {
            if (ev.get_key_symbol() === Clutter.KEY_Escape) {
                this._hideOverlay();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        if (this._grab)
            overlay.grab_key_focus();
    }

    _hideOverlay() {
        if (this._grab) {
            Main.popModal(this._grab);
            this._grab = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
    }

    // 把选区合成成 PNG。窗口模式和选区模式分开处理，
    // 窗口模式的 geometry 用 [-1,-1] 表示整张。
}
