"""
The exceptions vobject raises for data it can't read, validate or write.

They can also be imported from ``vobject.base``, where they used to be defined.
"""


class VObjectError(Exception):
    """
    Base class of vobject's exceptions.

    ``msg`` describes the problem.  ``lineNumber`` is the number of the line it
    was found in, and is only set if that's known.
    """

    def __init__(self, msg, lineNumber=None):
        self.msg = msg
        if lineNumber is not None:
            self.lineNumber = lineNumber

    def __str__(self):
        if hasattr(self, "lineNumber"):
            return f"At line {self.lineNumber}: {self.msg}"
        else:
            return repr(self.msg)


class ParseError(VObjectError):
    """
    Data that can't be read.

    ``inputs`` is the stream or string that was being read, or None.
    """

    def __init__(self, msg, line_number=None, *, inputs=None):
        super().__init__(msg, line_number)
        self.inputs = inputs


class ValidateError(VObjectError):
    """An object that doesn't follow its format's rules."""


class NativeError(VObjectError):
    """A native Python value that can't be converted to the text to write."""
