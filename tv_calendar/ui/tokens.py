"""Theme-adaptive colours for inline styles.

Each value is a CSS variable from ``DESIGN_TOKENS_CSS`` (ui/assets_css.py),
which flips with the dark-mode toggle. A component styled with these renders
the same markup in both themes, so its callback does not need to re-run when
the theme changes: the browser recolours it instantly.
"""
from __future__ import annotations

from typing import Final

TEXT: Final[str] = "var(--tvc-text)"
TEXT_MUTED: Final[str] = "var(--tvc-text-2)"
TEXT_FAINT: Final[str] = "var(--tvc-text-3)"
SURFACE: Final[str] = "var(--tvc-surface)"
SURFACE_2: Final[str] = "var(--tvc-surface-2)"
SURFACE_3: Final[str] = "var(--tvc-surface-3)"
BORDER: Final[str] = "var(--tvc-border)"
BORDER_STRONG: Final[str] = "var(--tvc-border-strong)"
ACCENT: Final[str] = "var(--tvc-accent)"
ACCENT_SOLID: Final[str] = "var(--tvc-accent-solid)"
