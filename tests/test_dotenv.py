"""The two choices made about `.env` loading, which a well-meaning change could
quietly reverse. The parsing itself is python-dotenv's problem, not ours.
"""

import os
import subprocess
import sys

CODE = (
    "import os, limitatio_core;"
    "print(limitatio_core.DOTENV);"
    "print(os.environ.get('LIMITATIO_PROBE', '<unset>'))"
)


def run(cwd, env=None):
    out = subprocess.run([sys.executable, "-c", CODE], check=False, cwd=cwd, text=True,
                         capture_output=True, env={**os.environ, **(env or {})})
    assert out.returncode == 0, out.stderr
    found, value = out.stdout.splitlines()
    return found, value


def test_the_env_file_is_found_from_the_working_directory(tmp_path):
    """`usecwd`, not python-dotenv's default: the default searches upwards from
    the caller's own file, which once installed is site-packages."""
    (tmp_path / ".env").write_text("LIMITATIO_PROBE=from-file\n")
    found, value = run(tmp_path)
    assert found.endswith(".env") and str(tmp_path) in found
    assert value == "from-file"


def test_the_environment_beats_the_file(tmp_path):
    """A variable already set was put there by a job script, a container, or a
    deliberate one-off, and a file on disk should not win against it."""
    (tmp_path / ".env").write_text("LIMITATIO_PROBE=from-file\n")
    _, value = run(tmp_path, {"LIMITATIO_PROBE": "from-environment"})
    assert value == "from-environment"


def test_no_env_file_is_not_an_error(tmp_path):
    found, value = run(tmp_path)
    assert found == "" and value == "<unset>"
