import vobject
from vobject.cli.diff import diff


def _calendar(extra):
    return vobject.readOne(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:x\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20200101T000000Z\r\n"
        f"DTSTART:20200101T000000Z\r\n{extra}END:VEVENT\r\nEND:VCALENDAR\r\n"
    )


def _alarm(description):
    return f"BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:{description}\r\nTRIGGER:-PT5M\r\nEND:VALARM\r\n"


def _only_pair(left, right):
    pairs = list(diff(left, right))
    assert len(pairs) == 1
    return pairs[0]


def test_diff_lines_are_reachable_by_name():
    left, right = _only_pair(_calendar("SUMMARY:a\r\n"), _calendar("SUMMARY:b\r\nLOCATION:y\r\n"))

    assert left.summary.value == "a"
    assert right.summary.value == "b"
    assert right.location.value == "y"
    assert "location" not in left.contents


def test_diff_components_are_lists():
    left, right = _only_pair(_calendar(_alarm("x")), _calendar(_alarm("y")))

    assert left.valarm.description.value == "x"
    assert right.valarm.description.value == "y"
    assert len(left.valarm_list) == 1

    left, right = _only_pair(_calendar(_alarm("x")), _calendar(""))

    assert left.valarm.description.value == "x"
    assert "valarm" not in right.contents
