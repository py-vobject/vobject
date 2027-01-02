# pylint: disable=c0302
"""Definitions and behavior for iCalendar, also known as vCalendar 2.0"""

import contextlib
import contextvars
import datetime
import io
import logging
import re
import string
import zoneinfo
from functools import lru_cache, partial
from uuid import uuid4

from dateutil import rrule, tz

try:
    import pytz
except ImportError:

    class Pytz:
        """fake pytz module (pytz is not required)"""

        class AmbiguousTimeError(Exception):
            """pytz error for ambiguous times during transition daylight->standard"""

        class NonExistentTimeError(Exception):
            """pytz error for non-existent times during transition standard->daylight"""

    pytz = Pytz  # keeps quantifiedcode happy

from . import behavior, encodings, valuetypes
from .base import (
    Component,
    ContentLine,
    backslashEscape,
    foldOneLine,
    get_product_id,
    isTextValue,
    logger,
    registerBehavior,
    strictReading,
    unreadableValue,
    unwritableValue,
    valueProblem,
)
from .deprecation import deprecated_names
from .errors import VObjectError  # noqa: F401  # pylint: disable=unused-import
from .errors import (
    InvalidValueError,
    NativeValueError,
    ParseError,
    RecurrenceError,
    SerializationError,
    ValidationError,
)
from .vtimezone import MONTH_DAYS, Observance, VTimezoneInfo, YearlyRule

__getattr__ = deprecated_names(__name__, {"NativeError": NativeValueError, "ValidateError": ValidationError})

# ------------------------------- Constants ------------------------------------
DATENAMES = ("rdate", "exdate")
RULENAMES = ("exrule", "rrule")
DATESANDRULES = ("exrule", "rrule", "rdate", "exdate")

WEEKDAYS = "MO", "TU", "WE", "TH", "FR", "SA", "SU"
FREQUENCIES = ("YEARLY", "MONTHLY", "WEEKLY", "DAILY", "HOURLY", "MINUTELY", "SECONDLY")

ZERO_DELTA = datetime.timedelta(0)
twoHours = datetime.timedelta(hours=2)

# Years covered by a generated VTIMEZONE when no datetime needs more
VTIMEZONE_START_YEAR = 2000
VTIMEZONE_END_YEAR = 2030
# Earliest start year; settzinfo costs one pass per year
VTIMEZONE_MIN_START_YEAR = 1900
# pytz has no transitions after 2037, so a later end year would drop DST
VTIMEZONE_MAX_END_YEAR = 2037

UTC_UNTIL_RE = re.compile(r"(?<![^;:])(UNTIL=)(\d{8}T\d{6})Z(?=;|$)", re.IGNORECASE)
OFFSET_RE = re.compile(r"^([+-])(\d{2})(\d{2})(\d{2})?$")

# ---------------------------- TZID registry -----------------------------------
__tzidMap = {}
_scoped_tzid_state = contextvars.ContextVar("_scoped_tzid_state", default=None)


@lru_cache(maxsize=4)
def _zoneinfo_lower_map(tzpath):
    return {name.lower(): name for name in zoneinfo.available_timezones()}


def toUnicode(s):
    """
    Take a string or unicode, turn it into unicode, decoding as utf-8
    """
    if isinstance(s, bytes):
        s = s.decode("utf-8")
    return s


def registerTzid(tzid, tzinfo):
    """
    Register a tzid -> tzinfo mapping.
    """
    __tzidMap[toUnicode(tzid)] = tzinfo


def getTzid(tzid, smart=True):
    """
    Return the tzid if it exists, or None.
    """
    if tzid is None:
        return None
    key = toUnicode(tzid)
    state = _scoped_tzid_state.get()
    _tz = state[1].get(key) if state is not None else None
    if _tz is None:
        _tz = __tzidMap.get(key)
    if smart and key and _tz is None:
        # Use the canonical spelling first: on a case-insensitive file system
        # (macOS) ZoneInfo("america/chicago") would succeed and keep that key.
        name = _zoneinfo_lower_map(zoneinfo.TZPATH).get(key.lower(), key)
        try:
            _tz = zoneinfo.ZoneInfo(name)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError) as e:
            logging.error("Unknown Timezone: %r (%s)", key, e)
    return _tz


utc = tz.tzutc()
registerTzid("UTC", utc)


# -------------------- Helper subclasses ---------------------------------------
class TimezoneComponent(Component):
    """
    A VTIMEZONE object.

    self.tzinfo is a VTimezoneInfo made from the STANDARD and DAYLIGHT
    components, self.tzid stores the TZID associated with this timezone.

    @ivar name:
        The uppercased name of the object, in this case always 'VTIMEZONE'.
    @ivar tzinfo:
        A datetime.tzinfo subclass representing this timezone.
    @ivar tzid:
        The string used to refer to this timezone.
    """

    def __init__(self, tzinfo=None, *args, **kwds):
        """
        Accept an existing Component or a tzinfo class.
        """
        super().__init__(*args, **kwds)
        self.isNative = True
        # hack to make sure a behavior is assigned
        if self.behavior is None:
            self.behavior = VTimezone
        if tzinfo is not None:
            self.tzinfo = tzinfo
        if not hasattr(self, "name") or self.name == "":
            self.name = "VTIMEZONE"
            self.useBegin = True

    @classmethod
    def registerTzinfo(cls, tzinfo):
        """
        Register tzinfo if it's not already registered, return its tzid.
        """
        tzid = cls.pickTzid(tzinfo)
        if tzid:
            key = toUnicode(tzid)
            state = _scoped_tzid_state.get()
            if state is not None:
                if key not in state[1]:
                    state[1][key] = tzinfo
            elif not getTzid(key, False):
                registerTzid(key, tzinfo)
        return tzid

    def gettzinfo(self):
        """
        Return a tzinfo for this VTIMEZONE, or None if it has no observances.

        Raise ParseError if an observance is incomplete, or has an RRULE that
        isn't one a time zone would use: see vobject.vtimezone.
        """
        # allow empty VTIMEZONEs, and ones without any STANDARD or DAYLIGHT
        # observance: RFC 5545 requires one, but some clients write only a
        # TZID.  Properties using that TZID are then resolved by name.
        if "standard" not in self.contents and "daylight" not in self.contents:
            return None

        tzid = self.contents.get("tzid")
        if not tzid or not tzid[-1].value:
            raise ParseError(
                "VTIMEZONE components must contain a valid TZID", code="missing-required", property_name="TZID"
            )
        observances = [
            _readObservance(child) for child in self.components() if child.name.upper() in ("STANDARD", "DAYLIGHT")
        ]
        return VTimezoneInfo(toUnicode(tzid[-1].value), observances)

    def settzinfo(self, tzinfo, start=2000, end=2030):
        """
        Create appropriate objects in self to represent tzinfo.

        Collapse DST transitions to rrules as much as possible.

        Assumptions:
        - DST <-> Standard transitions occur on the hour
        - never within a week of one another
        - DST always moves offset exactly one hour later
        - tzinfo classes dst method always treats times that could be in either
          offset as being in the later regime

        A year whose transitions getTransition() can't tell, such as one with
        more than two, gets an observance for each of them, and no rrule goes
        through it.
        """

        # lists of dictionaries defining rules which are no longer in effect
        completed = {"daylight": [], "standard": []}

        # dictionary defining rules which are currently in effect
        working = {"daylight": None, "standard": None}

        # rule may be based on nth week of the month or the nth from the last
        for year in range(start, end + 1):
            newyear = datetime.datetime(year, 1, 1)
            transitions = {name: getTransition(name, year, tzinfo) for name in ("daylight", "standard")}
            changes = getOffsetChanges(year, tzinfo)

            if not transitionsCoverChanges(transitions.values(), changes, newyear):
                writeIrregularYear(completed, working, changes, newyear, tzinfo if year == start else None)
                continue

            for transitionTo, transition in transitions.items():
                oldrule = working[transitionTo]

                if transition == newyear:
                    # transitionTo is in effect for the whole year
                    rule = allYearRule(newyear, tzinfo)
                    if oldrule is None:
                        # transitionTo was not yet in effect
                        working[transitionTo] = rule
                    else:
                        # transitionTo was already in effect
                        if oldrule["offset"] != tzinfo.utcoffset(newyear):
                            # old rule was different, it shouldn't continue
                            oldrule["end"] = year - 1
                            completed[transitionTo].append(oldrule)
                            working[transitionTo] = rule

                    # The offset can still change during the year without a
                    # DST transition, as when Moscow moved to +04 in 2011:
                    # end the rule in effect and start one at each change.
                    for change in (change for change in changes if change["samedst"]):
                        completed[transitionTo].append(dict(working[transitionTo], end=year))
                        working[transitionTo] = changeRule(**change)
                elif transition is None:
                    # transitionTo is not in effect
                    if oldrule is not None:
                        # transitionTo used to be in effect
                        oldrule["end"] = year - 1
                        completed[transitionTo].append(oldrule)
                        working[transitionTo] = None
                else:
                    # an offset transition was found
                    rule = transitionRule(transitionTo, transition, tzinfo)

                    if oldrule is None:
                        working[transitionTo] = rule
                    else:
                        plusMatch = rule["plus"] == oldrule["plus"]
                        minusMatch = rule["minus"] == oldrule["minus"]
                        truth = plusMatch or minusMatch
                        for key in "month", "weekday", "hour", "offset":
                            truth = truth and rule[key] == oldrule[key]
                        if truth:
                            # the old rule is still true, limit to plus or minus
                            if not plusMatch:
                                oldrule["plus"] = None
                            if not minusMatch:
                                oldrule["minus"] = None
                            oldrule["last"] = transition
                        else:
                            # the new rule did not match the old
                            oldrule["end"] = year - 1
                            completed[transitionTo].append(oldrule)
                            working[transitionTo] = rule

        for transitionTo in "daylight", "standard":
            if working[transitionTo] is not None:
                completed[transitionTo].append(working[transitionTo])

        # FIXME: pylint warning attribute-defined-outside-init
        self.tzid = []  # pylint:disable=w0201
        self.daylight = []  # pylint:disable=w0201
        self.standard = []  # pylint:disable=w0201

        self.add("tzid").value = self.pickTzid(tzinfo, True)

        # old = None # unused?
        for transitionTo in "daylight", "standard":
            for rule in completed[transitionTo]:
                comp = self.add(transitionTo)
                dtstart = comp.add("dtstart")
                dtstart.value = rule["start"]
                if rule["name"] is not None:
                    comp.add("tzname").value = rule["name"]
                line = comp.add("tzoffsetto")
                line.value = deltaToOffset(rule["offset"])
                line = comp.add("tzoffsetfrom")
                line.value = deltaToOffset(rule["offsetfrom"])

                # A fifth weekday is the last one of its month, and most years
                # don't have one, so it's written as -1 to recur every year.
                if rule["plus"] is not None and rule["plus"] < 5:
                    num = rule["plus"]
                elif rule["minus"] is not None:
                    num = -1 * rule["minus"]
                else:
                    num = None
                if num is not None:
                    dayString = ";BYDAY=" + str(num) + WEEKDAYS[rule["weekday"]]
                else:
                    dayString = ""
                if rule["end"] is not None:
                    if rule["hour"] is None:
                        # all year offset, with no rule
                        endDate = datetime.datetime(rule["end"], 1, 1)
                    else:
                        endDate = rule["last"]
                    endDate = endDate.replace(tzinfo=utc) - rule["offsetfrom"]
                    endString = ";UNTIL=" + dateTimeToString(endDate)
                else:
                    endString = ""
                new_rule = f"FREQ=YEARLY{dayString};BYMONTH={rule['month']}{endString}"

                comp.add("rrule").value = new_rule

    tzinfo = property(gettzinfo, settzinfo)
    # prevent Component's __setattr__ from overriding the tzinfo property
    normal_attributes = Component.normal_attributes + ["tzinfo"]

    @staticmethod
    def pickTzid(tzinfo, allowUTC=False):
        """
        Given a tzinfo class, use known APIs to determine TZID, or use tzname.
        """

        # If tzinfo is UTC, we don't need a TZID
        if tzinfo is None or (not allowUTC and tzinfo_eq(tzinfo, utc)):
            return None

        # Try a zoneinfo (CPython 3.9+) first.
        if hasattr(tzinfo, "key"):
            return toUnicode(tzinfo.key)

        # Try VTimezoneInfo's (and pytz's) tzid key
        if hasattr(tzinfo, "tzid"):
            return toUnicode(tzinfo.tzid)

        # Try pytz zone key
        if hasattr(tzinfo, "zone"):
            return toUnicode(tzinfo.zone)

        # Try tzical's tzid key
        if hasattr(tzinfo, "_tzid"):
            return toUnicode(tzinfo._tzid)

        # Return tzname for standard (non-DST) time
        for month in range(1, 13):
            dt = datetime.datetime(2000, month, 1)
            if tzinfo.dst(dt) == ZERO_DELTA or tzinfo.dst(dt) is None:
                return toUnicode(tzinfo.tzname(dt))

        # There was no standard time in 2000!
        raise SerializationError(f"Unable to guess TZID for tzinfo {tzinfo}", code="unknown-timezone")

    def __str__(self):
        return f"<VTIMEZONE | {getattr(self, 'tzid', 'No TZID')}>"

    def __repr__(self):
        return self.__str__()

    def prettyPrint(self, level=0, tabwidth=3):
        pre = " " * level * tabwidth
        print(pre, self.name)
        print(pre, "TZID:", self.tzid)
        print("")


class RecurringComponent(Component):
    """
    A vCalendar component like VEVENT or VTODO which may recur.

    Any recurring component can have one or multiple RRULE, RDATE,
    EXRULE, or EXDATE lines, and one or zero DTSTART lines.  It can also have a
    variety of children that don't have any recurrence information.

    In the example below, note that dtstart is included in the rruleset.
    This is not the default behavior for dateutil's rrule implementation unless
    dtstart would already have been a member of the recurrence rule, and as a
    result, COUNT is wrong. This can be worked around when getting rruleset by
    adjusting count down by one if an rrule has a count and dtstart isn't in its
    result set, but by default, the rruleset property doesn't do this work
    around, to access it getrruleset must be called with addRDate set True.

    @ivar rruleset:
        A U{rruleset<https://moin.conectiva.com.br/DateUtil>}.
    """

    def __init__(self, *args, **kwds):
        super().__init__(*args, **kwds)

        self.isNative = True

    def get_rruleset_rdate_exdate(self, line, addfunc, dtstart=None):
        """Add RDATE and EXDATE properties to the rruleset."""
        if not line.value:
            return
        if type(line.value[0]) is datetime.datetime:
            for dt in line.value:
                # Match DTSTART's time zone handling, as UNTIL does
                if isinstance(dtstart, datetime.datetime) and dtstart.tzinfo is not None:
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=dtstart.tzinfo)
                elif isinstance(dtstart, datetime.date):
                    dt = dt.replace(tzinfo=None)
                addfunc(dt)
        elif type(line.value[0]) is datetime.date:
            for dt in line.value:
                if isinstance(dtstart, datetime.datetime):
                    # A DATE value is given DTSTART's time of day and time
                    # zone, so it can be compared with the (time zone aware)
                    # occurrences: an EXDATE only takes effect if it equals
                    # one, and an RDATE must sort with them.
                    #
                    # This is a deliberate, narrow choice: only the
                    # occurrence at DTSTART's time of day is excluded, so
                    # with FREQ=DAILY;BYHOUR=9,17 and DTSTART at 09:00,
                    # EXDATE;VALUE=DATE:20260102 removes 09:00 but keeps
                    # 17:00.  Likewise an RDATE;VALUE=DATE adds a single
                    # occurrence at DTSTART's time of day.  RFC 5545 does
                    # not say how a DATE applies to DATE-TIME occurrences.
                    addfunc(datetime.datetime.combine(dt, dtstart.timetz()))
                else:
                    addfunc(datetime.datetime(dt.year, dt.month, dt.day))
        elif type(line.value[0]) is tuple:
            # PERIOD can be (datetime,datetime) or (datetime,duration)
            for start, end in line.value:
                if not isinstance(end, (datetime.datetime, datetime.timedelta)):
                    raise RecurrenceError(
                        f"{line.name}: can't expand the period ({start!r:.60}, {end!r:.60})", code="invalid-date"
                    )
                addfunc(start)
        else:
            raise RecurrenceError(f"{line.name}: not dates: {line.value!r:.80}", code="invalid-date")

    @staticmethod
    def _addRule(line, addfunc, dtstart):
        """Add an RRULE or EXRULE to the rruleset."""
        # a Ruby iCalendar library escapes semi-colons in rrules,
        # so also remove any backslashes
        value = line.value.replace("\\", "")
        # If dtstart has no time zone, `until`
        # shouldn't get one, either:
        ignoretz = not isinstance(dtstart, datetime.datetime) or dtstart.tzinfo is None
        # Only UNTIL is needed here, so leave out the BY* parts:
        # with no dtstart, dateutil checks BYHOUR, BYMINUTE and
        # BYSECOND against the current time, and would reject a
        # rule like FREQ=HOURLY;INTERVAL=2;BYHOUR=10 at odd hours.
        until_value = ";".join(pair for pair in value.split(";") if pair.split("=")[0].upper() in ("FREQ", "UNTIL"))
        try:
            until = rrule.rrulestr(until_value, ignoretz=ignoretz)._until
        except ValueError:
            # WORKAROUND: dateutil<=2.7.2 doesn't set the time zone
            # of dtstart
            if ignoretz:
                raise
            utc_now = datetime.datetime.now(datetime.timezone.utc)
            until = rrule.rrulestr(until_value, dtstart=utc_now)._until

        if until is not None and isinstance(dtstart, datetime.datetime):
            # dateutil converts the UNTIL date to a datetime,
            # check to see if the UNTIL parameter value was a date
            vals = dict(pair.split("=") for pair in value.upper().split(";"))
            if len(vals.get("UNTIL", "")) == 8:
                until = datetime.datetime.combine(until.date(), dtstart.time())

        if until is not None and isinstance(dtstart, datetime.datetime) and (until.tzinfo != dtstart.tzinfo):
            # Match floating and aware values for dateutil.
            if until.tzinfo is None:
                until = until.replace(tzinfo=dtstart.tzinfo)
            elif dtstart.tzinfo is None:
                until = until.replace(tzinfo=None)
            else:
                local_until = until.astimezone(dtstart.tzinfo)
                # Keep the second occurrence of a repeated time in UTC.
                # With the same tzinfo, datetime compares wall times
                # and ignores fold, potentially dropping the last start.
                if not local_until.fold:
                    until = local_until

        value_without_until = ";".join(pair for pair in value.split(";") if pair.split("=")[0].upper() != "UNTIL")
        rule = rrule.rrulestr(value_without_until, dtstart=dtstart, ignoretz=ignoretz)
        _checkRecurrenceRule(rule, value)
        rule._until = until

        # add the rrule or exrule to the rruleset
        addfunc(rule)

    @staticmethod
    def _addDtstart(name, rruleset, dtstart):
        """Add an RDATE for dtstart, if the first RRULE or RDATE occurrence isn't it."""
        # rlist = rruleset._rrule if name == 'rrule' else rruleset._rdate
        try:
            # dateutils does not work with all-day
            # (datetime.date) items so we need to convert to a
            # datetime.datetime (which is what dateutils
            # does internally)
            if not isinstance(dtstart, datetime.datetime):
                adddtstart = datetime.datetime.fromordinal(dtstart.toordinal())
            else:
                adddtstart = dtstart

            if name == "rrule":
                if rruleset._rrule[-1][0] != adddtstart:
                    rruleset.rdate(adddtstart)
                    if rruleset._rrule[-1]._count is not None:
                        rruleset._rrule[-1]._count -= 1
            elif name == "rdate":
                if rruleset._rdate[0] != adddtstart:
                    rruleset.rdate(adddtstart)
        except IndexError:
            # it's conceivable that an rrule has 0 datetimes
            pass

    def getrruleset(self, addRDate=False):
        """
        Get an rruleset created from this component.

        If addRDate is True, add an RDATE for dtstart if it's not included in
        an RRULE or RDATE, and count is decremented if it exists.

        Note that for rules which don't match DTSTART, DTSTART may not appear
        in list(rruleset), although it should.  By default, an RDATE is not
        created in these cases, and count isn't updated, so dateutil may list
        a spurious occurrence.

        Raises RecurrenceError for an invalid rule, including one with an INTERVAL
        below 1, or a BYMONTH and BYMONTHDAY that never occur.  Other rules may
        have endless occurrences, or take long to find any.
        """
        rruleset = None
        for name in DATESANDRULES:
            addfunc = None
            for line in self.contents.get(name, ()):
                # don't bother creating a rruleset unless there's a rule
                if rruleset is None:
                    rruleset = rrule.rruleset()
                if addfunc is None:
                    addfunc = getattr(rruleset, name)

                try:
                    dtstart = self.dtstart.value
                except (AttributeError, KeyError):
                    # Special for VTODO - try DUE property instead
                    try:
                        if self.name == "VTODO":
                            dtstart = self.due.value
                        else:
                            # if there's no dtstart, just return None
                            logging.error("failed to get dtstart with VTODO")
                            return None
                    except (AttributeError, KeyError):
                        # if there's no due, just return None
                        logging.error("failed to find DUE at all.")
                        return None

                try:
                    if name in DATENAMES:
                        self.get_rruleset_rdate_exdate(line, addfunc, dtstart)
                    else:
                        self._addRule(line, addfunc, dtstart)
                    if name in ["rrule", "rdate"] and addRDate:
                        self._addDtstart(name, rruleset, dtstart)
                except RecurrenceError as e:
                    e.locate(line)
                    raise
                except (AttributeError, TypeError, ValueError, OverflowError) as e:
                    raise RecurrenceError(
                        f"{line.name}: can't expand {line.value!r:.80}: {e}",
                        getattr(line, "lineNumber", None),
                        code="invalid-rule" if name in RULENAMES else "invalid-date",
                        property_name=line.name,
                    ) from e
        return rruleset

    def setrruleset(self, rruleset):
        # Get DTSTART from component (or DUE if no DTSTART in a VTODO)
        try:
            dtstart = self.dtstart.value
        except (AttributeError, KeyError):
            if self.name == "VTODO":
                dtstart = self.due.value
            else:
                raise

        isDate = datetime.date == type(dtstart)
        if isDate:
            dtstart = datetime.datetime(dtstart.year, dtstart.month, dtstart.day)
            untilSerialize = dateToString
        else:
            # make sure to convert time zones to UTC
            untilSerialize = partial(dateTimeToString, convertToUTC=True)

        for name in DATESANDRULES:
            if name in self.contents:
                del self.contents[name]
            setlist = getattr(rruleset, f"_{name}")
            if name in DATENAMES:
                setlist = list(setlist)  # make a copy of the list
                if name == "rdate" and dtstart in setlist:
                    setlist.remove(dtstart)
                if isDate:
                    setlist = [dt.date() for dt in setlist]
                if len(setlist) > 0:
                    self.add(name).value = setlist
            elif name in RULENAMES:
                for rule in setlist:
                    buf = io.StringIO()
                    buf.write("FREQ=")
                    buf.write(FREQUENCIES[rule._freq])

                    values = {}

                    if rule._interval != 1:
                        values["INTERVAL"] = [str(rule._interval)]
                    if rule._wkst != 0:  # wkst defaults to Monday
                        values["WKST"] = [WEEKDAYS[rule._wkst]]
                    if rule._bysetpos is not None:
                        values["BYSETPOS"] = [str(i) for i in rule._bysetpos]

                    if rule._count is not None:
                        values["COUNT"] = [str(rule._count)]
                    elif rule._until is not None:
                        values["UNTIL"] = [untilSerialize(rule._until)]

                    days = []
                    # dateutil fills in BYDAY for WEEKLY from dtstart only when
                    # none of these other parts is given
                    weekdayFromDtstart = (
                        rule._freq == rrule.WEEKLY
                        and rule._byweekday == (rule._dtstart.weekday(),)
                        and not rule._bymonthday
                        and not rule._bynmonthday
                        and rule._byyearday is None
                        and rule._byweekno is None
                    )
                    if rule._byweekday is not None and not weekdayFromDtstart:
                        days.extend(WEEKDAYS[n] for n in rule._byweekday)

                    if rule._bynweekday is not None:
                        days.extend(str(n) + WEEKDAYS[day] for day, n in rule._bynweekday)

                    if len(days) > 0:
                        values["BYDAY"] = days

                    # dateutil fills in BYMONTHDAY (and, for YEARLY, BYMONTH)
                    # from dtstart only when none of BYDAY, BYMONTHDAY,
                    # BYYEARDAY and BYWEEKNO is given.  For YEARLY it always
                    # fills in both, so without a BYMONTH the rule gave its own
                    # BYMONTHDAY, meaning that day of every month.
                    filledFromDtstart = (
                        rule._freq <= rrule.MONTHLY
                        and rule._bymonthday == (rule._dtstart.day,)
                        and not rule._bynmonthday
                        and rule._byweekday is None
                        and not rule._bynweekday
                        and rule._byyearday is None
                        and rule._byweekno is None
                        and not (rule._freq == rrule.YEARLY and rule._bymonth is None)
                    )

                    if rule._bymonthday is not None and len(rule._bymonthday) > 0 and not filledFromDtstart:
                        # ignore bymonthday if it's generated by dateutil
                        values["BYMONTHDAY"] = [str(n) for n in rule._bymonthday]

                    if rule._bynmonthday is not None and len(rule._bynmonthday) > 0:
                        values.setdefault("BYMONTHDAY", []).extend(str(n) for n in rule._bynmonthday)

                    if (
                        rule._bymonth is not None
                        and len(rule._bymonth) > 0
                        and not (
                            filledFromDtstart and rule._freq == rrule.YEARLY and rule._bymonth == (rule._dtstart.month,)
                        )
                    ):
                        # ignore bymonth if it's generated by dateutil
                        values["BYMONTH"] = [str(n) for n in rule._bymonth]

                    if rule._byyearday is not None:
                        values["BYYEARDAY"] = [str(n) for n in rule._byyearday]
                    if rule._byweekno is not None:
                        values["BYWEEKNO"] = [str(n) for n in rule._byweekno]

                    # dateutil sets byhour, byminute and bysecond to dtstart's
                    # when they're not given and freq is coarser; leave those out
                    for key, byvalues, freq, default in (
                        ("BYHOUR", rule._byhour, rrule.HOURLY, rule._dtstart.hour),
                        ("BYMINUTE", rule._byminute, rrule.MINUTELY, rule._dtstart.minute),
                        ("BYSECOND", rule._bysecond, rrule.SECONDLY, rule._dtstart.second),
                    ):
                        if byvalues and not (rule._freq < freq and set(byvalues) == {default}):
                            values[key] = [str(n) for n in sorted(byvalues)]

                    for key, paramvals in values.items():
                        buf.write(";")
                        buf.write(key)
                        buf.write("=")
                        buf.write(",".join(paramvals))

                    self.add(name).value = buf.getvalue()

    rruleset = property(getrruleset, setrruleset)

    def __setattr__(self, name, value):
        """
        For convenience, make self.contents directly accessible.
        """
        if name == "rruleset":
            self.setrruleset(value)
        else:
            super().__setattr__(name, value)


def _isUriValue(line):
    """True if line's value type is URI: its VALUE parameter, else the default."""
    values = line.params.get("VALUE")
    if values:
        return str(values[0]).upper() == "URI"
    default = getattr(getattr(line, "parentBehavior", None), "defaultValueType", None)
    return default is not None and default(line) == "uri"


class TextBehavior(behavior.Behavior):
    """
    Provide backslash escape encoding/decoding for single valued properties.

    TextBehavior also deals with base64 encoding if the ENCODING parameter is
    explicitly set to BASE64.
    """

    base64string = "BASE64"  # vCard uses B

    @classmethod
    def decode(cls, line):
        """
        Remove backslash escaping from line.value.
        """
        if line.encoded:
            if encodings.transferEncoding(line) == encodings.BASE64:
                try:
                    line.value = encodings.decodeTransfer(line.value, encodings.BASE64, strict=strictReading.get())
                except ValueError as exc:  # binascii.Error
                    if strictReading.get():
                        raise ValidationError(
                            f"{line.name}: invalid base64",
                            line.lineNumber,
                            code="invalid-encoding",
                            property_name=line.name,
                        ) from exc
                    # Keep it encoded, so it's written back as it was read.
                    logger.warning("%s at line %s: invalid base64, kept as read", line.name, line.lineNumber)
                    return
            elif isTextValue(line):
                line.value = stringToTextValues(line.value, listSeparator=None)[0]
            elif isinstance(line.value, str) and "\\" in line.value and _isUriValue(line):
                # A URI can't contain a backslash (RFC 3986), so one here is
                # text escaping, as vobject 0.9 wrote a calendar's URL or
                # SOURCE, or a URL set from code: undo it, unless reading
                # strictly, which rejects it.  A doubled backslash is kept:
                # it's more likely a Windows path (\\server\share) than escaping.
                if strictReading.get():
                    raise ValidationError(
                        f"{line.name}: a URI can't contain a backslash",
                        line.lineNumber,
                        code="invalid-value",
                        property_name=line.name,
                    )
                line.value = re.sub(r"\\([,;])", r"\1", line.value)
            line.encoded = False

    @classmethod
    def encode(cls, line):
        """
        Backslash escape line.value.
        """
        if not line.encoded:
            if encodings.transferEncoding(line) == encodings.BASE64:
                value = line.value if isinstance(line.value, bytes) else line.value.encode("utf-8")
                line.value = encodings.encodeTransfer(value, encodings.BASE64)
            elif isinstance(line.value, bytes):
                raise NativeValueError(
                    f"{line.name} value is bytes: set ENCODING=BASE64 and VALUE=BINARY, or give a URI string",
                    line.lineNumber,
                    code="invalid-value",
                    property_name=line.name,
                )
            elif isTextValue(line):
                line.value = backslashEscape(line.value)
            elif not isinstance(line.value, str):
                raise unwritableValue(line)
            line.encoded = True


class VCalendarComponentBehavior(valuetypes.PropertyValueTypes, behavior.Behavior):
    defaultBehavior = TextBehavior
    isComponent = True
    paramCaretEscaping = True  # RFC 6868 updates RFC 5545

    valueTypes = valuetypes.ICALENDAR
    valueRequired = valuetypes.ICALENDAR_VALUE_REQUIRED
    base64Encoding = "BASE64"
    valueNames = {
        name: name.upper() for name in "binary uri text duration date time date-time boolean integer float".split()
    }
    # Everything but a URI: most have a behavior of their own instead.
    escapedTypes = frozenset(types[0] for types in valuetypes.ICALENDAR.values()) - {"uri"}

    @classmethod
    def unknownPropertyText(cls, line):
        """Also dates, times and durations."""
        value = line.value
        if isinstance(value, datetime.datetime):
            return dateTimeToString(value), "date-time"
        if isinstance(value, datetime.date):
            return dateToString(value), "date"
        if isinstance(value, datetime.timedelta):
            return timedeltaToString(value), "duration"
        if isinstance(value, datetime.time):
            if value.tzinfo is not None and not tzinfo_eq(value.tzinfo, utc):
                raise ValueError("a time can't have a time zone other than UTC")
            return value.strftime("%H%M%S") + ("Z" if value.tzinfo is not None else ""), "time"
        return super().unknownPropertyText(line)

    @classmethod
    def fittedNative(cls, line):
        """Also give a date-time in an unknown property its TZID."""
        fitted = super().fittedNative(line)
        if fitted is None or not isinstance(line.value, (datetime.date, datetime.time)):
            return fitted
        tzinfo = getattr(line.value, "tzinfo", None)
        old = {line.readTzid, line.fileTzid} - {line.callerTzid}
        if (
            tzinfo is not None
            or not isinstance(line.value, datetime.datetime)
            or line.params.get("TZID") in [[tzid] for tzid in old]
        ):
            fitted["params"].pop("TZID", None)
        if isinstance(line.value, datetime.datetime) and tzinfo is not None:
            tzid = TimezoneComponent.registerTzinfo(tzinfo)
            if tzid is not None and not tzinfo_eq(tzinfo, utc):
                fitted["params"]["TZID"] = [tzid]
        return fitted

    @classmethod
    def fittedDates(cls, line):
        """
        Convert a date or duration set from code as text, such as "20260131",
        to the Python value that says which VALUE it needs; write one that
        this property has no native form for; and drop the TZID that line was
        read with if it's now a floating date-time.
        """
        value, params = line.value, line.params
        readText = getattr(line.behavior, "valueFromText", None)
        if line.isNative and line.setInCode and isinstance(value, str) and value and readText is not None:
            try:
                value = readText(value)
            except (VObjectError, ValueError):
                return None  # validating, or writing it, reports the problem
        elif not line.isNative:
            kind = cls.defaultValueType(line)
            if kind == "duration" and isinstance(value, datetime.timedelta):
                value = timedeltaToString(value)
            elif kind == "date-time" and isinstance(value, datetime.datetime):
                value = dateTimeToString(value, convertToUTC=True)
            if value is not line.value:
                params = cls._withValue(line, params, kind)
        # Without setInCode, it can only be a list that was changed in place
        oldTzids = {line.readTzid, line.fileTzid if line.setInCode else None} - {None, line.callerTzid}
        if oldTzids and _isFloating(value):
            stale = [name for name in _TZID_PARAMETERS if params.get(name) in [[tzid] for tzid in oldTzids]]
            params = {name: values for name, values in params.items() if name not in stale}
        if value is line.value and params == line.params:
            return None
        # Writing changes the parameters, so give it copies
        return {"value": value, "params": {name: list(values) for name, values in params.items()}}


# Where a line's TZID is: vobject's own name for it is used while the value is
# a Python object, except in RDATE and EXDATE.
_TZID_PARAMETERS = ("TZID", "X-VOBJ-ORIGINAL-TZID")


def _dateTimesIn(value):
    """The datetimes in a native value: one, or a list of them or of periods."""
    items = value if isinstance(value, list) else [value]
    parts = (part for item in items for part in (item if isinstance(item, tuple) else (item,)))
    return [part for part in parts if isinstance(part, datetime.datetime)]


def _isFloating(value):
    """True if value has date-times, and none of them has a time zone."""
    found = _dateTimesIn(value)
    return bool(found) and all(part.tzinfo is None for part in found)


def _noteTzid(line, tzid):
    """Remember that line's date-times got their time zone from tzid, if they did."""
    known = tzid and any(part.tzinfo is not None for part in _dateTimesIn(line.value))
    if known or line.readTzid is not None:
        line.readTzid = tzid if known else None


class RecurringBehavior(VCalendarComponentBehavior):
    """
    Parent Behavior for components which should be RecurringComponents.
    """

    hasNative = True

    @staticmethod
    def transformToNative(obj):
        """
        Turn a recurring Component into a RecurringComponent.
        """
        if not obj.isNative:
            object.__setattr__(obj, "__class__", RecurringComponent)
            obj.isNative = True
        return obj

    @staticmethod
    def transformFromNative(obj):
        if obj.isNative:
            object.__setattr__(obj, "__class__", Component)
            obj.isNative = False
        return obj

    @staticmethod
    def generateImplicitParameters(obj):
        """Generate a UID and DTSTAMP if either is missing."""
        if not hasattr(obj, "uid"):
            obj.add(ContentLine("UID", [], str(uuid4())))

        if not hasattr(obj, "dtstamp"):
            now = datetime.datetime.now(utc)
            obj.add("dtstamp").value = now


def _removeTzid(line):
    """Remove the TZID that line was read with, and vobject's copy of it."""
    line.params.pop("TZID", None)
    line.params.pop("X-VOBJ-ORIGINAL-TZID", None)


class DateTimeBehavior(behavior.Behavior):
    """
    Parent Behavior for ContentLines containing one DATE-TIME.
    """

    hasNative = True
    invalidValueCode = "invalid-date"

    @staticmethod
    def valueFromText(text):
        """The Python value for text set from code; raises an error if it isn't a valid one."""
        return stringToDateTime(text, strict=True)

    @classmethod
    def lineValidate(cls, line, raiseException, complainUnrecognized):
        if isinstance(line.value, str):
            try:
                stringToDateTime(line.value, strict=True)
            except (ParseError, ValueError) as exc:
                if raiseException:
                    raise ValidationError(
                        valueProblem(line, exc), line.lineNumber, code="invalid-date", property_name=line.name
                    ) from exc
                return False
        return True

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a datetime.

        RFC2445 allows times without time zone information, "floating times"
        in some properties.  Mostly, this isn't what you want, but when parsing
        a file, real floating times are noted by setting to 'TRUE' the
        X-VOBJ-FLOATINGTIME-ALLOWED parameter.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        if obj.value == "":
            return obj
        obj.value = obj.value
        value = parseDtstart(obj)
        if not isinstance(value, datetime.datetime):
            raise ValueError("VALUE must be DATE-TIME")
        obj.value = value
        if obj.value.tzinfo is None:
            obj.params["X-VOBJ-FLOATINGTIME-ALLOWED"] = ["TRUE"]
        _noteTzid(obj, getattr(obj, "tzid_param", None))
        if obj.params.get("TZID"):
            # Keep a copy of the original TZID around
            obj.params["X-VOBJ-ORIGINAL-TZID"] = obj.params["TZID"]
            del obj.params["TZID"]
        return obj

    @classmethod
    def transformFromNative(cls, obj):
        """
        Replace the datetime in obj.value with an ISO 8601 string.
        """
        if obj.isNative:
            obj.isNative = False
            tzid = TimezoneComponent.registerTzinfo(obj.value.tzinfo)
            obj.value = dateTimeToString(obj.value, cls.forceUTC)
            if not cls.forceUTC and tzid is not None:
                obj.params["TZID"] = [tzid]
            if obj.value.endswith("Z"):
                # RFC 5545 3.2.19: TZID must not be applied to a UTC value
                _removeTzid(obj)
            if obj.params.get("X-VOBJ-ORIGINAL-TZID"):
                if not hasattr(obj, "tzid_param"):
                    obj.params["TZID"] = [obj.x_vobj_original_tzid_param]
                del obj.params["X-VOBJ-ORIGINAL-TZID"]

        return obj


def _dateFromText(text):
    """The date or datetime that text means, going by its form."""
    if re.fullmatch(r"[0-9]{8}", text):
        return stringToDate(text, strict=True)
    return stringToDateTime(text, strict=True)


class UTCDateTimeBehavior(DateTimeBehavior):
    """
    A value which must be specified in UTC.
    """

    forceUTC = True


class DateOrDateTimeBehavior(behavior.Behavior):
    """
    Parent Behavior for ContentLines containing one DATE or DATE-TIME.
    """

    hasNative = True
    invalidValueCode = "invalid-date"

    @staticmethod
    def valueFromText(text):
        """The Python value for text set from code; raises an error if it isn't a valid one."""
        return _dateFromText(text)

    @classmethod
    def lineValidate(cls, line, raiseException, complainUnrecognized):
        if isinstance(line.value, str):
            value_type = getattr(line, "value_param", "DATE-TIME").upper()
            try:
                if value_type == "DATE":
                    stringToDate(line.value, strict=True)
                elif value_type == "DATE-TIME":
                    stringToDateTime(line.value, strict=True)
                else:
                    raise ValueError("VALUE must be DATE or DATE-TIME")
            except (ParseError, ValueError) as exc:
                if raiseException:
                    raise ValidationError(
                        valueProblem(line, exc), line.lineNumber, code="invalid-date", property_name=line.name
                    ) from exc
                return False
        return True

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a date or datetime.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        if obj.value == "":
            return obj
        obj.value = obj.value
        obj.value = parseDtstart(obj, allowSignatureMismatch=True)
        _noteTzid(obj, getattr(obj, "tzid_param", None))
        if getattr(obj, "value_param", "DATE-TIME").upper() == "DATE-TIME" and hasattr(obj, "tzid_param"):
            # Keep a copy of the original TZID around
            obj.params["X-VOBJ-ORIGINAL-TZID"] = [obj.tzid_param]
            if obj.params.pop("TZID", None) is None:
                del obj.tzid_param  # it has no value
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the date or datetime in obj.value with an ISO 8601 string.
        """
        if type(obj.value) is datetime.date:
            obj.isNative = False
            obj.value_param = "DATE"
            obj.value = dateToString(obj.value)
            _removeTzid(obj)
            return obj
        else:
            # DATE-TIME is the default, so only keep an explicit VALUE=DATE-TIME.
            if (
                isinstance(obj.value, datetime.datetime)
                and getattr(obj, "value_param", "DATE-TIME").upper() != "DATE-TIME"
            ):
                del obj.value_param
            return DateTimeBehavior.transformFromNative(obj)


class MultiDateBehavior(behavior.Behavior):
    """
    Parent Behavior for ContentLines containing one or more DATE, DATE-TIME, or
    PERIOD.

    The native value is a Python list whose items are all the same
    type: datetime.date (DATE), datetime.datetime (DATE-TIME), or a
    tuple of (datetime.datetime, datetime.timedelta) or (datetime.datetime,
    datetime.datetime) representing a PERIOD.  RFC 5545 only allows
    periods in RDATE.

    """

    hasNative = True
    invalidValueCode = "invalid-date"

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a list of dates, datetimes, or
        (datetime, timedelta) tuples.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        if obj.value == "":
            obj.value = []
            return obj
        tzinfo = getTzid(getattr(obj, "tzid_param", None))
        valueParam = getattr(obj, "value_param", "DATE-TIME").upper()
        valTexts = obj.value.split(",")
        if valueParam == "DATE-TIME" and all(re.fullmatch(r"\s*[0-9]{8}\s*", x) for x in valTexts):
            # Some clients write dates without VALUE=DATE.  Read them anyway,
            # as DTSTART and the other single dates are.
            valTexts = [x.strip() for x in valTexts]
            valueParam = "DATE"
        if valueParam == "DATE":
            obj.value = _readEach(valTexts, stringToDate)
        elif valueParam == "DATE-TIME":
            obj.value = _readEach(valTexts, lambda x: stringToDateTime(x, tzinfo))
        elif valueParam == "PERIOD":
            obj.value = _readEach(valTexts, lambda x: stringToPeriod(x, tzinfo))
        _noteTzid(obj, getattr(obj, "tzid_param", None))
        return obj

    @staticmethod
    def valueFromText(text):
        """The Python value for text set from code; raises an error if it isn't a valid one."""
        return [_dateFromText(item) if "/" not in item else stringToPeriod(item) for item in text.split(",")]

    @staticmethod
    def _valueType(val):
        """
        Return the iCalendar value type of one native list item, or None.
        """
        if isinstance(val, tuple):
            if (
                len(val) == 2
                and isinstance(val[0], datetime.datetime)
                and isinstance(val[1], (datetime.datetime, datetime.timedelta))
            ):
                return "PERIOD"
            return None
        # Check datetime first: datetime.datetime is a subclass of datetime.date.
        if isinstance(val, datetime.datetime):
            return "DATE-TIME"
        if isinstance(val, datetime.date):
            return "DATE"
        return None

    @classmethod
    def _analyze(cls, values):
        """
        Check a native value, and work out how to serialize it.

        Return (valueType, tzinfo, problem): the value type shared by all
        items; the timezone to write date-times in (None if there are no
        timezone-aware date-times); and why the value can't be serialized,
        or None if it can.
        """
        if not isinstance(values, list):
            return None, None, "value must be a list"
        types = {cls._valueType(val) for val in values}
        if None in types:
            return None, None, "values must be dates, datetimes, or (datetime, timedelta or datetime) periods"
        if len(types) > 1:
            return None, None, f"values must all be the same type, not a mix of {', '.join(sorted(types))}"
        valueType = types.pop() if types else None

        if valueType == "DATE-TIME":
            datetimes = list(values)
        elif valueType == "PERIOD":
            datetimes = [d for period in values for d in period if isinstance(d, datetime.datetime)]
        else:
            return valueType, None, None

        # One line has at most one TZID, which covers every value without a
        # "Z".  Floating date-times can share a line with UTC ones, but not
        # with date-times that need a TZID (RFC 5545 3.2.19).
        zones = list({id(d.tzinfo): d.tzinfo for d in datetimes if d.tzinfo is not None}.values())
        floating = any(d.tzinfo is None for d in datetimes)
        if floating and any(not tzinfo_eq(zone, utc) for zone in zones):
            return valueType, None, "can't mix floating date-times with date-times in a timezone other than UTC"
        # Write all timezone-aware date-times in the first one's timezone.
        return valueType, (zones[0] if zones else None), None

    @classmethod
    def lineValidate(cls, line, raiseException, complainUnrecognized):
        """
        Check the RFC 5545 rules for RDATE and EXDATE values.
        """
        problem = cls._validationProblem(line)
        if problem is None:
            return True
        if raiseException:
            raise ValidationError(
                f"{line.name}: {problem}",
                getattr(line, "lineNumber", None),
                code="invalid-date",
                property_name=line.name,
            )
        return False

    @classmethod
    def _validationProblem(cls, line):
        """
        Return why line breaks the RFC 5545 rules, or None if it doesn't.
        """
        if line.isNative:
            if isinstance(line.value, list) and not line.value:
                return "must have at least one value"
            valueType, _, problem = cls._analyze(line.value)
        else:
            # Validation runs before parsed values are made native, so check
            # the text form too.
            if isinstance(line.value, str) and not line.value.strip():
                return "must have at least one value"
            valueType, problem = getattr(line, "value_param", "DATE-TIME").upper(), None
            try:
                for item in line.value.split(","):
                    if valueType == "DATE":
                        stringToDate(item, strict=True)
                    elif valueType == "DATE-TIME":
                        stringToDateTime(item, strict=True)
                    elif valueType == "PERIOD":
                        start, end = _splitPeriod(item)
                        stringToDateTime(start, strict=True)
                        if not isDuration(end):
                            stringToDateTime(end, strict=True)
            except (ParseError, ValueError) as exc:
                problem = f"invalid date or date-time value {item!r:.80}: {getattr(exc, 'msg', exc)}"

        if problem is None and valueType == "PERIOD" and line.name.upper() == "EXDATE":
            problem = "values can't be periods (RFC 5545 3.8.5.1)"
        return problem

    @classmethod
    def transformFromNative(cls, obj):
        """
        Replace the date, datetime or period tuples in obj.value with
        appropriate strings.

        The VALUE parameter is set from the values' type, and TZID from the
        first timezone-aware date-time.  Other timezone-aware date-times are
        converted to that timezone, so every value keeps its instant.
        """
        if not obj.isNative:
            return obj
        valueType, tzinfo, problem = cls._analyze(obj.value)
        if problem is not None:
            raise NativeValueError(f"{obj.name}: {problem}", code="invalid-date", property_name=obj.name)

        values = obj.value
        obj.isNative = False
        if not values:
            obj.value = ""
            return obj

        if valueType == "DATE":
            obj.value_param = "DATE"
            obj.value = ",".join(dateToString(val) for val in values)
            _removeTzid(obj)
            return obj

        def inZone(dt):
            if tzinfo is None or dt.tzinfo is None or dt.tzinfo is tzinfo:
                return dt
            return dt.astimezone(tzinfo)

        if tzinfo is not None:
            tzid = TimezoneComponent.registerTzinfo(tzinfo)
            if tzid is not None:
                obj.params["TZID"] = [tzid]

        if valueType == "PERIOD":
            obj.value_param = "PERIOD"
            obj.value = ",".join(
                periodToString((inZone(start), inZone(end) if isinstance(end, datetime.datetime) else end))
                for start, end in values
            )
        else:
            # DATE-TIME is the default, so only keep an explicit VALUE=DATE-TIME.
            if getattr(obj, "value_param", "DATE-TIME").upper() != "DATE-TIME":
                del obj.value_param
            obj.value = ",".join(dateTimeToString(inZone(val)) for val in values)
        if all(val.endswith("Z") for val in obj.value.replace("/", ",").split(",") if not isDuration(val)):
            _removeTzid(obj)
        return obj


class MultiTextBehavior(behavior.Behavior):
    """
    Provide backslash escape encoding/decoding of each of several values.

    After transformation, value is a list of strings.
    """

    listSeparator = ","

    @classmethod
    def decode(cls, line):
        """
        Remove backslash escaping from line.value, then split on commas.
        """
        if line.encoded:
            line.value = stringToTextValues(line.value, listSeparator=cls.listSeparator)
            line.encoded = False

    @classmethod
    def encode(cls, line):
        """
        Backslash escape line.value.
        """
        if not line.encoded:
            # a single string is one value, not a list of its characters
            values = [line.value] if isinstance(line.value, str) else line.value
            line.value = cls.listSeparator.join(backslashEscape(val) for val in values)
            line.encoded = True


class SemicolonMultiTextBehavior(MultiTextBehavior):
    listSeparator = ";"


# ------------------------ Registered Behavior subclasses ----------------------
class VCalendar2_0(VCalendarComponentBehavior):
    """
    vCalendar 2.0 behavior. With added VAVAILABILITY support.
    """

    name = "VCALENDAR"
    description = "vCalendar 2.0, also known as iCalendar."
    versionString = "2.0"
    sortFirst = ("version", "calscale", "method", "prodid", "vtimezone")
    knownChildren = {
        "CALSCALE": (0, 1, None),  # min, max, behaviorRegistry id
        "METHOD": (0, 1, None),
        "VERSION": (0, 1, None),  # required, but auto-generated
        "PRODID": (1, 1, None),
        "CATEGORIES": (0, None, None),  # RFC 7986
        "VTIMEZONE": (0, None, None),
        "VEVENT": (0, None, None),
        "VTODO": (0, None, None),
        "VJOURNAL": (0, None, None),
        "VFREEBUSY": (0, None, None),
        "VAVAILABILITY": (0, None, None),
    }

    @staticmethod
    @contextlib.contextmanager
    def transformContext(obj):
        current = _scoped_tzid_state.get()
        if current is not None and current[0] is obj:
            yield
            return
        tzid_map = {}
        for vtz in obj.contents.get("vtimezone", ()):
            if vtz.isNative and hasattr(vtz, "tzid"):
                tzinfo = vtz.tzinfo
                if tzinfo is not None:
                    tzid = TimezoneComponent.pickTzid(tzinfo)
                    if tzid:
                        key = toUnicode(tzid)
                        if key not in tzid_map:
                            tzid_map[key] = tzinfo
        token = _scoped_tzid_state.set((obj, tzid_map))
        try:
            yield
        finally:
            _scoped_tzid_state.reset(token)

    @classmethod
    def generateImplicitParameters(cls, obj):
        """
        Create PRODID, VERSION and VTIMEZONEs if needed.

        VTIMEZONEs will need to exist whenever TZID parameters exist or when
        datetimes with tzinfo exist.
        """
        with cls.transformContext(obj):
            cls._generateImplicitParameters(obj)

    @classmethod
    def _generateImplicitParameters(cls, obj):
        for comp in obj.components():
            if comp.behavior is not None:
                comp.behavior.generateImplicitParameters(comp)
        if not hasattr(obj, "prodid"):
            obj.add(ContentLine("PRODID", [], get_product_id()))
        if not hasattr(obj, "version"):
            obj.add(ContentLine("VERSION", [], cls.versionString))
        tzidsUsed = {}
        tzidYears = {}

        def findTzids(obj, table):
            if isinstance(obj, ContentLine) and (obj.behavior is None or not obj.behavior.forceUTC):
                if type(obj.value) is list:
                    # A list is written in the timezone of its first
                    # timezone-aware date-time (periods included), as in
                    # MultiDateBehavior.transformFromNative.
                    items = (part for val in obj.value for part in (val if isinstance(val, tuple) else (val,)))
                    tzinfo = next((i.tzinfo for i in items if getattr(i, "tzinfo", None) is not None), None)
                else:
                    tzinfo = getattr(obj.value, "tzinfo", None)
                if tzinfo is not None:
                    # The value's timezone replaces a TZID read from a file
                    tzid = TimezoneComponent.registerTzinfo(tzinfo)
                else:
                    tzid = getattr(obj, "tzid_param", None)
                if tzid:
                    table[tzid] = 1
                    years = tzidYears.setdefault(toUnicode(tzid), [])
                    years.extend(datetimeYears(obj.value))
                    if obj.setInCode and isinstance(obj.value, str):
                        # In an unknown property, it's text already: see fittedNative()
                        years.extend(int(year) for year in re.findall(r"^([0-9]{4})[0-9]{4}T", obj.value))
            for child in obj.getChildren():
                if obj.name != "VTIMEZONE":
                    findTzids(child, table)

        findTzids(obj, tzidsUsed)
        oldtzids = [toUnicode(x.tzid.value) for x in getattr(obj, "vtimezone_list", []) if hasattr(x, "tzid")]
        for tzid in tzidsUsed:
            tzid = toUnicode(tzid)
            if tzid != "UTC" and tzid not in oldtzids:
                tzinfo = getTzid(tzid)
                if tzinfo is None:
                    # An empty VTIMEZONE would be invalid.  The property may not
                    # even be a date-time: then its TZID has no meaning.
                    continue
                start, end = vtimezoneYears(tzidYears.get(tzid, ()))
                if (start, end) == (VTIMEZONE_START_YEAR, VTIMEZONE_END_YEAR):
                    obj.add(TimezoneComponent(tzinfo=tzinfo))
                else:
                    vtimezone = TimezoneComponent()
                    try:
                        vtimezone.settzinfo(tzinfo, start, end)
                    except (OverflowError, ValueError, pytz.AmbiguousTimeError, pytz.NonExistentTimeError) as exc:
                        # some zones' early history breaks settzinfo's
                        # assumptions; keep the default range instead
                        logger.warning(
                            "Could not generate VTIMEZONE for %s covering %d-%d (%s); "
                            "falling back to default range %d-%d",
                            tzid,
                            start,
                            end,
                            exc,
                            VTIMEZONE_START_YEAR,
                            VTIMEZONE_END_YEAR,
                        )
                        vtimezone = TimezoneComponent(tzinfo=tzinfo)
                    obj.add(vtimezone)

    @classmethod
    def serialize(cls, obj, buf, lineLength, validate=True, *args, **kwargs):
        """
        Set implicit parameters, do encoding, return unicode string.

        If validate is True, raise ValidationError if the line doesn't validate
        after implicit parameters are generated.

        Default is to call base.defaultSerialize.

        The add_implicit and conform keywords (see base.VBase.serialize)
        arrive in kwargs; with add_implicit=False, PRODID, VERSION,
        VTIMEZONEs and the components' UID and DTSTAMP aren't added.
        """
        with cls.transformContext(obj):
            return cls._serialize(obj, buf, lineLength, validate=validate, *args, **kwargs)

    @classmethod
    def _serialize(cls, obj, buf, lineLength, validate=True, *args, **kwargs):
        add_implicit = kwargs.pop("add_implicit", True)
        conform = kwargs.pop("conform", True)
        if add_implicit:
            cls.generateImplicitParameters(obj)
        if validate:
            cls.validate(obj, raiseException=True)
        if obj.isNative:
            obj.transformFromNative()
            undoTransform = True
        else:
            undoTransform = False

        outbuf = buf or io.StringIO()
        if obj.group is None:
            groupString = ""
        else:
            groupString = obj.group + "."
        if obj.useBegin:
            foldOneLine(outbuf, f"{groupString}BEGIN:{obj.name}", lineLength)

        first_props = [s for s in cls.sortFirst if s in obj.contents and not isinstance(obj.contents[s][0], Component)]
        first_components = [s for s in cls.sortFirst if s in obj.contents and isinstance(obj.contents[s][0], Component)]

        prop_keys = sorted(
            list(
                k for k in obj.contents.keys() if k not in first_props and not isinstance(obj.contents[k][0], Component)
            )
        )
        comp_keys = sorted(
            list(
                k
                for k in obj.contents.keys()
                if k not in first_components and isinstance(obj.contents[k][0], Component)
            )
        )

        sorted_keys = first_props + prop_keys + first_components + comp_keys
        children = [o for k in sorted_keys for o in obj.contents[k]]

        for child in children:
            # validate is recursive, we only need to validate once
            child.serialize(outbuf, lineLength, validate=False, add_implicit=add_implicit, conform=conform)
        if obj.useBegin:
            foldOneLine(outbuf, f"{groupString}END:{obj.name}", lineLength)
        out = buf or outbuf.getvalue()
        if undoTransform:
            obj.transformToNative()
        return out


registerBehavior(VCalendar2_0)


class VTimezone(VCalendarComponentBehavior):
    """
    Timezone behavior.
    """

    name = "VTIMEZONE"
    hasNative = True
    description = "A grouping of component properties that defines a time zone."
    sortFirst = ("tzid", "last-modified", "tzurl", "standard", "daylight")
    knownChildren = {
        "TZID": (1, 1, None),  # min, max, behaviorRegistry id
        "LAST-MODIFIED": (0, 1, None),
        "TZURL": (0, 1, None),
        "STANDARD": (0, None, None),  # NOTE: One of Standard or
        "DAYLIGHT": (0, None, None),  # Daylight must appear
    }

    @classmethod
    def validate(cls, obj, raiseException=False, *args, **kwargs):
        if not hasattr(obj, "tzid") or obj.tzid.value is None:
            if raiseException:
                m = "VTIMEZONE components must contain a valid TZID"
                raise ValidationError(m, code="missing-required", property_name="TZID")
            return False
        if "standard" in obj.contents or "daylight" in obj.contents:
            return super(VTimezone, cls).validate(obj, raiseException, *args, **kwargs)
        else:
            if raiseException:
                m = "VTIMEZONE components must contain a STANDARD or a DAYLIGHT component"
                raise ValidationError(m, code="missing-required")
            return False

    @staticmethod
    def transformToNative(obj):
        if not obj.isNative:
            object.__setattr__(obj, "__class__", TimezoneComponent)
            obj.isNative = True
            obj.registerTzinfo(obj.tzinfo)
        return obj

    @staticmethod
    def transformFromNative(obj):
        return obj


registerBehavior(VTimezone)


class TZID(behavior.Behavior):
    """
    Don't use TextBehavior for TZID.

    RFC2445 only allows TZID lines to be paramtext, so they shouldn't need any
    encoding or decoding.  Unfortunately, some Microsoft products use commas
    in TZIDs which should NOT be treated as a multi-valued text property, nor
    do we want to escape them.  Leaving them alone works for Microsoft's breakage,
    and doesn't affect compliant iCalendar streams.
    """


registerBehavior(TZID)


class DaylightOrStandard(VCalendarComponentBehavior):
    hasNative = False
    knownChildren = {
        "DTSTART": (1, 1, None),  # min, max, behaviorRegistry id
        "RRULE": (0, 1, None),
        "RDATE": (0, None, None),
    }


registerBehavior(DaylightOrStandard, "STANDARD")
registerBehavior(DaylightOrStandard, "DAYLIGHT")


class VEvent(RecurringBehavior):
    """
    Event behavior.
    """

    name = "VEVENT"
    sortFirst = ("uid", "recurrence-id", "dtstart", "duration", "dtend")

    description = 'A grouping of component properties, and possibly including \
                   "VALARM" calendar components, that represents a scheduled \
                   amount of time on a calendar.'
    knownChildren = {
        "DTSTART": (0, 1, None),  # min, max, behaviorRegistry id
        "CLASS": (0, 1, None),
        "CREATED": (0, 1, None),
        "DESCRIPTION": (0, 1, None),
        "GEO": (0, 1, None),
        "LAST-MODIFIED": (0, 1, None),
        "LOCATION": (0, 1, None),
        "ORGANIZER": (0, 1, None),
        "PRIORITY": (0, 1, None),
        "DTSTAMP": (1, 1, None),  # required
        "SEQUENCE": (0, 1, None),
        "STATUS": (0, 1, None),
        "SUMMARY": (0, 1, None),
        "TRANSP": (0, 1, None),
        "UID": (1, 1, None),
        "URL": (0, 1, None),
        "RECURRENCE-ID": (0, 1, None),
        "DTEND": (0, 1, None),  # NOTE: Only one of DtEnd or
        "DURATION": (0, 1, None),  # Duration can appear
        "ATTACH": (0, None, None),
        "ATTENDEE": (0, None, None),
        "CATEGORIES": (0, None, None),
        "COMMENT": (0, None, None),
        "CONTACT": (0, None, None),
        "EXDATE": (0, None, None),
        "EXRULE": (0, None, None),
        "REQUEST-STATUS": (0, None, None),
        "RELATED-TO": (0, None, None),
        "RESOURCES": (0, None, None),
        "RDATE": (0, None, None),
        "RRULE": (0, None, None),
        "VALARM": (0, None, None),
    }

    @classmethod
    def validate(cls, obj, raiseException=False, *args, **kwargs):
        if "dtend" in obj.contents and "duration" in obj.contents:
            if raiseException:
                m = "VEVENT components cannot contain both DTEND and DURATION components"
                raise ValidationError(m, code="conflicting-properties", property_name="DURATION")
            return False
        else:
            return super(VEvent, cls).validate(obj, raiseException, *args, **kwargs)


registerBehavior(VEvent)


class VTodo(RecurringBehavior):
    """
    To-do behavior.
    """

    name = "VTODO"
    description = 'A grouping of component properties and possibly "VALARM" \
                   calendar components that represent an action-item or \
                   assignment.'
    knownChildren = {
        "DTSTART": (0, 1, None),  # min, max, behaviorRegistry id
        "CLASS": (0, 1, None),
        "COMPLETED": (0, 1, None),
        "CREATED": (0, 1, None),
        "DESCRIPTION": (0, 1, None),
        "GEO": (0, 1, None),
        "LAST-MODIFIED": (0, 1, None),
        "LOCATION": (0, 1, None),
        "ORGANIZER": (0, 1, None),
        "PERCENT": (0, 1, None),
        "PRIORITY": (0, 1, None),
        "DTSTAMP": (1, 1, None),
        "SEQUENCE": (0, 1, None),
        "STATUS": (0, 1, None),
        "SUMMARY": (0, 1, None),
        "UID": (0, 1, None),
        "URL": (0, 1, None),
        "RECURRENCE-ID": (0, 1, None),
        "DUE": (0, 1, None),  # NOTE: Only one of Due or
        "DURATION": (0, 1, None),  # Duration can appear
        "ATTACH": (0, None, None),
        "ATTENDEE": (0, None, None),
        "CATEGORIES": (0, None, None),
        "COMMENT": (0, None, None),
        "CONTACT": (0, None, None),
        "EXDATE": (0, None, None),
        "EXRULE": (0, None, None),
        "REQUEST-STATUS": (0, None, None),
        "RELATED-TO": (0, None, None),
        "RESOURCES": (0, None, None),
        "RDATE": (0, None, None),
        "RRULE": (0, None, None),
        "VALARM": (0, None, None),
    }

    @classmethod
    def validate(cls, obj, raiseException=False, *args, **kwargs):
        if "due" in obj.contents and "duration" in obj.contents:
            if raiseException:
                m = "VTODO components cannot contain both DUE and DURATION components"
                raise ValidationError(m, code="conflicting-properties", property_name="DURATION")
            return False
        else:
            return super(VTodo, cls).validate(obj, raiseException, *args, **kwargs)


registerBehavior(VTodo)


class VJournal(RecurringBehavior):
    """
    Journal entry behavior.
    """

    name = "VJOURNAL"
    knownChildren = {
        "DTSTART": (0, 1, None),  # min, max, behaviorRegistry id
        "CLASS": (0, 1, None),
        "CREATED": (0, 1, None),
        "DESCRIPTION": (0, None, None),
        "LAST-MODIFIED": (0, 1, None),
        "ORGANIZER": (0, 1, None),
        "DTSTAMP": (1, 1, None),
        "SEQUENCE": (0, 1, None),
        "STATUS": (0, 1, None),
        "SUMMARY": (0, 1, None),
        "UID": (0, 1, None),
        "URL": (0, 1, None),
        "RECURRENCE-ID": (0, 1, None),
        "ATTACH": (0, None, None),
        "ATTENDEE": (0, None, None),
        "CATEGORIES": (0, None, None),
        "COMMENT": (0, None, None),
        "CONTACT": (0, None, None),
        "EXDATE": (0, None, None),
        "EXRULE": (0, None, None),
        "REQUEST-STATUS": (0, None, None),
        "RELATED-TO": (0, None, None),
        "RDATE": (0, None, None),
        "RRULE": (0, None, None),
    }


registerBehavior(VJournal)


class VFreeBusy(VCalendarComponentBehavior):
    """
    Free/busy state behavior.
    """

    name = "VFREEBUSY"
    description = "A grouping of component properties that describe either a \
                   request for free/busy time, describe a response to a request \
                   for free/busy time or describe a published set of busy time."
    sortFirst = ("uid", "dtstart", "duration", "dtend")
    knownChildren = {
        "DTSTART": (0, 1, None),  # min, max, behaviorRegistry id
        "CONTACT": (0, 1, None),
        "DTEND": (0, 1, None),
        "DURATION": (0, 1, None),
        "ORGANIZER": (0, 1, None),
        "DTSTAMP": (1, 1, None),
        "UID": (0, 1, None),
        "URL": (0, 1, None),
        "ATTENDEE": (0, None, None),
        "COMMENT": (0, None, None),
        "FREEBUSY": (0, None, None),
        "REQUEST-STATUS": (0, None, None),
    }


registerBehavior(VFreeBusy)


class VAlarm(VCalendarComponentBehavior):
    """
    Alarm behavior.
    """

    name = "VALARM"
    description = "Alarms describe when and how to provide alerts about events \
                   and to-dos."
    knownChildren = {
        "ACTION": (1, 1, None),  # min, max, behaviorRegistry id
        "TRIGGER": (1, 1, None),
        "DURATION": (0, 1, None),
        "REPEAT": (0, 1, None),
        "DESCRIPTION": (0, 1, None),
        "ATTENDEE": (0, None, None),
    }

    @staticmethod
    def generateImplicitParameters(obj):
        """
        Create default ACTION and TRIGGER if they're not set.
        """
        try:
            obj.action
        except AttributeError:
            obj.add("action").value = "AUDIO"
        try:
            obj.trigger
        except AttributeError:
            obj.add("trigger").value = datetime.timedelta(0)

    @classmethod
    def validate(cls, obj, raiseException=False, *args, **kwargs):
        """
        # TODO
        if obj.contents.has_key('dtend') and obj.contents.has_key('duration'):
            if raiseException:
                m = "VEVENT components cannot contain both DTEND and DURATION components"
                raise ValidationError(m, code="conflicting-properties", property_name="DURATION")
            return False
        else:
            return super(VEvent, cls).validate(obj, raiseException, *args, **kwargs)
        """
        return True


registerBehavior(VAlarm)


class VAvailability(VCalendarComponentBehavior):
    """
    Availability state behavior.

    Used to represent user's available time slots.
    """

    name = "VAVAILABILITY"
    description = "A component used to represent a user's available time slots."
    sortFirst = ("uid", "dtstart", "duration", "dtend")
    knownChildren = {
        "UID": (1, 1, None),  # min, max, behaviorRegistry id
        "DTSTAMP": (1, 1, None),
        "BUSYTYPE": (0, 1, None),
        "CREATED": (0, 1, None),
        "DTSTART": (0, 1, None),
        "LAST-MODIFIED": (0, 1, None),
        "ORGANIZER": (0, 1, None),
        "SEQUENCE": (0, 1, None),
        "SUMMARY": (0, 1, None),
        "URL": (0, 1, None),
        "DTEND": (0, 1, None),
        "DURATION": (0, 1, None),
        "CATEGORIES": (0, None, None),
        "COMMENT": (0, None, None),
        "CONTACT": (0, None, None),
        "AVAILABLE": (0, None, None),
    }

    @classmethod
    def validate(cls, obj, raiseException=False, *args, **kwargs):
        if "dtend" in obj.contents and "duration" in obj.contents:
            if raiseException:
                m = "VAVAILABILITY components cannot contain both DTEND and DURATION components"
                raise ValidationError(m, code="conflicting-properties", property_name="DURATION")
            return False
        else:
            return super(VAvailability, cls).validate(obj, raiseException, *args, **kwargs)


registerBehavior(VAvailability)


class Available(RecurringBehavior):
    """
    Event behavior.
    """

    name = "AVAILABLE"
    sortFirst = ("uid", "recurrence-id", "dtstart", "duration", "dtend")
    description = "Defines a period of time in which a user is normally available."
    knownChildren = {
        "DTSTAMP": (1, 1, None),  # min, max, behaviorRegistry id
        "DTSTART": (1, 1, None),
        "UID": (1, 1, None),
        "DTEND": (0, 1, None),  # NOTE: One of DtEnd or
        "DURATION": (0, 1, None),  # Duration must appear, but not both
        "CREATED": (0, 1, None),
        "LAST-MODIFIED": (0, 1, None),
        "RECURRENCE-ID": (0, 1, None),
        "RRULE": (0, 1, None),
        "SUMMARY": (0, 1, None),
        "CATEGORIES": (0, None, None),
        "COMMENT": (0, None, None),
        "CONTACT": (0, None, None),
        "EXDATE": (0, None, None),
        "RDATE": (0, None, None),
    }

    @classmethod
    def validate(cls, obj, raiseException=False, *args, **kwargs):
        has_dtend = "dtend" in obj.contents
        has_duration = "duration" in obj.contents
        if has_dtend and has_duration:
            if raiseException:
                m = "AVAILABLE components cannot contain both DTEND and DURATION properties"
                raise ValidationError(m, code="conflicting-properties", property_name="DURATION")
            return False
        elif not (has_dtend or has_duration):
            if raiseException:
                m = "AVAILABLE components must contain one of DTEND or DURATION properties"
                raise ValidationError(m, code="missing-required")
            return False
        else:
            return super(Available, cls).validate(obj, raiseException, *args, **kwargs)


registerBehavior(Available)


class Duration(behavior.Behavior):
    """
    Behavior for Duration ContentLines.  Transform to datetime.timedelta.
    """

    name = "DURATION"
    hasNative = True
    invalidValueCode = "invalid-duration"

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a datetime.timedelta.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        obj.value = obj.value
        if obj.value == "":
            return obj
        else:
            deltalist = stringToDurations(obj.value)
            # When can DURATION have multiple durations?  For now:
            if len(deltalist) == 1:
                obj.value = deltalist[0]
                return obj
            else:
                raise InvalidValueError("DURATION must have a single duration string.", code="invalid-duration")

    @staticmethod
    def valueFromText(text):
        """The Python value for text set from code; raises an error if it isn't a valid one."""
        durations = stringToDurations(text, strict=True)
        if len(durations) != 1:
            raise ValueError("expected a DURATION, such as PT15M")
        return durations[0]

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the datetime.timedelta in obj.value with an RFC2445 string.
        """
        if not obj.isNative:
            return obj
        obj.isNative = False
        obj.value = timedeltaToString(obj.value)
        return obj


registerBehavior(Duration)


class Trigger(behavior.Behavior):
    """
    DATE-TIME or DURATION
    """

    name = "TRIGGER"
    description = "This property specifies when an alarm will trigger."
    hasNative = True
    invalidValueCode = "invalid-duration"
    forceUTC = True

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a timedelta or datetime.
        """
        if obj.isNative:
            return obj
        value = getattr(obj, "value_param", "DURATION").upper()
        if hasattr(obj, "value_param"):
            del obj.value_param
        if obj.value == "":
            obj.isNative = True
            return obj
        elif value == "DURATION":
            try:
                return Duration.transformToNative(obj)
            except ParseError:
                logger.warning(
                    "TRIGGER not recognized as DURATION, trying "
                    "DATE-TIME, because iCal sometimes exports "
                    "DATE-TIMEs without setting VALUE=DATE-TIME"
                )
                try:
                    obj.isNative = False
                    dt = DateTimeBehavior.transformToNative(obj)
                    return dt
                except (ParseError, ValueError) as e:
                    msg = "TRIGGER with no VALUE not recognized as DURATION or as DATE-TIME"
                    raise InvalidValueError(msg, code="invalid-duration") from e
        elif value == "DATE-TIME":
            # TRIGGERs with DATE-TIME values must be in UTC, we could validate
            # that fact, for now we take it on faith.
            return DateTimeBehavior.transformToNative(obj)
        else:
            raise InvalidValueError("VALUE must be DURATION or DATE-TIME", code="invalid-value")

    @staticmethod
    def valueFromText(text):
        """The Python value for text set from code; raises an error if it isn't a valid one."""
        if isDuration(text):
            return Duration.valueFromText(text)
        return stringToDateTime(text, strict=True)

    @staticmethod
    def transformFromNative(obj):
        if type(obj.value) is datetime.datetime:
            obj.value_param = "DATE-TIME"
            return UTCDateTimeBehavior.transformFromNative(obj)
        elif type(obj.value) is datetime.timedelta:
            return Duration.transformFromNative(obj)
        else:
            raise NativeValueError("Native TRIGGER values must be timedelta or datetime", code="invalid-value")


registerBehavior(Trigger)


class PeriodBehavior(behavior.Behavior):
    """
    A list of (date-time, timedelta) tuples.
    """

    hasNative = True
    invalidValueCode = "invalid-date"

    @staticmethod
    def transformToNative(obj):
        """
        Convert comma separated periods into tuples.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        if obj.value == "":
            obj.value = []
            return obj
        tzinfo = getTzid(getattr(obj, "tzid_param", None))
        obj.value = _readEach(obj.value.split(","), lambda x: stringToPeriod(x, tzinfo))
        return obj

    @staticmethod
    def valueFromText(text):
        """The Python value for text set from code; raises an error if it isn't a valid one."""
        return [stringToPeriod(item) for item in text.split(",")]

    @classmethod
    def transformFromNative(cls, obj):
        """
        Convert the list of tuples in obj.value to strings.
        """
        if obj.isNative:
            obj.isNative = False
            transformed = []
            for tup in obj.value:
                transformed.append(periodToString(tup, cls.forceUTC))
            if transformed:
                tzid = TimezoneComponent.registerTzinfo(tup[0].tzinfo)  # pylint:disable=W0631
                if not cls.forceUTC and tzid is not None:
                    obj.params["TZID"] = [tzid]

            obj.value = ",".join(transformed)
            if cls.forceUTC and transformed and tup[0].tzinfo is not None:  # pylint:disable=W0631
                _removeTzid(obj)

        return obj


class FreeBusy(PeriodBehavior):
    """
    Free or busy period of time, must be specified in UTC.
    """

    name = "FREEBUSY"
    forceUTC = True


registerBehavior(FreeBusy, "FREEBUSY")


class RRule(behavior.Behavior):
    """
    Dummy behavior to avoid having RRULEs being treated as text lines (and thus
    having semi-colons inaccurately escaped).
    """


registerBehavior(RRule, "RRULE")
registerBehavior(RRule, "EXRULE")

# ------------------------ Registration of common classes ----------------------
utcDateTimeList = ["LAST-MODIFIED", "CREATED", "COMPLETED", "DTSTAMP"]
list(map(lambda x: registerBehavior(UTCDateTimeBehavior, x), utcDateTimeList))

dateTimeOrDateList = ["DTEND", "DTSTART", "DUE", "RECURRENCE-ID"]
list(map(lambda x: registerBehavior(DateOrDateTimeBehavior, x), dateTimeOrDateList))

registerBehavior(MultiDateBehavior, "RDATE")
registerBehavior(MultiDateBehavior, "EXDATE")

textList = [
    "CALSCALE",
    "METHOD",
    "PRODID",
    "CLASS",
    "COMMENT",
    "DESCRIPTION",
    "LOCATION",
    "STATUS",
    "SUMMARY",
    "TRANSP",
    "CONTACT",
    "RELATED-TO",
    "UID",
    "ACTION",
    "BUSYTYPE",
]
list(map(lambda x: registerBehavior(TextBehavior, x), textList))
# URIs (see VCalendarComponentBehavior.valueTypes): not escaped, but given
# TextBehavior so a value escaped by an older version is unescaped when read.
# ATTACH too: a BASE64 attachment is read as bytes, as IMAGE's is.
list(map(lambda x: registerBehavior(TextBehavior, x), ["ATTACH", "URL", "TZURL"]))

list(map(lambda x: registerBehavior(MultiTextBehavior, x), ["CATEGORIES", "RESOURCES"]))
registerBehavior(SemicolonMultiTextBehavior, "REQUEST-STATUS")


# ------------------------ Serializing helper functions ------------------------
def numToDigits(num, places):
    """
    Helper, for converting numbers to textual digits.
    """
    s = str(num)
    if len(s) < places:
        return ("0" * (places - len(s))) + s
    elif len(s) > places:
        return s[-places:]
    else:
        return s


def timedeltaToString(delta):
    """
    Convert timedelta to an ical DURATION.
    """
    if delta.days == 0:
        sign = 1
    else:
        sign = delta.days / abs(delta.days)
    delta = abs(delta)
    days = delta.days
    hours = int(delta.seconds / 3600)
    minutes = int((delta.seconds % 3600) / 60)
    seconds = int(delta.seconds % 60)

    output = ""
    if sign == -1:
        output += "-"
    output += "P"
    if days:
        output += f"{days}D"
    if hours or minutes or seconds:
        output += "T"
    elif not days:  # Deal with zero duration
        output += "T0S"
    if hours:
        output += f"{hours}H"
    if minutes or (hours and seconds):  # RFC 5545 doesn't allow "PT1H5S"
        output += f"{minutes}M"
    if seconds:
        output += f"{seconds}S"
    return output


def timeToString(dateOrDateTime) -> str:
    """
    Wraps dateToString and dateTimeToString, returning the results
    of either based on the type of the argument
    """
    if hasattr(dateOrDateTime, "hour"):
        return dateTimeToString(dateOrDateTime)
    return dateToString(dateOrDateTime)


def dateToString(date) -> str:
    return f"{date.year:04d}{date.month:02d}{date.day:02d}"


def datetimeYears(value):
    """
    Return the years of the datetimes in a property value.

    The value may be a datetime, a list of datetimes, or a list of PERIOD
    tuples. Anything else, such as a DATE or an unparsed string, is ignored.
    """
    values = value if isinstance(value, list) else [value]
    years = []
    for item in values:
        parts = item if isinstance(item, tuple) else (item,)
        for part in parts:
            if isinstance(part, datetime.datetime):
                years.append(part.year)
    return years


def vtimezoneYears(years):
    """
    Return the (start, end) years a generated VTIMEZONE must cover.

    The default range is kept unless a datetime needs more. The range
    starts a year before the earliest datetime, so the observance already
    in effect on its January 1 is defined; in the southern hemisphere that
    is daylight time. The start year is not earlier than 1900, which bounds
    the cost. The end year is capped at 2037, after which pytz knows no
    transitions; the last rule then stays open-ended.
    """
    start, end = VTIMEZONE_START_YEAR, VTIMEZONE_END_YEAR
    if years:
        start = max(VTIMEZONE_MIN_START_YEAR, min(start, min(years) - 1))
        end = max(end, min(max(years), VTIMEZONE_MAX_END_YEAR))
    return start, end


def _checkRecurrenceRule(rule, text):
    """
    Raise RecurrenceError for an event's rule that dateutil would search in vain.

    An INTERVAL below 1 never moves on from DTSTART, and dateutil looks for a
    date such as 30 February up to the year 9999.  This checks dateutil's
    parsed rule, not the text, so they can't disagree about what it says.
    """
    # Several rules in one value would be read as an rruleset
    if not isinstance(rule, rrule.rrule) or rule._interval < 1:
        raise RecurrenceError(f"Invalid recurrence rule: {text[:80]}", code="invalid-rule")
    months = [m for m in rule._bymonth or range(1, 13) if 1 <= m <= 12]
    longest = max([MONTH_DAYS[m - 1] for m in months] or [0])
    # Not a day that dateutil took from DTSTART: such rules are cheap to search
    days = [abs(d) for d in rule._original_rule.get("bymonthday") or ()]
    if min(days or [1]) > longest:
        raise RecurrenceError(f"Recurrence rule never matches: {text[:80]}", code="rule-never-matches")


def localUntil(rule, offsetfrom):
    """
    Express a UTC UNTIL in an observance RRULE as local time.

    RFC 5545 requires UNTIL in a VTIMEZONE RRULE to be UTC, while the
    observance's DTSTART is local time in its TZOFFSETFROM offset.
    Onsets are found in local time, and comparing the UTC UNTIL to them as
    if it were local too would, east of UTC, drop the rule's final onset.
    Converting UNTIL to local time first gives the comparison RFC 5545
    intends.

    Only offsets east of UTC are converted. West of UTC the conversion
    moves UNTIL earlier, which would change how existing VTIMEZONEs read
    when a client wrote UNTIL as local time marked with Z. Return rule
    unchanged if it has no UTC UNTIL or offsetfrom cannot be parsed.
    """
    match = OFFSET_RE.match(str(offsetfrom).strip())
    if not match:
        return rule
    sign, hours, minutes, seconds = match.groups()
    delta = datetime.timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    if sign == "-" or not delta:
        return rule

    def toLocal(until):
        try:
            utc_until = datetime.datetime.strptime(until.group(2), "%Y%m%dT%H%M%S")
            local_until = utc_until + delta
        except (ValueError, OverflowError):
            return until.group(0)
        return until.group(1) + dateTimeToString(local_until)

    return UTC_UNTIL_RE.sub(toLocal, rule)


def _offsetToDelta(offset):
    """Read an RFC 5545 UTC-OFFSET.  The sign may be missing."""
    match = re.fullmatch(r"([+-]?)([0-9]{2})([0-9]{2})([0-9]{2})?", str(offset).strip())
    if not match:
        raise InvalidValueError(f"'{offset}' is not a valid UTC-OFFSET", code="invalid-offset")
    sign, hours, minutes, seconds = match.groups()
    delta = datetime.timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    if delta >= datetime.timedelta(days=1):
        raise InvalidValueError(f"'{offset}' is not a valid UTC-OFFSET", code="invalid-offset")
    return -delta if sign == "-" else delta


def _readObservance(component):
    """Make an Observance from a STANDARD or DAYLIGHT component."""

    def last(name):
        lines = component.contents.get(name)
        if not lines:
            raise ParseError(
                f"A VTIMEZONE's {component.name} component must have a {name.upper()}",
                code="missing-required",
                property_name=name.upper(),
            )
        return lines[-1]

    def read(line, function, code="invalid-date"):
        """Return function(line.value); an error says which line it's for."""
        try:
            return function(line.value)
        except ParseError as e:
            e.locate(line)
            raise
        except (ValueError, TypeError) as e:
            raise unreadableValue(line, e, code) from e

    def local(value):
        """Read an onset, whether or not its line has been made native."""
        if isinstance(value, str):
            value = value.strip()
            value = stringToDateTime(value) if "T" in value.upper() else stringToDate(value)
        if isinstance(value, tuple):  # a period
            value = value[0]
        if not isinstance(value, datetime.datetime):
            value = datetime.datetime.combine(value, datetime.time())
        return value.replace(tzinfo=None)

    def localList(values):
        if isinstance(values, str):
            values = [value.split("/")[0] for value in values.split(",") if value.strip()]
        return [local(value) for value in values]

    start = read(last("dtstart"), local)
    offsetfrom = last("tzoffsetfrom")
    tzname = component.contents.get("tzname")
    return Observance(
        isdst=component.name.upper() == "DAYLIGHT",
        start=start,
        offsetfrom=read(offsetfrom, _offsetToDelta),
        offsetto=read(last("tzoffsetto"), _offsetToDelta),
        name=toUnicode(tzname[-1].value) if tzname else None,
        rules=[
            read(line, lambda rule: YearlyRule(localUntil(rule, offsetfrom.value), start), "invalid-rule")
            for line in component.contents.get("rrule", ())
        ],
        rdates=[onset for line in component.contents.get("rdate", ()) for onset in read(line, localList)],
    )


def dateTimeToString(dateTime, convertToUTC=False) -> str:
    """Format a DATE-TIME, optionally converting it to UTC first."""
    if dateTime.tzinfo and convertToUTC:
        dateTime = dateTime.astimezone(utc)

    datestr = f"{dateToString(dateTime)}T{dateTime.hour:02d}{dateTime.minute:02d}{dateTime.second:02d}"

    if tzinfo_eq(dateTime.tzinfo, utc):
        datestr += "Z"
    return datestr


def deltaToOffset(delta):
    """Format an RFC 5545 UTC-OFFSET, including seconds when present."""
    magnitude = abs(delta)
    if magnitude.days or magnitude.microseconds:
        raise ValueError("UTC-OFFSET requires a whole-second offset of less than 24 hours")
    hours, remainder = divmod(magnitude.seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    sign = "-" if delta < ZERO_DELTA else "+"
    offset = f"{sign}{hours:02d}{minutes:02d}"
    return offset + f"{seconds:02d}" if seconds else offset


def periodToString(period, convertToUTC=False):
    txtstart = dateTimeToString(period[0], convertToUTC)
    if isinstance(period[1], datetime.timedelta):
        txtend = timedeltaToString(period[1])
    else:
        txtend = dateTimeToString(period[1], convertToUTC)
    return txtstart + "/" + txtend


# ----------------------- Parsing functions ------------------------------------
def isDuration(s):
    s = s.upper()
    return (s.find("P") != -1) and (s.find("P") < 2)


NOT_A_DATE = "expected a DATE, such as 20260131"
NOT_A_DATE_TIME = "expected a DATE-TIME, such as 20260131T090000"


def _readEach(texts, function):
    """Return [function(text) for each text]; if there are several, an error says which one it's for."""
    values = []
    for text in texts:
        try:
            values.append(function(text))
        except ValueError as e:
            if len(texts) == 1:
                raise
            raise ValueError(f"{text!r:.40}: {e}") from e
    return values


def stringToDate(s, strict=False):
    if strict and not re.fullmatch(r"[0-9]{8}", s):
        raise InvalidValueError(NOT_A_DATE, code="invalid-date")
    try:
        year = int(s[0:4])
        month = int(s[4:6])
        day = int(s[6:8])
    except ValueError as e:
        raise ValueError(NOT_A_DATE) from e
    return datetime.date(year, month, day)


def stringToDateTime(s, tzinfo=None, strict=False):
    """
    Returns datetime.datetime object.
    """
    if strict and not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z?", s):
        raise InvalidValueError(NOT_A_DATE_TIME, code="invalid-date")
    if not strict:
        s = s.strip()

    try:
        year = int(s[0:4])
        month = int(s[4:6])
        day = int(s[6:8])
        hour = int(s[9:11])
        minute = int(s[11:13])
        second = int(s[13:15])
        if len(s) > 15 and s[15] == "Z":
            tzinfo = getTzid("UTC")
    except TypeError as e:
        raise InvalidValueError(f"'{s}' is not a valid DATE-TIME", code="invalid-date") from e
    except ValueError as e:
        raise ValueError(NOT_A_DATE_TIME) from e
    if strict and year == 0:
        raise InvalidValueError("a DATE-TIME's year can't be 0", code="invalid-date")
    # Google Calendar has written a year of 0 in real feeds
    year = year or 2000
    if second == 60:
        # A positive leap second.  datetime can't hold one, and RFC 5545 3.3.12
        # says "Implementations that do not support leap seconds SHOULD
        # interpret the second 60 as equivalent to the second 59".
        second = 59
    if tzinfo is not None and hasattr(tzinfo, "localize"):  # Cater for pytz tzinfo instanes
        return tzinfo.localize(datetime.datetime(year, month, day, hour, minute, second))
    return datetime.datetime(year, month, day, hour, minute, second, 0, tzinfo)


# DQUOTE included to work around iCal's penchant for backslash escaping it,
# although it isn't actually supposed to be escaped according to rfc2445 TEXT
escapableCharList = '\\;,Nn"'


def stringToTextValues(s, listSeparator=",", charList=None, strict=False):
    """
    Returns list of strings.

    Empty values are kept, wherever they are: "a," is ["a", ""].
    """
    if charList is None:
        charList = escapableCharList

    def escapableChar(c):
        return c in charList

    def error(msg):
        if strict:
            raise InvalidValueError(msg, code="invalid-value")
        logging.error(msg)

    # vars which control state machine
    charIterator = enumerate(s)
    state = "read normal"

    current = []
    results = []

    while True:
        try:
            _, char = next(charIterator)
        except StopIteration:
            char = "eof"

        if state == "read normal":
            if char == "\\":
                state = "read escaped char"
            elif char == listSeparator:
                state = "read normal"
                current = "".join(current)
                results.append(current)
                current = []
            elif char == "eof":
                state = "end"
            else:
                state = "read normal"
                current.append(char)

        elif state == "read escaped char":
            if char == "eof":
                # a lone backslash at the end of the value: keep it as it is
                state = "end"
                current.append("\\")
            elif escapableChar(char):
                state = "read normal"
                if char in "nN":
                    current.append("\n")
                else:
                    current.append(char)
            else:
                state = "read normal"
                # leave unrecognized escaped characters for later passes
                current.append("\\" + char)

        elif state == "end":  # an end state
            results.append("".join(current))
            return results

        elif state == "error":  # an end state
            return results

        else:
            state = "error"
            error(f"unknown state: '{state}' reached in {s}")


def stringToDurations(s, strict=False):
    """
    Returns list of timedelta objects.
    """

    def makeTimedelta(sign, week, day, hour, minute, sec):
        if sign == "-":
            sign = -1
        else:
            sign = 1
        week = int(week)
        day = int(day)
        hour = int(hour)
        minute = int(minute)
        sec = int(sec)
        return sign * datetime.timedelta(weeks=week, days=day, hours=hour, minutes=minute, seconds=sec)

    def error(msg):
        raise InvalidValueError(msg, code="invalid-duration")

    # vars which control state machine
    charIterator = enumerate(s)
    state = "start"

    durations = []
    current = ""
    sign = None
    week = 0
    day = 0
    hour = 0
    minute = 0
    sec = 0

    while True:
        try:
            _, char = next(charIterator)
        except StopIteration:
            char = "eof"

        if state == "start":
            if char == "+":
                state = "start"
                sign = char
            elif char == "-":
                state = "start"
                sign = char
            elif char.upper() == "P":
                state = "read field"
            elif char == "eof":
                state = "error"
                error("got end-of-line while reading in duration: " + s)
            elif char in string.digits:
                state = "read field"
                current = current + char  # update this part when updating "read field"
            else:
                state = "error"
                error(f"got unexpected character {char} reading in duration: {s}")

        elif state == "read field":
            if char in string.digits:
                state = "read field"
                current = current + char  # update part above when updating "read field"
            elif char.upper() == "T":
                state = "read field"
            elif char.upper() == "W":
                state = "read field"
                week = current
                current = ""
            elif char.upper() == "D":
                state = "read field"
                day = current
                current = ""
            elif char.upper() == "H":
                state = "read field"
                hour = current
                current = ""
            elif char.upper() == "M":
                state = "read field"
                minute = current
                current = ""
            elif char.upper() == "S":
                state = "read field"
                sec = current
                current = ""
            elif char == ",":
                state = "start"
                durations.append(makeTimedelta(sign, week, day, hour, minute, sec))
                current = ""
                sign = None
                week = 0
                day = 0
                hour = 0
                minute = 0
                sec = 0
            elif char == "eof":
                state = "end"
            else:
                state = "error"
                error("got unexpected character reading in duration: " + s)

        elif state == "end":  # an end state
            if sign or week or day or hour or minute or sec:
                durations.append(makeTimedelta(sign, week, day, hour, minute, sec))
            return durations

        elif state == "error":  # an end state
            error("in error state")
            return durations

        else:
            state = "error"
            error(f"unknown state: '{state}' reached in {s}")


def parseDtstart(contentline, allowSignatureMismatch=False):
    """
    Convert a contentline's value into a date or date-time.

    A variety of clients don't serialize dates with the appropriate VALUE
    parameter, so rather than failing on these (technically invalid) lines,
    if allowSignatureMismatch is True, try to parse both varieties.
    """
    tzinfo = getTzid(getattr(contentline, "tzid_param", None))
    valueParam = getattr(contentline, "value_param", "DATE-TIME").upper()
    if valueParam == "DATE":
        return stringToDate(contentline.value)
    elif valueParam == "DATE-TIME":
        try:
            return stringToDateTime(contentline.value, tzinfo)
        except (ParseError, ValueError) as e:
            if not allowSignatureMismatch:
                raise
            try:
                return stringToDate(contentline.value)
            except ValueError:
                raise e from None
    return None


def _splitPeriod(s):
    """Split a PERIOD into its start and its end or duration."""
    values = s.split("/")
    if len(values) < 2:
        raise ValueError("expected a PERIOD, such as 20260131T090000Z/PT1H")
    return values[0], values[1]


def stringToPeriod(s, tzinfo=None):
    valStart, valEnd = _splitPeriod(s)
    start = stringToDateTime(valStart, tzinfo)
    if isDuration(valEnd):  # period-start = date-time "/" dur-value
        delta = stringToDurations(valEnd)[0]
        return start, delta
    else:
        return start, stringToDateTime(valEnd, tzinfo)


def includes_dst_offset(tz_info: datetime.tzinfo, dt: datetime.datetime) -> bool:
    """Returns True if imezone includes a DST offset at specified moment

    @param tz_info: Concrete timezone to use for check
    @param dt: Datetime instant to check for Daylight Savings Time
    @returns True if instant includes a DST offset, False otherwise."""

    if dt.tzinfo is not None:
        raise ValueError("Must use naive datetime for 'dt' parameter")

    try:
        # None, as datetime.timezone returns, means that DST isn't known to apply
        return tz_info.dst(dt) not in (None, ZERO_DELTA)
    except pytz.NonExistentTimeError:
        return True  # entering daylight time
    except pytz.AmbiguousTimeError:
        return False  # entering standard time


def omits_dst_offset(tz_info: datetime.tzinfo, dt: datetime.datetime) -> bool:
    """Return True if timezone does NOT include a DST offset at specified moment

    @param tz_info: Concrete timezone to use for check
    @param dt: Naive datetime instant to check for Daylight Savings Time
    @returns True if instant DOES NOT include a DST offset, False otherwise."""

    if dt.tzinfo is not None:
        raise ValueError("Must use naive datetime for 'dt' parameter")

    try:
        return tz_info.dst(dt) in (None, ZERO_DELTA)
    except pytz.NonExistentTimeError:
        return False  # entering daylight time
    except pytz.AmbiguousTimeError:
        return True  # entering standard time


def first_transition(tzinfo, iterDates, test):
    """
    Return the last date not matching test, or None if all tests matched.
    """
    result = None
    for dt in iterDates:
        if not test(tzinfo, dt):
            result = dt
        else:
            if result is not None:
                return result
    return result  # may be None


def getTransition(transitionTo, year, tzinfo):
    """
    Return the datetime of the transition to/from DST, or None.
    """

    def generateDates(year, month=None, day=None):
        """
        Iterate over possible dates with unspecified values.
        """
        months = range(1, 13)
        days = range(1, 32)
        hours = range(24)
        if month is None:
            for _month in months:
                yield datetime.datetime(year, _month, 1, fold=1)
        elif day is None:
            for _day in days:
                try:
                    yield datetime.datetime(year, month, _day, fold=1)
                except ValueError:
                    pass
        else:
            for hour in hours:
                yield datetime.datetime(year, month, day, hour, fold=1)

    assert transitionTo in ("daylight", "standard")
    test = includes_dst_offset if transitionTo == "daylight" else omits_dst_offset
    newyear = datetime.datetime(year, 1, 1)
    monthDt = first_transition(tzinfo, generateDates(year), test)
    if monthDt is None:
        return newyear
    elif monthDt.month == 12:
        return None
    else:
        # there was a good transition somewhere in a non-December month
        month = monthDt.month
        day = first_transition(tzinfo, generateDates(year, month), test).day
        uncorrected = first_transition(tzinfo, generateDates(year, month, day), test)
        if transitionTo == "standard":
            # assuming tzinfo.dst returns a new offset for the first
            # possible hour, we need to add one hour for the offset change
            # and another hour because firstTransition returns the hour
            # before the transition
            return uncorrected + datetime.timedelta(hours=2)
        else:
            return uncorrected + datetime.timedelta(hours=1)


def getOffsetChanges(year, tzinfo):
    """
    Find every change of UTC offset or DST in a year.

    getTransition() finds at most one start and one end of DST, so it misses a
    zone moving its offset while DST stays off (or on), as Moscow did in 2011
    and 2014, and any further transitions, as when Morocco pauses DST for
    Ramadan.  Return a list of dictionaries, one for each change, where onset
    is the naive local time in the old offset, dst is the new dst(), and
    samedst is True if the change leaves dst() as it was.  The zone is sampled
    weekly, so a change undone within a week is missed.  If the zone can't be
    sampled, return an empty list.
    """
    second = datetime.timedelta(seconds=1)
    week = datetime.timedelta(weeks=1)

    def state_at(instant):
        local = instant.astimezone(tzinfo)
        return local.utcoffset(), local.dst()

    def to_utc(local):
        return (local - tzinfo.utcoffset(local)).replace(tzinfo=datetime.timezone.utc)

    changes = []
    try:
        newyear = datetime.datetime(year, 1, 1)
        low = to_utc(newyear)
        state = state_at(low)
        if state[0] != tzinfo.utcoffset(newyear):
            # the offset at New Year isn't the one in effect
            return []
        end = to_utc(datetime.datetime(year + 1, 1, 1)) - second
        samples = [low + week * n for n in range(1, 53) if low + week * n < end]
        for sample in samples + [end]:
            while state_at(sample) != state:
                # bisect to the first second with a new state
                high = sample
                while high - low > second:
                    middle = low + (high - low) // 2
                    if state_at(middle) == state:
                        low = middle
                    else:
                        high = middle
                offset, dst = state_at(high)
                changes.append(
                    {
                        "onset": high.replace(tzinfo=None) + state[0],
                        "offsetfrom": state[0],
                        "offset": offset,
                        "name": high.astimezone(tzinfo).tzname(),
                        "dst": dst,
                        "samedst": dst == state[1],
                    }
                )
                state = offset, dst
                low = high
            low = sample
    except (ValueError, OverflowError, TypeError, pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
        # e.g. a tzinfo whose utcoffset() is None, or that can't convert
        # from UTC because its dst() is None, or a pytz zone in which the
        # next New Year's midnight is ambiguous or doesn't exist
        return []
    return changes


def changeRule(onset, offsetfrom, offset, name, **_):
    """
    A settzinfo() rule for the change of offset at onset, a naive local time.
    """
    week = datetime.timedelta(weeks=1)
    fromLastWeek = 1
    while (onset + week * fromLastWeek).month == onset.month:
        fromLastWeek += 1
    return {
        "end": None,  # None, or an integer year
        "start": onset,  # the datetime of transition
        "last": onset,
        "month": onset.month,
        "weekday": onset.weekday(),
        "hour": onset.hour,
        "name": name,
        "plus": int((onset.day - 1) / 7 + 1),  # nth week of the month
        "minus": fromLastWeek,  # nth from last week
        "offset": offset,
        "offsetfrom": offsetfrom,
    }


def allYearRule(newyear, tzinfo):
    """
    A settzinfo() rule for the offset in effect at New Year.
    """
    return {
        "end": None,
        "start": newyear,
        "month": 1,
        "weekday": None,
        "hour": None,
        "plus": None,
        "minus": None,
        "name": tzinfo.tzname(newyear),
        "offset": tzinfo.utcoffset(newyear),
        "offsetfrom": tzinfo.utcoffset(newyear),
    }


def transitionRule(transitionTo, transition, tzinfo):
    """
    A settzinfo() rule for a transition found by getTransition().
    """
    try:
        old_offset = tzinfo.utcoffset(transition - twoHours)
        name = tzinfo.tzname(transition.replace(fold=1))
        offset = tzinfo.utcoffset(transition.replace(fold=1))
    except (pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
        # guaranteed that tzinfo is a pytz timezone
        is_dst = transitionTo == "daylight"
        old_offset = tzinfo.utcoffset(transition - twoHours, is_dst=is_dst)
        name = tzinfo.tzname(transition, is_dst=is_dst)
        offset = tzinfo.utcoffset(transition, is_dst=is_dst)
    return changeRule(transition, old_offset, offset, name)


def writeIrregularYear(completed, working, changes, newyear, tzinfo=None):
    """
    End settzinfo()'s rules in effect, and add a rule for each of a year's changes.

    tzinfo is only given for the first year, which needs its first offset too.
    """
    for transitionTo, oldrule in working.items():
        if oldrule is not None:
            completed[transitionTo].append(dict(oldrule, end=newyear.year - 1))
            working[transitionTo] = None
    if tzinfo is not None:
        transitionTo = "daylight" if tzinfo.dst(newyear) else "standard"
        completed[transitionTo].append(dict(allYearRule(newyear, tzinfo), end=newyear.year))
    for change in changes:
        transitionTo = "daylight" if change["dst"] else "standard"
        completed[transitionTo].append(dict(changeRule(**change), end=newyear.year))


def transitionsCoverChanges(transitions, changes, newyear):
    """
    Whether getTransition()'s results for a year tell all of its changes.

    Changes that leave dst() as it was only count in a year in which DST also
    starts or ends, because settzinfo() handles them itself in other years.
    """
    if all(change["samedst"] for change in changes):
        return True
    found = sorted(transition for transition in transitions if transition not in (None, newyear))
    # getTransition() rounds to the hour, so the times can differ a little
    day = datetime.timedelta(days=1)
    return len(found) == len(changes) and all(
        abs(transition - change["onset"]) < day for transition, change in zip(found, changes)
    )


def tzinfo_eq(tzinfo1, tzinfo2, startYear=None, endYear=None):
    """Compare identical zones or known fixed-offset zones by default.

    If either year is supplied, compare offsets and transitions in that range.
    An omitted start or end year defaults to 2000 or 2020, respectively.
    """
    if tzinfo1 == tzinfo2:
        return True
    if tzinfo1 is None or tzinfo2 is None:
        return False
    if startYear is not None or endYear is not None:
        return _tzinfo_eq_in_years(
            tzinfo1, tzinfo2, 2000 if startYear is None else startYear, 2020 if endYear is None else endYear
        )

    fixed_types = (datetime.timezone, tz.tzoffset, tz.tzutc, type(getattr(pytz, "UTC", None)))
    utc_zone_keys = {"UTC", "Etc/UTC", "Etc/GMT", "GMT"}
    for zone in (tzinfo1, tzinfo2):
        if not isinstance(zone, fixed_types) and not (
            isinstance(zone, zoneinfo.ZoneInfo) and zone.key in utc_zone_keys
        ):
            return False
    try:
        offsets = tzinfo1.utcoffset(None), tzinfo2.utcoffset(None)
    except (TypeError, ValueError):
        return False
    return offsets[0] is not None and offsets[0] == offsets[1]


def _tzinfo_eq_in_years(tzinfo1, tzinfo2, startYear, endYear):
    def offset_at(tzinfo, dt, is_dst=False):
        try:
            return tzinfo.utcoffset(dt.replace(fold=1))
        except (pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
            return tzinfo.utcoffset(dt, is_dst=is_dst)

    def dt_test(dt, is_dst=False):
        if dt is None:
            return True
        return offset_at(tzinfo1, dt, is_dst) == offset_at(tzinfo2, dt, is_dst)

    if not dt_test(datetime.datetime(startYear, 1, 1)):
        return False
    for year in range(startYear, endYear):
        for transitionTo in "daylight", "standard":
            t1 = getTransition(transitionTo, year, tzinfo1)
            t2 = getTransition(transitionTo, year, tzinfo2)
            if t1 != t2 or not dt_test(t1, transitionTo == "daylight"):
                return False
    return True


# ------------------- Testing and running functions ----------------------------
if __name__ == "__main__":
    import tests

    tests._test()
