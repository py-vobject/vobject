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


@pytest.mark.parametrize("version", ["4.0", "3", "2.0", "", None])
def test_vcard_factory_unsupported_version(version):
    """
    vCard() rejects versions it can't create, rather than making a 3.0 card.
    """
    with pytest.raises(ValueError):
        vobject.vCard(version)


@pytest.mark.parametrize(
    ("version", "behavior"),
    [
        ("2.1", "VCard2_1"),
        ("3.0", "VCard3_0"),
        # No 4.0 behavior yet: parsed as 3.0, as before.
        ("4.0", "VCard3_0"),
    ],
)
def test_parsed_vcard_behavior(version, behavior):
    """
    Parsing picks the vCard behavior from the VERSION line.
    """
    card = vobject.readOne(f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\nEND:VCARD\r\n")
    assert card.behavior is getattr(vobject.vcard, behavior)
    assert f"VERSION:{version}\r\n" in card.serialize()
