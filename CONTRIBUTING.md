Contributing to vObject
=======================

Welcome, and thanks for considering contributing to vObject!

Contributions can take many forms, from coding major features, through
triaging issues, writing documentation, assisting users, etc, etc.  You
can, of course, just dive right in, but it's generally a good idea to
open an issue (if the contribution addresses a problem) or a discussion
to discuss your plans first.  This avoids duplicate effort, and builds
the community of contributors.

In all interactions, contributors should be polite, kind, and respectful
of others.  Remember that not everyone lives in the same country, speaks
English as their native language, or has the same level of experience and
confidence.

Python Code
-----------
vObject is licensed under the Apache 2.0 License, and any code or
documentation can only be accepted under those terms.  You do _not_ need
a formal statement of origin, and are not required to sign over your
copyright.

All new code should adhere to the PEP-8 conventions, with some exceptions
possible when extending older APIs for consistency with what's already
there.

After a discussion (see issue #1), the project decided on a support
policy for new branches, but note that the 0.9.x releases continue to
support Python 2.7, in addition to Python 3 releases until one year
after the end of upstream support.

With the possible exception of major releases, all contributions must
maintain the existing API's syntax and semantics.

Dev Setup
---------
The vast majority of development work should target the _master_
branch.  When working there, it's recommended that you use `uv` to
manage testing different Python versions.

If you _have_ to make 0.9.x branch changes, you cannot use `uv` for
Python 2.7 because it supports only Python 3.6 or later.  Instead, I
recommend using virtual environments:
- Prepare a latest dependencies environment
  - `python2.7 -m virtualenv venv27`
  - `venv27/bin/pip install -r requirements.txt`
- And then a minimum dependencies environment
  - `python2.7 -m virtualenv venv27-min`
  - `venv27-min/bin/pip install -r requirements-min.txt`

You can then run the tests like:
- Python 2.7
  - `venv27/bin/python2 tests.py`
  - `venv27-min/bin/python2 tests.py`
- Run tests with current minimum supported CPython 3 (3.9 at the time of writing)
  - `uv run --no-project --python 3.9 --with-requirements requirements.txt python tests.py`
  - `uv run --no-project --python 3.9 --with-requirements requirements.txt --resolution lowest-direct python tests.py`
- Run tests with current latest supported CPython 3 (3.15 at the time of writing)
  - `uv run --no-project --python 3.15 --with-requirements requirements.txt python tests.py`
  - `uv run --no-project --python 3.15 --with-requirements requirements.txt --resolution lowest-direct python tests.py`

Submitting Changes
------------------
In general, open PRs against _master_.  If a fix is also needed in
0.9.x, say so in the PR, and a maintainer will discuss it and backport
if agreed.  _branch-0.9_ and _master_ are no longer merged; changes
only move between them with a cherry-pick.

If a change is only relevant to 0.9.x, then open the PR against
_branch-0.9_, and make a note that it is not applicable to _master_.

Release Process
---------------
0.9.x Branch (only, see the _master_ branch version of this file for later releases)

- Run tests with CPython 2.7 (minimum and latest dependencies)
- Run tests with oldest supported CPython 3 (minimum and latest dependencies)
- Run tests with newest supported CPython 3 (minimum and latest dependencies)
- Create a draft release on GitHub, and populate it with a list of
  changes since the last release
- Update the VERSION in vobject/__init__.py in a branch off `branch-0.9` and merge it
  - Update your local branch `git switch branch-0.9 && git pull`
  - Tag the merge commit like "v0.9.x" `git tag -a v0.9.x -m "vobject 0.9.x"`
  - Push the tag `git push origin v0.9.x`
- Clean up old builds `rm -rf build dist`
- Make source distribution `python setup.py sdist`
- Make binary distribution `python setup.py bdist_wheel`
- Check the wheel in `dist/` and make sure it's named like `vobject-*-py2.py3-none-any.whl`
- Check the dists (in `dist/`) with `twine check dist/*`
- Upload both dists (from `dist/`) to PyPI.org with `twine`
- Create release from tag at GitHub
- Update release notes list on `py-vobject.github.io`
