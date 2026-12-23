"""
Deprecated compatibility module: the ``change_tz`` code is now ``vobject.cli.tz``.

``change_tz()`` is public API; the other names are kept so existing imports
keep working.  Importing this module raises ``VObjectDeprecationWarning``
when deprecation warnings are on (``vobject.deprecation_warnings()``).
"""

from vobject.cli.tz import change_tz, convert_events, get_arguments
from vobject.cli.tz import legacy_main as main
from vobject.cli.tz import show_timezones, version
from vobject.deprecation import warn_deprecated

warn_deprecated("vobject.change_tz is deprecated; import from vobject.cli.tz instead")

__all__ = ["change_tz", "convert_events", "get_arguments", "main", "show_timezones", "version"]
