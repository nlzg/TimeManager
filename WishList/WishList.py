"""愿望清单窗口：三栏看板（未开始 / 进行中 / 已完成）。

- 只有「未开始」栏可以添加任务
- 未开始 --开始--> 进行中
- 进行中 --取消开始--> 未开始；进行中 --完成--> 已完成
- 已完成 --取消已完成--> 进行中

用法：
    python WishList/WishList.py
"""

import csv
import ctypes
import io
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from pathlib import Path as _Path
import sys as _sys
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from ui_theme import apply_ttk_theme, PALETTE as _P, decode_csv_bytes
import paths

CSV_PATH = paths.ensure_data_dir() / "WishList" / "WishList.csv"
HEADERS = ["TaskName", "Status"]
STATUS_TODO, STATUS_DOING, STATUS_DONE = "未开始", "进行中", "已完成"
COLS = (STATUS_TODO, STATUS_DOING, STATUS_DONE)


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
        rows = [list(HEADERS)]
    out = [list(HEADERS)]
    for r in rows[1:]:
        if len(r) < 2:
            continue
        name = r[0].strip()
        status = r[1].strip()
        if name and status in COLS:
            out.append([name, status])
    return out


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
        self._win_id = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        # 让内容宽度始终跟随画布宽度，否则行内的按钮会被画布右边界裁掉
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._win_id, width=e.width),
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        from ui_theme import bind_mousewheel
        bind_mousewheel(self.canvas, self.body)


class App:
    def __init__(self, root, on_confirm=None):
        self.root = root
        self.on_confirm = on_confirm
        root.title("愿望清单")
        root.geometry("1200x700")
        self.rows = read_rows()
        self.columns = {}

        ttk.Label(root, text="愿望清单", font=("Microsoft YaHei UI", 18, "bold")
                  ).pack(anchor="w", padx=14, pady=(12, 8))

        board = ttk.Frame(root)
        board.pack(fill="both", expand=True, padx=12, pady=4)
        for i in range(len(COLS)):
            board.columnconfigure(i, weight=1, uniform="board_col")
        board.rowconfigure(0, weight=1)

        for i, status in enumerate(COLS):
            col = ttk.Frame(board)
            col.grid(row=0, column=i, sticky="nsew", padx=4, pady=4)
            header = tk.Frame(col, bg="#F1EEE6")
            header.pack(fill="x", pady=(0, 4))
            tk.Label(header, text=status, anchor="w", bg="#F1EEE6",
                     font=("Microsoft YaHei", 15, "bold")).pack(side="left", padx=8, pady=6)

            if status == STATUS_TODO:
                addbar = ttk.Frame(col)
                addbar.pack(fill="x", pady=(0, 4))
                self.entry = ttk.Entry(addbar, font=("Microsoft YaHei", 12))
                self.entry.pack(side="left", fill="x", expand=True, padx=(4, 2))
                self.entry.bind("<Return>", lambda e: self.add_task())
                ttk.Button(addbar, text="添加", width=7,
                           command=self.add_task).pack(side="right", padx=(2, 4))

            area = ScrollArea(col)
            area.pack(fill="both", expand=True)
            self.columns[status] = area

        bottom = ttk.Frame(root)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="关闭", command=root.destroy).pack(pady=(0, 12))

        self.refresh()

    def refresh(self):
        for area in self.columns.values():
            for w in area.body.winfo_children():
                w.destroy()
        for status in COLS:
            area = self.columns[status]
            tasks = [r for r in self.rows[1:] if r[1] == status]
            if not tasks:
                ttk.Label(area.body, text="（空）", foreground="#A39D90",
                          font=("Microsoft YaHei UI", 12)).pack(padx=8, pady=8)
                continue
            for row in tasks:
                name, cur = row
                line = ttk.Frame(area.body)
                line.pack(fill="x", padx=4, pady=3)
                # 按钮先靠右占位，名称占满剩余宽度并允许换行，避免被挤出列外。
                if cur == STATUS_TODO:
                    ttk.Button(line, text="开始", width=7,
                               command=lambda n=name: self.move(n, STATUS_DOING)
                               ).pack(side="right", padx=2, pady=4)
                elif cur == STATUS_DOING:
                    ttk.Button(line, text="完成", width=7,
                               command=lambda n=name: self.move(n, STATUS_DONE)
                               ).pack(side="right", padx=2, pady=4)
                    ttk.Button(line, text="取消开始", width=9,
                               command=lambda n=name: self.move(n, STATUS_TODO)
                               ).pack(side="right", padx=2, pady=4)
                else:
                    ttk.Button(line, text="取消已完成", width=11,
                               command=lambda n=name: self.move(n, STATUS_DOING)
                               ).pack(side="right", padx=2, pady=4)
                lbl = tk.Label(line, text=name, anchor="w", wraplength=120,
                               font=("Microsoft YaHei", 12))
                lbl.pack(side="left", fill="x", expand=True, padx=4, pady=4)
                # 换行宽度跟随实际可用宽度，窗口放大后长名称也能完整显示
                lbl.bind("<Configure>", lambda e, w=lbl: w.configure(
                    wraplength=max(80, e.width - 8)))

    def add_task(self):
        name = self.entry.get().strip()
        if not name:
            return
        if any(r[0] == name for r in self.rows[1:]):
            messagebox.showinfo("提示", "愿望清单里已经有同名任务了。", parent=self.root)
            return
        self.rows.append([name, STATUS_TODO])
        write_rows(self.rows)
        self.entry.delete(0, "end")
        self.refresh()

    def move(self, name, target):
        for row in self.rows[1:]:
            if row[0] == name:
                row[1] = target
                break
        write_rows(self.rows)
        self.refresh()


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
