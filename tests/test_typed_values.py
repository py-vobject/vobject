"""Typed values for dates, times, offsets, language tags and GEO (step 4c)."""

import datetime

import pytest

import vobject
from vobject.values import DateAndOrTime, Geo, LanguageTag, Timestamp, Uri, UtcOffset


def _card(*lines, version="4.0"):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VCARD\r\n"
    )


def _name(line):
    return line.split(":")[0].split(";")[0]


def _value(card, line):
    return card.contents[_name(line).lower()][0].value


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.split(":")[0].split(";")[0] == name]


@pytest.mark.parametrize(
    "line,cls",
    [
        ("BDAY:19960415", DateAndOrTime),
        ("BDAY:--0415", DateAndOrTime),
        ("BDAY;VALUE=date-and-or-time:T1022", DateAndOrTime),
        ("ANNIVERSARY:20090808T1430-0500", DateAndOrTime),
        ("DEATHDATE:1996-04-15", DateAndOrTime),
        ("REV:19951031T222710Z", Timestamp),
        ("CREATED:20230914T120000Z", Timestamp),
        ("LANG;PREF=1:fr-CA", LanguageTag),
        ("LANGUAGE:zh-Hant-TW", LanguageTag),
        ("TZ;VALUE=utc-offset:-0500", UtcOffset),
        ("TZ:-0500", UtcOffset),  # RFC 6350 sec. 8: TZ is text by default, but written like this
        ("GEO:geo:37.386013,-122.082932", Geo),
        ("GEO;VALUE=uri:geo:37.386013,-122.082932", Geo),
        ("GEO:37.386013;-122.082932", Geo),  # 3.0 style in a 4.0 card
        ("GEO:http://example.com/where", Uri),
        ("TZ;VALUE=uri:http://example.com/tz/America-New_York", Uri),
    ],
)
def test_4_0_typed(line, cls):
    card = _card(line)
    assert type(_value(card, line)) is cls
    assert _lines(card, _name(line)) == [line]


@pytest.mark.parametrize(
    "line",
    [
        "BDAY;VALUE=text:circa 1800",
        "BDAY:circa 1800",  # doesn't parse: stays a str
        "REV:19951031",  # a date isn't a timestamp
        "TZ:America/New_York",
        "TZ;VALUE=text:-0500",
        "LANG:not a tag!",
    ],
)
def test_4_0_not_typed(line):
    card = _card(line)
    assert type(_value(card, line)) is str
    assert _lines(card, _name(line), validate=False) == [line]


def test_4_0_typed_parts():
    card = _card("BDAY:19960415", "REV:19951031T222710Z", "TZ:-0500", "LANG:fr-CA", "GEO:geo:46.772673,-71.282945")
    assert card.bday.value.to_python() == datetime.date(1996, 4, 15)
    assert card.rev.value.to_python() == datetime.datetime(1995, 10, 31, 22, 27, 10, tzinfo=datetime.timezone.utc)
    assert card.tz.value.offset == datetime.timedelta(hours=-5)
    assert card.lang.value.primary == "fr"
    assert (card.geo.value.latitude, card.geo.value.longitude) == (46.772673, -71.282945)
    assert card.geo.value.uri == "geo:46.772673,-71.282945"


@pytest.mark.parametrize(
    "line,cls",
    [
        ("BDAY:1996-04-15", DateAndOrTime),
        ("BDAY;VALUE=date-time:1953-10-15T23:10:00Z", DateAndOrTime),
        ("REV:1995-10-31T22:27:10Z", DateAndOrTime),
        ("REV:1997-11-15", DateAndOrTime),  # 3.0 REV may be a date
        ("TZ:-05:00", UtcOffset),
        ("GEO:37.386013;-122.082932", Geo),
    ],
)
def test_3_0_typed(line, cls):
    card = _card(line, version="3.0")
    assert type(_value(card, line)) is cls
    assert _lines(card, _name(line)) == [line]


@pytest.mark.parametrize("line", ["TZ;VALUE=text:-05:00; EST; Raleigh/North America", "BDAY:sometime"])
def test_3_0_not_typed(line):
    card = _card(line, version="3.0")
    assert type(_value(card, line)) is str


@pytest.mark.parametrize(
    "line,cls",
    [
        ("BDAY:19950415", DateAndOrTime),  # vCard 2.1 sec. 2.2.4
        ("BDAY:1995-04-15", DateAndOrTime),
        ("REV:19951031T222710", DateAndOrTime),  # sec. 2.6.2
        ("REV:1995-10-31T22:27:10Z", DateAndOrTime),
        ("TZ:-0500", UtcOffset),  # sec. 2.4.5
        ("TZ:-08:00", UtcOffset),
        ("GEO:37.24,-17.87", Geo),  # sec. 2.4.6
        ("URL:http://www.example.com/a,b", Uri),
        ("PHOTO;VALUE=URL:file:///jqpublic.gif", Uri),  # sec. 2.1.4's spelling of a URI value
    ],
)
def test_2_1_typed(line, cls):
    card = _card(line, version="2.1")
    assert type(_value(card, line)) is cls
    assert _lines(card, _name(line)) == [line]


def test_2_1_geo_parts():
    geo = _card("GEO:37.24,-17.87", version="2.1").geo.value
    assert (geo.latitude, geo.longitude, geo.is_uri) == (37.24, -17.87, False)


@pytest.mark.parametrize("line", ["BDAY:April 15", "TZ:EST", "GEO:somewhere"])
def test_2_1_not_typed(line):
    card = _card(line, version="2.1")
    assert type(_value(card, line)) is str
    assert _lines(card, _name(line), validate=False) == [line]


def test_rfc_6350_example_values():
    card = _card(
        "BDAY:--0203",
        "ANNIVERSARY:20090808T1430-0500",
        "GENDER:M",
        "LANG;PREF=1:fr",
        "LANG;PREF=2:en",
        "GEO;TYPE=work:geo:46.772673,-71.282945",
        "TZ:-0500",
    )
    assert card.bday.value.month == 2 and card.bday.value.year is None
    assert card.anniversary.value.utc_offset == datetime.timedelta(hours=-5)
    assert [type(line.value) for line in card.contents["lang"]] == [LanguageTag, LanguageTag]
    assert type(card.geo.value) is Geo and type(card.tz.value) is UtcOffset
