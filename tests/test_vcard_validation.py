"""vCard validation per version: required and single properties, PREF, MEMBER, value types (step 5a)."""

import logging

import pytest

import vobject
from vobject.base import ValidationError


def _read(*lines, version="4.0"):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\n" + "".join(f"{line}\r\n" for line in lines) + "END:VCARD\r\n"
    )


def _valid(card):
    return card.behavior.validate(card, raiseException=False)


# ------------------------------------------------------------ required: 3.0


def test_3_0_requires_n():
    """RFC 2426 sec. 5: VERSION, N and FN MUST be present."""
    card = _read("FN:x", version="3.0")
    assert not _valid(card)
    with pytest.raises(ValidationError, match="at least 1 N"):
        card.serialize(add_implicit=False)


def test_3_0_empty_n_added():
    """add_implicit adds an empty N, as it adds VERSION, so code that worked keeps working."""
    card = vobject.vCard()
    card.add("fn").value = "x"
    assert card.serialize() == "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:;;;;\r\nEND:VCARD\r\n"


def test_3_0_existing_n_kept():
    card = _read("FN:x", "N:Doe;Jane;;;", version="3.0")
    assert "N:Doe;Jane;;;" in card.serialize()
    assert len(card.contents["n"]) == 1


def test_3_0_requires_fn():
    with pytest.raises(ValidationError, match="at least 1 FN"):
        _read("N:x;;;;", version="3.0").serialize()


# ------------------------------------------------------------ required: 2.1


def test_2_1_needs_only_version():
    """vCard 2.1 requires VERSION; N "should" be there and FN is optional (it used to be required)."""
    card = _read("N:Doe;J;;;", version="2.1")
    assert _valid(card)
    assert card.serialize() == "BEGIN:VCARD\r\nVERSION:2.1\r\nN:Doe;J;;;\r\nEND:VCARD\r\n"
    card = _read("TEL:+1 555", version="2.1")
    assert _valid(card)
    assert "\r\nN:" not in card.serialize()  # no implicit N in 2.1


# ------------------------------------------------------------ required: 4.0


def test_4_0_n_optional_fn_required():
    card = _read("FN:x")
    assert _valid(card)
    assert "\r\nN:" not in card.serialize()
    with pytest.raises(ValidationError, match="at least 1 FN"):
        _read("N:x;;;;").serialize()


# ---------------------------------------------------------- single properties


@pytest.mark.parametrize(
    "name,value",
    [
        ("KIND", "individual"),
        ("BDAY", "19960415"),
        ("ANNIVERSARY", "20090808"),
        ("GENDER", "M"),
        ("REV", "19951031T222710Z"),
        ("UID", "urn:uuid:1"),
        ("BIRTHPLACE", "Somewhere"),
        ("DEATHPLACE", "Elsewhere"),
        ("DEATHDATE", "20200101"),
        ("CREATED", "20200101T000000Z"),
        ("LANGUAGE", "en"),
        ("N", "x;;;;"),
        ("PRODID", "-//x//y"),
    ],
)
def test_4_0_at_most_one(name, value):
    assert _valid(_read("FN:x", f"{name}:{value}"))
    card = _read("FN:x", f"{name}:{value}", f"{name}:{value}")
    assert not _valid(card)
    with pytest.raises(ValidationError, match=f"(at most one|more than 1) {name}"):
        card.serialize()


def test_4_0_alternatives_count_once():
    """Instances sharing an ALTID are one property (RFC 6350 5.4)."""
    card = _read("FN:x", "BDAY;ALTID=1:19960415", "BDAY;ALTID=1;VALUE=text;LANGUAGE=en:April 15th, 1996")
    assert _valid(card)
    assert not _valid(_read("FN:x", "BDAY;ALTID=1:19960415", "BDAY;ALTID=2:19960416"))


def test_3_0_single_properties_unchanged():
    """The 4.0 *1 rules don't apply to 3.0."""
    assert _valid(_read("FN:x", "N:x;;;;", "BDAY:1996-04-15", "BDAY:1996-04-16", version="3.0"))


# ------------------------------------------------------------------- PREF


@pytest.mark.parametrize("pref", ["1", "50", "100"])
def test_4_0_pref_valid(pref):
    assert _valid(_read("FN:x", f"TEL;PREF={pref}:tel:1"))


@pytest.mark.parametrize("pref", ["0", "101", "-1", "x", "1.5"])
def test_4_0_pref_invalid(pref):
    card = _read("FN:x", f"TEL;PREF={pref}:tel:1")
    assert not _valid(card)
    with pytest.raises(ValidationError, match="PREF must be an integer from 1 to 100"):
        card.serialize()


def test_3_0_pref_unchecked():
    assert _valid(_read("FN:x", "N:x;;;;", "TEL;PREF=0:1", version="3.0"))


# ----------------------------------------------------------------- MEMBER


def test_4_0_member_needs_group():
    card = _read("FN:x", "MEMBER:urn:uuid:1")
    with pytest.raises(ValidationError, match="MEMBER is only allowed in a card with KIND:group"):
        card.serialize()
    assert not _valid(_read("FN:x", "KIND:individual", "MEMBER:urn:uuid:1"))
    assert _valid(_read("FN:x", "KIND:group", "MEMBER:urn:uuid:1"))
    assert _valid(_read("FN:x", "KIND:Group", "MEMBER:urn:uuid:1"))


# ----------------------------------------------------------------- groups


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
@pytest.mark.parametrize("line", ["NICKNAME:Bob", "CATEGORIES:a,b", "UID:urn:uuid:1", "PRODID:x", "NOTE:x"])
def test_any_property_can_have_a_group(line, version):
    """RFC 2426 sec. 4, RFC 6350 sec. 3.3: contentline = [group "."] name ..."""
    lines = ("N:x;;;;", "FN:x", f"item1.{line}", "item1.X-ABLabel:y")
    card = _read(*lines, version=version)
    assert _valid(card)
    text = card.serialize()
    assert f"\r\nitem1.{line}\r\n" in text
    assert vobject.readOne(text, validate=True).serialize() == text


def test_group_set_from_code():
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("nickname", group="item1").value = "Bob"
    assert "\r\nitem1.NICKNAME:Bob\r\n" in card.serialize()


def test_icalendar_still_rejects_groups():
    calendar = vobject.iCalendar()
    calendar.add("vevent").add("categories", group="item1").value = ["a"]
    with pytest.raises(ValidationError, match="doesn't support groups"):
        calendar.serialize()


# ------------------------------------------------------------ value types


@pytest.mark.parametrize(
    "line", ["BDAY:circa 1800", "REV:19951031", "LANG:not a tag!", "TZ;VALUE=utc-offset:EST", "CLIENTPIDMAP:x"]
)
def test_4_0_value_type_mismatch_is_a_warning(line, caplog):
    """RFC 6350 says value and type MUST match, but the value is kept as written: logged, not raised."""
    card = _read("FN:x", line)
    with caplog.at_level(logging.WARNING, logger="vobject.vcard"):
        out = card.serialize()
    assert line in out
    assert "isn't a" in caplog.text
    assert _valid(card)


@pytest.mark.parametrize("line", ["BDAY;VALUE=text:circa 1800", "BDAY:19960415", "TZ:America/New_York", "GENDER:M"])
def test_4_0_matching_values_no_warning(line, caplog):
    with caplog.at_level(logging.WARNING, logger="vobject.vcard"):
        _read("FN:x", line).serialize()
    assert "isn't a" not in caplog.text


def test_4_0_value_set_from_code_as_str_no_warning(caplog):
    card = vobject.vCard("4.0")
    card.add("fn").value = "x"
    card.add("bday").value = "19960415"  # a str, not a DateAndOrTime
    with caplog.at_level(logging.WARNING, logger="vobject.vcard"):
        card.serialize()
    assert "isn't a" not in caplog.text
