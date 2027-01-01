"""
Deprecation warnings for vobject's old names.

They're off by default in 1.0: turn them on with
``vobject.deprecation_warnings(True)``, or by setting the environment
variable ``VOBJECT_DEPRECATION_WARNINGS=1`` (for CI, without changing
code).  When on, old names raise ``VObjectDeprecationWarning``, which can be
filtered, or made an error with ``-W error::vobject.VObjectDeprecationWarning``.
"""

import os
import warnings


class VObjectDeprecationWarning(DeprecationWarning):
    """An old vobject name was used; the message names its replacement."""


_enabled = os.environ.get("VOBJECT_DEPRECATION_WARNINGS", "") not in ("", "0")


def deprecation_warnings(enabled=True):
    """Turn warnings about vobject's old names on (or off)."""
    global _enabled  # pylint: disable=global-statement
    _enabled = bool(enabled)


def warn_deprecated(message, stacklevel=2):
    """Warn that an old name was used, if deprecation warnings are on."""
    if _enabled:
        warnings.warn(message, VObjectDeprecationWarning, stacklevel=stacklevel + 1)


def deprecated_names(module, replacements):
    """
    Return a ``__getattr__`` for a module, which makes old names available.

    replacements maps each old name to the class or function to use instead.
    Using an old name gives that object, and warns if the warnings are on.
    """

    def module_getattr(name):
        if name not in replacements:
            raise AttributeError(f"module {module!r} has no attribute {name!r}")
        new = replacements[name]
        warn_deprecated(f"{module}.{name} is deprecated; use {new.__module__}.{new.__name__} instead")
        return new

    return module_getattr
