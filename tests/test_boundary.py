"""The dependency graph is a line: core <- backend, core <- compile.

The seam between the two halves is the compiled artifact on disk, not an
import, and neither half may reach the other. If this test fails, one of the
images has just acquired a reason to carry something it does not run: torch in
the clinic, or fastapi on the GPU node.
"""

import pathlib
import re
import sys
import tomllib

ROOT = pathlib.Path(__file__).parent.parent
CORE = ROOT / "core" / "src" / "limitatio_core"
SERVE = ROOT / "backend" / "src" / "limitatio"
COMPILE = ROOT / "compile" / "src" / "limitatio_compile"

FORBIDDEN = re.compile(
    # `openai` joined this list when the compiler stopped hand-rolling the
    # endpoint client: serving holds patient data and must carry no way to
    # reach a model at all, a hosted one least of all.
    r"\b(limitatio_compile|torch|vllm|transformers|outlines|xgrammar|pydantic_ai|openai)\b"
)
SERVING = re.compile(r"\b(limitatio\.\w+|fastapi|uvicorn)\b")


def _imports(pkg: pathlib.Path) -> list[tuple[str, int, str]]:
    return [
        (f.name, n, line.strip())
        for f in sorted(pkg.rglob("*.py"))
        for n, line in enumerate(f.read_text().splitlines(), 1)
        if line.lstrip().startswith(("import ", "from "))
    ]


def _deps(dist: str) -> list[str]:
    cfg = tomllib.loads((ROOT / dist / "pyproject.toml").read_text())
    return cfg["project"]["dependencies"]


def test_no_serving_module_names_the_compiler_or_a_model_library():
    bad = [f"{f}:{n}: {line}" for f, n, line in _imports(SERVE) if FORBIDDEN.search(line)]
    assert not bad, "serving package imports compile-side code:\n" + "\n".join(bad)


def test_no_compile_module_names_the_serving_package():
    bad = [f"{f}:{n}: {line}" for f, n, line in _imports(COMPILE) if SERVING.search(line)]
    assert not bad, "compile package imports the serving distribution:\n" + "\n".join(bad)


def test_the_core_depends_on_neither_half():
    bad = [
        f"{f}:{n}: {line}"
        for f, n, line in _imports(CORE)
        if FORBIDDEN.search(line) or SERVING.search(line)
    ]
    assert not bad, "the shared core reaches into a half:\n" + "\n".join(bad)
    # The core is what the serving image is built from, so its dependency list
    # is a decision each time, not a default. pydantic is the schema;
    # python-dotenv reads `.env` and is pure Python with nothing behind it.
    # Anything else wants an argument in the commit that adds it.
    assert _deps("core") == ["pydantic>=2.9", "python-dotenv>=1.0"], \
        "the core gained a dependency; the serving image is built from it"


def test_importing_the_api_does_not_load_the_compiler():
    for mod in [m for m in sys.modules if m.startswith("limitatio_compile")]:
        del sys.modules[mod]
    import limitatio.api  # noqa: F401

    assert not [m for m in sys.modules if m.startswith("limitatio_compile")]


def test_neither_distribution_declares_the_other():
    assert not [d for d in _deps("backend") if FORBIDDEN.search(d)]
    # "limitatio-core" contains "limitatio", so match the requirement name exactly.
    names = [re.split(r"[<>=!~\[ ]", d, 1)[0] for d in _deps("compile")]
    assert "limitatio" not in names, f"the compile distribution pulls in the serving app: {names}"
