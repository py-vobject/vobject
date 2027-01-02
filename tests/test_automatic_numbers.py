"""Numbers, GEO and typed values in unknown properties, set from code."""

import datetime
import zoneinfo

import pytest

import vobject
from vobject.errors import NativeValueError
from vobject.values import Geo

DATE = datetime.date(2027, 1, 2)
NAIVE = datetime.datetime(2027, 1, 2, 3, 4, 5)
UTC = NAIVE.replace(tzinfo=datetime.timezone.utc)
PARIS = NAIVE.replace(tzinfo=zoneinfo.ZoneInfo("Europe/Paris"))
VERSIONS = ["2.0", "2.1", "3.0", "4.0"]


def _new(version, *lines):
    """A calendar (version 2.0) or card, and the component to add properties to."""
    if version == "2.0":
        text = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\nBEGIN:VEVENT\nUID:1\nDTSTAMP:20270101T000000Z\n"
        text += "DTSTART:20270101T000000Z\n" + "".join(f"{line}\n" for line in lines) + "END:VEVENT\nEND:VCALENDAR\n"
        calendar = vobject.readOne(text)
        return calendar, calendar.vevent
    text = "".join(f"{line}\n" for line in lines)
    card = vobject.readOne(f"BEGIN:VCARD\nVERSION:{version}\nFN:x\nN:x;;;;\n{text}END:VCARD\n")
    return card, card


def _written(obj, name, **options):
    lines = obj.serialize(**options).replace("\r\n ", "").split("\r\n")
    return [line for line in lines if line.startswith(name)][-1]


def _check(version, name, value, written, *lines):
    top, component = _new(version, *lines)
    line = component.contents[name.lower()][0] if lines else component.add(name)
    line.value = value
    params = dict(line.params)
    for _ in range(2):
        assert _written(top, name) == written
        assert line.value is value
        assert line.params == params


@pytest.mark.parametrize("name", ["SEQUENCE", "PRIORITY", "PERCENT-COMPLETE"])
def test_integers(name):
    _check("2.0", name, 3, f"{name}:3")
    _check("2.0", name, 3, f"{name}:3", f"{name}:1")


@pytest.mark.parametrize("value", [1.5, True, (1, 2), DATE])
def test_not_an_integer(value):
    calendar, event = _new("2.0")
    event.add("sequence").value = value
    with pytest.raises(NativeValueError):
        calendar.serialize()


@pytest.mark.parametrize(
    "version,written", [("2.0", "1.5;-2"), ("2.1", "1.5,-2"), ("3.0", "1.5;-2"), ("4.0", "geo:1.5,-2")]
)
def test_geo(version, written):
    _check(version, "GEO", (1.5, -2), f"GEO:{written}")
    _check(version, "GEO", [1.5, -2], f"GEO:{written}")
    for geo in ("geo:1.5,-2", "1.5;-2", "1.5,-2"):
        top, component = _new(version)
        component.add("geo").value = Geo(geo)
        assert _written(top, "GEO").replace("-2.0", "-2") == f"GEO:{written}"


def test_geo_has_no_exponent():
    _check("2.0", "GEO", (0.00001, 1e-7), "GEO:0.00001;0.0000001")


def test_geo_altitude():
    _check("4.0", "GEO", (1.5, 2.5, 30), "GEO:geo:1.5,2.5,30")
    for value in ((1.5, 2.5, 30), Geo("geo:1.5,2.5,30"), Geo("geo:1.5,2.5;u=35")):
        calendar, event = _new("2.0")
        event.add("geo").value = value
        with pytest.raises(NativeValueError, match="only vCard 4.0"):
            calendar.serialize()


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("value", [3, True, DATE, (1,), (True, False), (91, 0), (0, float("nan")), ("1", "2"), None])
def test_not_a_geo(version, value):
    top, component = _new(version)
    component.add("geo").value = value
    for options in ({}, {"conform": False}):
        with pytest.raises(NativeValueError):
            top.serialize(**options)


@pytest.mark.parametrize(
    "version,value,written",
    [
        ("2.0", 3, "VALUE=INTEGER:3"),
        ("2.0", 1.5, "VALUE=FLOAT:1.5"),
        ("2.0", True, "VALUE=BOOLEAN:TRUE"),
        ("2.0", DATE, "VALUE=DATE:20270102"),
        ("2.0", NAIVE, "VALUE=DATE-TIME:20270102T030405"),
        ("2.0", UTC, "VALUE=DATE-TIME:20270102T030405Z"),
        ("2.0", PARIS, "TZID=Europe/Paris;VALUE=DATE-TIME:20270102T030405"),
        ("2.0", datetime.timedelta(hours=1), "VALUE=DURATION:PT1H"),
        ("2.0", datetime.time(9, 30), "VALUE=TIME:093000"),
        ("2.0", datetime.time(9, 30, tzinfo=datetime.timezone.utc), "VALUE=TIME:093000Z"),
        ("2.0", Geo("geo:1.5,2.5"), "VALUE=URI:geo:1.5,2.5"),
        ("3.0", 3, "VALUE=integer:3"),
        ("3.0", DATE, "VALUE=date:2027-01-02"),
        ("3.0", UTC, "VALUE=date-time:2027-01-02T03:04:05Z"),
        ("3.0", datetime.time(9, 30), "VALUE=time:09:30:00"),
        ("4.0", False, "VALUE=boolean:FALSE"),
        ("4.0", DATE, "VALUE=date:20270102"),
        ("4.0", UTC, "VALUE=date-time:20270102T030405Z"),
        ("4.0", datetime.time(9, 30), "VALUE=time:093000"),
    ],
)
def test_unknown_property(version, value, written):
    _check(version, "X-FOO", value, f"X-FOO;{written}")
    # Whatever it was before
    _check(version, "X-FOO", value, f"X-FOO;{written}", "X-FOO;VALUE=text:x")


def test_value_that_suits_is_kept():
    _check("2.0", "X-FOO", 3, "X-FOO;VALUE=FLOAT:3", "X-FOO;VALUE=FLOAT:1.5")
    _check("4.0", "X-FOO", DATE, "X-FOO;VALUE=date-and-or-time:20270102", "X-FOO;VALUE=date-and-or-time:1999")


@pytest.mark.parametrize("value", [3, 1.5, True, DATE, NAIVE])
def test_vcard21_has_no_such_types(value):
    card, _ = _new("2.1")
    card.add("x-foo").value = value
    with pytest.raises(NativeValueError):
        card.serialize()


@pytest.mark.parametrize("value", [float("inf"), float("nan"), PARIS.timetz(), (1, 2), [3], None])
def test_unknown_property_with_an_unsuitable_value(value):
    calendar, event = _new("2.0")
    event.add("x-foo").value = value
    with pytest.raises(NativeValueError):
        calendar.serialize()


def test_unknown_property_time_zones():
    for tzid in ("Europe/London", "Nowhere"):
        read = f"X-FOO;TZID={tzid};VALUE=DATE-TIME:20260101T000000"
        _check("2.0", "X-FOO", NAIVE, "X-FOO;VALUE=DATE-TIME:20270102T030405", read)
        _check("2.0", "X-FOO", DATE, "X-FOO;VALUE=DATE:20270102", read)
        _check("2.0", "X-FOO", PARIS, "X-FOO;TZID=Europe/Paris;VALUE=DATE-TIME:20270102T030405", read)


def test_unknown_property_gets_a_vtimezone_that_covers_it():
    calendar, event = _new("2.0")
    event.add("x-foo").value = PARIS.replace(year=1974)
    zone = vobject.readOne(calendar.serialize()).vtimezone
    assert zone.tzid.value == "Europe/Paris"
    assert min(rule.dtstart.value.year for rule in zone.components()) <= 1974


def test_conform_false_raises():
    calendar, event = _new("2.0")
    event.add("sequence").value = 3
    with pytest.raises(NativeValueError):
        calendar.serialize(conform=False)


def test_reading_is_unchanged():
    _, event = _new("2.0", "SEQUENCE:3", "GEO:1.5;2.5", "X-FOO;VALUE=INTEGER:5")
    assert (event.sequence.value, event.geo.value, event.x_foo.value) == ("3", "1.5;2.5", "5")
