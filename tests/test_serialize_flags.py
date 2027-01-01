"""serialize() add_implicit= and conform= flags."""

import datetime

import pytest

import vobject
from vobject.base import ValidationError, VObjectError


def _names(text):
    return [line.split(":")[0].split(";")[0] for line in text.split("\r\n") if line]


def _built_card():
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    return card


def test_vcard_add_implicit():
    assert "VERSION" in _names(_built_card().serialize())
    card = _built_card()
    assert "VERSION" not in _names(card.serialize(add_implicit=False, validate=False))
    assert not hasattr(card, "version")


def test_vcard_add_implicit_off_is_checked():
    """validate checks the card as given, so a missing VERSION fails."""
    with pytest.raises(ValidationError, match="VERSION"):
        _built_card().serialize(add_implicit=False)


def _built_calendar():
    cal = vobject.iCalendar()
    event = cal.add("vevent")
    event.add("summary").value = "x"
    event.add("dtstart").value = datetime.datetime(
        2024, 6, 1, 10, tzinfo=datetime.timezone(datetime.timedelta(hours=2))
    )
    alarm = event.add("valarm")
    alarm.add("description").value = "y"
    return cal


def test_icalendar_add_implicit():
    names = _names(_built_calendar().serialize())
    for name in ("PRODID", "VERSION", "UID", "DTSTAMP", "ACTION", "TRIGGER"):
        assert name in names


def test_icalendar_add_implicit_off():
    cal = _built_calendar()
    text = cal.serialize(add_implicit=False, validate=False)
    for name in ("PRODID", "VERSION", "UID", "DTSTAMP", "ACTION", "TRIGGER"):
        assert name not in _names(text)
    assert "BEGIN:VTIMEZONE" not in text
    assert not hasattr(cal, "prodid") and not hasattr(cal.vevent, "uid")


def test_icalendar_add_implicit_off_is_checked():
    with pytest.raises(ValidationError):
        _built_calendar().serialize(add_implicit=False)


EXACT = (
    "BEGIN:VCARD\r\n"
    "VERSION:3.0\r\n"
    "FN:x\r\n"
    "N:x;;;;\r\n"
    "NOTE;ENCODING=8BIT:plain\r\n"
    "PHOTO;BASE64:aGVsbG8=\r\n"
    "END:VCARD\r\n"
)


def test_exact_output():
    """With everything off, a parsed card is written as it is."""
    card = vobject.readOne(EXACT)
    assert card.serialize(add_implicit=False, conform=False, validate=False) == EXACT
    assert card.serialize() != EXACT  # conformed: ENCODING=b, no 8BIT


@pytest.mark.parametrize("params", ["ENCODING=QUOTED-PRINTABLE", "QUOTED-PRINTABLE"])
def test_quoted_printable_written_exactly(params):
    text = f"BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\nNOTE;{params}:a=3Db\r\nEND:VCARD\r\n"
    card = vobject.readOne(text)
    assert card.serialize() == text
    assert card.serialize(add_implicit=False, conform=False, validate=False) == text


def test_quoted_printable_unencodable_raises():
    card = vobject.readOne(
        "BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\nNOTE;CHARSET=ISO-8859-1;QUOTED-PRINTABLE:a\r\nEND:VCARD\r\n"
    )
    card.note.value = "日本"
    with pytest.raises(VObjectError, match="Can't encode NOTE as ISO-8859-1") as info:
        card.serialize()
    assert info.value.lineNumber == 5
    assert card.note.value == "日本"


def test_quoted_printable_in_component_without_behavior():
    component = vobject.readOne("BEGIN:FOO\r\nNOTE;ENCODING=QUOTED-PRINTABLE:a=3Db\r\nEND:FOO\r\n")
    expected = "BEGIN:FOO\r\nNOTE;ENCODING=QUOTED-PRINTABLE:a=3Db\r\nEND:FOO\r\n"
    assert component.serialize() == expected
    assert component.serialize(conform=False) == expected


class _OldStyleBehavior(vobject.vcard.VCard3_0):
    """A user behavior whose serialize() takes no extra keywords."""

    @classmethod
    def serialize(cls, obj, buf, lineLength, validate):  # pylint: disable=arguments-differ
        return "old-style"


def test_behavior_without_flag_keywords_still_works():
    card = _built_card()
    assert card.serialize(behavior=_OldStyleBehavior) == "old-style"
    with pytest.raises(TypeError):
        card.serialize(behavior=_OldStyleBehavior, add_implicit=False)
