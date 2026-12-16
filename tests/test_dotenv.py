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


#: Every optional key in `.env.example`, which the file ships blank: copying it
#: to `.env` puts an empty string in the environment for each, and a `get`
#: default does not fire on one. `Path("")` is the working directory, which
#: exists, so the failure is not a missing file but a read against a directory.
BLANK = (
    "import limitatio_core, pathlib;"
    "from limitatio_core import paths, vocab;"
    "from limitatio import store;"
    "from limitatio_compile.compiler import llm;"
    "print(paths.data_dir(), vocab._dir(), store.SERVING, llm.RUNS, sep='\\n')"
)


def test_a_key_set_but_empty_still_falls_back_to_its_default(tmp_path):
    blank = dict.fromkeys(
        ("LIMITATIO_DATA", "LIMITATIO_VOCAB", "LIMITATIO_SERVING", "LIMITATIO_EXPERIMENTS"), ""
    )
    out = subprocess.run([sys.executable, "-c", BLANK], check=False, cwd=tmp_path, text=True,
                         capture_output=True, env={**os.environ, **blank})
    assert out.returncode == 0, out.stderr
    data, voc, serving, runs = out.stdout.splitlines()
    assert data == "data" and voc == "vocab"
    assert runs == "experiments.toml"
    assert serving.endswith("limitatio/serving.toml"), "the packaged file, not the directory"
