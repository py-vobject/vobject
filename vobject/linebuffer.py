"""Accumulating the physical lines of a folded logical line, as bytes."""

QUOTED_PRINTABLE = "QUOTED-PRINTABLE"

_QUOTE = ord('"')
_COLON = ord(":")


def declaresQuotedPrintable(header):
    """
    Return True if a property header (its name and parameters, up to the
    ``:``) declares quoted-printable: ``ENCODING=QUOTED-PRINTABLE``, in any
    case and possibly in a list, or vCard 2.1's bare ``QUOTED-PRINTABLE``.
    ``header`` may be ``str`` or ``bytes``.
    """
    if isinstance(header, bytes):
        header = header.decode("latin-1")
    for param in header.split(";")[1:]:
        name, equals, values = param.partition("=")
        if not equals:
            if name.strip().upper() == QUOTED_PRINTABLE:
                return True
        elif name.strip().upper() == "ENCODING":
            if any(value.strip().strip('"').upper() == QUOTED_PRINTABLE for value in values.split(",")):
                return True
    return False


class LogicalLineBuffer:  # pylint: disable=too-many-instance-attributes
    """
    Accumulates the physical lines of one logical line, as bytes.

    Keeps the pieces in a list and joins them once, so a logical line
    folded over N physical lines costs O(N) rather than O(N^2).  It also
    finds the end of the property's header (the first ``:`` outside double
    quotes) as bytes arrive, and records whether the header declares
    quoted-printable, so getLogicalLines() only joins quoted-printable soft
    line breaks for properties that use quoted-printable.

    It also records lexical facts for checking later: the line endings of
    its physical lines, and the longest physical line in octets.
    """

    # Enough trailing bytes to see a trailing "=" past added whitespace.
    _TAIL_LENGTH = 32

    def __init__(self):
        self._parts = []
        self._tail = b""
        self.length = 0
        self._header = []
        self._header_length = 0
        self._in_quotes = False
        self.header_complete = False
        self.header_end = None  # offset of the ":" in getvalue()
        self.qp_declared = False
        self.line_endings = set()
        self.longest_line = 0

    def note_physical_line(self, line, ending):
        """Record a physical line's length (octets) and its line ending."""
        self.longest_line = max(self.longest_line, len(line))
        if ending:
            self.line_endings.add(ending)

    def write(self, data):
        if not data:
            return
        if not self.header_complete:
            self._scan_header(data)
        self._parts.append(data)
        self.length += len(data)
        window = self._tail + data
        self._tail = window[max(0, len(window) - self._TAIL_LENGTH) :]

    def _scan_header(self, data):
        for i, byte in enumerate(data):
            if byte == _QUOTE:
                self._in_quotes = not self._in_quotes
            elif byte == _COLON and not self._in_quotes:
                self._header.append(data[:i])
                self.header_complete = True
                self.header_end = self.length + i
                self.qp_declared = declaresQuotedPrintable(b"".join(self._header))
                self._header = []
                return
        self._header.append(data)

    def ends_with_soft_break(self):
        """
        Return True if the value so far ends with a quoted-printable soft
        line break: an "=", possibly followed by spaces or tabs (RFC 2045
        lets transports add trailing whitespace).
        """
        return self.header_complete and self._tail.rstrip(b" \t").endswith(b"=")

    def drop_soft_break(self):
        """Remove a trailing soft line break: the "=" and any whitespace after it."""
        while self._parts:
            last = self._parts[-1]
            stripped = last.rstrip(b" \t")
            if stripped:
                self._parts[-1] = stripped[:-1]
                self.length -= len(last) - len(stripped) + 1
                break
            self._parts.pop()
            self.length -= len(last)
        self._tail = self._tail.rstrip(b" \t")[:-1]

    def getvalue(self):
        return b"".join(self._parts)
