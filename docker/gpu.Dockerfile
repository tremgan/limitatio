# The compile image plus the model backend. One image for every experiment:
# what changes between runs is configuration, never the build.
#
#   LIMITATIO_MODEL    which weights          (default Apertus-8B-Instruct-2509)
#   LIMITATIO_PROMPT   a prompt file to try   (default the built-in one)
#   HF_HOME            where the weights live (mount it, never bake them in)
#
# Not built by CI: it carries torch and CUDA and takes minutes, so build and
# push it only when the compile code changes.
#
#   docker build -f docker/gpu.Dockerfile -t ghcr.io/tremgan/limitatio-gpu:latest .
#   docker push ghcr.io/tremgan/limitatio-gpu:latest
#
# On the cluster, where there is no Docker daemon:
#
#   apptainer pull limitatio-gpu.sif docker://ghcr.io/tremgan/limitatio-gpu:latest
#   apptainer exec --nv \
#     -B "$SCRATCH/hf:/hf" -B "$PWD/eval:/app/eval" \
#     --env HF_HOME=/hf,HF_HUB_OFFLINE=1,LIMITATIO_MODEL=swiss-ai/Apertus-70B-Instruct-2509 \
#     limitatio-gpu.sif limitatio-predict --compiler llm
FROM ghcr.io/tremgan/limitatio-compile:latest

RUN uv pip install --system --no-cache "vllm>=0.11"

WORKDIR /app
VOLUME /app/eval
CMD ["limitatio-predict", "--compiler", "llm"]
