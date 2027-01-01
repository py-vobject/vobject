"""vobject.errors: its exceptions, the codes they have, and where else they can be imported from."""

import pathlib
import pickle
import re

import pytest

import vobject
from vobject import base, errors, icalendar

CLASSES = {
    "InvalidValueError": "ParseError",
    "NativeError": "SerializationError",
    "ParseError": "VObjectError",
    "RecurrenceError": "VObjectError",
    "SerializationError": "VObjectError",
    "UnsupportedError": "ParseError",
    "ValidationError": "VObjectError",
}
NAMES = ["VObjectError", *CLASSES]


@pytest.mark.parametrize("name", [*NAMES, "ValidateError"])
def test_importable_from_base(name):
    """Existing `except vobject.base.ParseError` code catches what's raised."""
    assert getattr(base, name) is getattr(errors, name)


@pytest.mark.parametrize("name", ["NativeError", "ParseError", "VObjectError", "ValidateError"])
def test_importable_from_icalendar(name):
    assert getattr(icalendar, name) is getattr(errors, name)


@pytest.mark.parametrize("name, parent", CLASSES.items())
def test_hierarchy(name, parent):
    assert getattr(errors, name).__base__ is getattr(errors, parent)


def test_recurrence_error_is_a_value_error():
    assert issubclass(errors.RecurrenceError, ValueError)


@pytest.fixture(name="deprecation_warnings")
def fixture_deprecation_warnings(monkeypatch):
    monkeypatch.setattr("vobject.deprecation._enabled", True)


@pytest.mark.parametrize("module", ["base", "errors", "icalendar"])
def test_validate_error_is_deprecated(module, deprecation_warnings):
    with pytest.warns(vobject.VObjectDeprecationWarning) as caught:
        exec(f"from vobject.{module} import ValidateError", found := {})  # pylint: disable=exec-used
    assert found["ValidateError"] is errors.ValidationError
    assert [str(w.message) for w in caught] == [
        f"vobject.{module}.ValidateError is deprecated; use vobject.errors.ValidationError instead"
    ]
    assert caught[0].filename == "<string>"  # where it's used, not in vobject


def test_no_deprecation_warning_by_default(recwarn):
    assert base.ValidateError is errors.ValidationError
    assert not recwarn.list


def test_new_names_do_not_warn(deprecation_warnings, recwarn):
    for name in NAMES:
        getattr(base, name)
    assert not recwarn.list


@pytest.mark.parametrize("module", [base, errors, icalendar])
def test_unknown_name(module):
    with pytest.raises(AttributeError, match=f"module '{module.__name__}' has no attribute 'NoSuchError'"):
        module.NoSuchError  # pylint: disable=pointless-statement


@pytest.mark.parametrize("name", NAMES)
def test_message(name):
    exception = getattr(errors, name)
    assert str(exception("no good")) == "'no good'"
    assert not hasattr(exception("no good"), "lineNumber")
    assert exception("no good").code == "error"
    assert exception("no good").property_name is None
    assert str(exception("no good", 7)) == "At line 7: no good"
    assert exception("no good", 7).lineNumber == 7


@pytest.mark.parametrize("name", NAMES)
def test_pickle(name):
    exception = getattr(errors, name)
    error = pickle.loads(pickle.dumps(exception("no good", 7, code="invalid-date", property_name="DUE")))
    assert type(error) is exception
    assert str(error) == "At line 7: no good"
    assert (error.code, error.property_name) == ("invalid-date", "DUE")


def test_codes_are_documented():
    """Every code in the source is in the description of vobject.errors, and the reverse."""
    used = {"error"}
    for path in pathlib.Path(vobject.__file__).parent.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        used.update(re.findall(r'\b(?:code=|invalidValueCode = )"([a-z0-9-]+)"', text))
        # the problems that validating a vCard finds
        used.update(re.findall(r'"error",\s*"([a-z0-9-]+)"', text))
        used.update(re.findall(r'(?:yield|return) \(\s*"([a-z0-9]+(?:-[a-z0-9]+)+)",', text))
    used.add("invalid-rule")
    documented = set(re.findall(r"``([a-z0-9]+(?:-[a-z0-9]+)*)``", errors.__doc__)) - {"code"}
    assert used == documented


def calendar(text):
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{text}END:VCALENDAR\r\n"


def event(text):
    return calendar(f"BEGIN:VEVENT\r\nUID:1\r\n{text}\r\nEND:VEVENT\r\n")


def alarm(text):
    return event(f"BEGIN:VALARM\r\n{text}\r\nEND:VALARM")


def zone(rule="", start="DTSTART:19700101T000000", offsetto="+0000"):
    return calendar(
        "BEGIN:VTIMEZONE\r\nTZID:X\r\nBEGIN:STANDARD\r\n"
        f"{start}\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:{offsetto}\r\n{rule}END:STANDARD\r\nEND:VTIMEZONE\r\n"
    )


@pytest.mark.parametrize(
    "data, line, code, name",
    [
        (event("DTSTART:20261345T000000"), 5, "invalid-date", "DTSTART"),
        (event("DTSTART;VALUE=DATE:tomorrow"), 5, "invalid-date", "DTSTART"),
        (event("RDATE:20260101T000000,nope"), 5, "invalid-date", "RDATE"),
        (event("RDATE;VALUE=PERIOD:20260101T000000Z"), 5, "invalid-date", "RDATE"),
        (event("DURATION:1 hour"), 5, "invalid-duration", "DURATION"),
        (alarm("TRIGGER:soon"), 6, "invalid-duration", "TRIGGER"),
        (alarm("TRIGGER;VALUE=TEXT:soon"), 6, "invalid-value", "TRIGGER"),
        (zone(start="DTSTART:x"), 6, "invalid-date", "DTSTART"),
        (zone(offsetto="+5"), 8, "invalid-offset", "TZOFFSETTO"),
        (zone("RDATE:x\r\n"), 9, "invalid-date", "RDATE"),
        (zone("RRULE:FREQ=SOMETIMES\r\n"), 9, "invalid-rule", "RRULE"),
        (zone("RRULE:FREQ=YEARLY;INTERVAL=0\r\n"), 9, "invalid-rule", "RRULE"),
        (zone("RRULE:FREQ=YEARLY;BYMONTH=13\r\n"), 9, "invalid-rule", "RRULE"),
        (zone("RRULE:FREQ=YEARLY;UNTIL=20261345\r\n"), 9, "invalid-rule", "RRULE"),
    ],
)
def test_invalid_value(data, line, code, name):
    with pytest.raises(errors.InvalidValueError) as error:
        vobject.readOne(data)
    assert (error.value.lineNumber, error.value.code, error.value.property_name) == (line, code, name)
    assert error.value.inputs == data


@pytest.mark.parametrize(
    "rule",
    [
        "FREQ=SECONDLY",
        "FREQ=YEARLY;BYWEEKNO=5",
        "FREQ=YEARLY;BYMONTH=3,10;BYDAY=-1SU",
        "FREQ=YEARLY;BYMONTH=3;BYDAY=SA,SU",
        "FREQ=YEARLY;BYMONTH=3;BYDAY=6SU",
        "FREQ=YEARLY;BYMONTH=3;BYDAY=SU;BYSETPOS=6",
        "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30",
    ],
)
def test_unsupported_rule(rule):
    with pytest.raises(errors.UnsupportedError) as error:
        vobject.readOne(zone(f"RRULE:{rule}\r\n"))
    assert (error.value.lineNumber, error.value.code) == (9, "unsupported-rule")


@pytest.mark.parametrize(
    "data, exception, code",
    [
        ("", errors.ParseError, "no-components"),
        ("BEGIN:VCARD\r\nno colon\r\nEND:VCARD\r\n", errors.ParseError, "invalid-line"),
        ("BEGIN:VCARD\r\nFN:x\r\n", errors.ParseError, "unclosed-component"),
        ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nEND:VCALENDAR\r\n", errors.ParseError, "unclosed-component"),
        ("END:VCARD\r\n", errors.ParseError, "unopened-component"),
        ("BEGIN:A\r\n" * 101, errors.UnsupportedError, "nested-too-deeply"),
        (zone().replace("TZID:X\r\n", ""), errors.ParseError, "missing-required"),
    ],
)
def test_structure(data, exception, code):
    with pytest.raises(errors.ParseError) as error:
        vobject.readOne(data)
    assert type(error.value) is exception
    assert error.value.code == code


@pytest.mark.parametrize("validate", [False, True])
@pytest.mark.parametrize(
    "line, value, problem",
    [
        # Python's own message, which differs between versions
        ("DTSTART:20261345T000000", "20261345T000000", "month must be in 1..12"),
        ("DTSTART:20260231T000000", "20260231T000000", "day .*(out of|in) range"),
        ("DTSTART;VALUE=DATE:20261345", "20261345", "month must be in 1..12"),
        ("DTSTAMP:20260101T250000Z", "20260101T250000Z", "hour must be in 0..23"),
        ("DTSTART:tomorrow", "tomorrow", "expected a DATE-TIME, such as 20260131T090000"),
        ("DTSTART;VALUE=DATE:tomorrow", "tomorrow", "expected a DATE, such as 20260131"),
        ("RDATE;VALUE=PERIOD:20260101T000000Z", "20260101T000000Z", "expected a PERIOD, such as"),
        # which of several values is wrong
        ("EXDATE:20260101T000000,20260199T000000", "'20260199T000000'", "'20260199T000000': day "),
    ],
)
def test_message_says_what_is_wrong(line, value, problem, validate):
    with pytest.raises((errors.InvalidValueError, errors.ValidationError)) as error:
        vobject.readOne(event(line), validate=validate)
    message = str(error.value)
    assert message.startswith(f"At line 5: {line.split(':')[0].split(';')[0]}: invalid ")
    assert value in message
    assert re.search(problem, message)


def test_cause():
    with pytest.raises(errors.InvalidValueError) as error:
        vobject.readOne(event("DTSTART:20261345T000000"))
    assert isinstance(error.value.__cause__, ValueError)


def test_long_value_is_shortened():
    with pytest.raises(errors.InvalidValueError) as error:
        vobject.readOne(event("DTSTART:" + "x" * 5000))
    assert len(str(error.value)) < 200


@pytest.mark.parametrize(
    "card, code, name",
    [
        ("VERSION:3.0\r\nN:x\r\n", "missing-required", "FN"),
        ("VERSION:4.0\r\nFN:x\r\nUID:1\r\nUID:2\r\n", "too-many", None),
        ("VERSION:4.0\r\nFN:x\r\nTEL;PREF=0:1\r\n", "invalid-pref", "TEL"),
        ("VERSION:3.0\r\nFN:x\r\nN:x\r\nPHOTO;ENCODING=b:A\r\n", "invalid-encoding", "PHOTO"),
        ("VERSION:3.0\r\nFN:x\r\nN:x\r\nNOTE;ENCODING=QUOTED-PRINTABLE:y\r\n", "encoding-not-allowed", "NOTE"),
    ],
)
def test_validation(card, code, name):
    with pytest.raises(errors.ValidationError) as error:
        vobject.readOne(f"BEGIN:VCARD\r\n{card}END:VCARD\r\n", validate=True)
    assert (error.value.code, error.value.property_name) == (code, name)


def test_same_code_when_validating():
    with pytest.raises(errors.ValidationError) as error:
        vobject.readOne(event("DTSTART:20261345T000000"), validate=True)
    assert (error.value.code, error.value.property_name) == ("invalid-date", "DTSTART")


def test_invalid_charset():
    card = b"BEGIN:VCARD\r\nVERSION:2.1\r\nN:x\r\nNOTE;CHARSET=nope:\xe9\r\nEND:VCARD\r\n"
    with pytest.raises(errors.InvalidValueError) as error:
        vobject.readOne(card, validate=True)
    assert (error.value.lineNumber, error.value.code, error.value.property_name) == (4, "invalid-charset", "NOTE")


def test_serialization_errors():
    card = vobject.vCard("2.1")
    card.add("n").value = vobject.vcard.Name("x")
    note = card.add("note")
    note.value = "\u20ac"
    note.charset_param = "latin-1"
    with pytest.raises(errors.SerializationError) as error:
        card.serialize_to_bytes()
    assert (error.value.code, error.value.property_name) == ("invalid-charset", "NOTE")


def test_native_error():
    vevent = vobject.newFromBehavior("vevent")
    vevent.add("dtstart").value = 5
    with pytest.raises(errors.NativeError) as error:
        vevent.serialize(validate=False)
    assert (error.value.code, error.value.property_name) == ("invalid-date", "DTSTART")
    assert "int" in error.value.msg
    assert error.value.__cause__ is not None


@pytest.mark.parametrize(
    "rule, code",
    [("FREQ=DAILY;INTERVAL=0", "invalid-rule"), ("FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", "rule-never-matches")],
)
def test_recurrence_error(rule, code):
    vevent = vobject.readOne(event(f"DTSTART:20260101T000000\r\nRRULE:{rule}")).vevent
    with pytest.raises(errors.RecurrenceError) as error:
        vevent.getrruleset()
    assert error.value.code == code
