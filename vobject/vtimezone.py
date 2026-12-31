"""
The onsets of a VTIMEZONE's observances.

To find an offset, dateutil's tzical asks each observance for its latest onset
at or before a time, and steps through all of them from DTSTART to answer: a
few hundred bytes with FREQ=SECONDLY describe billions of onsets.  Here a rule
can only be yearly, with at most one onset a year, and the search goes
backwards from the time asked about.  Rules that don't fit, and rules that can
never match, are refused when the VTIMEZONE is read.  No time zone needs them:
all rules in the Olsen database are yearly, with one onset a year.

What a VTIMEZONE costs doesn't depend on how many years its rules cover, so
that isn't limited: some programs write a zone's whole history, or leave out
UNTIL.  The number of rules is, but far above what any time zone needs.
"""

import bisect
import calendar
import datetime
import heapq
import re

from dateutil import rrule

from .base import ParseError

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
RULE_PARTS = frozenset(
    "FREQ INTERVAL COUNT UNTIL WKST BYMONTH BYMONTHDAY BYYEARDAY BYDAY BYSETPOS BYHOUR BYMINUTE BYSECOND".split()
)
NUMBER_RE = re.compile(r"[+-]?[0-9]{1,4}$")
ZERO_RE = re.compile(r"[+-]?0+$")
BYDAY_RE = re.compile(r"([+-]?[0-9]{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")
POSITIVE_RE = re.compile(r"0{0,9}([1-9][0-9]{0,19})$")
UNTIL_RE = re.compile(r"([0-9]{8})(?:T([0-9]{6})Z?)?$")

DAY = 86400
DTSTART_RE = re.compile(r"([0-9]{8})(T|$)")


def to_seconds(dt):
    """Seconds since 0000-12-31, ignoring any tzinfo.  Unlike datetime, can't overflow."""
    return dt.toordinal() * DAY + dt.hour * 3600 + dt.minute * 60 + dt.second


def from_seconds(seconds):
    """Return the naive datetime that to_seconds() was given, without microseconds."""
    days, seconds = divmod(seconds, DAY)
    return datetime.datetime.fromordinal(days) + datetime.timedelta(seconds=seconds)


class YearlyRule(object):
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
            if name in parts or name not in RULE_PARTS or not value:
                raise self._refusal()
            parts[name] = value

        def numbers(name, low, high, most=1):
            """Read a list of integers whose size is between low and high."""
            if name not in parts:
                return []
            values = parts[name].split(",")
            if len(values) > most or not all(NUMBER_RE.match(v) for v in values):
                raise self._refusal()
            values = [int(v) for v in values]
            if not all(low <= abs(v) <= high for v in values):
                raise self._refusal()
            return values

        def number(name, low, high, default):
            """Read one integer that isn't negative."""
            value = (numbers(name, low, high) or [default])[0]
            if value is not None and value < 0:
                raise self._refusal()
            return value

        if parts.get("FREQ") != "YEARLY" or parts.get("WKST", "MO") not in WEEKDAYS:
            raise self._refusal()
        if ZERO_RE.match(parts.get("BYMONTHDAY", "")):
            # Not valid, but some calendars have it.  dateutil reads it as every
            # day of BYMONTH: only the first of them changes the offset.
            if "BYMONTH" not in parts or {"BYDAY", "BYYEARDAY", "BYSETPOS", "COUNT"} & set(parts):
                raise self._refusal()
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
        setpos = (numbers("BYSETPOS", 1, 5) or [0])[0]
        self._set_days(parts.get("BYDAY"), monthdays, yeardays, setpos)
        self._check_matches()
        self.until = self._read_until(parts["UNTIL"]) if "UNTIL" in parts else None

    def _refusal(self):
        return ParseError("Unsupported RRULE in a VTIMEZONE: {0}".format(self.text[:80]))

    def _set_days(self, byday, monthdays, yeardays, setpos):
        self.weekday, self.nth = None, 0
        if byday:
            match = BYDAY_RE.match(byday)
            if not match:
                raise self._refusal()
            self.weekday = WEEKDAYS.index(match.group(2))
            self.nth = int(match.group(1) or 0)
            if match.group(1) and not 0 < abs(self.nth) <= (5 if self.month else 53):
                raise self._refusal()
        if setpos:
            # BYDAY=SU;BYSETPOS=-1 is another way to write BYDAY=-1SU
            if self.weekday is None or self.nth or not self.month or monthdays:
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
        elif not self.days or len(set(d % 7 for d in self.days)) != len(self.days) or min(self.days) < 0 < max(self.days):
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
            raise self._refusal()
        return int(match.group(1))

    def _read_until(self, value):
        match = UNTIL_RE.match(value)
        if not match:
            raise self._refusal()
        try:
            return to_seconds(datetime.datetime.strptime(match.group(1) + (match.group(2) or "000000"), "%Y%m%d%H%M%S"))
        except ValueError:
            raise self._refusal()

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

    def onsets(self):
        """Yield every onset from DTSTART on, in seconds."""
        if self.count is not None:
            self._resolve_count()
        first = to_seconds(self.start)
        for year in range(self.start.year, datetime.MAXYEAR + 1, self.interval):
            onset = self.onset(year)
            if onset is None or onset < first:
                continue
            if self.until is not None and onset > self.until:
                break
            yield onset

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


class Onsets(rrule.rrulebase):
    """
    An observance's onsets.  This replaces the rruleset that tzical made.

    Its tzinfo only uses before().  Everything else a rruleset can do, such as
    iterating over it or between(), comes from dateutil's base class and
    _iter(): other code may look at a VTIMEZONE's onsets, as Radicale does.
    """

    def __init__(self, rules, dates):
        super(Onsets, self).__init__()
        self.rules = rules
        self.dates = sorted(dates)

    def _iter(self):
        """Yield every onset once, in order, as naive datetimes."""
        previous = None
        for onset in heapq.merge(self.dates, *[rule.onsets() for rule in self.rules]):
            if onset != previous:
                yield from_seconds(onset)
            previous = onset

    def before(self, dt, inc=False):
        """Return the latest onset before a naive datetime, or also at it if inc is True."""
        seconds = to_seconds(dt)
        if not inc and not dt.microsecond:
            seconds -= 1
        found = [rule.before(seconds) for rule in self.rules]
        position = bisect.bisect_right(self.dates, seconds)
        if position:
            found.append(self.dates[position - 1])
        found = [onset for onset in found if onset is not None]
        if not found:
            return None
        return from_seconds(max(found))


def readRules(text):
    """
    Return the RRULE values of each observance in a VTIMEZONE, as a list of lists.

    Raise ParseError if one is unsuitable, or there are too many.  This comes before tzical reads
    them, as even creating a dateutil rule can use much memory.

    text is what tzical is about to read, not the component's own lines: a
    decoded value can contain line breaks, and so further properties.  It is
    split and unfolded here as tzical does it.
    """
    lines = []
    for line in text.splitlines():
        line = line.rstrip()
        if line.startswith(" ") and lines:
            lines[-1] += line[1:]
        elif line:
            lines.append(line)

    count = 0
    observances, rules, starts = [], [], []
    for line in lines:
        name, _, value = line.partition(":")
        name = name.split(";")[0].upper()
        if name == "BEGIN":
            rules, starts = [], []
        elif name == "DTSTART":
            starts.append(value)
        elif name == "RRULE":
            rules.append(value)
            count += 1
            if count > MAX_RULES:
                raise ParseError("A VTIMEZONE may not have more than {0} RRULEs".format(MAX_RULES))
        elif name in ("EXRULE", "EXDATE"):
            raise ParseError("Unsupported {0} in a VTIMEZONE".format(name))
        elif name == "END" and value != "VTIMEZONE":
            if rules:
                match = DTSTART_RE.match(starts[0]) if len(starts) == 1 else None
                try:
                    start = datetime.datetime.strptime(match.group(1), "%Y%m%d")
                except (AttributeError, ValueError):
                    raise ParseError("A VTIMEZONE's RRULE needs one valid DTSTART")
                for rule in rules:
                    YearlyRule(rule, start)
            observances.append(rules)
            rules, starts = [], []
    return observances


def replaceRules(tzinfo, observances):
    """
    Make a tzinfo from tzical use Onsets.

    observances is what readRules() returned for the same text.
    """
    if len(tzinfo._comps) != len(observances):
        raise ParseError("Malformed VTIMEZONE")
    for comp, rules in zip(tzinfo._comps, observances):
        parsed = comp.rrule._rrule
        if len(parsed) != len(rules):
            raise ParseError("Malformed VTIMEZONE")
        comp.rrule = Onsets(
            [YearlyRule(rule, old._dtstart) for rule, old in zip(rules, parsed)],
            [to_seconds(date) for date in comp.rrule._rdate])
    return tzinfo
