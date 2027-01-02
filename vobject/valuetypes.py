"""
The value types each property can have, by format and version (internal).

Each table maps a property's name to a tuple of value types, in lower case
and with the default first: the type of a value without a VALUE parameter.
Any other type needs ``VALUE=``.  The tables list every property defined by
the specifications named, so a name that isn't in one is unknown: its
default is text, and it can have any type.

Most types are the ones VALUE can name.  These are not, as their properties
have one fixed format:

- ``geo``: a latitude and longitude (vCard 2.1 and 3.0 GEO)
- ``gender`` and ``clientpidmap``: the vCard 4.0 properties' own formats
- ``vcard``: a nested card (vCard 2.1 and 3.0 AGENT)

``uri`` is spelled ``VALUE=URL`` in vCard 2.1.
"""

import re

from . import encodings
from .values import Uri


def _text(names):
    return dict.fromkeys(names.split(), ("text",))


def _uri(names):
    return dict.fromkeys(names.split(), ("uri",))


# vCard 2.1.  Section 2.1.8 lets any property have VALUE=URL or CONTENT-ID,
# while saying it may not make sense; only those where it does have them here.
VCARD_2_1 = {
    **_text("FN N ADR LABEL TEL EMAIL MAILER TITLE ROLE ORG NOTE UID VERSION"),
    "PHOTO": ("binary", "uri", "content-id"),
    "LOGO": ("binary", "uri", "content-id"),
    "SOUND": ("text", "binary", "uri", "content-id"),
    "KEY": ("text", "binary", "uri", "content-id"),
    "AGENT": ("vcard", "uri", "content-id"),
    "URL": ("uri",),
    "BDAY": ("date", "date-time"),
    "REV": ("date-time", "date"),
    "TZ": ("utc-offset",),
    "GEO": ("geo",),  # lat,lon
}

# vCard 3.0: RFC 2426, with SOURCE, NAME and PROFILE from RFC 2425, IMPP from
# RFC 4770 and the calendar addresses from RFC 2739.  TEL is a "phone-number",
# which VALUE can't name and which is read and written as text.
VCARD_3_0 = {
    **_text("NAME PROFILE FN N NICKNAME ADR LABEL TEL EMAIL MAILER TITLE ROLE ORG CATEGORIES"),
    **_text("NOTE PRODID SORT-STRING UID VERSION CLASS"),
    **_uri("SOURCE URL IMPP FBURL CALADRURI CAPURI CALURI"),
    "PHOTO": ("binary", "uri"),
    "LOGO": ("binary", "uri"),
    "SOUND": ("binary", "uri"),
    "KEY": ("binary", "text"),
    "AGENT": ("vcard", "text", "uri"),
    "BDAY": ("date", "date-time"),
    "REV": ("date-time", "date"),
    "TZ": ("utc-offset", "text"),
    "GEO": ("geo",),  # lat;lon
}

# vCard 4.0: RFC 6350, with RFC 6474 (BIRTHPLACE, DEATHPLACE, DEATHDATE),
# RFC 6715 (EXPERTISE, HOBBY, INTEREST, ORG-DIRECTORY), RFC 8605
# (CONTACT-URI), RFC 9554 and RFC 9555 (JSPROP).
VCARD_4_0 = {
    **_text("KIND XML FN N NICKNAME ADR EMAIL TITLE ROLE ORG CATEGORIES NOTE PRODID VERSION"),
    **_text("EXPERTISE HOBBY INTEREST GRAMGENDER PRONOUNS JSPROP"),
    **_uri("SOURCE PHOTO IMPP GEO LOGO MEMBER SOUND URL FBURL CALADRURI CALURI ORG-DIRECTORY CONTACT-URI"),
    "TEL": ("text", "uri"),
    "TZ": ("text", "uri", "utc-offset"),
    "UID": ("uri", "text"),
    "KEY": ("uri", "text"),
    "RELATED": ("uri", "text"),
    "SOCIALPROFILE": ("uri", "text"),
    "BIRTHPLACE": ("text", "uri"),
    "DEATHPLACE": ("text", "uri"),
    "BDAY": ("date-and-or-time", "text"),
    "ANNIVERSARY": ("date-and-or-time", "text"),
    "DEATHDATE": ("date-and-or-time", "text"),
    "REV": ("timestamp",),
    "CREATED": ("timestamp",),
    "LANG": ("language-tag",),
    "LANGUAGE": ("language-tag",),
    "GENDER": ("gender", "text"),
    "CLIENTPIDMAP": ("clientpidmap",),
}

# iCalendar: RFC 5545, with EXRULE from RFC 2445, RFC 7953 (BUSYTYPE),
# RFC 7986, RFC 9074 and RFC 9253.  CONFERENCE, IMAGE, LINK,
# REFRESH-INTERVAL and SOURCE have no default in their RFCs: VALUE is
# required.  The first type is the one they're read as without it.
ICALENDAR = {
    **_text("CALSCALE METHOD PRODID VERSION CATEGORIES CLASS COMMENT DESCRIPTION LOCATION RESOURCES"),
    **_text("STATUS SUMMARY TRANSP TZID TZNAME CONTACT UID ACTION REQUEST-STATUS"),
    **_text("BUSYTYPE NAME COLOR PROXIMITY REFID"),
    **_uri("TZURL URL SOURCE CONFERENCE CONCEPT"),
    "ATTACH": ("uri", "binary"),
    "IMAGE": ("uri", "binary"),
    "LINK": ("uri", "uid", "xml-reference"),
    "RELATED-TO": ("text", "uri", "uid"),
    "ATTENDEE": ("cal-address",),
    "ORGANIZER": ("cal-address",),
    "GEO": ("float",),  # lat;lon
    "PERCENT-COMPLETE": ("integer",),
    "PRIORITY": ("integer",),
    "REPEAT": ("integer",),
    "SEQUENCE": ("integer",),
    "DTSTART": ("date-time", "date"),
    "DTEND": ("date-time", "date"),
    "DUE": ("date-time", "date"),
    "RECURRENCE-ID": ("date-time", "date"),
    "EXDATE": ("date-time", "date"),
    "RDATE": ("date-time", "date", "period"),
    "COMPLETED": ("date-time",),
    "CREATED": ("date-time",),
    "DTSTAMP": ("date-time",),
    "LAST-MODIFIED": ("date-time",),
    "ACKNOWLEDGED": ("date-time",),
    "DURATION": ("duration",),
    "REFRESH-INTERVAL": ("duration",),
    "TRIGGER": ("duration", "date-time"),
    "FREEBUSY": ("period",),
    "RRULE": ("recur",),
    "EXRULE": ("recur",),
    "TZOFFSETFROM": ("utc-offset",),
    "TZOFFSETTO": ("utc-offset",),
}


# These need a VALUE parameter even for the first type listed (RFC 7986 and
# RFC 9253).
ICALENDAR_VALUE_REQUIRED = frozenset(("CONFERENCE", "IMAGE", "LINK", "REFRESH-INTERVAL", "SOURCE"))

# What a str must look like to be taken for a URI where it could be other text.
_URI_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:\S+")


class PropertyValueTypes:
    """Mixin for a component's behavior: look its properties up in a table."""

    valueTypes = {}

    # Default types whose values are read and written with backslash escapes.
    # Only text should be, but the others always have been, such as a vCard
    # 3.0 PHOTO without ENCODING=b.
    escapedTypes = frozenset(("text", "binary", "vcard"))

    @classmethod
    def allowedValueTypes(cls, line):
        """
        The value types line's property can have, the default first, or None
        if the property is unknown, when any type is allowed.
        """
        return cls.valueTypes.get(line.name.upper())

    @classmethod
    def defaultValueType(cls, line):
        """line's value type without a VALUE parameter: text if unknown."""
        return (cls.allowedValueTypes(line) or ("text",))[0]

    # How this format writes bytes: the ENCODING for base64, or None if it
    # has none.
    base64Encoding = None
    # How VALUE names the types fittedParameters() may have to name.
    valueNames = {}
    # Properties that need VALUE even for their default type.
    valueRequired = frozenset()

    @classmethod
    def fittedLine(cls, line):
        """
        Return the attributes of line to change while it's written, as a dict,
        or None if it's right as it is.
        """
        if line.encoded:
            return None
        if not line.setInCode and line.readTzid is None and not isinstance(line.value, bytes):
            return None  # as it was read, like most lines
        parameters = cls.fittedParameters(line)
        if parameters is not None:
            return {"params": parameters[0], "singletonparams": parameters[1]}
        return cls.fittedDates(line)

    @classmethod
    def fittedDates(cls, line):
        """fittedLine() for dates, times and durations, which differ between formats."""
        return None

    @classmethod
    def fittedParameters(cls, line):
        """
        Return ``(params, singletonparams)`` with the VALUE and ENCODING that
        line's value needs, or None if its own are right (or this can't tell).

        Bytes are binary, a Uri is a URI, and any other str has the property's
        default type or, if that's binary, text or a URI, whichever the
        property allows.  VALUE and ENCODING stay as they are if they suit the
        value.  A value read from a file isn't second-guessed, unless it's
        bytes that couldn't be written otherwise.
        """
        if isinstance(line.value, bytes):
            fitted = cls._binaryParameters(line)
        elif isinstance(line.value, str) and line.setInCode:
            fitted = cls._stringParameters(line)
        else:
            return None
        return None if fitted == (line.params, line.singletonparams) else fitted

    @staticmethod
    def _givenType(line):
        """The type line's VALUE names, in lower case, or None without one."""
        values = line.params.get("VALUE")
        if not values:
            return None
        kind = str(values[0]).lower()
        return "uri" if kind == "url" else kind

    @classmethod
    def _withValue(cls, line, params, kind):
        """params with the VALUE that says line's value is a kind, if it needs one."""
        params = {name: values for name, values in params.items() if name != "VALUE"}
        name = line.name.upper()
        needed = cls.allowedValueTypes(line) is None or kind != cls.defaultValueType(line)
        if (needed or name in cls.valueRequired) and kind in cls.valueNames:
            params["VALUE"] = [cls.valueNames[kind]]
        return params

    @classmethod
    def _withoutEncoding(cls, line):
        """line's (params, singletonparams) without its ENCODING."""
        params = {name: values for name, values in line.params.items() if name != "ENCODING"}
        return params, [p for p in line.singletonparams if p.upper() not in encodings.BARE_ENCODINGS]

    @classmethod
    def _binaryParameters(cls, line):
        allowed = cls.allowedValueTypes(line)
        if cls.base64Encoding is None or (allowed is not None and "binary" not in allowed):
            return None
        named = encodings.encodingsNamed(line)
        rules = getattr(cls, "encodingRules", None)
        if named == [encodings.QUOTED_PRINTABLE] and rules and encodings.QUOTED_PRINTABLE not in rules.allowed:
            named = []  # vCard 3.0 can't write it
        if named and not (line.setInCode and named == [encodings.BASE64]):
            return None
        params, singles = line.params, line.singletonparams
        if not named:
            params, singles = cls._withoutEncoding(line)
            params["ENCODING"] = [cls.base64Encoding]
        if cls._givenType(line) not in ("binary", "inline"):  # vCard 2.1 has INLINE
            params = cls._withValue(line, params, "binary")
        return params, singles

    @classmethod
    def _stringParameters(cls, line):
        allowed = cls.allowedValueTypes(line)
        given = cls._givenType(line)
        isUri = isinstance(line.value, Uri) and (allowed is None or "uri" in allowed)
        if allowed is None and not isUri:
            return None
        looksLikeUri = isUri or _URI_RE.fullmatch(line.value) is not None
        params, singles = line.params, line.singletonparams
        if encodings.encodingsNamed(line) == [encodings.BASE64]:
            canBeData = isUri or "binary" in allowed or allowed[0] == "uri"
            if not (canBeData and looksLikeUri):
                return None  # text to write as base64, as its ENCODING says
            params, singles = cls._withoutEncoding(line)

        if isUri:
            kind = "uri"
        elif allowed[0] != "binary":
            kind = allowed[0]
        else:
            kind = "text" if "text" in allowed else "uri"
        if cls._suitsString(given, kind, allowed, looksLikeUri):
            return params, singles
        return cls._withValue(line, params, kind), singles

    @staticmethod
    def _suitsString(given, kind, allowed, looksLikeUri):
        """
        True if a str that would be written as kind can keep the VALUE it has,
        given; allowed is the types its property can have (None for any).
        """
        if given is None or given == "binary":
            return False
        if allowed is None:
            return True
        if given == "uri" and kind == "text":
            return "uri" in allowed and looksLikeUri
        # Other properties aren't this method's business, such as a date
        return given in allowed or not {"binary", "uri"} & set(allowed)
