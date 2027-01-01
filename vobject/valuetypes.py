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
