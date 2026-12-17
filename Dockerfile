# The serving image. Reads compiled predicates, evaluates a case, nothing else.
# No model, no weights, no credentials, no GPU. This is what runs on the
# machine that holds patient data.

# The page is built here rather than committed, so `serve/src/limitatio/static/`
# is build output and the repo carries the sources it came from. Node reaches
# only this stage: the image that ships has a Python runtime and nothing else.
FROM node:22-alpine AS web
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN cd frontend && npm ci
COPY frontend/ ./frontend/
# `vite.config.js` writes to ../serve/src/limitatio/static, so this lands at
# /app/serve/src/limitatio/static and is copied into the package below.
RUN cd frontend && npm run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY core/ ./core/
COPY serve/pyproject.toml serve/README.md ./serve/
COPY serve/src/ ./serve/src/
# The built page, into the package rather than beside it. `api.py` resolves
# `static/` relative to its own file, so it ships inside the wheel and resolves
# the same way in a checkout. Anywhere else makes it cwd-relative, which is how
# the vocabularies came to be silently empty in production.
COPY --from=web /app/serve/src/limitatio/static ./serve/src/limitatio/static
# The closed vocabularies, resolved cwd-relative by `vocab._dir()`. Without them
# `specialties()` and `_scales()` return empty and `Severity.check` falls back to
# a raw substring test -- so a clause limited to "schwer" was satisfied by
# "mittelschwerer Verlauf", and by "nicht schwer". That is the exact failure the
# closed vocabulary exists to prevent, switched off in the only deployment that
# holds patient data, and no test saw it because conftest.py points the suite at
# the checkout's copy.
COPY vocab/ ./vocab/
RUN uv pip install --system --no-cache ./core ./serve


EXPOSE 8000
CMD ["uvicorn", "limitatio.api:app", "--host", "0.0.0.0", "--port", "8000"]
