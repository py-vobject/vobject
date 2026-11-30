"""Values whose VALUE parameter isn't TEXT are read and written as they are (#169)."""

import pytest

import vobject

APPLE_LOCATION = (
    "X-APPLE-STRUCTURED-LOCATION;VALUE=URI;X-APPLE-RADIUS=70.58;"
    'X-TITLE="The Pelican Club, 55 St Mary\'s Place":geo:52.952588,-1.145'
)


def _calendar(*lines):
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:x\r\nDTSTAMP:20261128T160000Z\r\nDTSTART:20261128T173000Z\r\nSUMMARY:t\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VEVENT\r\nEND:VCALENDAR\r\n"
    )


def _unfolded(text):
    return text.replace("\r\n ", "").split("\r\n")


def test_apple_structured_location_round_trips():
    """The #169 report: the geo: URI keeps its longitude, with no escapes added."""
    cal = vobject.readOne(_calendar(APPLE_LOCATION))
    assert cal.vevent.x_apple_structured_location.value == "geo:52.952588,-1.145"
    assert APPLE_LOCATION in _unfolded(cal.serialize())


@pytest.mark.parametrize(
    "line,value",
    [
        ("X-LINK;VALUE=URI:https://example.com/?a=1,2;b=3", "https://example.com/?a=1,2;b=3"),
        ("X-LINK;VALUE=uri:http://x/a\\b", "http://x/a\\b"),
        ("X-WHEN;VALUE=DATE-TIME:20261128T173000Z", "20261128T173000Z"),
    ],
)
def test_icalendar_non_text_value_verbatim(line, value):
    cal = vobject.readOne(_calendar(line))
    name = line.split(";")[0].lower().replace("-", "_")
    assert getattr(cal.vevent, name).value == value
    assert line in _unfolded(cal.serialize())


@pytest.mark.parametrize("value_param", ["", ";VALUE=TEXT", ";VALUE=text"])
def test_icalendar_text_still_escaped(value_param):
    cal = vobject.readOne(_calendar(f"X-NOTE{value_param}:a\\, b\\; c"))
    assert cal.vevent.x_note.value == "a, b; c"
    assert f"X-NOTE{value_param}:a\\, b\\; c" in _unfolded(cal.serialize())


@pytest.mark.parametrize("version", ["2.1", "3.0"])
@pytest.mark.parametrize(
    "line,value",
    [
        ("PHOTO;VALUE=uri:http://example.com/p.jpg?a=1,2", "http://example.com/p.jpg?a=1,2"),
        ("X-SOCIAL;VALUE=uri:https://x.example/a,b;c", "https://x.example/a,b;c"),
    ],
)
def test_vcard_non_text_value_verbatim(version, line, value):
    card = vobject.readOne(f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n{line}\r\nEND:VCARD\r\n")
    name = line.split(";")[0].lower()
    assert card.contents[name][0].value == value
    assert line in _unfolded(card.serialize())


def test_vcard_text_still_escaped():
    card = vobject.readOne("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nNOTE:a\\, b\r\nEND:VCARD\r\n")
    assert card.note.value == "a, b"
    assert "NOTE:a\\, b" in _unfolded(card.serialize())
