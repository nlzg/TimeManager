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
import re
import subprocess
import sys
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from datetime import date, timedelta
from pathlib import Path
from tkinter import colorchooser, messagebox, ttk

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


def app_dir():
    """数据目录：源码时为脚本目录，打包后为 PyInstaller 解压目录。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


BASE_DIR = app_dir()
TODAY_CSV = BASE_DIR / "DailyTasks" / "TodayTasks.csv"
LIB_CSV = BASE_DIR / "TaskLibrary" / "TaskList.csv"
FILL_SCRIPT = BASE_DIR / "TaskLibrary" / "fill_next_due.py"
CONFIG_PATH = BASE_DIR / "timer_config.json"
LAST_CLEAR_PATH = BASE_DIR / "last_clear.txt"
DONE_MINUTES_PATH = BASE_DIR / "done_minutes.txt"

DEFAULT_CONFIG = {
    "font_family": "华文琥珀",
    "font_size": 96,
    "color": "#ffffff",
    "alpha": 1.0,
    "topmost": True,
    "clickthrough": False,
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
    return cfg


def save_config(cfg):
    try:
        CONFIG_PATH.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        pass


WINDOWS = [
    ("编辑任务库", BASE_DIR / "TaskLibrary" / "EditTaskLibrary.py"),
    ("选择今日任务", BASE_DIR / "DailyTasks" / "SelectTodayTasks.py"),
    ("编辑固定任务", BASE_DIR / "DailyTasks" / "EditFixedTasks.py"),
]

TIME_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(小时|分钟|秒|h|m|s)", re.I)


def read_rows():
    if not TODAY_CSV.exists():
        return [["TaskName", "RemainingTime"]]
    raw = TODAY_CSV.read_bytes()
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    return rows if rows else [["TaskName", "RemainingTime"]]


def write_rows(rows):
    write_csv(TODAY_CSV, rows)


def load_done_minutes():
    """读取今日已完成任务的耗时（分钟），跨天自动归零。"""
    today = date.today().isoformat()
    try:
        data = json.loads(DONE_MINUTES_PATH.read_text(encoding="utf-8"))
        if data.get("date") == today:
            return float(data.get("minutes", 0))
    except (OSError, ValueError, TypeError):
        pass
    return 0.0


def add_done_minutes(minutes):
    """累加今日已完成耗时。"""
    total = load_done_minutes() + max(float(minutes), 0)
    try:
        DONE_MINUTES_PATH.write_text(
            json.dumps({"date": date.today().isoformat(), "minutes": total}),
            encoding="utf-8",
        )
    except OSError:
        pass


def clear_today_if_new_day():
    """跨天时清空今日任务：只在日期变化时才动手，每天最多一次。"""
    today = date.today().isoformat()
    try:
        last = LAST_CLEAR_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        last = ""
    if last == today:
        return False
    write_rows([["TaskName", "RemainingTime"]])
    try:
        LAST_CLEAR_PATH.write_text(today, encoding="utf-8")
    except OSError:
        pass
    return True


def read_csv(path):
    if not path.exists():
        return []
    raw = path.read_bytes()
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))


def write_csv(path, rows):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(buf.getvalue().encode("utf-8"))
    tmp.replace(path)


FREQ_RE = re.compile(r"^\s*(\d+)\s*([dwm])\s*$", re.I)


def parse_frequency(text):
    m = FREQ_RE.fullmatch(str(text))
    if not m:
        return None
    n = int(m.group(1))
    unit = m.group(2).lower()
    if unit == "d":
        return timedelta(days=n)
    if unit == "w":
        return timedelta(weeks=n)
    return timedelta(days=30 * n)


def recalc_next_due(rows):
    """按任务库规则内联重算 NextDueTime，不依赖外部脚本。"""
    today = date.today()
    out = [rows[0]] if rows else []
    for row in rows[1:]:
        if len(row) < 5 or not any(c.strip() for c in row):
            continue
        row = list(row)
        try:
            freq = parse_frequency(row[2])
            last = date.fromisoformat(row[3].strip())
            if freq is not None:
                row[4] = str(((last + freq) - today).days)
        except (ValueError, TypeError):
            pass
        out.append(row)
    return out


def refresh_next_due():
    """按今天重算任务库 NextDueTime，有变化才写回，避免每天都显示过期一天的旧值。"""
    lib = read_csv(LIB_CSV)
    if not lib:
        return
    updated = recalc_next_due(lib)
    if updated != lib:
        write_csv(LIB_CSV, updated)


def complete_task(name):
    """任务归零：从今日任务删除，累计已完成耗时，更新完成时间并重算剩余天数。"""
    today = date.today().isoformat()

    rows = read_csv(TODAY_CSV)
    kept = [rows[0]] if rows else [["TaskName", "RemainingTime"]]
    kept += [r for r in rows[1:] if not (len(r) >= 2 and r[0].strip() == name)]
    write_csv(TODAY_CSV, kept)

    lib = read_csv(LIB_CSV)
    for row in lib[1:]:
        if len(row) >= 4 and row[0].strip() == name:
            row[3] = today
            add_done_minutes(parse_time(row[1]) / 60.0)
            break
    if lib:
        write_csv(LIB_CSV, recalc_next_due(lib))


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
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.body = ttk.Frame(self.canvas)
        self.body.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")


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

    def _beep(self):
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass

    def tick(self):
        self.remaining -= 1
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
    def __init__(self, master, app, name, remain_text):
        super().__init__(master, bg="#ffffff")
        self.app = app
        self.name = name
        self.remaining = parse_time(remain_text)
        self.window = None

        self.remain_var = tk.StringVar(value=remain_text)
        tk.Label(self, text=name, width=12, anchor="w", bg="#ffffff",
                 font=("Microsoft YaHei", 14)).pack(side="left", padx=6, pady=6)
        tk.Label(self, textvariable=self.remain_var, width=11, anchor="w", bg="#ffffff",
                 font=("Microsoft YaHei", 14)).pack(side="left", padx=6, pady=6)
        self.btn = ctk.CTkButton(self, text="开始", width=70, height=34,
                                 font=ctk.CTkFont(size=14, weight="bold"),
                                 corner_radius=10, command=self.toggle)
        self.btn.pack(side="right", padx=6, pady=6)

    def toggle(self):
        if self.window is not None and self.window.winfo_exists():
            self.window.pause()
        else:
            self.btn.configure(text="暂停")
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
        text = format_time(remaining)
        self.remain_var.set(text)
        self.btn.configure(text="开始")
        window = self.window
        self.window = None
        self.app.on_timer_closed(window)
        self.app.on_dialog_closed()
        self.app.update_csv(self.name, text)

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
        root.title("主窗口")
        root.geometry("760x860")
        self.rows_widgets = []
        self.active_dialogs = []
        self.active_timer = None
        cfg = load_config()
        self.timer_alpha = cfg["alpha"]
        self.timer_topmost = cfg["topmost"]
        self.timer_clickthrough = cfg["clickthrough"]
        self.font_family = cfg["font_family"]
        self.font_size = cfg["font_size"]
        self.font_color = cfg["color"]
        self._saved_config = self._current_config()
        self._persist_job = None
        self.tray = None
        root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        left = ctk.CTkFrame(root, width=240, corner_radius=12)
        left.pack(side="left", fill="y", padx=10, pady=10)
        left.pack_propagate(False)
        ctk.CTkLabel(left, text="窗口菜单", font=ctk.CTkFont(size=18, weight="bold")).pack(
            anchor="w", pady=(16, 14), padx=14
        )
        for label, path in WINDOWS:
            ctk.CTkButton(left, text=label, height=42,
                          font=ctk.CTkFont(size=15), corner_radius=10,
                          command=lambda p=path: self.open_window(p)).pack(
                fill="x", padx=12, pady=6
            )

        self.autostart_switch = ctk.CTkSwitch(
            left, text="开机自动启动", font=ctk.CTkFont(size=14),
            command=self._on_autostart,
        )
        if is_autostart_enabled():
            self.autostart_switch.select()
        self.autostart_switch.pack(fill="x", padx=14, pady=(18, 0))

        ctk.CTkLabel(left, text="数字窗口设置", font=ctk.CTkFont(size=18, weight="bold")).pack(
            anchor="w", pady=(24, 10), padx=14
        )
        self.top_switch = ctk.CTkSwitch(left, text="置顶", font=ctk.CTkFont(size=14),
                                        command=self._on_control)
        if self.timer_topmost:
            self.top_switch.select()
        else:
            self.top_switch.deselect()
        self.top_switch.pack(fill="x", padx=14, pady=6)
        self.click_switch = ctk.CTkSwitch(left, text="点击穿透", font=ctk.CTkFont(size=14),
                                          command=self._on_control)
        if self.timer_clickthrough:
            self.click_switch.select()
        else:
            self.click_switch.deselect()
        self.click_switch.pack(fill="x", padx=14, pady=6)

        ctk.CTkLabel(left, text="透明度（右=更透明）", font=ctk.CTkFont(size=13)).pack(
            anchor="w", padx=14, pady=(12, 0)
        )
        self.alpha_slider = ctk.CTkSlider(left, from_=0, to=100, command=self._on_control)
        self.alpha_slider.set(round((1.0 - self.timer_alpha) / (1.0 - MIN_ALPHA) * 100))
        self.alpha_slider.pack(fill="x", padx=14, pady=6)
        self.alpha_value_label = ctk.CTkLabel(
            left, text=f"不透明度: {round(self.timer_alpha * 100)}%",
            font=ctk.CTkFont(size=12), text_color="#9aa6cf",
        )
        self.alpha_value_label.pack(anchor="w", padx=14, pady=(0, 4))

        ctk.CTkLabel(left, text="字体", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(12, 0))
        families = set(tkfont.families())
        self.font_options = [(label, fam) for label, fam in ART_FONTS if fam in families]
        self.font_labels = [label for label, _ in self.font_options]
        label_for = {fam: label for label, fam in self.font_options}
        if self.font_family not in label_for:
            self.font_family = DEFAULT_CONFIG["font_family"]
            self._persist()
        self.font_combo = ctk.CTkComboBox(
            left, values=self.font_labels, command=self._on_font, width=212
        )
        self.font_combo.set(label_for[self.font_family])
        self.font_combo.pack(fill="x", padx=14, pady=6)

        ctk.CTkLabel(left, text="字号", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(12, 0))
        self.size_slider = ctk.CTkSlider(left, from_=24, to=180, command=self._on_control)
        self.size_slider.set(self.font_size)
        self.size_slider.pack(fill="x", padx=14, pady=6)
        self.size_value_label = ctk.CTkLabel(
            left, text=f"字号: {self.font_size}",
            font=ctk.CTkFont(size=12), text_color="#9aa6cf",
        )
        self.size_value_label.pack(anchor="w", padx=14, pady=(0, 4))

        ctk.CTkLabel(left, text="颜色", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(12, 0))
        self.color_preview = ctk.CTkLabel(
            left, text="00:00:00", text_color=self.font_color,
            font=ctk.CTkFont(family=self.font_family, size=22, weight="bold"),
        )
        self.color_preview.pack(fill="x", padx=14, pady=(0, 6))
        ctk.CTkButton(left, text="选择颜色", height=34, font=ctk.CTkFont(size=14),
                      corner_radius=8, command=self._choose_color).pack(
            fill="x", padx=14, pady=(0, 6)
        )

        right = ctk.CTkFrame(root, corner_radius=12)
        right.pack(side="right", fill="both", expand=True, padx=(6, 10), pady=10)
        head = ctk.CTkFrame(right, fg_color="transparent")
        head.pack(fill="x", pady=(12, 10), padx=12)
        ctk.CTkLabel(head, text="今日任务", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="刷新", width=80, height=36,
                      font=ctk.CTkFont(size=15), corner_radius=10,
                      command=self.load_tasks).pack(side="right")

        self.list = ScrollArea(right)
        self.list.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.empty_hint = None

        clear_today_if_new_day()
        refresh_next_due()
        self.load_tasks()
        self._schedule_daily_check()

    def _schedule_daily_check(self):
        """每分钟检查是否跨天，跨天则清空今日任务、重算到期天数并刷新界面。"""
        if clear_today_if_new_day():
            refresh_next_due()
            for d in list(self.active_dialogs):
                try:
                    if d.winfo_exists():
                        d.destroy()
                except (tk.TclError, AttributeError):
                    pass
            self.active_dialogs = []
            self.active_timer = None
            for w in self.rows_widgets:
                w.window = None
                w.btn.configure(text="开始")
            self.load_tasks()
        self.root.after(60_000, self._schedule_daily_check)

    def _current_config(self):
        return {
            "font_family": self.font_family,
            "font_size": self.font_size,
            "color": self.font_color,
            "alpha": self.timer_alpha,
            "topmost": self.timer_topmost,
            "clickthrough": self.timer_clickthrough,
        }

    def _persist(self):
        cfg = self._current_config()
        if cfg != self._saved_config:
            save_config(cfg)
            self._saved_config = cfg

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
        uid = f"win_{path.stem}_{id(self)}"
        spec = importlib.util.spec_from_file_location(uid, str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        top = tk.Toplevel(self.root)
        top.withdraw()
        top.transient(self.root)
        module.App(top, on_confirm=self.load_tasks)
        if hasattr(module, "center_window"):
            module.center_window(top)
        top.deiconify()

    def load_tasks(self):
        for w in self.rows_widgets:
            w.destroy()
        self.rows_widgets = []
        if self.empty_hint is not None:
            self.empty_hint.destroy()
            self.empty_hint = None
        for row in read_rows()[1:]:
            if len(row) < 2 or not any(c.strip() for c in row):
                continue
            w = TaskRow(self.list.body, self, row[0].strip(), row[1].strip())
            w.pack(fill="x", padx=4, pady=2)
            self.rows_widgets.append(w)
        if not self.rows_widgets:
            self.empty_hint = ctk.CTkLabel(
                self.list.body, text="（暂无今日任务，请先在「选择今日任务」中添加）",
                font=ctk.CTkFont(size=15), text_color="#9aa6cf",
            )
            self.empty_hint.pack(padx=12, pady=12)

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
        """真正退出：停掉托盘、写回配置、关闭窗口。"""
        if self.tray is not None:
            self.tray.stop()
        if self._persist_job is not None:
            try:
                self.root.after_cancel(self._persist_job)
            except (tk.TclError, ValueError):
                pass
        save_config(self._current_config())
        self.root.destroy()


def main():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()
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
