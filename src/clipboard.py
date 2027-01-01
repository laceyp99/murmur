"""Copy transcribed text to the system clipboard."""

import pyperclip

from . import diagnostics


class ClipboardManager:
    def copy(self, text: str) -> bool:
        """Return False for empty text or a failed clipboard write."""
        if not text:
            return False

        try:
            pyperclip.copy(text)
            return True
        except Exception as exc:
            diagnostics.error("Failed to copy to clipboard.", exception=exc)
            return False

    def get_current(self) -> str | None:
        try:
            return pyperclip.paste()
        except Exception as exc:
            diagnostics.warning("Failed to read clipboard.", exception=exc)
            return None

    def clear(self) -> bool:
        try:
            pyperclip.copy("")
            return True
        except Exception as exc:
            diagnostics.warning("Failed to clear clipboard.", exception=exc)
            return False


_clipboard_manager: ClipboardManager | None = None


def get_clipboard_manager() -> ClipboardManager:
    """Get the global clipboard manager instance."""
    global _clipboard_manager
    if _clipboard_manager is None:
        _clipboard_manager = ClipboardManager()
    return _clipboard_manager


def copy_to_clipboard(text: str) -> bool:
    """Return whether the shared clipboard manager copied the text."""
    return get_clipboard_manager().copy(text)
