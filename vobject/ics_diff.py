"""
Deprecated compatibility module: the ``ics_diff`` code is now ``vobject.cli.diff``.

``diff()`` isn't compatible with the one in vobject 0.9: it returns a list of
``Change`` objects, not pairs of components.  Importing this module raises
``VObjectDeprecationWarning`` when deprecation warnings are on
(``vobject.deprecation_warnings()``).
"""

from vobject.cli.diff import diff
from vobject.cli.diff import legacy_main as main
from vobject.deprecation import warn_deprecated

warn_deprecated("vobject.ics_diff is deprecated; import from vobject.cli.diff instead")

__all__ = ["diff", "main"]
