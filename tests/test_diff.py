"""vobject.cli.diff: matching, the list of changes, and the two modes."""

import pytest

import vobject
from vobject import cli
from vobject.cli.diff import diff, format_changes


def _calendar(*contents, version="2.0", prodid="x"):
    return _read(f"BEGIN:VCALENDAR\r\nVERSION:{version}\r\nPRODID:{prodid}\r\n{''.join(contents)}END:VCALENDAR\r\n")


def _component(name, *lines):
    return "".join(f"{line}\r\n" for line in (f"BEGIN:{name}", *lines, f"END:{name}")).replace("\r\n\r\n", "\r\n")


def _event(uid, *lines):
    return _component("VEVENT", f"UID:{uid}", *lines)


def _alarm(description):
    return _component("VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{description}", "TRIGGER:-PT5M")


def _card(*lines, version="3.0"):
    return _component("VCARD", f"VERSION:{version}", *lines)


def _read(text):
    return list(vobject.readComponents(text))


def _summary(changes):
    """The kind, name and values of each change; values are None for components."""

    def value(item):
        return getattr(item, "value", None) if not isinstance(item, vobject.base.Component) else item.name

    return [(c.kind, c.name, value(c.old), value(c.new)) for c in changes]


def _only(changes):
    assert len(changes) == 1
    return changes[0]


# --------------------------------------------------------------------- results


def test_changed_property():
    left, right = _calendar(_event("a", "SUMMARY:x")), _calendar(_event("a", "SUMMARY:y"))
    change = _only(diff(left, right))
    assert (change.kind, change.name) == ("changed", "SUMMARY")
    assert (change.old, change.new) == (left[0].vevent.summary, right[0].vevent.summary)
    assert change.path == (left[0], left[0].vevent)


def test_added_and_removed():
    left, right = _calendar(_event("a", "SUMMARY:x"), _event("b")), _calendar(_event("a", "LOCATION:y"), _event("c"))
    assert _summary(diff(left, right)) == [
        ("removed", "SUMMARY", "x", None),
        ("added", "LOCATION", None, "y"),
        ("removed", "VEVENT", "VEVENT", None),
        ("added", "VEVENT", None, "VEVENT"),
    ]


def test_single_objects_and_no_difference():
    (left,), (right,) = _calendar(_event("a", "SUMMARY:x")), _calendar(_event("a", "SUMMARY:x"))
    assert not diff(left, right)
    assert not diff(left, right, exact=True)


def test_ignore():
    left, right = _calendar(_event("a", "SEQUENCE:1")), _calendar(_event("a", "SEQUENCE:2"))
    assert diff(left, right)
    assert not diff(left, right, ignore=["sequence"])


def test_cards_and_calendars_cant_be_compared():
    with pytest.raises(ValueError, match="can't compare VCALENDAR with VCARD"):
        diff(_calendar(), _read(_card("FN:a", "N:a;;;;")))


# -------------------------------------------------------------------- calendars


@pytest.mark.parametrize("name", ["VEVENT", "VTODO", "VJOURNAL", "VFREEBUSY"])
@pytest.mark.parametrize("version", ["1.0", "2.0"])
def test_every_calendar_component(name, version):
    left, right = (_calendar(_component(name, "UID:a", f"X-A:{x}"), version=version) for x in "xy")
    assert _summary(diff(left, right)) == [("changed", "X-A", "x", "y")]


def test_calendar_properties():
    assert _summary(diff(_calendar("X-WR-CALNAME:x\r\n"), _calendar("X-WR-CALNAME:y\r\n"))) == [
        ("changed", "X-WR-CALNAME", "x", "y")
    ]


def test_event_with_a_new_sequence_is_the_same_event():
    left, right = (_calendar(_event("a", f"SEQUENCE:{n}", f"SUMMARY:{n}")) for n in (0, 1))
    assert _summary(diff(left, right)) == [("changed", "SEQUENCE", "0", "1"), ("changed", "SUMMARY", "0", "1")]


def test_occurrences_are_matched_by_recurrence_id():
    """In any time zone, and in any order."""
    master = _event("a", "DTSTART:20260101T100000Z", "RRULE:FREQ=DAILY")
    left = _calendar(master, _event("a", "RECURRENCE-ID:20260102T100000Z", "SUMMARY:x"))
    right = _calendar(_event("a", "RECURRENCE-ID;TZID=Asia/Tokyo:20260102T190000", "SUMMARY:y"), master)
    changes = diff(left, right, ignore=["RECURRENCE-ID"])
    assert _summary(changes) == [("changed", "SUMMARY", "x", "y")]


def test_alarms_are_matched_by_content():
    left = _calendar(_event("a", _alarm("x"), _alarm("y")))
    assert not diff(left, _calendar(_event("a", _alarm("y"), _alarm("x"))))
    change = _only(diff(left, _calendar(_event("a", _alarm("new"), _alarm("x"), _alarm("y")))))
    assert (change.kind, change.new.description.value) == ("added", "new")
    change = _only(diff(left, _calendar(_event("a", _alarm("y"), _alarm("changed")))))
    assert (change.kind, change.old.value, change.new.value) == ("changed", "x", "changed")


def test_repeated_properties_are_matched_by_value():
    left = _calendar(_event("a", "ATTENDEE;PARTSTAT=NEEDS-ACTION:mailto:a@x", "ATTENDEE:mailto:b@x"))
    right = _calendar(_event("a", "ATTENDEE:mailto:b@x", "ATTENDEE;PARTSTAT=ACCEPTED:mailto:a@x"))
    change = _only(diff(left, right))
    assert (change.kind, change.old.value) == ("changed", "mailto:a@x")
    assert (change.old.partstat_param, change.new.partstat_param) == ("NEEDS-ACTION", "ACCEPTED")


def test_several_calendars_are_matched_by_their_events():
    first, second = _calendar(_event("a", "SUMMARY:x")), _calendar(_event("b"))
    changed = _calendar(_event("a", "SUMMARY:y"))
    assert _summary(diff(first + second, second + changed)) == [("changed", "SUMMARY", "x", "y")]


def test_time_zone_of_a_time():
    left = _calendar(_event("a", "DTSTART:20260101T100000Z"))
    right = _calendar(_event("a", "DTSTART;TZID=Asia/Tokyo:20260101T190000"))
    assert [c.name for c in diff(left, right)] == ["DTSTART"]


# ------------------------------------------------------------------------ cards


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
def test_every_card_version(version):
    left, right = (_read(_card("FN:a", "N:a;;;;", f"NOTE:{x}", version=version)) for x in "xy")
    assert _summary(diff(left, right)) == [("changed", "NOTE", "x", "y")]


def test_cards_are_matched_by_uid():
    left = _read(_card("UID:1", "FN:a", "N:a;;;;") + _card("UID:2", "FN:b", "N:b;;;;"))
    right = _read(_card("UID:2", "FN:a", "N:b;;;;") + _card("UID:1", "FN:a", "N:a;;;;"))
    assert _summary(diff(left, right)) == [("changed", "FN", "b", "a")]


def test_cards_without_uid_are_matched_by_name():
    left = _read(_card("FN:a", "N:a;;;;", "TEL:1") + _card("FN:b", "N:b;;;;"))
    right = _read(_card("FN:b", "N:b;;;;") + _card("FN:a", "N:a;;;;", "TEL:2"))
    assert _summary(diff(left, right)) == [("changed", "TEL", "1", "2")]


def test_cards_with_the_same_name_are_matched_by_address():
    def cards(*numbers):
        return _read("".join(_card("FN:a", "N:a;;;;", f"EMAIL:{n}@x", f"NOTE:{note}") for n, note in numbers))

    changes = diff(cards((1, "x"), (2, "x")), cards((2, "x"), (1, "y")))
    assert _summary(changes) == [("changed", "NOTE", "x", "y")]
    assert changes[0].path[0].email.value == "1@x"


def test_different_cards_arent_matched():
    left = _read(_card("FN:a", "N:a;;;;") + _card("FN:b", "N:b;;;;"))
    right = _read(_card("FN:a", "N:a;;;;") + _card("FN:c", "N:c;;;;"))
    assert [c.kind for c in diff(left, right)] == ["removed", "added"]
    # but two files with one card each are taken to be about the same person
    assert {c.kind for c in diff(left[1], right[1])} == {"changed"}
    # unless their UIDs say otherwise
    left, right = _read(_card("FN:a", "N:a;;;;", "UID:1")), _read(_card("FN:a", "N:a;;;;", "UID:2"))
    assert [c.kind for c in diff(left, right)] == ["removed", "added"]


def _links(*links):
    """A card with labelled URLs: (group, URL, label)."""
    lines = [line for group, url, label in links for line in (f"{group}.URL:{url}", f"{group}.X-ABLabel:{label}")]
    return _read(_card("FN:a", "N:a;;;;", *lines))


def test_groups_are_compared_by_what_they_tie_together():
    left = _links(("item1", "u", "Home"), ("item2", "v", "Work"))
    assert not diff(left, _links(("item1", "v", "Work"), ("item2", "u", "Home")))
    # the labels swapped: each URL has another one
    changes = diff(left, _links(("item1", "u", "Work"), ("item2", "v", "Home")))
    assert _summary(changes) == [("changed", "X-ABLABEL", "Home", "Work"), ("changed", "X-ABLABEL", "Work", "Home")]
    # an edited URL keeps its label
    changes = diff(left, _links(("item5", "v", "Work"), ("item6", "w", "Home")))
    assert _summary(changes) == [("changed", "URL", "u", "w")]


def test_group_with_two_equal_urls():
    left = _links(("item1", "u", "Home"), ("item2", "u", "Work"))
    assert not diff(left, _links(("item1", "u", "Work"), ("item2", "u", "Home")))


def test_group_whose_properties_are_in_another_order():
    lines = ["g.URL:u", "g.URL:v", "g.X-ABLabel:Home"]
    left, right = (_read(_card("FN:a", "N:a;;;;", *order)) for order in (lines, lines[::-1]))
    assert not diff(left, right)


# ------------------------------------------------------------------- exact mode


@pytest.mark.parametrize(
    "left,right,expected",
    [
        (_calendar(prodid="x"), _calendar(prodid="y"), [("changed", "PRODID")]),
        (_calendar(_event("a"), _event("b")), _calendar(_event("b"), _event("a")), [("reordered", "VEVENT")]),
        (
            _calendar(_event("a", "DTSTAMP:20260101T000000Z")),
            _calendar(_event("a", "DTSTAMP:20260102T000000Z")),
            [("changed", "DTSTAMP")],
        ),
        (
            _calendar(_event("a", "COMMENT:x", "COMMENT:y")),
            _calendar(_event("a", "COMMENT:y", "COMMENT:x")),
            [("reordered", "COMMENT")],
        ),
        (
            _links(("item1", "u", "Home")),
            _links(("item2", "u", "Home")),
            [("changed", "URL"), ("changed", "X-ABLABEL")],
        ),
    ],
    ids=["prodid", "events", "dtstamp", "properties", "group-name"],
)
def test_only_reported_in_exact_mode(left, right, expected):
    assert not diff(left, right)
    assert [(c.kind, c.name) for c in diff(left, right, exact=True)] == expected


def test_reordered_holds_both_orders():
    left, right = (_calendar(_event("a", *(f"COMMENT:{x}" for x in order))) for order in ("xyz", "zxw"))
    change = _only([c for c in diff(left, right, exact=True) if c.kind == "reordered"])
    assert [line.value for line in change.new] == ["z", "x", "w"]
    assert [line.value for line in change.old] == ["x", "y", "z"]


# ------------------------------------------------------------------------- text


def test_format_changes():
    left = _calendar(_event("a", "SUMMARY:Lunch", "DURATION:PT1H"), _event("b"))
    right = _calendar(_event("a", "SUMMARY:Lunch", "DURATION:-PT2H", _alarm("x")), _event("c"))
    assert format_changes(diff(left, right)) == [
        "VCALENDAR > VEVENT a (Lunch)",
        "- DURATION: PT1H",
        "+ DURATION: -PT2H",
        "+ VALARM",
        "+   ACTION: DISPLAY",
        "+   DESCRIPTION: x",
        "+   TRIGGER: -PT5M",
        "",
        "VCALENDAR",
        "- VEVENT",
        "-   UID: b",
        "+ VEVENT",
        "+   UID: c",
    ]


def test_format_changes_escapes_control_characters():
    left, right = (_read(_card("FN:a", "N:a;;;;", f"NOTE:{x}")) for x in ("x", "\x1b[31mred\\nline"))
    assert format_changes(diff(left, right)) == ["VCARD (a)", "- NOTE: x", "+ NOTE: \\x1b[31mred\\nline"]


def test_format_changes_of_binary_data():
    left, right = (_read(_card("FN:a", "N:a;;;;", f"PHOTO;ENCODING=b:{x}")) for x in ("AAEC", "AAED"))
    assert format_changes(diff(left, right)) == [
        "VCARD (a)",
        "- PHOTO;ENCODING=b: (3 bytes)",
        "+ PHOTO;ENCODING=b: (3 bytes)",
        "  (the data differs)",
    ]


# ---------------------------------------------------------------------- command


def _run(tmp_path, left, right, *options):
    paths = []
    for name, text in ("left", left), ("right", right):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    return cli.main(["diff", *options, *paths])


def test_command_reads_every_object(tmp_path, capsys):
    same = _card("FN:a", "N:a;;;;")
    assert _run(tmp_path, same + _card("FN:b", "N:b;;;;"), same + _card("FN:b", "N:b;;;;", "NOTE:x")) == 1
    assert capsys.readouterr().out == "VCARD (b)\n+ NOTE: x\n"


def test_command_options(tmp_path, capsys):
    left, right = (_card("FN:a", "N:a;;;;", f"PRODID:{x}", f"REV:2026010{x}T000000Z") for x in (1, 2))
    assert _run(tmp_path, left, right) == 1
    assert _run(tmp_path, left, right, "--ignore", "REV") == 0
    assert _run(tmp_path, left, right, "--ignore", "rev", "--exact") == 1
    assert _run(tmp_path, left, right, "-i", "rev", "-i", "prodid", "-x") == 0
    assert "PRODID" in capsys.readouterr().out


def test_command_with_a_card_and_a_calendar(tmp_path, capsys):
    calendar = _component("VCALENDAR", "VERSION:2.0", "PRODID:x", _event("a"))
    assert _run(tmp_path, _card("FN:a", "N:a;;;;"), calendar) == 2
    assert "vobject diff: error: can't compare VCARD with VCALENDAR" in capsys.readouterr().err
