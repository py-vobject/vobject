Python vObject Release Notes
============================

vobject 1.0.0 (unreleased)
--
Headlines
* Drop support for Python 2.7
* Add support for vCard 4.0
* Add support for RFC 2739's `FBURL`, `CALADRURI`, `CAPURI` and `CALURI`
* Add support for RFC 4770's `SOURCE` and `IMPP`
* Add support for RFC 6474's `DEATHDATE`
* Add support for RFC 6715's `ORG-DIRECTORY`
* Add support for RFC 6868's `^` quoting
* Add support for RFC 8605's `CONTACT-URI`
* Add support for RFC 9554's extended `N` and `ADR` properties.
* Fix various RDATE, EXDATE, VTIMEZONE, and RRULE issues
* Fix various CHARSET and ENCODING issues
* Fix various bytes vs strings issues, while retaining compatibility

More Details
* Supports CPython 3.10 or later.
* Fix RDATE and EXDATE serialization.
  * `VALUE` is set from the native values' type, so periods built in code no
    longer need `VALUE=PERIOD`, and stale `VALUE` parameters are replaced.
  * Periods keep their timezone, and date-times in different timezones
    are converted to the first value's timezone instead of being written
    with the wrong time.
  * A VTIMEZONE is now added for the timezone of RDATE and EXDATE values
    set in code.
  * Mixed value types, or floating date-times mixed with ones in a
    timezone other than UTC, raise `NativeValueError` (or `ValidationError` when
    validating).
  * `serialize()`, which validates by default, now rejects empty RDATE or
    EXDATE properties and periods in EXDATE; use `validate=False` to write
    them anyway.  `readOne(..., validate=True)` rejects them when parsing.
* A DTSTART, DTEND, DUE or RECURRENCE-ID read with `VALUE=DATE` and then set
  to a `datetime` is written without the stale `VALUE=DATE`, which made the
  next read drop the time.
* The `vobject.vCard()` factory takes an optional `version` parameter,
  choosing between "2.1" or "3.0" (the default) behaviour.  This is
  visible: `card.behavior` will now be `VCard3_0` or `VCard2_1`.
* Fix vCard `ENCODING` handling.
  * vCard 2.1 properties with `ENCODING=BASE64`, such as most 2.1
    `PHOTO`s, can be serialized again instead of raising `TypeError`.
  * `ENCODING=8BIT` and `ENCODING=7BIT` values are read as text, rather
    than failing to decode as base64.
  * A text value with `ENCODING=b` is base64-encoded using its `CHARSET`
    (UTF-8 by default), instead of raising `LookupError`.
  * A base64 text property with a `CHARSET`, such as
    `NOTE;ENCODING=BASE64;CHARSET=UTF-8`, is decoded to `str` instead of
    `bytes`.  Without a `CHARSET`, and for `PHOTO`, `LOGO`, `SOUND` and
    `KEY`, the value is still `bytes`.
  * `ENCODING` listed twice, such as `QUOTED-PRINTABLE` and `8BIT`, no
    longer raises `TypeError`.
  * Quoted-printable values are now decoded when `readComponents()` or
    `readOne()` reads the component, not by `ContentLine` itself, and the
    `ENCODING=QUOTED-PRINTABLE` parameter is kept on the line.  A value
    that can't be decoded with its `CHARSET` raises `ParseError`.
  * Quoted-printable properties are written quoted-printable again, in
    their `CHARSET` (UTF-8 if they have none), with soft line breaks
    keeping lines to 76 characters.  They used to be written decoded,
    without their `ENCODING` parameter (and a property built in code with
    `ENCODING=QUOTED-PRINTABLE` wasn't encoded at all).  A value its
    `CHARSET` can't encode raises `VObjectError`.  In vCard 3.0, which
    doesn't allow quoted-printable, `serialize()` still writes the value
    plain.
  * `CHARSET=undefined`, or a `CHARSET` with a NUL in it, is handled like
    any other unusable `CHARSET`, instead of raising `UnicodeError` or
    `ValueError`.  Writing a base64 text value with an unknown `CHARSET`
    raises `VObjectError` instead of `LookupError`.
* vCard `ENCODING` parameters are checked and written per version.
  * `serialize()` writes each version's own spelling: in 3.0,
    `ENCODING=B`, `ENCODING=BASE64` and Apple's bare `BASE64` are written
    as `ENCODING=b` (Apple's was written as `ENCODING=B`), and `8BIT`,
    `7BIT` and quoted-printable are left out; in 2.1, `ENCODING=b` is
    written as `ENCODING=BASE64`, and a bare `BASE64` is kept instead of
    being rewritten to `ENCODING=B`.  The card itself isn't changed.
  * The new `serialize(conform=False)` writes the parameters as they are
    on the lines instead.
  * Parsed lines keep Apple's bare `BASE64` parameter as it was written,
    instead of having it replaced by `ENCODING=B`.
  * `validate()`, and so `readOne(..., validate=True)` and
    `serialize(conform=False)`, rejects an `ENCODING` the version doesn't
    allow, such as `ENCODING=BASE64` in a 3.0 card.  The default
    `serialize()` checks the conformed card, so such cards still
    serialize.
* Lines with multi-byte UTF-8 text are now correctly folded at 75 octets,
  as RFC 5545/6350 require, instead of 75 characters (#152).
* `serialize(add_implicit=False)` skips adding what's implied but missing
  (vCard `VERSION`; iCalendar `PRODID`, `VERSION`, VTIMEZONEs, and
  components' `UID`, `DTSTAMP` and VALARM `ACTION`/`TRIGGER`).  With
  `validate=True` the card or calendar is then checked as it is.  With
  `add_implicit=False, conform=False, validate=False`, it's written as it
  is.
* vCard 2.1 text is written the 2.1 way.
  * Only a backslash is escaped (`\\`), plus `\;` inside compound values
    such as `N` and `ADR`; commas, semicolons and line breaks aren't
    escaped as in 3.0 (`\,`, `\n`).
  * By default (`conform=True`), a value with a line break is written
    `ENCODING=QUOTED-PRINTABLE`, and non-ASCII text `ENCODING=8BIT`;
    `CHARSET=UTF-8` is added to non-ASCII values without a `CHARSET`, and a
    declared `CHARSET` is kept.  Text in a `CHARSET` other than UTF-8 is
    written quoted-printable, since a `str` result is encoded as UTF-8.
    Values that are already valid are written as they are.
  * The new `serialize(transfer_encoding="qp")` asks for 7-bit-clean
    output: non-ASCII text is written quoted-printable instead of 8BIT.
  * `validate()` rejects a 2.1 text value with a line break but no
    quoted-printable, or non-ASCII text without `ENCODING=8BIT` or
    quoted-printable.  With `conform=False`, a value 2.1 can't write as
    it is raises `VObjectError`.
* A property value with a line break that can't be written (it would end
  the line early, and the rest would be read as new properties) raises
  `VObjectError` instead of being written.
* A property whose `VALUE` parameter isn't `TEXT`, such as Apple's
  `X-APPLE-STRUCTURED-LOCATION;VALUE=URI:geo:52.9,-1.1`, is read and
  written as it is, instead of being treated as text: commas and
  semicolons are no longer backslash-escaped on output (#169).  This
  applies to unknown and `X-` properties, and to vCard properties such as
  `PHOTO;VALUE=uri`.
* A CONCEPT or LINK (RFC 9253) in a calendar is read and written as a URI, so
  a `,` or `;` in it no longer gets a backslash.
* An unescaped comma in a single-valued text property, such as
  `DESCRIPTION`, `SUMMARY`, `NOTE` or `TITLE`, is now part of the value,
  instead of cutting it off at the first comma (#128, #55).  vCard 2.1
  doesn't escape commas, and Outlook doesn't escape them in iCalendar.
  List properties such as `CATEGORIES`, and structured ones such as `ADR`
  and `ORG`, still split on unescaped commas.
* `getrruleset()`: when DTSTART is a DATE-TIME, a DATE-valued EXDATE
  now excludes the occurrence on that day, and a DATE-valued RDATE
  adds one at DTSTART's time of day (it used to add midnight or raise
  `TypeError` when DTSTART had a timezone) (#68).
* `getrruleset()` no longer raises `TypeError` when only one of DTSTART and
  a DATE-TIME EXDATE or RDATE has a time zone; they're matched as UNTIL is.
* `getrruleset()` includes the start of every period in an RDATE with
  several PERIOD values; only the first was used (#211, #220).
* `getrruleset()` keeps the last occurrence when a UTC UNTIL falls in
  the repeated hour after clocks go back and its local time appears
  earlier than the occurrence.
* `getrruleset()` includes the day of a DATE-valued UNTIL when DTSTART is a
  floating DATE-TIME, as it does when DTSTART has a timezone.
* A VTIMEZONE generated for a `datetime.timezone` has a STANDARD component.
  It had only a DAYLIGHT one, which says that DST always applies.
* `getrruleset()` no longer raises `ValueError` for some HOURLY, MINUTELY
  and SECONDLY rules depending on the time of day it runs:
  `FREQ=HOURLY;INTERVAL=2;BYHOUR=8,10,12` failed at odd hours, and
  `FREQ=MINUTELY;INTERVAL=15;BYMINUTE=0,15,30,45` unless the minute was a
  multiple of 15.
* A TZID in the wrong case, such as `america/chicago`, now gives the zone
  under its canonical name (`America/Chicago`) on macOS too.  On a
  case-insensitive file system it kept the name as written, so it was
  written back that way.
* A calendar's own CATEGORIES (RFC 7986) is now a list, like an
  event's.  It was a string, and `WORK,HOLIDAY` was written back as
  `WORK\,HOLIDAY`, a single category; setting it to a list raised
  `AttributeError`.
* Setting CATEGORIES or RESOURCES to a string now writes it as one value.
  `"Work"` was written as `CATEGORIES:W,o,r,k`.  Use a list for several
  values.
* URL, SOURCE, ATTACH, TZURL, IMAGE and CONFERENCE values are URIs, and
  are no longer backslash-escaped when written: `http://x/?a=1,2` was
  written as `http://x/?a=1\,2`, which isn't a valid URI.  Files
  written that way are repaired when read (`\,` and `\;` become `,` and
  `;`); reading with `validate=True` rejects them.
* A base64 ATTACH (`ATTACH;ENCODING=BASE64;VALUE=BINARY`) is now read as
  `bytes`, decoded, as IMAGE already was; it was the base64 text.
* Invalid base64 in an iCalendar IMAGE, or in a vCard 2.1 or 3.0 value
  such as PHOTO, no longer stops the whole file being read: the value is
  kept as read, with a warning, and written back unchanged.  Reading with
  `validate=True` raises `ValidateError` for invalid base64.
* A base64 value written as a `data:` URI, such as
  `PHOTO;ENCODING=b:data:image/png;base64,...`, is now read as the bytes of
  its data.  The start of the URI was decoded as if it were base64 too, so
  the picture was damaged, and was written back that way.  Reading with
  `validate=True` raises `ValidationError` for it.
* Setting `rruleset` (`setrruleset()`) no longer raises `TypeError` when a
  rule has an ordinal BYDAY, such as the first Monday of the month
  (`BYDAY=1MO`) or the last Friday (`BYDAY=-1FR`).
* Setting `rruleset` (`setrruleset()`) keeps a rule's `BYHOUR`, `BYMINUTE`
  and `BYSECOND`, which were dropped: `FREQ=DAILY;BYHOUR=9,17` was written
  as `FREQ=DAILY`, one occurrence a day at DTSTART's time.
* Setting `rruleset` (`setrruleset()`) keeps a `BYDAY`, `BYMONTHDAY` or
  `BYMONTH` that matches DTSTART when it's part of the rule, which were
  dropped: Friday the 13th (`FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13`) was
  written as `FREQ=MONTHLY;BYDAY=FR`, every Friday, and
  `FREQ=YEARLY;BYMONTH=3;BYMONTHDAY=5` as `FREQ=YEARLY;BYMONTHDAY=5`,
  the 5th of every month.  `FREQ=YEARLY;BYMONTHDAY=5` itself, with a
  DTSTART on the 5th, was written as `FREQ=YEARLY`, once a year.
* UTC offsets with seconds, such as a historical local mean time of
  +00:20:34, are written with their seconds (`+002034`) in generated
  VTIMEZONEs instead of being cut to `+0020`; an offset that RFC 5545
  can't express (a day or more, or a fraction of a second) raises
  `ValueError` (#214, #223).
* vCard 4.0 cards (`VERSION:4.0`) get their own `VCard4_0` behavior, so
  `card.behavior` is `VCard4_0` rather than `VCard3_0`.  For now it
  behaves like 3.0, except:
  * `TYPE`, `PID` and `SORT-AS` values are lists, however they're quoted:
    `TYPE="work,voice"` (as in RFC 6350's examples), `TYPE=work,voice`
    and `TYPE=work;TYPE=voice` all give `["work", "voice"]`, and they're
    written as `TYPE=work,voice`.
  * Properties sharing an `ALTID` (alternative representations, such as
    translations) count as one toward cardinality, so two `N;ALTID=1`
    lines in different languages validate (RFC 6350 section 5.4).
  * Each property has its RFC 6350 default value type, so values that
    aren't text are no longer backslash-escaped: `PHOTO:data:image/png;
    base64,...`, `URL`, `MEMBER`, `GEO`, `SOCIALPROFILE` (RFC 9554) and
    other URIs, `GENDER:M;Fellow` and `CLIENTPIDMAP` are written as they
    were read (`PHOTO`'s `data:` URI used to become `data:image/png\;
    base64\,...`).  URI values are `vobject.values.Uri`, and `GENDER` and
    `CLIENTPIDMAP` values `vobject.values.Gender` and `ClientPidMap`; all
    are `str` subclasses.
  * vCard 4.0 has no `ENCODING` parameter: a 3.0-style
    `PHOTO;ENCODING=b;TYPE=JPEG` (also `LOGO`, `SOUND`, `KEY`) is read as
    bytes and written as a `data:` URI, such as
    `PHOTO:data:image/jpeg;base64,...`; `validate()` reports it.
  * `bytes` set from code, as in `card.photo.value = data`, are written as a
    `data:` URI too, without needing `ENCODING=b`.  They were written as
    Python shows them, `PHOTO:b'\xff\xd8...'`.  Where `bytes` can't be
    written, such as in a `NOTE`, `serialize()` raises `NativeValueError`.
* `serialize()` works out the `VALUE` and `ENCODING` that `bytes` and URLs set
  from code need, in every version, so code doesn't have to set them.
  * `bytes` in a `PHOTO`, `LOGO`, `SOUND`, `KEY`, `ATTACH`, `IMAGE` or unknown
    property are written as base64, as in `PHOTO;ENCODING=b:...`, or as a
    `data:` URI in vCard 4.0.  They raised an error without an `ENCODING`.
  * A `vobject.values.Uri` is written as a URI wherever one is allowed, as in
    `TEL;VALUE=uri:tel:+1-555-0100` (vCard 4.0).  A plain `str` has the
    property's default type or, where that's binary, is a URL: in vCard 3.0,
    `card.photo.value = "http://..."` is written as `PHOTO;VALUE=uri:http://...`.
    A 3.0 `KEY` can't be a URL, so there it's `VALUE=text`.
  * `IMAGE`, `CONFERENCE`, `LINK` and `SOURCE` get the `VALUE=URI` they need.
  * Parameters that suit the value are kept, and ones that contradict it are
    replaced: setting a base64 `PHOTO` to a URL wrote the URL as base64.
  * The line's own parameters don't change, and values read from a file and
    not set again are written with the parameters they had.  With
    `conform=False`, nothing is added.
* Dates and times set from code get the parameters they need, too.
  * They can be set as text: `event.dtstart.value = "20260131"` is written as
    `DTSTART;VALUE=DATE:20260131`, and `"20260131T090000Z"`, `"PT15M"` or an
    `EXDATE` of `"20260131,20260201"` work as well.  They raised an error.
  * Behaviour change: a `datetime` without a time zone, set on a property read
    with one, is written as a floating time.  It kept the old `TZID`.  To keep
    the time zone, set a `datetime` that has it, or set `tzid_param`.  This
    includes a `TZID` that vobject has no time zone for, though a value that
    isn't set keeps it.
  * A `timedelta` can be set on a `REFRESH-INTERVAL`, and a `datetime` on an
    alarm's `ACKNOWLEDGED`.
  * In vCards, a `VALUE` that contradicts a new date is replaced, as when a
    `BDAY;VALUE=text:circa 1800` is set to a `date`.
  * Values that can't be written, such as a `timedelta` in a `BDAY`, raise
    `NativeValueError` instead of being written as Python shows them.
* Numbers, coordinates and typed values in unknown properties can be set from
  code, too.
  * `event.sequence.value = 3` works, as do `PRIORITY`, `PERCENT-COMPLETE` and
    `REPEAT`.  It raised an error.
  * `GEO` can be a latitude and longitude: `(1.5, 2.5)` is written as
    `GEO:1.5;2.5`, or `GEO:geo:1.5,2.5` in vCard 4.0.  So is a
    `vobject.values.Geo`, whichever version it came from.  Other types raise
    `NativeValueError`: they were written as Python shows them, as in
    `GEO:(1.5, 2.5)`.
  * A `date`, `datetime`, `time`, `bool`, `int` or `float` in an unknown
    property gets the `VALUE` that says what it is, as in
    `X-FOO;VALUE=DATE:20270102`, and in iCalendar so does a `timedelta`.  They
    raised an error, and still do in vCard 2.1, which has no such `VALUE`s.
  * Reading hasn't changed: `SEQUENCE:3` is still read as `"3"`.
* Setting a line's `value` also updates its `encoded` and `isNative`, so a
  `datetime` can be set on a line read with `transform=False`.
  * Behaviour change: to set a value that's already escaped or encoded, set
    `encoded = True` after `value`, not before.
* `ContentLine.duplicate()` keeps `encoded`.
* A `PHOTO` line's own `serialize()` returns the text, instead of `None`.
* `vobject.vCard(version="4.0")` creates a vCard 4.0 card.
* vCard 3.0 and 4.0 `NICKNAME` is a list of nicknames, as RFC 2426 and
  RFC 6350 define it (like `CATEGORIES`): `NICKNAME:Johnny,JQP` reads as
  `["Johnny", "JQP"]` and is written back as it was, instead of
  `NICKNAME:Johnny\,JQP` (one nickname).  Behaviour change: the value is
  a list even for a single nickname.  A `str` set from code is written as
  one nickname.  vCard 2.1 has no `NICKNAME`, so it's unchanged there.
* Any vCard property can have a group, as in `item1.NICKNAME:Bob`.  `UID`,
  `CATEGORIES`, `NICKNAME` and `PRODID` with a group made `serialize()` and
  `readOne(..., validate=True)` raise `VObjectError`.
* vCard validation follows each version's rules:
  * vCard 3.0 requires `N` as well as `FN` (RFC 2426 section 5).  When a
    card has no `N`, `serialize()` adds an empty `N:;;;;`, as it adds
    `VERSION`, so cards built with only an `FN` still serialize; with
    `add_implicit=False` it raises `ValidateError`.
  * vCard 2.1 requires only `VERSION`: a 2.1 card without `FN` no longer
    fails validation.
  * vCard 4.0 cards may have at most one each of `KIND`, `N`, `BDAY`,
    `ANNIVERSARY`, `GENDER`, `PRODID`, `REV`, `UID`, `BIRTHPLACE`,
    `DEATHPLACE`, `DEATHDATE`, `CREATED` and `LANGUAGE` (alternatives
    sharing an `ALTID` count as one); `PREF` must be an integer from 1 to
    100; and `MEMBER` is only allowed with `KIND:group`.
  * A vCard 4.0 value that doesn't match its value type, such as
    `BDAY:circa 1800` without `VALUE=text`, is logged as a warning rather
    than raising: the value is kept as it was written.
* When a vCard has several instances of a property, eg. `card.tel` and
  `card.getChildValue("tel")` now return the preferred one, not the first
  (#66).  That's the lowest `PREF` in vCard 4.0, `TYPE=pref` or a bare
  `PREF` in 3.0, and `PREF` in 2.1.  Without a preference, or if several
  are equal, it's still the parsed or set order.  `card.tel_list` keeps
  their parsed/set order, so `card.tel_list[0]` and
  `getChildValue("tel", childNumber=0)` are always the first.
* vCard 3.0 URI properties are no longer backslash-escaped: `URL` (RFC
  2426), `SOURCE`, `IMPP` (RFC 4770), `FBURL`, `CALADRURI`, `CAPURI` and
  `CALURI` (RFC 2739) are written as they were read, so
  `URL:http://x/a,b` no longer becomes `URL:http://x/a\,b`.  Their values
  are `vobject.values.Uri` (a `str` subclass), as in vCard 4.0.
* vCard 4.0's `ORG-DIRECTORY` (RFC 6715) and `CONTACT-URI` (RFC 8605) are
  URIs too, and `DEATHDATE` (RFC 6474) a date-and-or-time, so they aren't
  escaped either.
* vCard date, time, offset, language and location values are read as
  typed values (all `str` subclasses, with the text as written):
  `BDAY`, `ANNIVERSARY` and `DEATHDATE` as `vobject.values.DateAndOrTime`,
  4.0 `REV` and `CREATED` as `Timestamp` (3.0 `REV`, which may be a date,
  as `DateAndOrTime`), `TZ` offsets as `UtcOffset`, `LANG` and `LANGUAGE`
  as `LanguageTag`, and `GEO` as `Geo`.  So `card.bday.value.to_python()`
  gives a `datetime.date`, and `card.geo.value.latitude` a float.  A value
  that doesn't parse, such as `BDAY:circa 1800`, stays a plain `str`.
  This includes vCard 2.1's `BDAY`, `REV`, `TZ` and `GEO` (`lat,lon`),
  and its `URL` and `VALUE=URL` values, which are `Uri`s.
* vCard dates and offsets can be set from code as Python values:
  `card.bday.value = datetime.date(1996, 4, 15)` (also `datetime` and, in
  4.0, `time`, for `BDAY`, `ANNIVERSARY` and `DEATHDATE`), a `datetime`
  for `REV` and `CREATED`, and a `timedelta` or fixed-offset
  `datetime.timezone` for `TZ`.  They're written as `1996-04-15`,
  `2026-12-02T03:04:05Z` and `-05:00` in vCard 2.1 and 3.0, and as
  `19960415`, `20261202T030405Z` and `TZ;VALUE=utc-offset:-0500` in 4.0;
  the value set stays as it was.  A `zoneinfo.ZoneInfo` for `TZ` is
  written as its name, as RFC 6350 recommends: `TZ:America/New_York` in
  4.0, `TZ;VALUE=text:America/New_York` in 3.0 (2.1's `TZ` is an offset
  only).  A `datetime` used to be written as
  `2026-12-02 03:04:05+00:00`, and a `timedelta` as `-1 day, 19:00:00`
  (or, in 4.0, raised `AttributeError`).  A value the property can't
  hold, such as a 4.0 `REV` given a `date`, raises `VObjectError`.
* A URI written with text escapes, such as `URL:http\://x/a\,b` or the
  `PHOTO:data:image/png\;base64\,...` that earlier vobject releases wrote
  in vCard 4.0 cards, is read without them (a backslash can't be part of
  a URI) and written correctly, in vCard 3.0 and 4.0.
* `N` and `ADR` keep all their components, in every vCard version,
  instead of silently dropping any past the 5th and 7th.
  * `Name` has RFC 9554's `secondary_surname` and `generation`, and
    `Address` its `room`, `apartment`, `floor`, `street_number`,
    `street_name`, `building`, `block`, `subdistrict`, `district`,
    `landmark` and `direction` (keyword arguments; existing positional
    arguments are unchanged).  Without any of them, `N` and `ADR` are
    written with 5 and 7 components, as before.
  * Components beyond those the version allows (more than 5 or 7 in 2.1
    and 3.0, more than 7 or 18 in 4.0) are kept in `extra`.  Writing
    leaves them out, logging a warning, unless both `conform` and
    `validate` are false; reading with `validate=True` raises
    `ValidateError`, as does an `N` or `ADR` in 4.0 whose count is
    between RFC 6350's and RFC 9554's.  This is mostly of interest for
    Google Contacts' vCard 3.0 exports, whose `ADR` has the whole address,
    formatted, as an 8th component.  Empty components at the end, as in
    `N:Doe;John;;;;`, hold nothing and are dropped.
* An `ORG` whose value is set to a string, as in `card.org.value = "Acme"`,
  is written as `ORG:Acme`, not split into its letters (`ORG:A;c;m;e`).
* `repr()` of an `Address` shows the address, not `<Address: {self}>`.
* `Component.remove()` removes the line it's given, not the first one equal
  to it.  Lines that differ only in their group are equal, so removing
  `item2.X-ABLabel` could remove `item1.X-ABLabel` instead.
* RFC 6868 parameter value escapes in iCalendar and vCard 4.0: `^n` is
  a line break, `^'` a double quote and `^^` a `^`, so
  `ATTENDEE;CN=George Herman ^'Babe^' Ruth` reads `CN` as
  `George Herman "Babe" Ruth`.  Parameter values with double quotes or
  line breaks can now be written there, and a `^` is written as `^^`.
  vCard 2.1 and 3.0 are unchanged: `^` is an ordinary character.
* A line break in a parameter value raises `VObjectError` where it can't
  be written (vCard 2.1 and 3.0), instead of being written as it is and
  breaking the card.
* `ORG` components are single text values, as in every vCard version: a
  comma in a component is part of the text, so `ORG:Acme, Inc;Sales`
  reads as `["Acme, Inc", "Sales"]` and can be serialized, instead of
  giving a nested list that raised `NativeError` (written by vCard 2.1,
  which doesn't escape commas, and by many 3.0 producers).  A component
  given as a list is joined with commas when written.
* vCard 2.1 `N` and `ADR` components are single text values too (only
  3.0 and 4.0 have comma-separated lists there), so `N:Smith, Jr;John`
  reads with the family name `"Smith, Jr"`.
* New `serialize_to_bytes()` writes each property's value in its own
  `CHARSET`, so vCard 2.1 8BIT values in ISO-8859-1 or Shift_JIS, and
  cards that mix charsets, are written correctly (#84).
  * It returns `bytes`, or appends to a `bytearray`, or writes to a binary
    stream, given as `buf`.  `serialize(buf=...)` also accepts a binary
    stream or a `bytearray`, rather than raising `TypeError` for folded or
    quoted-printable lines.
  * Lines are folded at 75 octets of the charset they're written in,
    never splitting a multi-byte character.
  * A value its `CHARSET` can't encode raises `VObjectError`.
  * The new `serialize_to_str()` always returns `str`.  `serialize()`
    still returns `str`, which is meant to be encoded as UTF-8; it may
    return `bytes` in 2.0.
* The new `charset=` argument of `readOne()`, `readComponents()` and
  `serialize_to_bytes()` gives the whole object's charset, as in a MIME
  `Content-Type`: it's used for vCard 3.0 cards, and for vCard 2.1 values
  without their own `CHARSET`.  It must be ASCII-compatible.  vCard 4.0
  and iCalendar are always UTF-8: there it's ignored, or raises
  `ValueError` with `validate=True`.
* vCard 3.0 has no per-property `CHARSET` parameter (RFC 2426 removed
  vCard 2.1's).  `serialize()` now leaves it out and writes the value in
  the object's charset, and `validate()` reports it.  With
  `conform=False, validate=False` it's written as it is.
* `validate()` reports a non-ASCII parameter value in a vCard 2.1 card,
  which 2.1 doesn't allow.
* `readOne()` and `readComponents()` accept `bytes`, `bytearray` and binary
  streams (such as a file opened with `"rb"`), so each property's value is
  decoded with its own `CHARSET` (#70, #84).
  * vCard 2.1 `ENCODING=8BIT` values in charsets such as ISO-8859-1 or
    Shift_JIS, and several charsets in one card, are read correctly.
  * A value without a usable `CHARSET` is read as UTF-8 if it is valid,
    else with hints from the producer (Outlook: cp1252; Apple Address
    Book: Mac Roman), then cp1252, and latin-1 as a last resort.  The new
    `fallback_charsets` argument (a list, or a function taking the
    component) replaces the hints and cp1252.
  * A byte order mark is handled: UTF-8 is dropped, and UTF-16 or UTF-32
    input is decoded with it.
  * A UTF-8 byte order mark at the start of `str` input is dropped too, as
    it is for bytes.
  * A `CHARSET` that is unknown, or can't decode the value, now falls back
    with a warning instead of raising `ParseError`; with `validate=True`
    it still raises.
  * `str` input is read as before: values without a transfer encoding are
    already text, so their `CHARSET` isn't applied.
* Quoted-printable soft line breaks (a line ending in `=`) are joined by
  default, so vCard 2.1 cards with long quoted-printable values can be read
  without `allowQP=True` (#70).  `allowQP` is still accepted, but ignored.
  * A soft break is only joined for a property whose parameters declare
    quoted-printable (`ENCODING=QUOTED-PRINTABLE`, or a bare
    `QUOTED-PRINTABLE`), not whenever "quoted-printable" appears in the
    line, and spaces or tabs after the `=` are allowed (RFC 2045).
  * Lines are now read the same way in every case.  Reading is about three
    times faster, and line numbers after blank lines are reported
    correctly when `allowQP=True` was used.
* Parsing quoted-printable values folded over many soft line breaks with
  `allowQP=True` is now linear rather than quadratic in the number of
  folded lines (#158).  Input whose first line is only whitespace no
  longer raises `IndexError`.
* Fix values that NorfairKing/ical's interoperability tests found were
  changed or refused.
  * A TZID parameter whose time zone isn't found no longer makes
    `serialize()` raise `ValidateError`, as it did unless it was on a
    property like DTSTART.  No VTIMEZONE is written for it.
  * A VJOURNAL may have more than one DESCRIPTION.
  * An empty last value in `CATEGORIES`, `RESOURCES`, `NICKNAME` or
    `REQUEST-STATUS` is kept: `CATEGORIES:a,` is read as `["a", ""]`.
    Empty units at the end of an `ORG` are still dropped, now all of them:
    `ORG:Acme;;` is read as `["Acme"]`.
  * A comma in the address of a VALARM's ATTENDEE is no longer written
    with a backslash.
* A `PROFILE` in any case, such as `PROFILE:vCard`, is accepted in a vCard, as
  RFC 2426 says.  Reading raised `VObjectError` unless it was
  `PROFILE:VCARD`.
* An empty-valued parameter (like 'CN=;') is now preserved, rather
  than being converted to a 2.1-style singleton param.  Special
  handling for TZID is removed, and an empty ENCODING is treated as no
  encoding (an left out by a conforming serialization) (#225)
* Security: a small VTIMEZONE could use unbounded time and memory, with an
  RRULE describing an enormous number of time zone changes, such as
  `FREQ=SECONDLY`.  VTIMEZONEs are now read by vobject itself instead of by
  dateutil, and finding an offset no longer steps through every change since
  DTSTART.
  * An observance's RRULE has to be yearly, with at most one onset in a year
    (as time zones use).  Other rules, and ones that never match or can miss
    more than 40 times in a row, raise `ParseError`, as do more than 1000 rules
    in one VTIMEZONE.  The years they cover aren't limited.  `BYMONTHDAY=0`,
    which isn't valid but is found in real calendars, is read as the month's
    first day.
  * The tzinfo is now a `vobject.vtimezone.VTimezoneInfo`, not a private
    dateutil class.
  * Converting from UTC uses each observance's TZOFFSETFROM.  dateutil could
    give a time an hour out near changes that aren't between standard and
    daylight time.
* The exceptions are defined in `vobject.errors`, and are more specific.
  They're also in `vobject` itself, as in `except vobject.ParseError`.
  Importing them from `vobject.base` still works, and so does catching
  `ParseError` or `VObjectError`.
  * `InvalidValueError`, a `ParseError`, is for one property's value that can't
    be read, and `UnsupportedError`, also a `ParseError`, for data that vobject
    refuses, such as a VTIMEZONE with a `FREQ=SECONDLY` rule.
  * `SerializationError` is for an object that can't be written.
    `NativeValueError`, for a Python value that can't be, is one of these.
  * `RecurrenceError` is for a recurrence rule that `getrruleset()` refuses.
    It's also a `ValueError`.
  * `ValidateError` is now called `ValidationError`, and `NativeError` is called
    `NativeValueError`.  The old names still work, but are deprecated.
  * Each has a `code` for its kind of problem, such as `invalid-date`, and the
    `property_name`, if they're known.  `vobject.errors` lists the codes.
  * Messages say which value is wrong, instead of `In transformToNative,
    unhandled exception`, and give the line number of a problem in a VTIMEZONE.
    The original exception is the new one's `__cause__`.
  * Errors that used to be of other types are now one of these: `getrruleset()`
    raises `RecurrenceError` for any RRULE, EXRULE, RDATE or EXDATE it can't
    expand, and writing a value of an unsuitable Python type, such as
    `card.note.value = 5`, raises `NativeValueError`.  Writing an empty VTIMEZONE
    raises `ValidationError`, not `AttributeError`.
  * A property with a group where it can't have one, such as `item1.SUMMARY` in
    a VEVENT, raises `ValidationError`, and `validate()` returns False for it
    unless `raiseException` is set.
  * A missing or repeated property, and a wrong `PROFILE`, have a line number.
  * Mistakes in the calling code raise `TypeError` or `AttributeError` instead of
    `VObjectError`: setting `x_paramlist` or `x_list` to something that isn't a
    list, deleting the `_paramlist` of a parameter without a value, and
    instantiating a `Behavior`.
* `validate()` can be called without arguments on a VEVENT, VTODO, VTIMEZONE,
  VALARM, VAVAILABILITY or AVAILABLE, instead of raising `TypeError`.
* `getrruleset()` raises `RecurrenceError` for a rule with an `INTERVAL`
  below 1, or whose `BYMONTH` and `BYMONTHDAY` never occur, such as
  30 February.  dateutil could search for occurrences of these for seconds,
  or forever.  Expanding other rules can still take long, or never end (#133).
* iCalendar time zones (#154, #155):
  * A TZID with no matching VTIMEZONE is looked up with the standard
    library's `zoneinfo` instead of pytz, so such values get `ZoneInfo`
    time zones rather than pytz ones, and recurrences expand correctly
    across DST changes (they kept the first occurrence's UTC offset).
    The lookup ignores case (`america/chicago` works).
  * That lookup is no longer registered for the whole process, and each
    calendar's VTIMEZONEs apply to that calendar only.  Before, reading
    one event with a bare TZID, or one calendar's VTIMEZONE, changed how
    later calendars with the same TZID were read, ignoring their own
    VTIMEZONEs, until the process restarted (Kozea/Radicale#2413).
  * VTIMEZONEs generated from `zoneinfo` and dateutil time zones put DST
    transitions at the right hour, and a rule that has stopped is given
    its real last transition as its UNTIL.
  * vobject now depends on `tzdata`, so `zoneinfo` has the time zone
    database on systems without one (Windows, minimal containers).
* iCalendar DATE-TIME values keep their `TZID` when a regional time zone
  has a zero offset. The `Z` suffix is reserved for UTC and equivalent
  fixed-offset time zones. `tzinfo_eq()` compares time zones without sampling
  a range of years unless the caller requests one (#212, #221).
* Long values are folded a physical line at a time instead of one
  character at a time, so serializing a 10 MB base64 attachment takes
  about 0.1 s instead of 3 s (#114).  The output is unchanged.
* Generated calendar UIDs are now random UUIDs (RFC 7986 section 5.3), which
  avoids disclosing the hostname in exported calendars (#232)
* A malformed property header, such as one ending in an empty parameter
  (`X;A=b,c;A=b,c;...;:value`), no longer takes exponential time to reject:
  an 88-byte line took over five seconds, so untrusted input could hang a
  reader.  The parameter pattern now matches each line in one way only;
  it accepts exactly the same lines as before (#149, reported with an
  analysis and a fix by Brian Willows).
* A DATE-TIME with a leap second, such as `DTSTART:20161231T235960Z`, is
  read as second 59, as RFC 5545 section 3.3.12 recommends, instead of
  failing to parse and being read as an all-day DATE.  (The same change
  was in #222, by besendorf, for strict mode only.)
* New `vobject` command, with subcommands: `vobject diff` and `vobject tz`
  are the `ics_diff` and `change_tz` scripts, whose old names still work.
  `python -m vobject` does the same.  The subcommands read files or
  standard input, each holding any number of objects, and write to standard
  output, `-o FILE` or (`vobject tz`) `--in-place`; files are replaced
  atomically.  `--strict` reads with `validate=True`.  Errors and warnings
  go to standard error (`-q` hides warnings, `-v` reports progress), and
  the exit status is 2 for an error; `vobject diff` exits with 1 when the
  files differ.  `vobject tz ZONE [FILE ...]` takes the time zone first.  The scripts' code is now in
  `vobject.cli`; `vobject.ics_diff` and `vobject.change_tz` can still be
  imported.  Library users are unaffected: `import vobject` doesn't load it.
  The old names are deprecated: the `ics_diff` and `change_tz` commands say
  so on stderr, and importing `vobject.ics_diff` or `vobject.change_tz`
  raises `VObjectDeprecationWarning` when deprecation warnings are on.
* `vobject diff` (and `ics_diff`) is rewritten, and its results are not
  compatible with 0.9:
  * It compares vCards of any version, vCalendar 1.0, every iCalendar
    component and the calendar's own properties, not only VEVENT and VTODO,
    and every object in the files, not only the first.  What it left out was
    taken to match.  A vCard and a calendar can't be compared: exit status 2.
  * Events are matched by `UID` and `RECURRENCE-ID`, so an event with a new
    `SEQUENCE` is one changed event, not one removed and one added.  Alarms
    and repeated properties, such as `ATTENDEE`, are matched by content, not
    by order.
  * What is only in the second file is always reported (#290), and no longer
    fails with `ValueError` for a subcomponent such as a `VALARM`.
  * `VERSION`, `PRODID`, `DTSTAMP`, order and vCard group names are only
    compared with `--exact`.  `--ignore NAME` leaves out a property.
  * `diff()` returns a list of `Change` objects (`kind`, `path`, `name`,
    `old` and `new`) instead of pairs of components.  `format_changes()`
    turns them into text, and replaces `prettyDiff()`.  `getSortKey()`,
    `sortByUID()`, `deleteExtraneous()` and `get_arguments()` are gone from
    `vobject.ics_diff`.
* Deprecation warnings for vobject's old names are off by default in 1.0.
  Turn them on with `vobject.deprecation_warnings(True)`, or with the
  environment variable `VOBJECT_DEPRECATION_WARNINGS=1`, to find code that
  needs updating.  They're `VObjectDeprecationWarning`, a subclass of
  `DeprecationWarning`.
* New `vobject anonymize` replaces the personal details in vCard files with
  random text of the same shape, keeping their structure, character sets and
  line lengths, so they can be shared as test samples.
* Every value of a multi-value RDATE in a VTIMEZONE's STANDARD or DAYLIGHT
  observance is now a transition.  These RDATEs were read as text, so only
  the first value was kept (0.9.10 and earlier), or, since unescaped commas
  stopped splitting text values (#128), the whole line failed to parse.
* A text value ending in a lone backslash, such as `SUMMARY:C:\`, keeps
  the backslash instead of being read as `C:\eof`.
* vCard dates before the year 1000 set from code, such as
  `BDAY` = `date(999, 5, 6)`, are written as `09990506` instead of failing
  with `ValueError` on Python 3.13 and earlier, whose `strftime("%Y")`
  doesn't zero-pad the year on Linux.
* VTIMEZONEs generated from a time zone now include changes of UTC offset
  that aren't DST transitions, such as Moscow's move to +04 in 2011 and
  Almaty's to +05 in 2024.  They were left out, so for up to a year after
  such a change, times were read back with the old offset.
* VTIMEZONEs generated from a time zone now include every transition of a
  year with more than two, with one in December, or in which both DST and
  standard time changed.  Some were left out, so times were read back with
  a wrong offset, for example an hour off in Morocco from September 2026
  (tzdata 2026f) to February 2027 and for part of every year from 2012 to
  2019, in Egypt in 2010 and 2014, and in Paraguay in late 2024.
* VTIMEZONEs generated from a time zone whose last DST change was on the
  fifth weekday of a month, such as Asia/Jerusalem's on 2030-03-29, now
  repeat it on the month's last weekday every year (`BYDAY=-1FR`).  It was
  written as `BYDAY=5FR`, which most years don't have, so events after 2030
  could be an hour off all summer.
* Reading iCalendar with `validate=True` now rejects malformed DATE and
  DATE-TIME values, such as wrong separators, trailing characters,
  impossible dates (`20250230`) and the year 0, in each value of a
  multi-value RDATE or EXDATE and at both ends of a PERIOD too.  They used
  to be accepted, or misread.  Reading without validation is unchanged
  (#213, #222).
* An empty RDATE or EXDATE (`EXDATE:`) no longer makes `getrruleset()`
  raise `IndexError`: it's ignored.  Reading with `validate=True` still
  rejects it.  Reported by besendorf.
* Writing a component, property, group or parameter whose name was set
  from code and contains anything but letters, digits, `-` or `_` now
  raises `VObjectError` naming it, instead of writing it as it is.  A
  name containing a line break could add lines to the output.  Names
  read from a file are unaffected.  Reported by besendorf.
* `stringToDurations` reads a comma-separated list of durations, such as
  `PT1H,PT2H`, instead of failing with `TypeError` (#285).
* `change_tz`: with `-u`/`--only-utc` (`utc_only=True`), every date-time
  that would be written with a `Z` is converted, including those in
  `datetime.timezone.utc`, pytz's `utc` and `ZoneInfo("Etc/UTC")`, and
  those read with `TZID=Etc/UTC`.  Only dateutil's `tzutc()`
  was recognized, so such events were left unchanged.
* A TZID is no longer written on a value it can't apply to.  Values read
  with `TZID=Etc/UTC` or `TZID=UTC`, or changed to UTC in code, were written
  as `DTSTART;TZID=Etc/UTC:20260201T100000Z`; they're now written without
  the TZID, as RFC 5545 requires.  Values changed to a date lose it too.
  An RDATE or EXDATE changed to another time zone gets that zone's
  VTIMEZONE.
* `change_tz` with an unknown time zone name, such as a misspelled
  `Europe/Berln`, now exits with an error.  It used to convert the events
  to the computer's local time zone.
* Dates in EXDATE and RDATE are read without `VALUE=DATE`, as in
  `EXDATE:20260202`, instead of raising `ParseError`.  DTSTART and the other
  single dates already were.  `validate=True` still rejects them.
* With `ignoreUnreadable=True`, the text of a skipped line is no longer
  logged at ERROR level, as it may be personal data.  Only the line number
  is; the text, cut to 100 characters, is logged at DEBUG (#265).
* Durations with hours and seconds but no minutes are written with `0M`,
  as RFC 5545 requires: `PT1H0M5S` instead of `PT1H5S`.


vobject 0.9.10 released
--
29 November 2026

To install, use `pip install vobject`.
_dateutil_, _pytz_ and _six_ are required.
Python 2.7 or higher is required.

* Security: limit the nesting of BEGIN/END blocks (default 100,
  set with `readComponents(..., max_nesting=N)`), so deeply nested input
  raises `ParseError` rather than crashing.
* Support RDATE values with `VALUE=PERIOD`, including expanding them in
  `getrruleset()` (#130).
* Use the `key` of `zoneinfo` timezones as the TZID, rather than the
  ambiguous abbreviation (e.g. IST) (#117).
* Allow a VTIMEZONE with no STANDARD or DAYLIGHT observances, as written
  by some clients, rather than failing to parse the whole calendar (#150).
* Include singleton parameters in `repr()`, `str()`, `prettyPrint()`,
  attribute access and serialization (#126).
* Fix parsing of folded quoted-printable lines that serialize to
  whitespace-only lines (#123).
* Fix line numbers reported in parse errors, and parse a final line with
  no line terminator correctly (#142).
* Fix `NameError` for `newFromBehavior` (#77).
* Give `TimezoneComponent.prettyPrint()` the same default arguments as
  the base class (#67).
* Improve the log message for an unknown timezone (#118).
* Packaging: fix an import error for `VERSION` in some source builds
  (#121), include the `*.vcf` test files in the sdist, and rename the
  license file so it's recognized (#127).

vobject 0.9.9 released
--
16 December 2024

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Added product version to PRODID tag in iCalendar headers
* Added support for GEO tags in vCards

vobject 0.9.8 released
--
2 October 2024

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Accumulated bug fixes

vobject 0.9.7 released
--
24 February 2024

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* New repository: https://github.com/py-vobject/vobject
* New website: https://py-object.github.io
* New maintainers
* Cosmetic release, switching to new maintenance organization.
  * This release is functionally identical to 0.9.6.1.

vobject 0.9.6 released
--
7 July 2018

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Correctly order calendar properties before calendar components
* Correctly serialize timestamp values (i.e. `REV`)
* Pass correct formatting string to logger
* RRULE: Fix floating UNTIL with dateutil > 2.6.1
* Encode params if necessary in serialization
* Ignore escaped semi-colons in UNTIL value
* RRULE: Fix VTODO without DTSTART
* Fixed regexp for VCF Version 2.1
* repr() changed for datetime.timedelta in python 3.7

vobject 0.9.5 released
--
29 June 2017

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Make `ics_diff.py` work with Python 3
* Huge changes to text encoding for Python 2/3 compatibility
* Autogenerate DTSTAMP if not provided
* Fix `getrruleset()` for Python 3 and in the case that `addRDate=True`
* Update vCard property validation to match specifications
* Handle offset-naive and offset-aware datetimes in recurrence rules
* Improved documentation for multi-value properties

vobject 0.9.4.1 released
--
22 January 2017

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Pickling/deepcopy hotfix

vobject 0.9.4 released
--
20 January 2017

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Improved PEP8 compliance
* Improved Python 3 compatibility
* Improved encoding/decoding
* Correct handling of _pytz_ timezones

vobject 0.9.3 released
--
26 August 2016

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Fixed use of doc in `setup.py` for -OO mode
* Added python3 compatibility for base64 encoding
* Fixed ORG fields with multiple components
* Handle _pytz_ timezones in iCalendar serialization
* Use logging instead of printing to stdout

vobject 0.9.2 released
--
13 March 2016

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is required.

* Better line folding for UTF-8 strings
* Convert unicode to UTF-8 to be _StringIO_ compatible

vobject 0.9.1 released
--
16 February 2016

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil_ and _six_ are required.
Python 2.7 or higher is now required.

* Removed lock on _dateutil_ version (>=2.4.0 now works)

vobject 0.9.0 released
--
3 February 2016

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil 2.4.0_ and _six_ are required.
Python 2.7 or higher is now required.

* Python 3 compatible
* Requires Python 2.7 or later (was Python 2.4)
* New dependency on _six_ for Python 2/Python 3 compatibility
* Updated version of _dateutil_ (2.4.0)
* More comprehensive unit tests available in `tests.py`
* Performance improvements in iteration
* Test files are included in PyPI download package

vobject 0.8.2 released
--
28 January 2016

To install, use `pip install vobject`, or download the archive and
untar, run `python setup.py install`. Tests can be run via `python
setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Removed unnecessary `ez_setup` call from `setup.py`
* Moved source code repository to GitHub
* New maintainer Sameen Karim

vobject 0.8.1c released (SVN revision 217)
--
27 February 2009

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 or later is required.

* Tweaked `change_tz.py` to keep it 2.4 compatible

vobject 0.8.1b released (SVN revision 216)
--
12 January 2009

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Change behavior when import a VCALENDAR or VCARD with an older or
  absent VERSION line, now the most recent behavior (i.e., VCARD 3.0
  and iCalendar, VCALENDAR 2.0) is used

vobject 0.8.0 released (SVN revision 213)
--
29 December 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Changed license to Apache 2.0 from Apache 1.1
* Fixed a major performance bug in backslash decoding large text bodies
* Added workaround for strange Apple Address Book parsing of vcard PHOTO,
  don't wrap PHOTO by default. To disable this behavior, set
  `vobject.vcard.wacky_apple_photo_serialize` to `False`.

vobject 0.7.1 released (SVN revision 208)
--
25 July 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
`_dateutil 1.1_` or later is required. Python 2.4 is also required.

* Add `change_tz` script for converting timezones in iCalendar files

vobject 0.7.0 released (SVN revision 206)
--
16 July 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Allow Outlook's technically illegal use of commas in TZIDs
* Added introspection help for IPython so tab completion works with
  vobject's custom __getattr__
* Made vobjects pickle-able
* Added tolerance for the escaped semi-colons in RRULEs a Ruby iCalendar
  library generates
* Fixed Bug 12245, setting an rrule from a dateutil instance missed
  BYMONTHDAY when the number used is negative

vobject 0.6.6 released (SVN revision 201)
--
30 May 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Fixed bug 12120, unicode TZIDs were failing to parse.

vobject 0.6.5 released (SVN revision 200)
--
28 May 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`. Tests can be run via `python setup.py test`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Fixed bug 9814, quoted-printable data wasn't being decoded into unicode,
  thanks to Ilpo NyyssÃ¶nen for the fix.
* Fixed bug 12008, silently translate buggy Lotus Notes names with
  underscores into dashes.

vobject 0.6.0 released (SVN revision 193)
--
21 February 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Added VAVAILABILITY support, thanks to the Calendar Server team.
* Improved unicode line folding.

vobject 0.5.0 released (SVN revision 189)
--
14 January 2008

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Updated to more recent `ez_setup`, vobject wasn't successfully installing.

vobject 0.4.9 released (SVN revision 187)
--
19 November 2007

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Tolerate invalid UNTIL values for recurring events
* Minor improvements to logging and tracebacks
* Fix serialization of zero-delta durations
* Treat different tzinfo classes that represent UTC as equal
* Added ORG behavior to vCard handling, native value for ORG is now a list.

vobject 0.4.8 released (SVN revision 180)
--
7 January 2007

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Fixed problem with the UNTIL time used when creating a dateutil rruleset.

vobject 0.4.7 released (SVN revision 172), hot on the heals of yesterday's 0.4.6
--
21 December 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Fixed a problem causing DATE valued RDATEs and EXDATEs to be ignored
  when interpreting recurrence rules
* And, from the short lived vobject 0.4.6, added an `ics_diff` module
  and an `ics_diff` command line script for comparing similar iCalendar
  files

vobject 0.4.6 released (SVN revision 171)
--
20 December 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Added an ics_diff module and an ics_diff command line script for
  comparing similar iCalendar files

vobject 0.4.5 released (SVN revision 168)
--
8 December 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Added ignoreUnreadable flag to readOne and readComponents
* Tolerate date-time or date fields incorrectly failing to set VALUE=DATE
  for date values
* Cause unrecognized lines to default to use a text behavior, so commas,
  carriage returns, and semi-colons are escaped properly in unrecognized
  lines

vobject 0.4.4 released (SVN revision 159)
--
9 October 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 1.1_ or later is required.
Python 2.4 is also required.

* Merged in Apple CalendarServer patches as of CalendarServer-r191
* Added copy and duplicate code to base module
* Improved recurring VTODO handling
* Save TZIDs when parsed and use them as back up TZIDs when serializing

vobject 0.4.3 released (SVN revision 157)
--
22 September 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Added support for PyTZ `tzinfo` classes.

vobject 0.4.2 released (SVN revision 153)
--
29 August 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Updated `ez_setup.py` to use the latest _setuptools_.

vobject 0.4.1 released (SVN revision 152)
--
4 August 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* When vobject encounters ASCII, it now tries UTF-8, then UTF-16 with
  either LE or BE byte orders, searching for BEGIN in the decoded string
  to determine if it's found an encoding match. `readOne` and
  `readComponents` will no longer work on arbitrary Versit style ASCII
  streams unless the optional `findBegin` flag is set to `False`

vobject 0.4.0 released (SVN revision 151)
--
2 August 2006

To install, use _easy_install_, or download the archive and untar, run
`python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Workarounds for common invalid files produced by Apple's iCal and AddressBook
* Added getChildValue convenience method
* Added experimental hCalendar serialization
* Handle DATE valued EXDATE and RRULEs better

vobject 0.3.0 released (SVN revision 129)
--
17 February 2006

To install, untar the archive, run `python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Changed API for accessing children and parameters, attributes now
  return the first child or parameter, not a list. See usage for examples
* Added support for groups, a vcard feature
* Added behavior for FREEBUSY lines
* Worked around problem with dateutil's treatment of experimental
  properties (bug 4978)
* Fixed bug 4992, problem with rruleset when addRDate is set

vobject 0.2.3 released (SVN revision 104)
--
9 January 2006

To install, untar the archive, run `python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

*
* Added VERSION line back into native iCalendar objects
* Added a first stab at a vcard module, parsing of vCard 3.0 files now
  gives structured values for N and ADR properties
* Fix bug in regular expression causing the '^' character to not parse

vobject 0.2.2 released (SVN revision 101)
--
4 November 2005

To install, untar the archive, run `python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Fixed problem with add('duration')
* Fixed serialization of EXDATEs which are dates or have floating timezone
* Fixed problem serializing timezones with no daylight savings time

vobject 0.2.0 released (SVN revision 97)
--
10 October 2005

To install, untar the archive, run `python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Added serialization of arbitrary tzinfo classes as VTIMEZONEs
* Removed unused methods
* Changed getLogicalLines to use regular expressions, dramatically
  speeding it up
* Changed rruleset behavior to use a property for rruleset

vobject 0.1.4 released (SVN revision 93)
--
30 September 2005

To install, untar the archive, run `python setup.py install`.
_dateutil 0.9_ or later is required.
Python 2.4 is also required.

* Changed parseLine to use regular expression instead of a state
  machine, reducing parse time dramatically

vobject 0.1.3 released (SVN revision 88)
--
1 July 2005

To install, untar the archive, run `python setup.py install`.
_dateutil 0.9_ or later is required.

* As of this release, Python 2.4 is required.
* Added license and acknowledgements.
* Fixed the fact that defaultSerialize wasn't escaping linefeeds
* Updated backslashEscape to encode CRLF's and bare CR's as linefeeds,
  which seems to be what RFC2445 requires

vobject 0.1.2 released (SVN revision 83)
--
24 March 2005

To install, untar the archive, run `python setup.py install`.
_dateutil_ is required.

* You'll need to apply this patch to be able to read certain VTIMEZONEs
  exported by Apple iCal, or if you happen to be in Europe!

  patch -R $PYTHONLIB/site-packages/dateutil/tz.py dateutil-0.5-tzoffset-bug.patch

* Fixed printing of non-ascii unicode.
* Fixed bug preventing content lines with empty contents from parsing.

vobject 0.1.1 released (SVN revision 82)
--
25 January 2005

To install, untar the archive, run `python setup.py install`.
`_dateutil_` is required.

* You'll need to apply this patch to be able to read certain VTIMEZONEs
  exported by Apple iCal, or if you happen to be in Europe!

  patch -R $PYTHONLIB/site-packages/dateutil/tz.py dateutil-0.5-tzoffset-bug.patch

* Various bug fixes involving recurrence.
* TRIGGER and VALARM behaviors set up.

vobject 0.1 released (SVN revision 70)
--
13 December 2004

* Parsing all iCalendar files should be working, please file a bug if
  you can't read one!
* Timezones can be set for datetimes, but currently they'll be converted
  to UTC for serializing, because VTIMEZONE serialization isn't yet
  working.
* RRULEs can be parsed, but when they're serialized, they'll be
  converted to a maximum of 500 RDATEs, because RRULE serialization
  isn't yet working.
* To parse unicode, see issue 4.
* Much more testing is needed, of course!
