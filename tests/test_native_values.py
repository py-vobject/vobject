"""Dates, times and offsets set from code as Python values (step 4d)."""

import datetime

import pytest

import vobject
from vobject.base import VObjectError
from vobject.values import DateAndOrTime, Timestamp, UtcOffset

UTC = datetime.timezone.utc
MINUS_5 = datetime.timezone(datetime.timedelta(hours=-5))


def _card(version, name, value):
    card = vobject.vCard(version)
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    card.add(name).value = value
    return card


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.split(":")[0].split(";")[0] == name]


CASES = [
    # name, value, 2.1/3.0 text, 4.0 text
    ("bday", datetime.date(1996, 4, 15), "1996-04-15", "19960415"),
    ("bday", datetime.datetime(1953, 10, 15, 23, 10, tzinfo=UTC), "1953-10-15T23:10:00Z", "19531015T231000Z"),
    ("rev", datetime.datetime(2026, 12, 2, 3, 4, 5, 123456, tzinfo=UTC), "2026-12-02T03:04:05Z", "20261202T030405Z"),
    ("rev", datetime.datetime(2026, 12, 2, 3, 4, 5), "2026-12-02T03:04:05", "20261202T030405"),
    (
        "rev",
        datetime.datetime(2026, 12, 2, 3, 4, 5, tzinfo=MINUS_5),
        "2026-12-02T03:04:05-05:00",
        "20261202T030405-0500",
    ),
    ("tz", datetime.timedelta(hours=-5), "-05:00", "-0500"),
    ("tz", datetime.timezone(datetime.timedelta(hours=5, minutes=30)), "+05:30", "+0530"),
    ("tz", UTC, "+00:00", "+0000"),
]


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
@pytest.mark.parametrize("name,value,extended,basic", CASES)
def test_written(version, name, value, extended, basic):
    card = _card(version, name, value)
    text = basic if version == "4.0" else extended
    assert _lines(card, name.upper()) == [f"{name.upper()}:{text}"]
    assert card.contents[name][0].value == value  # put back afterwards
    assert _lines(card, name.upper(), conform=False) == [f"{name.upper()}:{text}"]  # not part of conform


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
@pytest.mark.parametrize("name,value,extended,basic", CASES)
def test_read_back(version, name, value, extended, basic):
    """Reading gives the typed value (decision A), whose to_python() is the value set."""
    read = vobject.readOne(_card(version, name, value).serialize()).contents[name][0].value
    assert isinstance(read, (DateAndOrTime, UtcOffset))
    if isinstance(read, UtcOffset):
        expected = value.utcoffset(None) if isinstance(value, datetime.timezone) else value
        assert read.offset == expected
    else:
        assert read.to_python() == (value.replace(microsecond=0) if isinstance(value, datetime.datetime) else value)


def test_4_0_types():
    assert (
        type(vobject.readOne(_card("4.0", "rev", datetime.datetime(2026, 1, 1, tzinfo=UTC)).serialize()).rev.value)
        is Timestamp
    )


@pytest.mark.parametrize("version", ["2.1", "3.0"])
def test_older_date_rev(version):
    """vCard 2.1 and 3.0 REV may be a date."""
    assert _lines(_card(version, "rev", datetime.date(1997, 11, 15)), "REV") == ["REV:1997-11-15"]


@pytest.mark.parametrize(
    "name,value,text",
    [
        ("bday", datetime.time(10, 22), "T102200"),
        ("anniversary", datetime.datetime(2009, 8, 8, 14, 30, tzinfo=MINUS_5), "20090808T143000-0500"),
        ("deathdate", datetime.date(2001, 2, 3), "20010203"),
        ("created", datetime.datetime(2026, 12, 2, tzinfo=UTC), "20261202T000000Z"),
    ],
)
def test_4_0_only(name, value, text):
    assert _lines(_card("4.0", name, value), name.upper()) == [f"{name.upper()}:{text}"]


@pytest.mark.parametrize(
    "version,name,value",
    [
        ("4.0", "rev", datetime.date(1997, 11, 15)),  # a timestamp is a complete date and time
        ("4.0", "created", datetime.time(10, 22)),
        ("3.0", "bday", datetime.time(10, 22)),  # 3.0 BDAY is a date or a date-time
        ("2.1", "bday", datetime.time(10, 22)),
    ],
)
def test_not_representable(version, name, value):
    card = _card(version, name, value)
    with pytest.raises(VObjectError, match=f"{name.upper()} in vCard {version} can't be a"):
        card.serialize()
    assert card.contents[name][0].value == value


def test_4_0_tz_no_longer_crashes():
    """A timedelta in a 4.0 TZ used to raise AttributeError (text escaping)."""
    assert _lines(_card("4.0", "tz", datetime.timedelta(hours=-5)), "TZ") == ["TZ:-0500"]


def test_text_and_other_values_unchanged():
    card = _card("4.0", "bday", "--0415")
    assert _lines(card, "BDAY") == ["BDAY:--0415"]
    card = _card("4.0", "tz", "America/New_York")
    assert _lines(card, "TZ") == ["TZ:America/New_York"]
    card = _card("3.0", "tz", "-05:00; EST")
    card.tz.params["VALUE"] = ["text"]
    assert _lines(card, "TZ", validate=False) == ["TZ;VALUE=text:-05:00\\; EST"]


def test_whole_minute_offsets_only():
    with pytest.raises(ValueError, match="whole minutes"):
        _card("4.0", "tz", datetime.timedelta(hours=-5, seconds=30)).serialize()
