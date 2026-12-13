# FieldCheck

FieldCheck is an autonomous engineering agent for Physical-Engineering’s Last Exam. It delivers files or performs actions in the task’s project apps, then checks what the recipient would actually receive. The competition hypothesis is that spending a small part of the call budget on reopening and repairing deliverables increases average credit, particularly on multi-file calculations. The official dev set is needed to measure that effect.

![FieldCheck architecture](research/figures/architecture.png)

## How it works

The worker keeps the original brief, the expected outputs, and a compact record of material facts with drawing, page, cell, or record references. It can inspect a PDF region, read a spreadsheet cell and its formula, inspect a ZIP member, or identify an IFC element and its world-space bounds. It creates files and runs engineering calculations inside the isolated task environment. The same agent can discover and use a task’s local MCP apps.

On proposed completion, FieldCheck reopens the declared outputs. For a material number, the worker or reviewer can bind variables to source cells and compare a dimensioned equation to a value in the saved spreadsheet, CSV or JSON, including a file inside the final ZIP. The checker returns the expected value, observed value, units, residual, and tolerance. A drawing transcribed by the model remains a model-supplied input even when its arithmetic passes.

For substantive tasks, a fresh call to the same model receives the brief, machine observations, and the worker’s source notes. It can inspect another source or read an app record before asking for a repair. Confirmed numerical mismatches go back to the worker. Retries, repairs, and reviews share a per-task limit of 64 model requests by default. Actual engineering correctness and the usefulness of that budget remain empirical questions.

## Local tests

From this entry directory, using Python 3.12 and uv:

```sh
uv run --python 3.12 --with-requirements requirements.txt --with pytest --with pyyaml --with matplotlib python -m pytest -q tests research/test_study.py
```

The tests use synthetic project files and a scripted model. One regression writes 10 cm for four 2.5 m conduit segments. It checks that the system reads both files, flags the mismatch, requests a repair, reopens the saved 1,000 cm value, and gives a fresh reviewer access to the source. Another runs the actual server over WebSocket and verifies file transfers, per-call token reports, and completion. These are software checks. Dev scores come from the official evaluator.

## Access for an OpenAI development run

1. Sign in to Hugging Face and request access to the gated PLE dataset. A token inherits the account’s access. [PLE dataset](https://huggingface.co/datasets/google/physical-engineerings-last-exam)
2. If you need a token, create a **Read** token, then run `uvx hf auth login` in the Linux or WSL environment used for evaluation. Paste the token at the hidden prompt. [Access tokens](https://huggingface.co/settings/tokens) · [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli)
3. Make `OPENAI_API_KEY` available to the evaluator. For a persistent secret file on WSL, the following Bash commands prompt privately and **create a new file** at `~/fieldcheck.env`. An existing file is preserved. Add a separate judge configuration there only if needed.

```bash
(
  set -euC
  umask 077
  read -rsp 'OpenAI API key: ' fieldcheck_key
  echo
  printf 'OPENAI_API_KEY=%s\n' "$fieldcheck_key" > "$HOME/fieldcheck.env"
)
```

## Run a scored pilot

Use Docker, uv and Harbor 0.20.0 with websockets from Linux or WSL. Use a Linux filesystem for the evaluation checkout. The kit revision used during development is `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`. The kit supports an OpenAI model for local experiments. The submission manifest targets `google-cloud/gemini-4-neon` based on the organizers’ published results across other harnesses. [Evaluation setup](https://github.com/google-research/ple/blob/main/eval/README.md) · [Model configuration](https://github.com/google-research/ple/blob/main/docs/models.md) · [Leaderboard](https://ple-bench.com/leaderboard)

On this Windows checkout, the following commands run **inside WSL**. They create a fresh Linux copy from the committed source. The official kit and Harbor may also be installed on another Linux machine.

```bash
git clone '/mnt/c/Users/naidu/Agent Harness' "$HOME/fieldcheck"
git clone '/mnt/c/Users/naidu/Agent Harness/.upstream/ple' "$HOME/ple"
cd "$HOME/fieldcheck"
export PATH="$HOME/.local/bin:$PATH"
read -rp 'OpenAI Chat Completions model available to this account: ' fieldcheck_model
uv run --with pyyaml python research/study.py run \
  --kit "$HOME/ple" --entry . --env-file "$HOME/fieldcheck.env" \
  --out "$HOME/fieldcheck-runs/openai-pilot" --model "openai/$fieldcheck_model" \
  --variant verified --cap 12 --tasks heat-rejection-life-cycle-cost --prepare-only
```

The preparation step prints the exact evaluator command. Running that command starts one scored engineering task with deterministic grading. The 12-call setting limits harness requests per attempt. Tokens, output length and model pricing determine the charge. Experiment results stay in the separate run directory. To reproduce this setup on another machine, clone the official kit from GitHub and check out the recorded revision. [Official repository](https://github.com/google-research/ple)

## Competition submission

The [experiment guide](research/README.md) describes the matched two-model study, cost curve and failure annotations. The [writeup draft](research/writeup.md) contains fields for observed results and the final commit SHA. `research/figures/` contains the cover and architecture figure.

For the final entry, run the kit from its own directory against the chosen entry and model. Supply the proxy settings for the sponsored model and the dataset login. The full evaluation generates the unpacked `artifacts/`. Commit the inspected outputs with the code, run both official checks, and put that final SHA and repository URL in the Kaggle writeup. The implementation checkpoint before the scored run is a development commit.

```bash
uv run python eval/run.py ../fieldcheck --env-file "$HOME/fieldcheck.env"
uv run python -m kit artifacts ../fieldcheck
# After committing the generated artifacts in the entry directory
uv run python -m kit check ../fieldcheck --env-file "$HOME/fieldcheck.env"
```

FieldCheck and the upstream Google PLE protocol bridge use the Apache License 2.0. The bridge retains its upstream notice. [Official protocol](https://github.com/google-research/ple/blob/main/docs/protocol.md)
