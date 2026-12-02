"""已完成的不重复任务窗口。

展示 DoneOnceTasks.csv（任务名称、完成时间），可逐条删除记录。

用法：
    python ViewDoneTasks.py
"""

import csv
import ctypes
import io
from pathlib import Path
from tkinter import messagebox, ttk
import tkinter as tk

from pathlib import Path as _Path
import sys as _sys
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from ui_theme import apply_ttk_theme, PALETTE as _P, decode_csv_bytes

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE.parent / "DoneOnceTasks.csv"
HEADERS = ["TaskName", "DoneDate"]
COL_WIDTH = [20, 16]


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def center_window(win):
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


def read_rows():
    if not CSV_PATH.exists():
        return [list(HEADERS)]
    raw = CSV_PATH.read_bytes()
    rows = list(csv.reader(io.StringIO(decode_csv_bytes(raw))))
    if not rows or rows[0] != HEADERS:
        return [list(HEADERS)]
    return rows


def write_rows(rows):
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    tmp = CSV_PATH.with_name(CSV_PATH.name + ".tmp")
    tmp.write_bytes(buf.getvalue().encode("utf-8"))
    tmp.replace(CSV_PATH)


class App:
    def __init__(self, root, on_confirm=None):
        self.root = root
        self.on_confirm = on_confirm
        root.title("已完成的不重复任务")
        root.geometry("640x560")
        self.rows = read_rows()

        ttk.Label(root, text="已完成的不重复任务",
                  font=("Microsoft YaHei", 16, "bold")).pack(
            anchor="w", padx=14, pady=(14, 10))

        head = tk.Frame(root, bg="#F1EEE6")
        head.pack(fill="x", padx=12, pady=2)
        for i, label in enumerate(("任务名称", "完成时间")):
            tk.Label(head, text=label, width=COL_WIDTH[i], anchor="w", bg="#F1EEE6",
                     font=("Microsoft YaHei", 13, "bold")).grid(
                row=0, column=i, padx=4, pady=4)
        tk.Label(head, text="操作", bg="#F1EEE6",
                 font=("Microsoft YaHei", 13, "bold")).grid(
            row=0, column=2, padx=4, pady=4)

        bottom = ttk.Frame(root)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="关闭", command=root.destroy).pack(pady=(0, 12))

        canvas = tk.Canvas(root, highlightthickness=0)
        from ui_theme import create_scrollbar
        scroll = create_scrollbar(root, canvas)
        body = ttk.Frame(canvas)
        body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=6)
        scroll.pack(side="right", fill="y", pady=6)
        from ui_theme import bind_mousewheel
        bind_mousewheel(canvas, body)

        for i, row in enumerate(self.rows[1:], 1):
            if len(row) < 2 or not any(c.strip() for c in row):
                continue
            line = ttk.Frame(body)
            line.pack(fill="x", pady=2)
            tk.Label(line, text=row[0], width=COL_WIDTH[0], anchor="w",
                     font=("Microsoft YaHei", 13)).pack(side="left", padx=4)
            tk.Label(line, text=row[1], width=COL_WIDTH[1], anchor="w",
                     font=("Microsoft YaHei", 13)).pack(side="left", padx=4)
            ttk.Button(line, text="删除", width=7,
                       command=lambda idx=i: self.delete(idx)).pack(side="right", padx=4)

        if len(self.rows) <= 1:
            ttk.Label(body, text="（暂无已完成任务）", foreground="#999999",
                      font=("Microsoft YaHei", 13)).pack(padx=8, pady=10)

        self._body = body
        self._canvas = canvas
        self._auto_reload()

    def reload(self):
        """由主窗口激活或定时器调用：重读 CSV 并重建列表。"""
        if not self.root.winfo_exists():
            return
        self.rows = read_rows()
        yview = self._canvas.yview()
        for w in self._body.winfo_children():
            w.destroy()
        for i, row in enumerate(self.rows[1:], 1):
            if len(row) < 2 or not any(c.strip() for c in row):
                continue
            line = ttk.Frame(self._body)
            line.pack(fill="x", pady=2)
            tk.Label(line, text=row[0], width=COL_WIDTH[0], anchor="w",
                     font=("Microsoft YaHei", 13)).pack(side="left", padx=4)
            tk.Label(line, text=row[1], width=COL_WIDTH[1], anchor="w",
                     font=("Microsoft YaHei", 13)).pack(side="left", padx=4)
            ttk.Button(line, text="删除", width=7,
                       command=lambda idx=i: self.delete(idx)).pack(side="right", padx=4)
        if len(self.rows) <= 1:
            ttk.Label(self._body, text="（暂无已完成任务）", foreground="#999999",
                      font=("Microsoft YaHei", 13)).pack(padx=8, pady=10)
        self._body.update_idletasks()
        self._canvas.yview_moveto(yview[0])

    def _auto_reload(self):
        if not self.root.winfo_exists():
            return
        try:
            self.root.after(30_000, self.reload)
            self.root.after(30_000, self._auto_reload)
        except tk.TclError:
            pass

    def delete(self, index):
        row = self.rows[index]
        name = row[0]
        done_date = row[1] if len(row) > 1 else ""
        if not messagebox.askyesno("确认删除", f"确定删除记录「{name}」吗？"):
            return
        # 写回前重读 CSV，按任务名+完成时间定位，避免同名记录被一并删除。
        disk_rows = read_rows()
        removed = False
        for i, r in enumerate(disk_rows):
            if (len(r) >= 2 and r[0].strip() == name.strip()
                    and r[1].strip() == done_date.strip()):
                del disk_rows[i]
                removed = True
                break
        if not removed:
            messagebox.showinfo("提示", "该记录已被外部删除或改动，未做任何更改。",
                                parent=self.root)
            return
        write_rows(disk_rows)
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
