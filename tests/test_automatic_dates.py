"""Dates, times and durations set from code are written with the parameters they need."""

import copy
import datetime
import zoneinfo

import pytest

import vobject
from vobject.errors import NativeValueError, ValidationError

DATE = datetime.date(2027, 1, 2)
NAIVE = datetime.datetime(2027, 1, 2, 3, 4, 5)
UTC = NAIVE.replace(tzinfo=datetime.timezone.utc)
PARIS = NAIVE.replace(tzinfo=zoneinfo.ZoneInfo("Europe/Paris"))
HOUR = datetime.timedelta(hours=1)

LONDON = """BEGIN:VTIMEZONE
TZID:Europe/London
BEGIN:STANDARD
DTSTART:19701025T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0000
END:STANDARD
END:VTIMEZONE
"""


def _calendar(*lines, zone=LONDON, start="DTSTART:20260101T000000Z\n", **options):
    text = f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\n{zone}BEGIN:VEVENT\nUID:1\nDTSTAMP:20260101T000000Z\n"
    text += start + "".join(f"{line}\n" for line in lines) + "END:VEVENT\nEND:VCALENDAR\n"
    return vobject.readOne(text, **options)


def _card(version, line):
    return vobject.readOne(f"BEGIN:VCARD\nVERSION:{version}\nFN:x\nN:x;;;;\n{line}\nEND:VCARD\n")


def _written(obj, name, **options):
    """The last line of obj, when written, with this name."""
    lines = obj.serialize(**options).replace("\r\n ", "").split("\r\n")
    return [line for line in lines if line.startswith(name)][-1]


@pytest.mark.parametrize(
    "read", ["DTSTART:20260101T000000Z", "DTSTART;TZID=Europe/London:20260101T000000", "DTSTART;VALUE=DATE:20260101"]
)
@pytest.mark.parametrize(
    "value,written",
    [
        (DATE, "DTSTART;VALUE=DATE:20270102"),
        (NAIVE, "DTSTART:20270102T030405"),
        (UTC, "DTSTART:20270102T030405Z"),
        (PARIS, "DTSTART;TZID=Europe/Paris:20270102T030405"),
        ("20270102", "DTSTART;VALUE=DATE:20270102"),
        ("20270102T030405", "DTSTART:20270102T030405"),
        ("20270102T030405Z", "DTSTART:20270102T030405Z"),
    ],
)
def test_dtstart(read, value, written):
    calendar = _calendar(start=read + "\n")
    dtstart = calendar.vevent.dtstart
    dtstart.value = value
    assert _written(calendar, "DTSTART") == written
    assert dtstart.value == value
    assert _written(calendar, "DTSTART") == written  # writing it didn't change it


@pytest.mark.parametrize(
    "name,value,written",
    [
        ("DTSTART", "20270102", "DTSTART;VALUE=DATE:20270102"),
        ("LAST-MODIFIED", "20270102T030405Z", "LAST-MODIFIED:20270102T030405Z"),
        ("DURATION", "PT1H", "DURATION:PT1H"),
        ("EXDATE", "20270102,20270103", "EXDATE;VALUE=DATE:20270102,20270103"),
        ("EXDATE", "20270102T030405Z", "EXDATE:20270102T030405Z"),
        ("RDATE", "20270102T030405Z/PT1H", "RDATE;VALUE=PERIOD:20270102T030405Z/PT1H"),
    ],
)
def test_text_on_a_new_line(name, value, written):
    calendar = _calendar(start="" if name == "DTSTART" else "DTSTART:20260101T000000Z\n")
    line = calendar.vevent.add(name)
    line.value = value
    assert _written(calendar, name) == written
    assert (line.value, line.params) == (value, {})


@pytest.mark.parametrize(
    "value,written",
    [
        ("-PT15M", "TRIGGER:-PT15M"),
        ("20270102T030405Z", "TRIGGER;VALUE=DATE-TIME:20270102T030405Z"),
        (UTC, "TRIGGER;VALUE=DATE-TIME:20270102T030405Z"),
    ],
)
def test_trigger(value, written):
    calendar = _calendar("BEGIN:VALARM", "ACTION:AUDIO", "TRIGGER:PT0S", "END:VALARM")
    calendar.vevent.valarm.trigger.value = value
    assert _written(calendar, "TRIGGER") == written


@pytest.mark.parametrize("value", ["tomorrow", "20271302", "20270102T250000Z"])
def test_invalid_text_raises(value):
    calendar = _calendar()
    calendar.vevent.dtstart.value = value
    with pytest.raises(ValidationError) as info:
        calendar.serialize()
    assert info.value.code == "invalid-date"


def test_invalid_duration_raises():
    calendar = _calendar("DURATION:PT1H")
    calendar.vevent.duration.value = "an hour"
    with pytest.raises(NativeValueError):
        calendar.serialize()


@pytest.mark.parametrize("value", [[NAIVE], "20270102T030405"])
def test_floating_exdate_drops_the_time_zone_it_was_read_with(value):
    calendar = _calendar("EXDATE;TZID=Europe/London:20260101T000000")
    calendar.vevent.exdate.value = value
    assert _written(calendar, "EXDATE") == "EXDATE:20270102T030405"


def test_floating_exdate_changed_in_place():
    calendar = _calendar("EXDATE;TZID=Europe/London:20260101T000000")
    calendar.vevent.exdate.value[:] = [NAIVE]
    assert _written(calendar, "EXDATE") == "EXDATE:20270102T030405"


@pytest.mark.parametrize("name", ["DTEND", "EXDATE", "RDATE"])
def test_floating_time_drops_an_unknown_tzid(name):
    calendar = _calendar(f"{name};TZID=Nowhere:20260101T000000", zone="")
    for copied in (copy.deepcopy(calendar), calendar):
        line = copied.vevent.contents[name.lower()][-1]
        line.value = [NAIVE] if name in ("EXDATE", "RDATE") else NAIVE
        for _ in range(2):
            assert _written(copied, name) == f"{name}:20270102T030405"


@pytest.mark.parametrize("tzid", ["Europe/London", "Nowhere"])
def test_floating_last_modified_drops_the_tzid(tzid):
    calendar = _calendar(f"LAST-MODIFIED;TZID={tzid}:20260101T000000")
    calendar.vevent.last_modified.value = NAIVE
    for _ in range(2):
        written = _written(calendar, "LAST-MODIFIED")
        assert "TZID" not in written
        assert written.endswith(":20270102T030405")


@pytest.mark.parametrize("tzid", ["Europe/London", "Nowhere"])
@pytest.mark.parametrize("name", ["LAST-MODIFIED", "DTEND", "EXDATE", "RDATE"])
def test_lines_read_without_transforming(name, tzid):
    line = f"{name};TZID={tzid}:20260101T000000"
    calendar = _calendar(line, transform=False)
    assert _written(calendar, name) == line
    for value, written in [(NAIVE, f"{name}:20270102T030405"), (UTC, f"{name}:20270102T030405Z")]:
        calendar = _calendar(line, transform=False)
        calendar.vevent.contents[name.lower()][-1].value = [value] if name in ("EXDATE", "RDATE") else value
        for _ in range(2):
            assert _written(calendar, name) == written


@pytest.mark.parametrize("name", ["DTEND", "EXDATE", "RDATE"])
def test_unknown_tzid_is_kept_when_not_set(name):
    calendar = _calendar(f"{name};TZID=Nowhere:20260101T000000", zone="")
    for _ in range(2):
        assert _written(calendar, name) == f"{name};TZID=Nowhere:20260101T000000"


def test_unknown_tzid_set_from_code_is_kept():
    calendar = _calendar()
    dtend = calendar.vevent.add("dtend")
    dtend.value = NAIVE
    dtend.tzid_param = "Nowhere"
    for _ in range(2):
        assert _written(calendar, "DTEND") == "DTEND;TZID=Nowhere:20270102T030405"


def test_tzid_set_from_code_is_kept():
    calendar = _calendar("DTEND;TZID=Europe/London:20260101T000000")
    calendar.vevent.dtend.value = NAIVE
    calendar.vevent.dtend.tzid_param = "Europe/Paris"
    assert _written(calendar, "DTEND") == "DTEND;TZID=Europe/Paris:20270102T030405"


@pytest.mark.parametrize("transform", [True, False])
@pytest.mark.parametrize("tzid", ["Europe/London", "Nowhere"])
@pytest.mark.parametrize("name", ["DTEND", "EXDATE", "RDATE"])
def test_same_tzid_set_from_code_is_kept(name, tzid, transform):
    value = NAIVE if name == "DTEND" else [NAIVE]
    for order in (("value", "tzid_param"), ("tzid_param", "value"), ("value", "tzid_paramlist")):
        calendar = _calendar(f"{name};TZID={tzid}:20260101T000000", transform=transform)
        line = calendar.vevent.contents[name.lower()][0]
        for attribute in order:
            setattr(line, attribute, {"value": value, "tzid_param": tzid, "tzid_paramlist": [tzid]}[attribute])
        for _ in range(2):
            assert _written(calendar, name) == f"{name};TZID={tzid}:20270102T030405"


@pytest.mark.parametrize("read", ["DTEND;TZID=Europe/London:20260101T000000", "DTEND;TZID=Nowhere:20260101T000000"])
def test_tzid_set_from_code_and_deleted(read):
    for value_first in (True, False):
        calendar = _calendar(read)
        dtend = calendar.vevent.dtend
        if value_first:
            dtend.value = NAIVE
        dtend.tzid_param = "Europe/Paris"
        del dtend.tzid_param
        if not value_first:
            dtend.value = NAIVE
        assert _written(calendar, "DTEND") == "DTEND:20270102T030405"


@pytest.mark.parametrize("read", [None, "TZID=Europe/London", "TZID=Nowhere"])
@pytest.mark.parametrize("name", ["DTEND", "EXDATE"])
@pytest.mark.parametrize("tzid", [None, "Europe/Rome"])
def test_floating_time_after_writing_one_with_a_time_zone(name, read, tzid):
    calendar = _calendar(*([f"{name};{read}:20260101T000000"] if read else []))
    line = calendar.vevent.contents[name.lower()][0] if read else calendar.vevent.add(name)
    if tzid:
        line.tzid_param = tzid
    line.value = [PARIS] if name == "EXDATE" else PARIS
    assert _written(calendar, name) == f"{name};TZID=Europe/Paris:20270102T030405"
    line.value = [NAIVE] if name == "EXDATE" else NAIVE
    assert _written(calendar, name) == f"{name}:20270102T030405"


def test_writing_does_not_count_as_setting_the_tzid():
    calendar = _calendar("DTEND;TZID=Europe/London:20260101T000000", "EXDATE;TZID=Europe/London:20260101T000000")
    calendar.serialize()
    calendar.vevent.dtend.value = NAIVE
    calendar.vevent.exdate.value = [NAIVE]
    assert _written(calendar, "DTEND") == "DTEND:20270102T030405"
    assert _written(calendar, "EXDATE") == "EXDATE:20270102T030405"


def test_time_zone_read_is_kept_when_not_set():
    calendar = _calendar("DTEND;TZID=Europe/London:20260101T000000", "EXDATE;TZID=Europe/London:20260101T000000")
    for _ in range(2):
        assert _written(calendar, "DTEND") == "DTEND;TZID=Europe/London:20260101T000000"
        assert _written(calendar, "EXDATE") == "EXDATE;TZID=Europe/London:20260101T000000"


def test_copies_know_their_time_zone():
    calendar = _calendar("DTEND;TZID=Europe/London:20260101T000000")
    for copied in (copy.deepcopy(calendar), vobject.base.Component.duplicate(calendar)):
        copied.vevent.dtend.value = NAIVE
        assert _written(copied, "DTEND") == "DTEND:20270102T030405"


def test_text_on_an_untransformed_line_is_left_alone():
    """With transform=False, the caller is working with the text, and its parameters."""
    calendar = _calendar("DTEND;TZID=Europe/London:20260101T000000", transform=False)
    calendar.vevent.dtend.value = "20270102T030405"
    assert _written(calendar, "DTEND") == "DTEND;TZID=Europe/London:20270102T030405"


def test_refresh_interval():
    calendar = _calendar()
    interval = calendar.add("refresh-interval")
    for value in (HOUR, "PT1H"):
        interval.value = value
        assert _written(calendar, "REFRESH-INTERVAL") == "REFRESH-INTERVAL;VALUE=DURATION:PT1H"
        assert (interval.value, interval.params) == (value, {})


def test_acknowledged():
    calendar = _calendar("BEGIN:VALARM", "ACTION:AUDIO", "TRIGGER:PT0S", "END:VALARM")
    calendar.vevent.valarm.add("acknowledged").value = PARIS
    assert _written(calendar, "ACKNOWLEDGED") == "ACKNOWLEDGED:20270102T020405Z"


@pytest.mark.parametrize(
    "version,line,value,written",
    [
        ("3.0", "BDAY;VALUE=date-time:2026-01-01T00:00:00Z", DATE, "BDAY:2027-01-02"),
        ("3.0", "BDAY;VALUE=date-time:2026-01-01T00:00:00Z", "2027-01-02", "BDAY:2027-01-02"),
        ("3.0", "BDAY;VALUE=date:2026-01-01", UTC, "BDAY;VALUE=date-time:2027-01-02T03:04:05Z"),
        ("3.0", "REV;VALUE=date:2026-01-01", UTC, "REV:2027-01-02T03:04:05Z"),
        ("4.0", "BDAY;VALUE=text:circa 1800", DATE, "BDAY:20270102"),
        # These still suit the value, or weren't there
        ("3.0", "BDAY;VALUE=date:2026-01-01", DATE, "BDAY;VALUE=date:2027-01-02"),
        ("3.0", "BDAY:2026-01-01", UTC, "BDAY:2027-01-02T03:04:05Z"),
        ("4.0", "BDAY;VALUE=text:circa 1800", "circa 1810", "BDAY;VALUE=text:circa 1810"),
    ],
)
def test_vcard_dates(version, line, value, written):
    card = _card(version, line)
    name = line.partition(":")[0].partition(";")[0]
    card.contents[name.lower()][0].value = value
    assert _written(card, name) == written


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
def test_unsuitable_type_raises(version):
    """It was written as Python shows it, BDAY:1:00:00."""
    card = _card(version, "BDAY:20260101")
    card.bday.value = HOUR
    with pytest.raises(NativeValueError, match="BDAY"):
        card.serialize()
