"""Definitions and behavior for vCard 3.0"""

# pylint: disable=too-many-lines

import codecs
import datetime
import logging
import re
import zoneinfo

from . import behavior, encodings, valuetypes
from .base import (
    ByteSink,
    Component,
    ContentLine,
    backslashEscape,
    basestring,
    isTextValue,
    registerBehavior,
    str_,
    strictReading,
    unwritableValue,
)
from .errors import NativeValueError, SerializationError, ValidationError
from .icalendar import MultiTextBehavior, stringToTextValues
from .values import ClientPidMap, DateAndOrTime, Gender, Geo, LanguageTag, Timestamp, Uri, UtcOffset

logger = logging.getLogger(__name__)

# ------------------------ vCard structs ---------------------------------------


class _Structured:
    """
    Shared by Name and Address: components in ``_order`` (RFC 6350, then
    RFC 9554's additions), plus ``extra`` for any components beyond those,
    so a value is written back as it was read.
    """

    _order = ()
    _base_length = 0  # components written when the RFC 9554 ones are empty
    extra = ()  # set per instance
    # How many components extra follows: len(_order), or _base_length for a
    # value read from vCard 2.1 or 3.0, which don't have RFC 9554's.
    _extra_after = None

    def components(self):
        """The names of the components to write: the original ones, or all."""
        if any(getattr(self, name) for name in self._order[self._base_length :]):
            return self._order
        if self.extra and (self._extra_after or len(self._order)) > self._base_length:
            return self._order
        return self._order[: self._base_length]

    def componentCount(self):
        """How many components this value is written with."""
        return len(self.components()) + len(self.extra)

    def __eq__(self, other):
        try:
            return all(getattr(self, name) == getattr(other, name) for name in self._order) and list(
                self.extra
            ) == list(other.extra)
        except AttributeError:
            return False


class Name(_Structured):
    """
    A structured name (N): family, given and additional names, honorific
    prefixes and suffixes (RFC 6350), plus RFC 9554's secondary surname and
    generation.  ``extra`` holds any components beyond those.

    Values are stored as given: RFC 9554 suggests writers also put the
    secondary surname in ``family`` and the generation in ``suffix`` for
    older readers, which is up to the caller.
    """

    _order = ("family", "given", "additional", "prefix", "suffix", "secondary_surname", "generation")
    _base_length = 5

    def __init__(
        self,
        family="",
        given="",
        additional="",
        prefix="",
        suffix="",
        *,
        secondary_surname="",
        generation="",
        extra=None,
    ):  # pylint: disable=too-many-arguments
        """
        Each name attribute can be a string or a list of strings.
        """
        self.family = family
        self.given = given
        self.additional = additional
        self.prefix = prefix
        self.suffix = suffix
        self.secondary_surname = secondary_surname
        self.generation = generation
        self.extra = list(extra or [])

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


class Address(_Structured):  # pylint: disable=too-many-instance-attributes
    """
    A structured address (ADR): post office box, extended address, street,
    locality, region, postal code and country (RFC 6350), plus RFC 9554's
    room, apartment, floor, street number, street name, building, block,
    subdistrict, district, landmark and direction.  ``extra`` holds any
    components beyond those.

    Values are stored as given: RFC 9554 suggests writers also put the
    combined street address in ``street`` for older readers, which is up
    to the caller.
    """

    _order = (
        "box",
        "extended",
        "street",
        "city",
        "region",
        "code",
        "country",
        "room",
        "apartment",
        "floor",
        "street_number",
        "street_name",
        "building",
        "block",
        "subdistrict",
        "district",
        "landmark",
        "direction",
    )
    _base_length = 7

    def __init__(
        self,
        street="",
        city="",
        region="",
        code="",
        country="",
        box="",
        extended="",
        *,
        room="",
        apartment="",
        floor="",
        street_number="",
        street_name="",
        building="",
        block="",
        subdistrict="",
        district="",
        landmark="",
        direction="",
        extra=None,
    ):  # pylint: disable=too-many-arguments,too-many-locals
        """
        Each address attribute can be a string or a list of strings.
        """
        self.box = box
        self.extended = extended
        self.street = street
        self.city = city
        self.region = region
        self.code = code
        self.country = country
        self.room = room
        self.apartment = apartment
        self.floor = floor
        self.street_number = street_number
        self.street_name = street_name
        self.building = building
        self.block = block
        self.subdistrict = subdistrict
        self.district = district
        self.landmark = landmark
        self.direction = direction
        self.extra = list(extra or [])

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
        return f"<Address: {self}>"


# ------------------------ Registered Behavior subclasses ----------------------


def isVCard21(line):
    """Return True if line belongs to a vCard 2.1 card."""
    return getattr(getattr(line, "parentBehavior", None), "versionString", None) == "2.1"


def escapeText(line, text, compound=False):
    """
    Escape text for writing in line, the way its card's version does it.

    vCard 3.0 escapes backslash, comma, semicolon and line breaks.  vCard
    2.1 has no comma or line-break escapes (a line break needs
    QUOTED-PRINTABLE), so it only escapes a backslash, and a semicolon
    inside a compound value such as N or ADR.
    """
    if isVCard21(line):
        text = text.replace("\\", "\\\\")
        return text.replace(";", "\\;") if compound else text
    return backslashEscape(text)


def textOf(line):
    """
    Return the text of line's value, for checking which characters it has,
    or None if it's binary (base64, or bytes).
    """
    if encodings.transferEncoding(line) == encodings.BASE64 or isinstance(line.value, bytes):
        return None
    parts = []

    def walk(value):
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
        elif hasattr(value, "__dict__"):
            for item in vars(value).values():
                walk(item)

    walk(line.value)
    return "".join(parts)


def isUtf8OrAscii(charset):
    """Return True if charset names UTF-8 or ASCII (any spelling)."""
    try:
        return codecs.lookup(charset).name in ("utf-8", "ascii")
    except (LookupError, ValueError):
        return False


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
                try:
                    line.value = encodings.decodeTransfer(line.value, encodings.BASE64, strict=strictReading.get())
                except ValueError as exc:  # binascii.Error
                    if strictReading.get():
                        raise ValidationError(
                            f"{line.name}: invalid base64",
                            line.lineNumber,
                            code="invalid-encoding",
                            property_name=line.name,
                        ) from exc
                    # Keep it encoded, so it's written back as it was read.
                    logger.warning("%s at line %s: invalid base64, kept as read", line.name, line.lineNumber)
                    return
                charset = getattr(line, "charset_param", None)
                if charset and not cls.isBinary:
                    try:
                        line.value = line.value.decode(charset)
                    except (LookupError, ValueError) as ex:
                        logger.warning("Keeping %s as bytes: can't decode it as %s: %s", line.name, charset, ex)
            elif isTextValue(line):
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
                    charset = getattr(line, "charset_param", None) or "utf-8"
                    try:
                        value = value.encode(charset)
                    except (LookupError, ValueError) as ex:
                        raise SerializationError(
                            f"Can't encode {line.name} as {charset}: {ex}",
                            line.lineNumber,
                            code="invalid-charset",
                            property_name=line.name,
                        ) from ex
                line.value = encodings.encodeTransfer(value, encodings.BASE64)
            elif isinstance(line.value, bytes) and encodings.transferEncoding(line) is None:
                raise NativeValueError(
                    f"{line.name} value is bytes: set ENCODING=b, or give a string",
                    line.lineNumber,
                    code="invalid-value",
                    property_name=line.name,
                )
            elif isTextValue(line):
                line.value = escapeText(line, line.value)
            elif not isinstance(line.value, (str, bytes)):
                raise unwritableValue(line)
            line.encoded = True


class VCardBehavior(behavior.Behavior):
    allowGroup = True
    defaultBehavior = VCardTextBehavior


# Value types whose values are checked against their type (4.0 warnings).
_TYPED_VALUE_TYPES = (
    "date-and-or-time",
    "date",
    "time",
    "date-time",
    "timestamp",
    "language-tag",
    "utc-offset",
    "gender",
    "clientpidmap",
)

# Value types read as DateAndOrTime: in 3.0, BDAY and REV may be either a
# date or a date-time whatever the VALUE says.
_DATE_TIME_TYPES = ("date-and-or-time", "date", "time", "date-time")

# A date, or a date-time (with group 1), in ISO 8601's basic or extended form
_ISO_DATE_RE = re.compile(r"\d{4}-?\d\d-?\d\d(T\d\d:?\d\d(?::?\d\d)?\S*)?")

_URI_ESCAPE_RE = re.compile(r"\\([,;:\\])")


def unescapeUri(value):
    r"""
    Remove text escapes from a URI written as if it were text, such as
    ``http\://x/a\,b``: a backslash can't appear in a URI (RFC 3986), so
    ``\,``, ``\;``, ``\:`` and ``\\`` can only be over-escaping.
    """
    if "\\" not in value:
        return value
    return _URI_ESCAPE_RE.sub(r"\1", value)


class VCard3_0(valuetypes.PropertyValueTypes, VCardBehavior):
    """
    vCard 3.0 behavior.
    """

    name = "VCARD"
    description = "vCard 3.0, defined in rfc2426"
    versionString = "3.0"
    isComponent = True
    sortFirst = ("version", "prodid", "uid")
    encodingRules = encodings.VCARD_3_0
    # RFC 2426 eliminated vCard 2.1's per-property CHARSET: a 3.0 object
    # has one charset, set outside it (the MIME Content-Type).
    charsetParameterAllowed = False
    knownChildren = {
        "N": (1, 1, None),  # min, max, behaviorRegistry id; RFC 2426 requires N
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
        "NICKNAME": (0, None, None),  # a list, like CATEGORIES (RFC 2426, RFC 6350)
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
        if cls.implicitName and not hasattr(obj, "n"):
            obj.add("n").value = Name()

    # Add an empty N if there isn't one: vCard 3.0 requires N (RFC 2426
    # sec. 5) and an empty one guesses nothing.
    implicitName = True

    # The most components N and ADR may have (RFC 2426; RFC 9554 for 4.0).
    structuredComponents = {"N": 5, "ADR": 7}
    # 4.0: as read, N and ADR have either RFC 6350's components or RFC 9554's.
    structuredBaseComponents = {}

    # Properties whose default value type isn't text.
    valueTypes = valuetypes.VCARD_3_0
    base64Encoding = "b"
    # ENCODING says it's binary
    valueNames = {name: name for name in ("uri", "text", "date", "time", "date-time", "boolean", "integer", "float")}

    @classmethod
    def valueType(cls, line):
        """line's value type: its VALUE parameter, else the default."""
        values = line.params.get("VALUE")
        if not values:
            return cls.defaultValueType(line)
        kind = str(values[0]).lower()
        return "uri" if kind == "url" else kind  # vCard 2.1 spells it URL

    @classmethod
    def typedValue(cls, line):
        """
        Return line's (decoded, str) value as its value type's class, or the
        value unchanged if it has no class here or doesn't parse.  A URI
        loses any text escapes (see unescapeUri()).
        """
        value = line.value
        if not isinstance(value, str) or type(value) is not str:  # pylint: disable=unidiomatic-typecheck
            return value
        kind = cls.valueType(line)
        if kind == "uri":
            value = unescapeUri(value)
        typed = cls._typedValue(line, kind, value)
        return value if typed is None else typed

    @staticmethod
    def _typedValue(line, kind, value):
        """value as kind's class, or None if it has none or doesn't parse."""
        name = line.name.upper()
        if name == "GEO" and kind in ("uri", "geo"):
            # A geo: URI (4.0) or lat;lon (3.0); otherwise a 4.0 GEO is a URI.
            classes = (Geo, Uri) if kind == "uri" else (Geo,)
        elif name == "TZ" and kind == "text" and "VALUE" not in line.params:
            # RFC 6350's default is text, but its own example writes TZ:-0500.
            classes = (UtcOffset,)
        else:
            classes = {
                **dict.fromkeys(_DATE_TIME_TYPES, (DateAndOrTime,)),
                "timestamp": (Timestamp,),
                "language-tag": (LanguageTag,),
                "utc-offset": (UtcOffset,),
                "uri": (Uri,),
                "gender": (Gender,),
                "clientpidmap": (ClientPidMap,),
            }.get(kind, ())
        for cls_ in classes:
            try:
                return cls_(value)
            except ValueError:
                pass
        return None

    # Dates and offsets set from code are written in ISO 8601's extended
    # form (1996-04-15, -05:00), as RFC 2426's examples and 3.0 clients do;
    # vCard 4.0 uses the basic form.
    extendedDateForm = True
    # The VALUE parameter TZ needs for a UTC offset (None: it's the default)
    # and for a time zone name (3.0's TZ defaults to utc-offset).
    tzOffsetValue = None
    tzNameValue = "text"

    @classmethod
    def nativeValueText(cls, line):
        """
        Return ``(text, value_type)`` to write for line's Python-native
        value, or None if it isn't one: a date, datetime or time for a date
        property; for TZ, a timedelta or fixed-offset datetime.timezone (a
        UTC offset) or a zoneinfo.ZoneInfo (its name, as RFC 6350 prefers).
        value_type is the VALUE parameter the line then needs, or None.
        Raises SerializationError for a value the property's type can't hold.
        """
        value = line.value
        kind = cls.valueType(line)
        is_tz = line.name.upper() == "TZ"
        if isinstance(value, zoneinfo.ZoneInfo) and is_tz:
            return cls._zoneNameText(line, value)
        if isinstance(value, (datetime.timedelta, datetime.timezone)):
            if kind == "utc-offset":
                return cls._offsetText(value), None
            if is_tz and "VALUE" not in line.params:
                return cls._offsetText(value), cls.tzOffsetValue
            return None
        if not isinstance(value, (datetime.date, datetime.time)) or kind not in (*_DATE_TIME_TYPES, "timestamp"):
            return None
        return cls._dateText(line, value, kind), None

    @classmethod
    def fittedDates(cls, line):
        """
        Replace a VALUE that contradicts a date set from code.  One that's
        missing isn't added: RFC 2426's own examples leave it out, as in
        BDAY:1953-10-15T23:10:00Z.
        """
        given, default = cls._givenType(line), cls.defaultValueType(line)
        value = line.value
        if given is None or not line.setInCode or default not in (*_DATE_TIME_TYPES, "timestamp"):
            return None
        if isinstance(value, datetime.datetime):
            kind = "date-time"
        elif isinstance(value, datetime.date):
            kind = "date"
        elif isinstance(value, str) and default in ("date", "date-time"):
            match = _ISO_DATE_RE.fullmatch(value)
            if match is None:
                return None
            kind = "date-time" if match.group(1) else "date"
        elif isinstance(value, datetime.time):
            kind = "time"
        else:
            return None
        if default not in ("date", "date-time"):
            kind = default  # vCard 4.0's types cover them all
        if given == kind:
            return None
        return {"params": cls._withValue(line, line.params, kind)}

    @classmethod
    def unknownPropertyText(cls, line):
        """Also dates and times."""
        value = line.value
        if not isinstance(value, (datetime.date, datetime.time)):
            return super().unknownPropertyText(line)
        if isinstance(value, datetime.time):
            if cls.extendedDateForm:
                return value.replace(microsecond=0).isoformat(), "time"
            text = str(DateAndOrTime.from_python(value))
            return text if cls._givenType(line) == "date-and-or-time" else text[1:], "time"
        kind = "date-time" if isinstance(value, datetime.datetime) else "date"
        return cls._dateText(line, value, kind), kind

    @classmethod
    def _dateText(cls, line, value, kind):
        is_datetime = isinstance(value, datetime.datetime)
        is_time = isinstance(value, datetime.time)
        if (kind == "timestamp" and not is_datetime) or (is_time and (cls.extendedDateForm or kind == "date")):
            raise SerializationError(
                f"{line.name} in vCard {cls.versionString} can't be a {type(value).__name__}: "
                f"its value type is {kind}",
                line.lineNumber,
                code="invalid-date",
                property_name=line.name,
            )
        if not cls.extendedDateForm:
            return str(DateAndOrTime.from_python(value))
        if not is_datetime:
            return value.isoformat()
        text = value.replace(microsecond=0).isoformat()
        return text[: -len("+00:00")] + "Z" if value.utcoffset() == datetime.timedelta(0) else text

    @classmethod
    def _zoneNameText(cls, line, value):
        if cls.tzNameValue is False:
            raise SerializationError(
                f"TZ in vCard {cls.versionString} is a UTC offset: it can't be a time zone name",
                line.lineNumber,
                code="invalid-value",
                property_name=line.name,
            )
        if value.key is None:
            raise SerializationError(
                "TZ can't be a ZoneInfo without a key (one made with ZoneInfo.from_file())",
                line.lineNumber,
                code="invalid-value",
                property_name=line.name,
            )
        values = line.params.get("VALUE")
        if values and str(values[0]).lower() != "text":
            raise SerializationError(
                f"TZ;VALUE={values[0]} can't be a time zone name",
                line.lineNumber,
                code="invalid-value",
                property_name=line.name,
            )
        return value.key, None if values else cls.tzNameValue

    @classmethod
    def _offsetText(cls, value):
        if isinstance(value, datetime.timezone):
            value = value.utcoffset(None)
        text = str(UtcOffset.from_timedelta(value))
        return f"{text[:3]}:{text[3:]}" if cls.extendedDateForm else text

    @classmethod
    def writeNativeValues(cls, obj):
        """Write native dates and offsets as text (see nativeValueText())."""
        if not isinstance(obj, Component):
            return None
        saved = []
        for line in obj.lines():
            try:
                native = cls.nativeValueText(line)
            except ValueError as e:
                raise unwritableValue(line, e) from e
            if native is not None:
                text, value_type = native
                saved.append((line, line.value, line.params))
                line.storeValue(text)
                if value_type is not None:
                    line.params = {**line.params, "VALUE": [value_type]}

        def undo():
            for line, value, params in reversed(saved):
                line.storeValue(value)
                line.params = params

        return undo if saved else None

    @classmethod
    def after_read(cls, obj):
        """Give values their value type's class (see typedValue())."""
        for line in obj.lines():
            line.storeValue(cls.typedValue(line))

    @classmethod
    def structuredProblem(cls, line):
        """
        A message if line's N or ADR has more components than allowed: as
        read (a string, when reading validates) or as it will be written.
        """
        limit = cls.structuredComponents.get(line.name.upper())
        if limit is None:
            return None
        if isinstance(line.value, _Structured):
            count = line.value.componentCount()
        elif isinstance(line.value, str):
            components = (splitComponents if isVCard21(line) else splitFields)(line.value)
            base = cls.structuredBaseComponents.get(line.name.upper(), limit)
            while len(components) > base and _isEmpty(components[-1]):
                components.pop()  # empty trailing components hold nothing
            count = len(components)
            if base < count < limit:
                return (
                    f"{line.name} has {count} components, but vCard {cls.versionString} allows "
                    f"{base} (RFC 6350) or {limit} (RFC 9554)"
                )
        else:
            return None
        if count <= limit:
            return None
        return f"{line.name} has {count} components, but vCard {cls.versionString} allows at most {limit}"

    @classmethod
    def validate(cls, obj, raiseException=False, complainUnrecognized=False):
        """
        Also check each property's ENCODING against this version's rules,
        that (in 3.0) no property has its own CHARSET, and that N and ADR
        have no more components than the version allows.
        """
        if isinstance(obj, Component):
            for severity, code, message, line in cls.cardProblems(obj):
                if severity == "warning":
                    logger.warning("%s", message)
                    continue
                if raiseException:
                    raise ValidationError(
                        message, getattr(line, "lineNumber", None), code=code, property_name=getattr(line, "name", None)
                    )
                return False
        return super().validate(obj, raiseException, complainUnrecognized)

    @classmethod
    def cardProblems(cls, obj):
        """
        Yield ``(severity, code, message, line)`` for each problem found in
        card obj, beyond knownChildren's cardinality: severity is "error"
        (validate() raises) or "warning" (logged).  line is the content line
        concerned, or None.
        """
        for line in obj.lines():
            yield from cls.lineProblems(line)

    @classmethod
    def lineProblems(cls, line):
        """Yield ``(severity, code, message, line)`` for one content line."""
        for code, message, _fixable in cls.encodingRules.problems(line):
            yield "error", code, message, line
        structured = cls.structuredProblem(line)
        if structured:
            yield "error", "too-many-components", structured, line
        if not cls.charsetParameterAllowed and "CHARSET" in line.params:
            yield (
                "error",
                "charset-not-allowed",
                f"CHARSET isn't allowed on {line.name} in vCard {cls.versionString}: the charset is "
                "the whole object's (RFC 2426, which eliminated vCard 2.1's CHARSET parameter)",
                line,
            )

    @staticmethod
    def typesOf(line):
        """The line's TYPE values, lower-cased (internal, for later steps)."""
        return _typeValues(line)

    @staticmethod
    def preferenceOf(line):
        """
        1 if the line has TYPE=pref, else None (internal).

        So does a bare PREF: RFC 2739 writes CALURI;PREF:..., and some
        programs write other properties like that too.
        """
        return _preferenceOf(_typeValues(line) | {param.lower() for param in line.singletonparams})

    @classmethod
    def conform(cls, obj, transfer_encoding="8bit", output="str", charset=None):
        """
        Respell each property's ENCODING the way this version writes it,
        and (in 3.0) drop a property's own CHARSET: the value is then written
        in the object's charset (UTF-8, or serialize()'s charset).  Also drop
        N and ADR components beyond those this version allows (see
        dropExtraComponents()).
        """
        undoExtras = cls.dropExtraComponents(obj)
        saved = []
        for line in obj.lines():
            conformed = cls.encodingRules.conformed(line)
            drop_charset = not cls.charsetParameterAllowed and "CHARSET" in line.params
            if conformed is None and not drop_charset:
                continue
            saved.append((line, {k: list(v) for k, v in line.params.items()}, line.singletonparams))
            if conformed is not None:
                values, singles = conformed
                if values is None:
                    line.params.pop("ENCODING", None)
                else:
                    line.params["ENCODING"] = values
                line.singletonparams = singles
            if drop_charset:
                del line.params["CHARSET"]

        def undo():
            for line, params, singles in reversed(saved):
                line.params.clear()
                line.params.update(params)
                line.singletonparams = singles
            undoExtras()

        return undo

    @classmethod
    def dropExtraComponents(cls, obj):
        """
        Leave out N and ADR components beyond those the version allows (5
        and 7 in 2.1 and 3.0, e.g. Google Contacts' formatted address as an
        eighth ADR component; RFC 9554's 7 and 18 in 4.0), logging a
        warning.  They stay in the value's extra; no known reader uses them
        (Google, Apple and Thunderbird ignore LABEL too).  Returns a
        function that puts them back.
        """
        changed = []
        for line in obj.lines():
            name = line.name.upper()
            limit = cls.structuredComponents.get(name)
            if limit is None or not isinstance(line.value, _Structured) or not line.value.extra:
                continue
            if line.value.componentCount() - len(line.value.extra) > limit:
                continue  # RFC 9554 components too: no valid equivalent, so validation reports it
            where = f" (line {line.lineNumber})" if getattr(line, "lineNumber", None) else ""
            logger.warning(
                "Leaving out %s's %d component(s) beyond the %d vCard %s allows%s",
                name,
                len(line.value.extra),
                limit,
                cls.versionString,
                where,
            )
            changed.append((line, line.value.extra))
            line.value.extra = []

        def undo():
            for line, extra in changed:
                line.value.extra = extra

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

    @staticmethod
    def typesOf(line):
        """
        The line's types, lower-cased: TYPE values and bare known types such
        as WORK or CELL (internal, for later steps).
        """
        return _typesOf21(line)

    @staticmethod
    def preferenceOf(line):
        """1 if the line has PREF (bare or as a TYPE), else None (internal)."""
        return _preferenceOf(_typesOf21(line))

    valueTypes = valuetypes.VCARD_2_1
    base64Encoding = "BASE64"
    valueNames = {"uri": "URL"}
    geoSeparator = ","
    # vCard 2.1 requires only VERSION: N "should" be there, FN is optional.
    # NICKNAME isn't a 2.1 property: left as text.
    knownChildren = {
        **{name: limits for name, limits in VCard3_0.knownChildren.items() if name != "NICKNAME"},
        "N": (0, 1, None),
        "FN": (0, None, None),
    }
    implicitName = False
    tzNameValue = False  # 2.1's TZ is a UTC offset only (section 2.4.5)

    encodingRules = encodings.VCARD_2_1
    charsetParameterAllowed = True

    @staticmethod
    def textProblems(line):
        """
        Return (code, message) for a 2.1 text value its ENCODING can't
        carry, or None: a line break needs QUOTED-PRINTABLE, and non-ASCII
        text needs 8BIT or QUOTED-PRINTABLE.
        """
        text = textOf(line)
        if not text or encodings.transferEncoding(line) == encodings.QUOTED_PRINTABLE:
            return None
        if any(str(v).upper() not in encodings.TRANSFER_ENCODINGS for v in line.params.get("ENCODING", [])):
            return None  # an unknown encoding is reported by the ENCODING checks
        if "\n" in text or "\r" in text:
            return (
                "line-break-needs-quoted-printable",
                f"{line.name} has a line break, which vCard 2.1 can only write with ENCODING=QUOTED-PRINTABLE",
            )
        labels = [str(v).upper() for v in line.params.get("ENCODING", [])]
        labels += [p.upper() for p in line.singletonparams]
        if not text.isascii() and "8BIT" not in labels:
            return (
                "non-ascii-needs-8bit",
                f"{line.name} has non-ASCII text, which vCard 2.1 needs ENCODING=8BIT or QUOTED-PRINTABLE for",
            )
        return None

    @classmethod
    def lineProblems(cls, line):
        """
        Also check that each text value can be carried by its ENCODING, and
        that parameter values are ASCII (2.1 has no way to encode others).
        """
        for problem in (cls.textProblems(line), cls.parameterProblems(line)):
            if problem is not None:
                yield "error", problem[0], problem[1], line
        yield from super().lineProblems(line)

    @staticmethod
    def parameterProblems(line):
        """
        Return (code, message) if a parameter value isn't ASCII, which vCard
        2.1 doesn't allow and can't encode; else None.
        """
        values = [str(v) for vs in line.params.values() for v in vs] + list(line.singletonparams)
        if any(not value.isascii() for value in values):
            return ("param-not-ascii", f"{line.name} has a non-ASCII parameter value, which vCard 2.1 doesn't allow")
        return None

    @staticmethod
    def neededEncoding(line, transfer_encoding, output="str"):
        """
        Return the ENCODING ("QUOTED-PRINTABLE" or "8BIT") line's text needs
        to be written correctly, or None if it's fine as it is.  For str
        output, non-ASCII text in a CHARSET other than UTF-8 needs
        QUOTED-PRINTABLE (a str result is encoded as UTF-8); bytes output can
        write it raw.
        """
        text = textOf(line)
        if not text or encodings.transferEncoding(line) is not None:
            return None
        if any(str(v).upper() not in encodings.TRANSFER_ENCODINGS for v in line.params.get("ENCODING", [])):
            return None  # an unknown encoding: leave it alone
        newline = "\n" in text or "\r" in text
        if not newline and text.isascii():
            return None
        charset = line.params.get("CHARSET", [None])[0]
        non_utf8 = output == "str" and charset and not isUtf8OrAscii(charset)
        if newline or transfer_encoding == "qp" or non_utf8:
            return encodings.QUOTED_PRINTABLE
        labels = [str(v).upper() for v in line.params.get("ENCODING", [])]
        labels += [p.upper() for p in line.singletonparams]
        if "8BIT" in labels:
            return None  # already valid: follow the input
        return "8BIT"

    @classmethod
    def conform(cls, obj, transfer_encoding="8bit", output="str", charset=None):
        """
        Also give text values the ENCODING and CHARSET vCard 2.1 needs:
        QUOTED-PRINTABLE for a line break, for a non-UTF-8 CHARSET with str
        output (a str result is encoded as UTF-8), or when transfer_encoding
        is "qp"; otherwise 8BIT for non-ASCII text.  CHARSET=UTF-8 is added
        only to non-ASCII lines without one, and not when an object charset
        is given (the value is written in it).
        """
        undoSpellings = super().conform(obj, transfer_encoding, output, charset)
        saved = []
        for line in obj.lines():
            needed = cls.neededEncoding(line, transfer_encoding, output)
            if needed is None:
                continue
            saved.append((line, {k: list(v) for k, v in line.params.items()}, line.singletonparams))
            values = [v for v in line.params.get("ENCODING", []) if str(v).upper() not in ("8BIT", "7BIT")]
            line.params["ENCODING"] = values + [needed]
            line.singletonparams = [p for p in line.singletonparams if p.upper() not in ("8BIT", "7BIT")]
            if charset is None and "CHARSET" not in line.params and not textOf(line).isascii():
                line.params["CHARSET"] = ["UTF-8"]

        def undo():
            for line, params, singles in reversed(saved):
                line.params.clear()
                line.params.update(params)
                line.singletonparams = singles
            undoSpellings()

        return undo

    @classmethod
    def serialize(cls, obj, buf, lineLength, validate=True, *args, **kwargs):
        """
        With conform=False, raise for a value vCard 2.1 can't write as it
        is: a line break without QUOTED-PRINTABLE, or (in a str) non-ASCII
        text in a CHARSET other than UTF-8 without it.
        """
        if not kwargs.get("conform", True):
            output = "bytes" if isinstance(buf, ByteSink) else "str"
            for line in obj.lines():
                if cls.neededEncoding(line, "8bit", output) == encodings.QUOTED_PRINTABLE:
                    raise SerializationError(
                        f"{line.name} can't be written as it is in vCard 2.1: it needs "
                        "ENCODING=QUOTED-PRINTABLE; serialize with conform=True to add it",
                        line.lineNumber,
                        code="needs-quoted-printable",
                        property_name=line.name,
                    )
        return super().serialize(obj, buf, lineLength, validate, *args, **kwargs)


registerBehavior(VCard2_1)


# vCard 2.1's known bare parameter values that are types ("knowntype").
VCARD_2_1_TYPES = frozenset(
    """DOM INTL POSTAL PARCEL HOME WORK PREF VOICE FAX MSG CELL PAGER BBS MODEM CAR ISDN VIDEO AOL
    APPLELINK ATTMAIL CIS EWORLD INTERNET IBMMAIL MCIMAIL POWERSHARE PRODIGY TLX X400 GIF CGM WMF
    BMP MET PMB DIB PICT TIFF PDF PS JPEG QTIME MPEG MPEG2 AVI WAVE AIFF PCM X509 PGP""".split()
)

# vCard 4.0 parameters whose values are comma-separated lists (RFC 6350).
VCARD_4_0_LIST_PARAMETERS = ("TYPE", "PID", "SORT-AS")

# 2.1/3.0 format types (TYPE or bare) and their media types, for turning a
# 3.0-style ENCODING=b value into a 4.0 data: URI.
FORMAT_MEDIA_TYPES = {
    "JPEG": "image/jpeg",
    "JPG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "BMP": "image/bmp",
    "TIFF": "image/tiff",
    "PICT": "image/x-pict",
    "WMF": "image/wmf",
    "CGM": "image/cgm",
    "PDF": "application/pdf",
    "PS": "application/postscript",
    "WAVE": "audio/wav",
    "WAV": "audio/wav",
    "AIFF": "audio/aiff",
    "MPEG": "video/mpeg",
    "MPEG2": "video/mpeg",
    "QTIME": "video/quicktime",
    "AVI": "video/x-msvideo",
    "PGP": "application/pgp-keys",
    "X509": "application/pkix-cert",
}


def _isFormatType(value):
    value = str(value)
    return value.upper() in FORMAT_MEDIA_TYPES or "/" in value


def _typeValues(line):
    """The line's TYPE values, lower-cased, with commas inside values split."""
    return {
        part.strip().lower() for value in line.params.get("TYPE", []) for part in str(value).split(",") if part.strip()
    }


def _typesOf21(line):
    return _typeValues(line) | {p.lower() for p in line.singletonparams if p.upper() in VCARD_2_1_TYPES}


def _preferenceOf(types):
    return 1 if "pref" in types else None


class VCard4_0(VCard3_0):
    """
    vCard 4.0 behavior (RFC 6350).

    vCard 3.0 behavior plus what's specific to 4.0 so far:

    - Each property has a default value type (valuetypes.VCARD_4_0, e.g.
      PHOTO and URL are URIs), so values that aren't text are never
      backslash-escaped.  Values are read as their type's class from
      ``vobject.values`` (see typedValue(), shared with 3.0): ``Uri``,
      ``DateAndOrTime``, ``Timestamp``, ``UtcOffset``, ``LanguageTag``,
      ``Geo``, ``Gender`` and ``ClientPidMap`` (a value that doesn't parse
      stays a str).
    - No ENCODING parameter.  A 3.0-style ``ENCODING=b`` value is read as
      bytes; conforming writes it as a data: URI.
    - List parameters (TYPE, PID, SORT-AS) are split into values however
      they were quoted, and written bare.
    - Instances sharing an ALTID count as one toward cardinality.
    - Parameter values use RFC 6868's ^-escapes (see base.caretDecode()).
    """

    description = "vCard 4.0, defined in RFC 6350"
    versionString = "4.0"
    encodingRules = encodings.VCARD_4_0
    valueTypes = valuetypes.VCARD_4_0
    base64Encoding = None  # bytes are written as a data: URI: see dataUri()
    geoSeparator = None  # it's a geo: URI
    extendedDateForm = False  # RFC 6350's basic form: 19960415, -0500
    tzOffsetValue = "utc-offset"  # RFC 6350 6.5.1: "Value and parameter MUST match"
    tzNameValue = None  # text is the default
    structuredComponents = {"N": 7, "ADR": 18}  # RFC 9554
    structuredBaseComponents = {"N": 5, "ADR": 7}  # RFC 6350
    # N is optional in 4.0; FN is required (RFC 6350 sec. 6).
    knownChildren = {**VCard3_0.knownChildren, "N": (0, 1, None)}
    implicitName = False
    # Properties with cardinality *1 (RFC 6350 sec. 6, RFC 6474, RFC 9554)
    # not covered by knownChildren; ALTID-aware (see cardinalityKey()).
    singleProperties = "KIND BDAY ANNIVERSARY GENDER REV UID BIRTHPLACE DEATHPLACE DEATHDATE CREATED LANGUAGE".split()
    paramCaretEscaping = True  # RFC 6868 updates RFC 6350

    @staticmethod
    def _splitListParameters(line):
        """
        Return line.params with TYPE, PID and SORT-AS values split on
        commas (RFC 6350's examples quote a whole list, e.g.
        TYPE="work,voice"), or None if nothing needs splitting.
        """
        changed = False
        params = dict(line.params)
        for name in VCARD_4_0_LIST_PARAMETERS:
            values = line.params.get(name)
            if values and any("," in str(v) for v in values):
                params[name] = [part for v in values for part in str(v).split(",")]
                changed = True
        return params if changed else None

    @classmethod
    def after_read(cls, obj):
        """
        Split list parameter values (see _splitListParameters()), and give
        values their value type's class (see typedValue()).
        """
        for line in obj.lines():
            params = cls._splitListParameters(line)
            if params is not None:
                line.params = params
        super().after_read(obj)

    @classmethod
    def dataUri(cls, line):
        """
        Return (params, singletonparams, value) to write a line whose value
        is bytes (set from code, or read from a 3.0-style ENCODING=b) as a
        data: URI, or None if it isn't one to convert.
        The media type comes from MEDIATYPE, else a format type (TYPE=JPEG,
        or bare JPEG), else application/octet-stream; format types are
        dropped from TYPE, other types kept.
        """
        if not isinstance(line.value, bytes) or encodings.transferEncoding(line) not in (encodings.BASE64, None):
            return None
        unknown = cls.allowedValueTypes(line) is None
        if cls.defaultValueType(line) != "uri" and not unknown:
            return None
        params = {k: list(v) for k, v in line.params.items() if k not in ("ENCODING", "VALUE")}
        singles = [p for p in line.singletonparams if p.upper() not in encodings.BARE_ENCODINGS]
        formats = [v for v in params.get("TYPE", []) if _isFormatType(v)] + [p for p in singles if _isFormatType(p)]
        if params.get("MEDIATYPE"):
            media_type = str(params["MEDIATYPE"][0])
        elif formats:
            first = str(formats[0])
            media_type = first.lower() if "/" in first else FORMAT_MEDIA_TYPES[first.upper()]
        else:
            media_type = "application/octet-stream"
        if "TYPE" in params:
            params["TYPE"] = [v for v in params["TYPE"] if not _isFormatType(v)]
            if not params["TYPE"]:
                del params["TYPE"]
        singles = [p for p in singles if not _isFormatType(p)]
        if unknown:
            params["VALUE"] = ["uri"]  # its default is text
        return params, singles, Uri.from_data(line.value, media_type)

    @classmethod
    def conform(cls, obj, transfer_encoding="8bit", output="str", charset=None):
        """
        Also write a 3.0-style ENCODING=b value of a URI property as a data:
        URI (see dataUri()), and split list parameter values given with
        commas in one value (as built in code), so they're written bare:
        TYPE=work,voice.
        """
        converted = []
        for line in obj.lines():
            data_uri = cls.dataUri(line)
            if data_uri is not None:
                converted.append((line, line.params, line.singletonparams, line.value))
                line.params, line.singletonparams, value = data_uri
                line.storeValue(value)
        undoParent = super().conform(obj, transfer_encoding, output, charset)
        saved = []
        for line in obj.lines():
            params = cls._splitListParameters(line)
            if params is not None:
                saved.append((line, line.params))
                line.params = params

        def undo():
            for line, params in reversed(saved):
                line.params = params
            undoParent()
            for line, params, singles, value in reversed(converted):
                line.params, line.singletonparams = params, singles
                line.storeValue(value)

        return undo

    @classmethod
    def cardinalityKey(cls, child):
        """
        Instances with the same name and ALTID are alternative
        representations of one property and count as one (RFC 6350 5.4);
        instances without ALTID count separately.
        """
        if not hasattr(child, "params"):
            return id(child)
        altid = child.params.get("ALTID")
        if altid is None:
            if "ALTID" not in (p.upper() for p in child.singletonparams):
                return id(child)
            altid = [""]  # a bare ALTID (as vobject before 1.0 wrote "ALTID=") counts as empty
        return (child.name.upper(), ",".join(str(v) for v in altid))

    @classmethod
    def cardProblems(cls, obj):
        """
        Also check: at most one of each *1 property; MEMBER only in a group
        (RFC 6350 6.6.5).
        """
        yield from super().cardProblems(obj)
        seen = {}
        for line in obj.lines():
            name = line.name.upper()
            if name in cls.singleProperties:
                seen.setdefault(name, {}).setdefault(cls.cardinalityKey(line), line)
        for name, lines in seen.items():
            if len(lines) > 1:
                extra = list(lines.values())[1]
                yield "error", "too-many", f"A vCard 4.0 card can have at most one {name}", extra
        kinds = [str(line.value).lower() for line in obj.contents.get("kind", [])]
        if "member" in obj.contents and "group" not in kinds:
            yield (
                "error",
                "member-not-group",
                "MEMBER is only allowed in a card with KIND:group (RFC 6350 6.6.5)",
                obj.contents["member"][0],
            )

    @classmethod
    def lineProblems(cls, line):
        """
        Also check that PREF is an integer from 1 to 100 (an error), and
        that a value matches its value type (a warning: RFC 6350 says they
        MUST match, but such a value is kept as it was written).
        """
        yield from super().lineProblems(line)
        for pref in line.params.get("PREF", []):
            if not (str(pref).isdigit() and 1 <= int(pref) <= 100):
                yield "error", "invalid-pref", f"{line.name}'s PREF must be an integer from 1 to 100, not {pref!r}", line
        value = line.value
        kind = cls.valueType(line)
        if type(value) is str and value and kind in _TYPED_VALUE_TYPES:  # pylint: disable=unidiomatic-typecheck
            if cls._typedValue(line, kind, value) is None:
                yield (
                    "warning",
                    "value-type-mismatch",
                    f"{line.name}'s value {value!r} isn't a {kind} value"
                    + (
                        " (use VALUE=text for text)"
                        if line.name.upper() in ("BDAY", "ANNIVERSARY", "DEATHDATE")
                        else ""
                    ),
                    line,
                )

    @staticmethod
    def typesOf(line):
        """The line's TYPE values, lower-cased (internal, for later steps)."""
        return _typeValues(line)

    @staticmethod
    def preferenceOf(line):
        """
        The line's preference, 1 (most preferred) to 100, from PREF, or
        None.  (Internal, for later steps.)  A 3.0-style TYPE=pref counts
        as 1 when there's no PREF.
        """
        for value in line.params.get("PREF", []):
            try:
                preference = int(str(value).strip())
            except ValueError:
                continue
            if 1 <= preference <= 100:
                return preference
        return _preferenceOf(_typeValues(line))


registerBehavior(VCard4_0)


class FN(VCardTextBehavior):
    name = "FN"
    description = "Formatted name"


registerBehavior(FN)


class Nickname(MultiTextBehavior):
    """
    NICKNAME: one or more nicknames, separated by commas (RFC 2426 3.1.3,
    RFC 6350 6.2.3).  Read as a list of str; written from a list, or from a
    str as a single nickname.
    """

    name = "NICKNAME"

    @classmethod
    def encode(cls, line):
        if not line.encoded and isinstance(line.value, str):
            line.value = [line.value]
        super().encode(line)


registerBehavior(Nickname)


class Label(VCardTextBehavior):
    name = "Label"
    description = "Formatted address"


registerBehavior(Label)


class GEO(VCardBehavior):
    name = "GEO"
    description = "Geographical location"

    @classmethod
    def encode(cls, line):
        """Refuse anything but text, rather than write it as Python shows it."""
        if not isinstance(line.value, str):
            raise unwritableValue(line)
        super().encode(line)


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
        return VCardTextBehavior.serialize(obj, buf, lineLength, validate, *args, **kwargs)


registerBehavior(Photo)


def dropEmptyEnd(values):
    """
    Return values without the empty strings at its end, but keep the first.

    In a structured value they say nothing: "ORG:Acme;" has no unit, and the
    given name in "N:Doe;Jo,;;;" is just "Jo".
    """
    end = len(values)
    while end > 1 and values[end - 1] == "":
        end -= 1
    return values[:end]


def toListOrString(string):
    stringList = dropEmptyEnd(stringToTextValues(string))
    if len(stringList) == 1:
        return stringList[0]
    else:
        return stringList


def splitFields(string):
    """
    Return a list of strings or lists from a Name or Address.
    """
    fields = dropEmptyEnd(stringToTextValues(string, listSeparator=";", charList=";"))
    return [toListOrString(field) for field in fields]


def splitComponents(string):
    """
    Return the ";"-separated components of a structured value as strings,
    each unescaped as text: a comma is part of the text, not a separator.
    For ORG (in every version) and vCard 2.1's N and ADR, whose components
    aren't lists.
    """
    components = dropEmptyEnd(stringToTextValues(string, listSeparator=";", charList=";"))
    return [stringToTextValues(component, listSeparator=None)[0] for component in components]


def toList(stringOrList):
    if isinstance(stringOrList, basestring):
        return [stringOrList]
    return stringOrList


def serializeFields(obj, order=None, escape=backslashEscape):
    """
    Turn an object's fields into a ';' and ',' seperated string.

    If order is None, obj should be a list, escape each field and return a
    ';' separated string; a field that is itself a list (ORG components
    aren't lists, but code may have built one) is joined with ",".  escape
    defaults to vCard 3.0 backslash escaping.
    """
    fields = []
    if order is None:
        fields = [escape(",".join(val) if isinstance(val, (list, tuple)) else val) for val in obj]
    else:
        for field in order:
            escapedValueList = [escape(val) for val in toList(getattr(obj, field))]
            fields.append(",".join(escapedValueList))
    return ";".join(fields)


# RFC 6350's components; Name._order and Address._order add RFC 9554's.
NAME_ORDER = ("family", "given", "additional", "prefix", "suffix")
ADDRESS_ORDER = ("box", "extended", "street", "city", "region", "code", "country")


def _isEmpty(component):
    return all(not v for v in toList(component))


def _structured(cls, components, limit=None):
    """
    Build a Name or Address from its components, keeping any extra ones.
    limit is how many components the card's version has (5 or 7 in vCard
    2.1 and 3.0): any beyond those are extras, not RFC 9554's.  Empty
    components at the end (``N:Doe;John;;;;``) hold nothing, so they aren't
    kept as extras.
    """
    known = len(cls._order)  # pylint: disable=protected-access
    if limit is not None:
        known = min(known, limit)
    value = cls(**dict(zip(cls._order, components[:known])))  # pylint: disable=protected-access
    extra = list(components[known:])
    while extra and _isEmpty(extra[-1]):
        extra.pop()
    value.extra = extra
    value._extra_after = known  # pylint: disable=protected-access
    return value


def _componentLimit(line):
    """How many N or ADR components line's card version has, or None."""
    limits = getattr(getattr(line, "parentBehavior", None), "structuredComponents", {})
    return limits.get(line.name.upper())


def serializeStructured(value, escape):
    """Write a Name or Address: its components (see components()), then extras."""
    fields = [",".join(escape(v) for v in toList(getattr(value, name))) for name in value.components()]
    fields += [",".join(escape(v) for v in toList(component)) for component in value.extra]
    return ";".join(fields)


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
        # vCard 2.1's N components aren't lists: a comma is part of the text.
        split = splitComponents if isVCard21(obj) else splitFields
        obj.value = _structured(Name, split(obj.value), _componentLimit(obj))
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the Name in obj.value with a string.
        """
        obj.isNative = False
        obj.value = serializeStructured(obj.value, lambda v: escapeText(obj, v, compound=True))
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
        # vCard 2.1's ADR components aren't lists: a comma is part of the text.
        split = splitComponents if isVCard21(obj) else splitFields
        obj.value = _structured(Address, split(obj.value), _componentLimit(obj))
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the Address in obj.value with a string.
        """
        obj.isNative = False
        obj.value = serializeStructured(obj.value, lambda v: escapeText(obj, v, compound=True))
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
        # ORG components are single text values in every version (2.1
        # orgparts, RFC 2426 org-value, RFC 6350 ORG-value): an unescaped
        # comma is part of the text, not a list separator.
        obj.value = splitComponents(obj.value)
        return obj

    @staticmethod
    def transformFromNative(obj):
        """
        Replace the list in obj.value with a string.
        """
        if not obj.isNative:
            return obj
        obj.isNative = False
        # a single string is one component, not a list of its characters
        value = [obj.value] if isinstance(obj.value, str) else obj.value
        obj.value = serializeFields(value, escape=lambda v: escapeText(obj, v, compound=True))
        return obj


registerBehavior(OrgBehavior, "ORG")
