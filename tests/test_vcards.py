import io

import pytest

import vobject

vcard_with_groups = (
    "home.begin:vcard\r\n"
    "version:3.0\r\n"
    "source:ldap://cn=Meister%20Berger,o=Universitaet%20Goerlitz,c=DE\r\n"
    "name:Meister Berger\r\n"
    "fn:Meister Berger\r\n"
    "n:Berger;Meister\r\n"
    "bday;value=date:1963-09-21\r\n"
    "o:Universitæt Görlitz\r\n"
    "title:Mayor\r\n"
    "title;language=de;value=text:Burgermeister\r\n"
    "note:The Mayor of the great city of\r\n"
    "  Goerlitz in the great country of Germany.\\nNext line.\r\n"
    "email;internet:mb@goerlitz.de\r\n"
    "home.tel;type=fax,voice;type=msg:+49 3581 123456\r\n"
    "home.label:Hufenshlagel 1234\\n\r\n"
    " 02828 Goerlitz\\n\r\n"
    " Deutschland\r\n"
    "END:VCARD\r\n"
)

simple_3_0_test = (
    "BEGIN:VCARD\r\n"
    "VERSION:3.0\r\n"
    "FN:Daffy Duck Knudson (with Bugs Bunny and Mr. Pluto)\r\n"
    "N:Knudson;Daffy Duck (with Bugs Bunny and Mr. Pluto)\r\n"
    "NICKNAME:gnat and gnu and pluto\r\n"
    "BDAY;value=date:02-10\r\n"
    "TEL;type=HOME:+01-(0)2-765.43.21\r\n"
    "TEL;type=CELL:+01-(0)5-555.55.55\r\n"
    "ACCOUNT;type=HOME:010-1234567-05\r\n"
    "ADR;type=HOME:;;Haight Street 512\\;\\nEscape\\, Test;Novosibirsk;;80214;Gnuland\r\n"
    "TEL;type=HOME:+01-(0)2-876.54.32\r\n"
    "ORG:University of Novosibirsk;Department of Octopus Parthenogenesis\r\n"
    "END:VCARD\r\n"
)


def test_vcard_creation():
    """
    Test creating a vCard
    """
    vcard = vobject.base.newFromBehavior("vcard", "3.0")
    assert str(vcard) == "<VCARD| []>"


def test_default_behavior():
    """
    Default behavior test.
    """
    card = vobject.readOne(io.StringIO(vcard_with_groups))
    assert vobject.base.getBehavior("note") is None
    assert (
        str(card.note.value) == "The Mayor of the great city of Goerlitz in the great country of Germany.\nNext line."
    )


def test_with_groups():
    """
    vCard groups test
    """
    card = vobject.readOne(io.StringIO(vcard_with_groups))
    assert str(card.group) == "home"
    assert str(card.tel.group) == "home"

    card.group = card.tel.group = "new"
    assert str(card.tel.serialize().strip()) == "new.TEL;TYPE=fax,voice,msg:+49 3581 123456"
    assert str(card.serialize().splitlines()[0]) == "new.BEGIN:VCARD"


def test_vcard_3_parsing():
    """
    VCARD 3.0 parse test
    """
    card = vobject.base.readOne(io.StringIO(simple_3_0_test))
    # value not rendering correctly?
    # self.assertEqual(
    #    card.adr.value,
    #    "<Address: Haight Street 512;\nEscape, Test\nNovosibirsk,  80214\nGnuland>"
    # )
    assert card.org.value == ["University of Novosibirsk", "Department of Octopus Parthenogenesis"]

    for _ in range(3):
        new_card = vobject.base.readOne(card.serialize())
        assert new_card.org.value == card.org.value
        card = new_card


def test_vcard_factory_default_version():
    """
    vCard() still creates a 3.0 card by default.
    """
    card = vobject.vCard()
    assert card.behavior.versionString == "3.0"
    card.add("fn").value = "Jane Doe"
    card.add("n").value = vobject.vcard.Name(family="Doe", given="Jane")
    assert "VERSION:3.0\r\n" in card.serialize()


def test_vcard_factory_2_1():
    """
    vCard("2.1") creates a 2.1 card, written with VERSION:2.1.
    """
    card = vobject.vCard("2.1")
    assert card.behavior is vobject.vcard.VCard2_1
    card.add("fn").value = "Jane Doe"
    card.add("n").value = vobject.vcard.Name(family="Doe", given="Jane")
    assert "VERSION:2.1\r\n" in card.serialize()


@pytest.mark.parametrize("version", ["5.0", "4", "3", "2.0", "", None])
def test_vcard_factory_unsupported_version(version):
    """
    vCard() rejects versions it can't create, rather than making a 3.0 card.
    """
    with pytest.raises(ValueError):
        vobject.vCard(version)


@pytest.mark.parametrize(("version", "behavior"), [("2.1", "VCard2_1"), ("3.0", "VCard3_0"), ("4.0", "VCard4_0")])
def test_parsed_vcard_behavior(version, behavior):
    """
    Parsing picks the vCard behavior from the VERSION line.
    """
    card = vobject.readOne(f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\nEND:VCARD\r\n")
    assert card.behavior is getattr(vobject.vcard, behavior)
    assert f"VERSION:{version}\r\n" in card.serialize()


def _vcard(version, *lines):
    return (
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VCARD\r\n"
    )


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.startswith(name)]


@pytest.mark.parametrize("encoding", ["8BIT", "7BIT"])
def test_2_1_non_base64_encoding_is_text(encoding):
    """
    vCard 2.1's ENCODING=8BIT and 7BIT values are text, not base64.
    """
    card = vobject.readOne(_vcard("2.1", f"NOTE;ENCODING={encoding}:Café"))
    assert card.note.value == "Café"
    # Non-ASCII text can't be 7BIT, so conforming makes it 8BIT.
    expected = "NOTE;ENCODING=8BIT:Café" if encoding == "8BIT" else "NOTE;CHARSET=UTF-8;ENCODING=8BIT:Café"
    assert _lines(card, "NOTE") == [expected]
    assert [
        line for line in card.serialize(conform=False, validate=False).split("\r\n") if line.startswith("NOTE")
    ] == [f"NOTE;ENCODING={encoding}:Café"]


def test_2_1_base64_photo_round_trip():
    """
    A vCard 2.1 PHOTO;ENCODING=BASE64 decodes to bytes and serializes back.
    """
    card = vobject.readOne(_vcard("2.1", "PHOTO;JPEG;ENCODING=BASE64:/9j/4AAQSkZJRg=="))
    assert card.photo.value == b"\xff\xd8\xff\xe0\x00\x10JFIF"
    assert _lines(card, "PHOTO") == ["PHOTO;JPEG;ENCODING=BASE64:/9j/4AAQSkZJRg=="]


def test_3_0_base64_photo_unchanged():
    """
    vCard 3.0 ENCODING=b serializes as before; Apple's bare BASE64 is
    written as ENCODING=b.
    """
    card = vobject.readOne(_vcard("3.0", "PHOTO;ENCODING=b;TYPE=JPEG:aGVsbG8="))
    assert card.photo.value == b"hello"
    assert _lines(card, "PHOTO") == ["PHOTO;ENCODING=b;TYPE=JPEG:aGVsbG8="]
    card = vobject.readOne(_vcard("3.0", "PHOTO;BASE64:aGVsbG8="))
    assert _lines(card, "PHOTO") == ["PHOTO;ENCODING=b:aGVsbG8="]


def test_base64_str_value_uses_utf_8():
    """
    A str value with ENCODING=b and no CHARSET is base64-encoded as UTF-8.
    """
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    note = card.add("note")
    note.value = "Café"
    note.encoding_param = "b"
    assert _lines(card, "NOTE") == ["NOTE;ENCODING=b:Q2Fmw6k="]


def test_base64_str_value_uses_charset_ebcdic():
    """
    A str value with ENCODING=b is base64-encoded in its CHARSET, here
    EBCDIC (IBM037), and is decoded back to text using that CHARSET.
    """
    card = vobject.readOne(_vcard("2.1"))
    note = card.add("note")
    note.value = "Café"
    note.encoding_param = "BASE64"
    note.charset_param = "IBM037"
    assert _lines(card, "NOTE") == ["NOTE;CHARSET=IBM037;ENCODING=BASE64:w4GGUQ=="]

    parsed = vobject.readOne(card.serialize())
    assert parsed.note.value == "Café"


@pytest.mark.parametrize(
    "line,charset",
    [
        ("NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9", "UTF-8"),
        ("NOTE;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:Caf=E9", "ISO-8859-1"),
        ("NOTE;CHARSET=SHIFT_JIS;ENCODING=QUOTED-PRINTABLE:=93=FA=96=7B", "SHIFT_JIS"),
        ("NOTE;QUOTED-PRINTABLE:Caf=C3=A9", None),
    ],
)
def test_2_1_quoted_printable_decoded_using_charset(line, charset):
    """
    Quoted-printable values are decoded using their CHARSET (UTF-8 by
    default), and written quoted-printable again in that CHARSET.
    """
    card = vobject.readOne(_vcard("2.1", line))
    assert card.note.value == ("日本" if charset == "SHIFT_JIS" else "Café")
    assert "QUOTED-PRINTABLE" in card.note.params.get("ENCODING", []) + card.note.singletonparams
    # 0x7B, the Shift_JIS trail byte of 本, is "{": printable, so written as is.
    assert _lines(card, "NOTE") == [line.replace("=7B", "{")]


def test_2_1_quoted_printable_unknown_property():
    """
    Properties without their own behavior are decoded too.
    """
    card = vobject.readOne(_vcard("2.1", "X-FOO;ENCODING=QUOTED-PRINTABLE:x=3Dy"))
    assert card.x_foo.value == "x=y"
    assert _lines(card, "X-FOO") == ["X-FOO;ENCODING=QUOTED-PRINTABLE:x=3Dy"]


@pytest.mark.parametrize(
    "order", ["ENCODING=QUOTED-PRINTABLE;ENCODING=8BIT", "ENCODING=8BIT;ENCODING=QUOTED-PRINTABLE"]
)
def test_2_1_encoding_listed_twice(order):
    """
    With ENCODING listed twice, the one that changes the value is used,
    instead of raising TypeError.
    """
    card = vobject.readOne(_vcard("2.1", f"NOTE;{order};CHARSET=UTF-8:Caf=C3=A9"))
    assert card.note.value == "Café"
    encoding = order.replace("ENCODING=", "").replace(";", ",")
    assert _lines(card, "NOTE") == [f"NOTE;CHARSET=UTF-8;ENCODING={encoding}:Caf=C3=A9"]


def test_conflicting_encodings_left_undecoded(caplog):
    """
    Two different transfer encodings can't both apply: the value is left
    as it is, with a warning.
    """
    card = vobject.readOne(_vcard("2.1", "NOTE;ENCODING=BASE64;ENCODING=QUOTED-PRINTABLE:abc=3D"))
    assert card.note.value == "abc=3D"
    assert "conflicting ENCODING" in caplog.text


@pytest.mark.parametrize(
    "line",
    ["NOTE;CHARSET=X-NO-SUCH;ENCODING=QUOTED-PRINTABLE:Caf=E9", "NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=E9"],
)
def test_quoted_printable_bad_charset_falls_back(line, caplog):
    """
    A CHARSET that's unknown or can't decode the value falls back (here to
    cp1252) with a warning, rather than failing the card; validate=True
    raises ParseError.
    """
    assert vobject.readOne(_vcard("2.1", line)).note.value == "Café"
    assert "Can't decode NOTE" in caplog.text
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(_vcard("2.1", line), validate=True)


@pytest.mark.parametrize(
    "version,line",
    [("2.1", "NOTE;ENCODING=BASE64;CHARSET=UTF-8:Q2Fmw6k="), ("3.0", "NOTE;ENCODING=b;CHARSET=UTF-8:Q2Fmw6k=")],
)
def test_base64_text_with_charset_is_text(version, line):
    """
    A base64 text property with a CHARSET decodes to text, not bytes, and
    is written back the same way.  (vCard 3.0 has no per-property CHARSET,
    so conforming drops it there; the value is UTF-8 either way.)
    """
    card = vobject.readOne(_vcard(version, line))
    assert card.note.value == "Café"
    name, _, value = line.partition(":")
    params = sorted(name.split(";")[1:], key=lambda p: p.split("=")[0])
    assert _lines(card, "NOTE", conform=False, validate=False) == [";".join(["NOTE"] + params) + ":" + value]
    if version == "3.0":
        params = [p for p in params if not p.startswith("CHARSET")]
    assert _lines(card, "NOTE") == [";".join(["NOTE"] + params) + ":" + value]


def test_base64_text_without_charset_stays_bytes():
    card = vobject.readOne(_vcard("3.0", "NOTE;ENCODING=b:Q2Fmw6k="))
    assert card.note.value == b"Caf\xc3\xa9"


def test_base64_text_undecodable_stays_bytes(caplog):
    card = vobject.readOne(_vcard("2.1", "NOTE;ENCODING=BASE64;CHARSET=UTF-8:/w=="))
    assert card.note.value == b"\xff"
    assert "Keeping NOTE as bytes" in caplog.text


@pytest.mark.parametrize("name", ["PHOTO", "LOGO", "SOUND", "KEY"])
def test_base64_binary_property_with_charset_stays_bytes(name):
    card = vobject.readOne(_vcard("2.1", f"{name};ENCODING=BASE64;CHARSET=UTF-8:Q2Fmw6k="))
    assert card.contents[name.lower()][0].value == b"Caf\xc3\xa9"
    assert _lines(card, name) == [f"{name};CHARSET=UTF-8;ENCODING=BASE64:Q2Fmw6k="]


def test_base64_missing_padding():
    card = vobject.readOne(_vcard("2.1", "PHOTO;ENCODING=BASE64:aGVsbG8"))
    assert card.photo.value == b"hello"


# A vCard 2.1 export from AOSP (Android) contacts, from PR #48, with the
# photo cut down to its first 150 bytes.  Note the ENCODING=BASE64;JPEG
# parameter order, folded base64, and the blank line ending the base64 data.
aosp_photo = (
    "BEGIN:VCARD\r\n"
    "VERSION:2.1\r\n"
    "N:;my former school;;;\r\n"
    "FN:should be ok to share\r\n"
    "TEL;HOME:+49123456789\r\n"
    "PHOTO;ENCODING=BASE64;JPEG:/9j/4AAQSkZJRgABAQAAAQABAAD/4gIoSUNDX1BST0ZJTEUAAQEAAAIYAAAAAAIQAABtbnRyU\r\n"
    " kdCIFhZWiAAAAAAAAAAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tY\r\n"
    " AAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\r\n"
    "\r\n"
    "END:VCARD\r\n"
)


def test_aosp_photo_round_trip():
    """
    An Android 2.1 card with a photo serializes, and the photo survives.
    """
    card = vobject.readOne(aosp_photo)
    photo = card.photo.value
    assert photo.startswith(b"\xff\xd8\xff\xe0") and len(photo) == 150
    assert vobject.readOne(card.serialize()).photo.value == photo


@pytest.mark.parametrize("version", ["2.1", "3.0"])
@pytest.mark.parametrize(
    "line,value",
    [
        ("NOTE:Hi Laurent,\\nsee you, then", "Hi Laurent,\nsee you, then"),
        ("TITLE:Smith, Jones & Co", "Smith, Jones & Co"),
        ("NOTE:escaped\\, and not, both", "escaped, and not, both"),
        (r"NOTE:a\;b\\c", "a;b\\c"),
        ("X-FOO:one,two", "one,two"),
    ],
)
def test_unescaped_commas_in_single_value(version, line, value):
    """
    An unescaped comma in a single-valued text property is part of the
    value: 2.1 doesn't escape commas, and some 3.0 producers don't either.
    It used to cut the value off at the first comma.
    """
    card = vobject.readOne(_vcard(version, line))
    assert card.contents[line.split(":")[0].lower()][0].value == value


def test_list_and_structured_values_still_split():
    card = vobject.readOne(_vcard("3.0", "CATEGORIES:a,b\\,c", "ADR:;;1 Main St,Apt 2;Town;;;", "ORG:Org;Unit"))
    assert card.categories.value == ["a", "b,c"]
    assert card.adr.value.street == ["1 Main St", "Apt 2"]
    assert card.org.value == ["Org", "Unit"]


@pytest.mark.parametrize(
    "version,org,value,written",
    [
        ("3.0", "Acme\\, Inc;Sales", ["Acme, Inc", "Sales"], "ORG:Acme\\, Inc;Sales"),
        ("3.0", "Acme, Inc;Sales", ["Acme, Inc", "Sales"], "ORG:Acme\\, Inc;Sales"),
        ("4.0", "Acme, Inc;Sales", ["Acme, Inc", "Sales"], "ORG:Acme\\, Inc;Sales"),
        ("2.1", "Acme, Inc;Sales", ["Acme, Inc", "Sales"], "ORG:Acme, Inc;Sales"),
        ("2.1", r"A\;B;C", ["A;B", "C"], r"ORG:A\;B;C"),
        ("3.0", "Solo", ["Solo"], "ORG:Solo"),
    ],
)
def test_org_components_are_text(version, org, value, written):
    """
    ORG components are single text values in every version: a comma is
    part of the text, so ORG with an unescaped comma reads as a string and
    serializes (it used to give a nested list that raised NativeValueError).
    """
    card = vobject.readOne(_vcard(version, f"ORG:{org}"))
    assert card.org.value == value
    assert _lines(card, "ORG") == [written]
    assert vobject.readOne(card.serialize()).org.value == value


def test_org_list_component_from_code_joined():
    """A component built as a list (as the old parser gave) is joined with commas."""
    card = vobject.readOne(_vcard("3.0", "ORG:x"))
    card.org.value = [["Acme", " Inc"], "Sales"]
    assert _lines(card, "ORG") == ["ORG:Acme\\, Inc;Sales"]


@pytest.mark.parametrize(
    "line,attribute,value",
    [("N:Smith, Jr;John;;;", "family", "Smith, Jr"), ("ADR:;;1 Main St, Apt 2;Town;;;", "street", "1 Main St, Apt 2")],
)
def test_2_1_name_and_address_components_are_text(line, attribute, value):
    """vCard 2.1's N and ADR components aren't lists: a comma is text."""
    text = _vcard("2.1", line)
    if line.startswith("N:"):
        text = text.replace("N:x;;;;\r\n", "", 1)  # _vcard() adds its own N
    card = vobject.readOne(text)
    prop = card.n if line.startswith("N:") else card.adr
    assert getattr(prop.value, attribute) == value
    assert _lines(card, line.split(":")[0] + ":") == [line]


def test_3_0_name_and_address_components_are_lists():
    card = vobject.readOne(_vcard("3.0", "ADR:;;1 Main St,Apt 2;Town;;;"))
    assert card.adr.value.street == ["1 Main St", "Apt 2"]


@pytest.mark.parametrize("profile", ["VCARD", "vCard", "vcard"])
def test_profile_is_case_insensitive(profile):
    """RFC 2426 sec. 4: the value of PROFILE is the case insensitive value "VCARD"."""
    text = f"BEGIN:VCARD\r\nPROFILE:{profile}\r\nVERSION:3.0\r\nN:Doe;John;;;\r\nFN:John Doe\r\nEND:VCARD\r\n"
    card = vobject.readOne(text, validate=True)
    assert card.name == "VCARD"
    assert card.fn.value == "John Doe"


def test_profile_of_another_object_is_rejected():
    with pytest.raises(vobject.base.VObjectError, match="already has a PROFILE"):
        vobject.readOne("BEGIN:VCARD\r\nPROFILE:VCALENDAR\r\nVERSION:3.0\r\nEND:VCARD\r\n")
