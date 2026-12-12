# The compile image. Pulls the Spezialitaetenliste, compiles Limitatio prose
# into predicates, writes the artifact the serving image reads. Runs on a
# schedule or on a cluster; never serves a request.
#
# On ETH Euler there is no Docker daemon, so pull it with Apptainer:
#   apptainer pull proviso-compile.sif docker://ghcr.io/tremgan/proviso-compile:latest
#   apptainer exec --nv proviso-compile.sif proviso-build --snapshot data/sl-2026-12.json.gz
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY serve/pyproject.toml serve/README.md ./serve/
COPY serve/src/ ./serve/src/
COPY compile/pyproject.toml ./compile/
COPY compile/src/ ./compile/src/

RUN uv pip install --system --no-cache ./serve ./compile
# The model backend lands here once a compiler actually imports it. Adding it
# now would pull torch and CUDA for code that does not exist yet.
# RUN uv pip install --system --no-cache "./compile[model]"

ENV PROVISO_DATA=/app/data
VOLUME /app/data
CMD ["proviso-build"]
