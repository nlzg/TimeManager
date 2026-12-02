"""暖白轻量主题 —— ttk 子窗口共享配色。

用法：
    from ui_theme import apply_ttk_theme, PALETTE
    apply_ttk_theme(root)   # 在创建任何 ttk 控件之前调用

只负责样式，不碰任何业务逻辑。颜色与主窗口 warm_light.json 保持一致。
"""

import tkinter as tk
from tkinter import ttk
from pathlib import Path

import customtkinter as ctk


_ctk_theme_ready = False


def ensure_ctk_theme():
    """让独立运行的子窗口也加载暖白 CTk 主题（滚动条样式需要）。"""
    global _ctk_theme_ready
    if _ctk_theme_ready:
        return
    theme_file = Path(__file__).resolve().parent / "warm_light.json"
    if theme_file.exists():
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme(str(theme_file))
    _ctk_theme_ready = True


def create_scrollbar(master, canvas):
    """创建与左侧 CTkScrollableFrame 同款的圆角滚动条。"""
    ensure_ctk_theme()
    return ctk.CTkScrollbar(master, orientation="vertical", command=canvas.yview)

def decode_csv_bytes(raw):
    """兼容 UTF-8 BOM / UTF-8 / GBK(ANSI) 编码的 CSV，返回文本。"""
    for enc in ("utf-8-sig", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


PALETTE = {
    "bg": "#F7F5F0",
    "card": "#FFFFFF",
    "subtle": "#F1EEE6",
    "border": "#E6E1D6",
    "entry_border": "#DDD7C9",
    "ink": "#2E2B26",
    "ink_muted": "#7C766A",
    "accent": "#C4704A",
    "accent_hover": "#A85C3A",
    "danger": "#C0503E",
    "success": "#5A8F6B",
    "row_alt": "#FBFAF7",
}


def apply_ttk_theme(root):
    """把 ttk 控件统一成暖白风格。root 可以是 Tk 或 Toplevel。"""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    p = PALETTE
    style.configure(".",
        background=p["bg"],
        foreground=p["ink"],
        fieldbackground=p["card"],
        bordercolor=p["border"],
        lightcolor=p["card"],
        darkcolor=p["border"],
        font=("Microsoft YaHei UI", 11),
    )
    style.configure("TFrame", background=p["bg"])
    style.configure("Card.TFrame", background=p["card"], relief="flat")
    style.configure("TLabel", background=p["bg"], foreground=p["ink"])
    style.configure("Muted.TLabel", background=p["bg"], foreground=p["ink_muted"])
    style.configure("Heading.TLabel",
        background=p["bg"], foreground=p["ink"],
        font=("Microsoft YaHei UI", 16, "bold"))

    style.configure("TButton",
        background=p["accent"], foreground="#FFFFFF",
        borderwidth=0, focusthickness=0, padding=(12, 6),
        font=("Microsoft YaHei UI", 11),
    )
    style.map("TButton",
        background=[("active", p["accent_hover"]), ("disabled", "#D6D0C4")],
        foreground=[("disabled", "#9A9488")],
    )
    style.configure("Ghost.TButton",
        background=p["subtle"], foreground=p["ink"], padding=(10, 5))
    style.map("Ghost.TButton", background=[("active", p["border"])])

    style.configure("TEntry",
        fieldbackground=p["card"], foreground=p["ink"],
        bordercolor=p["entry_border"], lightcolor=p["entry_border"],
        darkcolor=p["entry_border"], insertcolor=p["ink"],
        padding=5,
    )
    style.configure("TCombobox",
        fieldbackground=p["card"], foreground=p["ink"],
        bordercolor=p["entry_border"], lightcolor=p["entry_border"],
        darkcolor=p["entry_border"], arrowcolor=p["accent"],
        padding=5,
    )
    style.map("TCombobox",
        fieldbackground=[("readonly", p["card"])],
        foreground=[("readonly", p["ink"])],
    )

    style.configure("Treeview",
        background=p["card"], foreground=p["ink"],
        fieldbackground=p["card"], bordercolor=p["border"],
        rowheight=32, font=("Microsoft YaHei UI", 11),
    )
    style.configure("Treeview.Heading",
        background=p["subtle"], foreground=p["ink"],
        bordercolor=p["border"], relief="flat",
        font=("Microsoft YaHei UI", 11, "bold"),
    )
    style.map("Treeview.Heading", background=[("active", p["border"])])
    style.map("Treeview",
        background=[("selected", p["accent"])],
        foreground=[("selected", "#FFFFFF")],
    )
    style.configure("Vertical.TScrollbar",
        background=p["border"], troughcolor=p["bg"],
        bordercolor=p["bg"], arrowcolor=p["ink_muted"],
    )
    style.map("Vertical.TScrollbar", background=[("active", p["accent"])])
    return style


def bind_mousewheel(canvas, body=None):
    """让 Canvas 滚动区支持鼠标滚轮（含内部所有子控件）。

    Windows: <MouseWheel>; Linux: <Button-4>/<Button-5>。
    滚轮事件发送给鼠标下的控件，不会自动冒泡到 canvas，所以递归绑定到
    canvas 及 body 的所有后代；列表内容动态增删时，借 body 的 <Configure>
    事件自动补绑新控件。用属性标记避免重复绑定。
    """
    def _on_wheel(event):
        delta = getattr(event, "delta", 0)
        num = getattr(event, "num", None)
        if num == 4 or delta > 0:
            step = -1
        elif num == 5 or delta < 0:
            step = 1
        else:
            return
        try:
            canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass

    def _on_button(event):
        step = -1 if event.num == 4 else 1
        try:
            canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass

    def _bind_tree(widget):
        for child in [widget] + list(widget.winfo_children()):
            if getattr(child, "_mw_bound", False):
                continue
            try:
                child._mw_bound = True
                child.bind("<MouseWheel>", _on_wheel, add="+")
                child.bind("<Button-4>", _on_button, add="+")
                child.bind("<Button-5>", _on_button, add="+")
            except tk.TclError:
                continue
            _bind_tree(child)

    _bind_tree(canvas)
    if body is not None:
        def _rebind(_event=None):
            _bind_tree(body)
        body.bind("<Configure>", _rebind, add="+")
        _rebind()
