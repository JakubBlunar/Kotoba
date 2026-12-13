"""Colours and widget styles for the desktop window.

The extension popup already uses this palette. The desktop window used to take
whatever theme Windows handed Tk, which is why it looked like a settings form
from 2006. Clam is the one ttk theme that actually honours colours.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

BG = "#12151c"
PANEL = "#1a1f29"
FIELD = "#0e1117"
BORDER = "#2c3444"
TEXT = "#e6e9ef"
MUTED = "#8b94a7"
ACCENT = "#5b8cff"
ACCENT_HOVER = "#7aa2ff"
GOOD = "#3fb950"
WARN = "#d29922"
BAD = "#f0616d"

_FONT = ("Segoe UI", 10)
_FONT_BOLD = ("Segoe UI", 10, "bold")


def apply_theme(root: tk.Misc) -> None:
    if getattr(root, "_kotoba_theme", False):
        return
    root._kotoba_theme = True  # type: ignore[attr-defined]

    root.configure(bg=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        return

    style.configure(".", background=BG, foreground=TEXT, font=_FONT, borderwidth=0)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL)

    style.configure("TLabel", background=BG, foreground=TEXT, font=_FONT)
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 20, "bold"))
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=_FONT)
    style.configure("Card.TLabel", background=PANEL, foreground=TEXT, font=_FONT)
    style.configure("CardMuted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
    style.configure(
        "CardTitle.TLabel",
        background=PANEL,
        foreground=MUTED,
        font=("Segoe UI", 8, "bold"),
    )

    style.configure(
        "TButton",
        background="#262d3a",
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(12, 6),
        font=_FONT,
        focuscolor=PANEL,
    )
    style.map(
        "TButton",
        background=[("pressed", "#3a4458"), ("active", "#323a4a"), ("disabled", PANEL)],
        foreground=[("disabled", MUTED)],
    )

    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground="#ffffff",
        bordercolor=ACCENT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        padding=(14, 7),
        font=_FONT_BOLD,
        focuscolor=ACCENT,
    )
    style.map(
        "Accent.TButton",
        background=[("pressed", "#3d6fe0"), ("active", ACCENT_HOVER), ("disabled", "#243056")],
        foreground=[("disabled", "#9aa8c7")],
    )

    style.configure(
        "TEntry",
        fieldbackground=FIELD,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        insertcolor=TEXT,
        padding=6,
    )
    style.configure(
        "TCombobox",
        fieldbackground=FIELD,
        background=PANEL,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        arrowcolor=TEXT,
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", FIELD), ("disabled", PANEL)],
        foreground=[("readonly", TEXT), ("disabled", MUTED)],
        arrowcolor=[("disabled", MUTED)],
    )

    style.configure(
        "Card.TCheckbutton",
        background=PANEL,
        foreground=TEXT,
        font=_FONT,
        focuscolor=PANEL,
    )
    style.map("Card.TCheckbutton", background=[("active", PANEL)])

    style.configure(
        "TProgressbar",
        background=ACCENT,
        troughcolor=FIELD,
        bordercolor=PANEL,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
    )
    style.configure(
        "Vertical.TScrollbar",
        background="#262d3a",
        troughcolor=PANEL,
        bordercolor=PANEL,
        arrowcolor=MUTED,
    )

    # The dropdown list is a classic Tk listbox, not a ttk widget.
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    root.option_add("*TCombobox*Listbox.font", "Segoe UI 10")
