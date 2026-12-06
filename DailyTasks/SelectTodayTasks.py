"""选择今日任务窗口。

左栏按剩余时间（任务库最后一列 NextDueTime）升序展示任务库任务，
点「添加」把任务加入右侧今日任务栏，并即时写回 TodayTasks.csv。
点「取消添加」则从右栏和 CSV 中移除。
右上角实时显示：今日剩余时间 = 24 小时 − 固定任务耗时 − 今日任务耗时 − 今日已完成耗时。

用法：
    python SelectTodayTasks.py
"""

import csv
import ctypes
import io
import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def center_window(win):
    """用 Windows API 按真实外框把窗口移到屏幕正中央。"""
    win.update_idletasks()
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, win.title())
        if not hwnd:
            return
        rect = _RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        user32.SetWindowPos(hwnd, 0, (sw - w) // 2, (sh - h) // 2, 0, 0, 0x0001 | 0x0004)
    except Exception:
        pass


BASE_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(BASE_DIR.parent / "TaskLibrary"))
from repeat_utils import (  # noqa: E402
    I_DUE, I_NAME, I_TIME, I_TYPE, logical_today, read_done_minutes,
    status_days, status_text, upgrade_rows,
)

from pathlib import Path as _Path
import sys as _sys
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from ui_theme import apply_ttk_theme, PALETTE as _P, decode_csv_bytes
import paths

_DATA_DIR = paths.ensure_data_dir()
LIB_CSV = _DATA_DIR / "TaskLibrary" / "TaskList.csv"
TODAY_CSV = _DATA_DIR / "DailyTasks" / "TodayTasks.csv"
FIXED_CSV = _DATA_DIR / "DailyTasks" / "FixedTasks.csv"

TODAY_TOTAL_MIN = 24 * 60


def parse_duration(text):
    """把 '1h' / '30m' / '1h30m' / '5s' / '1小时30分钟' 解析为分钟；无法解析返回 0。"""
    s = str(text).strip().lower().replace(" ", "")
    if not s:
        return 0
    total = 0.0
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(小时|分钟|秒钟|秒|h|m|s)", s):
        n = float(m.group(1))
        unit = m.group(2)
        if unit in ("小时", "h"):
            total += n * 60
        elif unit in ("秒", "秒钟", "s"):
            total += n / 60.0
        else:
            total += n
    return total


def format_duration(minutes):
    """把分钟数格式化为 'X小时Y分钟'。"""
    sign = "-" if minutes < 0 else ""
    minutes = abs(int(round(minutes)))
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{sign}{h}小时{m}分钟"
    if h:
        return f"{sign}{h}小时"
    return f"{sign}{m}分钟"


def read_rows(path):
    if not path.exists():
        return []
    raw = path.read_bytes()
    return list(csv.reader(io.StringIO(decode_csv_bytes(raw))))


def write_rows(path, rows):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(buf.getvalue().encode("utf-8"))
    tmp.replace(path)


def load_library():
    """读取任务库，按下次执行日期升序返回。"""
    tasks = []
    for row in upgrade_rows(read_rows(LIB_CSV))[1:]:
        if not any(c.strip() for c in row):
            continue
        due = row[I_DUE].strip()
        tasks.append({
            "name": row[I_NAME].strip(),
            "time": row[I_TIME].strip(),
            "repeat": row[I_TYPE].strip(),
            "due": due,
            "remain": status_days(due),
            "status": status_text(due),
        })
    tasks.sort(key=lambda t: t["remain"])
    return tasks


def load_today():
    """读取已保存的今日任务。"""
    tasks = []
    for row in read_rows(TODAY_CSV)[1:]:
        if len(row) < 2 or not any(c.strip() for c in row):
            continue
        tasks.append({"name": row[0].strip(), "time": row[1].strip()})
    return tasks


def load_fixed_minutes():
    """固定任务耗时合计（分钟）。"""
    total = 0.0
    for row in read_rows(FIXED_CSV)[1:]:
        if len(row) >= 2 and row[1].strip():
            total += parse_duration(row[1])
    return total


def load_done_minutes():
    """读取今日已完成任务的耗时（分钟），跨天自动归零。"""
    return read_done_minutes().get(logical_today(), 0.0)


def save_today(tasks):
    write_rows(
        TODAY_CSV,
        [["TaskName", "RemainingTime"]] + [[t["name"], t["time"]] for t in tasks],
    )


class ScrollList(ttk.Frame):
    """带垂直滚动条的列表容器，内容放进 self.body。"""

    def __init__(self, master):
        super().__init__(master)
        canvas = tk.Canvas(self, highlightthickness=0)
        from ui_theme import create_scrollbar
        scroll = create_scrollbar(self, canvas)
        self.body = ttk.Frame(canvas)
        self.body.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=self.body, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        from ui_theme import bind_mousewheel
        bind_mousewheel(canvas, self.body)


class App:
    def __init__(self, root, on_confirm=None):
        self.root = root
        self.on_confirm = on_confirm
        root.title("选择今日任务")
        root.geometry("1120x720")

        self.library = load_library()
        self.today = load_today()
        self.fixed_min = load_fixed_minutes()

        style = ttk.Style()
        style.configure("TButton", font=("Microsoft YaHei", 13))
        style.configure("TLabelframe.Label", font=("Microsoft YaHei", 14, "bold"))

        top = ttk.Frame(root)
        top.pack(fill="x", padx=12, pady=(12, 6))
        remain_box = ttk.Frame(top)
        remain_box.pack(expand=True)
        self.remain_var = tk.StringVar()
        ttk.Label(remain_box, text="今日剩余时间：", font=("Microsoft YaHei", 15)).pack(side="left")
        ttk.Label(
            remain_box, textvariable=self.remain_var,
            font=("Microsoft YaHei", 20, "bold"), foreground="#1a7f37",
        ).pack(side="left")

        panes = ttk.Frame(root)
        panes.pack(fill="both", expand=True, padx=12, pady=6)

        left = ttk.LabelFrame(panes, text="任务库（按剩余时间升序）")
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.left_list = ScrollList(left)
        self.left_list.pack(fill="both", expand=True, padx=6, pady=6)

        right = ttk.LabelFrame(panes, text="今日任务")
        right.pack(side="right", fill="both", expand=True, padx=(6, 0))
        self.right_list = ScrollList(right)
        self.right_list.pack(fill="both", expand=True, padx=6, pady=6)

        ttk.Button(root, text="确认", command=self.close_window).pack(pady=(0, 12))

        self.render()

    def compute_remain(self):
        # 今日任务一律按任务库里登记的「分配时长」扣减，而不是 CSV 里那个
        # 会随倒计时递减的 RemainingTime。这样任务做了一点、或做完后从今日
        # 列表移除，占用的时间都保持不变，不会被“加回来”。
        allocated = {t["name"]: t["time"] for t in self.library}
        used = (self.fixed_min
                + sum(parse_duration(allocated.get(t["name"], t["time"]))
                      for t in self.today)
                + load_done_minutes())
        return TODAY_TOTAL_MIN - used

    def reload(self):
        """由主窗口在激活时调用：重读全部快照并刷新。"""
        self.library = load_library()
        self.today = load_today()
        self.fixed_min = load_fixed_minutes()
        self.render()

    def render(self):
        self.remain_var.set(format_duration(self.compute_remain()))

        for w in self.left_list.body.winfo_children():
            w.destroy()
        for t in self.library:
            overdue = t["remain"] < 0
            urgent = t["remain"] <= 0
            row = ttk.Frame(self.left_list.body)
            row.pack(fill="x", pady=2)
            name_lbl = ttk.Label(row, text=t["name"], width=14, anchor="w",
                                 font=("Microsoft YaHei", 13))
            name_lbl.pack(side="left")
            time_lbl = ttk.Label(row, text=t["time"], width=8, anchor="w",
                                 font=("Microsoft YaHei", 13))
            time_lbl.pack(side="left")
            remain_lbl = ttk.Label(
                row, text=t["status"] or "—", width=12, anchor="w",
                foreground=("#d32f2f" if urgent else "#666666"),
                font=("Microsoft YaHei", 13),
            )
            remain_lbl.pack(side="left")
            if urgent:
                name_lbl.configure(foreground="#d32f2f")
                time_lbl.configure(foreground="#d32f2f")
            ttk.Button(
                row, text="添加", command=lambda task=t: self.add_task(task),
            ).pack(side="right")

        for w in self.right_list.body.winfo_children():
            w.destroy()
        if not self.today:
            ttk.Label(self.right_list.body, text="（还没有添加任务）", foreground="#999999").pack(
                padx=6, pady=6
            )
        for t in self.today:
            row = ttk.Frame(self.right_list.body)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=t["name"], width=14, anchor="w",
                      font=("Microsoft YaHei", 13)).pack(side="left")
            ttk.Label(row, text=t["time"], width=8, anchor="w",
                      font=("Microsoft YaHei", 13)).pack(side="left")
            ttk.Button(
                row, text="取消添加", command=lambda task=t: self.remove_task(task),
            ).pack(side="right")

    def _reload_today(self):
        """写回前重读 CSV，避免主窗口跨天清空后这里把旧任务写回去。"""
        rows = read_rows(TODAY_CSV)
        out = []
        for r in rows[1:]:
            if len(r) >= 2 and r[0].strip():
                out.append({"name": r[0].strip(), "time": r[1].strip()})
        self.today = out

    def add_task(self, task):
        # 写回前确认任务库里仍有该任务（可能已被编辑库改名/删除）。
        current_names = {t["name"] for t in load_library()}
        if task["name"] not in current_names:
            self.reload()
            return
        self._reload_today()
        if any(x["name"] == task["name"] for x in self.today):
            self.render()
            return
        self.today.append({"name": task["name"], "time": task["time"]})
        save_today(self.today)
        self.render()

    def remove_task(self, task):
        self._reload_today()
        self.today = [x for x in self.today if x["name"] != task["name"]]
        save_today(self.today)
        self.render()

    def close_window(self):
        if self.on_confirm is not None:
            self.on_confirm()
        self.root.destroy()


def main():
    root = tk.Tk()
    apply_ttk_theme(root)
    root.withdraw()
    App(root)
    root.update_idletasks()
    root.deiconify()
    center_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
