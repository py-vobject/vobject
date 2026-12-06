"""Run the programmer's guide's examples, so the guide can't drift from the code."""

import doctest
import io
import pathlib

GUIDE = pathlib.Path(__file__).resolve().parent.parent / "programmers-guide" / "source" / "index.rst"


def test_programmers_guide_examples():
    """Every ``>>>`` example in the guide, run in order, with its output checked."""
    parser = doctest.DocTestParser()
    test = parser.get_doctest(GUIDE.read_text(encoding="utf-8"), {}, GUIDE.name, str(GUIDE), 0)
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS | doctest.NORMALIZE_WHITESPACE)
    report = io.StringIO()
    result = runner.run(test, out=report.write)
    assert result.attempted > 0
    assert result.failed == 0, report.getvalue()
