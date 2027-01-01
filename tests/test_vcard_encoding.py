"""Version-specific ENCODING checking (validate) and output (serialize conform=)."""

import pytest

import vobject
from vobject.base import ValidationError


def _vcard(version, *lines):
    return (
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VCARD\r\n"
    )


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.startswith(name)]


def _state(card):
    return [
        (line.name, {k: list(v) for k, v in line.params.items()}, list(line.singletonparams)) for line in card.lines()
    ]


PHOTO = "aGVsbG8="

# (version, PHOTO params as read, valid?, PHOTO params written with conform=True)
BASE64_SPELLINGS = [
    ("3.0", "ENCODING=b", True, "ENCODING=b"),
    ("3.0", "ENCODING=B", True, "ENCODING=b"),
    ("3.0", "ENCODING=BASE64", False, "ENCODING=b"),
    ("3.0", "ENCODING=base64", False, "ENCODING=b"),
    ("3.0", "BASE64", False, "ENCODING=b"),  # Apple Address Book
    ("2.1", "ENCODING=BASE64", True, "ENCODING=BASE64"),
    ("2.1", "ENCODING=base64", True, "ENCODING=base64"),
    ("2.1", "BASE64", True, "BASE64"),
    ("2.1", "ENCODING=b", False, "ENCODING=BASE64"),
    ("2.1", "ENCODING=B", False, "ENCODING=BASE64"),
]


@pytest.mark.parametrize("version,params,valid,written", BASE64_SPELLINGS)
def test_base64_spelling_validate(version, params, valid, written):
    card = vobject.readOne(_vcard(version, f"PHOTO;{params}:{PHOTO}"))
    assert card.photo.value == b"hello"
    assert card.validate() is valid
    if not valid:
        with pytest.raises(ValidationError) as info:
            card.validate(raiseException=True)
        assert info.value.lineNumber == 5
        assert "isn't allowed on PHOTO in vCard " + version in str(info.value)


@pytest.mark.parametrize("version,params,valid,written", BASE64_SPELLINGS)
def test_base64_spelling_read_strictly(version, params, valid, written):
    text = _vcard(version, f"PHOTO;{params}:{PHOTO}")
    if valid:
        vobject.readOne(text, validate=True)
    else:
        with pytest.raises(ValidationError):
            vobject.readOne(text, validate=True)


@pytest.mark.parametrize("version,params,valid,written", BASE64_SPELLINGS)
def test_base64_spelling_conformed(version, params, valid, written):
    card = vobject.readOne(_vcard(version, f"PHOTO;{params}:{PHOTO}"))
    assert _lines(card, "PHOTO") == [f"PHOTO;{written}:{PHOTO}"]


@pytest.mark.parametrize("version,params,valid,written", BASE64_SPELLINGS)
def test_base64_spelling_not_conformed(version, params, valid, written):
    """With conform=False the spelling is written as it is."""
    card = vobject.readOne(_vcard(version, f"PHOTO;{params}:{PHOTO}"))
    assert _lines(card, "PHOTO", conform=False, validate=False) == [f"PHOTO;{params}:{PHOTO}"]
    if valid:
        assert _lines(card, "PHOTO", conform=False) == [f"PHOTO;{params}:{PHOTO}"]
    else:
        with pytest.raises(ValidationError):
            card.serialize(conform=False)


@pytest.mark.parametrize("params", ["ENCODING=8BIT", "ENCODING=7BIT", "8BIT", "7BIT"])
def test_no_op_encodings(params):
    """8BIT and 7BIT: valid in 2.1 and kept; not valid in 3.0, and dropped."""
    card = vobject.readOne(_vcard("2.1", f"NOTE;{params}:plain"))
    assert card.validate()
    assert _lines(card, "NOTE") == [f"NOTE;{params}:plain"]

    card = vobject.readOne(_vcard("3.0", f"NOTE;{params}:plain"))
    assert not card.validate()
    assert _lines(card, "NOTE") == ["NOTE:plain"]
    assert _lines(card, "NOTE", conform=False, validate=False) == [f"NOTE;{params}:plain"]


@pytest.mark.parametrize("params", ["ENCODING=QUOTED-PRINTABLE", "QUOTED-PRINTABLE"])
def test_quoted_printable(params):
    """QP: valid in 2.1 and written as QP; not valid in 3.0, written plain."""
    card = vobject.readOne(_vcard("2.1", f"NOTE;{params}:a=3Db"))
    assert card.validate()
    assert _lines(card, "NOTE") == [f"NOTE;{params}:a=3Db"]

    card = vobject.readOne(_vcard("3.0", f"NOTE;{params}:a=3Db"))
    with pytest.raises(ValidationError, match="write the value without a transfer encoding"):
        card.validate(raiseException=True)
    assert _lines(card, "NOTE") == ["NOTE:a=b"]


def test_unknown_encoding_is_invalid_and_kept():
    card = vobject.readOne(_vcard("3.0", "NOTE;ENCODING=X-FOO:abc"))
    with pytest.raises(ValidationError, match="unknown ENCODING=X-FOO"):
        card.validate(raiseException=True)
    assert _lines(card, "NOTE", validate=False) == ["NOTE;ENCODING=X-FOO:abc"]


def test_conflicting_encodings_are_invalid():
    card = vobject.readOne(_vcard("2.1", "NOTE;ENCODING=BASE64;ENCODING=QUOTED-PRINTABLE:abc"))
    with pytest.raises(ValidationError, match="conflicting ENCODING"):
        card.validate(raiseException=True)


def test_other_parameters_kept():
    card = vobject.readOne(_vcard("3.0", f"PHOTO;JPEG;BASE64;X-FOO=bar:{PHOTO}"))
    assert _lines(card, "PHOTO") == [f"PHOTO;JPEG;ENCODING=b;X-FOO=bar:{PHOTO}"]


@pytest.mark.parametrize("validate", [True, False])
def test_serialize_leaves_card_unchanged(validate):
    card = vobject.readOne(_vcard("3.0", f"PHOTO;BASE64:{PHOTO}", "NOTE;ENCODING=8BIT:x", "LOGO;ENCODING=BASE64:aGk="))
    before = _state(card)
    card.serialize(validate=validate)
    assert _state(card) == before
    assert card.photo.singletonparams == ["BASE64"]


def test_serialize_leaves_card_unchanged_when_check_fails():
    """The changes are undone even if validating the result fails."""
    card = vobject.readOne(_vcard("3.0", f"PHOTO;BASE64:{PHOTO}", "NOTE;ENCODING=X-FOO:abc"))
    before = _state(card)
    with pytest.raises(ValidationError):
        card.serialize()
    assert _state(card) == before


def test_2_1_bare_base64_round_trips():
    text = _vcard("2.1", f"PHOTO;JPEG;BASE64:{PHOTO}")
    card = vobject.readOne(text)
    assert card.photo.singletonparams == ["JPEG", "BASE64"]
    assert card.serialize() == text


def test_constructed_3_0_card_conformed():
    """A card built in code is conformed the same way as a parsed one."""
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    photo = card.add("photo")
    photo.value = b"hello"
    photo.encoding_param = "BASE64"
    assert not card.validate()
    assert _lines(card, "PHOTO") == [f"PHOTO;ENCODING=b:{PHOTO}"]
    assert _lines(card, "PHOTO", conform=False, validate=False) == [f"PHOTO;ENCODING=BASE64:{PHOTO}"]
    assert photo.encoding_param == "BASE64"


def test_constructed_2_1_card_conformed():
    card = vobject.vCard(version="2.1")
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    photo = card.add("photo")
    photo.value = b"hello"
    photo.encoding_param = "b"
    assert _lines(card, "PHOTO") == [f"PHOTO;ENCODING=BASE64:{PHOTO}"]


def test_positional_arguments_unchanged():
    card = vobject.readOne(_vcard("3.0"))
    assert card.serialize(None, 75, True) == card.serialize()
    assert card.serialize(None, 75, False) == card.serialize(validate=False)


def test_content_line_serialize_takes_conform():
    """A single line has no card version, so there's nothing to conform."""
    line = vobject.readOne(_vcard("3.0", f"PHOTO;BASE64:{PHOTO}")).photo
    assert line.serialize(conform=True) == line.serialize(conform=False)


# ------------------------------------------------------------ empty ENCODING


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
def test_empty_encoding_is_none(version):
    """An empty ENCODING= means no encoding: conform drops it, and the value is read as text."""
    card = vobject.readOne(_vcard(version, "NOTE;ENCODING=:hello"))
    assert card.note.value == "hello"
    assert _lines(card, "NOTE") == ["NOTE:hello"]
    assert card.note.params["ENCODING"] == [""]  # put back afterwards
    with pytest.raises(ValidationError, match="NOTE has an empty ENCODING; leave it out"):
        card.serialize(conform=False)
    assert _lines(card, "NOTE", conform=False, validate=False) == ["NOTE;ENCODING=:hello"]


# vCard version, PHOTO's parameters as read, and as written back.
_BASE64_PARAMS = [
    ("2.1", "ENCODING=BASE64", "ENCODING=BASE64"),
    ("2.1", "BASE64", "BASE64"),
    ("3.0", "ENCODING=b", "ENCODING=b"),
    ("3.0", "BASE64", "ENCODING=b"),
]


@pytest.mark.parametrize("version,params,written", _BASE64_PARAMS)
def test_invalid_base64_kept_unless_strict(version, params, written):
    """Invalid base64 is kept and written back as read; strict reading rejects it."""
    text = _vcard(version, f"PHOTO;{params}:AAECA")
    card = vobject.readOne(text)
    assert card.photo.value == "AAECA"
    assert _lines(card, "PHOTO") == [f"PHOTO;{written}:AAECA"]
    with pytest.raises(ValidationError, match="PHOTO: invalid base64"):
        vobject.readOne(text, validate=True)


@pytest.mark.parametrize("version,params,written", _BASE64_PARAMS)
def test_bytes_replacing_invalid_base64_are_encoded(version, params, written):
    """Bytes set in place of a value kept as read are written as base64."""
    card = vobject.readOne(_vcard(version, f"PHOTO;{params}:AAECA"))
    card.photo.value = b"\x01\x02"
    assert _lines(card, "PHOTO") == [f"PHOTO;{written}:AQI="]


@pytest.mark.parametrize(
    "start",
    ["data:image/png;base64,", "DATA:image/png;BASE64,", "data:;base64,", " data:image/svg+xml;charset=utf-8;base64,"],
)
@pytest.mark.parametrize("version,params,written", _BASE64_PARAMS)
def test_data_uri_given_as_base64(version, params, written, start):
    """A data: URI where base64 should be, as InfCloud writes, is decoded; strict reading rejects it."""
    text = _vcard(version, f"PHOTO;{params}:{start}{PHOTO}")
    card = vobject.readOne(text)
    assert card.photo.value == b"hello"
    assert _lines(card, "PHOTO") == [f"PHOTO;{written}:{PHOTO}"]
    with pytest.raises(ValidationError, match="PHOTO: invalid base64"):
        vobject.readOne(text, validate=True)


def test_percent_encoded_data_uri_given_as_base64():
    card = vobject.readOne(_vcard("3.0", "PHOTO;ENCODING=b:data:image/png;base64,aGVsbG8%3D"))
    assert card.photo.value == b"hello"


def test_data_uri_with_invalid_base64_kept():
    card = vobject.readOne(_vcard("3.0", "PHOTO;ENCODING=b:data:image/png;base64,AAECA"))
    assert card.photo.value == "data:image/png;base64,AAECA"
    assert _lines(card, "PHOTO") == ["PHOTO;ENCODING=b:data:image/png;base64,AAECA"]


def test_data_uri_given_as_base64_in_calendar():
    text = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:x\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20260101T000000Z\r\n"
        f"ATTACH;ENCODING=BASE64;VALUE=BINARY:data:image/png;base64,{PHOTO}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    cal = vobject.readOne(text)
    assert cal.vevent.attach.value == b"hello"
    assert f"ATTACH;ENCODING=BASE64;VALUE=BINARY:{PHOTO}\r\n" in cal.serialize()
    with pytest.raises(ValidationError, match="ATTACH: invalid base64"):
        vobject.readOne(text, validate=True)
