# FieldCheck experiments

The study asks whether reopening a saved deliverable and reviewing its evidence recovers more credit than spending the same call allowance on drafting. `baseline` and `verified` use the same base model and task tools. The verified condition adds the completion checks and conditional review. This comparison measures their combined effect.

## Run a calibration task

For the mechanical pilot, Figure 1D of the PLE paper describes the engineering decision: the recommended cooling equipment must meet the load and hydraulic requirements for its life-cycle cost to be meaningful. After grading, check whether the issued package links the chosen equipment to those feasibility calculations and the 25-year comparison. Record a missing package, an unsupported engineering claim, and an evaluator startup fault separately. [PLE paper, Figure 1 and §5.3](https://arxiv.org/html/2610.30537v2#S1)

Use a Linux or WSL checkout, Docker, uv, and Harbor 0.20.0 with websockets. Accept the gated dataset terms and keep the Hugging Face and model credentials in a local env file outside the entry. Use one explicit judge across model families. The evaluator's setup guide covers the proxy, credentials and resource requirements. [Official evaluator guide](https://github.com/google-research/ple/blob/main/eval/README.md)

From the committed entry, run the following in Bash. Set `KIT`, `RUNS`, and `LOCAL_ENV` to the locations on your machine. The runner clones the **committed HEAD** into its own folder, sets the condition in that clone's manifest, and calls the official evaluator. Each experiment folder includes the exact kit revision, source revision, model, budget, task IDs, official results and exported artifacts.

```bash
KIT="$HOME/ple"
RUNS="$HOME/fieldcheck-runs"
LOCAL_ENV="$HOME/fieldcheck.env"
MODEL_A=google-cloud/gemini-4-neon
MODEL_B=google-cloud/gpt-oss-120b

uv run --with pyyaml python research/study.py run \
  --entry . --kit "$KIT" --env-file "$LOCAL_ENV" --out "$RUNS/pilot" \
  --model "$MODEL_A" --variant verified --cap 12 \
  --tasks engineers-estimate-check
```

Add `--prepare-only` to create the configured clone and print the evaluator command without starting a run. For a self-hosted model, pass its supported `openai-compatible/<id>` and `--model-base-url` as documented by the kit. The call cap includes review calls. Inspect actual usage and runtime after the pilot, then set the study size to fit the available compute. A cap on calls alone cannot establish a dollar ceiling.

## Compare models and budgets

The primary comparison uses a 32-call cap and two model families with one fixed judge. On the candidate target, the 16- and 64-call conditions measure the effect of changing budget. This design runs six full conditions (174 task runs before evaluator retries). The subcommand runs one condition at a time, so an experiment can be scheduled individually. The suggested models and budgets are initial choices.

```bash
set -e
run_condition() {
  uv run --with pyyaml python research/study.py run \
    --entry . --kit "$KIT" --env-file "$LOCAL_ENV" --out "$RUNS/$1" \
    --model "$2" --variant "$3" --cap "$4"
}
run_condition a-base32 "$MODEL_A" baseline 32
run_condition a-verify32 "$MODEL_A" verified 32
run_condition b-base32 "$MODEL_B" baseline 32
run_condition b-verify32 "$MODEL_B" verified 32
run_condition a-verify16 "$MODEL_A" verified 16
run_condition a-verify64 "$MODEL_A" verified 64
```

Preserve runs that fail and use the evaluator's retry or regrade instructions. Each comparison requires the same judge, code revision, evaluator revision, dataset revision and measured task IDs. In a controlled pilot, use the same subset for each condition and pass `--pilot` to the report.

## Make the figures and inspect losses

```bash
uv run --with pyyaml --with matplotlib python research/study.py report \
  "$RUNS"/{a-base32,a-verify32,b-base32,b-verify32,a-verify16,a-verify64} \
  --focus a-verify32 --cost seconds --out "$RUNS/report"
```

`conditions.csv` gives model, judge, budget, mean score, runtime, and usage when measured. `paired.csv` gives the mean within-task score difference for verification, improved/tied/regressed counts, and a fixed-seed paired bootstrap interval across tasks. That interval describes task variation for these runs. Replicate runs are needed to measure model and judge variability. `tasks.csv` supports tracing a difference back to one trial. Use `--cost calls` or `--cost tokens` when every task has the corresponding telemetry. Runtime is the official harness-execution duration. Each axis measures compute for the recorded task trial, excluding judge cost and infrastructure retries.

For each task that lost credit in the focus condition, open its trial directory from `run/results.json`. Compare the final saved file and verifier feedback with the protocol transcript. In `failure-review.csv`, enter one primary cause and an evidence locator, such as an output sheet and cell plus a verifier log line. Use consistent categories such as source misread, unit error, omitted deliverable, wrong assumption or exhausted budget. Leave ambiguous cases unlabeled. Rerun the report with `--annotations "$RUNS/report/failure-review.csv"`. Its chart accounts for every task, including full-credit tasks and unresolved losses. `score-vs-cost.png` and `failure-breakdown.png` come only from measured runs.

Compare one initially promising change that regressed with one that improved. Trace one quantity from the original estimate to the final deliverable for the case study selected before the runs, `engineers-estimate-check`. Separate observed actions from the published professional workflow used for comparison.

## Prepare the competition entry

Choose the final model and call cap using the measured trade-off. Set those in the actual entry and run the official evaluator on that entry to produce its matching unpacked `artifacts/`. The research clones use `--no-export` to keep the submission tree clean. Verify the committed entry with the official kit. Use the full submission commit SHA in the Kaggle writeup. Attach the cover and architecture from `figures/` and the two measured charts. Complete `writeup.md` using the tables and case evidence. The competition lists a 2,000-word limit. [Competition requirements](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview)
