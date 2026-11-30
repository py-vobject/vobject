"""Definitions and behavior for vCard 3.0"""

import logging

from . import behavior, encodings
from .base import Component, ContentLine, ValidateError, backslashEscape, basestring, registerBehavior, str_
from .icalendar import stringToTextValues

logger = logging.getLogger(__name__)

# ------------------------ vCard structs ---------------------------------------


class Name:
    def __init__(self, family="", given="", additional="", prefix="", suffix=""):
        """
        Each name attribute can be a string or a list of strings.
        """
        self.family = family
        self.given = given
        self.additional = additional
        self.prefix = prefix
        self.suffix = suffix

    @staticmethod
    def toString(val):
        """
        Turn a string or array value into a string.
        """
        if type(val) in (list, tuple):
            return " ".join(val)
        return val

    def __str__(self):
        eng_order = ("prefix", "given", "additional", "family", "suffix")
        out = " ".join(self.toString(getattr(self, val)) for val in eng_order)
        return str_(out)

    def __repr__(self):
        return f"<Name: {self}>"

    def __eq__(self, other):
        try:
            return (
                self.family == other.family
                and self.given == other.given
                and self.additional == other.additional
                and self.prefix == other.prefix
                and self.suffix == other.suffix
            )
        except AttributeError:
            return False


class Address:
    def __init__(self, street="", city="", region="", code="", country="", box="", extended=""):
        """
        Each name attribute can be a string or a list of strings.
        """
        self.box = box
        self.extended = extended
        self.street = street
        self.city = city
        self.region = region
        self.code = code
        self.country = country

    @staticmethod
    def toString(val, join_char="\n"):
        """
        Turn a string or array value into a string.
        """
        if type(val) in (list, tuple):
            return join_char.join(val)
        return val

    lines = ("box", "extended", "street")
    one_line = ("city", "region", "code")

    def __str__(self):
        lines = "\n".join(self.toString(getattr(self, val)) for val in self.lines if getattr(self, val))
        one_line = tuple(self.toString(getattr(self, val), " ") for val in self.one_line)
        lines += f"\n{one_line[0]}, {one_line[1]} {one_line[2]}"
        if self.country:
            lines += "\n" + self.toString(self.country)
        return lines

    def __repr__(self):
        return "<Address: {self}>"

    def __eq__(self, other):
        try:
            return (
                self.box == other.box
                and self.extended == other.extended
                and self.street == other.street
                and self.city == other.city
                and self.region == other.region
                and self.code == other.code
                and self.country == other.country
            )
        except AttributeError:
            return False


# ------------------------ Registered Behavior subclasses ----------------------


class VCardTextBehavior(behavior.Behavior):
    """
    Provide backslash escape encoding/decoding for single valued properties.

    VCardTextBehavior also deals with base64 values (``ENCODING=b``, or
    2.1's ``ENCODING=BASE64``).  They decode to bytes, or to text when the
    property declares a CHARSET and isn't a binary property.
    Quoted-printable values have already been decoded when the card was
    read.
    """

    allowGroup = True
    base64string = "B"
    isBinary = False

    @classmethod
    def decode(cls, line):
        """
        Decode line.value: base64-decode it, or remove backslash escaping.

        Any base64 spelling is accepted, including Apple Address Book's bare
        BASE64 parameter in 3.0 cards.  The parameter is left as it was
        written; serialize() writes the version's own spelling.
        """
        if line.encoded:
            if encodings.transferEncoding(line) == encodings.BASE64:
                line.value = encodings.decodeTransfer(line.value, encodings.BASE64)
                charset = getattr(line, "charset_param", None)
                if charset and not cls.isBinary:
                    try:
                        line.value = line.value.decode(charset)
                    except (LookupError, UnicodeDecodeError) as ex:
                        logger.warning("Keeping %s as bytes: can't decode it as %s: %s", line.name, charset, ex)
            else:
                line.value = stringToTextValues(line.value, listSeparator=None)[0]
            line.encoded = False

    @classmethod
    def encode(cls, line):
        """
        Backslash escape line.value.
        """
        if not line.encoded:
            if encodings.transferEncoding(line) == encodings.BASE64:
                value = line.value
                if not isinstance(value, bytes):
                    value = value.encode(getattr(line, "charset_param", None) or "utf-8")
                line.value = encodings.encodeTransfer(value, encodings.BASE64)
            else:
                line.value = backslashEscape(line.value)
            line.encoded = True


class VCardBehavior(behavior.Behavior):
    allowGroup = True
    defaultBehavior = VCardTextBehavior


class VCard3_0(VCardBehavior):
    """
    vCard 3.0 behavior.
    """

    name = "VCARD"
    description = "vCard 3.0, defined in rfc2426"
    versionString = "3.0"
    isComponent = True
    sortFirst = ("version", "prodid", "uid")
    encodingRules = encodings.VCARD_3_0
    knownChildren = {
        "N": (0, 1, None),  # min, max, behaviorRegistry id
        "FN": (1, None, None),
        "VERSION": (1, 1, None),  # required, auto-generated
        "PRODID": (0, 1, None),
        "LABEL": (0, None, None),
        "UID": (0, None, None),
        "ADR": (0, None, None),
        "ORG": (0, None, None),
        "PHOTO": (0, None, None),
        "LOGO": (0, None, None),
        "SOUND": (0, None, None),
        "KEY": (0, None, None),
        "CATEGORIES": (0, None, None),
        "GEO": (0, None, None),
    }

    @classmethod
    def generateImplicitParameters(cls, obj):
        """
        Create PRODID, VERSION, and VTIMEZONEs if needed.

        VTIMEZONEs will need to exist whenever TZID parameters exist or when
        datetimes with tzinfo exist.
        """
        if not hasattr(obj, "version"):
            obj.add(ContentLine("VERSION", [], cls.versionString))

    @classmethod
    def validate(cls, obj, raiseException=False, complainUnrecognized=False):
        """
        Also check each property's ENCODING against this version's rules.
        """
        if isinstance(obj, Component):
            for line in obj.lines():
                for _code, message, _fixable in cls.encodingRules.problems(line):
                    if raiseException:
                        raise ValidateError(message, line.lineNumber)
                    return False
        return super().validate(obj, raiseException, complainUnrecognized)

    @classmethod
    def conform(cls, obj):
        """
        Respell each property's ENCODING the way this version writes it.
        """
        saved = []
        for line in obj.lines():
            conformed = cls.encodingRules.conformed(line)
            if conformed is None:
                continue
            values, singles = conformed
            saved.append((line, line.params.get("ENCODING"), line.singletonparams))
            if values is None:
                line.params.pop("ENCODING", None)
            else:
                line.params["ENCODING"] = values
            line.singletonparams = singles

        def undo():
            for line, values, singles in saved:
                if values is None:
                    line.params.pop("ENCODING", None)
                else:
                    line.params["ENCODING"] = values
                line.singletonparams = singles

        return undo


registerBehavior(VCard3_0, default=True)


class VCard2_1(VCard3_0):
    """
    vCard 2.1 behavior.

    For now, this behaves exactly like vCard 3.0, so 2.1 cards are parsed
    and serialized as they were before it existed.  Having a separate
    behavior lets 2.1-specific handling (e.g. CHARSET and ENCODING
    parameters) be added without affecting 3.0.
    """

    description = "vCard 2.1, defined in the versit Consortium specification"
    versionString = "2.1"
    encodingRules = encodings.VCARD_2_1


registerBehavior(VCard2_1)


class FN(VCardTextBehavior):
    name = "FN"
    description = "Formatted name"


registerBehavior(FN)


class Label(VCardTextBehavior):
    name = "Label"
    description = "Formatted address"


registerBehavior(Label)


class GEO(VCardBehavior):
    name = "GEO"
    description = "Geographical location"


registerBehavior(GEO)


wacky_apple_photo_serialize = True
REALLY_LARGE = 1e50


class VCardBinaryBehavior(VCardTextBehavior):
    """
    A property whose base64 value is binary data, so it stays bytes even
    if the property has a CHARSET parameter.
    """

    isBinary = True


class Logo(VCardBinaryBehavior):
    name = "LOGO"
    description = "Logo"


class Sound(VCardBinaryBehavior):
    name = "SOUND"
    description = "Sound"


class Key(VCardBinaryBehavior):
    name = "KEY"
    description = "Public key or certificate"


registerBehavior(Logo)
registerBehavior(Sound)
registerBehavior(Key)


class Photo(VCardBinaryBehavior):
    name = "Photo"
    description = "Photograph"

    @classmethod
    def valueRepr(cls, line):
        return f" (BINARY PHOTO DATA at 0x{id(line.value)}) "

    @classmethod
    def serialize(cls, obj, buf, lineLength, validate, *args, **kwargs):
        """
        Apple's Address Book is *really* weird with images, it expects
        base64 data to have very specific whitespace.  It seems Address Book
        can handle PHOTO if it's not wrapped, so don't wrap it.
        """
        if wacky_apple_photo_serialize:
            lineLength = REALLY_LARGE
        VCardTextBehavior.serialize(obj, buf, lineLength, validate, *args, **kwargs)


registerBehavior(Photo)


def toListOrString(string):
    stringList = stringToTextValues(string)
    if len(stringList) == 1:
        return stringList[0]
    else:
        return stringList


def splitFields(string):
    """
    Return a list of strings or lists from a Name or Address.
    """
    return [toListOrString(i) for i in stringToTextValues(string, listSeparator=";", charList=";")]


def toList(stringOrList):
    if isinstance(stringOrList, basestring):
        return [stringOrList]
    return stringOrList


def serializeFields(obj, order=None):
    """
    Turn an object's fields into a ';' and ',' seperated string.

    If order is None, obj should be a list, backslash escape each field and
    return a ';' separated string.
    """
    fields = []
    if order is None:
        fields = [backslashEscape(val) for val in obj]
    else:
        for field in order:
            escapedValueList = [backslashEscape(val) for val in toList(getattr(obj, field))]
            fields.append(",".join(escapedValueList))
    return ";".join(fields)


NAME_ORDER = ("family", "given", "additional", "prefix", "suffix")
ADDRESS_ORDER = ("box", "extended", "street", "city", "region", "code", "country")


class NameBehavior(VCardBehavior):
    """
    A structured name.
    """

    hasNative = True

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a Name.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        obj.value = Name(**dict(zip(NAME_ORDER, splitFields(obj.value))))
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the Name in obj.value with a string.
        """
        obj.isNative = False
        obj.value = serializeFields(obj.value, NAME_ORDER)
        return obj


registerBehavior(NameBehavior, "N")


class AddressBehavior(VCardBehavior):
    """
    A structured address.
    """

    hasNative = True

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into an Address.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        obj.value = Address(**dict(zip(ADDRESS_ORDER, splitFields(obj.value))))
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the Address in obj.value with a string.
        """
        obj.isNative = False
        obj.value = serializeFields(obj.value, ADDRESS_ORDER)
        return obj


registerBehavior(AddressBehavior, "ADR")


class OrgBehavior(VCardBehavior):
    """
    A list of organization values and sub-organization values.
    """

    hasNative = True

    @staticmethod
    def transformToNative(obj):
        """
        Turn obj.value into a list.
        """
        if obj.isNative:
            return obj
        obj.isNative = True
        obj.value = splitFields(obj.value)
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the list in obj.value with a string.
        """
        if not obj.isNative:
            return obj
        obj.isNative = False
        obj.value = serializeFields(obj.value)
        return obj


registerBehavior(OrgBehavior, "ORG")
