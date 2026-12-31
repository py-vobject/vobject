"""
``vobject diff`` (and ``ics_diff``): compare two iCalendar, vCalendar or vCard files.

``diff()`` returns a list of ``Change`` objects, and ``format_changes()``
turns them into text.  Objects are matched before they're compared, so their
order in the files doesn't matter:

- calendar components by UID and RECURRENCE-ID (a VTIMEZONE by TZID);
- vCards by UID, else by identical content, else by FN, with EMAIL or TEL if
  several cards have the same one;
- what has no identity, such as alarms and repeated properties, by content:
  identical ones first, then the most similar.

There are two modes, which differ only in how two properties are compared.
The default leaves out differences that don't change the meaning.  Exact mode
reports everything that's kept when a file is read, which doesn't include line
folding, line endings, or the case of names.
"""

import datetime
import re
import sys
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass

import vobject
from vobject.base import Component
from vobject.cli import _common
from vobject.icalendar import timedeltaToString

# About the file, not what it describes: only compared in exact mode.
METADATA = frozenset({"VERSION", "PRODID", "DTSTAMP"})

# Comparing every pair takes time quadratic in their number, so with more pairs
# than this, similar components without an identity aren't looked for.
MAX_SIMILAR_PAIRS = 10_000


@dataclass(frozen=True, eq=False)
class Change:
    """
    One difference between two files.

    ``kind`` is "added", "removed", "changed" or, in exact mode, "reordered".
    ``path`` holds the components the change is in, outermost first (those of
    the first file).  ``name`` is the name of the property or component.

    ``old`` and ``new`` are the ``ContentLine`` or ``Component`` in the first
    and second file, or None if it isn't there.  For "reordered" they're
    lists: everything with that name that is in both files, in each one's order.
    """

    kind: str
    path: tuple
    name: str
    old: object = None
    new: object = None


def diff(left, right, exact=False, ignore=()):
    """
    Compare two objects, or two lists of objects, as ``readOne()`` and
    ``readComponents()`` return them.  Return a list of ``Change``, empty if
    they match.

    ignore is a list of property names to leave out of the comparison.

    Raise ValueError if they can't be compared: a vCard and a calendar.
    """
    left = [left] if isinstance(left, Component) else list(left)
    right = [right] if isinstance(right, Component) else list(right)
    left_names, right_names = ({obj.name for obj in side} for side in (left, right))
    if left_names and right_names and not left_names & right_names:
        raise ValueError(f"can't compare {'/'.join(sorted(left_names))} with {'/'.join(sorted(right_names))}")
    return _Comparison(exact, ignore).compare(left, right)


# --------------------------------------------------------------------- values


def _value_key(value):
    """A hashable stand-in for a property's value: equal if the values are the same."""
    if isinstance(value, (str, bytes, datetime.timedelta)):
        return value
    if isinstance(value, (datetime.datetime, datetime.date)):
        # Not the object: datetimes in different zones can be equal.
        return (type(value).__name__, value.isoformat())
    if isinstance(value, (list, tuple)):
        return ("list", tuple(_value_key(v) for v in value))
    if hasattr(value, "_order"):  # Name and Address
        parts = [getattr(value, name) for name in value._order] + list(value.extra)
        return (type(value).__name__, _value_key(parts))
    return (type(value).__name__, str(value))


def _params(line):
    """A line's parameters as they were in the file, without vobject's own."""
    params = {name: list(values) for name, values in line.params.items() if not name.startswith("X-VOBJ-")}
    for tzid in line.params.get("X-VOBJ-ORIGINAL-TZID", ()):
        params["TZID"] = tzid if isinstance(tzid, list) else [tzid]
    return params


def _instant(value):
    """A RECURRENCE-ID as text that doesn't depend on its time zone."""
    if isinstance(value, datetime.datetime) and value.utcoffset() is not None:
        # Not astimezone(), which fails near the years 1 and 9999
        return "utc", value.replace(tzinfo=None) - datetime.datetime.min - value.utcoffset()
    return _value_key(value)


def _text(component, name):
    """The text of a component's first property with this name, or None."""
    lines = component.contents.get(name)
    return str(lines[0].value).strip() or None if lines else None


def _identity(component):
    """What identifies a component in any file, or None."""
    if component.name == "VTIMEZONE":
        tzid = _text(component, "tzid")
        return tzid and (component.name, tzid)
    uid = _text(component, "uid")
    if uid is None:
        return None
    recurrence_id = component.contents.get("recurrence-id")
    return component.name, uid, _instant(recurrence_id[0].value) if recurrence_id else None


# ------------------------------------------------------------------- matching


class _Matcher:
    """Pairs up two lists in steps, each by a different key."""

    def __init__(self, left, right):
        self.left = list(left)
        self.right = list(right)
        self.pairs = []

    def by(self, left_key, right_key=None, unique=False, allowed=None):
        """
        Pair the items left over that have the same key; None never matches.

        With unique, only if no other item on either side has that key.
        allowed(left, right) can refuse a pair.
        """
        right_keys = [(right_key or left_key)(item) for item in self.right]
        left_keys = [left_key(item) for item in self.left]
        candidates = {}
        for i, key in enumerate(right_keys):
            if key is not None:
                candidates.setdefault(key, []).append(i)
        counts = Counter(left_keys) if unique else {}
        for found in candidates.values():
            found.reverse()  # so that pop() takes the first
        left_over, used = [], set()
        for item, key in zip(self.left, left_keys):
            found = candidates.get(key) if key is not None else None
            if (
                not found
                or (unique and (len(found) > 1 or counts[key] > 1))
                or (allowed and not allowed(item, self.right[found[-1]]))
            ):
                left_over.append(item)
                continue
            index = found.pop()
            used.add(index)
            self.pairs.append((item, self.right[index]))
        self.left = left_over
        self.right = [item for i, item in enumerate(self.right) if i not in used]


def _may_match(left, right):
    """False for two components with different identities."""
    return _identity(left) is None or _identity(right) is None


class _Line:
    """
    A property, with what the comparison needs to know about its group.

    In vCards, a group such as ``item1`` ties properties together: a URL and
    its X-ABLabel.  Its name means nothing, so the default mode compares what
    is tied together.  One property of each group is its main one, and the
    others are dependents.  A dependent's ``owner`` is its group in the second
    file, so it's only known once the main properties are matched.
    """

    def __init__(self, line, key):
        self.line = line
        self.key = key  # name, parameters and value
        self.main = None  # for a dependent, the group's main property
        self.dependents = []
        self.owner = None

    def full_key(self):
        return self.key, self.owner


def _group(lines):
    """Set the main property and the dependents of each group."""
    groups = {}
    for item in lines:
        if item.line.group:
            groups.setdefault(item.line.group, []).append(item)
    for members in groups.values():
        # Standard properties first, then by name and content: not by order,
        # which means nothing
        first = min(members, key=lambda item: (item.line.name.startswith("X-"), item.line.name, repr(item.key)))
        first.dependents = [item for item in members if item is not first]
        for item in first.dependents:
            item.main = first


# ----------------------------------------------------------------- comparison


class _Comparison:
    """The state of one ``diff()``."""

    def __init__(self, exact, ignore):
        self.exact = exact
        self.ignore = {name.upper() for name in ignore}
        if not exact:
            self.ignore |= METADATA
        self.changes = []
        self.component_keys = {}  # by id()

    def compare(self, left, right):
        """Compare two lists of top-level objects."""
        self.compare_components((), left, right, top=True)
        return self.changes

    def lines(self, component):
        """A component's properties, as ``_Line``."""
        lines = [
            _Line(line, (line.name, self.params_key(line), _value_key(line.value)))
            for line in component.lines()
            if line.name not in self.ignore
        ]
        if self.exact:
            for item in lines:
                item.owner = item.line.group
        else:
            _group(lines)
        return lines

    @staticmethod
    def params_key(line):
        params = tuple(sorted((name, tuple(values)) for name, values in _params(line).items()))
        return params, tuple(line.singletonparams)

    def key(self, component):
        """A hashable stand-in for a whole component: equal if there's nothing to report."""
        key = self.component_keys.get(id(component))
        if key is None:
            children = [
                (item.line.name, (item.full_key(), item.main and item.main.key)) for item in self.lines(component)
            ] + [(child.name, self.key(child)) for child in component.components()]
            if self.exact:
                by_name = {}
                for name, child in children:
                    by_name.setdefault(name, []).append(child)
                content = frozenset((name, tuple(items)) for name, items in by_name.items())
            else:
                content = frozenset(Counter(children).items())
            key = self.component_keys[id(component)] = (component.name, content)
        return key

    # ---- components

    def compare_components(self, path, left, right, top=False):
        matcher = _Matcher(left, right)
        matcher.by(lambda c: _identity(c) and (_identity(c), self.key(c)))
        matcher.by(_identity)
        matcher.by(self.key)
        self.match_cards(matcher)
        if top:
            self.match_calendars(matcher)
        self.match_similar(matcher)
        # One left on each side: the same one, edited.  But in a file of many
        # cards, those are more likely to be two different people.
        single = len(left) == len(right) == 1
        matcher.by(
            lambda c: c.name if single or not (top and c.name == "VCARD") else None, unique=True, allowed=_may_match
        )

        for old, new in matcher.pairs:
            if self.key(old) != self.key(new):
                self.compare_contents(path + (old,), old, new)
        self.report(path, matcher, left, right, lambda c: c.name)

    @staticmethod
    def match_cards(matcher):
        """Match vCards by name, and by name and address if several have the same name."""

        def name(card):
            return _text(card, "fn") if card.name == "VCARD" else None

        matcher.by(name, unique=True, allowed=_may_match)
        for prop in "email", "tel":
            matcher.by(
                lambda card, prop=prop: name(card) and _text(card, prop) and (name(card), _text(card, prop)),
                unique=True,
                allowed=_may_match,
            )

    @staticmethod
    def match_calendars(matcher):
        """Match calendars, which have no identity, by the first component they share."""
        owners = {}
        for calendar in matcher.right:
            for child in calendar.components():
                if child.name != "VTIMEZONE" and _identity(child):
                    owners.setdefault(_identity(child), calendar)
        taken = set()

        def shared(calendar):
            for child in calendar.components():
                owner = owners.get(_identity(child))
                if owner is not None and id(owner) not in taken:
                    taken.add(id(owner))
                    return id(owner)
            return None

        matcher.by(shared, id)

    def match_similar(self, matcher):
        """Match components that have at least half of their contents in common."""
        for name in {c.name for c in matcher.left} - {"VCARD", "VCALENDAR"}:
            left = [c for c in matcher.left if c.name == name]
            right = [c for c in matcher.right if c.name == name]
            if len(left) * len(right) > MAX_SIMILAR_PAIRS:
                continue
            contents = {id(c): self.key(c)[1] for c in left + right}
            scores = []
            for i, old in enumerate(left):
                for j, new in enumerate(right):
                    a, b = contents[id(old)], contents[id(new)]
                    common = len(a & b)
                    if common and common * 2 >= max(len(a), len(b)) and _may_match(old, new):
                        scores.append((-common / max(len(a), len(b)), i, j))
            partners, taken = {}, set()
            for _, i, j in sorted(scores):
                if id(left[i]) not in partners and j not in taken:
                    partners[id(left[i])] = id(right[j])
                    taken.add(j)
            matcher.by(lambda c, partners=partners: partners.get(id(c)), id)

    def compare_contents(self, path, left, right):
        """Compare the contents of two components that match."""
        self.compare_lines(path, self.lines(left), self.lines(right))
        self.compare_components(path, list(left.components()), list(right.components()))

    # ---- properties

    def compare_lines(self, path, left, right):
        # Main and ungrouped properties first: they decide which groups match.
        first = self.match_lines([item for item in left if not item.main], [item for item in right if not item.main])
        groups = {old.line.group: new.line.group for old, new in first.pairs if old.dependents}
        for item in left:
            if item.main:
                item.owner = groups.get(item.line.group, ("unmatched", item.line.group))
        for item in right:
            if item.main:
                item.owner = item.line.group
        matcher = self.match_lines(
            first.left + [item for item in left if item.main], first.right + [item for item in right if item.main]
        )
        matcher.pairs = first.pairs + matcher.pairs

        for old, new in matcher.pairs:
            if old.full_key() != new.full_key():
                self.changes.append(Change("changed", path, old.line.name, old.line, new.line))
        self.report(path, matcher, left, right, lambda item: item.line.name, lambda item: item.line)

    @staticmethod
    def match_lines(left, right):
        """Match properties of the same name, from identical to just the only one left."""
        matcher = _Matcher(left, right)
        # Between identical properties, prefer the one with the same dependents
        matcher.by(lambda item: (item.full_key(), frozenset(d.key for d in item.dependents)))
        matcher.by(_Line.full_key)
        matcher.by(lambda item: item.owner and (item.key[0], item.owner), unique=True)
        matcher.by(lambda item: (item.key[0], item.key[2]))  # the same value
        matcher.by(lambda item: item.key[:2], unique=True)  # the same parameters
        matcher.by(lambda item: item.key[0], unique=True)
        return matcher

    # ---- results

    def report(self, path, matcher, left, right, name, content=lambda item: item):
        """Record what is only on one side and, in exact mode, what is in another order."""
        for item in matcher.left:
            self.changes.append(Change("removed", path, name(item), old=content(item)))
        for item in matcher.right:
            self.changes.append(Change("added", path, name(item), new=content(item)))
        if not self.exact:
            return
        left_index = {id(item): i for i, item in enumerate(left)}
        right_index = {id(item): i for i, item in enumerate(right)}
        by_name = {}
        for old, new in sorted(matcher.pairs, key=lambda pair: left_index[id(pair[0])]):
            by_name.setdefault(name(old), []).append((old, new))
        for item_name, pairs in by_name.items():
            in_right_order = sorted(pairs, key=lambda pair: right_index[id(pair[1])])
            if pairs != in_right_order:
                old_items = [content(old) for old, _ in pairs]
                new_items = [content(new) for _, new in in_right_order]
                self.changes.append(Change("reordered", path, item_name, old_items, new_items))


# ----------------------------------------------------------------------- text

# Control characters, line separators, text direction overrides and lone
# surrogates: a file mustn't be able to disturb the terminal.
_UNPRINTABLE = re.compile("[\x00-\x1f\x7f-\x9f\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")


def _printable(text):
    return _UNPRINTABLE.sub(lambda m: m.group().encode("unicode_escape").decode("ascii"), str(text))


def _format_value(value):
    if isinstance(value, bytes):
        return f"({len(value)} bytes)"
    if isinstance(value, (list, tuple)):
        return ", ".join(_format_value(v) for v in value)
    if isinstance(value, datetime.timedelta):
        return timedeltaToString(value)
    if hasattr(value, "_order"):
        parts = [getattr(value, name) for name in value.components()] + list(value.extra)
        return ";".join(",".join(part) if isinstance(part, (list, tuple)) else str(part) for part in parts)
    return str(value)


def _format_line(line):
    params = "".join(f";{name}={','.join(map(str, values))}" for name, values in _params(line).items())
    params += "".join(f";{';'.join(param)}" for param in [line.singletonparams] if param)
    group = f"{line.group}." if line.group else ""
    return _printable(f"{group}{line.name}{params}: {_format_value(line.value)}")


def _format_item(item, indent=""):
    """The lines of text for a property, or for a component and all it contains."""
    if not isinstance(item, Component):
        return [indent + _format_line(item)]
    lines = [indent + _printable(item.name)]
    for child in item.getChildren():
        lines += _format_item(child, indent + "  ")
    return lines


def _format_title(component):
    """A component's name, with what tells a reader which one it is."""
    title = component.name
    label = _text(component, "tzid" if component.name == "VTIMEZONE" else "uid")
    description = _text(component, "fn") or _text(component, "summary")
    recurrence_id = _text(component, "recurrence-id")
    if label:
        title += f" {label}"
    if recurrence_id:
        title += f" at {recurrence_id}"
    if description:
        title += f" ({description})"
    return _printable(title)


def format_changes(changes):
    """The lines of text that describe the changes, as ``vobject diff`` prints them."""
    lines = []
    current = None
    for change in changes:
        ids = [id(component) for component in change.path]
        if ids != current:
            if current is not None:
                lines.append("")
            current = ids
            if change.path:
                lines.append(" > ".join(_format_title(component) for component in change.path))
        if change.kind == "reordered":
            lines.append(f"~ {_printable(change.name)}: in a different order")
            continue
        for sign, item in ("-", change.old), ("+", change.new):
            if item is not None:
                lines += [f"{sign} {line}" for line in _format_item(item)]
        if change.kind == "changed" and isinstance(change.old.value, bytes) and isinstance(change.new.value, bytes):
            if change.old.value != change.new.value:
                lines.append("  (the data differs)")
    return lines


# ------------------------------------------------------------------- commands


def _read(path, strict):
    objects = _common.read_objects(path, strict)
    if not objects:
        raise _common.CommandError(f"{_common.input_name(path)}: no iCalendar or vCard object found")
    return objects


def _compare(left, right, exact=False, ignore=()):
    """Print the differences between two files' objects; return whether there are any."""
    try:
        changes = diff(left, right, exact=exact, ignore=ignore)
    except ValueError as e:
        raise _common.CommandError(str(e)) from e
    for line in format_changes(changes):
        print(line)
    return bool(changes)


def main(argv=None, prog=None):
    """``vobject diff``: exit status 0 if the files match, 1 if they differ, 2 on error."""
    parser = ArgumentParser(
        prog=prog,
        description="Compare two iCalendar, vCalendar or vCard files.  Differences that don't change the meaning, "
        "such as the order of events, are left out.",
        epilog="Either file may be '-', for standard input.  "
        "Exit status: 0 if the files match, 1 if they differ, 2 for an error.",
    )
    parser.add_argument(
        "-x",
        "--exact",
        action="store_true",
        help="also report differences that don't change the meaning: order, group names, VERSION, PRODID and DTSTAMP",
    )
    parser.add_argument(
        "-i",
        "--ignore",
        action="append",
        default=[],
        metavar="NAME",
        help="ignore the properties with this name, such as SEQUENCE (can be repeated)",
    )
    parser.add_argument("file1", metavar="FILE1", help="the first file")
    parser.add_argument("file2", metavar="FILE2", help="the second file")
    _common.add_input_arguments(parser, many=False)
    _common.add_message_arguments(parser)
    # Intermixed, so options can come between files, also on Python < 3.12.
    args = parser.parse_intermixed_args(argv)
    prog = parser.prog
    if args.file1 == "-" and args.file2 == "-":
        parser.error("only one file can be standard input")

    def compare():
        with _common.messages(prog, args.verbose, args.quiet):
            left = _read(args.file1, args.strict)
            right = _read(args.file2, args.strict)
            return 1 if _compare(left, right, args.exact, args.ignore) else _common.EXIT_OK

    return _common.run(prog, compare)


def legacy_main(argv=None, prog=None):
    """The deprecated ``ics_diff`` command: exits with 0 even if the files differ."""
    args = get_arguments(argv, prog)

    def compare():
        _compare(_read(args.ics_file1, False), _read(args.ics_file2, False))

    return _common.run(prog or "ics_diff", compare) or None


def get_arguments(argv=None, prog=None):
    """The deprecated ``ics_diff`` command's arguments."""
    parser = ArgumentParser(prog=prog, description="Compare two iCalendar files.")
    parser.add_argument("-V", "--version", action="version", version=vobject.VERSION)
    parser.add_argument(
        "-i", "--ignore-dtstamp", action="store_true", help="accepted, but does nothing: DTSTAMP is always ignored"
    )
    parser.add_argument("ics_file1", help="The first ics file to compare")
    parser.add_argument("ics_file2", help="The second ics file to compare")

    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(main())
