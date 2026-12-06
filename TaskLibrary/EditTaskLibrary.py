"""编辑任务库窗口（行内编辑）。

任务逐行展示，默认只读；点行尾「编辑」后该行字段变为可直接修改，
「循环类型」和「是否加入时间轴」变成下拉框，按钮变成「确认」；
点「确认」校验并保存，回到只读。点「删除」移除任务。
窗口底部圆形加号新增一条空白任务，并直接处于可编辑状态。

用法：
    python EditTaskLibrary.py
"""

import csv
import ctypes
import io
import re
import sys
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox, ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from repeat_utils import (  # noqa: E402
    HEADERS, I_DUE, I_FREQ, I_JOIN, I_LAST, I_NAME, I_TIME, I_TYPE,
    JOIN_NO, JOIN_YES, REPEAT_TYPES, compute_next_due, normalize_join,
    normalize_type, parse_ymd, upgrade_rows, validate_frequency,
)

from pathlib import Path as _Path
import sys as _sys
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from ui_theme import apply_ttk_theme, PALETTE as _P, decode_csv_bytes
import paths

CSV_PATH = paths.ensure_data_dir() / "TaskLibrary" / "TaskList.csv"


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


COL_WIDTH = [16, 12, 11, 16, 18, 18, 12]
HEADER_LABELS = ["任务名称", "任务耗时", "循环类型", "循环参数", "上次执行时间", "下次执行时间", "加入时间轴"]
HINT = (
    "循环参数格式：按天=2（隔2天） ｜ 按周=1,2,3（1=周一…7=周日） ｜ "
    "按月=1,2,21（每月几号） ｜ 按年=02-13,12-25（MM-DD） ｜ 不重复=2027-01-24（截止日期）\n"
    "上次执行时间用户填写（YYYY-MM-DD）；下次执行时间由系统自动算出，不能修改。"
)
JOIN_OPTIONS = (JOIN_YES, JOIN_NO)
_TYPE_ORDER = {"不重复": 0, "按天": 1, "按周": 2, "按月": 3, "按年": 4}


def _sort_key(row):
    """任务库显示顺序：不重复 → 按天 → 按周 → 按月 → 按年；同类内周期从小到大。"""
    rtype = normalize_type(row[I_TYPE])
    primary = _TYPE_ORDER.get(rtype, 99)
    freq = str(row[I_FREQ]).strip()
    if rtype == "不重复":
        try:
            secondary = parse_ymd(freq).toordinal()
        except ValueError:
            secondary = 999999999
    elif rtype == "按天":
        secondary = int(freq) if freq.isdigit() else 999999999
    elif rtype in ("按周", "按月"):
        nums = [int(p) for p in re.split(r"[,，]", freq) if p.strip().isdigit()]
        secondary = min(nums) if nums else 999999999
    else:
        parts = [p.strip() for p in re.split(r"[,，]", freq) if p.strip()]
        m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", parts[0]) if parts else None
        secondary = (int(m.group(1)), int(m.group(2))) if m else (99, 99)
    return (primary, secondary)


def read_rows():
    if not CSV_PATH.exists():
        return [list(HEADERS)]
    raw = CSV_PATH.read_bytes()
    rows = list(csv.reader(io.StringIO(decode_csv_bytes(raw))))
    return upgrade_rows(rows)


def write_rows(rows):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    tmp = CSV_PATH.with_name(CSV_PATH.name + ".tmp")
    tmp.write_bytes(buf.getvalue().encode("utf-8"))
    tmp.replace(CSV_PATH)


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


class TaskRow(tk.Frame):
    def __init__(self, master, app, index, values, editing=False):
        super().__init__(master, bg="#FFFFFF")
        self.app = app
        self.index = index
        self.editing = False
        self.vars = [tk.StringVar(value=v) for v in values]
        self.entries = []
        for i, var in enumerate(self.vars):
            if i in (I_TYPE, I_JOIN):
                opts = REPEAT_TYPES if i == I_TYPE else JOIN_OPTIONS
                e = ttk.Combobox(
                    self, textvariable=var, values=opts,
                    width=COL_WIDTH[i], state="disabled",
                )
            else:
                e = tk.Entry(
                    self, textvariable=var, width=COL_WIDTH[i], state="disabled",
                    disabledbackground="#FFFFFF", disabledforeground="#000000",
                    relief="flat", bd=0, font=("Microsoft YaHei", 13),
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
        for i, e in enumerate(self.entries):
            editable = on and i != I_DUE
            if i in (I_TYPE, I_JOIN):
                e.configure(state="readonly" if editable else "disabled")
            else:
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
        root.geometry("1420x700")

        self.rows = read_rows()
        self.row_widgets = []

        style = ttk.Style()
        style.configure("TButton", font=("Microsoft YaHei", 13))

        ttk.Label(root, text=HINT, font=("Microsoft YaHei", 11),
                  foreground="#555555", wraplength=1390,
                  justify="left").pack(fill="x", padx=12, pady=(10, 0))

        scroll = ScrollArea(root)
        scroll.pack(fill="both", expand=True, padx=12, pady=(8, 4))
        self.scroll = scroll

        header = tk.Frame(scroll.body, bg="#F1EEE6")
        header.pack(fill="x", padx=4, pady=2)
        for i, h in enumerate(HEADER_LABELS):
            tk.Label(header, text=h, width=COL_WIDTH[i], anchor="w", bg="#F1EEE6",
                     font=("Microsoft YaHei", 13, "bold")).grid(
                row=0, column=i, padx=4, pady=4)
        tk.Label(header, text="操作", bg="#F1EEE6",
                 font=("Microsoft YaHei", 13, "bold")).grid(
            row=0, column=len(HEADERS), columnspan=2, padx=4, pady=4)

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
        self._auto_reload()

    def reload(self):
        """由主窗口在激活时调用：无敌对编辑时重读 CSV 并刷新显示。"""
        if not self.root.winfo_exists():
            return
        if any(w.editing for w in self.row_widgets):
            return
        self.rows = read_rows()
        self.refresh()

    def _auto_reload(self):
        """每 30 秒同步磁盘数据，避免长时间打开的子窗口持有过期快照。"""
        if not self.root.winfo_exists():
            return
        try:
            self.root.after(30_000, self.reload)
            self.root.after(30_000, self._auto_reload)
        except tk.TclError:
            pass

    def refresh(self):
        yview = self.scroll.canvas.yview()
        for w in self.row_widgets:
            w.destroy()
        self.row_widgets = []
        ordered = sorted(enumerate(self.rows[1:], 1), key=lambda t: _sort_key(t[1]))
        for i, row in ordered:
            if not any(c.strip() for c in row):
                continue
            self._make_row(i, row, editing=False)
        self.scroll.canvas.update_idletasks()
        self.scroll.canvas.yview_moveto(yview[0])

    def _make_row(self, index, values, editing):
        w = TaskRow(self.scroll.body, self, index, values, editing=editing)
        w.pack(fill="x", padx=4, pady=2)
        self.row_widgets.append(w)
        return w

    def add_task(self):
        values = [""] * len(HEADERS)
        values[I_TYPE] = "按天"
        values[I_JOIN] = JOIN_NO
        w = self._make_row(None, values, editing=True)
        self.scroll.canvas.update_idletasks()
        self.scroll.canvas.yview_moveto(1.0)
        w.entries[0].focus_set()

    def confirm(self, row):
        if any(w is not row and w.editing for w in self.row_widgets):
            messagebox.showwarning(
                "请先完成其他编辑", "还有其他任务行处于编辑状态，请先确认或取消后再操作。",
                parent=self.root,
            )
            return
        values = row.values()
        values[I_TYPE] = normalize_type(values[I_TYPE])
        values[I_JOIN] = normalize_join(values[I_JOIN])
        try:
            if not values[I_NAME]:
                raise ValueError("任务名称不能为空")
            if any(i != row.index and r[I_NAME].strip() == values[I_NAME]
                   for i, r in enumerate(self.rows[1:], 1)):
                raise ValueError(f"任务名称「{values[I_NAME]}」已存在，请使用不同名称")
            values[I_FREQ] = validate_frequency(values[I_TYPE], values[I_FREQ])
            values[I_LAST] = parse_ymd(values[I_LAST]).isoformat()
            values[I_DUE] = compute_next_due(values[I_TYPE], values[I_FREQ], values[I_LAST])
        except (ValueError, OverflowError) as e:
            messagebox.showerror("输入有误", str(e), parent=self.root)
            return
        row.vars[I_DUE].set(values[I_DUE])
        if row.index is None:
            self.rows.append(values)
            row.index = len(self.rows) - 1
        else:
            self.rows[row.index] = values
        write_rows(self.rows)
        self.refresh()

    def delete(self, row):
        if any(w is not row and w.editing for w in self.row_widgets):
            messagebox.showwarning(
                "请先完成其他编辑", "还有其他任务行处于编辑状态，请先确认或取消后再操作。",
                parent=self.root,
            )
            return
        name = row.values()[I_NAME] or "（空白任务）"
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
    apply_ttk_theme(root)
    root.withdraw()
    App(root)
    root.update_idletasks()
    root.deiconify()
    center_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
