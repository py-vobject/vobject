"""vobject module for reading vCard and vCalendar files."""

# pylint: disable=too-many-lines

import codecs
import contextlib
import contextvars
import copy
import io
import logging
import re

from . import encodings
from .deprecation import deprecated_names

# These are also part of this module's API: existing code imports them from here
from .errors import (  # noqa: F401  # pylint: disable=unused-import
    InvalidValueError,
    NativeValueError,
    ParseError,
    RecurrenceError,
    SerializationError,
    UnsupportedError,
    ValidationError,
    VObjectError,
)
from .linebuffer import LogicalLineBuffer

__getattr__ = deprecated_names(__name__, {"NativeError": NativeValueError, "ValidateError": ValidationError})

# Removed python 2 compatibility code : flake8 fixes
basestring = (str, bytes)
unicode_type = str


def str_(s):
    return s


def to_unicode(value):
    """Converts a string argument to a unicode string.

    If the argument is already a unicode string, it is returned unchanged.
    Otherwise it must be a byte string and is decoded as utf8.
    """
    return value if isinstance(value, unicode_type) else value.decode("utf-8")


def to_basestring(s):
    """Converts a string argument to a byte string.

    If the argument is already a byte string, it is returned unchanged.
    Otherwise it must be a unicode string and is encoded as utf8.
    """
    return s if isinstance(s, bytes) else s.encode("utf-8")


# ------------------------------------ Logging ---------------------------------
logger = logging.getLogger(__name__)
if not logging.getLogger().handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter("%(name)s %(levelname)s %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
logger.setLevel(logging.ERROR)  # Log errors
MAX_LOGGED_TEXT = 100  # characters of an unreadable line's error message
DEBUG = False  # Don't waste time on debug calls

# ----------------------------------- Constants --------------------------------
CR = "\r"
LF = "\n"
CRLF = CR + LF
SPACE = " "
TAB = "\t"
SPACEORTAB = SPACE + TAB

# Maximum allowed nesting depth of components (nested BEGIN:/END:
# blocks).  Deeply-nested input would otherwise build a component tree
# that overflows the interpreter stack during the recursive
# transformChildrenToNative()/serialize() walks, raising an uncaught
# RecursionError (a denial of service). Instead we raise the
# documented ParseError once this depth is exceeded. The limit is far
# above any legitimate vCard/iCal nesting.
DEFAULT_MAX_NESTING = 100

# --------------------------------- Main classes -------------------------------


class VBase:
    """
    Base class for ContentLine and Component.

    @ivar behavior:
        The Behavior class associated with this object, which controls
        validation, transformations, and encoding.
    @ivar parentBehavior:
        The object's parent's behavior, or None if no behaviored parent exists.
    @ivar isNative:
        Boolean describing whether this component is a Native instance.
    @ivar group:
        An optional group prefix, should be used only to indicate sort order in
        vCards, according to spec.

    Current spec: 4.0 (http://tools.ietf.org/html/rfc6350)
    """

    def __init__(self, group=None, *args, **kwds):
        super().__init__(*args, **kwds)
        self.name = None
        self.group = group
        self.behavior = None
        self.parentBehavior = None
        self.isNative = False

    def copy(self, copyit):
        self.group = copyit.group
        self.behavior = copyit.behavior
        self.parentBehavior = copyit.parentBehavior
        self.isNative = copyit.isNative

    def validate(self, *args, **kwds):
        """Call the behavior's validate method, or return True."""
        if not self.behavior:
            return True
        try:
            return self.behavior.validate(self, *args, **kwds)
        except VObjectError as e:
            e.locate(self)
            raise

    def getChildren(self):
        """Return an iterable containing the contents of the object."""
        return []

    def clearBehavior(self, cascade=True):
        """Set behavior to None. Do for all descendants if cascading."""
        self.behavior = None
        if cascade:
            self.transformChildrenFromNative()

    def autoBehavior(self, cascade=False):
        """
        Set behavior if name is in self.parentBehavior.knownChildren.

        If cascade is True, unset behavior and parentBehavior for all
        descendants, then recalculate behavior and parentBehavior.
        """
        parentBehavior = self.parentBehavior
        if parentBehavior is not None:
            knownChildTup = parentBehavior.knownChildren.get(self.name)
            if knownChildTup is not None:
                behavior = getBehavior(self.name, knownChildTup[2])
                if behavior is not None:
                    self.setBehavior(behavior, cascade)
                    if isinstance(self, ContentLine) and self.encoded:  # pylint:disable=e1101
                        convertValue(self.behavior.decode, self)
            elif isinstance(self, ContentLine):
                self.behavior = parentBehavior.defaultBehavior
                if self.encoded and self.behavior:
                    convertValue(self.behavior.decode, self)

    def setBehavior(self, behavior, cascade=True):
        """Set behavior. If cascade is True, autoBehavior all descendants."""
        self.behavior = behavior
        if cascade:
            for obj in self.getChildren():
                obj.parentBehavior = behavior
                obj.autoBehavior(True)

    def transformToNative(self):
        """
        Transform this object into a custom VBase subclass.

        transformToNative should always return a representation of this object.
        It may do so by modifying self in place then returning self, or by
        creating a new object.
        """
        if self.isNative or not self.behavior or not self.behavior.hasNative:
            return self
        else:
            self_orig = copy.copy(self)
            try:
                return convertValue(self.behavior.transformToNative, self)
            except Exception as e:
                if isinstance(e, ParseError):
                    e.locate(self)
                    raise
                raise unreadableValue(self_orig, e, self.behavior.invalidValueCode) from e

    def transformFromNative(self):
        """
        Return self transformed into a ContentLine or Component if needed.

        May have side effects.  If it does, transformFromNative and
        transformToNative MUST have perfectly inverse side effects. Allowing
        such side effects is convenient for objects whose transformations only
        change a few attributes.

        Note that it isn't always possible for transformFromNative to be a
        perfect inverse of transformToNative, in such cases transformFromNative
        should return a new object, not self after modifications.
        """
        if self.isNative and self.behavior and self.behavior.hasNative:
            value_type = type(getattr(self, "value", self)).__name__
            try:
                return convertValue(self.behavior.transformFromNative, self)
            except Exception as e:
                if isinstance(e, NativeValueError):
                    e.locate(self)
                    raise
                raise NativeValueError(
                    f"{self.name}: can't write a value of type {value_type} ({type(e).__name__}: {e})",
                    getattr(self, "lineNumber", None),
                    code=getattr(e, "code", self.behavior.invalidValueCode),
                    property_name=self.name,
                ) from e
        else:
            return self

    def transformChildrenToNative(self):
        """Recursively replace children with their native representation."""

    def transformChildrenFromNative(self, clearBehavior=True):
        """Recursively transform native children to vanilla representations."""

    def serialize(
        self,
        buf=None,
        lineLength=75,
        validate=True,
        behavior=None,
        *args,
        add_implicit=True,
        conform=True,
        transfer_encoding="8bit",
        charset=None,
        **kwargs,
    ):
        """
        Serialize to buf if it exists, otherwise return a string.

        buf may be a text stream, or (for bytes output) a binary stream or a
        bytearray, which is appended to; buf is returned.  A returned str is
        meant to be encoded as UTF-8 (if it's all ASCII, as with 7BIT,
        quoted-printable or base64, any ASCII-compatible encoding gives the
        same bytes).  In 2.0, serialize() is expected to return bytes; use
        serialize_to_str() or serialize_to_bytes() to choose explicitly.

        For bytes output, each property's value is written in its CHARSET;
        charset is the object's charset (as in a MIME Content-Type), used for
        vCard 3.0 cards and for vCard 2.1 values without a CHARSET, instead
        of UTF-8.  It must be ASCII-compatible (ValueError otherwise), and
        doesn't apply to vCard 4.0 or iCalendar, which are UTF-8: there it's
        ignored, or raises ValidationError when validate is True.

        Use self.behavior.serialize if behavior exists.

        add_implicit (default True): first add what's implied but missing,
        such as VERSION, PRODID, or an event's UID and DTSTAMP; they stay.
        conform (default True): first make what doesn't conform to the spec
        conform where it has a valid equivalent, such as a vCard ENCODING
        spelling, undone afterwards; validate then checks the result.  This
        includes the VALUE and ENCODING that bytes or a URL need.  With
        conform=False, a value the version can't represent as given raises.
        transfer_encoding (vCard 2.1): "8bit" (default) lets conforming use
        ENCODING=8BIT for non-ASCII text; "qp" asks for 7-bit-clean output,
        so it uses QUOTED-PRINTABLE instead.  With add_implicit and conform
        off and validate=False, what's there is written as it is.
        """
        if transfer_encoding not in ("8bit", "qp"):
            raise ValueError(f'transfer_encoding must be "8bit" or "qp", not {transfer_encoding!r}')
        if not behavior:
            behavior = self.behavior
        options = {"add_implicit": add_implicit, "conform": conform, "transfer_encoding": transfer_encoding}
        if not isinstance(buf, ByteSink) and (isinstance(buf, bytearray) or isBinaryStream(buf)):
            # Bytes output: serialize into a ByteSink, then copy it to buf.
            sink = ByteSink(objectCharset(behavior, charset, validate))
            self.serialize(sink, lineLength, validate, behavior, *args, **options, **kwargs)
            if isinstance(buf, bytearray):
                buf.extend(sink.getvalue())
            else:
                buf.write(sink.getvalue())
            return buf
        if charset is not None:
            raise ValueError("charset= is only for bytes output (serialize_to_bytes(), or a binary buf)")
        output = "bytes" if isinstance(buf, ByteSink) else "str"
        object_charset = buf.charset if isinstance(buf, ByteSink) else None

        # Pass the flags only when off, for behaviors that don't take them.
        flags = {k: False for k, v in (("add_implicit", add_implicit), ("conform", conform)) if not v}
        if behavior:
            if DEBUG:
                logger.debug("serializing %s with behavior %s", self.name, self.behavior)
            undoParameters = None
            token = None
            if conform and not parametersFitted.get():
                undoParameters = fitParameters(self, behavior)
                token = parametersFitted.set(True)
            undoNative = None
            try:
                undoNative = behavior.writeNativeValues(self)
                undo = (
                    behavior.conform(self, transfer_encoding=transfer_encoding, output=output, charset=object_charset)
                    if conform
                    else None
                )
                try:
                    return behavior.serialize(self, buf, lineLength, validate, *args, **flags, **kwargs)
                finally:
                    if undo is not None:
                        undo()
            finally:
                if undoNative is not None:
                    undoNative()
                if undoParameters is not None:
                    undoParameters()
                if token is not None:
                    parametersFitted.reset(token)
        else:
            if DEBUG:
                logger.debug("serializing %s without behavior", self.name)
            return defaultSerialize(self, buf, lineLength, add_implicit=add_implicit, conform=conform)

    def serialize_to_bytes(
        self,
        buf=None,
        lineLength=75,
        validate=True,
        behavior=None,
        *,
        add_implicit=True,
        conform=True,
        transfer_encoding="8bit",
        charset=None,
    ):
        """
        Serialize to bytes; see serialize() for the arguments.

        With no buf, return the bytes.  buf may be a bytearray, which is
        appended to, or a binary stream (such as io.BytesIO, or a file opened
        with "wb"), which is written to; buf is returned.
        """
        options = {
            "add_implicit": add_implicit,
            "conform": conform,
            "transfer_encoding": transfer_encoding,
            "charset": charset,
        }
        if buf is None:
            out = bytearray()
            self.serialize(out, lineLength, validate, behavior, **options)
            return bytes(out)
        if isinstance(buf, bytearray) or isBinaryStream(buf):
            return self.serialize(buf, lineLength, validate, behavior, **options)
        raise TypeError(f"buf must be a bytearray or a binary stream, not {type(buf).__name__}")

    def serialize_to_str(
        self, lineLength=75, validate=True, behavior=None, *, add_implicit=True, conform=True, transfer_encoding="8bit"
    ):
        """
        Serialize to a str, meant to be encoded as UTF-8; see serialize().
        Unlike serialize(), whose result is expected to become bytes in 2.0,
        this always returns a str.
        """
        return self.serialize(
            None,
            lineLength,
            validate,
            behavior,
            add_implicit=add_implicit,
            conform=conform,
            transfer_encoding=transfer_encoding,
        )


# True while an object whose parameters are already fitted is being written, so
# that it isn't done again for each thing in it.
parametersFitted = contextvars.ContextVar("parametersFitted", default=False)


def convertValue(method, obj):
    """
    Return method(obj), a behavior's conversion of obj's value between its
    forms, without taking that for a value set by the caller (see
    ContentLine.value).
    """
    before = vars(obj).get("setInCode")
    try:
        return method(obj)
    finally:
        if before is not None:
            vars(obj)["setInCode"] = before


def fitParameters(obj, behavior):
    """
    Give obj, or every line in it if it's a Component, the parameters its value
    needs, such as VALUE and ENCODING: see
    valuetypes.PropertyValueTypes.fittedLine().  Returns a function that puts
    back what was there, or None if nothing changed.
    """
    saved = []

    def undo():
        for line, before in reversed(saved):
            vars(line).clear()
            vars(line).update(before)

    def fit(lines, component):
        fitted = getattr(component, "fittedLine", None)
        if fitted is None:
            return
        for line in lines:
            changes = fitted(line)
            if changes:
                # fittedLine() makes new params, so the saved ones can't change
                saved.append((line, dict(vars(line))))
                vars(line).update(changes)

    def fitAll(component, behavior):
        fit(component.lines(), behavior)
        for child in component.components():
            fitAll(child, child.behavior)

    try:
        if isinstance(obj, Component):
            fitAll(obj, behavior)
        else:
            fit([obj], obj.parentBehavior)
    except Exception:
        undo()
        raise
    return undo if saved else None


class ByteSink(io.BytesIO):
    """
    Where serialize() writes bytes output.  charset is the object's charset
    (see serialize()), or None for UTF-8.
    """

    def __init__(self, charset=None):
        super().__init__()
        self.charset = charset


def isBinaryStream(buf):
    """Return True if buf is a binary stream (one that takes bytes)."""
    if buf is None or type(buf) is io.StringIO:  # pylint: disable=unidiomatic-typecheck
        return False  # the common cases, without the slower ABC checks
    return isinstance(buf, (io.RawIOBase, io.BufferedIOBase))


# Bytes that must mean the same as in ASCII for a charset to be usable for a
# whole vCard or iCalendar object: the grammar's delimiters, CR, LF, space.
_ASCII_PROBE = ':;=,."\r\n \tBEGIN'


def checkCharset(charset):
    """
    Raise ValueError unless charset is known and ASCII-compatible (writes
    the delimiters, CR, LF and space as their ASCII bytes): EBCDIC, UTF-16
    or UTF-32 can't express a vCard or iCalendar object.
    """
    try:
        compatible = _ASCII_PROBE.encode(charset) == _ASCII_PROBE.encode("ascii")
    except LookupError as ex:
        raise ValueError(f"unknown charset {charset!r}") from ex
    except UnicodeEncodeError:
        compatible = False
    if not compatible:
        raise ValueError(f"charset {charset!r} isn't ASCII-compatible, so it can't be used for a whole object")
    return charset


def charsetAppliesTo(name, version):
    """The object charset applies to vCard 2.1 and 3.0 (4.0 and iCalendar are UTF-8)."""
    return str(name).upper() == "VCARD" and version in ("2.1", "3.0")


def objectCharset(behavior, charset, validate):
    """
    Return the object charset to use for serializing with behavior: charset
    if it applies (vCard 2.1 or 3.0), else None.  Raises ValueError for a
    charset that isn't ASCII-compatible, and ValidationError, when validate is
    True, for one given for an object it doesn't apply to.
    """
    if charset is None:
        return None
    checkCharset(charset)
    if charsetAppliesTo(getattr(behavior, "name", ""), getattr(behavior, "versionString", None)):
        return charset
    if validate:
        name = getattr(behavior, "name", None)
        raise ValidationError(
            f"charset= doesn't apply to {name or 'this object'}, which is UTF-8",
            code="charset-not-allowed",
            property_name=name,
        )
    return None


def toVName(name, stripNum=0, upper=False):
    """
    Turn a Python name into an iCalendar style name, optionally uppercase and with characters stripped off.
    """
    if upper:
        name = name.upper()
    if stripNum != 0:
        name = name[:-stripNum]
    return name.replace("_", "-")


class ContentLine(VBase):  # pylint: disable=too-many-instance-attributes
    """
    Holds one content line for formats like vCard and vCalendar.

    For example::
      <SUMMARY{u'param1' : [u'val1'], u'param2' : [u'val2']}Bastille Day Party>

    @ivar name:
        The uppercased name of the contentline.
    @ivar params:
        A dictionary of parameters and associated lists of values (the list may
        be empty for empty parameters).
    @ivar value:
        The value of the contentline.  Setting it also makes encoded False,
        isNative True if it's a Python object that the behavior converts to
        text, and setInCode True.
    @ivar singletonparams:
        A list of parameters for which it's unclear if the string represents the
        parameter name or the parameter value. In vCard 2.1, "The value string
        can be specified alone in those cases where the value is unambiguous".
        This is crazy, but we have to deal with it.
    @ivar encoded:
        A boolean describing whether the data in the content line is encoded.
        Generally, text read from a serialized vCard or vCalendar should be
        considered encoded.  Data added programmatically should not be encoded.
    @ivar setInCode:
        Whether the value was set by the caller, not read from a file.  If so,
        serialize() may change the parameters to suit it.
    @ivar readTzid:
        The TZID of the time zone that the date-times read from a file were
        given, or None.  It doesn't apply to a floating one set since.
    @ivar fileTzid:
        The TZID the line had in the file, whether or not vobject has a time
        zone for it, or None.  It doesn't apply to a floating one set since.
    @ivar callerTzid:
        The TZID the caller set with tzid_param, which does apply to a floating
        date-time, or None.  Behaviors set params["TZID"] instead.
    @ivar lineNumber:
        An optional line number associated with the contentline.
    """

    setInCode = False  # for pickles from older versions
    readTzid = None
    fileTzid = None
    callerTzid = None

    def __init__(self, name, params, value, group=None, encoded=False, isNative=False, lineNumber=None, *args, **kwds):
        """
        Take output from parseLine, convert params list to dictionary.

        Group is used as a positional argument to match parseLine's return
        """
        super().__init__(group, *args, **kwds)

        self.name = name.upper()
        self.encoded = encoded
        self.params = {}
        self.singletonparams = []
        self.isNative = isNative
        self.lineNumber = lineNumber
        # (line endings, longest physical line in octets), recorded by the
        # reader for lexical checks; None for lines built in code.
        self.lexical = None
        self.__dict__["value"] = value
        self.__dict__["setInCode"] = not encoded

        def updateTable(x):
            if len(x) == 1:
                self.singletonparams += x
            else:
                paramlist = self.params.setdefault(x[0].upper(), [])
                paramlist.extend(x[1:])

        list(map(updateTable, params))
        if encoded and self.params.get("TZID"):
            self.fileTzid = self.params["TZID"][0]

    @property
    def value(self):
        # Kept in __dict__ under the same name, as when it was a plain
        # attribute, for copies and for pickles from older versions.
        return self.__dict__["value"]

    @value.setter
    def value(self, value):
        # Straight to __dict__: this runs several times for each line read or
        # written, and __setattr__() would look for parameter names.
        attributes = self.__dict__
        attributes["value"] = value
        attributes["encoded"] = False
        attributes["setInCode"] = True
        behavior = attributes["behavior"]
        if behavior is not None and behavior.hasNative and not isinstance(value, str):
            attributes["isNative"] = True

    def storeValue(self, value):
        """Change the value without changing anything else (internal)."""
        self.__dict__["value"] = value

    @classmethod
    def duplicate(cls, copyit):
        newcopy = cls("", {}, "")
        newcopy.copy(copyit)
        return newcopy

    def copy(self, copyit):
        super().copy(copyit)
        self.name = copyit.name
        self.storeValue(copy.copy(copyit.value))
        self.encoded = copyit.encoded
        self.setInCode = copyit.setInCode
        self.readTzid = copyit.readTzid
        self.fileTzid = copyit.fileTzid
        self.callerTzid = copyit.callerTzid
        self.params = copy.copy(copyit.params)
        for k, v in self.params.items():
            self.params[k] = copy.copy(v)
        self.singletonparams = copy.copy(copyit.singletonparams)
        self.lineNumber = copyit.lineNumber

    def __eq__(self, other):
        try:
            return (
                (self.name == other.name)
                and (self.params == other.params)
                and (self.singletonparams == other.singletonparams)
                and (self.value == other.value)
            )
        except AttributeError:
            return False

    def __getattr__(self, name):
        """
        Make params accessible via self.foo_param or self.foo_paramlist.

        Underscores, legal in python variable names, are converted to dashes,
        which are legal in IANA tokens.
        """
        try:
            if name.endswith("_param"):
                stripped_name = toVName(name, 6, True)
                if stripped_name in self.singletonparams:
                    return stripped_name
                else:
                    return self.params[stripped_name][0]
            elif name.endswith("_paramlist"):
                stripped_name = toVName(name, 10, True)
                if stripped_name in self.singletonparams:
                    return None
                else:
                    return self.params[stripped_name]
            else:
                raise AttributeError(name)
        except KeyError:
            raise AttributeError(name)

    def __setattr__(self, name, value):
        """
        Make params accessible via self.foo_param or self.foo_paramlist.

        Underscores, legal in python variable names, are converted to dashes,
        which are legal in IANA tokens.
        """
        if name.endswith("_param"):
            stripped_name = toVName(name, 6, True)
            if stripped_name == "TZID":
                self.callerTzid = value[0] if type(value) is list and value else value or None
            if value is None:
                if stripped_name not in self.singletonparams:
                    self.singletonparams.append(stripped_name)
            elif type(value) is list:
                self.params[stripped_name] = value
            else:
                self.params[stripped_name] = [value]
        elif name.endswith("_paramlist"):
            if value is None:
                raise TypeError(
                    f"{name} must be a list, not None; use {name[:-4]} = None for a parameter without a value"
                )
            if type(value) is list:
                stripped_name = toVName(name, 10, True)
                if stripped_name == "TZID":
                    self.callerTzid = value[0] if value else None
                self.params[stripped_name] = value
            else:
                raise TypeError(
                    f"{name} must be a list, not {type(value).__name__}; use {name[:-4]} to set a single value"
                )
        else:
            prop = getattr(self.__class__, name, None)
            if isinstance(prop, property):
                prop.fset(self, value)
            else:
                object.__setattr__(self, name, value)

    def __delattr__(self, name):
        if name.endswith("_param"):
            stripped_name = toVName(name, 6, True)
            if stripped_name == "TZID":
                self.callerTzid = None
            if stripped_name in self.singletonparams:
                self.singletonparams.remove(stripped_name)
            else:
                try:
                    del self.params[stripped_name]
                except KeyError:
                    raise AttributeError(stripped_name)
        elif name.endswith("_paramlist"):
            stripped_name = toVName(name, 10, True)
            if stripped_name == "TZID":
                self.callerTzid = None
            if stripped_name in self.singletonparams:
                raise AttributeError(f"{stripped_name} has no values; use {name[:-4]} to delete it")
            try:
                del self.params[stripped_name]
            except KeyError:
                raise AttributeError(stripped_name)
        else:
            try:
                object.__delattr__(self, name)
            except KeyError:
                raise AttributeError(name)

    def valueRepr(self):
        """
        Transform the representation of the value
        according to the behavior, if any.
        """
        v = self.value
        if self.behavior:
            v = self.behavior.valueRepr(self)
        return v

    def __str__(self):
        try:
            return f"<{self.name}{self.params}{self.singletonparams}{self.valueRepr()}>"
        except UnicodeEncodeError:
            return f"<{self.name}{self.params}{self.singletonparams}{self.valueRepr().encode('utf-8')}>"

    def __repr__(self):
        return self.__str__()

    def __unicode__(self):
        return f"<{self.name}{self.params}{self.singletonparams}{self.valueRepr()}>"

    def prettyPrint(self, level=0, tabwidth=3):
        pre = " " * level * tabwidth
        print(pre, self.name + ":", self.valueRepr())
        if self.params:
            print(pre, "params for ", self.name + ":")
            for k in self.params.keys():
                print(pre + (" " * tabwidth) + k + "=" + ",".join(self.params[k]))
        if self.singletonparams:
            print(pre + (" " * tabwidth) + ",".join(self.singletonparams))


class Component(VBase):
    """
    A complex property that can contain multiple ContentLines.

    For our purposes, a component must start with a BEGIN:xxxx line and end with
    END:xxxx, or have a PROFILE:xxx line if a top-level component.

    @ivar contents:
        A dictionary of lists of Component or ContentLine instances. The keys
        are the lowercased names of child ContentLines or Components.
        Note that BEGIN and END ContentLines are not included in contents.
    @ivar name:
        Uppercase string used to represent this Component, i.e VCARD if the
        serialized object starts with BEGIN:VCARD.
    @ivar useBegin:
        A boolean flag determining whether BEGIN: and END: lines should
        be serialized.
    """

    def __init__(self, name=None, *args, **kwds):
        super().__init__(*args, **kwds)
        self.contents = {}
        # Of its BEGIN line, if it was read
        self.lineNumber = None
        if name:
            self.name = name.upper()
            self.useBegin = True
        else:
            self.name = ""
            self.useBegin = False

        self.autoBehavior()

    @classmethod
    def duplicate(cls, copyit):
        newcopy = cls()
        newcopy.copy(copyit)
        return newcopy

    def copy(self, copyit):
        super().copy(copyit)

        # deep copy of contents
        self.contents = {}
        for key, lvalue in copyit.contents.items():
            newvalue = []
            for value in lvalue:
                newitem = value.duplicate(value)
                newvalue.append(newitem)
            self.contents[key] = newvalue

        self.name = copyit.name
        self.useBegin = copyit.useBegin
        self.lineNumber = copyit.lineNumber

    def setProfile(self, name):
        """
        Assign a PROFILE to this unnamed component.

        Used by vCard, not by vCalendar.
        """
        if self.name or self.useBegin:
            if self.name == name.upper():
                return
            raise ParseError(
                f"PROFILE is {name!r:.80}, but this component already has a PROFILE or uses BEGIN: it's a {self.name}",
                code="invalid-profile",
                property_name="PROFILE",
            )
        self.name = name.upper()

    def __getattr__(self, name):
        """
        For convenience, make self.contents directly accessible.

        Underscores, legal in python variable names, are converted to dashes,
        which are legal in IANA tokens.
        """
        # if the object is being re-created by pickle, self.contents may not
        # be set, don't get into an infinite loop over the issue
        if name == "contents":
            return object.__getattribute__(self, name)
        try:
            if name.endswith("_list"):
                return self.contents[toVName(name, 5)]
            children = self.contents[toVName(name)]
        except KeyError:
            raise AttributeError(name)

        return self._preferredChild(children)

    def _preferredChild(self, children):
        """
        Return the most preferred of children, which all have the same name.

        That's the first one, unless this is a vCard and a later one has a
        higher preference.
        """
        if len(children) > 1:
            preference = getattr(self.behavior, "preferenceOf", None)
            if preference and all(isinstance(child, ContentLine) for child in children):
                # vCard ranks run from 1 to 100. Keep the first line on ties.
                return min(children, key=lambda line: preference(line) or 101)
        return children[0]

    normal_attributes = ["contents", "name", "behavior", "parentBehavior", "group"]

    def __setattr__(self, name, value):
        """
        For convenience, make self.contents directly accessible.

        Underscores, legal in python variable names, are converted to dashes,
        which are legal in IANA tokens.
        """
        if name not in self.normal_attributes and name.lower() == name:
            if type(value) is list:
                if name.endswith("_list"):
                    name = name[:-5]
                self.contents[toVName(name)] = value
            elif name.endswith("_list"):
                raise TypeError(
                    f"{name} must be a list, not {type(value).__name__}; set {name[:-5]} to replace it with one value"
                )
            else:
                self.contents[toVName(name)] = [value]
        else:
            prop = getattr(self.__class__, name, None)
            if isinstance(prop, property):
                prop.fset(self, value)
            else:
                object.__setattr__(self, name, value)

    def __delattr__(self, name):
        try:
            if name not in self.normal_attributes and name.lower() == name:
                if name.endswith("_list"):
                    del self.contents[toVName(name, 5)]
                else:
                    del self.contents[toVName(name)]
            else:
                object.__delattr__(self, name)
        except KeyError:
            raise AttributeError(name)

    def getChildValue(self, childName, default=None, childNumber=None):
        """
        Return a child's value, or default if there's no such child.

        By default it's the same child as the attribute's, as in card.tel: the
        preferred one in a vCard, and the first one otherwise.  childNumber
        counts from the first, 0, whatever the preferences.
        """
        children = self.contents.get(toVName(childName))
        if children is None:
            return default
        if childNumber is None:
            return self._preferredChild(children).value
        return children[childNumber].value

    def add(self, objOrName, group=None):
        """
        Add objOrName to contents, set behavior if it can be inferred.

        If objOrName is a string, create an empty component or line based on
        behavior. If no behavior is found for the object, add a ContentLine.

        group is an optional prefix to the name of the object (see RFC 2425).
        """
        if isinstance(objOrName, VBase):
            obj = objOrName
            if self.behavior:
                obj.parentBehavior = self.behavior
                obj.autoBehavior(True)
        else:
            name = objOrName.upper()
            try:
                _id = self.behavior.knownChildren[name][2]
                behavior = getBehavior(name, _id)
                if behavior.isComponent:
                    obj = Component(name)
                else:
                    obj = ContentLine(name, [], "", group)
                obj.parentBehavior = self.behavior
                obj.behavior = behavior
                obj = obj.transformToNative()
            except (KeyError, AttributeError):
                obj = ContentLine(objOrName, [], "", group)
            if obj.behavior is None and self.behavior is not None and isinstance(obj, ContentLine):
                obj.parentBehavior = self.behavior
                obj.behavior = self.behavior.defaultBehavior
        self.contents.setdefault(obj.name.lower(), []).append(obj)
        return obj

    def remove(self, obj):
        """
        Remove obj from contents.

        If obj itself isn't there, remove the first child equal to it.
        """
        named = self.contents.get(obj.name.lower())
        if named:
            # Look for obj itself first: lines that differ only in their
            # group, such as two Apple X-ABLabels, are equal.
            index = next((i for i, child in enumerate(named) if child is obj), None)
            try:
                del named[named.index(obj) if index is None else index]
                if len(named) == 0:
                    del self.contents[obj.name.lower()]
            except ValueError:
                pass

    def getChildren(self):
        """
        Return an iterable of all children.
        """
        for objList in self.contents.values():
            yield from objList

    def components(self):
        """
        Return an iterable of all Component children.
        """
        return (i for i in self.getChildren() if isinstance(i, Component))

    def lines(self):
        """
        Return an iterable of all ContentLine children.
        """
        return (i for i in self.getChildren() if isinstance(i, ContentLine))

    def sortChildKeys(self):
        try:
            first = [s for s in self.behavior.sortFirst if s in self.contents]
        except AttributeError:
            first = []
        return first + sorted(k for k in self.contents if k not in first)

    def getSortedChildren(self):
        return [obj for k in self.sortChildKeys() for obj in self.contents[k]]

    def setBehaviorFromVersionLine(self, versionLine):
        """
        Set behavior if one matches name, versionLine.value.
        """
        v = getBehavior(self.name, versionLine.value)
        if v:
            self.setBehavior(v)

    def transformChildrenToNative(self):
        """Recursively replace children with their native representation, sorted for dependency order."""
        ctx = getattr(self.behavior, "transformContext", None)
        with ctx(self) if ctx is not None else contextlib.nullcontext():
            for childArray in (self.contents[k] for k in self.sortChildKeys()):
                for child in childArray:
                    child = child.transformToNative()
                    child.transformChildrenToNative()

    def transformChildrenFromNative(self, clearBehavior=True):
        """
        Recursively transform native children to vanilla representations.
        """
        for childArray in self.contents.values():
            for child in childArray:
                child = child.transformFromNative()
                child.transformChildrenFromNative(clearBehavior)
                if clearBehavior:
                    child.behavior = None
                    child.parentBehavior = None

    def __str__(self):
        if self.name:
            return f"<{self.name}| {self.getSortedChildren()}>"
        else:
            return f"<*unnamed*| {self.getSortedChildren()}>"

    def __repr__(self):
        return self.__str__()

    def prettyPrint(self, level=0, tabwidth=3):
        pre = " " * level * tabwidth
        print(pre, self.name)
        if isinstance(self, Component):
            for line in self.getChildren():
                line.prettyPrint(level + 1, tabwidth)


def valueProblem(obj, cause):
    """Say what's wrong with a property's value, or a component, that made cause be raised."""
    if isinstance(obj, ContentLine):
        msg = f"{obj.name}: invalid value {obj.value!r:.80}"
    else:
        msg = f"{obj.name}: can't be read"
    if isinstance(cause, VObjectError):
        return f"{msg}: {cause.msg}"
    if isinstance(cause, ValueError):
        return f"{msg}: {cause}"
    # Not one of the usual problems, so its type may matter
    return f"{msg}: {type(cause).__name__}: {cause}"


def unwritableValue(line, cause=None):
    """Return the NativeValueError to raise because line's Python value has an unsuitable type, or made cause be raised."""
    msg = f"{line.name}: can't write {line.value!r:.80}, a value of type {type(line.value).__name__}"
    if isinstance(line.value, bytes):
        msg += ", unless ENCODING says how"
    if isinstance(cause, ValueError):
        msg += f": {cause}"
    return NativeValueError(msg, line.lineNumber, code="invalid-value", property_name=line.name)


def unreadableValue(obj, cause, code="invalid-value"):
    """Return the InvalidValueError to raise because reading obj made cause be raised."""
    return InvalidValueError(
        valueProblem(obj, cause), getattr(obj, "lineNumber", None), code=code, property_name=obj.name
    )


# --------- Parsing functions and parseLine regular expressions ----------------

# Note that underscore is not legal for names, it's included because
# Lotus Notes uses it
P_NAME = "[a-zA-Z0-9_-]+"  # 1*(ALPHA / DIGIT / "-")
P_SAFE_CHAR = '[^";:,]'
P_QSAFE_CHAR = '[^"]'

# the combined Python string replacement and regex syntax is a little confusing;
# remember that {foobar} is replaced with patterns['foobar'], so for instance
# param_value is any number of safe_chars or any number of qsaf_chars surrounded
# by double quotes.
P_PARAM_VALUE = f' "{P_QSAFE_CHAR} * " | {P_SAFE_CHAR} * '

# get a tuple of two elements, one will be empty, the other will have the value
P_PARAM_VALUE_GROUPED = f' " ( {P_QSAFE_CHAR} * )" | ( {P_SAFE_CHAR} + ) '

# get a parameter and its values, without any saved groups.  Each "=value" or
# ",value" item starts at its "=" or ",", and an unquoted value stops at "="
# (which then starts the next item): the same strings match as when unquoted
# values could contain "=", but now in only one way, so a line that fails to
# match fails in linear time instead of exponential (#149).
P_PARAM = rf"""
; (?: {P_NAME} )                              # parameter name
(?: [=,] (?: "{P_QSAFE_CHAR}*" | [^";:,=]* ) )*   # =value and ,value items
"""

# get a parameter, saving groups for name, '=' presence, and value (value still needs parsing)
P_PARAMS_GROUPED = rf"""
; ( {P_NAME} )

(?: ( = )
    (
        (?:   (?: {P_PARAM_VALUE} ) )?   # 0 or more parameter values, multiple
        (?: , (?: {P_PARAM_VALUE} ) )*   # parameters are comma separated
    )
)?
"""

# get a full content line, break it up into group, name, parameters, and value
P_LINE = rf"""
^ ((?P<group> {P_NAME})\.)?(?P<name> {P_NAME}) # name group
  (?P<params> ;?(?: {P_PARAM} )* )             # params group (may be empty)
: (?P<value> .* )$                             # value group
"""

' "%(qsafe_char)s*" | %(safe_char)s* '  # what is this line?? - never assigned?

param_values_re = re.compile(P_PARAM_VALUE_GROUPED, re.VERBOSE)
params_re = re.compile(P_PARAMS_GROUPED, re.VERBOSE)
line_re = re.compile(P_LINE, re.DOTALL | re.VERBOSE)
begin_re = re.compile("BEGIN", re.IGNORECASE)


def parseParams(string):
    """
    Parse parameters
    """
    all_ = params_re.findall(string)
    allParameters = []
    for name, has_eq, values_str in all_:
        paramList = [name]
        for pair in param_values_re.findall(values_str):
            # pair looks like ('', value) or (value, '')
            if pair[0] != "":
                paramList.append(pair[0])
            else:
                paramList.append(pair[1])
        if has_eq and len(paramList) == 1:
            paramList.append("")
        allParameters.append(paramList)
    return allParameters


def parseLine(line, lineNumber=None):
    """
    Parse line
    """
    match = line_re.match(line)
    if match is None:
        raise ParseError(f"Failed to parse line: {line}", lineNumber, code="invalid-line")
    # Underscores are replaced with dash to work around Lotus Notes
    return (
        match.group("name").replace("_", "-"),
        parseParams(match.group("params")),
        match.group("value"),
        match.group("group"),
    )


# logical line regular expressions

P_LINEEND = r"(?:\r\n|\r|\n)"
P_WRAP = rf"{P_LINEEND} [\t ]"
P_LOGICALLINES = rf"""
(
   (?: [^\r\n] | {P_WRAP} )*
   (?: {P_LINEEND} | $ )
)
"""

P_WRAPOREND = rf"({P_WRAP} | {P_LINEEND} )"

wrap_re = re.compile(P_WRAPOREND, re.VERBOSE)
line_end_re = re.compile(P_LINEEND)
line_end_bytes_re = re.compile(rb"(\r\n|\r|\n)")
logical_lines_re = re.compile(P_LOGICALLINES, re.VERBOSE)

testLines = """
Line 0 text
 , Line 0 continued.
Line 1;encoding=quoted-printable:this is an evil=
 evil=
 format.
Line 2 is a new line, it does not start with whitespace.
"""


def getLogicalLines(fp, allowQP=True):  # pylint: disable=unused-argument
    """
    Iterate through a stream, yielding (logical line, line number) pairs.

    Unfolds vCard 3.0 / iCalendar folded lines (a line starting with a space
    or tab continues the one before), and vCard 2.1 quoted-printable soft
    line breaks (a line ending in "=", possibly followed by spaces or tabs,
    continues onto the next).  Soft line breaks are only joined for a
    property whose header declares quoted-printable
    (``ENCODING=QUOTED-PRINTABLE``, or a bare ``QUOTED-PRINTABLE``
    parameter).  Lines may end with CRLF, CR or LF.  The line number is
    that of the logical line's first physical line.

    A text stream gives ``str`` lines, a binary stream ``bytes`` lines.
    allowQP is accepted for compatibility and ignored: soft line breaks
    are always joined.  The quoted-printable values themselves are decoded
    once the whole component has been read.
    """
    data = fp.read()
    if isinstance(data, str):
        for buffer, line_number in logicalLineBuffers(data.encode("utf-8", "surrogateescape")):
            yield buffer.getvalue().decode("utf-8", "surrogateescape"), line_number
    else:
        for buffer, line_number in logicalLineBuffers(bytes(data)):
            yield buffer.getvalue(), line_number


def logicalLineBuffers(data):
    """
    Iterate through bytes, yielding (LogicalLineBuffer, line number) for
    each logical line; see getLogicalLines().  The buffer also has the
    logical line's header end and lexical facts (line endings, longest
    physical line).
    """
    logical_line_qp_encoded = False
    logical_line_buffer = LogicalLineBuffer()
    line_number = 0
    starting_line_number = 1
    after_blank_line = False

    pieces = line_end_bytes_re.split(data)
    # pieces alternates line, ending, line, ending, ..., line
    for index in range(0, len(pieces), 2):
        line = pieces[index]
        ending = pieces[index + 1] if index + 1 < len(pieces) else b""
        line_number += 1

        if len(line) == 0:
            # A blank line ends the logical line.  Radicale issue #1238 (our
            # radicale_1238_3 test) has blank lines after BASE64 photos; only
            # zero-length lines count, since the sample from Radicale issue
            # #1943 has a folded line of alternating SP and NBSP characters.
            if logical_line_buffer.length > 0:
                yield logical_line_buffer, starting_line_number
            starting_line_number = line_number
            logical_line_buffer = LogicalLineBuffer()
            logical_line_qp_encoded = False
            after_blank_line = True
            continue

        if logical_line_qp_encoded:
            # The previous line ended with a quoted-printable soft line
            # break: drop it, and append this line as it is (a leading
            # space here is part of the value, not folding).
            logical_line_buffer.drop_soft_break()
            logical_line_buffer.write(line)
        elif line[0] in b" \t" and (logical_line_buffer.length > 0 or after_blank_line):
            # A folded line.  (After a blank line, this continues an empty
            # line: the leading space or tab is still dropped.)
            logical_line_buffer.write(line[1:])
        else:
            # A new logical line: yield the one accumulated so far.
            if logical_line_buffer.length > 0:
                yield logical_line_buffer, starting_line_number
            starting_line_number = line_number
            logical_line_buffer = LogicalLineBuffer()
            logical_line_buffer.write(line)
        logical_line_buffer.note_physical_line(line, ending)

        # Still "after a blank line" until something is accumulated.
        after_blank_line = after_blank_line and logical_line_buffer.length == 0
        logical_line_qp_encoded = logical_line_buffer.qp_declared and logical_line_buffer.ends_with_soft_break()

    if logical_line_buffer.length > 0:
        yield logical_line_buffer, starting_line_number


def decodeHeader(data):
    """Decode a property header (or an early value): UTF-8, else latin-1."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


# Properties whose value readComponents() needs before the component ends.
EARLY_VALUES = ("BEGIN", "END", "VERSION", "PROFILE")


def bufferToContentLine(buffer, n, from_str):
    """
    Make a ContentLine from a logical line read as bytes.

    The name and parameters are decoded now; the value stays bytes (except
    for BEGIN, END, VERSION and PROFILE) until the component's values are
    decoded with their ENCODING and CHARSET (encodings.decodeComponent()).
    """
    raw = buffer.getvalue()
    end = buffer.header_end
    if end is None:
        text = raw.decode("utf-8", "surrogateescape") if from_str else decodeHeader(raw)
        raise ParseError(f"Failed to parse line: {text}", n, code="invalid-line")
    header = raw[:end]
    header_text = header.decode("utf-8", "surrogateescape") if from_str else decodeHeader(header)
    name, params, _value, group = parseLine(header_text + ":", n)
    value = raw[end + 1 :]
    if name.upper() in EARLY_VALUES:
        value = value.decode("utf-8", "surrogateescape") if from_str else decodeHeader(value)
    line = ContentLine(name, params, value, group, encoded=True, lineNumber=n)
    line.lexical = (frozenset(buffer.line_endings), buffer.longest_line)
    return line


def textLineToContentLine(text, n=None):
    return ContentLine(*parseLine(text, n), **{"encoded": True, "lineNumber": n})


_CARET_DECODE = {"n": "\n", "^": "^", "'": '"'}
_CARET_ESCAPE_RE = re.compile(r"\^([n^'])")


def caretDecode(value):
    """
    Decode RFC 6868's escapes in a parameter value: ^n is a line break, ^^
    is ^ and ^' is a double quote.  A ^ followed by anything else is left
    as it is.
    """
    if "^" not in value:
        return value
    return _CARET_ESCAPE_RE.sub(lambda m: _CARET_DECODE[m.group(1)], value)


def caretEncode(value):
    """
    Encode a parameter value with RFC 6868's escapes: ^ as ^^, a double
    quote as ^', and a line break (CRLF, CR or LF) as ^n.
    """
    value = value.replace("^", "^^").replace('"', "^'")
    return value.replace("\r\n", "^n").replace("\r", "^n").replace("\n", "^n")


def usesCaretEscaping(line):
    """True if line's parameter values use RFC 6868 (iCalendar 2.0, vCard 4.0)."""
    return getattr(getattr(line, "parentBehavior", None), "paramCaretEscaping", False)


def decodeCaretParameters(component):
    """Decode RFC 6868 escapes in the parameters of component's lines, where they apply."""
    for child in component.getChildren():
        if isinstance(child, Component):
            decodeCaretParameters(child)
        elif usesCaretEscaping(child):
            for name, values in child.params.items():
                if any("^" in str(v) for v in values):
                    child.params[name] = [caretDecode(v) for v in values]


def dquoteEscape(param):
    """
    Return param, or "param" if ',' or ';' or ':' is in param.

    A double quote or a line break can't be written in a parameter value
    (without RFC 6868's escapes; see caretEncode()), so either raises.
    """
    if param.find('"') >= 0:
        raise SerializationError("Double quotes aren't allowed in parameter values.", code="invalid-parameter")
    if "\n" in param or "\r" in param:
        raise SerializationError("Line breaks aren't allowed in parameter values.", code="invalid-parameter")
    for char in ",;:":
        if param.find(char) >= 0:
            return '"' + param + '"'
    return param


def foldOneLine(outbuf, input_, lineLength=75):
    """
    Folding line procedure that ensures multi-byte utf-8 sequences are not
    broken across lines

    TO-DO: This all seems odd. Is it still needed, especially in python3?

    For bytes output (a ByteSink or binary stream), the line is written as
    UTF-8 bytes; see foldBytes().
    """
    if isinstance(outbuf, ByteSink) or isBinaryStream(outbuf):
        foldBytes(outbuf, [(input_, "utf-8")], lineLength)
        return

    def write_to_outbuf(text):
        # TODO: remove py2
        try:
            outbuf.write(bytes(text, "UTF-8"))
        except Exception:  # pylint: disable=broad-exception-caught
            # fall back on py2 syntax
            outbuf.write(text)

    if len(to_basestring(input_)) < lineLength:
        # Optimize for unfolded line case
        write_to_outbuf(text=input_)

    else:
        # Cut the UTF-8 octets into physical lines and write each line in
        # one go (writing one character at a time made large values, such
        # as base64 attachments, take seconds).  A cut never falls on a
        # continuation octet (0b10xxxxxx), so no character is split.
        data = to_basestring(input_)
        length = len(data)
        start = 0
        counter = 0  # octets on the current physical line
        room = lineLength
        while length - start > room:
            # Take as many whole characters as fit on this line.
            cut = start + room
            while cut > start and data[cut] & 0xC0 == 0x80:
                cut -= 1
            # The next character does not fit: fold before it and write it
            # on the new line even if it is longer than the line, as the
            # character-at-a-time folding always did.
            end = cut + 1
            while end < length and data[end] & 0xC0 == 0x80:
                end += 1
            outbuf.write(data[start:cut].decode("utf-8") + "\r\n " + data[cut:end].decode("utf-8"))
            counter = 1 + end - cut  # one for the space
            start = end
            room = max(lineLength - counter, 0)
        outbuf.write(data[start:].decode("utf-8"))
    write_to_outbuf(text="\r\n")


def foldBytes(outbuf, parts, lineLength=75, line=None):
    """
    Write one logical line as bytes, folded so no physical line is longer
    than lineLength octets.

    parts is a list of (text, charset): e.g. the header in UTF-8 and the
    value in its CHARSET.  Folding counts each character's octets in its own
    charset and only falls between characters, so a multi-byte character
    is never split.  A character a charset can't encode raises
    SerializationError.
    """
    pieces = []
    total = 0
    for text, charset in parts:
        try:
            data = text.encode(charset)
        except (LookupError, ValueError) as ex:
            name = line.name if line is not None else "line"
            number = line.lineNumber if line is not None else None
            raise SerializationError(
                f"Can't encode {name} as {charset}: {ex}",
                number,
                code="invalid-charset",
                property_name=line.name if line is not None else None,
            ) from ex
        pieces.append((text, charset, data))
        total += len(data)
    if total < lineLength:
        outbuf.write(b"".join(data for _, _, data in pieces) + b"\r\n")
        return
    counter = 0
    for text, charset, data in pieces:
        if len(data) == len(text):
            # One octet per character: no character can be split.
            sizes = None
        else:
            encoder = codecs.getincrementalencoder(charset)()
            sizes = [encoder.encode(char) for char in text]
            tail = encoder.encode("", final=True)
            if tail:
                sizes[-1] += tail
        if sizes is None:
            # Write as much of the line as fits at once, not octet by octet.
            start = 0
            while start < len(data):
                if counter >= lineLength:
                    outbuf.write(b"\r\n ")
                    counter = 1  # one for the space
                # At least one octet, so a lineLength of 1 still advances.
                piece = data[start : start + max(lineLength - counter, 1)]
                outbuf.write(piece)
                counter += len(piece)
                start += len(piece)
            continue
        for chunk in sizes:
            if counter + len(chunk) > lineLength:
                outbuf.write(b"\r\n ")
                counter = 1  # one for the space
            outbuf.write(chunk)
            counter += len(chunk)
    outbuf.write(b"\r\n")


def defaultSerialize(obj, buf, lineLength, add_implicit=True, conform=True):
    """
    Encode and fold obj and its children, write to buf or return a string.

    add_implicit and conform are passed on to the children's serialize().
    """
    outbuf = buf or io.StringIO()

    def headerToken(value, kind="name"):
        """value, if it's a valid name for the header; else raise SerializationError."""
        if not isinstance(value, str) or re.fullmatch(P_NAME, value) is None:
            raise SerializationError(
                f"invalid {kind} {value!r}: use only letters, digits, '-', and '_'", code="invalid-name"
            )
        return value

    if isinstance(obj, Component):
        if obj.group is None:
            groupString = ""
        else:
            groupString = headerToken(obj.group, "group") + "."
        if obj.useBegin:
            foldOneLine(outbuf, f"{groupString}BEGIN:{headerToken(obj.name)}", lineLength)
        for child in obj.getSortedChildren():
            # validate is recursive, we only need to validate once
            child.serialize(outbuf, lineLength, validate=False, add_implicit=add_implicit, conform=conform)
        if obj.useBegin:
            foldOneLine(outbuf, f"{groupString}END:{headerToken(obj.name)}", lineLength)

    elif isinstance(obj, ContentLine):
        # Bytes are never already encoded, even if the value they replaced was.
        if isinstance(obj.value, bytes):
            obj.encoded = False
        startedEncoded = obj.encoded
        if obj.behavior and not startedEncoded:
            try:
                convertValue(obj.behavior.encode, obj)
            except (AttributeError, TypeError, ValueError) as e:
                raise unwritableValue(obj, e) from e

        s = io.StringIO()

        if obj.group is not None:
            s.write(headerToken(obj.group, "group") + ".")
        s.write(str_(headerToken(obj.name).upper()))
        for param in obj.singletonparams:
            headerToken(param, "parameter")
            try:
                s.write(f";{param}")
            except (UnicodeDecodeError, UnicodeEncodeError):
                s.write(f";{param.encode('utf-8')}")
        keys = sorted(obj.params.keys())
        caret = usesCaretEscaping(obj)
        for key in keys:
            headerToken(key, "parameter name")
            paramstr = ",".join(dquoteEscape(caretEncode(p) if caret else p) for p in obj.params[key])
            try:
                s.write(f";{key}={paramstr}")
            except (UnicodeDecodeError, UnicodeEncodeError):
                s.write(f";{key}={paramstr.encode('utf-8')}")
        s.write(":")
        binary = isinstance(outbuf, ByteSink)
        default_charset = (outbuf.charset if binary else None) or "utf-8"
        try:
            transfer = encodings.transferEncoding(obj)
            if transfer == encodings.QUOTED_PRINTABLE:
                encoded = encodings.encodeQuotedPrintable(obj, obj.value, default_charset)
                if binary:
                    text = io.StringIO()
                    encodings.foldQuotedPrintable(text, s.getvalue(), encoded)
                    outbuf.write(text.getvalue().encode("utf-8"))
                else:
                    encodings.foldQuotedPrintable(outbuf, s.getvalue(), encoded)
            elif binary:
                value = obj.value
                if isinstance(value, str) and ("\n" in value or "\r" in value):
                    raise SerializationError(
                        f"{obj.name} has a line break that can't be written",
                        obj.lineNumber,
                        code="line-break-not-allowed",
                        property_name=obj.name,
                    )
                # Base64 is ASCII; other values are written in their CHARSET.
                charset = "ascii" if transfer is not None else obj.params.get("CHARSET", [default_charset])[0]
                foldBytes(outbuf, [(s.getvalue(), "utf-8"), (str(value), charset)], lineLength, obj)
            else:
                if isinstance(obj.value, str) and ("\n" in obj.value or "\r" in obj.value):
                    # A raw line break would end the line early, so the rest
                    # of the value would be read as new properties.
                    raise SerializationError(
                        f"{obj.name} has a line break that can't be written",
                        obj.lineNumber,
                        code="line-break-not-allowed",
                        property_name=obj.name,
                    )
                try:
                    s.write(f"{obj.value}")
                except (UnicodeDecodeError, UnicodeEncodeError):
                    s.write(f"{obj.value.encode('utf-8')}")
                foldOneLine(outbuf, s.getvalue(), lineLength)
        finally:
            if obj.behavior and not startedEncoded:
                convertValue(obj.behavior.decode, obj)

    return buf or outbuf.getvalue()


class Stack:
    def __init__(self):
        self.stack = []

    def __len__(self):
        return len(self.stack)

    def top(self):
        if len(self) == 0:
            return None
        else:
            return self.stack[-1]

    def topName(self):
        if len(self) == 0:
            return None
        else:
            return self.stack[-1].name

    def modifyTop(self, item):
        top = self.top()
        if top:
            top.add(item)
        else:
            new = Component()
            self.push(new)
            new.add(item)  # add sets behavior for item and children

    def push(self, obj):
        self.stack.append(obj)

    def pop(self):
        return self.stack.pop()


def readInput(streamOrString):
    """
    Return (data as bytes, whether the input was text) for readComponents().

    Accepts str, bytes, bytearray, or a text or binary stream.  Text is
    encoded as UTF-8.  For bytes, a UTF-8 byte order mark is dropped, and a
    UTF-16 or UTF-32 one means the whole input is decoded with it first
    (and then treated as text).
    """
    if isinstance(streamOrString, (str, bytes, bytearray, memoryview)):
        data = streamOrString
    else:
        data = streamOrString.read()
    if isinstance(data, str):
        return data.removeprefix("\ufeff").encode("utf-8", "surrogateescape"), True
    data = bytes(data)
    for bom, codec in (
        (codecs.BOM_UTF32_LE, "utf-32"),
        (codecs.BOM_UTF32_BE, "utf-32"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if data.startswith(bom):
            return data.decode(codec).encode("utf-8", "surrogateescape"), True
    if data.startswith(codecs.BOM_UTF8):
        data = data[len(codecs.BOM_UTF8) :]
    return data, False


# True while readComponents() decodes a component read with validate=True, so
# behaviors can reject what lenient reading would repair.
strictReading = contextvars.ContextVar("strictReading", default=False)


def readComponents(
    streamOrString,
    validate=False,
    transform=True,
    ignoreUnreadable=False,
    allowQP=False,  # pylint: disable=unused-argument
    max_nesting=DEFAULT_MAX_NESTING,
    fallback_charsets=None,
    charset=None,
):
    """
    Generate one Component at a time from a stream.

    streamOrString may be str, bytes, bytearray, or a text or binary
    stream.  With bytes, each property's value is decoded with its CHARSET
    if it has one, else as UTF-8, else with fallback_charsets: a list of
    charset names, or a function taking the component and returning one.
    By default the list comes from hints about the producer (Outlook:
    cp1252; Apple: mac_roman), then cp1252; latin-1 is the last resort.  A
    value that can't be decoded with its CHARSET falls back with a warning,
    or raises ParseError when validate is True.  With str input, values
    without a transfer encoding are already text, and CHARSET is ignored
    for them.  allowQP is accepted and ignored.

    charset is the object's charset, as in a MIME Content-Type, for bytes
    input: it's used for vCard 3.0 cards, and for vCard 2.1 values without
    their own CHARSET, before UTF-8.  It must be ASCII-compatible
    (ValueError otherwise).  For vCard 4.0 and iCalendar, which are UTF-8,
    it's ignored, or raises ValidationError when validate is True.  It's ignored
    for str input, which is already text.
    """
    if charset is not None:
        checkCharset(charset)
    data, from_str = readInput(streamOrString)

    def decode(component):
        object_charset = None
        if charset is not None and not from_str:
            version = next((line.value for line in component.lines() if line.name == "VERSION"), None)
            if charsetAppliesTo(component.name, version):
                object_charset = charset
            elif validate:
                raise ValidationError(
                    " ".join(filter(None, ["charset= doesn't apply to", component.name, version])) + ", which is UTF-8",
                    component.lineNumber,
                    code="charset-not-allowed",
                    property_name=component.name,
                )
        encodings.decodeComponent(component, from_str, fallback_charsets, strict=validate, charset=object_charset)

    try:  # pylint: disable=too-many-nested-blocks
        stack = Stack()
        versionLine = None
        n = 0
        for buffer, n in logicalLineBuffers(data):
            if ignoreUnreadable:
                try:
                    vline = bufferToContentLine(buffer, n, from_str)
                except VObjectError as e:
                    # The text can be personal data, so it's only logged at DEBUG
                    logger.error("Skipped line %s: it can't be parsed", n)
                    logger.debug("Skipped line %s, message: %r", n, e.msg[:MAX_LOGGED_TEXT])
                    continue
            else:
                vline = bufferToContentLine(buffer, n, from_str)
            if vline.name == "VERSION":
                versionLine = vline
                stack.modifyTop(vline)
            elif vline.name == "BEGIN":
                if len(stack) >= max_nesting:
                    raise UnsupportedError(
                        f"Component nesting depth exceeds requested maximum of {max_nesting} levels",
                        n,
                        code="nested-too-deeply",
                    )
                component = Component(vline.value, group=vline.group)
                component.lineNumber = n
                stack.push(component)
            elif vline.name == "PROFILE":
                if not stack.top():
                    stack.push(Component())
                try:
                    stack.top().setProfile(vline.value)
                except ParseError as e:
                    e.locate(vline)
                    raise
            elif vline.name == "END":
                if len(stack) == 0:
                    raise ParseError(
                        f"Attempted to end the {vline.value} component but it was never opened",
                        n,
                        code="unopened-component",
                    )

                if vline.value.upper() == stack.topName():  # START matches END
                    if len(stack) == 1:
                        component = stack.pop()
                        decode(component)
                        token = strictReading.set(validate)
                        try:
                            if versionLine is not None:
                                component.setBehaviorFromVersionLine(versionLine)
                            else:
                                behavior = getBehavior(component.name)
                                if behavior:
                                    component.setBehavior(behavior)
                            if component.behavior is not None:
                                decodeCaretParameters(component)
                                component.behavior.after_read(component)
                        finally:
                            strictReading.reset(token)
                        if validate:
                            component.validate(raiseException=True)
                        if transform:
                            component.transformChildrenToNative()
                        yield component  # EXIT POINT
                    else:
                        stack.modifyTop(stack.pop())
                else:
                    raise ParseError(f"{stack.topName()} component wasn't closed", n, code="unclosed-component")
            else:
                stack.modifyTop(vline)  # not a START or END line
        if stack.top():
            if stack.topName() is None:
                logger.warning("Top level component was never named")
            elif stack.top().useBegin:
                raise ParseError(f"Component {stack.topName()} was never closed", n, code="unclosed-component")
            component = stack.pop()
            decode(component)
            yield component

    except ParseError as e:
        e.inputs = streamOrString
        raise


def readOne(
    stream, validate=False, transform=True, ignoreUnreadable=False, allowQP=False, fallback_charsets=None, charset=None
):
    """
    Return the first component from stream (see readComponents()).
    """
    try:
        return next(
            readComponents(
                stream,
                validate,
                transform,
                ignoreUnreadable,
                allowQP,
                fallback_charsets=fallback_charsets,
                charset=charset,
            )
        )
    except StopIteration:
        # An empty (or whitespace-only) stream yields no components; report it
        # as a parse error instead of letting a bare StopIteration escape.
        raise ParseError("No components in stream", code="no-components")


# --------------------------- version registry ---------------------------------
__behaviorRegistry = {}


def registerBehavior(behavior, name=None, default=False, id_=None):
    """
    Register the given behavior.

    If default is True (or if this is the first version registered with this
    name), the version will be the default if no id is given.
    """
    if not name:
        name = behavior.name.upper()
    if id_ is None:
        id_ = behavior.versionString
    if name in __behaviorRegistry:
        if default:
            __behaviorRegistry[name].insert(0, (id_, behavior))
        else:
            __behaviorRegistry[name].append((id_, behavior))
    else:
        __behaviorRegistry[name] = [(id_, behavior)]


def getBehavior(name, id_=None):
    """
    Return a matching behavior if it exists, or None.

    If id is None, return the default for name.
    """
    name = name.upper()
    if name in __behaviorRegistry:
        if id_:
            for n, behavior in __behaviorRegistry[name]:
                if n == id_:
                    return behavior

        return __behaviorRegistry[name][0][1]
    return None


def newFromBehavior(name, id_=None):
    """
    Given a name, return a behaviored ContentLine or Component.
    """
    name = name.upper()
    behavior = getBehavior(name, id_)
    if behavior is None:
        raise VObjectError(f"unknown component or property name {name!r:.80}", code="unknown-behavior")
    if behavior.isComponent:
        obj = Component(name)
    else:
        obj = ContentLine(name, [], "")
    obj.behavior = behavior
    obj.isNative = False
    return obj


def isTextValue(line):
    """
    Return True unless line's value type is something other than TEXT.

    The type is the VALUE parameter's, else the property's default where
    the line's component behavior defines one (vCard 4.0: e.g. PHOTO and
    URL are URIs), else TEXT.  Backslash escaping belongs to the TEXT value
    type only, so a value such as a URI is read and written as it is,
    commas and all (#169).  The behavior's escapedTypes has the exceptions.
    """
    values = line.params.get("VALUE")
    if values:
        return str(values[0]).upper() == "TEXT"
    component = getattr(line, "parentBehavior", None)
    default = getattr(component, "defaultValueType", None)
    return default is None or default(line) in component.escapedTypes


def backslashEscape(s):
    s = s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return s.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def get_product_id():
    """Return package's PRODID value.

    Created and cached the first time this is called.  The local import
    avoids a circular reference, which is here because setuptools needs
    VERSION directly in __init__.py.  See Github issue #121."""
    if not hasattr(get_product_id, "product_id"):
        # pylint: disable=R0401
        from . import VERSION

        get_product_id.product_id = f"-//PYVOBJECT//NONSGML Version {VERSION}//EN"

    return get_product_id.product_id
