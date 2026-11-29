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

logger = logging.getLogger(__name__)

BASE64 = "BASE64"
QUOTED_PRINTABLE = "QUOTED-PRINTABLE"


def _decode_base64(data):
    """Decode base64, ignoring whitespace and tolerating missing padding."""
    data = b"".join(data.split()).rstrip(b"=")
    return binascii.a2b_base64(data + b"=" * (-len(data) % 4))


def _encode_base64(data):
    return binascii.b2a_base64(data, newline=False)


# Each transfer encoding's (decode, encode) functions, bytes to bytes.
# Quoted-printable has no encoder yet: values are written without it.
CODECS = {BASE64: (_decode_base64, _encode_base64), QUOTED_PRINTABLE: (binascii.a2b_qp, None)}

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


def isWrittenEncoding(value):
    """
    Return whether an ENCODING parameter value should be written out.

    Quoted-printable values are decoded when read, and there's no encoder
    yet, so their value is written decoded and the parameter left out.
    """
    return str(value).upper() != QUOTED_PRINTABLE


def decodeQuotedPrintable(component):
    """
    Decode the quoted-printable values in a component read from a stream.

    This runs once the whole component has been read, for every content
    line in it, whatever its behavior.  The value is turned into text using
    its CHARSET parameter, or UTF-8 if it has none.  The ENCODING parameter
    is kept on the line, but isn't written when serializing, since the
    value is written decoded.  A value that can't be decoded raises
    ParseError.
    """
    for child in component.getChildren():
        if hasattr(child, "contents"):  # a Component
            decodeQuotedPrintable(child)
        elif child.encoded and transferEncoding(child) == QUOTED_PRINTABLE:
            charset = child.params.get("CHARSET", ["utf-8"])[0]
            try:
                child.value = decodeTransfer(child.value, QUOTED_PRINTABLE).decode(charset)
            except (LookupError, UnicodeDecodeError) as ex:
                from .base import ParseError  # pylint: disable=import-outside-toplevel,cyclic-import

                raise ParseError(f"Can't decode {child.name} as {charset}: {ex}", child.lineNumber) from ex


def decodeTransfer(value, encoding):
    """
    Undo ``encoding`` (BASE64 or QUOTED_PRINTABLE) on ``value``, giving bytes.

    A ``str`` value is first encoded as UTF-8: encoded text is ASCII, and
    any non-ASCII text in it is kept rather than lost.
    """
    if isinstance(value, str):
        value = value.encode("utf-8")
    return CODECS[encoding][0](value)


def encodeTransfer(data, encoding):
    """Apply ``encoding`` to ``data`` (bytes), giving the ASCII text to write."""
    encoder = CODECS[encoding][1]
    if encoder is None:
        raise NotImplementedError(f"writing {encoding} values isn't supported yet")
    return encoder(data).decode("ascii")
