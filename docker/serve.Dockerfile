# The serving image. Reads compiled predicates, evaluates a case, nothing else.
# No model, no weights, no credentials, no GPU. This is what runs on the
# machine that holds patient data.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY serve/pyproject.toml serve/README.md ./
COPY serve/src/ ./src/
RUN uv pip install --system --no-cache .

COPY data/predicates-*.json.gz ./data/
ENV PROVISO_DATA=/app/data

EXPOSE 8000
CMD ["uvicorn", "proviso.api:app", "--host", "0.0.0.0", "--port", "8000"]
