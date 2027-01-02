"""The tables of value types in vobject.valuetypes agree with the RFCs in specs/."""

import pathlib
import re

import pytest

import vobject
from vobject import valuetypes
from vobject.icalendar import VCalendar2_0
from vobject.vcard import VCard2_1, VCard3_0, VCard4_0

SPECS = pathlib.Path(__file__).parent.parent / "specs"

# What a "Value type" description calls each type, longest first, so that
# "DATE-TIME" isn't taken for "DATE".
TYPE_NAMES = {
    "date-and-or-time": "date-and-or-time",
    "xml-reference": "xml-reference",
    "language-tag": "language-tag",
    "phone-number": "text",  # see VCARD_3_0
    "cal-address": "cal-address",
    "utc-offset": "utc-offset",
    "date-time": "date-time",
    "timestamp": "timestamp",
    "duration": "duration",
    "integer": "integer",
    "binary": "binary",
    "period": "period",
    "recur": "recur",
    "float": "float",
    "vcard value": "vcard",  # not "the vCard object"
    "text": "text",
    "date": "date",
    "uid": "uid",
    "uri": "uri",
}
TYPE_RE = re.compile(rf"(?<![\w-])({'|'.join(TYPE_NAMES)})(?![\w-])", re.IGNORECASE)


def _paragraphs(path):
    """path's text with page breaks removed, as a list of paragraphs."""
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r", "")
    text = re.sub(r"\n+[^\n]*\[Page \d+\]\n\f?\n*(?:RFC \d+[^\n]*\n+)?", "\n", text)
    return [" ".join(paragraph.split()) for paragraph in re.split(r"\n\s*\n", text)]


def _described(filename, heading, value):
    """{property name: the description of its value type} in an RFC."""
    path = SPECS / filename
    if not path.exists():
        pytest.skip("needs the specs directory")
    found, name = {}, None
    for paragraph in _paragraphs(path):
        if match := re.match(rf"{heading}:?\s*([A-Z][A-Z-]+)(?: |$)", paragraph):
            name = match.group(1)
        if name and (match := re.search(rf"{value}:\s*(.*)", paragraph)):
            found.setdefault(name, match.group(1))
            name = None
    return found


def _typesIn(description):
    """The value types a description names, in order, so the default is first."""
    types = (TYPE_NAMES[match.lower()] for match in TYPE_RE.findall(description))
    return tuple(dict.fromkeys(types))


# Properties whose description doesn't simply name their types in order.
SPECIAL = {
    "GEO": {"geo", "float", "uri"},  # "two float values", and a URI in 4.0
    "GENDER": {"gender", "text"},
    "CLIENTPIDMAP": {"clientpidmap"},
}


@pytest.mark.parametrize(
    "filename,heading,value,table,count",
    [
        ("rfc2426-vcard-3.0.txt", "Type name", "Type value", valuetypes.VCARD_3_0, 25),
        ("rfc6350-vcard-4.0.txt", r"6\.\d+\.\d+\.", "Value type", valuetypes.VCARD_4_0, 30),
        ("rfc6474-vcard-place-of-birth-death.txt", "Property name", "Value type", valuetypes.VCARD_4_0, 3),
        ("rfc6715-vcard-oma-cab.txt", "Property name", "Value type", valuetypes.VCARD_4_0, 4),
        ("rfc8605-vcard-format-extensions.txt", "Property name", "Value type", valuetypes.VCARD_4_0, 1),
        ("rfc9554-vcard-jscontact-ext.txt", "Property name", "Value type", valuetypes.VCARD_4_0, 5),
        ("rfc5545-icalendar-2.0-bis.txt", "Property Name", "Value Type", valuetypes.ICALENDAR, 45),
        ("rfc7953-availability.txt", "Property Name", "Value Type", valuetypes.ICALENDAR, 1),
        ("rfc7986-new-ical-props.txt", "Property Name", "Value Type", valuetypes.ICALENDAR, 6),
        ("rfc9074-valarm-ext.txt", "Property Name", "Value Type", valuetypes.ICALENDAR, 2),
        ("rfc9253-ical-relationships.txt", "Property name", "Value [Tt]ype", valuetypes.ICALENDAR, 4),
    ],
)
def test_tables_match_the_rfcs(filename, heading, value, table, count):
    """Every property an RFC defines is listed, with the types it allows and its default."""
    described = _described(filename, heading, value)
    for name in ("BEGIN", "END"):
        described.pop(name, None)
    assert len(described) >= count, sorted(described)
    wrong = {}
    for name, description in described.items():
        listed = table.get(name)
        if name in SPECIAL:
            if not listed or not set(listed) <= SPECIAL[name]:
                wrong[name] = (listed, description)
        elif name == "RELATED-TO":  # RFC 9253 adds types to RFC 5545's, and lists them in another order
            if listed[0] != "text" or not set(_typesIn(description)) <= set(listed):
                wrong[name] = (listed, description)
        elif listed != _typesIn(description):
            wrong[name] = (listed, description)
    assert not wrong


@pytest.mark.parametrize("behavior", [VCard2_1, VCard3_0, VCard4_0, VCalendar2_0])
def test_lookup(behavior):
    """A property's types are found by name in any case; an unknown one is text, and can be any type."""
    line = vobject.base.ContentLine("url", [], "")
    assert behavior.allowedValueTypes(line) == ("uri",)
    assert behavior.defaultValueType(line) == "uri"
    line = vobject.base.ContentLine("X-FOO", [], "")
    assert behavior.allowedValueTypes(line) is None
    assert behavior.defaultValueType(line) == "text"


def test_versions_differ():
    """The same property can have other types in another version."""
    photo = vobject.base.ContentLine("PHOTO", [], "")
    assert VCard2_1.allowedValueTypes(photo) == ("binary", "uri", "content-id")
    assert VCard3_0.allowedValueTypes(photo) == ("binary", "uri")
    assert VCard4_0.allowedValueTypes(photo) == ("uri",)


@pytest.mark.parametrize("table", ["VCARD_2_1", "VCARD_3_0", "VCARD_4_0", "ICALENDAR"])
def test_tables_are_well_formed(table):
    """Names are upper case and types lower case, as the lookups need, and no type is repeated."""
    for name, types in getattr(valuetypes, table).items():
        assert name == name.upper()
        assert types and isinstance(types, tuple)
        assert all(kind == kind.lower() for kind in types)
        assert len(set(types)) == len(types)


def test_concept_is_a_uri():
    """RFC 9253's CONCEPT was taken for text, which put backslashes in the URI."""
    calendar = vobject.iCalendar()
    concept = calendar.add("vevent").add("concept")
    concept.value = "https://example.com/event-types/arts,music"
    assert concept.serialize() == "CONCEPT:https://example.com/event-types/arts,music\r\n"
