"""
Compatibility namespace.

The original code addressed every tunable, colour and asset as ``config.<NAME>``.
That surface is preserved exactly: this module re-exports ``settings`` (env-driven
credentials and tunables) and ``constants`` (static tables) under one name, so
migrated code keeps working unchanged while new code can import the specific
module it actually needs.
"""
from __future__ import annotations

from . import constants as _constants
from . import settings as _settings

_SKIP = {"annotations", "os", "sys", "Path", "Final", "TYPE_CHECKING"}

_globals = globals()
for _module in (_settings, _constants):
    for _key, _value in vars(_module).items():
        if not _key.startswith("_") and _key not in _SKIP:
            _globals[_key] = _value

del _globals, _module, _key, _value
