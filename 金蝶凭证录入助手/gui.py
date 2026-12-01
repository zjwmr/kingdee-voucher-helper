# -*- coding: utf-8 -*-
"""
gui.py —— 金蝶凭证录入助手（图形界面）
========================================

一个窗口，五步填完：
    ① 科目代码
    ② 勾辅助核算项目（有几个就勾几个）
    ③ 勾有没有产品数量
    ④ 粘贴数据（data_switch 的列表 / Excel 复制 / CSV，三种都认）
    ⑤ 指一下每列是什么，点「空跑检查」，确认后点「开始录入」

设计原则
--------
· 界面上只放「每次都要变」的东西；不变的（摘要 '..'、逐步回车、收尾键、节奏）焊在 engine.py 里。
· 数据只进来一次，三个凭证共用 —— 从根上消灭「三个副本改漏一处」的问题。
· 空跑检查一个键都不按，是给非程序员用的安全带。
· 真正按键前必须二次确认，并且明确提示「另一边要先手工填好」。

直接运行：  python gui.py
"""

from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, simpledialog, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import engine                                              # noqa: E402
import guard                                               # noqa: E402
import templates as TPL                                    # noqa: E402
from guard import Guard, GuardError, Journal               # noqa: E402


def app_dir() -> str:
    """
    程序所在目录。

    ★ 打包成单文件 exe 之后，__file__ 指向的是临时解包目录（_MEIPASS），
      程序一退出就被清掉 —— 日志和断点写在那儿等于没写。
      所以这种情况下要用 exe 自己的位置，日志才会留在看得见的地方。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


LOG_DIR = os.path.join(app_dir(), "日志")

# 版本标识 —— 每次重新打包 exe 时改这里。
# 为什么需要它：曾经发生过「跑的是旧版 exe、却拿着新代码的现象排查」这种乌龙，
# 白折腾一轮。有了这个标识，界面上和日志里都能一眼确认手上是哪个版本。
APP_VERSION = "2026-11-29.1"

# 步骤的两种类型（界面上显示的文字）
KIND_FIELD = "录入数据"
KIND_KEY = "按键"

# ============================================================
# 视觉规则（照 Ant Design / Carbon 的 token 抄，别自己发挥）
# ============================================================
# 颜色：一个主色 + 三级灰。多一个颜色界面就乱一分。
# 两套主题共用同一组 key —— 换主题只是换这张表，代码里不许再写死颜色。
THEMES = {
    "light": {
        "bg":         "#f0f2f5",   # 页面底色（卡片浮在它上面）
        "surface":    "#ffffff",   # 卡片
        "border":     "#d9d9d9",   # 描边
        "text":       "#262626",   # 主文字
        "muted":      "#8c8c8c",   # 次要文字
        "primary":    "#1677ff",   # 主色
        "primary_on": "#0958d9",   # 主色按下
        "header":     "#fafafa",   # 表头
        "hover":      "#f5f5f5",   # 悬停
        "pressed":    "#ebebeb",
        "field":      "#ffffff",   # 输入框内部
        "track_off":  "#bfbfbf",   # 开关关闭时的轨道
        "log_bg":     "#ffffff",
        "log_fg":     "#595959",
    },
    "dark": {
        "bg":         "#141414",
        "surface":    "#1f1f1f",
        "border":     "#3a3a3a",
        "text":       "#e6e6e6",
        "muted":      "#9a9a9a",
        "primary":    "#177ddc",
        "primary_on": "#0e6bc0",
        "header":     "#262626",
        "hover":      "#2a2a2a",
        "pressed":    "#333333",
        "field":      "#141414",
        "track_off":  "#4a4a4a",
        "log_bg":     "#1a1a1a",
        "log_fg":     "#bfbfbf",
    },
}
# 间距：一律用 8 的倍数（4 / 8 / 12 / 16 / 24），不要写 5、7、13 这种数
PAD_XS, PAD_S, PAD_M, PAD_L = 4, 8, 12, 16
# 圆角半径：**轻微**圆角，保留方正感。再大就不是这个工具的气质了。
RADIUS = 6
FONT_UI = "App.UI"        # 命名字体：改一处字号，全界面跟着变
FONT_TITLE = "App.Title"
FONT_MONO = "App.Mono"
BASE_W, BASE_H = 1240, 840      # 缩放基准（scale=1）
SCALE_MIN, SCALE_MAX = 0.75, 1.6


def _round_points(x0, y0, x1, y1, r, steps=8):
    """
    圆角矩形的轮廓点（顺时针）。给 create_polygon 用。

    ★ 为什么不用 ttk 的图片元素做圆角：那条路试过，控件会被撑高、
      文字被挤扁，而且半径 6 在 125% 缩放下几乎看不出来。
      自己画多边形，半径想多大就多大，还不改任何布局。
    """
    import math
    pts = []
    for cx, cy, a0 in ((x0 + r, y0 + r, 180),
                       (x1 - r, y0 + r, 270),
                       (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, 90)):
        for i in range(steps + 1):
            a = math.radians(a0 + 90 * i / steps)
            pts.append(cx + r * math.cos(a))
            pts.append(cy + r * math.sin(a))
    return pts


def _round_photo(size, radius, fill, border, outer):
    """
    生成一张「圆角矩形」图片，供 ttk 的 image 元素做 9 宫格拉伸。

    为什么不用别的方法：
      · ttk 控件本身没有圆角属性（clam 主题画的是直角）
      · 用 Canvas 逐个自绘控件会打乱现有布局
      · 因此走 ttk 的 image element：一张图 + border 切片，控件尺寸随意变都还是圆角

    ★ 没有 alpha 通道，所以四角直接填「外层底色」outer。
      这意味着：卡片的外角填页面底色，输入框的外角填卡片底色 —— 调用时要给对。
    """
    img = tk.PhotoImage(width=size, height=size)
    img.put(outer, to=(0, 0, size, size))
    r = radius
    for y in range(size):
        for x in range(size):
            # 判断这个像素落在四个角里的哪一个
            cx = r if x < r else (size - 1 - r if x > size - 1 - r else None)
            cy = r if y < r else (size - 1 - r if y > size - 1 - r else None)
            if cx is None or cy is None:
                inside, edge = True, False
            else:
                dx, dy = x - cx, y - cy
                d2 = dx * dx + dy * dy
                inside = d2 <= r * r
                edge = inside and d2 > (r - 1.4) ** 2
            if not inside:
                continue                      # 保持 outer
            img.put(border if edge else fill, to=(x, y))
    return img


class _Painted:
    """自绘控件的公共部分：登记到 App，切主题时统一重画。"""

    def _register_painted(self, app):
        """
        登记到 App，切主题时统一重画。

        ★ 方法名不能叫 register —— tkinter 的 Misc.register 会把它盖掉，
          结果控件压根没登记，切主题时它们不重绘（暗色下留一块白底）。
        """
        try:
            app._painted.append(self)
        except Exception:
            pass

    def set_scale(self, scale):
        """默认实现：不需要缩放的控件什么都不做。"""
        pass


class ToggleSwitch(tk.Canvas, _Painted):
    """
    开关（胶囊 + 滑块 + 状态文字）。

    为什么不用 Checkbutton：clam 勾上之后画出来是个「⊠」，
    看不出是开还是关，也看不出这个开关到底在控制什么。
    这里直接把状态写成文字："小写" / "原样"。
    """

    W, H = 84, 22

    def __init__(self, master, variable, app, bg, on_change=None):
        self.app = app
        self.var = variable
        self._on_change = on_change
        super().__init__(master, width=self.W, height=self.H,
                         highlightthickness=0, bd=0, background=bg)
        self.bind("<Button-1>", self._toggle)
        self.bind("<MouseWheel>", lambda e: "break")   # 别让滚轮改变它
        self._register_painted(app)
        self.repaint()

    def _toggle(self, _e=None):
        self.var.set(not self.var.get())
        self.repaint()
        if self._on_change:
            self._on_change()

    def repaint(self):
        pal = self.app.pal
        self.configure(background=pal["surface"])
        self.delete("all")
        on = bool(self.var.get())
        k = getattr(self, "s", 1.0)
        x0, y0 = round(1 * k), round(4 * k)
        w, h = round(30 * k), round(14 * k)
        r = h / 2
        # 轨道（胶囊）
        self._pill(x0, y0, x0 + w, y0 + h, r,
                   pal["primary"] if on else pal["track_off"])
        # 滑块
        cx = (x0 + w - r) if on else (x0 + r)
        pad = round(2 * k)
        self.create_oval(cx - r + pad, y0 + pad, cx + r - pad, y0 + h - pad,
                         fill="#ffffff", outline="")
        # 状态文字：说人话，别用符号
        self.create_text(x0 + w + round(8 * k), (self.H * k) / 2, anchor="w",
                         text="小写" if on else "原样",
                         fill=pal["text"] if on else pal["muted"],
                         font=FONT_UI)

    def set_scale(self, scale):
        self.s = scale
        self.configure(width=round(self.W * scale),
                       height=round(self.H * scale))

    def _pill(self, x0, y0, x1, y1, r, color):
        self.create_oval(x0, y0, x0 + 2 * r, y1, fill=color, outline="")
        self.create_oval(x1 - 2 * r, y0, x1, y1, fill=color, outline="")
        self.create_rectangle(x0 + r, y0, x1 - r, y1, fill=color, outline="")


class Stepper(tk.Canvas, _Painted):
    """
    次数步进器：◀ 2 ▶

    为什么替掉 Spinbox：Spinbox 是系统控件，直角、而且滚轮会同时
    改变数值 + 滚动左侧整栏（双触发）。这里自己画，滚轮只管数值。
    """

    W, H = 72, 24

    def __init__(self, master, variable, app, bg, lo=1, hi=10, on_change=None):
        self.app = app
        self.var = variable
        self.lo, self.hi = lo, hi
        self._on_change = on_change
        super().__init__(master, width=self.W, height=self.H,
                         highlightthickness=0, bd=0, background=bg)
        self.bind("<Button-1>", self._click)
        # ★ 2026-11-28 删掉滚轮改数值：实用性低，还容易误触。
        #   现在滚轮落到这个控件上不会改值，左栏照常滚动（见 _bind_wheel）。
        self._register_painted(app)
        self.repaint()

    def _value(self):
        try:
            return int(self.var.get())
        except (TypeError, ValueError):
            return self.lo

    def _set(self, v):
        v = max(self.lo, min(self.hi, int(v)))
        if str(v) != self.var.get():
            self.var.set(str(v))
            if self._on_change:
                self._on_change()
        self.repaint()

    def _click(self, e):
        self._set(self._value() + (1 if e.x > self.W / 2 else -1))

    def repaint(self):
        pal = self.app.pal
        self.configure(background=pal["surface"])
        self.delete("all")
        k = getattr(self, "s", 1.0)
        w, h = round(self.W * k), round(self.H * k)
        mid = h / 2
        # 两侧 − / + 只画字符，不画框 —— 一框一框的反而更乱
        self.create_text(round(10 * k), mid, text="−", fill=pal["muted"],
                         font=FONT_TITLE)
        self.create_text(w - round(10 * k), mid, text="+", fill=pal["muted"],
                         font=FONT_TITLE)
        self.create_text(w / 2, mid, text=f"× {self._value()}",
                         fill=pal["text"], font=FONT_UI)

    def set_scale(self, scale):
        self.s = scale
        self.configure(width=round(self.W * scale),
                       height=round(self.H * scale))

    def _round_rect(self, x0, y0, x1, y1, r, fill, outline):
        self.create_oval(x0, y0, x0 + 2 * r, y0 + 2 * r, fill=fill, outline=outline)
        self.create_oval(x1 - 2 * r, y0, x1, y0 + 2 * r, fill=fill, outline=outline)
        self.create_oval(x0, y1 - 2 * r, x0 + 2 * r, y1, fill=fill, outline=outline)
        self.create_oval(x1 - 2 * r, y1 - 2 * r, x1, y1, fill=fill, outline=outline)
        self.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline="")
        self.create_rectangle(x0, y0 + r, x1, y1 - r, fill=fill, outline="")
        self.create_line(x0 + r, y0, x1 - r, y0, fill=outline)
        self.create_line(x0 + r, y1, x1 - r, y1, fill=outline)


class Card(tk.Canvas, _Painted):
    """
    圆角卡片。内容放在 .body 里（一个 ttk.Frame）。

    ttk.LabelFrame 画出来永远是直角，而且没有圆角属性 ——
    所以这里用 Canvas 自己画底：一个圆角多边形 + 一行标题，
    再把内容 frame 用 create_window 贴上去。

    高度跟着内容走：body 一改高，卡片就重新算高度。
    """

    PAD_X = 14
    TOP = 36          # 标题占的高度
    RADIUS = 12       # ★ 半径给到 12，6 根本看不出来

    def __init__(self, master, title, app, bottom=12):
        self.app = app
        self.title = title
        self._bottom0 = bottom
        self._bottom = bottom
        self.s = 1.0
        self.pad_x, self.top, self.radius = self.PAD_X, self.TOP, self.RADIUS
        self._h = 0
        super().__init__(master, highlightthickness=0, bd=0, takefocus=0,
                         background=app.pal["bg"], width=200)
        self.body = ttk.Frame(self, style="Card.TFrame")
        self._win = self.create_window(self.pad_x, self.top,
                                       window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._on_body)
        self.bind("<Configure>", lambda e: self.redraw())
        self.configure(height=self.top + 40 + bottom)
        self._register_painted(app)
        # 首次布局：canvas 还没拿到真实宽度，等一拍再画
        self.after_idle(self.redraw)

    def set_scale(self, scale):
        self.s = scale
        self.pad_x = max(8, round(self.PAD_X * scale))
        self.top = max(24, round(self.TOP * scale))
        self.radius = max(4, round(self.RADIUS * scale))
        self._bottom = max(6, round(self._bottom0 * scale))
        self.itemconfigure(self._win, x=self.pad_x, y=self.top)
        self.redraw()

    def _on_body(self, _e=None):
        want = self.body.winfo_reqheight() + self.top + self._bottom
        if abs(want - self._h) > 1:
            self._h = want
            self.configure(height=want)
        # ★ Canvas 的"请求宽度"不会自动跟着内容走 —— 必须手动同步，
        #   否则左栏会按 canvas 的默认宽度估算，行内控件被裁（小写开关、备注都丢过）。
        req_w = self.body.winfo_reqwidth() + self.pad_x * 2
        if abs(req_w - getattr(self, "_reqw", 0)) > 1:
            self._reqw = req_w
            self.configure(width=req_w)
            # 卡片变宽了，左栏得跟着重算 —— 否则内容永远被压在旧宽度里
            self.app.schedule_left_width()
        # body 的内容变宽了，也要让它的窗口跟着变宽
        w = self.winfo_width()
        if w > 1:
            self.itemconfigure(self._win, width=max(40, w - self.PAD_X * 2))

    def repaint(self):
        """统一入口：切主题时 App 会遍历 _painted 调它。"""
        self.redraw()

    def redraw(self):
        pal = self.app.pal
        try:
            self.configure(background=pal["bg"])
            # ★ 只能删"装饰"这一层：delete("all") 会把内容窗口一起删掉，
            #   卡片就塌成 1×1 了（踩过）。
            self.delete("deco")
            w = max(60, self.winfo_width())
            h = max(30, self.winfo_height())
            r = self.radius
            self.create_polygon(
                _round_points(1, 1, w - 1, h - 1, r),
                fill=pal["surface"], outline=pal["border"], width=1,
                tags="deco")
            if self.title:
                self.create_text(self.pad_x, self.top / 2, anchor="w",
                                 text=self.title, fill=pal["text"],
                                 font=FONT_TITLE, tags="deco")
            self.tag_raise(self._win)          # 内容永远在最上层
            self.itemconfigure(self._win,
                               width=max(40, w - self.pad_x * 2))
        except tk.TclError:
            pass


class RowButtons(tk.Canvas, _Painted):
    """
    行尾的 ▲ ▼ ✕ 合成一个控件。

    ★ 为什么合并：实测每个 ttk 控件约占 0.75ms 的重排成本，
      每行 3 个按钮 × 12 行 = 36 个窗口，光这一项就 27ms。
      合成一个 Canvas 后省掉 24 个，拖动明显跟手，视觉上也更紧凑。
    """

    W, H = 78, 24

    def __init__(self, master, app, on_up, on_down, on_del, bg):
        self.app = app
        self._cb = (on_up, on_down, on_del)
        super().__init__(master, width=self.W, height=self.H,
                         highlightthickness=0, bd=0, background=bg)
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda e: self._hover(e.x))
        self.bind("<Motion>", lambda e: self._hover(e.x))
        self.bind("<Leave>", lambda e: self._hover(-1))
        self._hot = -1
        self._register_painted(app)
        self.repaint()

    def set_scale(self, scale):
        self.s = scale
        self.configure(width=round(self.W * scale),
                       height=round(self.H * scale))

    def _zone(self, x):
        z = x / (self.winfo_width() or self.W) * 3
        return 0 if z < 1 else (1 if z < 2 else 2)

    def _hover(self, x):
        z = self._zone(x) if x >= 0 else -1
        if z != self._hot:
            self._hot = z
            self.repaint()

    def _click(self, e):
        i = self._zone(e.x)
        fn = self._cb[i]
        if fn:
            fn()

    def repaint(self):
        pal = self.app.pal
        self.configure(background=pal["surface"])
        self.delete("all")
        k = getattr(self, "s", 1.0)
        w, h = round(self.W * k), round(self.H * k)
        zone = w / 3
        marks = ("▲", "▼", "✕")
        for i, m in enumerate(marks):
            x0 = i * zone
            if i == self._hot:
                self.create_rectangle(x0 + 1, 2, x0 + zone - 1, h - 2,
                                      fill=pal["hover"], outline="")
            self.create_text(x0 + zone / 2, h / 2, text=m,
                             fill=pal["text"] if i < 2 else "#d06060",
                             font=FONT_TITLE)


class Splitter(tk.Frame, _Painted):
    """
    左右栏之间的可拖拽分隔条。

    外观只有一条 2px 细线（克制），但命中区给到 10px，好点中。
    拖动时由 App 负责改列宽 —— 这根条自己只负责发事件和变色。
    """

    W = 10

    def __init__(self, master, app, on_drag, on_release, on_reset):
        self.app = app
        super().__init__(master, width=self.W, highlightthickness=0,
                         background=app.pal["bg"])
        try:
            self.configure(cursor="size_ew")
        except tk.TclError:
            self.configure(cursor="sizing")
        self.pack_propagate(False)      # ★ 否则内部 2px 细线会把命中区压成 2px，点不中
        self.line = tk.Frame(self, width=2, background=app.pal["border"])
        self.line.pack(fill="y", expand=True)
        # 中间一个"握柄"，告诉用户这里能拖
        self.grip = tk.Canvas(self, width=8, height=26, highlightthickness=0,
                              background=app.pal["bg"])
        self.grip.place(relx=0.5, rely=0.5, anchor="center")
        self._active = False          # 必须早于 _draw_grip()
        self._draw_grip()

        self._on_drag = on_drag
        self._on_release = on_release

        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", lambda e: on_reset())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        # 键盘微调：聚焦后左右键每次 12px（不按住鼠标也能调）
        self.bind("<Left>", lambda e: on_drag(-12))
        self.bind("<Right>", lambda e: on_drag(+12))
        self.bind("<FocusIn>", lambda e: self._hover(True))
        self.bind("<FocusOut>", lambda e: self._hover(False))
        self._register_painted(app)

    def _press(self, event):
        self._active = True
        self.focus_set()
        self._hover(True)
        self._x0 = event.x_root
        self._base_w = getattr(self.app, "_left_w", 560)

    def _motion(self, event):
        if self._active:
            self._on_drag(event.x_root - self._x0)

    def _release(self, _event=None):
        if self._active:
            self._active = False
            self._hover(False)
            self._on_release()

    def _draw_grip(self):
        """画 6 个小点，暗色/浅色都看得见。"""
        pal = self.app.pal
        c = pal["primary"] if (self._active or getattr(self, "_hovered", False)) else pal["muted"]
        self.grip.configure(background=pal["bg"])
        self.grip.delete("all")
        for i in range(3):
            for j in range(2):
                x = 2 + j * 4
                y = 5 + i * 8
                self.grip.create_oval(x, y, x + 2, y + 2, fill=c, outline="")

    def _hover(self, on):
        self._hovered = on
        pal = self.app.pal
        self.line.configure(background=pal["primary"] if (on or self._active)
                            else pal["border"])
        self._draw_grip()

    def repaint(self):
        pal = self.app.pal
        self.configure(background=pal["bg"])
        self._hover(self._active)


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.theme_name = "light"
        self.pal = dict(THEMES[self.theme_name])
        self._painted = []         # 自绘控件（开关/步进器），切主题时统一重画
        root.title(f"金蝶凭证录入助手  v{APP_VERSION}")

        # 数据状态
        self.columns = []          # 解析出的列名
        self.raw_rows = []         # 原始行（列名 -> 值）
        self.rows = []             # 映射后的行（字段名 -> 值）
        self.col_vars = {}         # 列名 -> StringVar（列对应）
        self.assist_rows = []      # 辅助核算项目的界面行，列表顺序 = 录入顺序
        self._assist_job = None    # 辅助核算改动时的防抖定时器

        self.log_queue = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None

        self._setup_font()
        self._setup_style()
        self._fit_window()
        self._build()
        self._sync_left_width()
        self.root.bind("<Configure>", self._on_root_configure, add="+")
        self._pump_log()

        # 第一行就打版本 —— 万一哪天报错，从这一行就能确认手上是哪个版本
        self.log(f"金蝶凭证录入助手  v{APP_VERSION}")
        # 界面尺寸写日志：哪天真"又挤了"，把这一行发过来就能定位，不用猜
        self.root.after(800, lambda: self.log(
            f"[界面] 屏幕 {self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}"
            f"，窗口 {self.root.winfo_width()}x{self.root.winfo_height()}"
            f"，左栏 {getattr(self, '_left_w', '?')}"))

        if guard.KBD_BACKEND == "(未安装)":
            self.log("[提示] 没检测到键盘库，只能空跑、不能真正录入。")
            self.log("       安装方法：pip install pydirectinput")
        else:
            self.log(f"键盘后端：{guard.KBD_BACKEND}")

        # 一开始就把日志目录建出来，并告诉她位置 ——
        # 免得录完想核对，却不知道日志写到哪儿去了。
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            self.log(f"日志目录：{LOG_DIR}")
        except OSError as e:
            self.log(f"[提示] 日志目录创建失败：{e}")

    # ==================================================
    # 外观
    # ==================================================
    def _setup_font(self):
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont",
                     "TkHeadingFont", "TkTooltipFont"):
            try:
                tkfont.nametofont(name).configure(family="Microsoft YaHei UI", size=10)
            except Exception:
                pass
        # ★ 命名字体是"统一缩放"的关键：所有控件引用名字而不是元组，
        #   改一次 size，全部文字同步变大/变小。
        # ★ Font 对象一被 GC，tkinter 会连带删掉命名字体 —— 必须留引用
        self._fonts = []
        for name, family, size, weight in (
                (FONT_UI, "Microsoft YaHei UI", 10, "normal"),
                (FONT_TITLE, "Microsoft YaHei UI", 10, "bold"),
                (FONT_MONO, "Consolas", 9, "normal")):
            try:
                self._fonts.append(tkfont.nametofont(name))
            except tk.TclError:
                self._fonts.append(tkfont.Font(
                    self.root, name=name, family=family,
                    size=size, weight=weight))
        self._scale = 1.0

    def _apply_scale(self, scale):
        """
        整体等比缩放：字号 + ttk 内边距 + 自绘控件的几何尺寸。

        ★ tkinter 没有"缩放整个界面"的开关，控件尺寸有两套单位：
          字体用 point、Entry width 用字符数、Canvas 用像素。
          所以统一从 scale 派生：字体改字号（Entry 的宽度按字符自动跟着变），
          自绘 Canvas 显式改 width/height，ttk style 改 padding。
        """
        scale = max(SCALE_MIN, min(SCALE_MAX, scale))
        if abs(scale - getattr(self, "_scale", 1.0)) < 0.02:
            return
        self._scale = scale
        try:
            tkfont.nametofont(FONT_UI).configure(size=max(7, round(10 * scale)))
            tkfont.nametofont(FONT_TITLE).configure(size=max(7, round(10 * scale)),
                                                   weight="bold")
            tkfont.nametofont(FONT_MONO).configure(size=max(6, round(9 * scale)))
        except tk.TclError:
            pass

        st = ttk.Style(self.root)
        for style_name, pad in (
                ("TButton", (round(PAD_M * scale), round(PAD_XS * scale))),
                ("Bar.TButton", (round(PAD_M * scale), round(PAD_XS * scale))),
                ("Accent.TButton", (round(PAD_L * scale), round((PAD_XS + 2) * scale))),
                ("TEntry", round(PAD_XS * scale)),
                ("TSpinbox", round(PAD_XS * scale)),
                ("TCombobox", round(PAD_XS * scale)),
                ("TLabelframe", tuple(round(x * scale) for x in (PAD_M, PAD_XS, PAD_M, PAD_M)))):
            try:
                st.configure(style_name, padding=pad)
            except tk.TclError:
                pass
        try:
            st.configure("Treeview", rowheight=max(18, round(26 * scale)))
        except tk.TclError:
            pass

        for w in list(getattr(self, "_painted", [])):
            try:
                w.set_scale(scale)
            except Exception:
                pass
        # 尺寸变了，左栏内容可能需要更宽 / 更窄
        self.root.after_idle(self._sync_left_width)

    def _setup_style(self):
        """
        统一视觉：clam 主题（能改色）+ 圆角图片元素 + 一张配色表。

        圆角是这么做的：ttk 控件本身没有圆角属性，但它的边框是个「元素」，
        元素可以是图片，并且能按 border 切 9 宫格拉伸。
        所以生成一张 20×20 的圆角矩形，四边各切 RADIUS 像素不拉伸，
        中间的 1px 区域拉长 —— 控件多宽多高都是圆角。
        """
        pal = self.pal
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")          # vista 主题改不动颜色，clam 可以
        except tk.TclError:
            pass

        self.root.configure(background=pal["bg"])
        st.configure(".", background=pal["bg"],
                     foreground=pal["text"], font=FONT_UI)
        st.configure("TFrame", background=pal["bg"])
        st.configure("Card.TFrame", background=pal["surface"])

        # ---------- 圆角图片元素 ----------
        # 每套主题、每种底色都要一张（没有 alpha，四角只能填"外层底色"）
        sfx = self.theme_name
        size = RADIUS * 2 + 8
        b = RADIUS + 1                     # 不拉伸的边宽

        def mk(tag, fill, border, outer):
            img = _round_photo(size, RADIUS, fill, border, outer)
            name = f"R{tag}.{sfx}"
            try:
                st.element_create(name, "image", img,
                                  border=(b, b, b, b), sticky="nsew")
            except tk.TclError:
                pass                       # 同名元素已存在（切主题时）
            return name

        e_card = mk("Card", pal["surface"], pal["border"], pal["bg"])
        e_btn_card = mk("BtnC", pal["surface"], pal["border"], pal["surface"])
        e_btn_bar = mk("BtnB", pal["surface"], pal["border"], pal["bg"])
        e_btn_pri = mk("BtnP", pal["primary"], pal["primary"], pal["bg"])
        e_entry = mk("Entry", pal["field"], pal["border"], pal["surface"])
        e_combo = mk("Combo", pal["field"], pal["border"], pal["surface"])

        # 卡片：整块就是一个圆角底
        st.layout("TLabelframe", [(e_card, {"sticky": "nswe"})])
        st.configure("TLabelframe", padding=(PAD_M, PAD_XS, PAD_M, PAD_M))
        st.configure("TLabelframe.Label", background=pal["surface"],
                     foreground=pal["text"], font=FONT_TITLE)

        # ★ 输入框 / 下拉框 / 按钮：曾经想用图片元素给它们也做圆角，
        #   结果 ttk 的 -border 语义把控件撑高了 15px、文字被挤扁。
        #   与其跟工具包较劲、把布局搞坏，不如让它们保持原生（直角细边）——
        #   整个界面的"圆角感"由卡片 + 开关 + 步进器提供，视觉上已经够了。
        for name in ("TEntry", "TCombobox", "TSpinbox"):
            st.configure(name, fieldbackground=pal["field"],
                         background=pal["field"],
                         foreground=pal["text"], insertcolor=pal["text"],
                         bordercolor=pal["border"],
                         lightcolor=pal["border"], darkcolor=pal["border"],
                         borderwidth=1, relief="solid", padding=PAD_XS)
        st.map("TCombobox",
               fieldbackground=[("readonly", pal["field"])],
               background=[("readonly", pal["field"])],
               foreground=[("readonly", pal["text"])],
               selectbackground=[("readonly", pal["field"])],
               selectforeground=[("readonly", pal["text"])],
               arrowcolor=[("disabled", pal["muted"]), ("!disabled", pal["muted"])])

        # 按钮：只改颜色，不动 layout
        st.configure("TButton", background=pal["surface"],
                     foreground=pal["text"], bordercolor=pal["border"],
                     lightcolor=pal["border"], darkcolor=pal["border"],
                     relief="solid", borderwidth=1, padding=(PAD_M, PAD_XS + 1),
                     font=FONT_UI)
        st.map("TButton",
               background=[("active", pal["hover"]), ("pressed", pal["pressed"])])
        st.configure("Bar.TButton", background=pal["surface"],
                     foreground=pal["text"], bordercolor=pal["border"],
                     lightcolor=pal["border"], darkcolor=pal["border"],
                     relief="solid", borderwidth=1, padding=(PAD_M, PAD_XS + 1),
                     font=FONT_UI)
        st.map("Bar.TButton",
               background=[("active", pal["hover"]), ("pressed", pal["pressed"])])
        st.configure("Accent.TButton", background=pal["primary"],
                     foreground="#ffffff", bordercolor=pal["primary"],
                     lightcolor=pal["primary"], darkcolor=pal["primary"],
                     relief="solid", borderwidth=1, padding=(PAD_L, PAD_XS + 2),
                     font=FONT_TITLE)
        st.map("Accent.TButton",
               background=[("active", pal["primary_on"])],
               foreground=[("disabled", "#ffffff")])

        # 文字：卡片里用白底样式，卡片外用灰底样式
        st.configure("TLabel", background=pal["surface"], foreground=pal["text"])
        st.configure("Muted.TLabel", background=pal["surface"], foreground=pal["muted"])
        st.configure("Bg.TLabel", background=pal["bg"], foreground=pal["text"])
        st.configure("BgMuted.TLabel", background=pal["bg"], foreground=pal["muted"])
        st.configure("TCheckbutton", background=pal["surface"],
                     foreground=pal["text"])
        st.configure("Bg.TCheckbutton", background=pal["bg"],
                     foreground=pal["text"])

        # 滚动条：不配的话暗色主题下会留一条白杠，特别扎眼
        for orient in ("Vertical", "Horizontal"):
            st.configure(f"{orient}.TScrollbar",
                         background=pal["border"], troughcolor=pal["bg"],
                         bordercolor=pal["bg"], arrowcolor=pal["muted"],
                         lightcolor=pal["border"], darkcolor=pal["border"],
                         relief="flat")
            st.map(f"{orient}.TScrollbar",
                   background=[("active", pal["muted"])])

        # 表格
        st.configure("Treeview", background=pal["surface"],
                     fieldbackground=pal["surface"], foreground=pal["text"],
                     rowheight=26, font=FONT_UI, borderwidth=1,
                     bordercolor=pal["border"], lightcolor=pal["border"],
                     darkcolor=pal["border"], relief="solid")
        st.configure("Treeview.Heading", background=pal["header"],
                     foreground=pal["muted"], relief="flat", font=FONT_UI)
        st.map("Treeview", background=[("selected", pal["primary"])],
               foreground=[("selected", "#ffffff")])

    def _paint_titlebar(self, dark):
        """
        把窗口标题栏也刷成暗色。

        tkinter 管不到标题栏，只能问 DWM 要（Win10 1809+ 的
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20）。失败就拉倒 ——
        这只是好看，不该影响能用。
        """
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            val = ctypes.c_int(1 if dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass

    def apply_theme(self, name=None):
        """
        切换主题：重刷样式 + 重设所有「非 ttk」控件的颜色 + 重绘自绘控件。

        ★ 为什么不能只改 ttk 样式：tk.Text、Canvas 画的开关/步进器/圆角底，
          它们的颜色是建的时候写进去的，必须自己再刷一遍。
        """
        name = name or ("dark" if self.theme_name == "light" else "light")
        self.theme_name = name
        self.pal = dict(THEMES[name])
        pal = self.pal

        self._setup_style()

        # 纯 tk 控件
        for w, bg_key, fg_key in (
                (getattr(self, "txt_data", None), "field", "text"),
                (getattr(self, "txt_log", None), "log_bg", "log_fg")):
            if w is not None:
                w.configure(background=pal[bg_key], foreground=pal[fg_key],
                            insertbackground=pal["text"])

        self.left_canvas.configure(background=pal["bg"])
        self._paint_titlebar(name == "dark")
        if getattr(self, "btn_theme", None) is not None:
            self.btn_theme.configure(
                text="☀ 浅色" if name == "dark" else "🌙 暗色")

        # 自绘控件（开关 / 步进器 / 圆角容器）自己重画
        for w in list(getattr(self, "_painted", [])):
            try:
                w.repaint()
            except tk.TclError:
                pass                    # 控件已经销毁
            except Exception as e:
                # ★ 以前这里 except 一把全吞，Card 报 AttributeError 都被吃掉了，
                #   结果切暗色时卡片颜色没变、还查不出原因。现在至少留个记录。
                self.log(f"[界面] 重绘失败 {w.__class__.__name__}: {e!r}")

    def _sync_left_width(self, total=None):
        """
        左栏宽度：取「内容实际需要多宽」和「窗口的 36%」里较大的那个，再夹一个上下限。

        ★ 为什么要量内容：她机器上字体比我这台大，固定 545 会把
          「固定值」输入框和「小写」裁掉。宽度跟着内容走，换机器就不会裁。
        ★ 为什么还要按比例：她窗口最大化到 2559 宽时，左栏死守 545、
          右栏占 2000 —— 那才是"左边全挤到一块儿"的真正原因。
        """
        try:
            total = total or self.root.winfo_width()
            want = self._left_width_for(total)
        except Exception:
            return
        cur = getattr(self, "_left_w", 0)
        # 变宽：立刻给足（不然控件被裁）；变窄：小于 24px 不值得重排
        if want < cur and (cur - want) < 24:
            return
        if want == cur:
            return
        if getattr(self, "_resizing", False):              # 还在拖，等停手
            return
        if getattr(self, "_left_w", 0) != want:
            self._left_w = want
            self.root.columnconfigure(0, weight=0, minsize=want)

    def schedule_left_width(self, delay=80):
        """把"该重算左栏了"合并成一次（卡片宽度变化会连续触发好几次）。"""
        if getattr(self, "_lw_job", None) is not None:
            self.root.after_cancel(self._lw_job)
        self._lw_job = self.root.after(delay, self._run_left_width)

    def _run_left_width(self):
        self._lw_job = None
        self._sync_left_width(self.root.winfo_width())

    def _apply_pending_width(self):
        """兜底：还在拖就什么都不做（交给 _end_resize），别重复重排。"""
        self._resize_job = None
        if getattr(self, "_resizing", False):
            return
        self._sync_left_width(self._last_root_w)

    def _end_resize(self):
        """停手 220ms：恢复界面、清标志、按最终宽度算一次列宽。"""
        self._resize_end_job = None
        self._resizing = False
        self._last_root_w = self.root.winfo_width()
        scale = self._last_root_w / BASE_W
        self._apply_scale(scale)
        self._sync_left_width(self._last_root_w)

    # ---------- 分隔条：拖动改两栏宽度 ----------
    def _split_bounds(self):
        """左栏可占用的 [最小, 最大]。总宽不变，右栏至少留 420。"""
        root_w = self.root.winfo_width()
        if root_w < 200:
            root_w = 1240
        need = self.left_inner.winfo_reqwidth() + 28   # 内容不能再窄了
        lo = max(560, need)
        hi = max(lo, root_w - 420 - self._sash_overhead)
        return int(lo), int(hi)

    def _set_left_width(self, want):
        lo, hi = self._split_bounds()
        w = max(lo, min(hi, int(want)))
        if w == getattr(self, "_left_w", 0):
            return w
        self._left_w = w
        self.root.columnconfigure(0, weight=0, minsize=w)
        root_w = self.root.winfo_width() or 1240
        self._split_ratio = w / max(1.0, root_w - self._sash_overhead)
        return w

    def _split_by(self, delta):
        """鼠标拖动传的是相对按下点的位移；键盘传的是增量。"""
        if getattr(self.splitter, "_active", False):
            base = getattr(self.splitter, "_base_w", self._left_w)
        else:
            base = getattr(self, "_left_w", 560)
        self._set_left_width(base + delta)

    def _split_commit(self):
        """松手：记下用户选的比例。"""
        self._set_left_width(self._left_w)
        self.root.update_idletasks()

    def _split_reset(self):
        """双击分隔条：恢复默认 38%。"""
        self._split_ratio = None
        self._set_left_width(self._left_width_for(self.root.winfo_width()))

    def _left_width_for(self, total):
        """
        给定窗口宽度，算出左栏该多宽（纯函数，方便测试）。

        三条约束，缺一个就会出问题：
          1. 不低于内容实际需要 —— 否则「固定值」输入框和「小写」被裁掉
          2. 随窗口按比例长（38%）—— 否则最大化时左栏死守 545、右边占 2000
          3. 右栏至少留 420 —— 否则预览表挤成一条
        """
        need = self.left_inner.winfo_reqwidth() + 28          # 28 ≈ 滚动条 + 内边距
        if getattr(self, "_split_ratio", None) is not None:
            # 用户拖过分隔条：窗口缩放时保持他选的比例
            want = max(560, need, int(total * self._split_ratio))
        else:
            want = max(560, need, int(total * 0.38))
        want = min(want, 1000)
        want = min(want, max(need, total - 420))              # 第 3 条不能让位给第 1 条
        return int(want)

    def _on_root_configure(self, event):
        """
        窗口尺寸变化：记录宽度、必要时降级、停手后重算一次列宽。

        ★ 这个绑定会收到【所有子控件】的 Configure —— Tk 的 bindtags 会把
          子控件的事件冒泡到 toplevel。第一件事就是筛掉非 root 的事件，
          否则一帧能进 20 次。
        """
        if event.widget is not self.root:
            return
        if abs(event.width - getattr(self, "_last_root_w", 0)) < 8:
            return

        now = time.perf_counter()
        was_resizing = getattr(self, "_resizing", False)
        gap = (now - getattr(self, "_tick", now)) * 1000
        self._tick = now
        self._last_root_w = event.width

        if not was_resizing:                    # 新一轮拖动
            self._resizing = True
            self._drag_start = now
            self._slow_streak = 0

        if getattr(self, "_resize_end_job", None) is not None:
            self.root.after_cancel(self._resize_end_job)
        self._resize_end_job = self.root.after(220, self._end_resize)

    def _fit_window(self):
        """
        按屏幕大小定窗口，别硬写死。

        ★ 踩过的坑：原来固定 1250×900，在 1366×768 那种笔记本上
          窗口超出屏幕，左栏被挤到 240px，行里的控件全被裁掉。
          现在宽高都用 min(理想值, 屏幕可用值) 兜一层，minsize 也跟着屏幕走。
        """
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w = min(1240, max(1024, sw - 80))
        h = min(880, max(620, sh - 120))
        self.root.minsize(min(1024, sw - 40), min(600, sh - 80))
        self._win_size = (w, h)
        self._center(w, h)
        # ★ 打包成 exe 后，构造期间的 wm geometry 有时会被后面的控件请求覆盖掉
        #   （实测 exe 只有 841×624，源码跑却正常）。窗口真正显示后再设一次。
        self.root.after(60, lambda: self._center(*self._win_size))

    def _center(self, w, h):
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 30)}")

    def _build(self):
        root = self.root
        root.columnconfigure(0, weight=0, minsize=545)
        root.columnconfigure(1, weight=0, minsize=Splitter.W)
        root.columnconfigure(2, weight=1)
        root.rowconfigure(0, weight=1)
        # 分隔条占的列宽 + 两侧 padding，算边界时要扣掉
        self._sash_overhead = Splitter.W + 12 + 6 + 6 + 12

        # ★ 左栏放进「画布 + 滚动条」里。
        #   步骤一多（10 行 = 10 个步骤），窗口装不下，以前下面的内容直接看不见、
        #   滚轮也不管用 —— 这是必须修的可用性问题，不是美化。
        left_wrap = ttk.Frame(root)
        left_wrap.grid(row=0, column=0, sticky="nsew", padx=(12, 6), pady=(12, 0))
        left_wrap.rowconfigure(0, weight=1)
        left_wrap.columnconfigure(0, weight=1)

        self.style = ttk.Style(root)
        bg = self.style.lookup("TFrame", "background") or "#f0f0f0"
        canvas = tk.Canvas(left_wrap, highlightthickness=0, borderwidth=0,
                           background=bg, width=545)
        vbar = ttk.Scrollbar(left_wrap, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vbar.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")

        left = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=left, anchor="nw")
        self.left_wrap = left_wrap         # 拖动降级时要整体摘掉
        self.left_canvas = canvas          # 供测试断言"能不能滚"
        self._left_win = win               # 拖动时要临时藏起来的就是它
        self.left_inner = left

        # ★ 性能：拖动窗口时 <Configure> 每帧都来好几次，而 bbox("all")
        #   要遍历所有 item（行数越多越慢）。合并成"停下了再算一次"。
        self._sreg_job = None

        def schedule_scrollregion(_e=None):
            if self._sreg_job is not None:
                return
            self._sreg_job = self.root.after(60, apply_scrollregion)

        def apply_scrollregion():
            self._sreg_job = None
            try:
                canvas.configure(scrollregion=canvas.bbox("all"))
            except tk.TclError:
                pass

        left.bind("<Configure>", schedule_scrollregion)

        # 滚动内容底部留一点白：不然滚到底时最后一块紧贴按钮条，像被切掉
        ttk.Frame(left, height=10).pack(fill="x")

        self._canvas_w = 0
        self._pending_w = None
        self._width_job = None

        def apply_width():
            self._width_job = None
            w = self._pending_w
            if w is None or abs(w - self._canvas_w) < 2:
                return
            self._canvas_w = w
            canvas.itemconfigure(win, width=w)

        def on_canvas_resize(e):
            # ★ 拖动时宽度每帧都在变。当场 itemconfigure 会让 12 行 × 10 个控件
            #   每帧重排一次 —— 那才是卡的主因。先记下，停手 120ms 再套用。
            self._pending_w = e.width
            if self._width_job is not None:
                self.root.after_cancel(self._width_job)
            self._width_job = self.root.after(120, apply_width)

        canvas.bind("<Configure>", on_canvas_resize)
        self._bind_wheel(canvas)

        # 分隔条：命中区 10px，视觉只有一条 2px 细线
        self.splitter = Splitter(
            root, self,
            on_drag=lambda d: self._split_by(d),
            on_release=lambda: self._split_commit(),
            on_reset=lambda: self._split_reset())
        self.splitter.grid(row=0, column=1, sticky="ns", pady=12)

        right = ttk.Frame(root)
        right.grid(row=0, column=2, sticky="nsew", padx=(6, 12), pady=12)
        self.right_panel = right
        bottom = ttk.Frame(root)
        bottom.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(10, 12))

        self._build_left(left)
        # 右栏内容容器
        self.right_body = ttk.Frame(right)
        self.right_body.pack(fill="both", expand=True)
        self._build_right(self.right_body)
        self._build_bottom(bottom)

    def _disable_combo_wheel(self, combo):
        """
        禁掉下拉框的「滚轮切换选项」。

        ★ 为什么不是简单 return "break"：break 会连带掐断 bind_all，
          左栏就不滚了 —— 用户会觉得滚轮失灵。
          所以这里自己滚左栏，再 break 掉下拉框自己的滚轮绑定。
        """
        def on_wheel(event):
            self.left_canvas.yview_scroll(int(-event.delta / 120), "units")
            return "break"
        combo.bind("<MouseWheel>", on_wheel)

    def _bind_wheel(self, canvas):
        """
        让滚轮只在指针位于左栏时滚动左栏。

        ★ 不能直接 bind_all 无脑滚 —— 右侧有数据框和预览表格，
          那样会抢掉它们自己的滚动。所以先看指针落在哪个控件里，
          是左栏的后代才滚。
        """
        def inside(widget) -> bool:
            w = widget
            while w is not None:
                if w is canvas:
                    return True
                w = getattr(w, "master", None)
            return False

        def on_wheel(event):
            try:
                w = self.root.winfo_containing(*self.root.winfo_pointerxy())
            except Exception:
                return
            if w is None or not inside(w):
                return
            canvas.yview_scroll(int(-event.delta / 120), "units")

        self.root.bind_all("<MouseWheel>", on_wheel, add="+")

    # ---------- 左：配置 ----------
    def _build_left(self, parent):
        # ---------- 模板栏 ----------
        # 每种单据（凭证 / 领料单 / 出库单）存一份步骤配置，换单据就换个模板。
        bar0 = ttk.Frame(parent)
        bar0.pack(fill="x", pady=(0, 2))
        ttk.Label(bar0, text="模板：", style="Bg.TLabel").pack(side="left")
        self.var_tpl = tk.StringVar()
        self.cmb_tpl = ttk.Combobox(bar0, textvariable=self.var_tpl,
                                    width=15, state="readonly")
        self.cmb_tpl.pack(side="left")
        self.cmb_tpl.bind("<<ComboboxSelected>>", lambda e: self.on_load_template())
        self._disable_combo_wheel(self.cmb_tpl)
        ttk.Button(bar0, text="保存", width=6, style="Bar.TButton",
                   command=self.on_save_template).pack(side="left", padx=(6, 0))
        ttk.Button(bar0, text="另存为", width=8, style="Bar.TButton",
                   command=self.on_save_template_as).pack(side="left", padx=(4, 0))
        ttk.Button(bar0, text="删除", width=6, style="Bar.TButton",
                   command=self.on_delete_template).pack(side="left", padx=(4, 0))
        # 主题切换钉在最右
        self.btn_theme = ttk.Button(bar0, text="🌙 暗色", width=8, style="Bar.TButton",
                                    command=lambda: self.apply_theme())
        self.btn_theme.pack(side="right")
        self.lbl_tpl = ttk.Label(parent, text="", style="BgMuted.TLabel")
        self.lbl_tpl.pack(anchor="w", pady=(0, 8))

        # ★ 2026-11-28：① 科目代码这块删了。
        #   科目本来就是一个"要键入的字段"，跟订单号没有本质区别 ——
        #   它现在就是步骤列表的第一行「科目代码 / 固定值 / 1243.05」。
        #   想改成"来自数据"也行；老配置/老模板会自动补这一行（见 engine.steps_of）。
        self.var_side = tk.StringVar(value=engine.SIDE_DEBIT)

        f2 = Card(parent, "① 录入步骤（从上到下 = 执行顺序）", self)
        f2.pack(fill="x", pady=(0, 14))
        self.frame_assist = ttk.Frame(f2.body, style="Card.TFrame")
        self.frame_assist.pack(fill="x", padx=14, pady=(10, 4))

        bar2 = ttk.Frame(f2.body, style="Card.TFrame")
        bar2.pack(fill="x", padx=14, pady=(2, 4))
        ttk.Button(bar2, text="+ 录入数据", width=10,
                   command=lambda: self.add_assist()).pack(side="left")
        ttk.Button(bar2, text="+ 按某个键", width=10,
                   command=lambda: self.add_key_step()).pack(side="left", padx=(6, 0))
        ttk.Button(bar2, text="+ 金额", width=8,
                   command=lambda: self.add_assist(engine.MONEY_FIELD)).pack(
            side="left", padx=(6, 0))
        ttk.Button(bar2, text="+ 产品数量", width=10,
                   command=lambda: self.add_assist(engine.QTY_FIELD)).pack(
            side="left", padx=(6, 0))
        ttk.Label(f2.body, text="顺序 = 金蝶里光标跳转的顺序",
                  style="Muted.TLabel").pack(anchor="w", padx=14, pady=(0, 6))

        # 原来这里有 5 行灰字解释（录入数据/按键/小写的含义）。
        # 说明书里已经写过，界面上再贴一遍只会把步骤列表往下挤 —— 删掉。

        # 头两行是摘要和科目 —— 它们是每张凭证都要先填的两栏，
        # 以前写死在代码里，现在摆出来：别的单据没有摘要栏，删掉这一行就行。
        self.add_assist(engine.SUMMARY_FIELD, "fixed", "..")
        self.add_assist(engine.ACCOUNT_FIELD, "fixed", "")
        for _name, _mode, _value, _lower in engine.DEFAULT_ASSISTS:
            self.add_assist(_name, _mode, _value, _lower)
        # 金额也是普通步骤：默认给一个（大多数凭证都有金额栏）。
        # 领料单这类没有金额的单据，把这一行 ✕ 掉就行。
        self.add_assist(engine.MONEY_FIELD)

        # 模板列表要在行都建好之后刷 —— 载入模板会重建这些行
        self._refresh_templates()

        # ③ 区原来叫「数量核算」，里面有个"空按几次回车跳过单位/汇率"的数字。
        # 2026-11-28 整块删掉：那个数字就是这里的「Enter ×2」，
        # 摆到步骤列表里看得见、能调顺序，没必要再留一个隐形开关。
        # 要录数量，就在 ② 区点「+ 产品数量」加一个步骤。

        # ★ 这三项都是"设一次就不动"的（窗口标题 / 节奏 / 行数），
        #   常驻会把首页撑长、把下面的内容顶出可视区。默认收起，点开才展开。
        self.var_more = tk.BooleanVar(value=False)
        ttk.Checkbutton(parent, text="更多设置：窗口标题 / 节奏 / 无数据时录几行",
                        variable=self.var_more, style="Bg.TCheckbutton",
                        command=self._toggle_more).pack(anchor="w", pady=(2, 10))

        f4 = Card(parent, "② 运行设置", self)
        self.frame_more = f4
        r = ttk.Frame(f4.body)
        r.pack(fill="x", padx=12, pady=(10, 4))
        ttk.Label(r, text="金蝶窗口标题包含：").pack(side="left")
        self.var_title = tk.StringVar(value="凭证录入")
        ttk.Entry(r, textvariable=self.var_title, width=12).pack(side="left")
        r = ttk.Frame(f4.body)
        r.pack(fill="x", padx=12, pady=(4, 10))
        ttk.Label(r, text="节奏倍率（卡就调大）：").pack(side="left")
        self.var_pause = tk.StringVar(value="1.0")
        ttk.Spinbox(r, from_=0.5, to=3.0, increment=0.1, width=5,
                    textvariable=self.var_pause).pack(side="left")
        ttk.Label(r, text="（卡就调大）", style="Muted.TLabel").pack(side="left", padx=6)

        # 全部是「固定值」时没有数据可取，得告诉她录几行
        r = ttk.Frame(f4.body)
        r.pack(fill="x", padx=12, pady=(4, 10))
        ttk.Label(r, text="没有粘贴数据时要录几行：").pack(side="left")
        self.var_rows = tk.StringVar(value="1")
        ttk.Spinbox(r, from_=1, to=999, width=5,
                    textvariable=self.var_rows).pack(side="left")
        ttk.Label(r, text="（全是固定值时用）",
                  style="Muted.TLabel").pack(side="left", padx=6)

        # 焦点检查：默认关。金蝶多窗口时它会误报（人在点金蝶却说不在了）。
        self.var_check_focus = tk.BooleanVar(value=False)
        ttk.Checkbutton(f4.body, text="每次按键前检查前台窗口（默认关，容易误判）",
                        variable=self.var_check_focus).pack(anchor="w", padx=12, pady=(4, 0))

        # ★ 2026-11-28：原来这里有一整块「使用顺序」5 步说明，和②③区里
        #   好几段灰字解释。它们已经从「使用说明.txt」里完整写过一遍，
        #   在界面上再贴一遍只会把页面撑长、把真正的控件挤到看不见。
        #   界面只留必要的行内提示；长篇说明交给说明书。

    def _toggle_more(self):
        """展开 / 收起「更多设置」。只调 pack，不改任何配置值。"""
        if self.var_more.get():
            self.frame_more.pack(fill="x", pady=(0, 14))
        else:
            self.frame_more.pack_forget()

    # ---------- 录入步骤：增 / 删 / 改 / 排序 ----------
    # 两种步骤：
    #   录入数据  —— 填一个字段（辅助核算项目、或别的要填的栏）
    #   按键      —— 按某个键 N 次（跳过单位/汇率、跨过借方金额栏…）
    def add_assist(self, name="", mode="data", value="", lower=False, w_enter=True):
        """
        新增一个「录入数据」步骤。

        ★ w_enter=True 时，顺手在它后面插一个可见的「Enter ×1」步骤。
          这不是隐藏行为：它就是列表里的一行，能改次数、能删、能挪。
          字段录完总要离开本栏，以前是程序偷偷补回车 —— 那才是歧义来源。
        """
        item = self._add_row("field", name=name, mode=mode, value=value, lower=lower)
        if w_enter:
            self._add_row("key", key="enter", times=1, note="离开本栏")
        return item

    def add_key_step(self, key="enter", times=2, note=""):
        """新增一个「按键」步骤。默认 Enter ×2（最常见的用法：跳过单位、汇率）。"""
        return self._add_row("key", key=key, times=times, note=note)

    def _add_row(self, kind, **kw):
        """
        造一行步骤。

        一行的构成：
            序号 [录入数据/按键 ▾]  << 中间这块跟着类型换 >>  ▲ ▼ ✕
            录入数据：名称 [来源 ▾] [固定值] ☐小写
            按键    ：[Enter ▾] × [2] （备注）
        """
        rowf = ttk.Frame(self.frame_assist, style="Card.TFrame")
        rowf.columnconfigure(2, weight=1)

        no = ttk.Label(rowf, width=3, anchor="e", style="Muted.TLabel")
        no.grid(row=0, column=0, padx=(0, 4), sticky="w")

        kind_var = tk.StringVar(
            value=KIND_KEY if kind == "key" else KIND_FIELD)
        kind_cb = ttk.Combobox(rowf, textvariable=kind_var, width=8,
                               state="readonly", values=[KIND_FIELD, KIND_KEY])
        kind_cb.grid(row=0, column=1, sticky="w")

        # ★ 中间这块必须是个「固定占位的容器」。
        #   之前把 box_field / box_key 直接往 rowf 里 pack，
        #   切换类型时 pack_forget 再 pack 会把它们排到 ▲▼✕ 后面，
        #   界面上就变成「序号 类型 ▲▼✕ 字段」—— 排序按钮跑到字段前面。
        mid = ttk.Frame(rowf, style="Card.TFrame")
        mid.grid(row=0, column=2, sticky="ew", padx=(6, 4))

        # ---- 录入数据那几个控件 ----
        box_field = ttk.Frame(mid, style="Card.TFrame")
        name_var = tk.StringVar(value=kw.get("name", ""))
        ttk.Entry(box_field, textvariable=name_var, width=7).pack(side="left", padx=(0, 2))

        mode_var = tk.StringVar(
            value=engine.MODE_FIXED if kw.get("mode") == "fixed" else engine.MODE_DATA)
        mode_cb = ttk.Combobox(box_field, textvariable=mode_var, width=6,
                               state="readonly",
                               values=[engine.MODE_DATA, engine.MODE_FIXED])
        mode_cb.pack(side="left", padx=(0, 2))

        val_var = tk.StringVar(value=kw.get("value", ""))
        # 科目代码动辄 4101.01.08（10 个字符），窄了会被截断；其余字段 6 个字够用
        _vw = 11 if kw.get("name") == engine.ACCOUNT_FIELD else 6
        vent = ttk.Entry(box_field, textvariable=val_var, width=_vw)
        vent.pack(side="left", fill="x", expand=True, padx=(0, 2))

        lower_var = tk.BooleanVar(value=bool(kw.get("lower", False)))
        ToggleSwitch(box_field, lower_var, self, self.pal["surface"],
                     on_change=lambda: self._debounce(self._on_assist_changed)
                     ).pack(side="left")

        # ---- 按键那几个控件 ----
        box_key = ttk.Frame(mid, style="Card.TFrame")
        key_var = tk.StringVar(value=engine.KEY_LABELS.get(
            kw.get("key", "enter"), "Enter"))
        key_cb = ttk.Combobox(
            box_key, textvariable=key_var, width=7, state="readonly",
            values=[engine.KEY_LABELS[k] for k in engine.KEY_CHOICES])
        key_cb.pack(side="left", padx=(0, 4))
        times_var = tk.StringVar(value=str(kw.get("times", 1)))
        Stepper(box_key, times_var, self, self.pal["surface"],
                lo=1, hi=engine.KEY_MAX_TIMES,
                on_change=lambda: self._debounce(self._on_assist_changed)
                ).pack(side="left", padx=(0, 6))
        note_var = tk.StringVar(value=kw.get("note", ""))
        ttk.Entry(box_key, textvariable=note_var, width=10).pack(
            side="left", fill="x", expand=True)

        item = dict(frame=rowf, no=no, kind=kind_var, kind_box=kind_cb, mid=mid,
                    box_field=box_field, box_key=box_key,
                    name=name_var, mode=mode_var, mode_box=mode_cb,
                    value=val_var, value_entry=vent, lower=lower_var,
                    key=key_var, times=times_var, note=note_var)
        self.assist_rows.append(item)

        # ★ 切换「来源」立刻生效，不走 300ms 防抖 ——
        #   这是个离散的选择动作，等 300ms 会让人觉得"没反应"。
        mode_cb.bind("<<ComboboxSelected>>",
                     lambda e, it=item: self._on_mode_selected(it))
        for cb in (mode_cb,):
            self._disable_combo_wheel(cb)
        # 切换「类型」同理：立刻换掉中间那块控件
        kind_cb.bind("<<ComboboxSelected>>",
                     lambda e, it=item: self._on_kind_selected(it))
        for cb in (kind_cb, key_cb):
            self._disable_combo_wheel(cb)

        # 排序按钮钉在最右边，不再跟着中间那块漂
        # 三个按钮合成一个自绘控件（省 24 个窗口，拖动更跟手）
        btns = RowButtons(rowf, self,
                          lambda it=item: self.move_assist(it, -1),
                          lambda it=item: self.move_assist(it, +1),
                          lambda it=item: self.del_assist(it),
                          self.pal["surface"])
        btns.grid(row=0, column=3, sticky="e", padx=(PAD_S, 0))
        item["btns"] = btns

        # 改动时防抖刷新：免得每敲一个字就重建一次下拉框
        for v in (name_var, mode_var, val_var, lower_var,
                  key_var, times_var, note_var):
            v.trace_add("write", lambda *_: self._debounce(self._on_assist_changed))

        self._render_assists()
        return item

    def move_assist(self, item, delta):
        """上移 / 下移一项，直接改变录入顺序。"""
        i = self.assist_rows.index(item)
        j = i + delta
        if not (0 <= j < len(self.assist_rows)):
            return
        self.assist_rows[i], self.assist_rows[j] = self.assist_rows[j], self.assist_rows[i]
        self._render_assists()

    def del_assist(self, item):
        if len(self.assist_rows) <= 1:
            messagebox.showwarning("至少要留一项", "至少要保留一个步骤。")
            return
        # ★ 删掉最后一个「录入数据」会让整张配置没法执行（全是按键，等于没录东西）。
        #   所以先看一眼"删完还剩什么"，别让她删到一个跑不动的状态。
        rest = [it for it in self.assist_rows if it is not item]
        if not any(it["kind"].get() == KIND_FIELD for it in rest):
            messagebox.showwarning(
                "至少要留一个「录入数据」",
                "删掉这一行之后，就没有任何字段要录了 —— 全是按键等于没录东西。\n"
                "先加一个「+ 录入数据」，再删这个。")
            return
        self.assist_rows.remove(item)
        item["frame"].destroy()
        self._render_assists(rebuild_mapping=True)

    # ---------- 模板：存 / 读 / 删 ----------
    def _refresh_templates(self, select=None):
        try:
            names = TPL.list_templates()
        except Exception:
            names = []
        self.cmb_tpl["values"] = names
        if select is not None:
            self.var_tpl.set(select)
        self.lbl_tpl.config(text=f"{len(names)} 个模板" if names else "还没有模板")

    def _clear_rows(self):
        for it in list(self.assist_rows):
            it["frame"].destroy()
        self.assist_rows.clear()

    def get_account(self) -> str:
        """科目代码 = 步骤列表里那一行「科目代码」的值（取不到就空）。"""
        for it in self.assist_rows:
            if (it["kind"].get() == KIND_FIELD
                    and it["name"].get().strip() == engine.ACCOUNT_FIELD):
                return it["value"].get().strip()
        return ""

    def set_account(self, value: str) -> None:
        """给测试和模板载入用：把科目那一行改成固定值并填上。"""
        for it in self.assist_rows:
            if (it["kind"].get() == KIND_FIELD
                    and it["name"].get().strip() == engine.ACCOUNT_FIELD):
                it["mode"].set(engine.MODE_FIXED)
                it["value"].set(value)
                self._sync_assist_states()
                return

    def _apply_spec(self, spec):
        """把一份配置铺到界面上（不加任何自动回车 —— 模板里写的是什么就是什么）。"""
        self._clear_rows()
        self.var_side.set(spec.side)
        for s in spec.normalized_steps():
            if isinstance(s, engine.KeyStep):
                self._add_row("key", key=s.key, times=s.times, note=s.note)
            else:
                self._add_row("field", name=s.name, mode=s.mode,
                              value=s.value, lower=s.lower)
        self._render_assists(rebuild_mapping=True)
        self._refresh_preview()

    def on_load_template(self):
        name = self.var_tpl.get().strip()
        if not name:
            return
        try:
            spec, meta = TPL.load(name)
            spec.validate()                 # 只校验配置本身（不校验数据是不是齐）
        except Exception as e:
            messagebox.showerror("这个模板打不开", str(e))
            return
        self._apply_spec(spec)
        self.log(f"已载入模板「{name}」{'（保存于 ' + meta['saved_at'] + '）' if meta.get('saved_at') else ''}")
        self.lbl_tpl.config(text=f"已载入 {name}")

    def on_save_template(self):
        name = self.var_tpl.get().strip()
        if not name:
            self.on_save_template_as()
            return
        try:
            spec, _rows = self._collect()
            spec.validate()
            path = TPL.save(name, spec)
        except Exception as e:
            messagebox.showwarning("没存成", str(e))
            return
        self._refresh_templates(select=name)
        self.log(f"模板已保存：{path}")
        self.lbl_tpl.config(text=f"已保存 {name}")

    def on_save_template_as(self):
        name = simpledialog.askstring(
            "另存为模板", "给这个模板起个名字（比如：领料单 / 出库单 / 发出商品）：",
            parent=self.root)
        if not name:
            return
        try:
            spec, _rows = self._collect()
            spec.validate()
        except Exception as e:
            messagebox.showwarning("还不能存", str(e))
            return
        if TPL.exists(name) and not messagebox.askyesno(
                "已经有同名模板", f"「{name}」已经存在，要覆盖它吗？"):
            return
        try:
            path = TPL.save(name, spec)
        except Exception as e:
            messagebox.showwarning("没存成", str(e))
            return
        self._refresh_templates(select=TPL._safe_name(name))
        self.log(f"模板已保存：{path}")

    def on_delete_template(self):
        name = self.var_tpl.get().strip()
        if not name:
            messagebox.showinfo("先选一个", "先在左边挑一个模板，再删。")
            return
        if not messagebox.askyesno("删模板", f"确定要删掉模板「{name}」吗？\n（只是删配置，不动已经录好的凭证）"):
            return
        try:
            TPL.delete(name)
        except Exception as e:
            messagebox.showwarning("没删成", str(e))
            return
        self.var_tpl.set("")
        self._refresh_templates()
        self.log(f"模板已删除：{name}")

    def _debounce(self, fn, ms=300):
        """
        改动后延迟刷新：免得每敲一个字就重建一次界面。

        共用一个定时器槽 —— 连着改好几处时，只跑最后那一次。
        """
        if self._assist_job:
            try:
                self.root.after_cancel(self._assist_job)
            except Exception:
                pass
        self._assist_job = self.root.after(ms, fn)

    def _sync_assist_states(self):
        """
        把每一行的控件状态同步成和「类型」「来源」一致。

        · 类型是「按键」→ 把中间那块换成键/次数/备注，隐藏字段那组
        · 类型是「录入数据」→ 反过来；且只有「固定值」才放开值输入框

        ★ 这里踩过一个坑：切换来源原来只走 _on_assist_changed()，
          而它只重建「列对应」和预览、不动控件状态 ——
          结果是切到「固定值」之后输入框还是灰的，根本填不了值，
          看上去就像"按键没反应"。所以同步状态的活儿必须单独抽出来，
          凡是可能影响行状态的路径都要调它。
        """
        for it in self.assist_rows:
            is_key = it["kind"].get() == KIND_KEY
            # 只 pack 对应的那一块（容器 mid 本身位置固定，不会带着按钮乱跑）
            it["box_field"].pack_forget()
            it["box_key"].pack_forget()
            (it["box_key"] if is_key else it["box_field"]).pack(
                side="left", fill="x", expand=True)
            if not is_key:
                it["value_entry"].config(
                    state="normal" if it["mode"].get() == engine.MODE_FIXED else "disabled")

    def _render_assists(self, rebuild_mapping=False):
        """按当前顺序重排界面上的行，并同步刷新序号、输入框状态和预览。"""
        for it in self.assist_rows:
            it["frame"].pack_forget()
        for i, it in enumerate(self.assist_rows):
            it["no"].config(text=f"{i + 1}.")
            it["frame"].pack(fill="x", pady=6)

        self._sync_assist_states()

        if rebuild_mapping:
            self._rebuild_mapping(keep=True)
        self.root.after_idle(self._sync_left_width)   # 步骤变了，左栏可能要变宽
        self._refresh_preview()

    def _on_mode_selected(self, item):
        """
        切换「来源」下拉时立刻生效（不等防抖）。

        除了同步控件状态，还顺手把光标送进固定值输入框 ——
        切换来源的下一步十有八九就是填那个值。
        """
        self._sync_assist_states()
        if item["mode"].get() == engine.MODE_FIXED:
            item["value_entry"].focus_set()
        self._on_assist_changed()

    def _on_kind_selected(self, item):
        """切换「类型」（录入数据 / 按键）时立刻换掉中间那块控件。"""
        self._sync_assist_states()
        self._on_assist_changed()

    def _on_assist_changed(self):
        self._assist_job = None
        self._sync_assist_states()          # ← 少了这一句，切换来源就是"假按键"
        self._rebuild_mapping(keep=True)
        self._refresh_preview()

    # ---------- 借方 / 贷方 ----------
    def _current_assists(self):
        """
        把界面上的步骤读成列表（顺序即执行顺序），可混 AssistField / KeyStep。

        两种步骤共用一个有序列表 —— 所以「按键」能插在两个字段中间，
        这正是这次改造的核心：顺序由用户排，键序由程序推。
        """
        label_to_key = {v: k for k, v in engine.KEY_LABELS.items()}
        out = []
        for it in self.assist_rows:
            if it["kind"].get() == KIND_KEY:
                try:
                    times = int(it["times"].get())
                except (TypeError, ValueError):
                    times = 1
                out.append(engine.KeyStep(
                    key=label_to_key.get(it["key"].get().strip(), "enter"),
                    times=max(1, min(engine.KEY_MAX_TIMES, times)),
                    note=it["note"].get().strip()))
                continue

            name = it["name"].get().strip()
            if not name:
                continue
            mode = "fixed" if it["mode"].get() == engine.MODE_FIXED else "data"
            out.append(engine.AssistField(name, mode, it["value"].get().strip(),
                                          bool(it["lower"].get())))
        return out

    def _field_names(self):
        """「列对应」下拉里可选的字段名 —— 就是步骤里那些「来自数据」的字段。"""
        return engine.VoucherSpec(assists=self._current_assists()).all_field_names()

    # ---------- 右：数据 ----------
    def _build_right(self, parent):
        f5 = Card(parent, "③ 粘贴数据", self)
        f5.pack(fill="both", expand=False)
        self.txt_data = tk.Text(f5.body, height=7, wrap="none", undo=True,
                                font=FONT_MONO,
                                background=self.pal["surface"],
                                foreground=self.pal["text"],
                                relief="solid", borderwidth=1,
                                highlightthickness=0,
                                insertbackground=self.pal["text"])
        self.txt_data.pack(fill="both", expand=True,
                           padx=PAD_M, pady=(PAD_M, PAD_XS))

        bar = ttk.Frame(f5.body)
        bar.pack(fill="x", padx=12, pady=(0, 4))
        ttk.Button(bar, text="解析数据", command=self.on_parse).pack(side="left")
        ttk.Button(bar, text="清空", command=self.on_clear).pack(side="left", padx=6)
        ttk.Label(bar, style="Muted.TLabel",
                  text="借方金额取「金额」那一列").pack(side="left", padx=10)

        ttk.Label(f5.body, style="Muted.TLabel",
                  text="Excel 要先选中所有列再复制；逐列粘时每列之间空一行").pack(
            anchor="w", padx=12, pady=(0, 10))

        f6 = Card(parent, "④ 列对应", self)
        f6.pack(fill="x", pady=(10, 0))
        self.frame_map = ttk.Frame(f6.body, style="Card.TFrame")
        self.frame_map.pack(fill="x", padx=PAD_M, pady=PAD_M)
        self.lbl_hint = ttk.Label(self.frame_map, style="Muted.TLabel",
                                  text="先粘贴数据，再点「解析数据」")
        self.lbl_hint.pack(anchor="w", pady=(0, PAD_XS))

        f7 = Card(parent, "⑤ 预览", self)
        f7.pack(fill="both", expand=True, pady=(10, 0))
        self.tree = ttk.Treeview(f7.body, show="headings", height=8)
        self.tree.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=10)
        sb = ttk.Scrollbar(f7, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y", pady=10, padx=(0, 12))
        self.tree.configure(yscrollcommand=sb.set)

        # ★ 按键序列实时显示：改了任何设置（方向 / 小写 / 顺序 / 空回车次数…）
        #   这里立刻跟着变，不用等到点「空跑检查」才知道生效没有。
        f8 = Card(parent, "按键序列（第一行，实时）", self)
        f8.pack(fill="x", pady=(10, 0))
        self.lbl_seq = ttk.Label(f8.body, justify="left", style="Muted.TLabel",
                                 wraplength=560, text="（先填①科目代码）")
        self.lbl_seq.pack(anchor="w", padx=12, pady=8)
        f8.body.bind("<Configure>", lambda e: self.lbl_seq.config(
            wraplength=max(320, e.width - 8)))

    # ---------- 底：按钮 + 日志 ----------
    def _build_bottom(self, parent):
        bar = ttk.Frame(parent)
        bar.pack(fill="x")
        # 主色只给"开始录入"—— 页面上只有一个按钮该被一眼看到
        self.btn_dry = ttk.Button(bar, text="空跑检查（不按键）", style="Bar.TButton", command=self.on_dry_run)
        self.btn_dry.pack(side="left")
        self.btn_run = ttk.Button(bar, text="开始录入", style="Accent.TButton",
                                  command=self.on_run)
        self.btn_run.pack(side="left", padx=PAD_S)
        self.btn_stop = ttk.Button(bar, text="中止", style="Bar.TButton", command=self.on_stop, state="disabled")
        self.btn_stop.pack(side="left")

        self.txt_log = tk.Text(parent, height=7, wrap="word", state="disabled",
                               font=FONT_MONO,
                               background=self.pal["log_bg"],
                               foreground=self.pal["log_fg"],
                               relief="solid", borderwidth=1,
                               highlightthickness=0,
                               insertbackground=self.pal["text"])
        self.txt_log.pack(fill="both", expand=True, pady=(PAD_S, 0))

    # ==================================================
    # 数据解析与预览
    # ==================================================
    def on_clear(self):
        self.txt_data.delete("1.0", "end")
        self.columns, self.raw_rows, self.rows = [], [], []
        for w in self.frame_map.winfo_children():
            w.destroy()
        ttk.Label(self.frame_map, style="Muted.TLabel",
                  text="先粘贴数据，再点「解析数据」").pack(anchor="w")
        self.tree.delete(*self.tree.get_children())

    def on_parse(self):
        try:
            cols, rows = engine.parse_pasted(self.txt_data.get("1.0", "end"))
        except ValueError as e:
            messagebox.showerror("解析失败", str(e))
            return

        self.columns, self.raw_rows = cols, rows
        self._rebuild_mapping()
        self.log(f"解析成功：{len(rows)} 行 × {len(cols)} 列")
        if len(cols) == 1:
            self.log("　只有一列，已认成「列1」。如果你本来粘了多列，"
                     "多半是漏了列之间的分隔符 —— 回 Excel 重新「选中所有列」再复制。")
            self.log("　然后在「④ 列对应」把「列1」选成你要填的那个字段。")
        self._refresh_preview()

    def _rebuild_mapping(self, keep=True):
        """
        重建「列对应」的下拉框。

        keep=True 时尽量保留用户原来的选择 —— 改辅助核算项目会走这条路，
        不清掉她的既有配置更省事。
        """
        old = {c: v.get() for c, v in self.col_vars.items()} if keep else {}

        for w in self.frame_map.winfo_children():
            w.destroy()
        self.col_vars = {}

        if not self.columns:
            ttk.Label(self.frame_map, style="Muted.TLabel",
                      text="先粘贴数据，再点「解析数据」").pack(anchor="w")
            return

        names = self._field_names()                        # 按录入顺序
        choices = [engine.IGNORE_COLUMN] + names
        guess = engine.guess_mapping(self.columns, names)

        for col in self.columns:
            box = ttk.Frame(self.frame_map)
            box.pack(side="left", padx=(0, 16))
            ttk.Label(box, text=col, style="Muted.TLabel").pack(anchor="w")

            prev = old.get(col)
            if prev in choices:
                initial = prev
            else:
                fld = guess.get(col, "")
                initial = fld if fld in choices else engine.IGNORE_COLUMN

            v = tk.StringVar(value=initial)
            cb = ttk.Combobox(box, textvariable=v, values=choices,
                              state="readonly", width=10)
            cb.pack()
            cb.bind("<<ComboboxSelected>>", lambda e: self._refresh_preview())
            self.col_vars[col] = v

    def _collect(self):
        """从界面读配置，返回 (spec, rows)。"""
        mapping = {}
        for col, v in self.col_vars.items():
            label = v.get()
            mapping[col] = "" if label == engine.IGNORE_COLUMN else label
        rows = engine.apply_mapping(self.raw_rows, mapping)

        spec = engine.VoucherSpec(
            account=self.get_account(),
            assists=self._current_assists(),
            side=self.var_side.get(),
        )

        # ★ 全部是「固定值」的配置没有数据可取 —— 以前会卡在"没有数据行"。
        #   现在按「③ 运行设置」里的行数造出空行，照样能录。
        if not rows:
            fields = spec.normalized_assists()
            if fields and all(f.mode == "fixed" for f in fields):
                try:
                    n = int(self.var_rows.get())
                except (TypeError, ValueError):
                    n = 1
                rows = [{} for _ in range(max(1, n))]

        return spec, rows

    def _set_seq_text(self, text):
        """
        更新"实时序列"那一行。

        用 getattr 兜一下：构造界面时先建左半边（会走到刷新预览），
        那时右边的这块标签还没建出来 —— 不能硬取。
        """
        lbl = getattr(self, "lbl_seq", None)
        if lbl is not None:
            lbl.config(text=text)

    def _update_seq_label(self, spec, rows):
        """
        实时显示第一行的按键序列。

        ★ 为什么要实时显示：配置项变多之后（方向 / 小写 / 顺序 / 空回车次数…），
          改完只能靠点「空跑检查」才知道生效没有 —— 而"改了没反应"正是
          最容易让人怀疑程序坏了的地方。放在这里，改一下就能看见。
        """
        if not spec.account.strip():
            self._set_seq_text("（先填①科目代码）")
            return
        try:
            self._set_seq_text(
                engine.sequence_text(spec, rows[0] if rows else {}))
        except Exception as e:
            self._set_seq_text(f"（配置还有问题：{e}）")

    def _refresh_preview(self):
        try:
            spec, rows = self._collect()
        except Exception:
            self._set_seq_text("（配置还不完整）")
            return

        # 序列先算 —— 就算还没粘数据，也能看到结构对不对
        self._update_seq_label(spec, rows)

        if not self.raw_rows:
            return

        # 预览的列 = 步骤里的字段（金额/数量也是字段了，加了才有）
        fields = spec.normalized_assists()
        cols = [a.name for a in fields]

        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = cols
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=120, anchor="center")

        for r in rows[:500]:
            self.tree.insert("", "end", values=[a.resolve(r) for a in fields])

        self.rows = rows

    # ==================================================
    # 动作
    # ==================================================
    def on_dry_run(self):
        try:
            spec, rows = self._collect()
            spec.validate(rows)
        except ValueError as e:
            messagebox.showwarning("还不能跑", str(e))
            return

        self.log("=" * 56)
        self.log("【空跑检查】不按任何键")
        for line in engine.summarize(spec, rows).splitlines():
            self.log("  " + line)
        self.log("=" * 56)
        self.log("如果上面的内容没问题，就点「开始录入」。")

    def on_run(self):
        try:
            spec, rows = self._collect()
            spec.validate(rows)
        except ValueError as e:
            messagebox.showwarning("还不能跑", str(e))
            return

        other = "借方" if spec.is_credit else "贷方"
        me = spec.side
        ok = messagebox.askyesno(
            "开始前请确认",
            f"以下三件事都做好了吗？\n\n"
            f"1. 金蝶里已经新建好一张空白凭证，凭证字、日期已填\n"
            f"2. {other}那几行已经手工填完\n"
            f"3. 光标停在第一条【{me}】分录的摘要栏\n\n"
            f"点「是」之后 5 秒开始录入。中途需要停下就点「中止」。")
        if not ok:
            return

        self.stop_flag.clear()
        self.btn_run.config(state="disabled")
        self.btn_dry.config(state="disabled")
        self.btn_stop.config(state="normal")

        self.worker = threading.Thread(target=self._work, args=(spec, rows), daemon=True)
        self.worker.start()

    def on_stop(self):
        self.stop_flag.set()
        self.logq("收到中止指令，会在当前这一行结束后停下…")
        self.btn_stop.config(state="disabled")

    # ==================================================
    # 后台执行
    # ==================================================
    def _work(self, spec, rows):
        g = None
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            journal = Journal(os.path.join(
                LOG_DIR, f"录入日志_{time.strftime('%Y%m%d_%H%M%S')}.csv"))
            journal.event("start", note=(
                f"版本 v{APP_VERSION}  方向={spec.side}  科目={spec.account}  "
                f"辅助核算={'/'.join(a.name for a in spec.normalized_assists())}"))

            try:
                pause = float(self.var_pause.get())
            except (TypeError, ValueError):
                pause = 1.0

            g = Guard(title_keyword=self.var_title.get().strip() or "凭证录入",
                      paste_mode="smart", pause_scale=pause,
                      check_focus=self.var_check_focus.get(),
                      journal=journal)

            self.logq(f"正在查找金蝶窗口（标题包含「{g.title_keyword}」）…")
            g.attach()
            self.logq("找到窗口了。")

            for i in range(5, 0, -1):
                self.logq(f"  {i} 秒后开始，请切到金蝶凭证录入界面")
                time.sleep(1)

            g.log_focus_info()          # 记一次「前台窗口是谁」，万一出问题好排查
            g.ensure_ready()

            assists = spec.normalized_assists()

            def on_row(i, total, row):
                journal.line(voucher=spec.account, account=spec.account,
                             debit=row.get(engine.MONEY_FIELD, ""),
                             note=f"第 {i} 行  " + "  ".join(
                                 f"{a.name}={a.resolve(row)}" for a in assists))
                brief = "  ".join(f"{a.name}={a.resolve(row)}" for a in assists)
                self.logq(f"  {i:>3}/{total}   {brief}   "
                          f"金额={row.get(engine.MONEY_FIELD, '')}")

            done = engine.execute(g, spec, rows, on_row=on_row,
                                  should_stop=self.stop_flag.is_set)

            self.logq(f"完成：成功录入 {done} 行。")
            self.logq("注意：脚本不会替你保存凭证 —— 请人工核对后自行保存。")
            self.logq(f"逐行日志：{journal.path if hasattr(journal, 'path') else LOG_DIR}")

        except GuardError as e:
            if g:
                g.alarm()
            self.logq("")
            self.logq("【已安全中止】" + str(e))
            self.logq("请人工看一眼金蝶当前这张凭证，把多录、错录的行删掉，")
            self.logq("再把光标移到正确位置，重新点「开始录入」。")
        except engine.StopRequested as e:
            self.logq(str(e))
        except Exception as e:
            self.logq(f"【出错】{type(e).__name__}: {e}")
        finally:
            if g:
                g.detach()
            self.root.after(0, self._finish)

    def _finish(self):
        self.btn_run.config(state="normal")
        self.btn_dry.config(state="normal")
        self.btn_stop.config(state="disabled")

    # ==================================================
    # 日志
    # ==================================================
    def log(self, msg):
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", str(msg) + "\n")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def logq(self, msg):
        self.log_queue.put(msg)

    def _pump_log(self):
        try:
            while True:
                self.log(self.log_queue.get_nowait())
        except queue.Empty:
            pass
        self.root.after(120, self._pump_log)


def main():
    # 打包成【无控制台】的 exe 之后，sys.stdout / sys.stderr 会是 None，
    # 那时候任何一句 print 都会抛异常，把程序直接打挂。
    # 这里兜一下：有地方就正常输出，没有就丢进空设备。
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    try:                                   # 高 DPI 屏幕上不糊
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
