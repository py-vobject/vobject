Contributing to vObject
=======================

Welcome, and thanks for considering contributing to vObject!

**_This document is an incomplete draft_**

Contributions can take many forms, from coding major features, through
triaging issues, writing documentation, assisting users, etc, etc. You
can, of course, just dive right in, but it's generally a good idea to
open an issue (if the contribution addresses a problem) or a discussion
to discuss your plans first. This avoids duplicate effort, and builds
the community of contributors.

In all interactions, contributors should be polite, kind, and respectful
of others. Remember that not everyone lives in the same country, speaks
English as their native language, or has the same level of experience and
confidence.

Python Code
-----------
vObject is licensed under the Apache 2.0 License, and any code or
documentation can only be accepted under those terms. You do _not_ need
a formal statement of origin, and are not required to sign over your
copyright.

All new code should adhere to the PEP-8 conventions, with some exceptions
possible when extending older APIs for consistency with what's already
there.

After a discussion (see #1), the project decided on a support policy:
we will maintain support for a CPython version for one year after it
becomes unsupported.  In practice, that means two things:
- Every November, we drop the oldest supported release
- Language feature usage and tools should target the oldest supported
  release.

Note that the 0.9.x releases continue to support Python 2.7 (!): 1.0
and later follow the "plus one year" policy.

With the possible exception of major releases, all contributions must
maintain the existing API's syntax and semantics.

Dev Setup
---------
The vast majority of development work should target the _master_
branch.  When working there, it's recommended that you use `uv` (if
you would rather do something else, you'll have to figure it out
yourself).

1. Install
   [uv](https://docs.astral.sh/uv/getting-started/installation/) (if
   not already done)

1. Install the developer tools (once):
   ```
   uv tool install pre-commit --with pre-commit-uv
   uv tool install tox --with tox-uv
   ```

1. Enable the `pre-commit` hook in your clone, and run it once
   ```
   pre-commit install
   pre-commit run --all-files
   ```

1. Run tests on demand:
   ```
   tox -p
   ```

Testing with Other Projects
---------------------------
Our own tests don't show how a change affects the projects that use
vObject.  Before a release, run these two suites as well.  They're also
worth running for any change to parsing, serializing, recurrence or time
zones.

Neither is ours, and both may already have failures that aren't related
to your change.  Run them with the latest vObject release first, and
compare the results.  In the commands, `/path/to/vobject` is your clone
of this repository.

### Radicale
[Radicale](https://github.com/Kozea/Radicale) is a CalDAV and CardDAV
server that uses vObject for all its parsing, including some parts that
aren't documented.  Its tests take about a minute:
```
git clone https://github.com/Kozea/Radicale
cd Radicale
uv venv --python 3.13
uv pip install -e '.[test]' pytest-xdist
uv pip install --reinstall-package vobject /path/to/vobject
uv run --no-sync pytest -n auto radicale
```

Repeat the last two commands after each change to vObject.  To get the
results for a release, use e.g. `vobject==0.9.14` instead of the path.
Test both Radicale's latest release (check out its tag) and its _master_
branch.

### NorfairKing/ical
[ical](https://github.com/NorfairKing/ical) is a Haskell iCalendar
library.  Its interoperability tests generate random calendars, have
vObject parse and serialize them, and check that they still mean the
same.  They need [Nix](https://nixos.org/download/), and the first run
downloads and builds a lot.

They start vObject with a program called `python-vobject-echo`.  To test
your clone rather than the version that Nix provides, put your own
`python-vobject-echo` in an empty directory, and make it executable:
```
#!/bin/sh
exec env -u PYTHONPATH uv run -q --no-project --with-editable /path/to/vobject \
    python /path/to/ical/ical-interop-test/interop-packages/python/vobject/echo.py
```

Then put that directory first on the `PATH` inside the Nix shell:
```
git clone https://github.com/NorfairKing/ical
cd ical
nix develop
export PATH=/path/to/that/directory:$PATH
cabal test ical-interop-test --test-options="PythonVobjectInterop"
```

The suite lists the vObject bugs it knows about, as "exclusions" in
`ical-interop-test/src/ICal/Interop/PythonVobject.hs`.  A failure in
"needs the exclusion" can therefore be good news: vObject may no longer
have that bug, or may now raise an error where it used to hang.  Other
failures are more likely to be a problem in vObject.  Add e.g.
`--seed 3` to the test options to try other calendars.

Submitting Changes
------------------
Open PRs against _master_.  If a fix is also needed in 0.9.x, say so
in the PR, and a maintainer will discuss it and backport if agreed.
_branch-0.9_ and _master_ are no longer merged; changes only move
between them with a cherry-pick.


Release Process
---------------
0.9.x Branch
- Run tests with CPython 2.7
- Run tests with current minimum supported CPython 3
- Run tests with current latest CPython 3
- Run the Radicale and ical tests (see "Testing with Other Projects")
- Update CHANGELOG.md
- Check VERSION in vobject/base.py
- Tag release like "v0.9.x"
- Make source distribution `python setup.py sdist`
- Make binary distribution `python setup.py bdist_wheel`
- Upload both dists (from `dist/`) to PyPI.org with `twine`
- Create release from tag at GitHub, and copy CHANGELOG notes to release notes
- Update release notes list on `py-vobject.github.io`

1.x and later branches
- Run tests with `tox -p`
- Run the Radicale and ical tests (see "Testing with Other Projects")
- TBC
