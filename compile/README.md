# limitatio-compile

Compiles Swiss Spezialitätenliste Limitatio prose into machine-checkable
predicates, so the serving half can evaluate a patient case against them
without a model.

This distribution is the compiling half. It runs offline, once per text hash,
wherever the API key is; `limitatio` is deliberately absent from its
dependencies, so this image cannot import the API even by accident and
`tests/test_boundary.py` enforces that in both directions.

## What is where

```
pull.py      the federal API -> one record per limitation block
segment.py   markup in, text out. Language-independent: the author's own
             <br>, </p> and <li> are the same in German, French and Italian
route.py     everything read off a block that is not a condition: which half
             a segment is -- payment, cost_approval, transmit, cross_ref,
             obligation, condition -- and the record built out of those
             halves, `entry` left empty. German cues, so it is one language's,
             and the model is not filtered by it
compiler/    fills `entry` and nothing else
spans.py     every condition carries a verbatim span, or the compile is dropped
atc.py       the drug half of the ATC vocabulary, out of the snapshot itself
main.py      compile every block, reject, export
eval/        measuring the compilers: predict, score, audit, scoreboard
```

Three compilers behind one `compile_block(block) -> Limitatio`:

| | |
|---|---|
| `rules.py` | regex. No model, no key, and what the CI gate compiles. Not a baseline for the model: a regex finds only what somebody already named. |
| `llm.py` | Apertus over the hosted endpoint, through `remote.py` or `agent.py` |
| `replay.py` | rebuilds predicates from a scored predictions file, so a published number describes what is served |

A run is named rather than configured. `experiments.toml` holds one table per
run and the predictions file records which table produced it, with what it lost.

## Running it

```bash
uv run limitatio-pull                    # -> data/sl-YYYY-MM.json.gz
uv run limitatio-build                   # rules, offline -> the export
uv run limitatio-eval                    # the gate: rejections, yield, coverage
LIMITATIO_RUN=dx uv run limitatio-predict --compiler llm
uv run limitatio-score eval/preds-dx2.json --against eval/preds-baseline.json
```

`limitatio-build --compiler llm` and `limitatio-predict` need
`LIMITATIO_API_KEY`, from `.env`. Nothing else here does. Never read a run's
status off a pipe: piping a prediction job through `tail` once reported exit 0
over a traceback that had lost the whole run.

Full documentation in the repository: https://github.com/tremgan/limitatio
