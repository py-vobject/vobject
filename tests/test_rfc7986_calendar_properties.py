"""RFC 7986 calendar-level properties, and URI values, survive a round trip."""

import datetime

import pytest

import vobject

CALENDAR = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "PRODID:-//vobject//tests//EN\r\n"
    "CATEGORIES:WORK,HOLIDAY\r\n"
    "URL:http://example.com/c?a=1,2;b=3\r\n"
    "SOURCE:http://example.com/s?a=1,2\r\n"
    "NAME:Holidays\\, 2026\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:1\r\n"
    "DTSTAMP:20260101T000000Z\r\n"
    "DTSTART:20260105T090000Z\r\n"
    "URL:http://example.com/e?a=1,2\r\n"
    "ATTACH:http://example.com/a?x=1,2\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def _lines(text, *names):
    return [line for line in text.split("\r\n") if line.split(":")[0].split(";")[0] in names]


def test_calendar_categories_are_a_list():
    cal = vobject.readOne(CALENDAR)
    assert cal.categories.value == ["WORK", "HOLIDAY"]
    assert _lines(cal.serialize(), "CATEGORIES") == ["CATEGORIES:WORK,HOLIDAY"]


def test_uris_are_not_escaped():
    cal = vobject.readOne(CALENDAR)
    assert cal.url.value == "http://example.com/c?a=1,2;b=3"
    out = cal.serialize()
    assert _lines(out, "URL", "SOURCE", "ATTACH") == [
        "SOURCE:http://example.com/s?a=1,2",
        "URL:http://example.com/c?a=1,2;b=3",
        "ATTACH:http://example.com/a?x=1,2",
        "URL:http://example.com/e?a=1,2",
    ]
    vobject.readOne(out, validate=True)


def test_text_still_escaped():
    cal = vobject.readOne(CALENDAR)
    assert cal.contents["name"][0].value == "Holidays, 2026"
    assert _lines(cal.serialize(), "NAME") == ["NAME:Holidays\\, 2026"]


def test_set_from_code():
    cal = vobject.iCalendar()
    cal.add("categories").value = ["A", "B"]
    cal.add("url").value = "http://example.com/c?a=1,2"
    event = cal.add("vevent")
    event.add("uid").value = "1"
    event.add("dtstart").value = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    event.add("url").value = "http://example.com/e?a=1,2"
    assert _lines(cal.serialize(), "CATEGORIES", "URL") == [
        "CATEGORIES:A,B",
        "URL:http://example.com/c?a=1,2",
        "URL:http://example.com/e?a=1,2",
    ]


def test_escaped_uris_written_by_older_versions():
    """
    vobject 0.9 escaped a calendar's URL and SOURCE as text.  A URI can't
    contain a backslash, so reading undoes that escaping.
    """
    old = CALENDAR.replace("c?a=1,2;b=3", "c?a=1\\,2\\;b=3").replace("s?a=1,2", "s?a=1\\,2")
    cal = vobject.readOne(old)
    assert cal.url.value == "http://example.com/c?a=1,2;b=3"
    assert cal.source.value == "http://example.com/s?a=1,2"
    assert _lines(cal.serialize(), "URL", "SOURCE")[:2] == [
        "SOURCE:http://example.com/s?a=1,2",
        "URL:http://example.com/c?a=1,2;b=3",
    ]


def test_string_is_one_value():
    """A string set from code is one category (or resource), not its letters."""
    cal = vobject.iCalendar()
    cal.add("categories").value = "Work"
    event = cal.add("vevent")
    event.add("uid").value = "1"
    event.add("dtstart").value = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    event.add("categories").value = "Home,Garden"
    event.add("resources").value = "Room 1"
    out = cal.serialize()
    assert _lines(out, "CATEGORIES", "RESOURCES") == ["CATEGORIES:Work", "CATEGORIES:Home\\,Garden", "RESOURCES:Room 1"]
    cal = vobject.readOne(out)
    assert cal.categories.value == ["Work"]
    assert cal.vevent.categories.value == ["Home,Garden"]


@pytest.mark.parametrize("name", ["ATTACH", "IMAGE"])
def test_bytes_are_written_as_base64(name):
    """Bytes get the parameters they need; with conform=False they raise, rather than being written as b'...'."""
    cal = vobject.iCalendar()
    event = cal.add("vevent")
    event.add("uid").value = "1"
    event.add("dtstart").value = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    line = event.add(name.lower())
    line.value = b"\x01\x02"
    assert f"{name};ENCODING=BASE64;VALUE=BINARY:AQI=" in cal.serialize()
    assert line.params == {}
    with pytest.raises(vobject.base.NativeValueError, match=name):
        cal.serialize(conform=False)

    line.encoding_param = "BASE64"
    line.value_param = "BINARY"
    assert f"{name};ENCODING=BASE64;VALUE=BINARY:AQI=" in cal.serialize()


def test_escaped_event_url_and_tzurl_written_by_older_versions():
    """An event's URL and a VTIMEZONE's TZURL escaped as text are unescaped too."""
    old = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//vobject//tests//EN\r\n"
        "BEGIN:VTIMEZONE\r\n"
        "TZID:Test\r\n"
        "TZURL:http://example.com/tz?a=1\\,2\r\n"
        "BEGIN:STANDARD\r\n"
        "DTSTART:19700101T000000\r\n"
        "TZOFFSETFROM:+0100\r\n"
        "TZOFFSETTO:+0100\r\n"
        "END:STANDARD\r\n"
        "END:VTIMEZONE\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:1\r\n"
        "DTSTAMP:20260101T000000Z\r\n"
        "DTSTART;TZID=Test:20260105T090000\r\n"
        "URL:http://example.com/e?a=1\\,2\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VTODO\r\n"
        "UID:2\r\n"
        "DTSTAMP:20260101T000000Z\r\n"
        "URL:http://example.com/t?a=1\\,2\r\n"
        "END:VTODO\r\n"
        "END:VCALENDAR\r\n"
    )
    cal = vobject.readOne(old)
    assert cal.vevent.url.value == "http://example.com/e?a=1,2"
    assert cal.vtodo.url.value == "http://example.com/t?a=1,2"
    assert cal.vtimezone.tzurl.value == "http://example.com/tz?a=1,2"
    assert _lines(cal.serialize(), "URL", "TZURL") == [
        "TZURL:http://example.com/tz?a=1,2",
        "URL:http://example.com/e?a=1,2",
        "URL:http://example.com/t?a=1,2",
    ]


def _event(line):
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//vobject//tests//EN\r\n"
        "BEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20260101T000000Z\r\n"
        f"{line}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )


@pytest.mark.parametrize(
    "text",
    [
        _event("URL:http://example.com/e?a=1\\,2"),
        _event("ATTACH:http://example.com/a?a=1\\,2"),
        _event("ATTACH;VALUE=URI:http://example.com/a?a=1\\;2"),
        _event("IMAGE;VALUE=URI:http://example.com/i?a=1\\,2"),
        CALENDAR.replace("s?a=1,2", "s?a=1\\,2"),
    ],
)
def test_escaped_uri_rejected_when_strict(text):
    """A URI can't contain a backslash: strict reading rejects it, lenient reading repairs it."""
    with pytest.raises(vobject.base.ValidationError, match="a URI can't contain a backslash"):
        vobject.readOne(text, validate=True)
    assert "?a=1\\" not in vobject.readOne(text).serialize()


def test_text_value_escapes_accepted_when_strict():
    """VALUE=TEXT on a URL property is text, so its escapes are valid."""
    cal = vobject.readOne(_event("URL;VALUE=TEXT:a\\,b"), validate=True)
    assert cal.vevent.url.value == "a,b"


@pytest.mark.parametrize("validate", [False, True])
def test_base64_attach_read_as_bytes(validate):
    cal = vobject.readOne(_event("ATTACH;ENCODING=BASE64;VALUE=BINARY:AQI="), validate=validate)
    assert cal.vevent.attach.value == b"\x01\x02"
    assert "ATTACH;ENCODING=BASE64;VALUE=BINARY:AQI=" in cal.serialize()


@pytest.mark.parametrize("name", ["ATTACH", "IMAGE"])
def test_invalid_base64_kept_unless_strict(name):
    """Invalid base64 is kept and written back as read; strict reading rejects it."""
    text = _event(f"{name};ENCODING=BASE64;VALUE=BINARY:AAECA")
    cal = vobject.readOne(text)
    assert getattr(cal.vevent, name.lower()).value == "AAECA"
    assert f"{name};ENCODING=BASE64;VALUE=BINARY:AAECA" in cal.serialize()
    with pytest.raises(vobject.base.ValidationError, match="invalid base64"):
        vobject.readOne(text, validate=True)


@pytest.mark.parametrize("name", ["ATTACH", "IMAGE"])
def test_bytes_replacing_invalid_base64_are_encoded(name):
    """Bytes set in place of a value kept as read are written as base64."""
    cal = vobject.readOne(_event(f"{name};ENCODING=BASE64;VALUE=BINARY:AAECA"))
    getattr(cal.vevent, name.lower()).value = b"\x01\x02"
    assert f"{name};ENCODING=BASE64;VALUE=BINARY:AQI=" in cal.serialize()


def test_doubled_backslash_in_uri_kept():
    """A Windows network path isn't a URI, but is read and written back as it was."""
    path = "\\\\server\\share\\a.doc"
    cal = vobject.readOne(_event(f"ATTACH:{path}"))
    assert cal.vevent.attach.value == path
    assert f"ATTACH:{path}" in cal.serialize()
