"""主窗口。

左侧菜单可打开三个功能窗口，并可集中设置悬浮倒计时的字体、字号、颜色、
置顶、透明度与点击穿透；右侧「今日任务」栏读取 DailyTasks/TodayTasks.csv。
点任务行的「开始」会弹出一个无边框纯数字倒计时，每秒递减；在主窗口点
「暂停」即可关闭并把剩余时间写回 CSV；倒计时自然归零则视为任务完成。

用法：
    python MainWindow.py
"""

import csv
import ctypes
import importlib.util
import io
import json
import math
import re
import subprocess
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from datetime import date, timedelta
from pathlib import Path
from tkinter import colorchooser, messagebox, ttk

import paths

import customtkinter as ctk
import pystray
from PIL import Image, ImageDraw

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x80000
WS_EX_TRANSPARENT = 0x20
WS_EX_TOPMOST = 0x8
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOMOVE = 0x2
SWP_NOSIZE = 0x1
SWP_NOACTIVATE = 0x10
LWA_COLORKEY = 0x1
LWA_ALPHA = 0x2
COLORKEY_REF = 0x030201


def _top_level_hwnd(widget):
    """取控件的真正顶层窗口句柄（Toplevel 无边框时用 GetAncestor 更可靠）。"""
    user32 = ctypes.windll.user32
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetAncestor.restype = ctypes.c_void_p
    return user32.GetAncestor(widget.winfo_id(), 2)


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def center_window(win):
    """用 Windows API 按真实外框把窗口移到屏幕正中央（需窗口已映射）。"""
    win.update_idletasks()
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, win.title())
        if not hwnd:
            return
        rect = _RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        real_w = rect.right - rect.left
        real_h = rect.bottom - rect.top
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        user32.SetWindowPos(hwnd, 0, (screen_w - real_w) // 2,
                            (screen_h - real_h) // 2, 0, 0, 0x0001 | 0x0004)
    except Exception:
        pass


BASE_DIR = paths.resource_dir()   # 只读资源：图标、主题、子窗口源码
DATA_DIR = paths.ensure_data_dir()  # 可写数据：首次运行自动迁移历史数据

TODAY_CSV = DATA_DIR / "DailyTasks" / "TodayTasks.csv"
LIB_CSV = DATA_DIR / "TaskLibrary" / "TaskList.csv"
DONE_CSV = DATA_DIR / "DoneOnceTasks.csv"
CONFIG_PATH = DATA_DIR / "timer_config.json"
LAST_CLEAR_PATH = DATA_DIR / "last_clear.txt"
DONE_MINUTES_PATH = DATA_DIR / "done_minutes.txt"

sys.path.insert(0, str(BASE_DIR / "TaskLibrary"))
from repeat_utils import (  # noqa: E402
    I_DUE, I_FREQ, I_LAST, I_NAME, I_TIME, I_TYPE,
    JOIN_NO, generate_timeline, is_valid_day_boundary, logical_today,
    normalize_day_boundary, normalize_type, read_done_minutes, recalc_rows,
    upgrade_rows,
)

DEFAULT_CONFIG = {
    "font_family": "华文琥珀",
    "font_size": 96,
    "color": "#ffffff",
    "alpha": 1.0,
    "topmost": True,
    "clickthrough": False,
    "day_boundary": "00:00",
}

# 显示名（中文） -> 实际字体名，只挑艺术风格字体
ART_FONTS = [
    ("琥珀体", "华文琥珀"),
    ("彩云体", "华文彩云"),
    ("行书", "华文行楷"),
    ("新魏碑", "华文新魏"),
    ("隶书", "华文隶书"),
    ("舒体", "方正舒体"),
    ("姚体", "方正姚体"),
    ("幼圆", "幼圆"),
    ("楷体", "楷体"),
    ("方块海报", "Bauhaus 93"),
    ("马戏海报", "Showcard Gothic"),
    ("卷曲花体", "Curlz MT"),
    ("滴血体", "Chiller"),
    ("小丑体", "Jokerman"),
    ("磁力体", "Magneto"),
    ("卡通手写", "Comic Sans MS"),
    ("圆润粗黑", "Arial Rounded MT Bold"),
]

MIN_ALPHA = 0.0

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "时间管理"


def startup_command():
    """返回写入注册表 Run 键的启动命令。"""
    exe = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        return f'"{exe}"'
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = pythonw
    return f'"{exe}" "{Path(__file__).resolve()}"'


def is_autostart_enabled():
    """读取注册表，判断当前程序是否已设置开机自启。"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY)
        try:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
        finally:
            winreg.CloseKey(key)
        return value == startup_command()
    except (OSError, FileNotFoundError):
        return False


def set_autostart(enabled):
    """开启或关闭开机自启，写入后回读注册表确认真正生效。"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        try:
            if enabled:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_NAME)
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)
    except OSError:
        return False
    # 回读验证：以注册表真实状态为准，避免被安全软件拦截后误判成功
    return is_autostart_enabled() == enabled


def load_config():
    """读取倒计时外观配置，缺失或损坏时回退到默认值。"""
    cfg = dict(DEFAULT_CONFIG)
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key in cfg:
                if key in data:
                    cfg[key] = data[key]
    except (OSError, ValueError, TypeError):
        pass

    try:
        cfg["font_size"] = int(cfg["font_size"])
    except (TypeError, ValueError):
        cfg["font_size"] = DEFAULT_CONFIG["font_size"]
    cfg["font_size"] = max(24, min(180, cfg["font_size"]))

    try:
        cfg["alpha"] = float(cfg["alpha"])
    except (TypeError, ValueError):
        cfg["alpha"] = DEFAULT_CONFIG["alpha"]
    cfg["alpha"] = max(MIN_ALPHA, min(1.0, cfg["alpha"]))

    cfg["font_family"] = str(cfg["font_family"])
    color = str(cfg["color"])
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = DEFAULT_CONFIG["color"]
    cfg["color"] = color

    for key in ("topmost", "clickthrough"):
        if not isinstance(cfg[key], bool):
            cfg[key] = DEFAULT_CONFIG[key]
    cfg["day_boundary"] = normalize_day_boundary(cfg.get("day_boundary"))
    return cfg


def save_config(cfg):
    """原子写配置；返回是否成功。"""
    try:
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        tmp.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp.replace(CONFIG_PATH)
        return True
    except OSError:
        return False


WINDOWS = [
    ("编辑任务库", BASE_DIR / "TaskLibrary" / "EditTaskLibrary.py"),
    ("选择今日任务", BASE_DIR / "DailyTasks" / "SelectTodayTasks.py"),
    ("编辑固定任务", BASE_DIR / "DailyTasks" / "EditFixedTasks.py"),
    ("已完成的不重复任务", BASE_DIR / "TaskLibrary" / "ViewDoneTasks.py"),
    ("愿望清单", BASE_DIR / "WishList" / "WishList.py"),
]

TIME_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(小时|分钟|秒|h|m|s)", re.I)


def read_rows():
    if not TODAY_CSV.exists():
        return [["TaskName", "RemainingTime"]]
    raw = TODAY_CSV.read_bytes()
    from ui_theme import decode_csv_bytes
    rows = list(csv.reader(io.StringIO(decode_csv_bytes(raw))))
    return rows if rows else [["TaskName", "RemainingTime"]]


def write_rows(rows):
    write_csv(TODAY_CSV, rows)


_cleared_today_in_process = None
_clear_retry_today = None


def _write_clear_marker(today):
    """尽力写 marker；失败时不抛异常。"""
    try:
        tmp = LAST_CLEAR_PATH.with_name(LAST_CLEAR_PATH.name + ".tmp")
        tmp.write_text(today, encoding="utf-8")
        tmp.replace(LAST_CLEAR_PATH)
        return True
    except OSError:
        return False


def clear_today_if_new_day():
    """逻辑日前进时清空今日任务，每个逻辑日最多一次。

    返回 True 表示「逻辑日已推进且今日任务已清空」，UI 应刷新。
    marker 采用先写后清的两阶段：marker 写成功才清空任务，避免写失败后重启重复清空。
    清空失败则把 marker 回滚为旧值，下次还能重试。
    marker 损坏或读取失败时视为「未知」，只重写 marker 不清空任务，避免误删。
    改日界线让逻辑日回退时不动任务也不改 marker。
    """
    global _cleared_today_in_process, _clear_retry_today
    today = logical_today()
    try:
        raw_last = LAST_CLEAR_PATH.read_text(encoding="utf-8").strip()
        last = date.fromisoformat(raw_last).isoformat()
    except (OSError, ValueError, TypeError):
        last = None

    # marker 无法确认：不清空任务，只重写 marker 为今天表示已处理。
    if last is None:
        _write_clear_marker(today)
        return False
    if last > today:
        return False

    retrying = _clear_retry_today == today
    if last == today and not retrying:
        return False

    # 本次进程已清过该逻辑日：不再重复清空。
    if _cleared_today_in_process == today and not retrying:
        return False

    # 先写 marker：写失败就不清空，重启后仍会重试，但不会重复清空已清的任务。
    if not _write_clear_marker(today):
        return False
    try:
        write_rows([["TaskName", "RemainingTime"]])
    except OSError:
        # 清空失败：回滚 marker；回滚也失败时置重试标志，绕过 last==today 拦截。
        if not _write_clear_marker(last):
            _clear_retry_today = today
        return False
    _cleared_today_in_process = today
    _clear_retry_today = None
    return True


def read_csv(path):
    if not path.exists():
        return []
    raw = path.read_bytes()
    from ui_theme import decode_csv_bytes
    return list(csv.reader(io.StringIO(decode_csv_bytes(raw))))


def write_csv(path, rows):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(buf.getvalue().encode("utf-8"))
    tmp.replace(path)


def read_lib():
    return upgrade_rows(read_csv(LIB_CSV))


def write_lib(rows):
    write_csv(LIB_CSV, rows)


def refresh_next_due():
    """按规则重算任务库 NextDueTime，有变化才写回。"""
    lib = read_lib()
    if not lib:
        return
    updated = recalc_rows(lib)
    if updated != lib:
        write_lib(updated)


def _read_done():
    rows = read_csv(DONE_CSV)
    if not rows or rows[0] != ["TaskName", "DoneDate"]:
        rows = [["TaskName", "DoneDate"]]
    return rows


def complete_task(name):
    """任务完成：从今日任务移除、累计耗时。

    不重复任务从任务库删除并移入 DoneOnceTasks.csv；
    其余任务更新上次执行日为今天并重算下次执行日。
    """
    today = logical_today()

    rows = read_csv(TODAY_CSV)
    kept = [rows[0]] if rows else [["TaskName", "RemainingTime"]]
    removed = False
    for r in rows[1:]:
        if not removed and len(r) >= 2 and r[0].strip() == name:
            removed = True
            continue
        kept.append(r)
    write_csv(TODAY_CSV, kept)

    lib = read_lib()
    target = None
    for row in lib[1:]:
        if row[I_NAME].strip() == name:
            target = row
            break
    if target is None:
        return
    all_minutes = read_done_minutes(DONE_MINUTES_PATH)
    all_minutes[today] = all_minutes.get(today, 0.0) + max(parse_time(target[I_TIME]) / 60.0, 0)
    try:
        tmp = DONE_MINUTES_PATH.with_name(DONE_MINUTES_PATH.name + ".tmp")
        tmp.write_text(
            json.dumps(all_minutes, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )
        tmp.replace(DONE_MINUTES_PATH)
    except OSError:
        pass

    if normalize_type(target[I_TYPE]) == "不重复":
        done = _read_done()
        if not any(r[0].strip() == name for r in done[1:] if len(r) >= 1):
            done.append([name, today])
        write_csv(DONE_CSV, done)
        remove_at = next(
            (i for i, r in enumerate(lib[1:], 1) if r[I_NAME].strip() == name), None
        )
        if remove_at is not None:
            del lib[remove_at]
    else:
        target[I_LAST] = today
        lib = recalc_rows(lib)
    write_lib(lib)


def parse_time(text):
    """把 '3h' / '1h30m' / '30分钟' / '01:20:30' 解析为秒。"""
    s = str(text).strip().lower()
    if ":" in s:
        parts = s.split(":")
        try:
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
            if len(parts) == 2:
                return int(parts[0]) * 60 + int(parts[1])
        except ValueError:
            return 0
    total = 0.0
    for m in TIME_RE.finditer(s):
        n = float(m.group(1))
        unit = m.group(2).lower()
        if unit in ("小时", "h"):
            total += n * 3600
        elif unit in ("分钟", "m"):
            total += n * 60
        else:
            total += n
    return int(total)


def format_time(seconds):
    """把秒数格式化为 'XhYmZs'（0 秒显示为 '0s'）。"""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s or not parts:
        parts.append(f"{s}s")
    return "".join(parts)


class ScrollArea(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        from ui_theme import create_scrollbar
        self.scrollbar = create_scrollbar(self, self.canvas)
        self.body = ttk.Frame(self.canvas)
        self.body.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        from ui_theme import bind_mousewheel
        bind_mousewheel(self.canvas, self.body)


class NumberWindow(tk.Toplevel):
    """无边框纯数字倒计时：只有一个跳动的数字，所有控制由主窗口调用。"""

    TRANSPARENT = "#010203"

    def __init__(self, master, task_name, total_seconds, on_pause, on_complete=None,
                 font_family="Consolas", font_size=96, color="#ffffff",
                 alpha=1.0, topmost=True, clickthrough=False):
        super().__init__(master)
        self.task_name = task_name
        self.remaining = max(int(total_seconds), 0)
        self.total = max(self.remaining, 1)
        # 绝对时钟基准：剩余秒数由「结束时刻 − 当前时刻」现算，
        # 不再靠每秒 self.remaining -= 1 累加，避免休眠/卡顿/后台节流导致走慢。
        self._wall_end = time.time() + self.remaining
        self._mono_end = time.monotonic() + self.remaining
        self.on_pause = on_pause
        self.on_complete = on_complete
        self.font_family = font_family
        self.font_size = int(font_size)
        self.color = color
        self._alpha = float(alpha)
        self._want_topmost = bool(topmost)
        self._done = False
        self.after_id = None
        self._watch_id = None

        self.overrideredirect(True)
        self.configure(bg=self.TRANSPARENT)
        self._apply_topmost(force=True)

        self.label = tk.Label(
            self,
            text=self.hms(),
            bg=self.TRANSPARENT,
            fg=self.color,
            font=(self.font_family, self.font_size, "bold"),
            padx=20,
            pady=10,
        )
        self.label.pack(fill="both", expand=True)
        self.label.bind("<ButtonPress-1>", self._drag_start)
        self.label.bind("<B1-Motion>", self._drag_move)

        self._place(center=True)
        self.set_clickthrough(clickthrough)
        self.after(50, self._apply_layered)
        self.after_id = self.after(1000, self.tick)
        self._watch_id = self.after(2000, self._watch_topmost)

    def _place(self, center=False, keep_center=False):
        old_x, old_y = self.winfo_x(), self.winfo_y()
        old_w, old_h = self.winfo_width(), self.winfo_height()
        self.update_idletasks()
        w = max(self.label.winfo_reqwidth(), 40)
        h = max(self.label.winfo_reqheight(), 40)
        if center:
            x = (self.winfo_screenwidth() - w) // 2
            y = (self.winfo_screenheight() - h) // 2
        elif keep_center:
            cx = old_x + old_w / 2
            cy = old_y + old_h / 2
            x = int(cx - w / 2)
            y = int(cy - h / 2)
        else:
            x, y = self.winfo_x(), self.winfo_y()
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _drag_start(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _drag_move(self, event):
        x = self.winfo_x() + event.x - self._drag_x
        y = self.winfo_y() + event.y - self._drag_y
        self.geometry(f"+{x}+{y}")

    def hms(self):
        s = max(0, self.remaining)
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{sec:02d}"

    def update_display(self):
        self.label.configure(text=self.hms())

    def compute_remaining(self):
        """按绝对结束时刻计算剩余秒数，向上取整保证显示不早于实际归零。

        同时参考墙上时钟与单调时钟：单调时钟防系统时间被改动，
        墙上时钟覆盖休眠（部分系统单调时钟在休眠期间不推进）。
        """
        left_wall = self._wall_end - time.time()
        left_mono = self._mono_end - time.monotonic()
        return max(0, int(math.ceil(min(left_wall, left_mono))))

    def _beep(self):
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass

    def tick(self):
        if getattr(self, "_done", False):
            return
        self.remaining = self.compute_remaining()
        if self.remaining <= 0:
            self.remaining = 0
            self.update_display()
            self._beep()
            self._finish()
            return
        self.update_display()
        self.after_id = self.after(1000, self.tick)

    def _cancel_timers(self):
        for attr in ("after_id", "_watch_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.after_cancel(tid)
                except (tk.TclError, ValueError):
                    pass
                setattr(self, attr, None)

    def pause(self):
        if self._done:
            return
        self.remaining = self.compute_remaining()
        self._done = True
        self._cancel_timers()
        self.destroy()
        self.on_pause(self.remaining)

    def _finish(self):
        if self._done:
            return
        self._done = True
        self._cancel_timers()
        self.destroy()
        if self.on_complete is not None:
            self.on_complete()

    def set_font(self, family, size):
        family = str(family)
        size = int(size)
        if family == self.font_family and size == self.font_size:
            return
        self.font_family = family
        self.font_size = size
        self.label.configure(font=(family, size, "bold"))
        self._place(keep_center=True)

    def set_color(self, color):
        self.color = color
        self.label.configure(fg=color)

    def _apply_layered(self):
        try:
            hwnd = self.winfo_id()
            user32 = ctypes.windll.user32
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.SetWindowLongPtrW.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t
            ]
            user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            exstyle = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            if not exstyle & WS_EX_LAYERED:
                user32.SetWindowLongPtrW(
                    hwnd, GWL_EXSTYLE, exstyle | WS_EX_LAYERED
                )
            user32.SetLayeredWindowAttributes.argtypes = [
                ctypes.c_void_p, wintypes.COLORREF,
                ctypes.c_ubyte, wintypes.DWORD,
            ]
            user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
            alpha_byte = max(0, min(255, int(round(self._alpha * 255))))
            user32.SetLayeredWindowAttributes(
                hwnd, COLORKEY_REF, alpha_byte, LWA_COLORKEY | LWA_ALPHA
            )
        except Exception:
            pass

    def set_alpha(self, value):
        self._alpha = float(value)
        self._apply_layered()

    def _apply_topmost(self, force=False):
        """用 Win32 直接设置置顶，避免 Tk 属性在样式变化后被系统清掉。"""
        try:
            hwnd = _top_level_hwnd(self)
            if not hwnd:
                return
            user32 = ctypes.windll.user32
            user32.SetWindowPos.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
            ]
            user32.SetWindowPos.restype = ctypes.c_bool
            insert = HWND_TOPMOST if self._want_topmost else HWND_NOTOPMOST
            if not force and self._topmost_lost(hwnd) is False:
                return
            user32.SetWindowPos(
                hwnd, insert, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    def _topmost_lost(self, hwnd=None):
        """返回 True 表示当前置顶状态与期望不符（丢了）。"""
        try:
            user32 = ctypes.windll.user32
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            if hwnd is None:
                hwnd = _top_level_hwnd(self)
            if not hwnd:
                return False
            topmost = bool(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
            return topmost != bool(self._want_topmost)
        except Exception:
            return False

    def _watch_topmost(self):
        """每 2 秒把窗口重新提到最前。

        光看 WS_EX_TOPMOST 标志不够：窗口标志还在、却被别的置顶窗口挤到
        Z 序后面时同样会“看不见”。这里无条件用 HWND_TOPMOST 重新插入，
        等价于手动把置顶关掉再打开，保证它始终浮在最前面。
        """
        if self._done:
            return
        if self._want_topmost:
            self._apply_topmost(force=True)
        self._watch_id = self.after(2000, self._watch_topmost)

    def set_topmost(self, value):
        self._want_topmost = bool(value)
        self._apply_topmost(force=True)

    def set_clickthrough(self, value):
        try:
            user32 = ctypes.windll.user32
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetAncestor.restype = ctypes.c_void_p
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.SetWindowLongPtrW.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t
            ]
            user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            GA_ROOT = 2
            hwnd = user32.GetAncestor(self.winfo_id(), GA_ROOT)
            exstyle = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            exstyle |= WS_EX_LAYERED
            if value:
                exstyle |= WS_EX_TRANSPARENT
            else:
                exstyle &= ~WS_EX_TRANSPARENT
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, exstyle)
            SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SWP_FRAMECHANGED = 0x2, 0x1, 0x4, 0x20
            user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
            )
            self._apply_layered()
            self.update_idletasks()
            self._apply_topmost(force=True)
        except Exception:
            pass


class TaskRow(tk.Frame):
    ROW_BG = "#FBFAF7"
    INK = "#2E2B26"
    MUTED = "#7C766A"

    def __init__(self, master, app, name, remain_text, no_time=False):
        super().__init__(master, bg=self.ROW_BG, highlightthickness=0)
        self.app = app
        self.name = name
        self.remaining = parse_time(remain_text)
        self.total_seconds = self.remaining
        self.window = None
        self.no_time = no_time

        self.remain_var = tk.StringVar(value="不耗时" if no_time else remain_text)
        # 按钮先 pack 抢占右侧，避免窗口变窄时被挤出可视区。
        self.btn = ctk.CTkButton(
            self, text="完成" if no_time else "开始", width=56, height=32,
            font=ctk.CTkFont(size=13, weight="bold"),
            corner_radius=10, command=self.toggle,
        )
        self.btn.pack(side="right", padx=4, pady=6)
        # 过长任务名截断显示，完整名称仍保留在 self.name（倒计时窗口用）。
        shown_name = name if len(name) <= 8 else name[:7] + "…"
        tk.Label(self, text=shown_name, width=9, anchor="w", bg=self.ROW_BG,
                 fg=self.INK, font=("Microsoft YaHei UI", 13)).pack(
            side="left", padx=6, pady=8)
        self.remain_label = tk.Label(
            self, textvariable=self.remain_var, width=6, anchor="w",
            bg=self.ROW_BG, fg=self.MUTED,
            font=("Microsoft YaHei UI", 12))
        self.remain_label.pack(side="left", padx=4, pady=8)
        self._refresh_remain_color()

    def _refresh_remain_color(self):
        """剩余时间配色：紧急(<10min)红、较紧(<1h)陶土、其余暖灰。"""
        if self.no_time:
            color = self.MUTED
        elif self.remaining <= 600:
            color = "#C0503E"
        elif self.remaining <= 3600:
            color = "#C4704A"
        else:
            color = self.MUTED
        self.remain_label.configure(fg=color)

    def is_running(self):
        try:
            return self.window is not None and self.window.winfo_exists() and not self.window._done
        except (tk.TclError, AttributeError):
            return False

    def discard_window(self):
        """丢弃倒计时窗口：取消定时器并销毁，但不把剩余时间写回 CSV。"""
        window = self.window
        self.window = None
        if window is None:
            return
        self.app.on_timer_closed(window)
        try:
            if window.winfo_exists():
                cancel = getattr(window, "_cancel_timers", None)
                if cancel is not None:
                    cancel()
                window._done = True
                window.destroy()
        except (tk.TclError, AttributeError):
            pass
        self.app.on_dialog_closed()
        self.btn.configure(text="开始")

    def toggle(self):
        if self.no_time:
            self.app.on_task_completed(self)
            return
        if self.is_running():
            self.window.pause()
        else:
            self.btn.configure(text="暂停")
            self.total_seconds = self.remaining
            self.window = NumberWindow(
                self.app.root, self.name, self.remaining, self.on_pause,
                on_complete=self.on_complete,
                font_family=self.app.font_family,
                font_size=self.app.font_size,
                color=self.app.font_color,
                alpha=self.app.timer_alpha,
                topmost=self.app.timer_topmost,
                clickthrough=self.app.timer_clickthrough,
            )
            self.app.active_dialogs.append(self.window)
            self.app.start_timer(self.window)

    def on_pause(self, remaining):
        self.remaining = remaining
        self.total_seconds = remaining
        text = format_time(remaining)
        # 先写回 CSV，确保进度不因 widget 已销毁而丢失。
        self.app.update_csv(self.name, text)
        try:
            self.remain_var.set(text)
            self._refresh_remain_color()
            self.btn.configure(text="开始")
        except tk.TclError:
            pass
        window = self.window
        self.window = None
        self.app.on_timer_closed(window)
        self.app.on_dialog_closed()

    def on_complete(self):
        window = self.window
        self.window = None
        self.app.on_timer_closed(window)
        self.app.on_task_completed(self)


def make_tray_image():
    """使用软件图标作为托盘图标，与 exe 图标保持一致。"""
    try:
        return Image.open(BASE_DIR / "app.png").convert("RGBA").resize(
            (64, 64), Image.LANCZOS
        )
    except (OSError, ValueError):
        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((4, 4, 60, 60), fill="#2b6cb0", outline="#63b3ed", width=3)
        draw.line((32, 32, 32, 16), fill="white", width=4)
        draw.line((32, 32, 44, 38), fill="white", width=4)
        return image


class TrayController:
    """系统托盘：隐藏窗口到托盘，双击/菜单恢复，菜单退出。"""

    def __init__(self, app):
        self.app = app
        menu = pystray.Menu(
            pystray.MenuItem("显示主窗口", self._show, default=True),
            pystray.MenuItem("退出", self._quit),
        )
        self.icon = pystray.Icon("时间管理", make_tray_image(), "时间管理", menu)

    def run(self):
        self.icon.run_detached()

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass

    def _show(self, icon=None, item=None):
        self.app.root.after(0, self.app.restore_from_tray)

    def _quit(self, icon=None, item=None):
        self.stop()
        self.app.root.after(0, self.app.quit_app)


class App:
    def __init__(self, root):
        self.root = root
        root.title("时间管理")
        root.geometry("940x700")
        self.rows_widgets = []
        self.active_dialogs = []
        self.active_timer = None
        self._child_windows = {}
        cfg = load_config()
        self.timer_alpha = cfg["alpha"]
        self.timer_topmost = cfg["topmost"]
        self.timer_clickthrough = cfg["clickthrough"]
        self.font_family = cfg["font_family"]
        self.font_size = cfg["font_size"]
        self.font_color = cfg["color"]
        self.day_boundary = cfg["day_boundary"]
        self._saved_config = self._current_config()
        self.tray = None
        root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        header = ctk.CTkFrame(root, height=64, corner_radius=12, fg_color="#FFFFFF")
        header.pack(side="top", fill="x", padx=10, pady=(10, 0))
        header.pack_propagate(False)
        week = "一二三四五六日"[date.fromisoformat(logical_today()).weekday()]
        ctk.CTkLabel(
            header, text="时间管理",
            font=ctk.CTkFont(size=20, weight="bold"), text_color="#2E2B26",
        ).pack(side="left", padx=18)
        self.header_date_label = ctk.CTkLabel(
            header, text=f"{logical_today()}  星期{week}  ·  把时间花在重要的事上",
            font=ctk.CTkFont(size=13), text_color="#7C766A",
        )
        self.header_date_label.pack(side="left", padx=6)
        self._refresh_header_date()

        left = ctk.CTkScrollableFrame(
            root, width=264, corner_radius=12,
            fg_color="#FFFFFF", scrollbar_button_color="#D9D3C6",
            scrollbar_button_hover_color="#C4704A",
        )
        left.pack(side="left", fill="y", padx=10, pady=10)
        ctk.CTkLabel(left, text="窗口菜单", font=ctk.CTkFont(size=15, weight="bold"),
                     text_color="#C4704A").pack(anchor="w", pady=(10, 6), padx=16)
        for label, path in WINDOWS:
            ctk.CTkButton(left, text=label, height=36,
                          font=ctk.CTkFont(size=14), corner_radius=10,
                          fg_color="#F1EEE6", hover_color="#E6E1D6",
                          text_color="#2E2B26",
                          command=lambda p=path: self.open_window(p)).pack(
                fill="x", padx=12, pady=2
            )

        ctk.CTkLabel(left, text="数据存放位置", font=ctk.CTkFont(size=15, weight="bold"),
                     text_color="#C4704A").pack(anchor="w", pady=(14, 6), padx=16)
        data_row = ctk.CTkFrame(left, fg_color="transparent")
        data_row.pack(fill="x", padx=12, pady=2)
        self.data_dir_entry = ctk.CTkEntry(
            data_row, font=ctk.CTkFont(size=11), placeholder_text="数据目录路径"
        )
        self.data_dir_entry.insert(0, str(paths.data_dir()))
        self.data_dir_entry.bind("<KeyRelease>", lambda e: self._refresh_data_dir_hint())
        self.data_dir_entry.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(
            data_row, text="浏览", width=48, height=28,
            font=ctk.CTkFont(size=12), corner_radius=8,
            fg_color="#F1EEE6", hover_color="#E6E1D6", text_color="#2E2B26",
            command=self._browse_data_dir,
        ).pack(side="left", padx=(4, 0))
        ctk.CTkButton(
            data_row, text="应用", width=48, height=28,
            font=ctk.CTkFont(size=12), corner_radius=8,
            command=self._apply_data_dir,
        ).pack(side="left", padx=(4, 0))
        self.data_dir_hint = ctk.CTkLabel(
            left, text="当前：\n改完后需重启程序生效；旧数据会自动复制到新位置",
            font=ctk.CTkFont(size=11), text_color="#7C766A",
            wraplength=232, justify="left",
        )
        self._refresh_data_dir_hint()
        self.data_dir_hint.pack(anchor="w", padx=14, pady=(2, 0))

        self.autostart_switch = ctk.CTkSwitch(
            left, text="开机自动启动", font=ctk.CTkFont(size=14),
            command=self._on_autostart,
        )
        if is_autostart_enabled():
            self.autostart_switch.select()
        self.autostart_switch.pack(fill="x", padx=14, pady=(12, 0))

        ctk.CTkLabel(left, text="日期设置", font=ctk.CTkFont(size=15, weight="bold"),
                     text_color="#C4704A").pack(anchor="w", pady=(14, 6), padx=16)
        boundary_row = ctk.CTkFrame(left, fg_color="transparent")
        boundary_row.pack(fill="x", padx=12, pady=2)
        self.boundary_entry = ctk.CTkEntry(
            boundary_row, width=84, font=ctk.CTkFont(size=14), placeholder_text="HH:MM"
        )
        self.boundary_entry.insert(0, self.day_boundary)
        self.boundary_entry.pack(side="left")
        self.boundary_entry.bind("<Return>", lambda e: self._apply_day_boundary())
        ctk.CTkButton(
            boundary_row, text="应用", width=56, height=32,
            font=ctk.CTkFont(size=13), corner_radius=8,
            command=self._apply_day_boundary,
        ).pack(side="left", padx=6)
        ctk.CTkLabel(
            left, text="每天结束时间：填 04:00 表示次日凌晨 4 点前仍算今天",
            font=ctk.CTkFont(size=11), text_color="#7C766A",
            wraplength=232, justify="left",
        ).pack(anchor="w", padx=14, pady=(2, 0))
        self.boundary_hint = ctk.CTkLabel(
            left, text="", font=ctk.CTkFont(size=11), text_color="#C0503E",
            wraplength=232, justify="left",
        )
        self.boundary_hint.pack(anchor="w", padx=14, pady=(0, 0))

        ctk.CTkLabel(left, text="数字窗口设置", font=ctk.CTkFont(size=15, weight="bold"),
                     text_color="#C4704A").pack(anchor="w", pady=(14, 6), padx=16)
        self.top_switch = ctk.CTkSwitch(left, text="置顶", font=ctk.CTkFont(size=14),
                                        command=self._on_control)
        if self.timer_topmost:
            self.top_switch.select()
        else:
            self.top_switch.deselect()
        self.top_switch.pack(fill="x", padx=14, pady=3)
        self.click_switch = ctk.CTkSwitch(left, text="点击穿透", font=ctk.CTkFont(size=14),
                                          command=self._on_control)
        if self.timer_clickthrough:
            self.click_switch.select()
        else:
            self.click_switch.deselect()
        self.click_switch.pack(fill="x", padx=14, pady=3)

        ctk.CTkLabel(left, text="透明度（右=更透明）", font=ctk.CTkFont(size=13)).pack(
            anchor="w", padx=14, pady=(8, 0)
        )
        self.alpha_slider = ctk.CTkSlider(left, from_=0, to=100, command=self._on_control)
        self.alpha_slider.set(round((1.0 - self.timer_alpha) / (1.0 - MIN_ALPHA) * 100))
        self.alpha_slider.pack(fill="x", padx=14, pady=4)
        self.alpha_value_label = ctk.CTkLabel(
            left, text=f"不透明度: {round(self.timer_alpha * 100)}%",
            font=ctk.CTkFont(size=12), text_color="#7C766A",
        )
        self.alpha_value_label.pack(anchor="w", padx=14, pady=(0, 2))

        ctk.CTkLabel(left, text="字体", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(8, 0))
        families = set(tkfont.families())
        self.font_options = [(label, fam) for label, fam in ART_FONTS if fam in families]
        self.font_labels = [label for label, _ in self.font_options]
        label_for = {fam: label for label, fam in self.font_options}
        if self.font_family not in label_for:
            # 配置里的字体在系统上不存在：回退到第一个可用字体，避免 KeyError 崩溃。
            self.font_family = self.font_options[0][1] if self.font_options else "Consolas"
            self._persist()
        self.font_combo = ctk.CTkComboBox(
            left, values=self.font_labels, command=self._on_font, width=212
        )
        self.font_combo.set(label_for.get(self.font_family, ""))
        self.font_combo.pack(fill="x", padx=14, pady=4)

        ctk.CTkLabel(left, text="字号", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(8, 0))
        self.size_slider = ctk.CTkSlider(left, from_=24, to=180, command=self._on_control)
        self.size_slider.set(self.font_size)
        self.size_slider.pack(fill="x", padx=14, pady=4)
        self.size_value_label = ctk.CTkLabel(
            left, text=f"字号: {self.font_size}",
            font=ctk.CTkFont(size=12), text_color="#7C766A",
        )
        self.size_value_label.pack(anchor="w", padx=14, pady=(0, 2))

        ctk.CTkLabel(left, text="颜色", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(8, 0))
        self.color_preview = ctk.CTkLabel(
            left, text="00:00:00", text_color=self.font_color,
            font=ctk.CTkFont(family=self.font_family, size=22, weight="bold"),
        )
        self.color_preview.pack(fill="x", padx=14, pady=(0, 3))
        ctk.CTkButton(left, text="选择颜色", height=34, font=ctk.CTkFont(size=14),
                      corner_radius=8, command=self._choose_color).pack(
            fill="x", padx=14, pady=(0, 3)
        )

        middle = ctk.CTkFrame(root, corner_radius=12)
        middle.pack(side="left", fill="both", expand=True, padx=(6, 3), pady=10)
        head = ctk.CTkFrame(middle, fg_color="transparent")
        head.pack(fill="x", pady=(12, 10), padx=12)
        ctk.CTkLabel(head, text="今日任务", font=ctk.CTkFont(size=20, weight="bold"),
                     text_color="#2E2B26").pack(side="left")
        ctk.CTkButton(head, text="刷新", width=72, height=32,
                      font=ctk.CTkFont(size=13), corner_radius=8,
                      fg_color="#F1EEE6", hover_color="#E6E1D6", text_color="#7C766A",
                      command=self.load_tasks).pack(side="right")

        self.list = ScrollArea(middle)
        self.list.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.empty_hint = None

        right = ctk.CTkFrame(root, width=380, corner_radius=12)
        right.pack(side="right", fill="both", padx=(3, 10), pady=10)
        right.pack_propagate(False)
        tline_head = ctk.CTkFrame(right, fg_color="transparent")
        tline_head.pack(fill="x", pady=(12, 10), padx=12)
        ctk.CTkLabel(tline_head, text="时间轴", font=ctk.CTkFont(size=20, weight="bold"),
                     text_color="#2E2B26").pack(side="left")
        ctk.CTkButton(tline_head, text="刷新", width=64, height=32,
                      font=ctk.CTkFont(size=13), corner_radius=8,
                      fg_color="#F1EEE6", hover_color="#E6E1D6", text_color="#7C766A",
                      command=self.load_timeline).pack(side="right")
        self.timeline_list = ScrollArea(right)
        self.timeline_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        clear_today_if_new_day()
        refresh_next_due()
        self.load_tasks()
        self.load_timeline()
        self._schedule_daily_check()

    def _refresh_header_date(self):
        d = date.fromisoformat(logical_today())
        week = "一二三四五六日"[d.weekday()]
        try:
            self.header_date_label.configure(
                text=f"{d.isoformat()}  星期{week}  ·  把时间花在重要的事上"
            )
        except (tk.TclError, AttributeError):
            pass

    def _schedule_daily_check(self):
        """每分钟检查是否跨天，跨天则清空今日任务、重算到期天数并刷新界面。"""
        try:
            # 顶栏无条件刷新：逻辑日回退（改日界线或系统时钟调整）时也要更新显示。
            self._refresh_header_date()
            if clear_today_if_new_day():
                try:
                    refresh_next_due()
                except (OSError, ValueError):
                    pass
                for d in list(self.active_dialogs):
                    try:
                        if d.winfo_exists():
                            cancel = getattr(d, "_cancel_timers", None)
                            if cancel is not None:
                                cancel()
                            d._done = True
                            d.destroy()
                    except (tk.TclError, AttributeError):
                        pass
                self.active_dialogs = []
                self.active_timer = None
                for w in self.rows_widgets:
                    try:
                        w.window = None
                        w.btn.configure(text="开始")
                    except tk.TclError:
                        pass
                try:
                    self.load_tasks()
                    self.load_timeline()
                except (OSError, ValueError, tk.TclError):
                    pass
        finally:
            # 无论本次检查是否出错，都必须续期，否则跨天检查永久停止。
            self.root.after(60_000, self._schedule_daily_check)

    def _current_config(self):
        return {
            "font_family": self.font_family,
            "font_size": self.font_size,
            "color": self.font_color,
            "alpha": self.timer_alpha,
            "topmost": self.timer_topmost,
            "clickthrough": self.timer_clickthrough,
            "day_boundary": self.day_boundary,
        }

    def _persist(self):
        cfg = self._current_config()
        if cfg != self._saved_config:
            if save_config(cfg):
                self._saved_config = cfg
            else:
                # 写盘失败：不清空 _saved_config，退出时会再试一次。
                # 界面保持用户所改，避免回滚内存却没回滚控件造成更大不一致。
                pass

    def _apply_day_boundary(self):
        raw = self.boundary_entry.get().strip()
        if not is_valid_day_boundary(raw):
            # 非法输入：保留原值，内联提示，不弹模态框（避免与跨天检查重入）。
            self.boundary_entry.delete(0, "end")
            self.boundary_entry.insert(0, self.day_boundary)
            self.boundary_hint.configure(text="格式应为 HH:MM（如 04:00），未应用")
            return
        if raw == self.day_boundary:
            self.boundary_hint.configure(text="")
            return
        old = self.day_boundary
        self.day_boundary = raw
        cfg = self._current_config()
        if not save_config(cfg):
            # 写盘失败：回滚内存值，保持内存与磁盘一致。
            self.day_boundary = old
            self.boundary_entry.delete(0, "end")
            self.boundary_entry.insert(0, old)
            self.boundary_hint.configure(text="保存失败，设置未生效（请检查文件权限）")
            return
        self._saved_config = cfg
        self.boundary_hint.configure(text="已应用")
        # 日界线变化可能使逻辑日期前进或回退，重新判断一次跨天。
        try:
            clear_today_if_new_day()
            refresh_next_due()
        except (OSError, ValueError):
            pass
        self._refresh_header_date()
        self.load_tasks()
        self.load_timeline()

    def _refresh_data_dir_hint(self):
        current = paths.data_dir()
        self.data_dir_hint.configure(
            text=f"当前：{current}\n改完后需重启程序生效；旧数据会自动复制到新位置"
        )

    def _browse_data_dir(self):
        from tkinter import filedialog
        current = self.data_dir_entry.get().strip() or str(paths.data_dir())
        chosen = filedialog.askdirectory(
            title="选择数据存放目录", initialdir=current, parent=self.root
        )
        if chosen:
            self.data_dir_entry.delete(0, "end")
            self.data_dir_entry.insert(0, chosen)
            self._refresh_data_dir_hint()

    def _apply_data_dir(self):
        raw = self.data_dir_entry.get().strip().strip('"')
        if not raw:
            self.data_dir_hint.configure(text="路径不能为空")
            return
        try:
            new_dir = Path(raw).expanduser()
        except (OSError, ValueError):
            self.data_dir_hint.configure(text="路径格式不对，未应用")
            return
        old_dir = paths.data_dir()
        if new_dir.resolve() == old_dir.resolve():
            self.data_dir_hint.configure(text="已经是当前目录")
            return
        try:
            new_dir.mkdir(parents=True, exist_ok=True)
            copied = paths.migrate_data(old_dir, new_dir)
        except OSError as exc:
            self.data_dir_hint.configure(text=f"迁移失败：{exc}")
            return
        if not paths.set_custom_data_dir(new_dir):
            self.data_dir_hint.configure(text="保存失败（注册表被拦截）")
            return
        self.data_dir_hint.configure(
            text=f"当前：{new_dir}\n已复制 {copied} 个数据文件，重启程序后生效"
        )

    def _on_autostart(self):
        enabled = bool(self.autostart_switch.get())
        if set_autostart(enabled):
            return
        # 没设置成功：把开关拉回到注册表的真实状态，避免显示与实际不符
        messagebox.showwarning(
            "开机自动启动",
            "设置未生效，可能被安全软件拦截了注册表修改。\n"
            "开关已恢复为当前实际状态，请检查安全软件的提示后重试。",
        )
        if is_autostart_enabled():
            self.autostart_switch.select()
        else:
            self.autostart_switch.deselect()

    def _on_font(self, value=None):
        label = self.font_combo.get()
        for display, family in self.font_options:
            if display == label:
                self.font_family = family
                break
        self.color_preview.configure(
            font=ctk.CTkFont(family=self.font_family, size=22, weight="bold")
        )
        self._on_control()

    def _choose_color(self):
        chosen = colorchooser.askcolor(title="选择数字颜色", initialcolor=self.font_color)
        if chosen and chosen[1]:
            self.font_color = chosen[1]
            self.color_preview.configure(text_color=self.font_color)
            self._on_control()

    def _on_control(self, value=None):
        if hasattr(self, "boundary_hint"):
            self.boundary_hint.configure(text="")
        self.timer_topmost = bool(self.top_switch.get())
        self.timer_clickthrough = bool(self.click_switch.get())
        self.timer_alpha = round(
            1.0 - (1.0 - MIN_ALPHA) * float(self.alpha_slider.get()) / 100.0, 2
        )
        self.alpha_value_label.configure(
            text=f"不透明度: {round(self.timer_alpha * 100)}%"
        )
        self.font_size = int(self.size_slider.get())
        self.size_value_label.configure(text=f"字号: {self.font_size}")
        for d in list(self.active_dialogs):
            try:
                d.set_topmost(self.timer_topmost)
                d.set_clickthrough(self.timer_clickthrough)
                d.set_alpha(self.timer_alpha)
                d.set_font(self.font_family, self.font_size)
                d.set_color(self.font_color)
            except (tk.TclError, AttributeError):
                pass
        self._persist()

    def start_timer(self, window):
        old = self.active_timer
        if old is not None and old is not window:
            try:
                if old.winfo_exists():
                    old.pause()
            except (tk.TclError, AttributeError):
                pass
        self.active_timer = window

    def on_timer_closed(self, window):
        if self.active_timer is window:
            self.active_timer = None

    def on_dialog_closed(self):
        self.active_dialogs = [d for d in self.active_dialogs if d.winfo_exists()]

    def open_window(self, path):
        path = Path(path)
        key = str(path)
        # 单例：同一子窗口已打开则激活，避免多实例持有过期快照互相覆盖。
        existing = self._child_windows.get(key)
        if existing is not None:
            window, child_app = existing
            try:
                if window.winfo_exists():
                    # 激活前刷新子窗口快照，避免用打开时的旧数据覆盖外部修改。
                    if child_app is not None and hasattr(child_app, "reload"):
                        try:
                            child_app.reload()
                        except (OSError, ValueError, tk.TclError):
                            pass
                    window.deiconify()
                    window.lift()
                    window.focus_set()
                    return
            except tk.TclError:
                pass

        def refresh_all():
            self.load_tasks()
            self.load_timeline()

        uid = f"win_{path.stem}_{id(self)}"
        spec = importlib.util.spec_from_file_location(uid, str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        top = tk.Toplevel(self.root)
        top.withdraw()
        top.transient(self.root)
        self._child_windows[key] = (top, None)

        def on_destroy(event, k=key):
            if event.widget is top:
                self._child_windows.pop(k, None)

        top.bind("<Destroy>", on_destroy, add="+")
        top.protocol(
            "WM_DELETE_WINDOW",
            lambda k=key, w=top: self._close_child(k, w, refresh_all),
        )
        try:
            child_app = module.App(top, on_confirm=refresh_all)
            self._child_windows[key] = (top, child_app)
        except Exception as exc:
            self._child_windows.pop(key, None)
            try:
                top.destroy()
            except tk.TclError:
                pass
            messagebox.showerror(
                "打开窗口失败", f"无法打开该窗口：{exc}", parent=self.root
            )
            return
        top.update_idletasks()
        top.deiconify()
        # 居中必须在窗口映射（deiconify）之后，否则 FindWindowW 取不到句柄。
        if hasattr(module, "center_window"):
            module.center_window(top)

    def _close_child(self, path, window, refresh=None):
        self._child_windows.pop(path, None)
        try:
            window.destroy()
        except tk.TclError:
            pass
        if refresh is not None:
            try:
                refresh()
            except (OSError, ValueError, tk.TclError):
                pass

    def load_tasks(self):
        # 保留正在倒计时的任务行（连同窗口引用和「暂停」按钮状态），
        # 避免刷新列表时把进行中的倒计时误变成「开始」。
        # 按任务名收集旧行（同名任务可能有多个，不能只留最后一个），
        # 刷新时逐个取用，避免同名行互相覆盖产生孤儿 widget。
        old_by_name = {}
        for w in self.rows_widgets:
            try:
                if w.winfo_exists():
                    old_by_name.setdefault(w.name, []).append(w)
            except tk.TclError:
                pass

        lib = read_lib()
        no_time_names = {
            r[I_NAME].strip() for r in lib[1:]
            if r[I_NAME].strip() and parse_time(r[I_TIME]) <= 0
        }
        wanted = []
        for row in read_rows()[1:]:
            if len(row) < 2 or not any(c.strip() for c in row):
                continue
            wanted.append((row[0].strip(), row[1].strip()))

        new_widgets = []
        for name, remain_text in wanted:
            queue = old_by_name.get(name, [])
            old = queue.pop(0) if queue else None
            no_time = name in no_time_names
            if old is not None and old.is_running() and old.no_time == no_time:
                # 正在倒计时的行保留窗口状态；但若 CSV 里的剩余时间已变
                # （例如用户在别处改了任务耗时），以 CSV 为准重新开始，
                # 避免暂停时把旧值写回覆盖用户的修改。
                if parse_time(remain_text) != old.total_seconds:
                    old.discard_window()
                    old.destroy()
                    old = None
                else:
                    new_widgets.append(old)
                    continue
            if old is not None:
                old.discard_window()
                old.destroy()
            w = TaskRow(self.list.body, self, name, remain_text,
                        no_time=name in no_time_names)
            w.pack(fill="x", padx=4, pady=2)
            new_widgets.append(w)

        # 清理所有未被复用的旧行（包括同名中被覆盖的那些）
        for queue in old_by_name.values():
            for w in queue:
                try:
                    if w.winfo_exists():
                        w.discard_window()
                        w.destroy()
                except tk.TclError:
                    pass

        self.rows_widgets = new_widgets
        # 按目标顺序重新排列
        for w in self.rows_widgets:
            w.pack_forget()
        for w in self.rows_widgets:
            w.pack(fill="x", padx=4, pady=2)

        if self.empty_hint is not None:
            self.empty_hint.destroy()
            self.empty_hint = None
        if not self.rows_widgets:
            self.empty_hint = ctk.CTkLabel(
                self.list.body, text="（暂无今日任务，请先在「选择今日任务」中添加）",
                font=ctk.CTkFont(size=15), text_color="#7C766A",
            )
            self.empty_hint.pack(padx=12, pady=12)

    def load_timeline(self):
        """运行时生成时间轴：从今天起一年内，只显示加入时间轴的任务。"""
        for w in self.timeline_list.body.winfo_children():
            w.destroy()
        head = tk.Frame(self.timeline_list.body, bg="#F1EEE6")
        head.pack(fill="x", padx=2, pady=2)
        for text, width in (("任务名称", 14), ("执行时间", 12), ("距离今天", 10)):
            tk.Label(head, text=text, width=width, anchor="w", bg="#F1EEE6",
                     fg="#7C766A",
                     font=("Microsoft YaHei UI", 13, "bold")).pack(
                side="left", padx=10, pady=6)

        items = generate_timeline(read_lib())
        if not items:
            ctk.CTkLabel(
                self.timeline_list.body, text="（暂无加入时间轴的任务）",
                font=ctk.CTkFont(size=14), text_color="#7C766A",
            ).pack(padx=10, pady=10)
            return
        for idx, (name, d) in enumerate(items):
            row_bg = "#FFFFFF" if idx % 2 == 0 else "#FBFAF7"
            line = tk.Frame(self.timeline_list.body, bg=row_bg)
            line.pack(fill="x", padx=2, pady=1)
            tk.Label(line, text=name, width=14, anchor="w", bg=row_bg,
                     fg="#2E2B26",
                     font=("Microsoft YaHei UI", 13)).pack(side="left", padx=10, pady=5)
            tk.Label(line, text=d.isoformat(), width=12, anchor="w", bg=row_bg,
                     fg="#2E2B26",
                     font=("Microsoft YaHei UI", 13)).pack(side="left", padx=6, pady=5)
            days = (d - date.fromisoformat(logical_today())).days
            countdown = "今天" if days == 0 else f"{days}天后"
            tk.Label(line, text=countdown, width=10, anchor="w", bg=row_bg,
                     foreground=("#C0503E" if days <= 0 else
                                 "#C4704A" if days <= 3 else "#7C766A"),
                     font=("Microsoft YaHei UI", 13)).pack(side="left", padx=6, pady=5)

    def update_csv(self, name, text):
        rows = read_rows()
        for row in rows[1:]:
            if len(row) >= 2 and row[0].strip() == name:
                row[1] = text
                break
        write_rows(rows)

    def on_task_completed(self, row_widget):
        complete_task(row_widget.name)
        self.on_dialog_closed()
        self.load_tasks()
        self.load_timeline()

    def hide_to_tray(self):
        """点关闭按钮时隐藏到托盘，不退出程序。"""
        if self.tray is None:
            self.quit_app()
            return
        self.root.withdraw()

    def restore_from_tray(self):
        """从托盘恢复窗口并居中。"""
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        center_window(self.root)

    def quit_app(self):
        """真正退出：暂停并写回倒计时、停掉托盘、写回配置、关闭窗口。"""
        timer = self.active_timer
        if timer is not None:
            try:
                if timer.winfo_exists() and not timer._done:
                    timer.pause()
            except (tk.TclError, AttributeError, OSError):
                pass
        self.active_timer = None
        self.active_dialogs = []
        if self.tray is not None:
            self.tray.stop()
        save_config(self._current_config())
        self.root.destroy()


def main():
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme(str(BASE_DIR / "warm_light.json"))
    from ui_theme import apply_ttk_theme

    root = ctk.CTk()
    apply_ttk_theme(root)
    try:
        root.iconbitmap(str(BASE_DIR / "app.ico"))
    except Exception:
        pass
    root.withdraw()
    app = App(root)
    root.update()
    center_window(root)
    root.after(0, root.deiconify)
    tray = TrayController(app)
    app.tray = tray
    tray.run()
    try:
        root.mainloop()
    finally:
        tray.stop()


if __name__ == "__main__":
    main()
