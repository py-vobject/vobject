"""Typed values for vCard 4.0 (RFC 6350) property values.

Each class is a ``str`` subclass holding a property value's text, plus
read-only attributes for its parts.  So a value compares, hashes and
serializes like the string it replaces, and ``str(Cls(text)) == text``
always holds.

The text is Unicode, as it is after line reading: unfolded, with any
transfer encoding removed and the bytes decoded using the property's
character set.  Nothing at the value level has been done to it: backslash
escapes are still there (for structured values such as GENDER, the parts'
attributes are unescaped) and it hasn't been split on ``,`` or ``;``.  A
``Uri`` keeps its percent-encoding as written; ``Uri.data`` gives the raw
bytes of a ``data:`` URI, leaving any ``charset=`` in it to the caller.

Classes that can be built from parts have a constructor classmethod
(``Uri.from_data``, ``DateAndOrTime.from_python``, ``Gender.make``, ...).

The vCard 3.0 and 4.0 behaviors give read values these classes according
to each property's value type (its VALUE parameter, else the property's
default); a value that doesn't parse is left as a plain ``str``.
"""

import base64
import binascii
import datetime
import re
from urllib.parse import quote_from_bytes, unquote_to_bytes

__all__ = ["Uri", "LanguageTag", "UtcOffset", "DateAndOrTime", "Timestamp", "Gender", "ClientPidMap", "Geo"]


class _Value(str):
    """Base class: a ``str`` with parsed parts stored as attributes."""

    def __new__(cls, text):
        if not isinstance(text, str):
            raise TypeError(f"{cls.__name__} needs a str, not {type(text).__name__}")
        self = super().__new__(cls, text)
        self._parse()
        return self

    def _parse(self):
        """Set the parsed attributes; raise ValueError if ``self`` is invalid."""

    def __repr__(self):
        return f"{type(self).__name__}({str.__repr__(self)})"


# ------------------------------------------------------------------ text helpers


def _split_unescaped(text, sep):
    """Split ``text`` on ``sep`` characters that aren't backslash-escaped."""
    parts, current, i = [], [], 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            current.append(text[i : i + 2])
            i += 2
            continue
        if char == sep:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
        i += 1
    parts.append("".join(current))
    return parts


def _unescape_text(text):
    """Undo RFC 6350 section 3.4 escaping (``\\\\``, ``\\;``, ``\\,``, ``\\n``)."""
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), text)


def _escape_text(text):
    """Apply RFC 6350 section 3.4 escaping to a structured-value component."""
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


# --------------------------------------------------------------------------- URI

_SCHEME_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")


class Uri(_Value):
    """A URI value (RFC 3986), with ``data:`` URIs (RFC 2397) decoded on request.

    ``scheme`` is the lower-cased scheme, or None if the text has none.  For
    ``data:`` URIs, ``media_type`` is the lower-cased ``type/subtype``
    (``text/plain`` when omitted), ``media_type_params`` the rest of the
    media type as written, and ``data`` the decoded bytes; for other URIs all
    three are None.  An invalid ``data:`` URI raises ValueError on ``data``.
    """

    def _parse(self):
        match = _SCHEME_RE.match(self)
        self.scheme = match.group(1).lower() if match else None
        self.media_type = self.media_type_params = None
        self._is_base64 = False
        if self.scheme == "data":
            header = self[len("data:") :].partition(",")[0]
            parts = header.split(";")
            self._is_base64 = len(parts) > 1 and parts[-1].lower() == "base64"
            if self._is_base64:
                parts = parts[:-1]
            self.media_type = parts[0].strip().lower() or "text/plain"
            self.media_type_params = ";".join(parts[1:])

    @property
    def data(self):
        """The decoded bytes of a ``data:`` URI, or None for other URIs."""
        if self.scheme != "data":
            return None
        _, comma, payload = self[len("data:") :].partition(",")
        if not comma:
            raise ValueError(f"data: URI has no ',' before its data: {self[:40]!r}")
        if self._is_base64:
            try:
                return base64.b64decode(unquote_to_bytes(payload), validate=True)
            except binascii.Error as ex:
                raise ValueError(f"invalid base64 in data: URI: {ex}") from ex
        return unquote_to_bytes(payload)

    @classmethod
    def from_data(cls, data, media_type="application/octet-stream"):
        """Build a base64 ``data:`` URI holding ``data`` (bytes)."""
        return cls(f"data:{media_type};base64,{base64.b64encode(bytes(data)).decode('ascii')}")

    @classmethod
    def from_text_data(cls, data, media_type="text/plain"):
        """Build a percent-encoded (not base64) ``data:`` URI holding ``data`` (bytes)."""
        return cls(f"data:{media_type},{quote_from_bytes(bytes(data), safe='')}")


# ------------------------------------------------------------------ language tag

_LANGUAGE_TAG_RE = re.compile(r"[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*\Z")


class LanguageTag(_Value):
    """A language tag (RFC 5646), e.g. ``en``, ``fr-CA``, ``zh-Hant-TW``.

    Only the general shape is checked (subtags of 1-8 letters or digits).
    ``subtags`` is the tuple of subtags as written; ``primary`` is the first,
    lower-cased.
    """

    def _parse(self):
        if not _LANGUAGE_TAG_RE.match(self):
            raise ValueError(f"not a language tag: {str(self)!r}")
        self.subtags = tuple(self.split("-"))
        self.primary = self.subtags[0].lower()


# -------------------------------------------------------------------- UTC offset

_UTC_OFFSET_RE = re.compile(r"([+-])(\d{2})(?::?(\d{2}))?\Z")


def _offset_parts(text):
    """Return a timedelta for ``+hh[[:]mm]``/``-hh[[:]mm]``, or None if it isn't one."""
    match = _UTC_OFFSET_RE.match(text)
    if not match:
        return None
    sign, hours, minutes = match.group(1), int(match.group(2)), int(match.group(3) or 0)
    if hours > 23 or minutes > 59:
        return None
    offset = datetime.timedelta(hours=hours, minutes=minutes)
    return -offset if sign == "-" else offset


def _format_offset(offset):
    if offset is None:
        return ""
    if offset == datetime.timedelta(0):
        return "Z"
    sign = "-" if offset < datetime.timedelta(0) else "+"
    minutes = abs(offset) // datetime.timedelta(minutes=1)
    return f"{sign}{minutes // 60:02d}{minutes % 60:02d}"


class UtcOffset(_Value):
    """A UTC offset, ``+hh``, ``-hhmm`` or (as in vCard 3.0) ``-hh:mm``.

    ``offset`` is the offset as a ``datetime.timedelta``.
    """

    def _parse(self):
        offset = _offset_parts(self)
        if offset is None:
            raise ValueError(f"not a UTC offset: {str(self)!r}")
        self.offset = offset

    @classmethod
    def from_timedelta(cls, offset):
        """Build ``+hhmm``/``-hhmm`` from a timedelta (whole minutes; UTC is ``+0000``)."""
        if offset % datetime.timedelta(minutes=1) or abs(offset) >= datetime.timedelta(days=1):
            raise ValueError(f"UTC offset must be whole minutes under a day: {offset!r}")
        text = _format_offset(offset)
        return cls("+0000" if text == "Z" else text)


# -------------------------------------------------------------- date and/or time

# RFC 6350 section 4.3 basic format, plus the ISO 8601 extended forms
# (``1963-09-21``, ``--09-21``, ``14:30:00``) that vCard 3.0 data uses.
_DATE_FORMS = [
    (r"(?P<year>\d{4})(?P<month>\d{2})(?P<day>\d{2})", True),
    (r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})", True),
    (r"(?P<year>\d{4})-(?P<month>\d{2})", False),
    (r"(?P<year>\d{4})", False),
    (r"--(?P<month>\d{2})(?P<day>\d{2})", True),
    (r"--(?P<month>\d{2})-(?P<day>\d{2})", True),
    (r"--(?P<month>\d{2})", False),
    (r"---(?P<day>\d{2})", True),
]
_ZONE = r"(?P<zone>Z|[+-]\d{2}(?::?\d{2})?)?"
_TIME_FORMS = [
    (r"(?P<hour>\d{2})(?:(?P<minute>\d{2})(?P<second>\d{2})?)?", True),
    (r"(?P<hour>\d{2}):(?P<minute>\d{2})(?::(?P<second>\d{2}))?", True),
    (r"-(?P<minute>\d{2})(?P<second>\d{2})?", False),
    (r"--(?P<second>\d{2})", False),
]
# (regex, usable in a date-time): date-noreduc and time-notrunc only.
_DATE_RES = [(re.compile(pattern + r"\Z"), noreduc) for pattern, noreduc in _DATE_FORMS]
_TIME_RES = [(re.compile(pattern + _ZONE + r"\Z"), notrunc) for pattern, notrunc in _TIME_FORMS]
_FIELDS = ("year", "month", "day", "hour", "minute", "second")
_LIMITS = {"month": (1, 12), "day": (1, 31), "hour": (0, 23), "minute": (0, 59), "second": (0, 60)}


def _match_any(regexes, text, need_full):
    for regex, full in regexes:
        match = regex.match(text)
        if match and (full or not need_full):
            return match.groupdict()
    return None


def _format_date(value):
    return f"{value.year:04d}{value.month:02d}{value.day:02d}"


class DateAndOrTime(_Value):
    """A vCard 4.0 ``date-and-or-time`` value (RFC 6350 section 4.3.4).

    Covers a date (``19850412``, ``1985-04``, ``1985``, ``--0412``, ``---12``),
    a time (``T102200``, ``T1022``, ``T10``, ``T-2200``, ``T--00``, with an
    optional ``Z`` or ``+hh[mm]`` zone), or both (``19961022T140000-0500``).
    The ISO 8601 extended forms used by vCard 3.0 (``1963-09-21``,
    ``1963-09-21T14:30:00Z``) are accepted too.

    ``year``, ``month``, ``day``, ``hour``, ``minute`` and ``second`` are
    ints, or None where the value leaves them out.  ``utc_offset`` is a
    timedelta (zero for ``Z``) or None when no zone is given.
    """

    def _parse(self):
        date_text, has_t, time_text = self.partition("T")
        is_date_time = bool(date_text and has_t)
        parts = {}
        if date_text:
            date_parts = _match_any(_DATE_RES, date_text, need_full=is_date_time)
            if date_parts is None:
                raise ValueError(f"not a date-and-or-time: {str(self)!r}")
            parts.update(date_parts)
        elif not has_t:
            raise ValueError("empty date-and-or-time")
        zone = None
        if has_t:
            time_parts = _match_any(_TIME_RES, time_text, need_full=is_date_time)
            if time_parts is None:
                raise ValueError(f"not a date-and-or-time: {str(self)!r}")
            zone = time_parts.pop("zone")
            parts.update(time_parts)
        fields = {}
        for name in _FIELDS:
            value = None if parts.get(name) is None else int(parts[name])
            if value is not None and name in _LIMITS and not _LIMITS[name][0] <= value <= _LIMITS[name][1]:
                raise ValueError(f"{name} out of range in {str(self)!r}")
            fields[name] = value
        self.year, self.month, self.day = fields["year"], fields["month"], fields["day"]
        self.hour, self.minute, self.second = fields["hour"], fields["minute"], fields["second"]
        if None not in (self.year, self.month, self.day):
            try:
                datetime.date(self.year, self.month, self.day)
            except ValueError as ex:
                raise ValueError(f"invalid date {str(self)!r}: {ex}") from ex
        if zone is None:
            self.utc_offset = None
        elif zone == "Z":
            self.utc_offset = datetime.timedelta(0)
        else:
            self.utc_offset = _offset_parts(zone)
            if self.utc_offset is None:
                raise ValueError(f"invalid zone in {str(self)!r}")

    @property
    def has_date(self):
        return any(getattr(self, name) is not None for name in _FIELDS[:3])

    @property
    def has_time(self):
        return any(getattr(self, name) is not None for name in _FIELDS[3:])

    def to_python(self):
        """Return a ``date``, ``time`` or ``datetime``, or None if the value is partial.

        A date needs year, month and day; a time needs at least the hour
        (missing minutes and seconds count as zero).  A zone becomes a fixed
        ``datetime.timezone``; a leap second (60) gives None.
        """
        full_date = None not in (self.year, self.month, self.day)
        if self.has_date and not full_date:
            return None
        if self.has_time and (self.hour is None or self.second == 60):
            return None
        tzinfo = None if self.utc_offset is None else datetime.timezone(self.utc_offset)
        time = datetime.time(self.hour, self.minute or 0, self.second or 0, tzinfo=tzinfo) if self.has_time else None
        if full_date and time is not None:
            return datetime.datetime.combine(datetime.date(self.year, self.month, self.day), time)
        if full_date:
            return datetime.date(self.year, self.month, self.day)
        return time

    @classmethod
    def from_python(cls, value):
        """Build the RFC 6350 basic form of a ``date``, ``time`` or ``datetime``.

        Microseconds are dropped; an aware value gets ``Z`` or ``+hhmm``.
        """
        # Not strftime("%Y"): before Python 3.14 it doesn't zero-pad years
        # before 1000 on some platforms (glibc writes 999, not 0999).
        if isinstance(value, datetime.datetime):
            return cls(_format_date(value) + value.strftime("T%H%M%S") + _format_offset(value.utcoffset()))
        if isinstance(value, datetime.date):
            return cls(_format_date(value))
        if isinstance(value, datetime.time):
            return cls(value.strftime("T%H%M%S") + _format_offset(value.utcoffset()))
        raise TypeError(f"needs a date, time or datetime, not {type(value).__name__}")


# ------------------------------------------------------------------------ GENDER

_SEXES = ("", "M", "F", "O", "N", "U")


class Timestamp(DateAndOrTime):
    """A vCard 4.0 ``timestamp`` (RFC 6350 section 4.3.5), as in REV.

    A date-and-or-time with a complete date and at least hours and
    minutes, e.g. ``19961022T140000Z``; ``to_python()`` always gives a
    ``datetime``.  The extended form (``1995-10-31T22:27:10Z``) is accepted
    too.
    """

    def _parse(self):
        super()._parse()
        if None in (self.year, self.month, self.day, self.hour, self.minute):
            raise ValueError(f"not a timestamp: {str(self)!r}")


class Gender(_Value):
    """A GENDER value (RFC 6350 section 6.2.7): ``sex[;identity]``.

    ``sex`` is the first component as written (``M``, ``F``, ``O``, ``N``,
    ``U`` or empty; other text is kept, not rejected).  ``identity`` is the
    unescaped free-text identity, or None when there's no ``;`` at all, so
    ``GENDER:M`` and ``GENDER:M;`` stay distinct.
    """

    def _parse(self):
        parts = _split_unescaped(self, ";")
        self.sex = _unescape_text(parts[0])
        self.identity = _unescape_text(";".join(parts[1:])) if len(parts) > 1 else None

    @classmethod
    def make(cls, sex="", identity=None):
        """Build a GENDER value; ``sex`` must be one of M, F, O, N, U or empty."""
        sex = sex.upper()
        if sex not in _SEXES:
            raise ValueError(f"sex must be one of M, F, O, N, U or empty, not {sex!r}")
        return cls(sex if identity is None else f"{sex};{_escape_text(identity)}")


# ------------------------------------------------------------------ CLIENTPIDMAP


class ClientPidMap(_Value):
    """A CLIENTPIDMAP value (RFC 6350 section 6.7.7): ``source-id;uri``.

    ``source_id`` is the positive integer, ``uri`` a ``Uri``.
    """

    def _parse(self):
        source_id, semicolon, uri = self.partition(";")
        if not semicolon or not source_id.isdigit() or int(source_id) < 1 or not uri:
            raise ValueError(f"not a CLIENTPIDMAP value: {str(self)!r}")
        self.source_id = int(source_id)
        self.uri = Uri(uri)

    @classmethod
    def make(cls, source_id, uri):
        return cls(f"{int(source_id)};{uri}")


# --------------------------------------------------------------------------- GEO

_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_GEO_URI_RE = re.compile(rf"geo:({_NUMBER}),({_NUMBER})(?:,({_NUMBER}))?(;.*)?\Z", re.IGNORECASE)
_GEO_30_RE = re.compile(rf"\s*({_NUMBER})\s*[;,]\s*({_NUMBER})\s*\Z")


class Geo(_Value):
    """A GEO value: a ``geo:`` URI (RFC 5870, vCard 4.0), ``lat;lon`` (vCard 3.0) or ``lat,lon`` (2.1).

    ``latitude``, ``longitude`` and ``altitude`` (None if absent) are
    floats; ``is_uri`` says which form was written.  ``uri`` is the value as
    a ``Uri`` for the 4.0 form, None for the 3.0 form.
    """

    def _parse(self):
        match = _GEO_URI_RE.match(self)
        self.is_uri = bool(match)
        if not match:
            match = _GEO_30_RE.match(self)
            if not match:
                raise ValueError(f"not a GEO value: {str(self)!r}")
        groups = match.groups() + (None,) * (3 - len(match.groups()))
        self.latitude, self.longitude = float(groups[0]), float(groups[1])
        self.altitude = float(groups[2]) if self.is_uri and groups[2] is not None else None
        if not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise ValueError(f"GEO coordinates out of range: {str(self)!r}")
        self.uri = Uri(self) if self.is_uri else None

    @classmethod
    def from_coordinates(cls, latitude, longitude, version="4.0"):
        """Build the ``geo:lat,lon`` form, ``lat;lon`` for version "3.0" or ``lat,lon`` for "2.1"."""
        if version == "4.0":
            return cls(f"geo:{latitude},{longitude}")
        if version == "3.0":
            return cls(f"{latitude};{longitude}")
        if version == "2.1":
            return cls(f"{latitude},{longitude}")
        raise ValueError(f"unknown vCard version {version!r}")
