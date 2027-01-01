"""
Time zones defined by a VTIMEZONE.

A lookup asks for the latest onset at or before a time.  Expanding each
observance's RRULE from its DTSTART to answer that costs as much as the rule
asks for: a few hundred bytes with FREQ=SECONDLY describe billions of onsets.
Here a rule can only be yearly, with at most one onset a year, and lookups
search backwards from the time asked about.  Rules that don't fit, and rules
that can never match, are refused when the VTIMEZONE is read.  No time zone
needs them: all rules in the Olsen database are yearly, with one onset a year.

What a VTIMEZONE costs doesn't depend on how many years its rules cover, so
that isn't limited: some programs write a zone's whole history, or leave out
UNTIL.  The number of rules is, but far above what any time zone needs.
"""

import bisect
import calendar
import datetime
import itertools
import re

from .errors import InvalidValueError, ParseError, UnsupportedError

# Most RRULEs in one VTIMEZONE: every lookup evaluates each of them.  The most
# complex zones in the Olsen database need 24, and vobject writes up to 109.
MAX_RULES = 1000
# Most times in a row that a rule may come round without matching: a lookup has
# to step back through them.  A yearly rule for 29 February on a Sunday can miss
# 39 times, from 1888 to 1928.
MAX_MISSES = 40

WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
# The calendar repeats every 400 years, and has 14 kinds of year: leap or not,
# starting on each weekday.  This has a year of the same kind for each of the 400.
_KINDS = {}
SAME_KIND = [_KINDS.setdefault((calendar.isleap(y), calendar.weekday(y, 1, 1)), y) for y in range(2000, 2400)]
FREQUENCIES = ("YEARLY", "MONTHLY", "WEEKLY", "DAILY", "HOURLY", "MINUTELY", "SECONDLY")
# Valid, but not in a yearly rule with one onset a year, or from RFC 7529
OTHER_RULE_PARTS = frozenset(("BYWEEKNO", "RSCALE", "SKIP"))
RULE_PARTS = frozenset(
    "FREQ INTERVAL COUNT UNTIL WKST BYMONTH BYMONTHDAY BYYEARDAY BYDAY BYSETPOS BYHOUR BYMINUTE BYSECOND".split()
)
NUMBER_RE = re.compile(r"[+-]?[0-9]{1,4}$")
ZERO_RE = re.compile(r"[+-]?0+$")
BYDAY_RE = re.compile(r"([+-]?[0-9]{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")
POSITIVE_RE = re.compile(r"0{0,9}([1-9][0-9]{0,19})$")
UNTIL_RE = re.compile(r"([0-9]{8})(?:T([0-9]{6})Z?)?$")

ZERO = datetime.timedelta(0)
DAY = 86400


def to_seconds(dt):
    """Seconds since 0000-12-31, ignoring any tzinfo.  Unlike datetime, can't overflow."""
    return dt.toordinal() * DAY + dt.hour * 3600 + dt.minute * 60 + dt.second


class YearlyRule:  # pylint: disable=too-many-instance-attributes
    """
    An observance's RRULE: yearly, with at most one onset in a year.

    @ivar month: The month, or None to count days from the start of the year.
    @ivar days: Days of the month (or year), negative ones from its end.
    @ivar weekday: 0 (Monday) to 6, or None.
    @ivar nth: With a weekday, which one in the month (or year); 0 for the
        one that falls on one of days.
    """

    def __init__(self, text, start):
        """Parse an RRULE value for an observance with the given naive DTSTART."""
        self.text = text
        self.start = start
        parts = {}
        for part in text.strip().upper().split(";"):
            name, _, value = part.partition("=")
            if name in OTHER_RULE_PARTS:
                raise self._refusal()
            if name in parts or name not in RULE_PARTS or not value:
                raise self._invalid()
            parts[name] = value

        def numbers(name, low, high, most=1):
            """Read a list of integers whose size is between low and high."""
            if name not in parts:
                return []
            values = parts[name].split(",")
            if not all(NUMBER_RE.match(v) and low <= abs(int(v)) <= high for v in values):
                raise self._invalid()
            values = [int(v) for v in values]
            if len(values) > most:
                raise self._refusal()
            return values

        def number(name, low, high, default):
            """Read one integer that isn't negative."""
            value = (numbers(name, low, high) or [default])[0]
            if value is not None and value < 0:
                raise self._invalid()
            return value

        if parts.get("FREQ") not in FREQUENCIES or parts.get("WKST", "MO") not in WEEKDAYS:
            raise self._invalid()
        if parts["FREQ"] != "YEARLY":
            raise self._refusal()
        if ZERO_RE.match(parts.get("BYMONTHDAY", "")):
            # Not valid, but some calendars have it.  dateutil reads it as every
            # day of BYMONTH: only the first of them changes the offset.
            if "BYMONTH" not in parts or {"BYDAY", "BYYEARDAY", "BYSETPOS", "COUNT"} & set(parts):
                raise self._invalid()
            parts["BYMONTHDAY"] = "1"
        # Either has the same effect from 9999 up, as years end there
        self.interval = min(self._read_positive(parts.get("INTERVAL", "1")), datetime.MAXYEAR)
        self.count = self._read_positive(parts["COUNT"]) if "COUNT" in parts else None
        if self.count is not None and self.count > datetime.MAXYEAR:
            self.count = None
        self.month = number("BYMONTH", 1, 12, None)
        self.time = (
            number("BYHOUR", 0, 23, start.hour) * 3600
            + number("BYMINUTE", 0, 59, start.minute) * 60
            + number("BYSECOND", 0, 59, start.second)
        )
        monthdays = numbers("BYMONTHDAY", 1, 31, 7)
        yeardays = numbers("BYYEARDAY", 1, 366, 7)
        setpos = (numbers("BYSETPOS", 1, 366) or [0])[0]
        self._set_days(parts.get("BYDAY"), monthdays, yeardays, setpos)
        self._check_matches()
        self.until = self._read_until(parts["UNTIL"]) if "UNTIL" in parts else None

    def _refusal(self):
        """The error for a rule that's valid, but not one a time zone would use."""
        return UnsupportedError(
            f"Unsupported RRULE in a VTIMEZONE: {self.text[:80]}", code="unsupported-rule", property_name="RRULE"
        )

    def _invalid(self):
        return InvalidValueError(
            f"Invalid RRULE in a VTIMEZONE: {self.text[:80]}", code="invalid-rule", property_name="RRULE"
        )

    def _set_days(self, byday, monthdays, yeardays, setpos):
        self.weekday, self.nth = None, 0
        if byday:
            matches = [BYDAY_RE.match(day) for day in byday.split(",")]
            if not all(matches) or any(m.group(1) and not 0 < abs(int(m.group(1))) <= 53 for m in matches):
                raise self._invalid()
            if len(matches) > 1:
                raise self._refusal()
            self.weekday = WEEKDAYS.index(matches[0].group(2))
            self.nth = int(matches[0].group(1) or 0)
            if self.month and abs(self.nth) > 5:
                raise self._refusal()
        if setpos:
            # BYDAY=SU;BYSETPOS=-1 is another way to write BYDAY=-1SU
            if self.weekday is None or self.nth or not self.month or monthdays or abs(setpos) > 5:
                raise self._refusal()
            self.nth = setpos
        self.days = monthdays or yeardays
        if yeardays and (monthdays or self.month):
            raise self._refusal()
        if self.nth:
            if self.days:
                raise self._refusal()
            return
        if self.weekday is None:
            if not self.days:
                self.days = [self.start.day]
                self.month = self.month or self.start.month
            if len(self.days) > 1:
                raise self._refusal()
        # Days whose weekdays differ, so that only one can be the weekday
        elif not self.days or len({d % 7 for d in self.days}) != len(self.days) or min(self.days) < 0 < max(self.days):
            raise self._refusal()
        if monthdays and not self.month:
            raise self._refusal()
        if not yeardays and any(abs(d) > MONTH_DAYS[self.month - 1] for d in self.days):
            raise self._refusal()

    def _check_matches(self):
        """Refuse a rule that never matches, or misses too many times in a row."""
        matching = {year for year in _KINDS.values() if self.onset(year) is not None}
        if len(matching) == len(_KINDS):
            return
        misses = 0
        for i in range(400 + MAX_MISSES):
            if SAME_KIND[(self.start.year + i * self.interval) % 400] in matching:
                misses = 0
            else:
                misses += 1
                if misses > MAX_MISSES:
                    raise self._refusal()

    def _read_positive(self, value):
        match = POSITIVE_RE.match(value)
        if not match:
            raise self._invalid()
        return int(match.group(1))

    def _read_until(self, value):
        match = UNTIL_RE.match(value)
        if not match:
            raise self._invalid()
        try:
            return to_seconds(datetime.datetime.strptime(match.group(1) + (match.group(2) or "000000"), "%Y%m%d%H%M%S"))
        except ValueError as e:
            raise self._invalid() from e

    def onset(self, year):
        """Return this year's onset in seconds, or None.  Ignores DTSTART, COUNT and UNTIL."""
        if self.month:
            first = datetime.date(year, self.month, 1).toordinal()
            length = calendar.monthrange(year, self.month)[1]
        else:
            first = datetime.date(year, 1, 1).toordinal()
            length = 366 if calendar.isleap(year) else 365
        if self.nth > 0:
            # date.toordinal() % 7 is 1 for a Monday
            index = (self.weekday + 1 - first) % 7 + 7 * (self.nth - 1)
        elif self.nth < 0:
            last = first + length - 1
            index = length - 1 - (last - self.weekday - 1) % 7 + 7 * (self.nth + 1)
        else:
            for day in self.days:
                index = day - 1 if day > 0 else length + day
                if 0 <= index < length and self.weekday in (None, (first + index - 1) % 7):
                    break
            else:
                return None
        if not 0 <= index < length:
            return None
        return (first + index) * DAY + self.time

    def before(self, seconds):
        """Return the latest onset at or before a time, or None.  All times are in seconds."""
        if self.count is not None:
            self._resolve_count()
        if self.until is not None:
            seconds = min(seconds, self.until)
        first = to_seconds(self.start)
        if seconds < first:
            return None
        ordinal = min(seconds // DAY, datetime.date.max.toordinal())
        year = datetime.date.fromordinal(ordinal).year
        year -= (year - self.start.year) % self.interval
        while year >= self.start.year:
            onset = self.onset(year)
            if onset is not None and onset <= seconds:
                return onset if onset >= first else None
            year -= self.interval
        return None

    def _resolve_count(self):
        """Replace COUNT with the UNTIL that has the same effect."""
        first, left, year = to_seconds(self.start), self.count, self.start.year
        self.count = None
        onset = self.onset(year)
        if onset is not None and onset < first:
            left += 1  # this one is before DTSTART, so isn't counted
        if left > 400:
            # The calendar repeats every 400 years: skip whole cycles
            cycle = sum(self.onset(2000 + (year + i * self.interval) % 400) is not None for i in range(400))
            year += (left - 1) // cycle * 400 * self.interval
            left = (left - 1) % cycle + 1
        for year in range(year, datetime.MAXYEAR + 1, self.interval):
            onset = self.onset(year)
            if onset is not None:
                left -= 1
                if not left:
                    self.until = onset if self.until is None else min(onset, self.until)
                    break


class Observance:
    """A STANDARD or DAYLIGHT component: the offsets and name in use from each of its onsets."""

    def __init__(self, isdst, start, offsetfrom, offsetto, name=None, rules=(), rdates=()):
        self.isdst = isdst
        self.offsetfrom = offsetfrom
        self.offsetto = offsetto
        self.name = name
        self.rules = list(rules)
        self.dates = [to_seconds(start)] + [to_seconds(d) for d in rdates]

    @property
    def change(self):
        return self.offsetto - self.offsetfrom


class VTimezoneInfo(datetime.tzinfo):
    """The tzinfo of a VTIMEZONE component."""

    def __init__(self, tzid, observances):
        super().__init__()
        self.tzid = tzid
        self._observances = tuple(observances)
        if not self._observances:
            raise ParseError("A VTIMEZONE needs a STANDARD or DAYLIGHT component", code="missing-required")
        if sum(len(o.rules) for o in self._observances) > MAX_RULES:
            raise UnsupportedError(
                f"A VTIMEZONE may not have more than {MAX_RULES} RRULEs", code="too-many-rules", property_name="RRULE"
            )
        # RFC 5545 doesn't say what applies before the first onset
        self._first = next((o for o in self._observances if not o.isdst), self._observances[0])
        # How far each observance's onsets move, in seconds, to compare them with:
        # a local time; the second occurrence (fold=1) of a repeated one, which
        # is after the clock went back; and UTC
        self._wall = self._index([0 for _ in self._observances])
        self._folded = self._index([min(self._seconds(o.change), 0) for o in self._observances])
        self._utc = self._index([-self._seconds(o.offsetfrom) for o in self._observances], rank_shifted=True)

    @staticmethod
    def _seconds(delta):
        return delta.days * DAY + delta.seconds

    def _index(self, shifts, rank_shifted=False):
        """
        Prepare to find the latest onset, with each observance's onsets shifted.

        The latest is the one with the highest rank: its local time, or its
        shifted time if rank_shifted.  When those are equal, the observance
        that comes first in the VTIMEZONE wins.

        Fixed onsets go in one sorted list, for bisect, with the highest rank
        so far for each; rules are kept aside.
        """
        dates, rules = [], []
        for order, (observance, shift) in enumerate(zip(self._observances, shifts)):
            rank_shift = shift if rank_shifted else 0
            dates.extend((date + shift, (date + rank_shift, -order)) for date in observance.dates)
            rules.extend((rule, shift, rank_shift, -order) for rule in observance.rules)
        dates.sort()
        return [when for when, _ in dates], list(itertools.accumulate((rank for _, rank in dates), max)), rules

    def _find(self, seconds, index):
        """Return the observance in use at a time, given in seconds."""
        dates, ranks, rules = index
        position = bisect.bisect_right(dates, seconds)
        latest = ranks[position - 1] if position else None
        for rule, shift, rank_shift, order in rules:
            onset = rule.before(seconds - shift)
            if onset is not None and (latest is None or (onset + rank_shift, order) > latest):
                latest = (onset + rank_shift, order)
        return self._first if latest is None else self._observances[-latest[1]]

    def _find_local(self, dt):
        return self._find(to_seconds(dt), self._folded if dt.fold else self._wall)

    def utcoffset(self, dt):
        return None if dt is None else self._find_local(dt).offsetto

    def dst(self, dt):
        if dt is None:
            return None
        observance = self._find_local(dt)
        return observance.change if observance.isdst else ZERO

    def tzname(self, dt):
        return None if dt is None else self._find_local(dt).name

    def fromutc(self, dt):
        if dt.tzinfo is not self:
            raise ValueError("fromutc: dt.tzinfo is not self")
        offset = self._find(to_seconds(dt), self._utc).offsetto
        local = (dt + offset).replace(fold=0)
        actual = local.utcoffset()
        if actual == offset:
            return local
        # Usually a repeated time.  If not, an observance's TZOFFSETFROM isn't
        # the offset in use before it: prefer a time that means the same instant.
        other = (dt + actual).replace(fold=0)
        for candidate, expected in (local.replace(fold=1), offset), (other, actual), (other.replace(fold=1), actual):
            if candidate.utcoffset() == expected:
                return candidate
        return local

    def __repr__(self):
        return f"<VTimezoneInfo {self.tzid!r}>"

    def __reduce__(self):
        return type(self), (self.tzid, self._observances)
