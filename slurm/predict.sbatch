#!/bin/bash
# Run a compiler over the annotated set on the D-INFK student cluster.
#
#   sbatch slurm/predict.sbatch
#
# Two GPUs because Apertus-8B in bf16 is ~16.1 GB and a 5060 Ti has 15.9 GB:
# it does not fit on one card, with or without KV cache. LIMITATIO_TP splits it.
#
# Run `uv sync --extra model` and pre-download the weights on the login node
# first; both need only the network, and doing them here burns GPU time.
#
#SBATCH --account=dl
#SBATCH --partition=jobs
#SBATCH --gpus=5060ti:2
#SBATCH --time=01:00:00
#SBATCH --job-name=limitatio-predict
#SBATCH --output=slurm/logs/%x-%j.out
#SBATCH --error=slurm/logs/%x-%j.out

set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-$HOME/limitatio}"
mkdir -p slurm/logs

export LIMITATIO_TP="${LIMITATIO_TP:-2}"
export HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false

echo "node       $(hostname -s)"
echo "model      ${LIMITATIO_MODEL:-swiss-ai/Apertus-8B-Instruct-2509}"
echo "prompt     ${LIMITATIO_PROMPT:-built-in}"
echo "tp         $LIMITATIO_TP"
nvidia-smi --query-gpu=index,name,memory.total --format=csv,noheader
echo

# --no-sync: the environment is built on the login node, not on a GPU.
srun uv run --no-sync --extra model limitatio-predict --compiler llm

echo
echo "done. copy the predictions back and score them where mlflow lives:"
echo "  rsync -a sc:~/limitatio/eval/preds-*.json eval/"
echo "  uv run limitatio-score eval/preds-llm-*.json"
