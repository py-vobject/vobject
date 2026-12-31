"""Which RRULEs a VTIMEZONE may have, the onsets they give, and what a lookup costs."""

import copy
import datetime
import pickle

import dateutil.rrule
import pytest

import vobject
from vobject.vtimezone import MAX_RULES, YearlyRule, to_seconds

UTC = datetime.timezone.utc
ONE_HOUR = datetime.timedelta(hours=1)
TWO_HOURS = datetime.timedelta(hours=2)


def observance(name, start, rule=None, offsets=("+0200", "+0100")):
    return (
        f"BEGIN:{name}\r\nDTSTART:{start}\r\n"
        + (f"RRULE{rule if rule[0] in ':;' else ':' + rule}\r\n" if rule else "")
        + f"TZOFFSETFROM:{offsets[0]}\r\nTZOFFSETTO:{offsets[1]}\r\nTZNAME:{name[:3]}\r\nEND:{name}\r\n"
    )


def calendar(*observances):
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VTIMEZONE\r\nTZID:X\r\n" + "".join(observances) + "END:VTIMEZONE\r\n"
        "BEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20260101T000000Z\r\nDTSTART;TZID=X:20260115T120000\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


def with_rule(rule, start="19701025T030000"):
    return calendar(
        observance("STANDARD", start, rule),
        observance("DAYLIGHT", "19700329T020000", "FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", ("+0100", "+0200")),
    )


def numbers(count):
    return ",".join(str(i) for i in range(count))


REFUSED = [
    # frequent
    "FREQ=SECONDLY",
    "FREQ=MINUTELY",
    "FREQ=HOURLY",
    "FREQ=DAILY",
    "FREQ=WEEKLY",
    "FREQ=MONTHLY",
    "FREQ=SECONDLY;COUNT=1",
    "FREQ=SECONDLY;UNTIL=19701025T030000Z",
    "FREQ=SECONDLY;BYMONTH=2;BYMONTHDAY=30",
    # several onsets a year
    f"FREQ=YEARLY;BYHOUR={numbers(24)};BYMINUTE={numbers(60)};BYSECOND={numbers(60)}",
    "FREQ=YEARLY;BYSECOND=0,1",
    "FREQ=YEARLY;BYDAY=SU",
    "FREQ=YEARLY;BYMONTH=10;BYDAY=SU",
    "FREQ=YEARLY;BYMONTH=3,10;BYDAY=-1SU",
    "FREQ=YEARLY;BYMONTH=10;BYDAY=1SU,2SU",
    "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=1,2",
    "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=1,8",
    "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=1,-1",
    # never
    "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30",
    "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=32",
    "FREQ=YEARLY;BYMONTH=13;BYDAY=1SU",
    "FREQ=YEARLY;BYMONTH=10;BYDAY=6SU",
    "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29;INTERVAL=4",
    "FREQ=YEARLY;BYMONTH=2;BYDAY=5SU;INTERVAL=4",
    "FREQ=YEARLY;BYYEARDAY=366;INTERVAL=4",
    "FREQ=YEARLY;BYMONTH=10;BYDAY=5SU;INTERVAL=400",
    # more than 40 times in a row without a match
    "FREQ=YEARLY;BYMONTH=2;BYDAY=5SU;INTERVAL=57",
    # out of range or malformed
    "FREQ=YEARLY;INTERVAL=0",
    "FREQ=YEARLY;INTERVAL=-1",
    "FREQ=YEARLY;INTERVAL=" + "9" * 5000,
    "FREQ=YEARLY;COUNT=0",
    "FREQ=YEARLY;COUNT=-1",
    "FREQ=YEARLY;UNTIL=someday",
    "FREQ=YEARLY;UNTIL=20250230T000000",
    "FREQ=YEARLY;BYHOUR=24",
    "FREQ=YEARLY;BYDAY=0SU",
    "FREQ=YEARLY;BYMONTHDAY=0",
    "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0,1",
    "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0;BYDAY=SU",
    "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0;COUNT=5",
    "FREQ=YEARLY;FREQ=SECONDLY",
    "FREQ=YEARLY;X-PART=1",
    "FREQ=YEARLY;",
    "BYMONTH=10",
]


@pytest.mark.parametrize("rule", REFUSED, ids=lambda rule: rule[:60])
def test_refused(rule):
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(with_rule(rule))


def test_implied_day_that_does_not_exist_is_refused():
    """With no BYMONTHDAY the day is DTSTART's: here the 31st of April."""
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=4", start="19700331T000000"))


@pytest.mark.parametrize("until", [";UNTIL={}1231T000000Z", ""])
def test_whole_history(until):
    """A zone's whole history is accepted, even with no UNTIL."""
    observances = []
    for year in range(1850, 2030):
        ends = until.format(year)
        observances.append(
            observance("DAYLIGHT", f"{year}0301T020000", "FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU" + ends, ("+0100", "+0200"))
        )
        observances.append(observance("STANDARD", f"{year}1001T030000", "FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU" + ends))
    tzinfo = vobject.readOne(calendar(*observances)).vtimezone.tzinfo
    for year in 1851, 1970, 2029:
        assert tzinfo.utcoffset(datetime.datetime(year, 7, 1)) == TWO_HOURS
        assert tzinfo.utcoffset(datetime.datetime(year, 12, 1)) == ONE_HOUR


def test_number_of_rules_is_limited():
    one = observance("STANDARD", "19700101T000000", "FREQ=YEARLY")
    vobject.readOne(calendar(one * MAX_RULES))
    with pytest.raises(vobject.base.ParseError, match="more than 1000"):
        vobject.readOne(calendar(one * (MAX_RULES + 1)))


@pytest.mark.parametrize("year", ["1601", "0001"])
def test_simplified_zone_with_an_early_start(year):
    """Only the current rules, from long before they applied."""
    tzinfo = vobject.readOne(
        calendar(
            observance("STANDARD", year + "0101T030000", "FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10"),
            observance("DAYLIGHT", year + "0101T020000", "FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3", ("+0100", "+0200")),
        )
    ).vtimezone.tzinfo
    assert tzinfo.utcoffset(datetime.datetime(2026, 7, 1)) == TWO_HOURS
    assert tzinfo.utcoffset(datetime.datetime(2026, 12, 1)) == ONE_HOUR


ACCEPTED = [
    ("19701025T030000", "FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU"),
    ("19701025T030000", "freq=yearly;byday=-1su;bymonth=10;wkst=su"),
    ("19701004T020000", "FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=10;UNTIL=20061001T020000"),
    ("19701004T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYSETPOS=1"),
    ("19701025T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYSETPOS=-1"),
    ("19701011T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=8,9,10,11,12,13,14"),
    ("19701025T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=-1,-2,-3,-4,-5,-6,-7"),
    ("19701001T000000", "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=1"),
    ("19701031T000000", "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=-1;COUNT=20"),
    ("19701001T000000", "FREQ=YEARLY"),
    ("19701001T000000", "FREQ=YEARLY;COUNT=3"),
    ("19720229T000000", "FREQ=YEARLY"),
    ("19720229T000000", "FREQ=YEARLY;BYDAY=TU;BYMONTH=2;BYMONTHDAY=29"),
    ("19701001T000000", "FREQ=YEARLY;INTERVAL=3;UNTIL=20200101"),
    ("19701001T000000", "FREQ=YEARLY;BYMONTH=10;BYDAY=5SU;INTERVAL=7"),
    ("19701001T000000", "FREQ=YEARLY;INTERVAL=11"),
    ("19701001T000000", "FREQ=YEARLY;INTERVAL=40;COUNT=5"),
    ("19701001T000000", "FREQ=YEARLY;INTERVAL=999;BYMONTH=10;BYDAY=-1SU"),
    ("19701001T000000", "FREQ=YEARLY;INTERVAL=18446744073709551615"),
    ("19720229T000000", "FREQ=YEARLY;INTERVAL=3"),
    ("19720229T000000", "FREQ=YEARLY;INTERVAL=4;BYMONTH=2;BYMONTHDAY=29"),
    ("20000229T000000", "FREQ=YEARLY;INTERVAL=100"),
    ("19701001T000000", "FREQ=YEARLY;BYYEARDAY=-1"),
    ("19701001T000000", "FREQ=YEARLY;BYYEARDAY=100,101,102,103,104,105,106;BYDAY=WE"),
    ("19701001T000000", "FREQ=YEARLY;BYDAY=20MO"),
    ("19701001T000000", "FREQ=YEARLY;BYDAY=-53TH"),
    ("19701001T000000", "FREQ=YEARLY;BYMONTH=10;BYDAY=1SU;BYHOUR=2;BYMINUTE=30;BYSECOND=15"),
]


@pytest.mark.parametrize("start, rule", ACCEPTED)
def test_onsets_match_dateutil(start, rule):
    """before() gives dateutil's answer just before, at and after every onset, and yearly."""
    vobject.readOne(with_rule(rule, start))
    dtstart = datetime.datetime.strptime(start, "%Y%m%dT%H%M%S")
    expected = list(dateutil.rrule.rrulestr(rule.upper(), dtstart=dtstart).xafter(dtstart, count=80, inc=True))
    assert expected
    own = YearlyRule(rule, dtstart)
    second = datetime.timedelta(seconds=1)
    previous = None
    for onset in expected:
        assert own.before(to_seconds(onset - second)) == previous
        previous = to_seconds(onset)
        assert own.before(to_seconds(onset)) == previous
    if len(expected) < 80:
        assert own.before(to_seconds(datetime.datetime.max)) == previous


@pytest.mark.parametrize(
    "start, rule",
    [
        ("19700331T000000", "FREQ=YEARLY;BYMONTH=3;BYDAY=1SU;COUNT=401"),
        ("00010101T000000", "FREQ=YEARLY;COUNT=5000"),
        ("00010601T000000", "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29;COUNT=500"),
        ("00010601T000000", "FREQ=YEARLY;BYMONTH=2;BYDAY=5MO;COUNT=300"),
        ("16010101T000000", "FREQ=YEARLY;INTERVAL=7;BYMONTH=10;BYDAY=5SU;COUNT=450"),
        ("00010101T000000", "FREQ=YEARLY;INTERVAL=3;COUNT=3000;UNTIL=80000101T000000"),
        ("19700101T000000", "FREQ=YEARLY;COUNT=9000"),
        ("19700101T000000", "FREQ=YEARLY;COUNT=1000000000"),
    ],
)
def test_long_count_matches_dateutil(start, rule):
    dtstart = datetime.datetime.strptime(start, "%Y%m%dT%H%M%S")
    last = list(dateutil.rrule.rrulestr(rule, dtstart=dtstart))[-1]
    assert YearlyRule(rule, dtstart).before(to_seconds(datetime.datetime.max)) == to_seconds(last)


@pytest.mark.parametrize("month, day, hours", [(1, 1, 1), (1, 20, 1), (3, 1, 1), (7, 1, 2), (12, 31, 2)])
def test_bymonthday_0(month, day, hours):
    """
    Not valid, but found in real calendars: the offset changes when the month starts.
    """
    cal = vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0", "19700101T000000"))
    tzinfo = cal.vtimezone.tzinfo
    offset = datetime.datetime(2025, month, day, 12, tzinfo=tzinfo).utcoffset()
    assert offset == datetime.timedelta(hours=hours)


def test_refused_with_quoted_printable_line_break():
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(with_rule(";ENCODING=QUOTED-PRINTABLE:FREQ=YEARLY=0D=0ARRULE:FREQ=SECONDLY"))


def test_lookup_cost_does_not_depend_on_dtstart(monkeypatch):
    """The onsets between DTSTART and the time asked about aren't computed."""
    calls = []
    onset = YearlyRule.onset
    monkeypatch.setattr(YearlyRule, "onset", lambda self, year: calls.append(year) or onset(self, year))
    cal = vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU", start="00010101T000000"))
    tzinfo = cal.vevent.dtstart.value.tzinfo
    calls.clear()  # reading it checks that the rule matches in some year
    assert datetime.datetime(9998, 1, 15, tzinfo=tzinfo).utcoffset() == ONE_HOUR
    assert len(calls) <= 4


@pytest.mark.parametrize(
    "utc, local, fold, offset",
    [
        ((2026, 3, 29, 0, 59), (2026, 3, 29, 1, 59), 0, ONE_HOUR),
        ((2026, 3, 29, 1, 0), (2026, 3, 29, 3, 0), 0, TWO_HOURS),
        ((2026, 10, 25, 0, 30), (2026, 10, 25, 2, 30), 0, TWO_HOURS),
        ((2026, 10, 25, 1, 30), (2026, 10, 25, 2, 30), 1, ONE_HOUR),
        ((2026, 10, 25, 2, 0), (2026, 10, 25, 3, 0), 0, ONE_HOUR),
    ],
)
def test_conversion_around_transitions(utc, local, fold, offset):
    tzinfo = vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU")).vtimezone.tzinfo
    instant = datetime.datetime(*utc, tzinfo=UTC)
    converted = instant.astimezone(tzinfo)
    assert converted.replace(tzinfo=None) == datetime.datetime(*local)
    assert (converted.fold, converted.utcoffset()) == (fold, offset)
    assert converted.astimezone(UTC) == instant


def test_dst_and_tzname():
    tzinfo = vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU")).vtimezone.tzinfo
    summer, winter = datetime.datetime(2026, 7, 1), datetime.datetime(2026, 1, 1)
    assert (tzinfo.dst(summer), tzinfo.tzname(summer)) == (ONE_HOUR, "DAY")
    assert (tzinfo.dst(winter), tzinfo.tzname(winter)) == (datetime.timedelta(0), "STA")
    assert (tzinfo.utcoffset(None), tzinfo.dst(None), tzinfo.tzname(None)) == (None, None, None)


def test_coinciding_onsets_use_the_first_observance_for_either_fold():
    """Two observances starting together: fold=1 mustn't pick the other one, a year later."""
    tzinfo = vobject.readOne(
        calendar(
            observance("STANDARD", "19220101T000000", offsets=("+0136", "+0100")),
            observance("STANDARD", "19220101T000000", offsets=("+0136", "+0136")),
        )
    ).vtimezone.tzinfo
    for fold in 0, 1:
        assert tzinfo.utcoffset(datetime.datetime(1923, 6, 1, fold=fold)) == ONE_HOUR


def test_before_the_first_onset_standard_time_applies():
    tzinfo = vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU")).vtimezone.tzinfo
    assert datetime.datetime(1900, 1, 1, tzinfo=tzinfo).utcoffset() == ONE_HOUR
    assert datetime.datetime.min.replace(tzinfo=tzinfo).utcoffset() == ONE_HOUR


def test_copy_and_pickle():
    value = vobject.readOne(with_rule("FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU")).vevent.dtstart.value
    for other in copy.deepcopy(value), pickle.loads(pickle.dumps(value)):
        assert other.utcoffset() == ONE_HOUR
        assert other.tzinfo.tzid == "X"


@pytest.mark.parametrize("missing", ["DTSTART:19701025T030000", "TZOFFSETFROM:+0200", "TZOFFSETTO:+0100"])
def test_incomplete_observance_is_refused(missing):
    text = calendar(observance("STANDARD", "19701025T030000")).replace(missing + "\r\n", "")
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(text)


@pytest.mark.parametrize("offset", ["", "0", "+1", "UTC", "+2400"])
def test_bad_offset_is_refused(offset):
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(calendar(observance("STANDARD", "19701025T030000", offsets=("+0200", offset))))
