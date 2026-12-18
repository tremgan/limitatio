# The API image. Reads compiled predicates, evaluates a case, nothing else.
# No model, no weights, no GPU, and no page: the client is a separate image
# served from a separate app, so a copy change no longer redeploys the
# evaluator. This is what runs on the machine that holds patient data.
#
# Built from the repository root, not from this directory, because it needs
# `core/` and `vocab/` as well:
#   docker build --platform linux/amd64 -f backend/Dockerfile .
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY core/ ./core/
COPY backend/pyproject.toml backend/README.md ./backend/
COPY backend/src/ ./backend/src/
# The closed vocabularies, resolved cwd-relative by `vocab._dir()`. Without them
# `specialties()` and `_scales()` return empty and `Severity.check` falls back to
# a raw substring test -- so a clause limited to "schwer" was satisfied by
# "mittelschwerer Verlauf", and by "nicht schwer". That is the exact failure the
# closed vocabulary exists to prevent, switched off in the only deployment that
# holds patient data, and no test saw it because conftest.py points the suite at
# the checkout's copy.
COPY vocab/ ./vocab/
RUN uv pip install --system --no-cache ./core ./backend

EXPOSE 8000
CMD ["uvicorn", "limitatio.api:app", "--host", "0.0.0.0", "--port", "8000"]
