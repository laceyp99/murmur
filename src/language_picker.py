"""Searchable Whisper language field for the settings panel."""

from __future__ import annotations

import tkinter as tk

import customtkinter as ctk

from .settings_theme import ACCENT, FIELD, LINE, ON_ACCENT, TEXT

AUTO_DETECT = "Detect automatically"
_VISIBLE_ROWS = 8


def language_names() -> dict[str, str]:
    """Return display names by Whisper code, with automatic detection first."""
    from whisper.tokenizer import LANGUAGES

    names = {code: name.title() for code, name in LANGUAGES.items()}
    return {"": AUTO_DETECT, **dict(sorted(names.items(), key=lambda item: item[1]))}


def find_language(text: str, names: dict[str, str]) -> str | None:
    """Return the code for an exact code or name, or None when unknown."""
    text = text.strip().lower()
    if text in ("", "none"):
        return ""
    return next(
        (code for code, name in names.items() if text in (code, name.lower())), None
    )


def matching_languages(text: str, names: dict[str, str]) -> list[str]:
    """Return matching names, best first: exact code, then prefix, then the rest."""
    text = text.strip().lower()
    matches = [
        (code, name)
        for code, name in names.items()
        if text == code or text in name.lower()
    ]
    matches.sort(
        key=lambda match: (match[0] != text, not match[1].lower().startswith(text))
    )
    return [name for _, name in matches]


class LanguagePicker(ctk.CTkFrame):
    """Text field that filters a list of languages as you type.

    The variable holds a Whisper code, or an empty string for automatic
    detection. Unknown text is stored as typed so Save can reject it.
    """

    def __init__(self, master: tk.Misc, variable: tk.StringVar) -> None:
        super().__init__(master, fg_color="transparent")
        self._variable = variable
        self._names = language_names()
        self._text = tk.StringVar(master=self)
        self._syncing = False
        self._before = ""
        self.grid_columnconfigure(0, weight=1)

        self._entry = ctk.CTkEntry(self, textvariable=self._text)
        self._entry.grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(self, text="▾", width=32, command=self._toggle).grid(
            row=0, column=1, padx=(6, 0)
        )

        self._panel = ctk.CTkFrame(
            self, fg_color=FIELD, border_width=1, border_color=LINE
        )
        self._panel.grid_columnconfigure(0, weight=1)
        # CustomTkinter has no list widget. Keep focus in the entry so typing
        # continues to filter after a click or scroll.
        self._list = tk.Listbox(
            self._panel,
            height=_VISIBLE_ROWS,
            activestyle="none",
            borderwidth=0,
            exportselection=False,
            highlightthickness=0,
            takefocus=False,
        )
        self._list.grid(row=0, column=0, sticky="ew", padx=(10, 0), pady=8)
        scrollbar = ctk.CTkScrollbar(self._panel, height=0, command=self._list.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=8)
        self._list.configure(yscrollcommand=scrollbar.set)

        self._show_value()
        trace = variable.trace_add("write", self._show_value)
        self.bind("<Destroy>", lambda _event: variable.trace_remove("write", trace))
        self._text.trace_add("write", self._on_text)
        self._entry.bind("<Button-1>", lambda _event: self._open())
        self._entry.bind("<Down>", lambda _event: self._move(1))
        self._entry.bind("<Up>", lambda _event: self._move(-1))
        self._entry.bind("<Return>", self._choose)
        self._entry.bind("<Escape>", self._cancel)
        self._entry.bind("<FocusOut>", lambda _event: self._close())
        self._list.bind("<Button-1>", self._on_click)
        self._list.bind("<MouseWheel>", self._on_wheel)
        self.winfo_toplevel().bind("<Button-1>", self._on_window_click, add="+")

    @property
    def _is_open(self) -> bool:
        return bool(self._panel.winfo_manager())

    def _show_value(self, *_args: str) -> None:
        """Show the variable's language name, unless typing just set it."""
        if self._syncing:
            return
        value = self._variable.get()
        code = find_language(value, self._names)
        self._syncing = True
        self._text.set(value if code is None else self._names[code])
        self._syncing = False

    def _on_text(self, *_args: str) -> None:
        if self._syncing:
            return
        text = self._text.get()
        self._open(select=False)
        code = find_language(text, self._names)
        self._syncing = True
        self._variable.set(text.strip() if code is None else code)
        self._syncing = False
        self._fill(matching_languages(text, self._names))

    def _fill(self, names: list[str], selected: str | None = None) -> None:
        self._list.delete(0, "end")
        self._list.insert("end", *names)
        if names:
            self._highlight(names.index(selected) if selected in names else 0)

    def _highlight(self, index: int) -> None:
        self._list.selection_clear(0, "end")
        self._list.selection_set(index)
        self._list.see(index)

    def _open(self, *, select: bool = True) -> None:
        if self._is_open:
            return
        self._before = self._variable.get()
        color = self._apply_appearance_mode
        self._list.configure(
            background=color(FIELD),
            foreground=color(TEXT),
            selectbackground=color(ACCENT),
            selectforeground=color(ON_ACCENT),
            # A negative size is in pixels, which matches CustomTkinter text.
            font=("Segoe UI", -round(self._apply_widget_scaling(13))),
        )
        self._panel.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self._fill(list(self._names.values()), self._text.get())
        if select:
            # Wait for the click to finish placing the cursor.
            self.after_idle(lambda: self._entry.select_range(0, "end"))

    def _close(self) -> None:
        self._panel.grid_remove()

    def _toggle(self) -> None:
        if self._is_open:
            self._close()
        else:
            self._entry.focus_set()
            self._open()

    def _move(self, step: int) -> str:
        if not self._is_open:
            self._open()
        elif selection := self._list.curselection():
            self._highlight(max(0, min(self._list.size() - 1, selection[0] + step)))
        return "break"

    def _choose(self, _event: tk.Event | None = None) -> str:
        if self._is_open and (selection := self._list.curselection()):
            self._pick(self._list.get(selection[0]))
        return "break"

    def _pick(self, name: str) -> None:
        self._variable.set(
            next(code for code, known in self._names.items() if known == name)
        )
        self._entry.icursor("end")
        self._entry.select_clear()
        self._close()

    def _cancel(self, _event: tk.Event) -> str:
        if self._is_open:
            self._variable.set(self._before)
            self._close()
        return "break"

    def _on_click(self, event: tk.Event) -> str:
        if self._list.size():
            self._pick(self._list.get(self._list.nearest(event.y)))
        return "break"

    def _on_wheel(self, event: tk.Event) -> str:
        """Scroll the list without also scrolling the settings tab."""
        self._list.yview_scroll(-3 if event.delta > 0 else 3, "units")
        return "break"

    def _on_window_click(self, event: tk.Event) -> None:
        if not str(event.widget).startswith(f"{self}."):
            self._close()
