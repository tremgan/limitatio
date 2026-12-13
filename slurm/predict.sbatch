#!/bin/bash
# Run a compiler over the annotated set on the D-INFK student cluster.
#
#   sbatch slurm/predict.sbatch
#
# One GPU because the scheduler caps a student job at one, whatever is asked.
# Apertus-8B in bf16 is ~16.1 GB against the card's 15.9 GB, so it is loaded in
# fp8, which is native on Blackwell and halves the weights.
#
# Run `uv sync --extra model` and pre-download the weights on the login node
# first; both need only the network, and doing them here burns GPU time.
#
#SBATCH --account=dl
#SBATCH --partition=jobs
#SBATCH --gpus=1
#SBATCH --constraint=5060ti
#SBATCH --time=01:00:00
#SBATCH --job-name=limitatio-predict
#SBATCH --output=slurm/logs/%x-%j.out
#SBATCH --error=slurm/logs/%x-%j.out

set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$HOME/limitatio}"
mkdir -p slurm/logs

# vLLM JIT-compiles kernels with nvcc at startup, and the link fails with
# "cannot find -lcudart": torch ships libcudart.so.13 but no unversioned
# symlink, which is what -lcudart resolves against. Point the linker and the
# loader at torch's own CUDA libraries and give them the name they expect.
CUDA_LIB="$PWD/.venv/lib/python3.12/site-packages/nvidia/cu13/lib"
ln -sf libcudart.so.13 "$CUDA_LIB/libcudart.so"
export LIBRARY_PATH="$CUDA_LIB:${LIBRARY_PATH:-}"
export LD_LIBRARY_PATH="$CUDA_LIB:${LD_LIBRARY_PATH:-}"

export LIMITATIO_TP="${LIMITATIO_TP:-1}"
export LIMITATIO_QUANT="${LIMITATIO_QUANT:-fp8_per_tensor}"
export HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false

echo "node       $(hostname -s)"
echo "model      ${LIMITATIO_MODEL:-swiss-ai/Apertus-8B-Instruct-2509}"
echo "prompt     ${LIMITATIO_PROMPT:-built-in}"
echo "tp         $LIMITATIO_TP"
echo "quant      ${LIMITATIO_QUANT:-none}"
echo "only       ${LIMITATIO_ONLY:-all 50 blocks}"
echo "spans      ${LIMITATIO_POINT:+pointed}${LIMITATIO_POINT:-copied}"
echo "unit       ${LIMITATIO_UNIT:-clause}"
nvidia-smi --query-gpu=index,name,memory.total --format=csv,noheader
echo

# --no-sync: the environment is built on the login node, not on a GPU.
# LIMITATIO_ONLY=Soliris narrows the run to one drug, for iterating on a block
# without paying for the other 49.
uv run --no-sync --extra model limitatio-predict --compiler llm \
    ${LIMITATIO_ONLY:+--only "$LIMITATIO_ONLY"} \
    ${LIMITATIO_ONLY:+--out "eval/preds-only-$LIMITATIO_ONLY${LIMITATIO_POINT:+-pointed}.json"} \
    ${LIMITATIO_UNIT:+--out "eval/preds-unit-$LIMITATIO_UNIT.json"}

echo
echo "done. copy the predictions back and score them where mlflow lives:"
echo "  rsync -a sc:~/limitatio/eval/preds-*.json eval/"
echo "  uv run limitatio-score eval/preds-llm-*.json"
