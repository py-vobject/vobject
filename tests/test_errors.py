"""vobject.errors: its exceptions, the codes they have, and where else they can be imported from."""

import ast
import datetime
import pathlib
import pickle
import re

import pytest

import vobject
from vobject import base, errors, icalendar

CLASSES = {
    "InvalidValueError": "ParseError",
    "NativeValueError": "SerializationError",
    "ParseError": "VObjectError",
    "RecurrenceError": "VObjectError",
    "SerializationError": "VObjectError",
    "UnsupportedError": "ParseError",
    "ValidationError": "VObjectError",
}
NAMES = ["VObjectError", *CLASSES]
OLD_NAMES = {"NativeError": "NativeValueError", "ValidateError": "ValidationError"}


@pytest.mark.parametrize("name", [*NAMES, *OLD_NAMES])
def test_importable_from_base(name):
    """Existing `except vobject.base.ParseError` code catches what's raised."""
    assert getattr(base, name) is getattr(errors, name)


@pytest.mark.parametrize("name", NAMES)
def test_importable_from_the_package(name):
    assert getattr(vobject, name) is getattr(errors, name)


@pytest.mark.parametrize("name", ["ParseError", "VObjectError", *OLD_NAMES])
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


@pytest.mark.parametrize("old, new", OLD_NAMES.items())
@pytest.mark.parametrize("module", ["base", "errors", "icalendar"])
def test_old_name_is_deprecated(module, old, new, deprecation_warnings):
    with pytest.warns(vobject.VObjectDeprecationWarning) as caught:
        exec(f"from vobject.{module} import {old}", found := {})  # pylint: disable=exec-used
    assert found[old] is getattr(errors, new)
    assert [str(w.message) for w in caught] == [
        f"vobject.{module}.{old} is deprecated; use vobject.errors.{new} instead"
    ]
    assert caught[0].filename == "<string>"  # where it's used, not in vobject


@pytest.mark.parametrize("old, new", OLD_NAMES.items())
def test_no_deprecation_warning_by_default(old, new, recwarn):
    assert getattr(base, old) is getattr(errors, new)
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
    documented = set(re.findall(r"``([a-z0-9]+(?:-[a-z0-9]+)*)``", errors.__doc__)) - {"code", "vobject"}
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
        ("DTSTAMP;VALUE=DATE:20260101", "20260101", "(VALUE must be|expected a) DATE-TIME"),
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
        ("VERSION:4.0\r\nFN:x\r\nUID:1\r\nUID:2\r\n", "too-many", "UID"),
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
    with pytest.raises(errors.NativeValueError) as error:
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


# ------------------------------------------------ nothing else is raised


def test_raised_errors_are_specific():
    """
    VObjectError is a base class: only newFromBehavior() raises it itself, as an
    unknown name may come from data.  Every error says what's wrong with a code.
    """
    plain, no_code = [], []
    for path in pathlib.Path(vobject.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in NAMES):
                continue
            where = f"{path.name}:{node.lineno}"
            if node.func.id == "VObjectError":
                plain.append(path.name)
            if "code" not in [keyword.arg for keyword in node.keywords]:
                no_code.append(where)
    assert plain == ["base.py"]
    assert not no_code


GROUP = "DTSTAMP:20260101T000000Z\r\nDTSTART:20260101T000000Z\r\nitem1.SUMMARY:x"


def test_group_not_allowed():
    cal = vobject.readOne(event(GROUP))
    assert cal.validate() is False
    for function in (lambda: cal.validate(raiseException=True), cal.serialize):
        with pytest.raises(errors.ValidationError, match="At line 7: SUMMARY has a group") as error:
            function()
        assert (error.value.code, error.value.property_name) == ("group-not-allowed", "SUMMARY")


@pytest.mark.parametrize("name", ["vevent", "vtodo", "valarm", "vtimezone", "vavailability", "available", "vjournal"])
def test_validate_a_component_alone(name):
    """raiseException is optional for every component."""
    component = vobject.newFromBehavior(name, "2.0")
    assert component.validate() in (True, False)
    assert component.validate(complainUnrecognized=True) in (True, False)


def test_wrong_profile():
    with pytest.raises(errors.ParseError, match="At line 2: PROFILE is 'VEVENT'.* VCARD") as error:
        vobject.readOne("BEGIN:VCARD\r\nPROFILE:VEVENT\r\nVERSION:3.0\r\nEND:VCARD\r\n")
    assert error.value.code == "invalid-profile"


def test_line_number_of_missing_and_repeated():
    with pytest.raises(errors.ValidationError, match="^At line 1: VCARD components must contain at least 1 N$"):
        vobject.readOne("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nEND:VCARD\r\n", validate=True)
    dates = "DTSTAMP:20260101T000000Z\r\nDTSTART:20260101T000000Z\r\nSUMMARY:a\r\nSUMMARY:b"
    with pytest.raises(errors.ValidationError, match="^At line 8: VEVENT .* more than 1 SUMMARY$"):
        vobject.readOne(event(dates), validate=True)
    with pytest.raises(errors.ValidationError, match="^At line 3: .*both DTEND and DURATION"):
        vobject.readOne(event("DTSTART:20260101T000000Z\r\nDTEND:20260102T000000Z\r\nDURATION:P1D"), validate=True)


def test_empty_timezone():
    cal = vobject.readOne(calendar("BEGIN:VTIMEZONE\r\nEND:VTIMEZONE\r\n"))
    with pytest.raises(errors.ValidationError, match="TZID"):
        cal.serialize()
    assert "BEGIN:VTIMEZONE" in cal.serialize(validate=False)


class Nameless(datetime.tzinfo):
    """A time zone without a name, which always has daylight saving time."""

    def utcoffset(self, dt):
        return datetime.timedelta(hours=2)

    def dst(self, dt):
        return datetime.timedelta(hours=1)

    def tzname(self, dt):
        return "X"


def test_timezone_that_cannot_be_named():
    cal = vobject.iCalendar()
    cal.add("vevent").add("dtstart").value = datetime.datetime(2026, 1, 1, tzinfo=Nameless())
    with pytest.raises(errors.SerializationError, match="Unable to guess TZID") as error:
        cal.serialize()
    assert error.value.code == "unknown-timezone"


@pytest.mark.parametrize(
    "line, code, problem",
    [
        ("RRULE:FREQ=SOMETIMES", "invalid-rule", "FREQ"),
        ("RRULE:FREQ=DAILY;BYDAY=XX", "invalid-rule", "BYDAY"),
        ("RRULE:FREQ=DAILY;UNTIL=x", "invalid-rule", "UNTIL"),
        ("RRULE:", "invalid-rule", "empty"),
        ("RRULE:FREQ=DAILY;INTERVAL=0", "invalid-rule", "INTERVAL=0"),
        ("EXRULE:FREQ=MONTHLY;BYMONTH=2;BYMONTHDAY=30", "rule-never-matches", "never matches"),
        ("RDATE;VALUE=TIME:083000", "invalid-date", "083000"),
    ],
)
@pytest.mark.parametrize("add_rdate", [False, True])
def test_rule_that_cannot_be_expanded(line, code, problem, add_rdate):
    vevent = vobject.readOne(event(f"DTSTART:20260101T000000Z\r\n{line}")).vevent
    with pytest.raises(errors.RecurrenceError, match=problem) as error:
        vevent.getrruleset(addRDate=add_rdate)
    name = re.split("[:;]", line)[0]
    assert (error.value.code, error.value.property_name, error.value.lineNumber) == (code, name, 6)


@pytest.mark.parametrize("value", [5, None, ["a"], {}, b"x", datetime.date(2026, 1, 1), object()])
def test_value_of_an_unsuitable_type(value):
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name("x")
    card.add("note").value = value
    cal = vobject.iCalendar()
    cal.add("vevent").add("summary").value = value
    for thing, name in ((card, "NOTE"), (cal, "SUMMARY")):
        with pytest.raises(errors.NativeValueError, match=name) as error:
            thing.serialize()
        assert error.value.property_name == name


def test_charset_for_a_utf8_object():
    """Whether charset= applies depends on the version, which comes from the data."""
    text = "BEGIN:VCARD\r\nVERSION:4.0\r\nFN:x\r\nEND:VCARD\r\n"
    card = vobject.readOne(text.encode(), charset="latin-1")
    for function in (
        lambda: vobject.readOne(text.encode(), validate=True, charset="latin-1"),
        lambda: card.serialize_to_bytes(charset="latin-1"),
    ):
        with pytest.raises(errors.ValidationError, match="charset= doesn't apply to VCARD") as error:
            function()
        assert error.value.code == "charset-not-allowed"
    with pytest.raises(ValueError, match="unknown charset 'nope'"):
        vobject.readOne(text.encode(), charset="nope")


def test_mistakes_in_the_calling_code():
    """These can't come from data, so they're Python's own exceptions."""
    card = vobject.vCard()
    with pytest.raises(TypeError, match="note_list must be a list, not str; set note "):
        card.note_list = "a"
    with pytest.raises(TypeError, match="use the class itself"):
        vobject.behavior.Behavior()
    with pytest.raises(TypeError, match="expected a Component or ContentLine, not str"):
        vobject.behavior.Behavior.validate("a")


def test_unknown_behavior():
    with pytest.raises(errors.VObjectError, match="unknown component or property name 'NOPE'") as error:
        vobject.newFromBehavior("nope")
    assert error.value.code == "unknown-behavior"
