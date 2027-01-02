"""Setting a value keeps its line consistent, and serialize() works out VALUE and ENCODING."""

import copy
import datetime
import pickle

import pytest

import vobject
from vobject.base import ContentLine
from vobject.errors import NativeValueError
from vobject.values import Uri

URL = "http://example.com/a,b;c"
DATA = b"\x00\x01\x02"  # AAEC in base64


def _card(version, *lines):
    text = "".join(f"{line}\r\n" for line in ("BEGIN:VCARD", f"VERSION:{version}", "FN:x", "N:x;;;;", *lines))
    return vobject.readOne(text + "END:VCARD\r\n")


def _event(*lines):
    text = ("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:x", "BEGIN:VEVENT", "UID:1", "DTSTAMP:20260101T000000Z")
    text += ("DTSTART:20260101T000000Z", *lines, "END:VEVENT", "END:VCALENDAR", "")
    return vobject.readOne("\r\n".join(text))


def _written(obj, name, **options):
    """The one line of obj, when written, with this name."""
    lines = obj.serialize(**options).replace("\r\n ", "").split("\r\n")
    (line,) = [line for line in lines if line.startswith(name)]
    return line


@pytest.mark.parametrize("name", ["PHOTO", "LOGO", "SOUND", "KEY", "X-FOO"])
@pytest.mark.parametrize("version,parameters", [("2.1", ";ENCODING=BASE64"), ("3.0", ";ENCODING=b"), ("4.0", "")])
def test_vcard_bytes(version, parameters, name):
    card = _card(version)
    card.add(name).value = DATA
    written = _written(card, name)
    if version == "4.0":
        value = ";VALUE=uri" if name == "X-FOO" else ""
        assert written == f"{name}{value}:data:application/octet-stream;base64,AAEC"
    else:
        assert written == f"{name}{parameters}:AAEC"
    read = vobject.readOne(card.serialize()).contents[name.lower()][0].value
    assert (read.data if version == "4.0" else read) == DATA


@pytest.mark.parametrize(
    "version,name,written",
    [
        ("2.1", "PHOTO", f"PHOTO;VALUE=URL:{URL}"),
        ("2.1", "KEY", f"KEY;VALUE=URL:{URL}"),
        ("3.0", "PHOTO", f"PHOTO;VALUE=uri:{URL}"),
        ("3.0", "URL", f"URL:{URL}"),
        ("3.0", "X-FOO", f"X-FOO;VALUE=uri:{URL}"),
        # Not allowed to be URIs, so they're text
        ("3.0", "KEY", r"KEY;VALUE=text:http://example.com/a\,b\;c"),
        ("3.0", "NOTE", r"NOTE:http://example.com/a\,b\;c"),
        ("4.0", "PHOTO", f"PHOTO:{URL}"),
        ("4.0", "TEL", f"TEL;VALUE=uri:{URL}"),
        ("4.0", "X-FOO", f"X-FOO;VALUE=uri:{URL}"),
    ],
)
def test_vcard_uri(version, name, written):
    card = _card(version)
    card.add(name).value = Uri(URL)
    assert _written(card, name) == written
    assert vobject.readOne(card.serialize()).contents[name.lower()][0].value == URL


@pytest.mark.parametrize(
    "version,name,written",
    [
        ("2.1", "PHOTO", f"PHOTO;VALUE=URL:{URL}"),
        ("3.0", "PHOTO", f"PHOTO;VALUE=uri:{URL}"),
        ("3.0", "KEY", r"KEY;VALUE=text:http://example.com/a\,b\;c"),
        ("4.0", "PHOTO", f"PHOTO:{URL}"),
        ("4.0", "TEL", r"TEL:http://example.com/a\,b\;c"),
        ("4.0", "X-FOO", r"X-FOO:http://example.com/a\,b\;c"),
    ],
)
def test_plain_string_has_the_default_type(version, name, written):
    """Or, where that's binary, it's text or a URI, whichever is allowed."""
    card = _card(version)
    card.add(name).value = URL
    assert _written(card, name) == written


@pytest.mark.parametrize(
    "name,value,written",
    [
        ("ATTACH", DATA, "ATTACH;ENCODING=BASE64;VALUE=BINARY:AAEC"),
        ("IMAGE", DATA, "IMAGE;ENCODING=BASE64;VALUE=BINARY:AAEC"),
        ("X-FOO", DATA, "X-FOO;ENCODING=BASE64;VALUE=BINARY:AAEC"),
        ("ATTACH", URL, f"ATTACH:{URL}"),
        ("ATTACH", Uri(URL), f"ATTACH:{URL}"),
        ("X-FOO", Uri(URL), f"X-FOO;VALUE=URI:{URL}"),
        ("RELATED-TO", Uri(URL), f"RELATED-TO;VALUE=URI:{URL}"),
        # RFC 7986 and RFC 9253 require VALUE
        ("IMAGE", URL, f"IMAGE;VALUE=URI:{URL}"),
        ("CONFERENCE", URL, f"CONFERENCE;VALUE=URI:{URL}"),
        ("LINK", URL, f"LINK;VALUE=URI:{URL}"),
    ],
)
def test_calendar_values(name, value, written):
    calendar = _event()
    calendar.vevent.add(name).value = value
    assert _written(calendar, name) == written
    assert vobject.readOne(calendar.serialize()).vevent.contents[name.lower()][0].value == value


@pytest.mark.parametrize(
    "version,line,value,written",
    [
        ("3.0", "PHOTO;ENCODING=b;TYPE=JPEG:AAEC", URL, f"PHOTO;TYPE=JPEG;VALUE=uri:{URL}"),
        ("3.0", f"PHOTO;VALUE=uri:{URL}", DATA, "PHOTO;ENCODING=b:AAEC"),
        ("3.0", "PHOTO;ENCODING=QUOTED-PRINTABLE:x", DATA, "PHOTO;ENCODING=b:AAEC"),
        ("2.1", "PHOTO;BASE64:AAEC", URL, f"PHOTO;VALUE=URL:{URL}"),
        ("2.1", f"PHOTO;VALUE=URL:{URL}", DATA, "PHOTO;ENCODING=BASE64:AAEC"),
        ("2.1", "PHOTO;VALUE=INLINE;ENCODING=BASE64:AAEC", b"\x01", "PHOTO;ENCODING=BASE64;VALUE=INLINE:AQ=="),
        ("4.0", "PHOTO;ENCODING=b:AAEC", URL, f"PHOTO:{URL}"),
        ("4.0", "TEL;VALUE=uri:tel:+1", "+1 555", "TEL:+1 555"),
        # These still suit the value
        ("4.0", "TEL;VALUE=uri:tel:+1", "tel:+2", "TEL;VALUE=uri:tel:+2"),
        ("3.0", "NOTE;ENCODING=b;CHARSET=utf-8:YWJj", URL, "NOTE;ENCODING=b:aHR0cDovL2V4YW1wbGUuY29tL2EsYjtj"),
    ],
)
def test_stale_parameters_are_replaced(version, line, value, written):
    card = _card(version, line)
    name = line.partition(":")[0].partition(";")[0]
    card.contents[name.lower()][0].value = value
    assert _written(card, name) == written


def test_stale_calendar_parameters_are_replaced():
    calendar = _event("ATTACH;ENCODING=BASE64;VALUE=BINARY;FMTTYPE=a/b:AAEC")
    calendar.vevent.attach.value = URL
    assert _written(calendar, "ATTACH") == f"ATTACH;FMTTYPE=a/b:{URL}"


@pytest.mark.parametrize("line", ["PHOTO:AAEC", "PHOTO:http://example.com/x.jpg", "PHOTO;ENCODING=b:not base64!"])
def test_values_from_a_file_are_not_second_guessed(line):
    assert _written(_card("3.0", line), "PHOTO") == line


@pytest.mark.parametrize("line", ["ATTACH;ENCODING=BASE64:AAEC", f"IMAGE:{URL}"])
def test_calendar_values_from_a_file_are_not_second_guessed(line):
    assert _written(_event(line), line[:5]) == line


def test_text_with_base64_is_still_encoded():
    """A str that isn't a URL is data, if its ENCODING says so."""
    card = _card("3.0")
    photo = card.add("photo")
    photo.value = "abc"
    photo.encoding_param = "b"
    assert _written(card, "PHOTO") == "PHOTO;ENCODING=b:YWJj"


@pytest.mark.parametrize("value", [DATA, URL])
def test_serializing_leaves_the_line_as_it_was(value):
    card = _card("3.0")
    photo = card.add("photo")
    photo.value = value
    card.serialize()
    assert (photo.params, photo.singletonparams, photo.value, photo.encoded) == ({}, [], value, False)
    assert photo.serialize() == _written(card, "PHOTO") + "\r\n"


def test_uri_is_not_written_as_base64():
    card = _card("3.0")
    line = card.add("x-foo")
    line.value = Uri(URL)
    line.encoding_param = "b"
    assert _written(card, "X-FOO") == f"X-FOO;VALUE=uri:{URL}"


def test_conform_off_adds_nothing():
    card = _card("3.0")
    photo = card.add("photo")
    photo.value = URL
    assert ";VALUE" not in _written(card, "PHOTO", conform=False)
    photo.value = DATA
    with pytest.raises(NativeValueError, match="PHOTO value is bytes"):
        card.serialize(conform=False)


@pytest.mark.parametrize("version,name", [("3.0", "NOTE"), ("3.0", "URL"), ("4.0", "TEL")])
def test_bytes_where_they_are_not_allowed_raise(version, name):
    card = _card(version)
    card.add(name).value = DATA
    with pytest.raises(NativeValueError, match=f"{name} value is bytes"):
        card.serialize()


def test_python_value_on_an_untransformed_line():
    """It's converted when written, though the line wasn't made native when read."""
    text = _event().serialize()
    calendar = vobject.readOne(text, transform=False)
    calendar.vevent.dtstart.value = datetime.datetime(2027, 1, 2, 3, tzinfo=datetime.timezone.utc)
    assert _written(calendar, "DTSTART") == "DTSTART:20270102T030000Z"


def test_setting_a_value_replaces_one_kept_encoded():
    """Invalid base64 is kept as it was read, but a new value isn't already base64."""
    card = _card("3.0", "PHOTO;ENCODING=b:A")
    assert card.photo.encoded
    card.photo.value = "abc"
    assert not card.photo.encoded
    assert _written(card, "PHOTO") == "PHOTO;ENCODING=b:YWJj"


def test_duplicate_keeps_whether_the_value_is_encoded():
    photo = _card("3.0", "PHOTO;ENCODING=b:A").photo
    assert ContentLine.duplicate(photo).serialize() == photo.serialize() == "PHOTO;ENCODING=b:A\r\n"


def test_copies_and_pickles():
    photo = _card("3.0").add("photo")
    photo.value = DATA
    assert vars(photo)["value"] == DATA
    for copied in (copy.copy(photo), copy.deepcopy(photo), pickle.loads(pickle.dumps(photo))):
        assert copied == photo
        copied.value = URL
        assert (copied.value, photo.value) == (URL, DATA)


def test_pickle_from_an_older_version():
    """It has no setInCode."""
    photo = _card("3.0", "PHOTO;ENCODING=b:AAEC").photo
    del photo.__dict__["setInCode"]
    assert pickle.loads(pickle.dumps(photo)).serialize() == "PHOTO;ENCODING=b:AAEC\r\n"


def test_a_failed_write_leaves_everything_as_it_was():
    card = _card("3.0")
    card.add("photo").value = DATA
    card.add("note").value = DATA
    for _ in range(2):
        with pytest.raises(NativeValueError, match="NOTE value is bytes"):
            card.serialize()
        assert card.photo.params == {}
    card.note.value = "x"
    assert _written(card, "PHOTO") == "PHOTO;ENCODING=b:AAEC"
