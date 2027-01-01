"""
The exceptions vobject raises for data it can't read, validate or write.

The class says what a program might do about a problem, and ``code`` says what
the problem is:

- ``VObjectError``: the base class of the others, to catch any of them.

  - ``ParseError``: the data can't be read.

    - ``InvalidValueError``: because of one property's value.
    - ``UnsupportedError``: it may be valid, but vobject doesn't read it,
      because it's too complex or could take too long.

  - ``ValidationError``: an object doesn't follow its format's rules.
  - ``SerializationError``: an object can't be written.

    - ``NativeValueError``: because a property's Python value can't be converted.

  - ``RecurrenceError``: a recurrence rule can't be expanded.  This is also a
    ``ValueError``.

Several classes can have the same code: a bad date has ``invalid-date``
whether it's found when reading, validating or writing.  Later versions may add
codes, but don't change what one means:

- Values: ``invalid-date``, ``invalid-duration``, ``invalid-offset`` (a UTC
  offset), ``invalid-rule`` (a recurrence rule), ``invalid-encoding``,
  ``invalid-charset`` (unknown, or it doesn't fit the text), ``invalid-pref``,
  and ``invalid-value`` for any other.
- Structure: ``invalid-line`` (not a property), ``no-components``,
  ``unopened-component``, ``unclosed-component``, ``missing-required`` and
  ``too-many`` (of a property or component), ``too-many-components`` (of an N
  or ADR value), ``conflicting-properties``, ``group-not-allowed``,
  ``member-not-group``, ``invalid-profile``.
- Refused: ``unsupported-rule``, ``too-many-rules``, ``nested-too-deeply``.
- Expanding: ``rule-never-matches``.
- Parameters and text: ``invalid-name``, ``invalid-parameter``,
  ``param-not-ascii``, ``charset-not-allowed``, ``encoding-not-allowed``,
  ``bare-encoding-not-allowed``, ``encoding-conflict``, ``encoding-empty``,
  ``encoding-unknown``, ``line-break-not-allowed``,
  ``line-break-needs-quoted-printable``, ``non-ascii-needs-8bit``,
  ``needs-quoted-printable``.
- ``unknown-timezone`` (it has no name to write), and ``unknown-behavior`` (the
  name given to ``newFromBehavior()``).
- ``error``: an exception created without a code.  vobject's own have one.

A mistake that can only be in the calling code, such as setting ``note_list`` to
something other than a list, raises one of Python's own exceptions instead.

The classes can also be imported from ``vobject`` itself, and from
``vobject.base``, where they used to be defined.  ``ValidateError`` is the deprecated name of ``ValidationError``,
and ``NativeError`` of ``NativeValueError``.
"""

from .deprecation import deprecated_names


class VObjectError(Exception):
    """
    Base class of vobject's exceptions.

    ``msg`` describes the problem, and ``code`` is its kind, for programs: see
    this module's description.  ``property_name`` is the name of the property
    (or component) concerned, or None.  ``lineNumber`` is the number of the
    line it was found in, and is only set if that's known.
    """

    def __init__(self, msg, lineNumber=None, *, code="error", property_name=None):
        self.msg = msg
        self.code = code
        self.property_name = property_name
        if lineNumber is not None:
            self.lineNumber = lineNumber

    def __str__(self):
        if hasattr(self, "lineNumber"):
            return f"At line {self.lineNumber}: {self.msg}"
        else:
            return repr(self.msg)

    def locate(self, line):
        """Fill in the line number and property name from line, unless they're known."""
        number = getattr(line, "lineNumber", None)
        if number is not None and not hasattr(self, "lineNumber"):
            self.lineNumber = number
        if self.property_name is None:
            self.property_name = line.name


class ParseError(VObjectError):
    """
    Data that can't be read.

    ``inputs`` is the stream or string that was being read, or None.
    """

    def __init__(self, msg, line_number=None, *, inputs=None, code="error", property_name=None):
        super().__init__(msg, line_number, code=code, property_name=property_name)
        self.inputs = inputs


class InvalidValueError(ParseError):
    """A property's value that can't be read."""


class UnsupportedError(ParseError):
    """Data that may be valid, but that vobject refuses to read."""


class ValidationError(VObjectError):
    """An object that doesn't follow its format's rules."""


class SerializationError(VObjectError):
    """An object that can't be written."""


class NativeValueError(SerializationError):
    """A native Python value that can't be converted to the text to write."""


class RecurrenceError(VObjectError, ValueError):
    """A recurrence rule that can't be expanded."""


__getattr__ = deprecated_names(__name__, {"NativeError": NativeValueError, "ValidateError": ValidationError})
