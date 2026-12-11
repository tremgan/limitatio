FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

# Dependencies change far less often than the snapshot, so install first.
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN uv pip install --system --no-cache .

COPY data/ ./data/
ENV PROVISO_DATA=/app/data

EXPOSE 8000
CMD ["uvicorn", "proviso.api:app", "--host", "0.0.0.0", "--port", "8000"]
