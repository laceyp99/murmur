"""Copy transcribed text to the system clipboard."""

import pyperclip

from . import diagnostics


def copy_to_clipboard(text: str) -> bool:
    """Return False for empty text or a failed clipboard write."""
    if not text:
        return False

    try:
        pyperclip.copy(text)
        return True
    except Exception as exc:
        diagnostics.error("Failed to copy to clipboard.", exception=exc)
        return False
