"""The exceptions' module, vobject.errors, and the older places to import them from."""

import pickle

import pytest

import vobject
from vobject import base, errors, icalendar, vcard

NAMES = ["NativeError", "ParseError", "VObjectError", "ValidateError"]


@pytest.mark.parametrize("name", NAMES)
def test_importable_from_base(name):
    """Existing `except vobject.base.ParseError` code catches what's raised."""
    assert getattr(base, name) is getattr(errors, name)


@pytest.mark.parametrize("name", NAMES)
def test_importable_from_icalendar(name):
    assert getattr(icalendar, name) is getattr(errors, name)


@pytest.mark.parametrize("name", ["VObjectError", "ValidateError"])
def test_importable_from_vcard(name):
    assert getattr(vcard, name) is getattr(errors, name)


@pytest.mark.parametrize("name", NAMES)
def test_message(name):
    exception = getattr(errors, name)
    assert issubclass(exception, errors.VObjectError)
    assert str(exception("no good")) == "'no good'"
    assert not hasattr(exception("no good"), "lineNumber")
    assert str(exception("no good", 7)) == "At line 7: no good"
    assert exception("no good", 7).lineNumber == 7


def test_parse_error_attributes():
    data = "BEGIN:VCARD\r\nno colon\r\nEND:VCARD\r\n"
    with pytest.raises(errors.ParseError) as error:
        vobject.readOne(data)
    assert error.value.lineNumber == 2
    assert error.value.inputs == data


@pytest.mark.parametrize("name", NAMES)
def test_pickle(name):
    error = pickle.loads(pickle.dumps(getattr(errors, name)("no good", 7)))
    assert type(error) is getattr(errors, name)
    assert str(error) == "At line 7: no good"
