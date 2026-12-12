"""The serving package must never reach into the compiler.

The seam between them is the compiled artifact on disk, not an import. If this
test fails, the serving image has just acquired a reason to carry torch.
"""

import pathlib
import re
import sys

SERVE = pathlib.Path(__file__).parent.parent / "serve" / "src" / "proviso"
FORBIDDEN = re.compile(r"\b(proviso_compile|torch|vllm|transformers|outlines|xgrammar)\b")


def test_no_serving_module_names_the_compiler_or_a_model_library():
    offenders = []
    for f in sorted(SERVE.glob("*.py")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if line.lstrip().startswith(("import ", "from ")) and FORBIDDEN.search(line):
                offenders.append(f"{f.name}:{n}: {line.strip()}")
    assert not offenders, "serving package imports compile-side code:\n" + "\n".join(offenders)


def test_importing_the_api_does_not_load_the_compiler():
    for mod in [m for m in sys.modules if m.startswith("proviso_compile")]:
        del sys.modules[mod]
    import proviso.api  # noqa: F401

    assert not [m for m in sys.modules if m.startswith("proviso_compile")]


def test_serving_distribution_declares_no_compile_dependency():
    txt = (pathlib.Path(__file__).parent.parent / "serve" / "pyproject.toml").read_text()
    deps = txt.split("dependencies = [", 1)[1].split("]", 1)[0]
    assert not FORBIDDEN.search(deps), deps
