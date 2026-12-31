import vobject

# As Apple Contacts exports two web pages: the labels are equal, and only
# their groups tell which URL each one belongs to.
CARD = (
    "BEGIN:VCARD\r\n"
    "VERSION:3.0\r\n"
    "FN:Jane Doe\r\n"
    "N:Doe;Jane;;;\r\n"
    "item1.URL:https://example.com/\r\n"
    "item2.URL:https://example.org/\r\n"
    "item1.X-ABLABEL:_$!<HomePage>!$_\r\n"
    "item2.X-ABLABEL:_$!<HomePage>!$_\r\n"
    "END:VCARD\r\n"
)


def test_remove_keeps_equal_line_in_another_group():
    """remove() takes out the line it's given, not the first one equal to it."""
    card = vobject.readOne(CARD)
    for line in [line for line in card.lines() if line.group == "item2"]:
        card.remove(line)
    assert card.serialize() == "".join(line for line in CARD.splitlines(True) if not line.startswith("item2."))


def test_remove_equal_line_not_in_component():
    """A line that isn't in the component still removes the first one equal to it."""
    card = vobject.readOne(CARD)
    first, second = card.x_ablabel_list
    card.remove(first.duplicate(second))
    assert len(card.x_ablabel_list) == 1
    assert card.x_ablabel is second


def test_remove_last_and_missing_lines():
    card = vobject.readOne(CARD)
    fn = card.fn
    card.remove(fn)
    assert "fn" not in card.contents
    card.remove(fn)  # already gone: ignored
    card.remove(vobject.base.ContentLine("URL", [], "https://example.net/"))
    assert len(card.url_list) == 2
