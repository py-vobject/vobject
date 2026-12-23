"""
Anonymize vCard files, so they can be shared as test samples.

Every personal value is replaced with random text of the same shape, while
everything that matters for testing a vCard reader is kept: property
names, groups, parameter syntax, line endings, line folding, quoted-
printable soft line breaks, character sets and the exact length in bytes of
every line.

    vobject anonymize contacts.vcf > anonymized.vcf
    vobject anonymize --charset cp1252 --keep NOTE -o out.vcf in.vcf

How values are replaced:

- Each letter or digit becomes a random one of the same kind: same case,
  same script (Latin, Greek, Cyrillic, Han, kana, Hangul, ...), encoding to
  the same number of bytes in the property's character set.  Punctuation,
  spaces and backslash escapes are kept.
- Every occurrence is replaced independently: "Smith" in two cards (or in
  FN and N) becomes two different words, so the output can't be decoded by
  frequency analysis (the most common top-level domain being .com, say).
  --consistent replaces the same word the same way throughout a run, for
  the rare test that needs FN to match N; that output is much easier to
  decode, so don't share it publicly.
- UUIDs (e.g. in UID and MEMBER) become new random UUIDs, consistently, so
  a group's members still match their cards.  That reveals nothing, since
  the new UUIDs are random.
- Dates and date-times, in any property (BDAY, REV, CREATED, X-ABDATE, ...)
  become random valid ones in the same format; Apple's year 1604 ("no
  year") is kept.  GEO coordinates become random ones in range.
- URIs keep their scheme (tel:, mailto:, http:, ..., also with an escaped
  colon, http\\:); base64 data (PHOTO, LOGO, ...) becomes random base64 of
  the same length.
- VERSION, PRODID, KIND and other non-personal values are kept, as are
  structural parameters (TYPE, PREF, ENCODING, CHARSET, VALUE, ...).
  Free-text parameters (SORT-AS, LABEL, X-...) are replaced.  In
  CATEGORIES, Google Contacts' system groups (myContacts, starred) are
  kept; other categories are replaced.

What isn't hidden: the length of every word, its case and script, all
punctuation and formatting (so a phone number's or address's format can
hint at its country), and the kept values above (PRODID names the software
that wrote the file).  Someone who already knows a contact might match it
by these; nobody can read a name from them.

Randomness comes from the operating system (random.SystemRandom).  --seed
uses a repeatable generator instead, for tests; don't share a seed you used
for files you share.

A summary is written to stderr.  Check the output before sharing it.  This
command uses only the Python standard library, not vobject's parser: it's
meant for files vobject may not read correctly.
"""

import argparse
import codecs
import random
import re
import sys
import unicodedata
import uuid

# Properties whose values are kept as they are.
KEEP_PROPERTIES = {
    "BEGIN",
    "END",
    "VERSION",
    "PRODID",
    "PROFILE",
    "KIND",
    "CLASS",
    "LANG",
    "TZ",
    "X-ABSHOWAS",
    "X-ABADR",  # Apple: the address's country code
    "X-ADDRESSBOOKSERVER-KIND",  # Apple: individual or group
    "X-SHARED-PHOTO-DISPLAY-PREF",
    "X-IMAGETYPE",
}
# CATEGORIES values that aren't personal: Google Contacts' system groups.
KEEP_CATEGORIES = {"mycontacts", "starred"}
DATE_PROPERTIES = {"BDAY", "ANNIVERSARY", "DEATHDATE", "X-ANNIVERSARY"}
BINARY_PROPERTIES = {"PHOTO", "LOGO", "SOUND", "KEY"}

# Parameters whose values are kept; other parameters' values are replaced
# when they're free text (SORT-AS, LABEL, X-...).
KEEP_PARAMETERS = {
    "TYPE",
    "PREF",
    "ENCODING",
    "CHARSET",
    "VALUE",
    "LANGUAGE",
    "ALTID",
    "PID",
    "MEDIATYPE",
    "CALSCALE",
    "TZID",
    "CONTEXT",
    "INDEX",
    "LEVEL",
    "CC",
    "DERIVED",
    "X-APPLE-OMIT-YEAR",
    "X-SERVICE-TYPE",
}

QUOTED_PRINTABLE = b"QUOTED-PRINTABLE"
LINE_ENDING_RE = re.compile(rb"(\r\n|\r|\n)")
UUID_RE = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")
# The colon may be escaped (http\\://...), as Google Contacts writes URLs.
SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)\\?:")
# URI schemes kept as they are (others are replaced like any text, since
# "Note:" at the start of a value isn't a scheme).
SCHEMES = {
    "tel",
    "mailto",
    "http",
    "https",
    "ftp",
    "ldap",
    "urn",
    "uuid",
    "geo",
    "data",
    "cid",
    "sip",
    "sips",
    "xmpp",
    "im",
    "impp",
    "aim",
    "icq",
    "msn",
    "skype",
    "ymsgr",
    "irc",
    "facetime",
    "callto",
    "webcal",
    "file",
}
# A value that's a date and/or time, in any property (X-ABDATE, X-CREATED, ...).
DATE_VALUE_RE = re.compile(
    r"^(?:(?:\d{4}-?(?:0[1-9]|1[0-2])-?(?:0[1-9]|[12]\d|3[01])|--(?:0[1-9]|1[0-2])-?\d{2}|---\d{2})"
    r"(?:T\d{2}(?::?\d{2}(?::?\d{2}(?:[.,]\d+)?)?)?)?|T\d{2}(?::?\d{2}(?::?\d{2})?)?)"
    r"(?:Z|[+-]\d{2}(?::?\d{2})?)?$"
)
APPLE_NO_YEAR = "1604"  # Apple's year for a birthday without one
APPLE_LABEL_RE = re.compile(r"^_\$!<[A-Za-z]+>!\$_$")
BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

# Bytes kept exactly in a replacement character's encoding: those that are
# structure in a content line, so a replacement never adds or removes one
# (e.g. a Shift_JIS character whose second byte is "\").
STRUCTURAL_BYTES = frozenset(b'\\;,:"= \t\r\n')

# Ranges replacement characters are taken from, by the character's range.
RANGES = [
    (0x0030, 0x0039),  # ASCII digits
    (0x0041, 0x005A),  # ASCII upper case
    (0x0061, 0x007A),  # ASCII lower case
    (0x00C0, 0x00FF),  # Latin-1 letters
    (0x0100, 0x017F),  # Latin Extended-A
    (0x0180, 0x024F),  # Latin Extended-B
    (0x0386, 0x03CE),  # Greek
    (0x0400, 0x045F),  # Cyrillic
    (0x0590, 0x05FF),  # Hebrew
    (0x0600, 0x06FF),  # Arabic
    (0x0E00, 0x0E7F),  # Thai
    (0x1100, 0x11FF),  # Hangul Jamo
    (0x3040, 0x309F),  # Hiragana
    (0x30A0, 0x30FF),  # Katakana
    (0x4E00, 0x9FFF),  # CJK Unified Ideographs
    (0xAC00, 0xD7A3),  # Hangul syllables
    (0xFF10, 0xFF19),  # fullwidth digits
    (0xFF21, 0xFF3A),  # fullwidth upper case
    (0xFF41, 0xFF5A),  # fullwidth lower case
    (0xFF66, 0xFF9D),  # halfwidth katakana
]


def byte_signature(data):
    """The shape of an encoded character: structural bytes exactly, others by class."""
    shape = []
    for byte in data:
        if byte in STRUCTURAL_BYTES:
            shape.append(byte)
        elif 0x21 <= byte <= 0x7E:
            shape.append("ascii")
        elif byte >= 0x80:
            shape.append("high")
        else:
            shape.append("control")
    return tuple(shape)


class Anonymizer:
    """Replaces values, each occurrence independently unless consistent is set."""

    def __init__(self, seed=None, keep=(), default_charset="utf-8", consistent=False):
        self.random = random.SystemRandom() if seed is None else random.Random(seed)
        self.consistent = consistent
        self.keep = {name.upper() for name in keep}
        self.default_charset = default_charset
        self.words = {}
        self.uuids = {}
        self.pools = {}
        self.report = {"replaced": {}, "kept": {}, "undecodable": 0, "unreplaceable": 0, "warnings": []}

    # ------------------------------------------------------------ characters

    def pool(self, char, charset):
        """Characters that can replace char: same category and range, same encoded shape."""
        category = unicodedata.category(char)
        if category[0] not in "LN":
            return None
        code = ord(char)
        span = next(((low, high) for low, high in RANGES if low <= code <= high), (code & ~0xFF, code | 0xFF))
        try:
            shape = byte_signature(char.encode(charset))
        except (UnicodeEncodeError, LookupError):
            return None
        key = (span, category, charset, shape)
        if key not in self.pools:
            candidates = []
            for other in range(span[0], span[1] + 1):
                candidate = chr(other)
                if unicodedata.category(candidate) != category:
                    continue
                try:
                    encoded = candidate.encode(charset)
                except UnicodeEncodeError:
                    continue
                if byte_signature(encoded) == shape:
                    candidates.append(candidate)
            self.pools[key] = candidates
        return self.pools[key]

    def wider_pool(self, char, charset):
        """
        Characters of the same category and encoded shape from any of the
        ranges, for when char's own range has none but char itself (e.g. the
        only katakana whose Shift_JIS second byte is "\\").
        """
        try:
            shape = byte_signature(char.encode(charset))
        except (UnicodeEncodeError, LookupError):
            return None
        category = unicodedata.category(char)
        key = ("any", category, charset, shape)
        if key not in self.pools:
            candidates = []
            for low, high in RANGES:
                for other in range(low, high + 1):
                    candidate = chr(other)
                    if unicodedata.category(candidate) != category:
                        continue
                    try:
                        encoded = candidate.encode(charset)
                    except UnicodeEncodeError:
                        continue
                    if byte_signature(encoded) == shape:
                        candidates.append(candidate)
            self.pools[key] = candidates
        return self.pools[key]

    def replace_char(self, char, charset):
        if 0xDC80 <= ord(char) <= 0xDCFF:  # an undecodable byte (surrogateescape)
            self.report["undecodable"] += 1
            return chr(0xDC80 + self.random.randrange(0x80))
        candidates = self.pool(char, charset)
        if candidates is not None and not [c for c in candidates if c != char]:
            candidates = self.wider_pool(char, charset)
        if not candidates:
            if unicodedata.category(char)[0] in "LN":
                self.report["unreplaceable"] += 1
            return char
        others = [c for c in candidates if c != char]
        # Choose among the others directly: redrawing on a match would make
        # the number of draws depend on the original character.
        return self.random.choice(others) if others else candidates[0]

    def replace_word(self, word, charset):
        if not self.consistent:
            return "".join(self.replace_char(char, charset) for char in word)
        key = (word, charset)
        if key not in self.words:
            self.words[key] = "".join(self.replace_char(char, charset) for char in word)
        return self.words[key]

    def replace_text(self, text, charset, escapes=True, carets=False):
        """Replace the letters and digits in text, keeping everything else.

        With carets, RFC 6868's parameter value escapes (^n, ^' and ^^)
        are kept whole, like backslash escapes.
        """
        out = []
        word = []
        i = 0
        while i < len(text):
            char = text[i]
            if escapes and char == "\\" and i + 1 < len(text):
                out.append(self.replace_word("".join(word), charset))
                word = []
                out.append(text[i : i + 2])  # a backslash escape is structure
                i += 2
                continue
            if carets and char == "^" and text[i + 1 : i + 2] in ("n", "N", "'", "^"):
                out.append(self.replace_word("".join(word), charset))
                word = []
                out.append(text[i : i + 2])  # an RFC 6868 escape is structure
                i += 2
                continue
            if unicodedata.category(char)[0] in "LN" or 0xDC80 <= ord(char) <= 0xDCFF:
                word.append(char)
            else:
                out.append(self.replace_word("".join(word), charset))
                word = []
                out.append(char)
            i += 1
        out.append(self.replace_word("".join(word), charset))
        return "".join(out)

    def replace_uuids_and_text(self, text, charset, keep_scheme=False):
        """Map UUIDs consistently, keep a URI scheme if asked, and replace the rest."""
        prefix = ""
        if keep_scheme:
            match = SCHEME_RE.match(text)
            if match and match.group(1).lower() in SCHEMES:
                prefix, text = match.group(0), text[match.end() :]
                if match.group(1).lower() == "geo":
                    return prefix + self.replace_geo(text)
                if match.group(1).lower() == "urn":  # keep the namespace too: urn:uuid:
                    namespace = re.match(r"[A-Za-z0-9-]+\\?:", text)
                    if namespace:
                        prefix, text = prefix + namespace.group(0), text[namespace.end() :]
        out = []
        last = 0
        for match in UUID_RE.finditer(text):
            out.append(self.replace_text(text[last : match.start()], charset))
            original = match.group(0)
            if original.lower() not in self.uuids:
                self.uuids[original.lower()] = str(uuid.UUID(int=self.random.getrandbits(128), version=4))
            new = self.uuids[original.lower()]
            out.append(new.upper() if original.isupper() else new)
            last = match.end()
        out.append(self.replace_text(text[last:], charset))
        return prefix + "".join(out)

    # ------------------------------------------------------- typed values

    def replace_date(self, text):
        """A random valid date and/or time, in the same format."""
        match = re.match(r"^([0-9-]*)(T[0-9:]*)?(.*)$", text, re.DOTALL)
        date, time, rest = match.group(1), match.group(2) or "", match.group(3)
        year = APPLE_NO_YEAR if date.startswith(APPLE_NO_YEAR) else f"{self.random.randint(1940, 2025):04d}"
        month = f"{self.random.randint(1, 12):02d}"
        day = f"{self.random.randint(1, 28):02d}"
        if date.startswith("---"):
            fields = [day]
        elif date.startswith("--"):
            fields = [month, day]
        else:
            fields = [year, month, day]
        digits = "".join(fields)
        new_date, used = [], 0
        for part in re.split(r"(\d+)", date):
            if part.isdigit():
                new_date.append(digits[used : used + len(part)].ljust(len(part), "0"))
                used += len(part)
            else:
                new_date.append(part)
        hour, minute, second = self.random.randint(0, 23), self.random.randint(0, 59), self.random.randint(0, 59)
        clock = f"{hour:02d}{minute:02d}{second:02d}"
        new_time, used = [], 0
        for part in re.split(r"(\d+)", time):
            if part.isdigit():
                new_time.append(clock[used : used + len(part)].ljust(len(part), "0"))
                used += len(part)
            else:
                new_time.append(part)
        return "".join(new_date) + "".join(new_time) + rest

    def replace_geo(self, text):
        """Random coordinates in range, keeping each number's digits and sign."""
        limits = iter([90, 180])

        def number(match):
            limit = next(limits, 180)
            sign, whole, point, fraction = match.groups()
            while True:
                new_whole = "".join(self.random.choice("0123456789") for _ in whole)
                if int(new_whole) < limit:
                    break
            new_fraction = "".join(self.random.choice("0123456789") for _ in fraction)
            return sign + new_whole + point + new_fraction

        return re.sub(r"(-?)(\d+)(\.?)(\d*)", number, text)

    def replace_base64(self, text):
        return "".join(self.random.choice(BASE64_ALPHABET) if c in BASE64_ALPHABET else c for c in text)

    # ------------------------------------------------------------- headers

    def replace_header(self, header):
        """Keep the name, group and parameter syntax; replace free-text parameter values."""
        parts = split_unquoted(header, ";")
        out = [parts[0]]
        for param in parts[1:]:
            name, equals, values = param.partition("=")
            upper = name.strip().upper()
            if not equals:  # a bare (vCard 2.1) parameter
                out.append(param)
            elif upper == "TYPE":  # standard types kept; x- types replaced
                types = split_unquoted(values, ",")
                out.append(name + "=" + ",".join(self._type(value) for value in types))
            elif upper in KEEP_PARAMETERS:
                out.append(param)
            else:
                out.append(name + "=" + self.replace_text(values, "utf-8", carets=True))
        return ";".join(out)

    def _type(self, value):
        """A TYPE value: standard ones kept; in an x- one, the part after "x-" replaced."""
        if not value.strip('"').lower().startswith("x-"):
            return value
        start = value.lower().index("x-") + 2
        return value[:start] + self.replace_text(value[start:], "utf-8", escapes=False)

    # -------------------------------------------------------------- values

    def replace_value(self, name, params, text, charset):  # pylint: disable=too-many-return-statements
        """The replacement for one property's (decoded) value."""
        if APPLE_LABEL_RE.match(text):  # Apple's built-in labels, e.g. _$!<Mobile>!$_
            return text
        is_text = params.get("VALUE", "").lower() == "text"
        if (name in DATE_PROPERTIES and not is_text) or DATE_VALUE_RE.match(text):
            return self.replace_date(text)
        if name == "GEO":
            return self.replace_geo(text)
        if name == "GENDER":
            sex, semicolon, identity = text.partition(";")
            return sex + semicolon + self.replace_text(identity, charset)
        if name == "CATEGORIES":  # keep Google's system groups; replace the rest
            return ",".join(
                category if category.lower() in KEEP_CATEGORIES else self.replace_text(category, charset)
                for category in re.split(r"(?<!\\),", text)
            )
        if name == "CLIENTPIDMAP":
            number, semicolon, uri = text.partition(";")
            return number + semicolon + self.replace_uuids_and_text(uri, charset, keep_scheme=True)
        new = self.replace_uuids_and_text(text, charset, keep_scheme=True)
        if name == "TEL":  # a country code doesn't start with 0
            new = re.sub(r"(?<=\+)0", lambda _: self.random.choice("123456789"), new)
        return new


def split_unquoted(text, separator):
    """Split text on separator outside double quotes."""
    parts, current, quoted = [], [], False
    for char in text:
        if char == '"':
            quoted = not quoted
        if char == separator and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts


def header_end(data):
    """The index of the first ":" outside double quotes, or -1."""
    quoted = False
    for i, byte in enumerate(data):
        if byte == 0x22:
            quoted = not quoted
        elif byte == 0x3A and not quoted:
            return i
    return -1


def parse_params(header):
    """{NAME: value} and bare parameters (as NAME: "") from a header string."""
    params = {}
    for param in split_unquoted(header, ";")[1:]:
        name, _, value = param.partition("=")
        params[name.strip().upper()] = value.strip('"')
    return params


def physical_lines(data):
    pieces = LINE_ENDING_RE.split(data)
    for i in range(0, len(pieces), 2):
        ending = pieces[i + 1] if i + 1 < len(pieces) else b""
        if pieces[i] or ending:
            yield pieces[i], ending


def logical_lines(data):
    """
    Yield each logical line as a list of physical segments (prefix, content,
    ending): the prefix is a fold's leading space or tab, or b"" for the first
    line or a quoted-printable soft break's continuation.
    """
    current = []
    for line, ending in physical_lines(data):
        content = b"".join(c for _, c, _ in current)
        end = header_end(content)
        header = content[:end] if end >= 0 else content
        soft_break = current and QUOTED_PRINTABLE in header.upper() and current[-1][1].rstrip(b" \t").endswith(b"=")
        if current and line[:1] in (b" ", b"\t"):
            current.append((line[:1], line[1:], ending))
        elif soft_break:
            current.append((b"", line, ending))
        else:
            if current:
                yield current
            current = [(b"", line, ending)]
    if current:
        yield current


def codec_name(charset):
    try:
        return codecs.lookup(charset).name
    except LookupError:
        return None


class Tokens:
    """A quoted-printable value's encoded bytes, editable through its decoded bytes."""

    def __init__(self, value, segment_ends):
        self.value = bytearray(value)
        self.places = []  # (index in value, written as "=XX")
        ends = sorted(segment_ends)
        i = 0
        while i < len(value):
            end = next((e for e in ends if e > i), len(value))
            if value[i : i + 1] == b"=" and not value[i + 1 : end].strip(b" \t"):
                i = end  # a soft line break: "=" (and any spaces) at the end of a physical line
            elif value[i : i + 1] == b"=" and re.match(rb"[0-9A-Fa-f]{2}$", value[i + 1 : i + 3]) and i + 3 <= end:
                self.places.append((i, True))
                i += 3
            else:
                self.places.append((i, False))
                i += 1

    def decoded(self):
        return bytes(int(self.value[i + 1 : i + 3], 16) if hexed else self.value[i] for i, hexed in self.places)

    def replace(self, new):
        for (i, hexed), byte in zip(self.places, new):
            if hexed:
                lower = self.value[i + 1 : i + 3].decode("ascii") != self.value[i + 1 : i + 3].decode("ascii").upper()
                self.value[i + 1 : i + 3] = (("%02x" if lower else "%02X") % byte).encode("ascii")
            else:
                self.value[i] = byte
        return bytes(self.value)


def anonymize_logical_line(segments, anonymizer):
    """Return the logical line's segments with personal values replaced, same lengths."""
    content = b"".join(c for _, c, _ in segments)
    end = header_end(content)
    if end < 0:
        return segments
    header_bytes, value = content[:end], content[end + 1 :]
    header = header_bytes.decode("utf-8", "surrogateescape")
    name = split_unquoted(header, ";")[0].rpartition(".")[2].upper()
    params = parse_params(header)
    if name in anonymizer.keep:
        new_header = header_bytes
    else:
        new_header = anonymizer.replace_header(header).encode("utf-8", "surrogateescape")
        if len(new_header) != len(header_bytes):
            anonymizer.report["warnings"].append(f"{name}: parameters left unchanged (lengths differ)")
            new_header = header_bytes

    if name in KEEP_PROPERTIES or name in anonymizer.keep:
        anonymizer.report["kept"][name] = anonymizer.report["kept"].get(name, 0) + 1
        new_value = value
    else:
        encoding = params.get("ENCODING", "").upper()
        base64 = encoding in ("B", "BASE64") or "BASE64" in params
        quoted_printable = encoding == "QUOTED-PRINTABLE" or "QUOTED-PRINTABLE" in params
        charset = codec_name(params.get("CHARSET", "")) or anonymizer.default_charset
        if params.get("CHARSET") and not codec_name(params["CHARSET"]):
            anonymizer.report["warnings"].append(f"{name}: unknown CHARSET {params['CHARSET']}")
        if base64 or (name in BINARY_PROPERTIES and value[:5].lower() == b"data:"):
            text = value.decode("ascii", "surrogateescape")
            head, comma, data = text.partition(",") if text[:5].lower() == "data:" else ("", "", text)
            new_value = (head + comma + anonymizer.replace_base64(data)).encode("ascii", "surrogateescape")
        elif quoted_printable:
            ends, offset = [], 0
            for _, part, _ in segments:
                offset += len(part)
                ends.append(offset - (end + 1))
            tokens = Tokens(value, [e for e in ends if e > 0])
            decoded = tokens.decoded()
            new_value = tokens.replace(replace_encoded(decoded, name, params, charset, anonymizer))
        else:
            new_value = replace_encoded(value, name, params, charset, anonymizer)
        anonymizer.report["replaced"][name] = anonymizer.report["replaced"].get(name, 0) + 1

    new_content = new_header + b":" + new_value
    assert len(new_content) == len(content), name
    out, used = [], 0
    for prefix, part, ending in segments:
        out.append((prefix, new_content[used : used + len(part)], ending))
        used += len(part)
    return out


def replace_encoded(data, name, params, charset, anonymizer):
    """Decode data in charset, replace the value, and encode it back to the same length."""
    text = data.decode(charset, "surrogateescape")
    new = anonymizer.replace_value(name, params, text, charset).encode(charset, "surrogateescape")
    if len(new) != len(data):  # shouldn't happen: keep the value rather than change its length
        anonymizer.report["warnings"].append(f"{name}: value left unchanged (lengths differ)")
        return data
    return new


def anonymize(data, anonymizer):
    """Anonymize a vCard file's bytes."""
    bom = b""
    if data.startswith(codecs.BOM_UTF8):
        bom, data = codecs.BOM_UTF8, data[len(codecs.BOM_UTF8) :]
    elif data[:4] in (codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE) or data[:2] in (
        codecs.BOM_UTF16_LE,
        codecs.BOM_UTF16_BE,
    ):
        raise ValueError("UTF-16 and UTF-32 files aren't supported yet")
    if re.search(rb"(?im)^BEGIN:VCALENDAR", data):
        raise ValueError("iCalendar files aren't supported yet")
    out = [bom]
    for segments in logical_lines(data):
        for prefix, part, ending in anonymize_logical_line(segments, anonymizer):
            out.append(prefix + part + ending)
    return b"".join(out)


def print_report(report, stream):
    replaced = ", ".join(f"{key} {count}" for key, count in sorted(report["replaced"].items())) or "none"
    kept = ", ".join(f"{key} {count}" for key, count in sorted(report["kept"].items())) or "none"
    print("Replaced values: " + replaced, file=stream)
    print("Kept values: " + kept, file=stream)
    if report["undecodable"]:
        print(
            f"{report['undecodable']} byte(s) didn't decode in their character set and were replaced with"
            " random bytes (use --charset to name the file's character set)",
            file=stream,
        )
    if report["unreplaceable"]:
        print(f"{report['unreplaceable']} character(s) had no similar replacement and were kept", file=stream)
    for warning in report["warnings"]:
        print("Warning: " + warning, file=stream)
    if report.get("consistent"):
        print(
            "Warning: --consistent replaces each word the same way everywhere, which makes the output"
            " much easier to decode; don't share it publicly",
            file=stream,
        )
    print(
        "Not hidden: word lengths, case and script, punctuation and formats (which can hint at a"
        " country), and the kept values.  Check the output before sharing it.",
        file=stream,
    )


def main(argv=None, prog=None):
    parser = argparse.ArgumentParser(prog=prog, description="Anonymize vCard files for sharing as test samples.")
    parser.add_argument("files", nargs="*", help="vCard files (default: standard input)")
    parser.add_argument("-o", "--output", help="output file (default: standard output)")
    parser.add_argument("--seed", type=int, help="random seed, to repeat a run (for tests: don't share it)")
    parser.add_argument(
        "--consistent",
        action="store_true",
        help="replace the same word the same way everywhere (easier to decode: don't share the output)",
    )
    parser.add_argument("--keep", action="append", default=[], metavar="PROPERTY", help="keep this property's values")
    parser.add_argument("--charset", default="utf-8", help="character set of values without CHARSET (default utf-8)")
    parser.add_argument("--quiet", action="store_true", help="don't print the summary")
    args = parser.parse_args(argv)
    charset = codec_name(args.charset)
    if charset is None:
        parser.error(f"unknown character set: {args.charset}")
    anonymizer = Anonymizer(seed=args.seed, keep=args.keep, default_charset=charset, consistent=args.consistent)
    anonymizer.report["consistent"] = args.consistent
    inputs = args.files or ["-"]
    results = []
    for path in inputs:
        if path == "-":
            data = sys.stdin.buffer.read()
        else:
            with open(path, "rb") as f:
                data = f.read()
        try:
            results.append(anonymize(data, anonymizer))
        except ValueError as e:
            parser.error(f"{path}: {e}")
    output = b"".join(results)
    if args.output:
        with open(args.output, "wb") as f:
            f.write(output)
    else:
        sys.stdout.buffer.write(output)
    if not args.quiet:
        print_report(anonymizer.report, sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
