from . import base
from .errors import NativeValueError, ValidationError


# ------------------------ Abstract class for behavior --------------------------
class Behavior:
    """
    Behavior (validation, encoding, and transformations) for vobjects.

    Abstract class to describe vobject options, requirements and encodings.

    Behaviors are used for root components like VCALENDAR, for subcomponents
    like VEVENT, and for individual lines in components.

    Behavior subclasses are not meant to be instantiated, all methods should
    be classmethods.

    @cvar name:
        The uppercase name of the object described by the class, or a generic
        name if the class defines behavior for many objects.
    @cvar description:
        A brief excerpt from the RFC explaining the function of the component or
        line.
    @cvar versionString:
        The string associated with the component, for instance, 2.0 if there's a
        line like VERSION:2.0, an empty string otherwise.
    @cvar knownChildren:
        A dictionary with uppercased component/property names as keys and a
        tuple (min, max, id) as value, where id is the id used by
        L{registerBehavior}, min and max are the limits on how many of this child
        must occur.  None is used to denote no max or no id.
    @cvar quotedPrintable:
        A boolean describing whether the object should be encoded and decoded
        using quoted printable line folding and character escaping.
    @cvar defaultBehavior:
        Behavior to apply to ContentLine children when no behavior is found.
    @cvar hasNative:
        A boolean describing whether the object can be transformed into a more
        Pythonic object.
    @cvar isComponent:
        A boolean, True if the object should be a Component.
    @cvar sortFirst:
        The lower-case list of children which should come first when sorting.
    @cvar allowGroup:
        Whether or not vCard style group prefixes are allowed.
    """

    name = ""
    description = ""
    versionString = ""
    knownChildren = {}
    quotedPrintable = False
    defaultBehavior = None
    hasNative = False
    isComponent = False
    # True where parameter values use RFC 6868's ^-escapes (^n, ^^, ^'):
    # iCalendar 2.0 and vCard 4.0.
    paramCaretEscaping = False
    allowGroup = False
    forceUTC = False
    sortFirst = []
    # The exception code for a value that can't be made native: see vobject.errors
    invalidValueCode = "invalid-value"

    def __init__(self):
        raise TypeError("Behavior classes aren't instantiated: use the class itself")

    @classmethod
    def validate(cls, obj, raiseException=False, complainUnrecognized=False):
        """Check if the object satisfies this behavior's requirements.

        @param obj:
            The L{ContentLine<base.ContentLine>} or
            L{Component<base.Component>} to be validated.
        @param raiseException:
            If True, raise a L{errors.ValidationError} on validation failure.
            Otherwise return a boolean.
        @param complainUnrecognized:
            If True, fail to validate if an uncrecognized parameter or child is
            found.  Otherwise log the lack of recognition.

        """
        if not isinstance(obj, base.VBase):
            raise TypeError(f"expected a Component or ContentLine, not {type(obj).__name__}")
        # NICKNAME, CATEGORIES, UID and PRODID share iCalendar's behaviors, so
        # whether a line may have a group also depends on the object it's in.
        allowGroup = cls.allowGroup or getattr(obj.parentBehavior, "allowGroup", False)
        if obj.group is not None and not allowGroup:
            if not raiseException:
                return False
            raise ValidationError(
                f"{obj.name} has a group, but this object doesn't support groups",
                getattr(obj, "lineNumber", None),
                code="group-not-allowed",
                property_name=obj.name,
            )
        if isinstance(obj, base.ContentLine):
            return cls.lineValidate(obj, raiseException, complainUnrecognized)
        else:
            keys = {}
            for child in obj.getChildren():
                if not child.validate(raiseException, complainUnrecognized):
                    return False
                keys.setdefault(child.name.upper(), {}).setdefault(cls.cardinalityKey(child), child)
            count = {name: len(found) for name, found in keys.items()}
            for key, val in cls.knownChildren.items():
                if count.get(key, 0) < val[0]:
                    if raiseException:
                        raise ValidationError(
                            f"{cls.name} components must contain at least {val[0]} {key}",
                            getattr(obj, "lineNumber", None),
                            code="missing-required",
                            property_name=key,
                        )
                    return False
                if val[1] and count.get(key, 0) > val[1]:
                    if raiseException:
                        extra = list(keys[key].values())[val[1]]
                        raise ValidationError(
                            f"{cls.name} components cannot contain more than {val[1]} {key}",
                            getattr(extra, "lineNumber", None),
                            code="too-many",
                            property_name=key,
                        )
                    return False
            return True

    @classmethod
    def cardinalityKey(cls, child):
        """
        Return what makes child a separate property when counting children
        against knownChildren's limits: by default, every instance is.
        (vCard 4.0 counts instances sharing an ALTID as one.)
        """
        return id(child)

    @classmethod
    def after_read(cls, obj):
        """
        Adjust obj, a component readComponents() has just read and given
        this behavior, before it's validated or transformed.  The default
        does nothing.
        """

    @classmethod
    def conform(cls, obj, transfer_encoding="8bit", output="str", charset=None):
        """
        Make obj conform to this behavior's spec before serializing it with
        ``conform=True``.  transfer_encoding is serialize()'s ("8bit" or
        "qp"); output is "str" or "bytes", and charset the object charset
        for bytes output (None for UTF-8).

        Change what doesn't conform but has a valid equivalent, such as a
        parameter spelling, and return a function that undoes the changes,
        so serializing doesn't change obj.  The default changes nothing.
        """
        return lambda: None

    @classmethod
    def lineValidate(cls, line, raiseException, complainUnrecognized):
        """Examine a line's parameters and values, return True if valid."""
        return True

    @classmethod
    def decode(cls, line):
        if line.encoded:
            line.encoded = 0

    @classmethod
    def encode(cls, line):
        if not line.encoded:
            line.encoded = 1

    @classmethod
    def transformToNative(cls, obj):
        """
        Turn a ContentLine or Component into a Python-native representation.

        If appropriate, turn dates or datetime strings into Python objects.
        Components containing VTIMEZONEs turn into VtimezoneComponents.

        """
        return obj

    @classmethod
    def transformFromNative(cls, obj):
        """
        Inverse of transformToNative.
        """
        raise NativeValueError("No transformFromNative defined", code="invalid-value")

    @classmethod
    def writeNativeValues(cls, obj):
        """
        Before writing obj, replace any Python-native values its version
        writes as text (e.g. a vCard BDAY given as a datetime.date), and
        return a function that puts them back, or None if nothing changed.
        Runs whatever conform= says: a native value can't be written as it is.
        """
        return None

    @classmethod
    def generateImplicitParameters(cls, obj):
        """Generate any required information that don't yet exist."""

    @classmethod
    def serialize(cls, obj, buf, lineLength, validate=True, *args, **kwargs):
        """
        Set implicit parameters, do encoding, return unicode string.

        If validate is True, raise ValidationError if the line doesn't validate
        after implicit parameters are generated.

        Default is to call base.defaultSerialize.

        The add_implicit and conform keywords (see base.VBase.serialize)
        arrive in kwargs; with add_implicit=False, implicit parameters
        aren't generated.
        """
        add_implicit = kwargs.pop("add_implicit", True)
        conform = kwargs.pop("conform", True)
        if add_implicit:
            cls.generateImplicitParameters(obj)
        if validate:
            cls.validate(obj, raiseException=True)

        if obj.isNative:
            transformed = obj.transformFromNative()
            undoTransform = True
        else:
            transformed = obj
            undoTransform = False

        out = base.defaultSerialize(transformed, buf, lineLength, add_implicit=add_implicit, conform=conform)
        if undoTransform:
            obj.transformToNative()
        return out

    @classmethod
    def valueRepr(cls, line):
        """return the representation of the given content line value"""
        return line.value
