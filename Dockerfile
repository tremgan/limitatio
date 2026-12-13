# The serving image. Reads compiled predicates, evaluates a case, nothing else.
# No model, no weights, no credentials, no GPU. This is what runs on the
# machine that holds patient data.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY core/ ./core/
COPY serve/pyproject.toml serve/README.md ./serve/
COPY serve/src/ ./serve/src/
RUN uv pip install --system --no-cache ./core ./serve

COPY data/predicates-*.json.gz ./data/
ENV LIMITATIO_DATA=/app/data

EXPOSE 8000
CMD ["uvicorn", "limitatio.api:app", "--host", "0.0.0.0", "--port", "8000"]
