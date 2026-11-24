"""编辑任务库窗口（行内编辑）。

任务逐行展示，默认只读；点行尾「编辑」后该行字段变为可直接修改，
按钮变成「确认」；点「确认」保存并回到只读。点「删除」移除任务。
窗口底部圆形加号新增一条空白任务，并直接处于可编辑状态。

用法：
    python EditTaskLibrary.py
"""

import csv
import ctypes
import io
import re
import tkinter as tk
from ctypes import wintypes
from datetime import date, timedelta
from pathlib import Path
from tkinter import messagebox, ttk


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


CSV_PATH = Path(__file__).resolve().parent / "TaskList.csv"
HEADERS = ["TaskName", "AllocatedTime", "Frequency", "LastCompletionTime", "NextDueTime"]
COL_WIDTH = [14, 12, 10, 16, 12]
FREQ_RE = re.compile(r"^\s*(\d+)\s*([dwm])\s*$", re.I)


def read_rows():
    if not CSV_PATH.exists():
        return [HEADERS]
    raw = CSV_PATH.read_bytes()
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    return rows if rows else [HEADERS]


def write_rows(rows):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    tmp = CSV_PATH.with_name(CSV_PATH.name + ".tmp")
    tmp.write_bytes(buf.getvalue().encode("utf-8"))
    tmp.replace(CSV_PATH)


def parse_frequency(text):
    """把 '1d' / '2w' / '1m' 解析为 timedelta（月按 30 天估算）。"""
    m = FREQ_RE.fullmatch(text)
    if not m:
        return None
    n = int(m.group(1))
    unit = m.group(2).lower()
    if unit == "d":
        return timedelta(days=n)
    if unit == "w":
        return timedelta(weeks=n)
    return timedelta(days=30 * n)


def compute_next_due(last_str, freq_str):
    """按「上次完成日 + 频率 − 今天」计算剩余天数；输入无效时返回空串。"""
    try:
        last = date.fromisoformat(last_str.strip())
    except ValueError:
        return ""
    delta = parse_frequency(freq_str)
    if delta is None:
        return ""
    return str((last + delta - date.today()).days)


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


class TaskRow(tk.Frame):
    def __init__(self, master, app, index, values, editing=False):
        super().__init__(master, bg="#ffffff")
        self.app = app
        self.index = index
        self.editing = False
        self.vars = [tk.StringVar(value=v) for v in values]
        self.entries = []
        for i, var in enumerate(self.vars):
            e = tk.Entry(
                self,
                textvariable=var,
                width=COL_WIDTH[i],
                state="disabled",
                disabledbackground="#ffffff",
                disabledforeground="#000000",
                relief="flat",
                bd=0,
                font=("Microsoft YaHei", 14),
            )
            e.grid(row=0, column=i, padx=4, pady=3)
            self.entries.append(e)

        self.edit_btn = ttk.Button(self, text="编辑", width=7, command=self.toggle)
        self.edit_btn.grid(row=0, column=len(HEADERS), padx=(6, 2), pady=3)
        ttk.Button(self, text="删除", width=7, command=self.delete).grid(
            row=0, column=len(HEADERS) + 1, padx=(2, 6), pady=3
        )

        if editing:
            self.set_editing(True)

    def set_editing(self, on):
        self.editing = on
        last_col = len(HEADERS) - 1
        for i, e in enumerate(self.entries):
            editable = on and i != last_col
            e.configure(
                state="normal" if editable else "disabled",
                relief="sunken" if editable else "flat",
                bd=1 if editable else 0,
            )
        self.edit_btn.configure(text="确认" if on else "编辑")

    def toggle(self):
        if self.editing:
            self.app.confirm(self)
        else:
            self.set_editing(True)

    def values(self):
        return [v.get().strip() for v in self.vars]

    def delete(self):
        self.app.delete(self)


class App:
    def __init__(self, root, on_confirm=None):
        self.root = root
        self.on_confirm = on_confirm
        root.title("编辑任务库")
        root.geometry("1080x680")

        self.rows = read_rows()
        self.row_widgets = []

        style = ttk.Style()
        style.configure("TButton", font=("Microsoft YaHei", 13))

        scroll = ScrollArea(root)
        scroll.pack(fill="both", expand=True, padx=12, pady=(12, 4))
        self.scroll = scroll

        header = tk.Frame(scroll.body, bg="#f0f0f0")
        header.pack(fill="x", padx=4, pady=2)
        for i, h in enumerate(HEADERS):
            tk.Label(header, text=h, width=COL_WIDTH[i], anchor="w", bg="#f0f0f0",
                     font=("Microsoft YaHei", 14, "bold")).grid(row=0, column=i, padx=4, pady=4)
        tk.Label(header, text="操作", bg="#f0f0f0", font=("Microsoft YaHei", 14, "bold")).grid(
            row=0, column=len(HEADERS), columnspan=2, padx=4, pady=4
        )

        plus_bar = ttk.Frame(root)
        plus_bar.pack(fill="x", pady=8)
        plus = tk.Canvas(plus_bar, width=46, height=46, highlightthickness=0, cursor="hand2")
        plus.create_oval(3, 3, 43, 43, fill="#2e7d32")
        plus.create_line(23, 13, 23, 33, fill="white", width=4)
        plus.create_line(13, 23, 33, 23, fill="white", width=4)
        plus.bind("<Button-1>", lambda e: self.add_task())
        plus.pack()

        ttk.Button(root, text="确认", command=self.close_window).pack(pady=(0, 12))

        self.refresh()

    def refresh(self):
        for w in self.row_widgets:
            w.destroy()
        self.row_widgets = []
        for i, row in enumerate(self.rows[1:], 1):
            if not any(c.strip() for c in row):
                continue
            self._make_row(i, row, editing=False)

    def _make_row(self, index, values, editing):
        w = TaskRow(self.scroll.body, self, index, values, editing=editing)
        w.pack(fill="x", padx=4, pady=2)
        self.row_widgets.append(w)
        return w

    def add_task(self):
        w = self._make_row(None, [""] * len(HEADERS), editing=True)
        self.scroll.canvas.update_idletasks()
        self.scroll.canvas.yview_moveto(1.0)
        w.entries[0].focus_set()

    def confirm(self, row):
        values = row.values()
        values[-1] = compute_next_due(values[3], values[2])
        row.vars[-1].set(values[-1])
        if row.index is None:
            self.rows.append(values)
            row.index = len(self.rows) - 1
        else:
            self.rows[row.index] = values
        write_rows(self.rows)
        row.set_editing(False)

    def delete(self, row):
        name = row.values()[0] or "（空白任务）"
        if not messagebox.askyesno("确认删除", f"确定删除「{name}」吗？"):
            return
        if row.index is not None:
            del self.rows[row.index]
            write_rows(self.rows)
        self.refresh()

    def close_window(self):
        if self.on_confirm is not None:
            self.on_confirm()
        self.root.destroy()


def main():
    root = tk.Tk()
    root.withdraw()
    App(root)
    root.update_idletasks()
    root.deiconify()
    center_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
