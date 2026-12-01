"""Accumulating the physical lines of a folded logical line."""

QUOTED_PRINTABLE = "QUOTED-PRINTABLE"


def declaresQuotedPrintable(header):
    """
    Return True if a property header (its name and parameters, up to the
    ``:``) declares quoted-printable: ``ENCODING=QUOTED-PRINTABLE``, in any
    case and possibly in a list, or vCard 2.1's bare ``QUOTED-PRINTABLE``.
    """
    for param in header.split(";")[1:]:
        name, equals, values = param.partition("=")
        if not equals:
            if name.strip().upper() == QUOTED_PRINTABLE:
                return True
        elif name.strip().upper() == "ENCODING":
            if any(value.strip().strip('"').upper() == QUOTED_PRINTABLE for value in values.split(",")):
                return True
    return False


class LogicalLineBuffer:
    """
    Accumulates the physical lines of one logical line.

    Keeps the pieces in a list and joins them once, so a logical line
    folded over N physical lines costs O(N) rather than O(N^2).  It also
    finds the end of the property's header (the first ``:`` outside double
    quotes) as text arrives, and records whether the header declares
    quoted-printable, so getLogicalLines() only joins quoted-printable soft
    line breaks for properties that use quoted-printable.
    """

    # Enough trailing characters to see a trailing "=" past added whitespace.
    _TAIL_LENGTH = 32

    def __init__(self):
        self._parts = []
        self._tail = ""
        self.length = 0
        self._header = []
        self._in_quotes = False
        self.header_complete = False
        self.qp_declared = False

    def write(self, text):
        if not text:
            return
        self._parts.append(text)
        self.length += len(text)
        if not self.header_complete:
            self._scan_header(text)
        window = self._tail + text
        self._tail = window[max(0, len(window) - self._TAIL_LENGTH) :]

    def _scan_header(self, text):
        for i, char in enumerate(text):
            if char == '"':
                self._in_quotes = not self._in_quotes
            elif char == ":" and not self._in_quotes:
                self._header.append(text[:i])
                self.header_complete = True
                self.qp_declared = declaresQuotedPrintable("".join(self._header))
                self._header = []
                return
        self._header.append(text)

    def ends_with_soft_break(self):
        """
        Return True if the value so far ends with a quoted-printable soft
        line break: an "=", possibly followed by spaces or tabs (RFC 2045
        lets transports add trailing whitespace).
        """
        return self.header_complete and self._tail.rstrip(" \t").endswith("=")

    def drop_soft_break(self):
        """Remove a trailing soft line break: the "=" and any whitespace after it."""
        while self._parts:
            last = self._parts[-1]
            stripped = last.rstrip(" \t")
            if stripped:
                self._parts[-1] = stripped[:-1]
                self.length -= len(last) - len(stripped) + 1
                break
            self._parts.pop()
            self.length -= len(last)
        self._tail = self._tail.rstrip(" \t")[:-1]

    def getvalue(self):
        return "".join(self._parts)
