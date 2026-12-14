import pytest

import vobject
from vobject.base import ContentLine, VObjectError


@pytest.mark.parametrize("field", ["name", "group", "parameter", "singleton"])
def test_serialization_rejects_newlines_in_header_tokens(field):
    calendar = vobject.iCalendar()
    event = calendar.add("vevent")
    line = ContentLine("X-TEST", [], "value")
    event.add(line)
    token = "X-TEST\r\nX-INJECTED"
    if field == "name":
        line.name = token
    elif field == "group":
        line.group = token
    elif field == "parameter":
        line.params[token] = ["value"]
    else:
        line.singletonparams.append(token)
    with pytest.raises(VObjectError, match=r"invalid .*X-INJECTED"):
        calendar.serialize(validate=False)
