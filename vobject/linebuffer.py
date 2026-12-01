"""Accumulating the physical lines of a folded logical line."""


class LogicalLineBuffer:
    """
    Accumulates the physical lines of one logical line.

    Keeps the pieces in a list and joins them once, and tracks the state
    getLogicalLines() needs (a trailing '=', and whether the text seen so
    far contains "quoted-printable") as each piece is added, so a logical
    line folded over N physical lines costs O(N) rather than O(N^2).
    """

    _QP_MARKER = "quoted-printable"
    # Enough trailing characters to find a marker split across pieces,
    # even after the last character has been dropped.
    _TAIL_LENGTH = 2 * len(_QP_MARKER)

    def __init__(self):
        self._parts = []
        self._tail = ""
        self.length = 0
        self.qp_marker_seen = False

    def write(self, text):
        if not text:
            return
        self._parts.append(text)
        self.length += len(text)
        window = self._tail + text
        if not self.qp_marker_seen and self._QP_MARKER in window.lower():
            self.qp_marker_seen = True
        tail_start = max(0, len(window) - self._TAIL_LENGTH)
        self._tail = window[tail_start:]

    def endswith(self, suffix):
        return self._tail.endswith(suffix)

    def drop_last_char(self):
        self._parts[-1] = self._parts[-1][:-1]
        self._tail = self._tail[:-1]
        self.length -= 1

    def getvalue(self):
        return "".join(self._parts)
