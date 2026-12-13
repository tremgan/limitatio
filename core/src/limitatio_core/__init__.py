"""The contract both halves share: the predicate schema, how a predicate is
evaluated against a case, and where the artifact lives.

Importing this also loads `.env`, because the compilers read their settings at
import time and both halves depend on this package, so it is the one place
that runs before anything needs a variable.
"""

from dotenv import find_dotenv, load_dotenv

#: Where the `.env` that was loaded came from, or "" if there was none. Worth
#: recording: a run that reads the wrong file is worse than one that reads
#: none, and `find_dotenv` searches upwards.
DOTENV = find_dotenv(usecwd=True)

# `usecwd`, not the default: the default walks up from this file, which once
# installed is site-packages. Searching from the working directory is what
# makes `.env` in the project root mean the project.
#
# `override=False` is the default and the right one: a variable already in the
# environment was put there deliberately -- by a job script, a container, or a
# one-off on the command line -- and a file on disk should not beat it.
#
# `verbose=True` so a line python-dotenv cannot parse is reported. A malformed
# `.env` otherwise fails as a missing variable much later, which is a bad way
# to learn that a key was pasted without its name.
load_dotenv(DOTENV, override=False, verbose=True)
