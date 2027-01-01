"""
vCard 4.0 sample cards, read, validated and written back.

FULL, GROUP, LOCATION, MULTILANG, ORG and SIMPLE come from #124 (written
largely from RFC 6350's examples), with FN's LANGUAGE=jp corrected to ja;
RFC_EXAMPLE is RFC 6350 section 8's card, and ETESYNC the EteSync card
from #29.
"""

import datetime
import logging

import pytest

import vobject
from vobject.values import DateAndOrTime, Gender, Geo, LanguageTag, Timestamp, Uri, UtcOffset
from vobject.vcard import Address, Name, VCard4_0

# RFC 6350 section 8.
RFC_EXAMPLE = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nFN:Simon Perreault\r\nN:Perreault;Simon;;;ing. jr,M.Sc.\r\n"
    "BDAY:--0203\r\nANNIVERSARY:20090808T1430-0500\r\nGENDER:M\r\nLANG;PREF=1:fr\r\nLANG;PREF=2:en\r\n"
    "ORG;TYPE=work:Viagenie\r\nADR;TYPE=work:;Suite D2-630;2875 Laurier;\r\n Quebec;QC;G1V 2M2;Canada\r\n"
    'TEL;VALUE=uri;TYPE="work,voice";PREF=1:tel:+1-418-656-9254;ext=102\r\n'
    'TEL;VALUE=uri;TYPE="work,cell,voice,video,text":tel:+1-418-262-6501\r\n'
    "EMAIL;TYPE=work:simon.perreault@viagenie.ca\r\nGEO;TYPE=work:geo:46.772673,-71.282945\r\n"
    "KEY;TYPE=work;VALUE=uri:\r\n http://www.viagenie.ca/simon.perreault/simon.asc\r\nTZ:-0500\r\n"
    "URL;TYPE=home:http://nomis80.org\r\nEND:VCARD\r\n"
)

# The EteSync card from #29.
ETESYNC = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nPRODID:-//EteSync//com.etesync.syncadapter/2.4.0 ez-vcard/0.11.2\r\n"
    "UID:15176461-89f8-4158-ac27-73865b3ba979\r\nFN:Test Testy\r\nN:Testy;Test;;;\r\n"
    "TEL;TYPE=cell:07123 123123\r\nTEL;TYPE=home:07333 333336\r\nNOTE:This is the notes field\r\n"
    "REV:20240429T002524Z\r\nEND:VCARD\r\n"
)


# From #124.
FULL = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nKIND:individual\r\nFN:Dr. John Q. Public\\, III\r\n"
    "FN;LANGUAGE=ja:John Q. Public\r\nN:Public;John;Quinlan;Dr.;III\r\nNICKNAME:Johnny,JQP\r\n"
    "PHOTO:http://www.example.com/pub/photos/jqpublic.gif\r\nBDAY:19850415\r\n"
    "ANNIVERSARY:20100612\r\nGENDER:M\r\n"
    "ADR;TYPE=work:;;123 Main Street;Any Town;CA;91921-1234;U.S.A.\r\n"
    "ADR;TYPE=home;PREF=1:;;456 Oak Lane;Somewhere;NY;10001;U.S.A.\r\n"
    "TEL;VALUE=uri;TYPE=voice;PREF=1:tel:+1-555-555-5555\r\n"
    "TEL;VALUE=uri;TYPE=cell:tel:+1-555-123-4567\r\nEMAIL;TYPE=work:john.public@example.com\r\n"
    "EMAIL;TYPE=home;PREF=1:johnny@personal.example.org\r\n"
    "IMPP;PREF=1:xmpp:john@jabber.example.com\r\nIMPP:sip:john@voip.example.com\r\n"
    "LANG;PREF=1:en\r\nLANG;PREF=2:fr\r\nTZ:America/New_York\r\nGEO:geo:37.386013,-122.082932\r\n"
    "TITLE:CEO\r\nROLE:Executive\r\nLOGO:http://www.example.com/pub/logos/company.png\r\n"
    "ORG:Example Corp.;North Division;Marketing\r\n"
    "RELATED;TYPE=spouse:urn:uuid:b8767877-b4a1-4c70-9acc-505d3819e519\r\n"
    "CATEGORIES:BUSINESS,NETWORKING\r\nNOTE:This is a note about John.\\nHe likes vCards.\r\n"
    "REV:20231215T120000Z\r\nSOUND:http://www.example.com/pub/sounds/jqpublic.ogg\r\n"
    "UID:urn:uuid:f81d4fae-7dec-11d0-a765-00a0c91e6bf6\r\nURL:http://www.example.com/~jqpublic\r\n"
    "KEY:http://www.example.com/keys/jqpublic.pgp\r\nFBURL:http://www.example.com/busy/jqpublic\r\n"
    "CALADRURI:mailto:jqpublic@example.com\r\nCALURI:http://cal.example.com/jqpublic\r\n"
    "END:VCARD\r\n"
)

GROUP = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nKIND:group\r\nFN:The Doe Family\r\n"
    "UID:urn:uuid:group-doe-family\r\nMEMBER:urn:uuid:f81d4fae-7dec-11d0-a765-00a0c91e6bf6\r\n"
    "MEMBER:urn:uuid:b8767877-b4a1-4c70-9acc-505d3819e519\r\nMEMBER:mailto:kid@example.com\r\n"
    "END:VCARD\r\n"
)

LOCATION = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nKIND:location\r\nFN:Empire State Building\r\n"
    "ADR:;;350 Fifth Avenue;New York;NY;10118;U.S.A.\r\nGEO:geo:40.748817,-73.985428\r\n"
    "TEL;VALUE=uri:tel:+1-212-736-3100\r\nURL:http://www.esbnyc.com\r\nEND:VCARD\r\n"
)

MULTILANG = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nFN;ALTID=1;LANGUAGE=en:Yamada Taro\r\n"
    "FN;ALTID=1;LANGUAGE=ja:山田太郎\r\nN;ALTID=1;LANGUAGE=en:Yamada;Taro;;;\r\n"
    'N;ALTID=1;LANGUAGE=ja;SORT-AS="yamada,taro":山田;太郎;;;\r\n'
    "UID:urn:uuid:multilang-vcard-example\r\nEND:VCARD\r\n"
)

ORG = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nKIND:org\r\nFN:ABC Marketing\r\n"
    "ORG:ABC\\, Inc.;North American Division;Marketing\r\nTEL;VALUE=uri:tel:+1-555-000-0000\r\n"
    "EMAIL:marketing@abc.example.com\r\nADR:;;456 Corporate Way;Business City;NY;10001;U.S.A.\r\n"
    "URL:http://www.abc.example.com/marketing\r\nEND:VCARD\r\n"
)

SIMPLE = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nFN:John Doe\r\nN:Doe;John;;;\r\n"
    "UID:urn:uuid:f81d4fae-7dec-11d0-a765-00a0c91e6bf6\r\nEND:VCARD\r\n"
)

SAMPLES = {
    "full": FULL,
    "group": GROUP,
    "location": LOCATION,
    "multilang": MULTILANG,
    "org": ORG,
    "simple": SIMPLE,
    "rfc": RFC_EXAMPLE,
    "etesync": ETESYNC,
}

ALL = pytest.mark.parametrize("name", sorted(SAMPLES))


def _lines(text):
    """
    The content lines of text, unfolded, as (name, sorted parameters,
    value): property and parameter order and parameter quoting don't
    count (4.0 list parameters are written bare: TYPE="work,voice" ->
    TYPE=work,voice).
    """
    out = set()
    for line in text.replace("\r\n ", "").split("\r\n"):
        if line:
            header, _, value = line.partition(":")
            name, *params = header.split(";")
            out.add((name, tuple(sorted(p.replace('"', "") for p in params)), value))
    return out


@ALL
def test_round_trip(name):
    """Every line comes back, and nothing is added."""
    text = SAMPLES[name]
    assert _lines(vobject.readOne(text).serialize()) == _lines(text)


@ALL
def test_lf_line_endings(name):
    """The same card with LF line endings (as #124's files were) reads the same."""
    text = SAMPLES[name]
    lf = vobject.readOne(text.replace("\r\n", "\n"))
    assert _lines(lf.serialize()) == _lines(text)


@ALL
def test_valid_without_warnings(name, caplog):
    with caplog.at_level(logging.WARNING, logger="vobject"):
        card = vobject.readOne(SAMPLES[name], validate=True)
        card.serialize()
    assert card.behavior is VCard4_0
    assert not caplog.records


@ALL
def test_folded_within_75_octets(name):
    card = vobject.readOne(SAMPLES[name])
    for data in (card.serialize_to_bytes(), card.serialize().encode("utf-8")):
        assert all(len(line) <= 75 for line in data.split(b"\r\n"))
        assert _lines(data.decode("utf-8")) == _lines(SAMPLES[name])


def _expected_class(line):
    """The class each sample property's value should have."""
    name = line.name.upper()
    uris = "PHOTO LOGO SOUND URL KEY UID RELATED MEMBER IMPP FBURL CALADRURI CALURI SOURCE".split()
    if name in uris or (name == "TEL" and line.params.get("VALUE") == ["uri"]):
        return Uri
    if name == "TZ":
        return UtcOffset if line.value[:1] in "+-" else str
    return {
        "N": Name,
        "ADR": Address,
        "BDAY": DateAndOrTime,
        "ANNIVERSARY": DateAndOrTime,
        "REV": Timestamp,
        "GENDER": Gender,
        "GEO": Geo,
        "LANG": LanguageTag,
        "ORG": list,
        "CATEGORIES": list,
        "NICKNAME": list,
    }.get(name, str)


@ALL
def test_value_classes(name):
    card = vobject.readOne(SAMPLES[name])
    found = {(line.name, type(line.value).__name__, _expected_class(line).__name__) for line in card.lines()}
    assert {(prop, got) for prop, got, expected in found if got != expected} == set()


# ------------------------------------------------------- card by card


def test_full():
    card = vobject.readOne(FULL)
    assert card.nickname.value == ["Johnny", "JQP"]
    assert card.note.value == "This is a note about John.\nHe likes vCards."
    assert [fn.value for fn in card.contents["fn"]] == ["Dr. John Q. Public, III", "John Q. Public"]
    assert card.contents["fn"][1].params["LANGUAGE"] == ["ja"]
    assert card.bday.value.to_python() == datetime.date(1985, 4, 15)
    assert card.rev.value.to_python() == datetime.datetime(2023, 12, 15, 12, tzinfo=datetime.timezone.utc)
    assert (card.geo.value.latitude, card.geo.value.longitude) == (37.386013, -122.082932)
    assert [(lang.value, lang.params["PREF"]) for lang in card.contents["lang"]] == [("en", ["1"]), ("fr", ["2"])]
    assert card.org.value == ["Example Corp.", "North Division", "Marketing"]
    assert card.categories.value == ["BUSINESS", "NETWORKING"]
    assert card.gender.value.sex == "M"
    assert card.n.value == Name(family="Public", given="John", additional="Quinlan", prefix="Dr.", suffix="III")


def test_group():
    card = vobject.readOne(GROUP)
    assert card.kind.value == "group"
    assert [member.value for member in card.contents["member"]] == [
        "urn:uuid:f81d4fae-7dec-11d0-a765-00a0c91e6bf6",
        "urn:uuid:b8767877-b4a1-4c70-9acc-505d3819e519",
        "mailto:kid@example.com",
    ]
    without_kind = vobject.readOne(GROUP.replace("KIND:group\r\n", ""))
    with pytest.raises(vobject.base.ValidationError, match="MEMBER is only allowed"):
        without_kind.serialize()


def test_location():
    card = vobject.readOne(LOCATION)
    assert card.kind.value == "location"
    assert (card.geo.value.latitude, card.geo.value.longitude) == (40.748817, -73.985428)
    assert card.adr.value.street == "350 Fifth Avenue"


def test_multilang():
    """FN and N each have English and Japanese alternatives sharing ALTID=1: one property each."""
    card = vobject.readOne(MULTILANG, validate=True)
    assert [fn.value for fn in card.contents["fn"]] == ["Yamada Taro", "山田太郎"]
    assert [n.value.family for n in card.contents["n"]] == ["Yamada", "山田"]
    assert card.contents["n"][1].params["SORT-AS"] == ["yamada", "taro"]
    assert "N;ALTID=1;LANGUAGE=ja;SORT-AS=yamada,taro:山田;太郎;;;" in card.serialize()
    two_ns = MULTILANG.replace("N;ALTID=1;LANGUAGE=ja", "N;ALTID=2;LANGUAGE=ja")
    with pytest.raises(vobject.base.ValidationError, match="more than 1 N"):
        vobject.readOne(two_ns).serialize()


def test_org():
    card = vobject.readOne(ORG)
    assert card.kind.value == "org"
    assert card.org.value == ["ABC, Inc.", "North American Division", "Marketing"]
    assert "ORG:ABC\\, Inc.;North American Division;Marketing" in card.serialize()


def test_simple():
    card = vobject.readOne(SIMPLE)
    assert card.n.value == Name(family="Doe", given="John")
    assert card.uid.value == "urn:uuid:f81d4fae-7dec-11d0-a765-00a0c91e6bf6"


def test_rfc_example():
    card = vobject.readOne(RFC_EXAMPLE)
    assert card.bday.value.month == 2 and card.bday.value.year is None
    assert card.tz.value.offset == datetime.timedelta(hours=-5)
    assert card.contents["tel"][0].params["TYPE"] == ["work", "voice"]
    assert card.adr.value.extended == "Suite D2-630"
    assert card.key.value == "http://www.viagenie.ca/simon.perreault/simon.asc"


def test_etesync():
    card = vobject.readOne(ETESYNC)
    assert card.prodid.value.startswith("-//EteSync//")
    assert [tel.value for tel in card.contents["tel"]] == ["07123 123123", "07333 333336"]
