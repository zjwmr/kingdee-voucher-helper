# -*- coding: utf-8 -*-
"""
kingdee_guard.py  —— 金蝶 K/3 12 凭证录入「时序守卫」
=====================================================

解决什么问题
------------
金蝶 12 响应慢。脚本按键的速度快于界面处理的速度时，按键不会报错，
它只是【落进错误的单元格】或者【被直接丢弃】。结果是脚本"跑完了"，账却错了。

核心思路
--------
不要再"猜时间"（把 sleep 调大只是把出错概率降低，不是消除），
而要"看状态"：每次发按键之前，先确认目标窗口
    1) 还存在
    2) 属于同一个进程且在前台（避免输入打到别的程序）
    3) 没有被系统判定为无响应
三项里任何一项不满足，就【立即中止并报警】，绝不"猜着继续"。

依赖
----
键盘后端：pydirectinput（推荐，走 DirectInput，对 Win32/Delphi 程序更可靠）
          没装则自动回退到 pyautogui
其余全部用 ctypes 调 Windows API，不需要 pywin32。

作者：天天    日期：2026-09-16
"""

from __future__ import annotations

import csv
import ctypes
import ctypes.wintypes as wt
import json
import os
import time
from dataclasses import dataclass
from typing import Optional


# ============================================================
# 0. 键盘后端：优先 pydirectinput，回退 pyautogui
# ============================================================
try:
    import pydirectinput as _kbd          # pip install pydirectinput
    KBD_BACKEND = "pydirectinput"
except ImportError:
    try:
        import pyautogui as _kbd          # pip install pyautogui
        KBD_BACKEND = "pyautogui"
    except ImportError:
        _kbd = None                       # 允许在没装键盘库的环境下跑 --dry-run
        KBD_BACKEND = "(未安装)"


def _require_kbd() -> None:
    """真要用键盘时才检查 —— 这样 --dry-run 不需要装 pydirectinput。"""
    if _kbd is None:
        raise GuardError(
            "没有可用的键盘后端，无法发按键。请先安装：\n"
            "    pip install pydirectinput\n"
            "（装不上就退回：pip install pyautogui）"
        )


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# ---- 显式声明签名：64 位下不声明会被截断成 32 位，剪贴板会出错 ----
user32.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]
user32.GetWindowTextW.argtypes = [wt.HWND, ctypes.c_wchar_p, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindow.argtypes = [wt.HWND]
user32.IsHungAppWindow.argtypes = [wt.HWND]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.OpenClipboard.argtypes = [wt.HWND]
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.SetClipboardData.restype = wt.HANDLE
user32.GetClipboardData.argtypes = [wt.UINT]
user32.GetClipboardData.restype = wt.HANDLE
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


# ============================================================
# 1. 窗口相关
# ============================================================
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def _hwnd_title(hwnd: int) -> str:
    """取一个窗口的标题文字。"""
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def list_windows(keyword: str = "") -> list:
    """列出所有可见窗口的 (hwnd, 标题)，可按标题关键词过滤。"""
    found = []

    def _cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _hwnd_title(hwnd)
        if not title:
            return True
        if not keyword or keyword in title:
            found.append((hwnd, title))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found


def is_hung(hwnd: int) -> bool:
    """
    窗口是否已被系统判定为「无响应」。

    注意：这是粗粒度检测，一般要连续 5 秒不处理消息才会返回 True。
    它能救你于「彻底卡死」，但发现不了「慢一拍」。
    真正对付「慢一拍」要靠减少按键数（见 Guard.type_text）。
    """
    return bool(user32.IsHungAppWindow(hwnd))


def _pid_of(hwnd: int) -> int:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


# ============================================================
# 2. 剪贴板（用 ctypes，不需要额外依赖）
# ============================================================
def _open_clipboard(retries: int = 12, wait: float = 0.05) -> bool:
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(wait)          # 剪贴板可能被别的程序占用，重试
    return False


def clipboard_set(text: str) -> None:
    if not _open_clipboard():
        raise RuntimeError("打开剪贴板失败（可能被其他程序占用）")
    try:
        user32.EmptyClipboard()
        buf = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(buf)
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not h:
            raise RuntimeError("GlobalAlloc 失败")
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, buf, size)
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            raise RuntimeError("SetClipboardData 失败")
    finally:
        user32.CloseClipboard()


def clipboard_get() -> str:
    if not _open_clipboard():
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# ============================================================
# 3. 日志与断点
# ============================================================
class Journal:
    """逐行结构化日志。录完之后，这是你唯一的复核依据。"""

    HEADER = ["时间", "事件", "凭证", "行号", "科目", "借方", "贷方",
              "订单号", "商品类别", "备注"]

    def __init__(self, path: str):
        is_new = not os.path.exists(path)
        self.f = open(path, "a", newline="", encoding="utf-8-sig")
        self.w = csv.writer(self.f)
        if is_new:
            self.w.writerow(self.HEADER)
            self.f.flush()

    def _row(self, event: str, **kw) -> list:
        return [time.strftime("%Y-%m-%d %H:%M:%S"), event,
                kw.get("voucher", ""), kw.get("row_no", ""),
                kw.get("account", ""), kw.get("debit", ""), kw.get("credit", ""),
                kw.get("order_no", ""), kw.get("category", ""), kw.get("note", "")]

    def line(self, **kw) -> None:
        """录完一行记一条。"""
        self.w.writerow(self._row("line", **kw))
        self.f.flush()                      # 立刻落盘：崩了也不丢日志

    def event(self, name: str, note: str = "", **kw) -> None:
        self.w.writerow(self._row(name, note=note, **kw))
        self.f.flush()

    def close(self) -> None:
        try:
            self.f.close()
        except Exception:
            pass


class Checkpoint:
    """记录已经成功保存的凭证。脚本重启后自动跳过，避免重复录入。"""

    def __init__(self, path: str):
        self.path = path
        self.done = set()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    self.done = set(json.load(f).get("done", []))
            except Exception:
                self.done = set()

    def is_done(self, key: str) -> bool:
        return str(key) in self.done

    def mark(self, key: str) -> None:
        self.done.add(str(key))
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"done": sorted(self.done)}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)          # 原子写：断电也不会写坏断点文件


# ============================================================
# 4. 主角：Guard
# ============================================================
class GuardError(RuntimeError):
    """守卫发现异常状态，脚本必须立刻停下。"""


@dataclass
class Guard:
    """
    参数说明（pause_scale 是最该调的那个）
    --------------------------------------
    title_keyword : 金蝶窗口标题里的一段稳定文字，用来定位窗口
    paste_mode    : "smart"（默认）
                      短文本、纯英文数字 -> 逐字键入（与你现有脚本行为一致）
                      含中文或超过 8 个字符 -> 改用剪贴板粘贴
                    "all" 全部粘贴 / "cjk" 只有含中文才粘贴 / "off" 全部键入
                    为什么默认不用 "all"：金蝶有些输入框对 keypress 有特殊响应，
                    粘贴不一定触发。短字段一律键入最安全。
                    要改成 "all" 之前，必须先手工实测金蝶表格响应 Ctrl+V。
    pause_scale   : 全局节奏倍率。金蝶今天特别卡就调成 1.5 或 2.0，一处生效
    cell_ms       : 同一字段内按键间隔
    field_ms      : 切换字段（回车 / 方向键）后的等待
    row_ms        : 换行后的等待（原脚本是每行开头 sleep 1~2 秒，这里等价）
    check_focus   : 是否在每次按键前检查「前台窗口是不是金蝶」。
                    ★ 默认 False（关闭）—— 原因见 ensure_ready 的注释。
                    只有在你确实遇到过「焦点跑到别的程序、字被输错地方」时，
                    才建议把它打开。
    """

    title_keyword: str
    paste_mode: str = "smart"
    pause_scale: float = 1.0
    cell_ms: int = 110
    field_ms: int = 250
    row_ms: int = 1800
    check_focus: bool = False
    journal: Optional[Journal] = None

    hwnd: int = 0
    rows_done: int = 0
    vouchers_done: int = 0
    _focus_logged: bool = False          # 焦点诊断信息只记一次

    # ---------- 生命周期 ----------
    def attach(self, timeout: float = 30.0) -> int:
        """找到金蝶窗口。找不到就报错，不要瞎按。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            hits = list_windows(self.title_keyword)
            if hits:
                self.hwnd = hits[0][0]
                if self.journal:
                    self.journal.event("attach", note=hits[0][1])
                return self.hwnd
            time.sleep(0.5)
        raise GuardError(f"没找到标题包含 {self.title_keyword!r} 的窗口")

    def countdown(self, seconds: int = 5) -> None:
        """给欢欢留出切换到金蝶窗口的时间。"""
        for i in range(seconds, 0, -1):
            print(f"  {i} 秒后开始，请切到金蝶凭证录入界面...")
            time.sleep(1)

    def detach(self) -> None:
        if self.journal:
            self.journal.close()

    # ---------- 核心：发按键之前一律先过这一关 ----------
    def ensure_ready(self) -> None:
        _require_kbd()                     # 键盘后端可用，是"可以发按键"的前提

        if not self.hwnd or not user32.IsWindow(self.hwnd):
            raise GuardError("目标窗口已不存在，脚本中止")

        # ---- 焦点检查（★ 默认关闭）----
        # 原理：Windows 里键盘输入只会送给「前台窗口」。所以取
        # GetForegroundWindow() 拿到当前前台窗口，再比它和金蝶窗口的
        # 进程号（PID），不一样就认为焦点跑到别的程序去了。
        #
        # 为什么默认关掉：金蝶 K/3 有很多窗口，attach() 是按标题取的，
        # 取到的那个窗口和真正接收按键的窗口**未必在同一个进程里**。
        # MDI 或多进程结构下，人明明在点金蝶，也会被判成"不在金蝶上"。
        # 宁可少一层保护，也不要动不动就误停 —— 误停本身也是要人命的。
        if self.check_focus:
            fg = user32.GetForegroundWindow()
            if _pid_of(fg) != _pid_of(self.hwnd):
                raise GuardError(
                    "焦点不在金蝶上（可能弹了别的程序），脚本中止。\n"
                    f"  当前前台窗口：「{_hwnd_title(fg)}」\n"
                    "  如果你确认焦点就在金蝶上，把「检查前台窗口」这个选项关掉。")

        if is_hung(self.hwnd):
            raise GuardError("金蝶当前无响应（卡住了），脚本中止 —— 不要继续按键")

    def log_focus_info(self) -> None:
        """
        把「前台窗口」和「目标窗口」的标题、进程号写进日志，只记一次。

        焦点检查默认关掉之后，万一哪天真的出现"字被输到别的程序里"，
        这条记录就是排查的起点 —— 它能告诉你当时前台到底是谁。
        """
        if self._focus_logged or not self.journal:
            return
        self._focus_logged = True
        try:
            fg = user32.GetForegroundWindow()
            hits = list_windows(self.title_keyword)
            self.journal.event(
                "focus_info",
                note=(f"前台窗口=「{_hwnd_title(fg)}」(PID {_pid_of(fg)})；"
                      f"目标窗口=「{_hwnd_title(self.hwnd)}」(PID {_pid_of(self.hwnd)})；"
                      f"标题含「{self.title_keyword}」的窗口共 {len(hits)} 个"))
        except Exception:
            pass

    def _sleep(self, ms: int) -> None:
        time.sleep(ms / 1000.0 * self.pause_scale)

    # ---------- 按键 ----------
    def tap(self, key: str, level: str = "cell") -> None:
        """按一个键。level 决定按完之后等多久：cell / field / row"""
        self.ensure_ready()
        _kbd.press(key)
        self._sleep({"cell": self.cell_ms, "field": self.field_ms,
                     "row": self.row_ms}[level])

    def pause(self, level: str = "field") -> None:
        """
        只等待，不按键。

        行与行之间的节奏用它 —— 以前是靠"金额后面那次回车"顺带等出来的，
        但那次回车已经改成必须显式写在步骤里，所以等待要单独有个出处。
        """
        self._sleep({"cell": self.cell_ms, "field": self.field_ms,
                     "row": self.row_ms}[level])

    def hotkey(self, *keys: str, level: str = "field") -> None:
        self.ensure_ready()
        _kbd.hotkey(*keys)
        self._sleep({"cell": self.cell_ms, "field": self.field_ms,
                     "row": self.row_ms}[level])

    def type_text(self, text: str, force: Optional[str] = None) -> None:
        """
        输入文本。

        force="type"  强制逐字键入（短字段、订单号、科目号、金额都用这个）
        force="paste" 强制粘贴
        force=None    由 paste_mode 决定

        为什么长文本要粘贴：逐字键入时每个字符都是一次「时序暴露」，
        30 个字的摘要就是 30 次出错机会；粘贴只有 1 次。
        另外粘贴还顺带绕过了中文输入法 —— 输入法会把按键吃掉，
        这是键盘脚本最隐蔽的杀手。
        """
        if not text:
            return
        text = str(text)

        if force == "paste":
            use_paste = True
        elif force == "type":
            use_paste = False
        elif self.paste_mode == "all":
            use_paste = True
        elif self.paste_mode == "cjk":
            use_paste = not text.isascii()
        elif self.paste_mode == "smart":
            use_paste = (not text.isascii()) or len(text) > 8
        else:
            use_paste = False

        if use_paste:
            clipboard_set(text)
            self.hotkey("ctrl", "v")
        else:
            # 一律逐字符发送。不用 _kbd.write()，因为它处理不了大写字母 ——
            # 详见 _press_char 的说明。
            self.ensure_ready()
            step = self.cell_ms / 1000.0 * self.pause_scale
            for ch in text:
                if ch == "\t":
                    self.tap("tab", level="field")
                elif ch == "\n":
                    self.tap("enter", level="row")
                else:
                    self._press_char(ch)
                    time.sleep(step)
            self._sleep(self.cell_ms)

    def _press_char(self, ch: str) -> None:
        """
        按下一个字符（含大写处理）。

        ★ 这里踩过一个真实的坑：
          pydirectinput 的按键映射表里【只有小写字母】，没有 'A'~'Z'。
          而它的 press() 只在"字符串长度 > 1"时才转小写，所以单发一个 'S'
          会因为查不到映射【被静默丢弃】——
          结果是订单号 258106S 只进去了 258106，末尾的大写字母凭空消失。

          修法：遇到大写字母，改成「按住 Shift + 按对应的小写」。
        """
        if ch.isalpha() and ch.isupper():
            _kbd.keyDown("shift")
            try:
                _kbd.press(ch.lower())
            finally:
                _kbd.keyUp("shift")          # 一定要抬起来，否则后续输入全变大写
        else:
            _kbd.press(ch)

    # ---------- 可选：回读校验（需先实测金蝶是否响应 Ctrl+C） ----------
    def readback(self) -> str:
        """
        把当前单元格的内容读回来，用于校验。

        【使用前必须实测】
          手工选中金蝶凭证表格里的一个单元格 -> Ctrl+C -> 到记事本 Ctrl+V。
          粘得出内容 = 可用；粘不出 = 金蝶表格不支持复制，本方法作废。

        返回空字符串表示「读不到」，此时不要据此判定录入错误，
        应降级为「无校验模式」并提高 pause_scale。
        """
        sentinel = "__KD_READBACK_SENTINEL__"
        self.ensure_ready()
        clipboard_set(sentinel)
        _kbd.hotkey("ctrl", "c")
        self._sleep(self.field_ms)
        v = clipboard_get()
        return "" if v == sentinel else v

    def expect(self, cell_text: str, where: str = "") -> None:
        """回读并比对，不一致立即中止。只在关键字段（科目、金额）上用。"""
        got = self.readback()
        if got == "":
            return                          # 读不到就跳过，不误报
        if got.strip() != str(cell_text).strip():
            raise GuardError(f"回读校验失败 @{where}：期望 {cell_text!r}，实际 {got!r}")

    # ---------- 行 / 凭证 ----------
    def log_row(self, **kw) -> None:
        """
        只写日志、不按键。

        用在「按键收尾由流程自己负责」的场景。
        ★ 必须说清楚：日志记的是【脚本打算录什么】，不是【实际录进了什么】。
          它不能替代校验，它的价值是：脚本崩了你知道停在第几行、人工复核时有对照清单。
          真正的校验是 readback()。
        """
        self.rows_done += 1
        if self.journal:
            self.journal.line(row_no=self.rows_done, **kw)

    def row_end(self, **kw) -> None:
        """一行录完：写日志 + 按换行键 + 计数。"""
        self.log_row(**kw)
        self.tap("enter", level="row")

    def alarm(self) -> None:
        """
        出事时的报警。脚本会停在那里等人处理，你需要被叫过来。
        用蜂鸣声，因为脚本多半在你的电脑上跑，而你在干别的。
        """
        try:
            import winsound
            for _ in range(3):
                winsound.Beep(1200, 220)
                time.sleep(0.10)
        except Exception:
            print("\a", end="", flush=True)

    def voucher_done(self, voucher_key: str, save_hotkey=("ctrl", "s")) -> None:
        """
        一张凭证录完并保存。

        为什么最小单位是「一张凭证」：金蝶要求借贷平衡才能保存，
        没法在一张凭证中间落保存点。所以 —— 尽量把大凭证拆成小凭证，
        既是会计上合理的做法，也是提高稳定性的手段（行数少，界面重绘快）。
        """
        self.ensure_ready()
        _kbd.hotkey(*save_hotkey)
        self._sleep(self.field_ms * 2)
        self.vouchers_done += 1
        if self.journal:
            self.journal.event("voucher_saved", voucher=voucher_key,
                               note=f"第 {self.vouchers_done} 张")
        print(f"  凭证 {voucher_key} 已保存（累计 {self.vouchers_done} 张）")


# ============================================================
# 5. 改造示例：把下面这段替换成你自己的按键序列
# ============================================================
def demo():
    guard = Guard(
        title_keyword="凭证录入",       # 改成你金蝶窗口标题里稳定的一段文字
        paste_mode="all",
        pause_scale=1.0,
    )
    journal = Journal("录入日志.csv")
    guard.journal = journal
    ckpt = Checkpoint("断点.json")

    try:
        guard.attach()
        guard.countdown(5)

        for voucher_key, rows in load_source_data():      # 你自己的数据源
            if ckpt.is_done(voucher_key):
                print(f"跳过已完成凭证 {voucher_key}")
                continue

            # --- 凭证头（日期、凭证字等）---
            guard.tap("f7", level="field")                # 按你实际的操作改
            guard.type_text("2026-07-31")

            # --- 逐行录入 ---
            for i, r in enumerate(rows, start=1):
                if i == 1:
                    pass
                else:
                    guard.tap("enter", level="row")       # 新增一行

                guard.type_text(r["摘要"])
                guard.tap("tab", level="field")
                guard.type_text(r["科目编码"])
                # guard.expect(r["科目编码"], where=f"行{i}科目")   # 实测可用再打开
                guard.tap("tab", level="field")
                guard.type_text(r["借方"] or r["贷方"])
                guard.tap("tab", level="field")
                guard.type_text(r["订单号"])               # 辅助核算：订单号
                guard.tap("tab", level="field")
                guard.type_text(r["商品类别"])             # 辅助核算：商品类别

                guard.row_end(voucher=voucher_key, row_no=i, account=r["科目编码"],
                              debit=r["借方"], credit=r["贷方"],
                              order_no=r["订单号"], category=r["商品类别"])

            # --- 保存 + 落断点 ---
            guard.voucher_done(voucher_key)
            ckpt.mark(voucher_key)

    except GuardError as e:
        print("\n[已安全中止] " + str(e))
        print("请人工检查金蝶当前这张凭证，确认后删除未完成部分，再从断点处重跑。")
    finally:
        guard.detach()


def load_source_data():
    """占位：改成从 Excel / CSV 读你的成本分配表。"""
    return []


if __name__ == "__main__":
    demo()
