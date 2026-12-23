"""
Deprecated compatibility module: the ``ics_diff`` code is now ``vobject.cli.diff``.

``diff()`` and ``prettyDiff()`` are public API; the other names are kept so
existing imports keep working.  Importing this module raises
``VObjectDeprecationWarning`` when deprecation warnings are on
(``vobject.deprecation_warnings()``).
"""

from vobject.cli.diff import deleteExtraneous, diff, get_arguments, getSortKey
from vobject.cli.diff import legacy_main as main
from vobject.cli.diff import prettyDiff, sortByUID
from vobject.deprecation import warn_deprecated

warn_deprecated("vobject.ics_diff is deprecated; import from vobject.cli.diff instead")

__all__ = ["deleteExtraneous", "diff", "get_arguments", "getSortKey", "main", "prettyDiff", "sortByUID"]
