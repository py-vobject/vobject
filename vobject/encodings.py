"""Transfer encodings: the ENCODING parameter of a property.

One table maps each ENCODING spelling to a transfer encoding, and the same
entry is used to decode a value when reading and to encode it when writing.
vCard 3.0 writes base64 as ``ENCODING=b``; vCard 2.1 and vCalendar 1.0
write ``ENCODING=BASE64`` and ``ENCODING=QUOTED-PRINTABLE``, or just the
bare value (``;BASE64``, ``;QUOTED-PRINTABLE``).  ``8BIT`` and ``7BIT`` say
what the value already is, so they leave it unchanged; ``7BIT`` values with
the high bit set are kept as they are, not stripped.

Reading is lenient: any spelling is accepted in any version.  Which
spellings are valid for a version is a separate check.

Decoding gives bytes; turning them into text, using the CHARSET parameter,
is up to the caller.
"""

import binascii
import logging
import re
from urllib.parse import unquote_to_bytes

from .errors import InvalidValueError, SerializationError

logger = logging.getLogger(__name__)

BASE64 = "BASE64"
QUOTED_PRINTABLE = "QUOTED-PRINTABLE"


def _decode_base64(data):
    """Decode base64, ignoring whitespace and tolerating missing padding."""
    data = b"".join(data.split()).rstrip(b"=")
    return binascii.a2b_base64(data + b"=" * (-len(data) % 4))


def _encode_base64(data):
    return binascii.b2a_base64(data, newline=False)


# Printable ASCII, except "=", is written as itself in quoted-printable.
_QP_LITERAL = frozenset(range(33, 127)) - {ord("=")}


def _encode_quoted_printable(data):
    """
    Quoted-printable encode ``data``, without soft line breaks.

    Printable ASCII other than ``=`` stays as it is, and so do spaces and
    tabs, except at the end of the value; everything else, including CR
    and LF, is written as ``=XX``.  ``foldQuotedPrintable()`` adds the soft
    line breaks.  (binascii.b2a_qp() isn't used: it adds its own LF-only
    soft breaks, which can't allow for the property name on the first line.)
    """
    last = len(data) - 1
    out = []
    for i, byte in enumerate(data):
        if byte in _QP_LITERAL or (byte in (9, 32) and i != last):
            out.append(chr(byte))
        else:
            out.append(f"={byte:02X}")
    return "".join(out).encode("ascii")


# Each transfer encoding's (decode, encode) functions, bytes to bytes.
CODECS = {BASE64: (_decode_base64, _encode_base64), QUOTED_PRINTABLE: (binascii.a2b_qp, _encode_quoted_printable)}

# ENCODING parameter values, upper-cased, and the transfer encoding each
# names; None means the value is used as it is.
TRANSFER_ENCODINGS = {"B": BASE64, "BASE64": BASE64, QUOTED_PRINTABLE: QUOTED_PRINTABLE, "8BIT": None, "7BIT": None}

# Bare parameters (vCard 2.1 lets a unique value omit ``ENCODING=``).
# A bare ``B`` isn't one: it's too short to be unambiguous.
BARE_ENCODINGS = ("BASE64", QUOTED_PRINTABLE, "8BIT", "7BIT")


def encodingsNamed(line):
    """
    Return the transfer encodings that ``line``'s parameters name.

    This looks at every ``ENCODING`` value and at bare encoding parameters,
    and leaves out unknown values and the no-op ``8BIT`` and ``7BIT``.
    """
    names = [str(value).upper() for value in line.params.get("ENCODING", [])]
    names += [param.upper() for param in line.singletonparams if param.upper() in BARE_ENCODINGS]
    found = []
    for name in names:
        encoding = TRANSFER_ENCODINGS.get(name)
        if encoding is not None and encoding not in found:
            found.append(encoding)
    return found


def transferEncoding(line):
    """
    Return the transfer encoding of ``line``'s value: BASE64,
    QUOTED_PRINTABLE, or None if it has none.

    ``ENCODING`` can be listed more than once (e.g. ``QUOTED-PRINTABLE``
    and ``8BIT``); the one that changes the value is used.  If two that
    change it disagree, there's no safe way to decode it, so this logs a
    warning and returns None, leaving the value as it is.
    """
    found = encodingsNamed(line)
    if len(found) > 1:
        logger.warning("%s has conflicting ENCODING parameters %s; leaving its value undecoded", line.name, found)
        return None
    return found[0] if found else None


def producerCharsets(component):
    """
    Guess the charsets a component's producer uses for text without a
    CHARSET, from its PRODID and telltale X- properties: Outlook writes
    cp1252, Apple Address Book mac_roman.  Returns a list, maybe empty.
    """
    names = set()
    prodid = ""
    stack = [component]
    while stack:
        for child in stack.pop().getChildren():
            if hasattr(child, "contents"):
                stack.append(child)
                continue
            names.add(child.name.upper())
            if child.name.upper() == "PRODID":
                value = child.value
                prodid = (value.decode("latin-1") if isinstance(value, bytes) else str(value)).lower()
    if "microsoft" in prodid or any(name.startswith("X-MS-") for name in names):
        return ["cp1252"]
    if "apple" in prodid or "X-ABUID" in names:
        return ["mac_roman"]
    return []


def decodeText(data, charset, chain, line, strict=False, object_charset=None):
    """
    Decode a value's bytes to text: with its declared CHARSET, else (or if
    that fails) the object's charset if given, strict UTF-8, then each
    charset in chain, then latin-1, which can't fail.  A declared CHARSET that's unknown or can't decode the
    value logs a warning, or raises InvalidValueError if strict.
    """
    if charset:
        try:
            return data.decode(charset)
        except (LookupError, ValueError) as ex:
            if strict:
                raise InvalidValueError(
                    f"Can't decode {line.name} as {charset}: {ex}",
                    line.lineNumber,
                    code="invalid-charset",
                    property_name=line.name,
                ) from ex
            logger.warning("Can't decode %s as %s (%s); trying other charsets", line.name, charset, ex)
    for candidate in [*([object_charset] if object_charset else []), "utf-8", *chain]:
        try:
            return data.decode(candidate)
        except (LookupError, UnicodeDecodeError):
            continue
    logger.warning("Decoding %s as latin-1: no other charset fits", line.name)
    return data.decode("latin-1")


def decodeComponent(component, from_str=False, fallback_charsets=None, strict=False, charset=None):
    """
    Decode the values of a component read from a stream, which are bytes.

    This runs once the whole component has been read, for every content
    line in it (and its subcomponents), whatever its behavior:
    quoted-printable values are transfer-decoded, then turned into text
    with their CHARSET (see decodeText()); base64 values become their
    (ASCII) base64 text, for the behavior to decode; other values are
    decoded as text.  If the input was text (from_str), the bytes are its
    UTF-8 encoding, so values without a transfer encoding are decoded as
    UTF-8 whatever their CHARSET.

    fallback_charsets is a list of charsets to try after UTF-8 for a value
    without a usable CHARSET, or a function taking the component and
    returning one; by default, producerCharsets(component) then cp1252.
    charset is the object's charset (readComponents()'s, where it applies),
    tried before UTF-8 for values without their own CHARSET.
    """
    if callable(fallback_charsets):
        chain = list(fallback_charsets(component))
    elif fallback_charsets is not None:
        chain = list(fallback_charsets)
    else:
        chain = producerCharsets(component) + ["cp1252"]
    _decodeChildren(component, from_str, chain, strict, charset)


def _decodeChildren(component, from_str, chain, strict, object_charset=None):
    for child in component.getChildren():
        if hasattr(child, "contents"):  # a Component
            _decodeChildren(child, from_str, chain, strict, object_charset)
            continue
        if not isinstance(child.value, bytes):
            continue
        encoding = transferEncoding(child)
        charset = child.params.get("CHARSET", [None])[0]
        if encoding == BASE64:
            child.storeValue(child.value.decode("latin-1"))
        elif encoding == QUOTED_PRINTABLE:
            data = decodeTransfer(child.value, QUOTED_PRINTABLE)
            child.storeValue(decodeText(data, charset, chain, child, strict, object_charset))
        elif from_str:
            child.storeValue(child.value.decode("utf-8", "surrogateescape"))
        else:
            child.storeValue(decodeText(child.value, charset, chain, child, strict, object_charset))


def encodeQuotedPrintable(line, value, default_charset="utf-8"):
    """
    Return ``value`` (the text to write for ``line``, already escaped)
    quoted-printable encoded in the line's CHARSET, or default_charset (the
    object's charset, UTF-8 unless given) if it has none.

    Raises SerializationError if the CHARSET can't encode it.
    """
    charset = line.params.get("CHARSET", [default_charset])[0]
    try:
        data = value if isinstance(value, bytes) else str(value).encode(charset)
    except (LookupError, ValueError) as ex:
        raise SerializationError(
            f"Can't encode {line.name} as {charset}: {ex}",
            line.lineNumber,
            code="invalid-charset",
            property_name=line.name,
        ) from ex
    return encodeTransfer(data, QUOTED_PRINTABLE)


def foldQuotedPrintable(outbuf, header, encoded, lineLength=76):
    """
    Write a quoted-printable line, with soft line breaks (``=`` CRLF).

    ``header`` is the property name and parameters up to and including the
    ``:``; ``encoded`` is the encoded value.  Each physical line is at most
    ``lineLength`` characters, including the ``=`` of a soft break and the
    header on the first line.  An ``=XX`` is never split, and continuation
    lines don't start with a space (it would be part of the value).
    """
    outbuf.write(header)
    used = len(header.encode("utf-8"))
    i = 0
    while i < len(encoded):
        unit = encoded[i : i + 3] if encoded[i] == "=" else encoded[i]
        if used + len(unit) > lineLength - 1:
            outbuf.write("=\r\n")
            used = 0
        outbuf.write(unit)
        used += len(unit)
        i += len(unit)
    outbuf.write("\r\n")


# The start of a base64 data: URI (RFC 2397), up to its data.
_DATA_URI_RE = re.compile(rb"\s*data:[^,]*;base64,", re.IGNORECASE)


def decodeTransfer(value, encoding, strict=False):
    """
    Undo ``encoding`` (BASE64 or QUOTED_PRINTABLE) on ``value``, giving bytes.

    A ``str`` value is first encoded as UTF-8: encoded text is ASCII, and
    any non-ASCII text in it is kept rather than lost.

    Some clients, such as InfCloud, write a whole ``data:`` URI where base64
    should be.  Its data is decoded, unless strict, which raises ValueError.
    """
    if isinstance(value, str):
        value = value.encode("utf-8")
    if encoding == BASE64:
        data_uri = _DATA_URI_RE.match(value)
        if data_uri:
            if strict:
                raise ValueError("a data: URI isn't base64")
            value = unquote_to_bytes(value[data_uri.end() :])
    return CODECS[encoding][0](value)


def encodeTransfer(data, encoding):
    """Apply ``encoding`` to ``data`` (bytes), giving the ASCII text to write."""
    encoder = CODECS[encoding][1]
    if encoder is None:
        raise NotImplementedError(f"writing {encoding} values isn't supported yet")
    return encoder(data).decode("ascii")


class EncodingRules:
    """
    Which ENCODING spellings a version allows, and what to write instead.

    ``allowed`` and ``bare`` are the upper-cased values allowed as
    ``ENCODING=X`` and as a bare parameter.  When conforming, a base64
    spelling that isn't allowed is written as ``ENCODING=<base64>`` (with
    ``always_respell_base64``, every base64 spelling is), and any other
    known spelling that isn't allowed (quoted-printable, whose value is
    already decoded, and the no-op ``8BIT`` and ``7BIT``) is left out.
    ``name`` and ``spec`` are used in messages.
    """

    def __init__(self, name, spec, allowed, bare, base64, always_respell_base64):
        self.name = name
        self.spec = spec
        self.allowed = frozenset(allowed)
        self.bare = frozenset(bare)
        self.base64 = base64
        self.always_respell_base64 = always_respell_base64

    def _advice(self, encoding):
        if encoding == BASE64:
            return f"use ENCODING={self.base64}" if self.base64 else "use a data: URI"
        if encoding == QUOTED_PRINTABLE:
            return "write the value without a transfer encoding"
        return "leave ENCODING out"

    def problems(self, line):
        """
        Yield ``(code, message, fixable)`` for each ENCODING spelling on
        ``line`` that this version doesn't allow.  ``fixable`` says whether
        ``serialize(conform=True)`` writes a valid equivalent.
        """
        if len(encodingsNamed(line)) > 1:
            yield ("encoding-conflict", f"{line.name} has conflicting ENCODING parameters", False)
            return
        for value in line.params.get("ENCODING", []):
            upper = str(value).upper()
            if upper in self.allowed:
                continue
            if not upper.strip():
                yield ("encoding-empty", f"{line.name} has an empty ENCODING; leave it out ({self.spec})", True)
                continue
            if upper not in TRANSFER_ENCODINGS:
                yield ("encoding-unknown", f"{line.name} has an unknown ENCODING={value} ({self.spec})", False)
                continue
            advice = self._advice(TRANSFER_ENCODINGS[upper])
            yield (
                "encoding-not-allowed",
                f"ENCODING={value} isn't allowed on {line.name} in {self.name}; {advice} ({self.spec})",
                True,
            )
        for param in line.singletonparams:
            upper = param.upper()
            if upper in BARE_ENCODINGS and upper not in self.bare:
                advice = self._advice(TRANSFER_ENCODINGS[upper])
                yield (
                    "bare-encoding-not-allowed",
                    f"A bare {param} parameter isn't allowed on {line.name} in {self.name}; {advice} ({self.spec})",
                    True,
                )

    def conformed(self, line):
        """
        Return ``(encoding_values, singletonparams)`` to write for ``line``
        instead of its own, or None if it needs no change.

        ``encoding_values`` is the new ``ENCODING`` list (None to leave the
        parameter out); empty values are dropped, and unknown values and
        conflicting encodings are left alone.
        """
        if len(encodingsNamed(line)) > 1:
            return None
        # An empty ENCODING ("ENCODING=") means none: drop it.
        values = [v for v in line.params.get("ENCODING", []) if str(v).strip()]
        singles = list(line.singletonparams)

        def kind(name):
            return TRANSFER_ENCODINGS.get(str(name).upper(), "unknown")

        def is_bare(param):
            return param.upper() in BARE_ENCODINGS

        if BASE64 in encodingsNamed(line) and not self.base64:
            return None  # no base64 spelling in this version: left to the behavior
        if BASE64 in encodingsNamed(line):
            spelled_ok = any(str(v).upper() in self.allowed and kind(v) == BASE64 for v in values) or any(
                p.upper() in self.bare and kind(p) == BASE64 for p in singles if is_bare(p)
            )
            if self.always_respell_base64 or not spelled_ok:
                values = [v for v in values if kind(v) != BASE64] + [self.base64]
                singles = [p for p in singles if not (is_bare(p) and kind(p) == BASE64)]
        # Drop the other known spellings this version doesn't allow.
        values = [v for v in values if kind(v) in (BASE64, "unknown") or str(v).upper() in self.allowed]
        singles = [p for p in singles if not is_bare(p) or kind(p) == BASE64 or p.upper() in self.bare]
        new_values = values or None
        if new_values == line.params.get("ENCODING") and singles == line.singletonparams:
            return None
        return new_values, singles


VCARD_2_1 = EncodingRules(
    name="vCard 2.1",
    spec="vCard 2.1 §2.1.5",
    allowed=("BASE64", QUOTED_PRINTABLE, "8BIT", "7BIT"),
    bare=BARE_ENCODINGS,
    base64="BASE64",
    always_respell_base64=False,
)

# vCard 4.0 has no ENCODING parameter: binary data goes in data: URIs.
VCARD_4_0 = EncodingRules(
    name="vCard 4.0", spec="RFC 6350 §5", allowed=(), bare=(), base64=None, always_respell_base64=False
)

VCARD_3_0 = EncodingRules(
    name="vCard 3.0",
    spec="RFC 2425 §5.8.3, RFC 2426 §2.4.1",
    allowed=("B",),
    bare=(),
    base64="b",
    always_respell_base64=True,
)
