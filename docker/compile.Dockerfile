# The compile image. Pulls the Spezialitaetenliste, compiles Limitatio prose
# into predicates, writes the artifact the serving image reads. Runs on a
# schedule or on a cluster; never serves a request.
#
# It installs the core and the compiler, never the serving distribution, so
# fastapi is absent and `import limitatio.api` fails here by construction.
#
# On ETH Euler there is no Docker daemon, so pull it with Apptainer:
#   apptainer pull limitatio-compile.sif docker://ghcr.io/tremgan/limitatio-compile:latest
#   apptainer exec --nv limitatio-compile.sif limitatio-build --snapshot data/sl-2026-12.json.gz
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY core/ ./core/
COPY compile/pyproject.toml ./compile/
COPY compile/src/ ./compile/src/

RUN uv pip install --system --no-cache ./core ./compile
# The model backend lands here once the compile image needs to run llm.py.
# Adding it now would pull torch and CUDA into every CI build.
# RUN uv pip install --system --no-cache "./compile[model]"

ENV LIMITATIO_DATA=/app/data
VOLUME /app/data
CMD ["limitatio-build"]
