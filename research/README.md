# Atlas Caliper experiments

For your first trial, start with [PLE setup on a new machine](ple-setup.md). For a sample without dataset access or model keys, follow the [laptop guide](../START-HERE.md).

Atlas runs one PLE agent with six roles. Intake records the brief. The controller routes work among General engineering, Spreadsheet, Drawing and App. Reviewer receives a fresh view of the evidence. Python checks the actual files.

The study asks whether reopening a saved deliverable and reviewing its evidence recovers more credit than spending the same call allowance on drafting. `baseline` and `verified` share the model, intake, specialist prompts and task tools. The verified condition reserves calls for checks, review and repairs. A paired score change measures this bundle. Attributing the change to any one component requires a separate ablation.

For the current implementation, see [verification rules and worked examples](verification.md). For new trials, see [private model serving](serving.md) and [credential setup](serving.md#configure-private-credentials).

## Local study at `729e278`

The [first fifteen measured results](evidence/729e278-first-fifteen.json) are the frozen original-run checkpoint, not the current follow-up count. The interim figures show recorded task scores and missing grades without a 29-task mean or cross-model comparison. The only full-credit local judge result in that checkpoint has an invalid 877-byte Word package. Render those historical figures with `python -m research.checkpoint_figures`.

The [memo diagnostic](evidence/729e278-memo.json) used the eight-call Gemma configuration on one task as a separate check of the local judge. Run `python -m research.memo_diagnostic "$PROBE"` from the analysis checkout with PyYAML installed. Supply the original probe condition folder including its private kit export. The reader verifies the public task slug, verifier ID, normalized score, judge and both copies of the memo. A positive ZIP test by itself does not verify a Word document.

We planned four local conditions and ran two. Gemma and Qwen each had an eight-call cap on the same 29 briefs. The four-call and baseline Gemma runs are deferred. We used source `729e278351c1439a036cae7480acb125489ef599`, PLE kit `40357c967e22240509792623c54ffd4a61e044d3`, the WSL networking adjustment and cached dataset `a10b6d1b56534e2b029615b9df903e13d0a20ad7`. The original six sponsored configurations remain a separate plan. We scheduled the 58 task-model cases with one concurrent task, a 32,768-token context, text-only structured turns and a maximum of 1,200 tokens per reply. The fixed rubric judge is Gemma 3 4B IT, Q4_K_M, alias `atlas-ple-gemma`. It shares weights with the Gemma worker. Scores may differ with another judge. The comparison does not measure a sponsored model.

| Folder | Local worker alias | Policy | Maximum calls | Status |
| --- | --- | --- | ---: | --- |
| gemma-v8 | atlas-ple-gemma | Verified | 8 | 27/29 measured; two solar startup failures |
| qwen-v8 | atlas-ple-qwen | Verified | 8 | 25/29 measured; two solar startup failures and two missing rubric grades |
| gemma-v4 | atlas-ple-gemma | Verified | 4 | Deferred |
| gemma-b8 | atlas-ple-gemma | Baseline | 8 | Deferred |

We paused the original evaluator after 15 Gemma grades. We continued locally using audited cached images through the kit’s `--tasks-dir` option. These measurements used modified staging. A missing judge result or failed environment start remains unmeasured. We withhold full-cohort means and a cross-model ranking.

### Read the local comparison

The saved comparison has 52 grades across the 58 task-model cases. On the same 25 measured tasks, Gemma's descriptive mean is 0.2029406 and Qwen's is 0.21311648. This incomplete intersection does not establish a cross-model winner. Preserve these counts when inspecting separate diagnostics that repair an application image, shorten the judge's evidence or impose additional generation constraints. Those changes define a different condition; they do not silently complete the original rows.

All six [recovery checks](recovery-729e278.md) have recorded diagnostic grades. The two initial Gemma solar grades are failure zeros after HTTP 400 errors and unsuccessful worker endings. Qwen completed both repaired solar tasks with grades of 0.220779 and 0.940299. Its two saved-output judge diagnostics scored 0.032787 and 0.307692. The [sanitized recovery record](evidence/729e278-recovery.json) preserves changed conditions and exit codes.

On January 1, a [separate Gemma retry](evidence/729e278-solar-retry.json) joined adjacent user messages for the two solar tasks. All 16 worker calls succeeded. Supplemental review scored 1.000 with Gemma judging its own work. Witness testing scored 0.000 with no rendered evidence for 30 criteria and four failed programmatic checks. Keep both retries and the six earlier diagnostics outside the original paired figures and means. We tested the [Gemma formatting change](../tests/test_structured_turns.py) separately offline. We did not score it in the frozen 29-task study.

Docker Desktop lists the task slug, followed by a short trial ID. An `env-main` container supplies the worker's tools and files. A `verifier` container checks the saved work. LM Studio hosts the model on the laptop. On Qwen tasks it can switch from Qwen to Gemma when the verifier needs rubric grading. Some tasks use deterministic checks only. The desktop window can be closed during a run if the engine keeps running. Check `docker ps` for active tasks. Brief gaps are normal between containers.

The private live view shows the task and the loaded model separately. A loaded model does not prove a completed call. The grade counters advance only after the evaluator saves a consistent result and export. If the task label says the snapshot is delayed, verify the running containers and LM Studio before intervening.

For offline comparison, run `python -m research.paired_figures` with Matplotlib installed. It reads the sanitized task rows from `research/evidence/729e278-local-pair.json` and regenerates both local figures in `research/figures/`. The score plot and descriptive means use task IDs with grades for both workers. Token counts sum input and output for the worker only. Missing token telemetry suppresses a plot point without dropping a valid score from the paired means. With a single eight-call cap the plot describes observed usage, not the effect of increasing the budget. The Gemma breakdown includes every development task and identifies invalid Word packages independently of rubric credit. Neither plot combines separate image-repair or shortened-context diagnostics.

### Reusing Docker environments

The two active conditions reuse the same task environments. Keep those images and the harness until grading and any retries finish. Check Windows free space separately from `docker system df`. Docker Desktop can reuse space inside its virtual disk while Windows continues to report the same file size.

This dataset revision has 17 tasks whose verifier uses the task image. The kit derives the image tag from the task name and the first 20 characters of the environment digest. To reuse an image across names, compare the complete environment digest, paths, contents, file types, permissions and owners first. Keep a private record of both tags and the image ID. Each task still gets its own working directory, tests and grade. A matching Dockerfile alone is insufficient.

After a test finishes, check for containers using its image and check the queue for future use. Remove only obsolete tags from your own tests. Leave volumes and the run directories intact. Losing a local image can require another download. Losing a trial can prevent an audit or regrade.

### Running the local comparison

Use [Qwen3 4B Instruct 2507 Q4_K_M](https://huggingface.co/lmstudio-community/Qwen3-4B-Instruct-2507-GGUF/tree/4edb920b6f14e3b9284d4502a6485103d72cde05) for the second worker. With both endpoint variables supplied as in the calibration instructions, repeat the following command for each table row. Keep all 29 tasks selected. `--prepare-only` checks configuration without running the model. Check the alias and context in the model server before executing each printed command.

```sh
python research/study.py run --entry "$ENTRY" --kit "$KIT" --out "$STUDY/$NAME" \
  --model "openai-compatible/$ALIAS" --model-base-url "$LOCAL_URL" --env-file "$LOCAL_ENV" \
  --variant "$POLICY" --cap "$CALLS" --structured-turns --trials 1 --attempts 1 --prepare-only
```

For a local report, use `--focus gemma-v8 --cost calls` with the two active folders. A missing result is unmeasured. For grading failures use the kit’s `--regrade` on the original run. For infrastructure failures, retain the first export, rerun exactly its missing tasks in a new sibling folder with the same committed condition entry, and copy the original `study.json` to that sibling with only `selected` changed to the missing IDs. Its `run/` must contain the kit's unmodified outputs. Append `--retry gemma-v8 "$STUDY/retry-1"` to the report command for that example. Supply every retry in order. The reader checks both exports and preserves every first measurement, including zero. Recovered trial paths are relative to the folders’ common parent. A combined analysis never replaces the kit's own exports.

After independent loss review, populate the report's `failure-review.csv`. Render the reviewed charts with `python -m research.local_figures --study "$STUDY/report"`. They measure normalized score against mean worker and reviewer calls, excluding judge calls. The two active runs share one eight-call budget, so they cannot measure budget scaling or a verification ablation.

## Offline audit of the 29 briefs

See [the measured audit and study status](evaluation-41836f9.md). The [ZIP controls](evidence/747b74d-audit.json) and [six prepared configurations](evidence/41836f9-matrix.json) appear under **Benchmarks** even in a clean checkout. Each lists the revision used.

Use a Python 3.11 or 3.12 environment with the project requirements and PyYAML. The following example uses an existing gated dataset cache. Replace the kit and dataset locations with the local paths for your machine. Run from the checkout whose harness you intend to measure.

```bash
KIT="$HOME/ple"
CACHE="$HOME/.cache/plebench/tasks"
DATASET=a10b6d1b56534e2b029615b9df903e13d0a20ad7
uv run --python 3.12 --with-requirements requirements.txt --with pyyaml \
  python -B -m research.preflight_audit --kit "$KIT" --cache "$CACHE" \
  --dataset-revision "$DATASET" --code-revision "$(git rev-parse HEAD)" \
  --kit-revision "$(git -C "$KIT" rev-parse HEAD)"
```

The cache layout is `<cache>/<revision>/tasks/<id>/instruction.md`. An optional second `--cache` can supply missing files. The audit rejects conflicting copies. The declared Git revisions are supplied by the caller, so use clean checkouts and check the reported manifest digest. The audit reads the briefs and public manifest. It has no download, model or grading step. The first uv setup may fetch dependencies.

Exit 0 requires at least one listed ZIP per applicable task, no unexpected ZIP, four correctly held invalid cases per matched path and acceptance of each structurally valid synthetic ZIP. The positive control builds from intake alone, using a sample JSON member when only a destination is known. It checks the digest, member count and registered file requirements. `positive_control.accepted_with_other_holds` counts structural passes where a separate check still held the project. Check `zip_paths.partial_match_tasks` for incomplete coverage. Exit 1 indicates failed or missing evidence. Exit 2 indicates invalid setup. No synthetic package earns engineering credit.

## Run a calibration task

For a local endpoint that enforces JSON Schema, `--structured-turns` enables a text-only experiment with 1,200 tokens per reply. Verified ZIP tasks with an explicit destination and no connected apps can issue one short Python module per turn. The task container executes the code. The host never executes the returned source. Monitor `script_exec_requests`, `script_exit_zero` and `changed_file_rechecks` alongside the score. A repair request alone does not show that any file changed.

An import failure prompts the next worker to try a standard library alternative. An incomplete module reply reduces the next step to eight physical lines until a valid step arrives. Partial replies cannot run. These follow-up changes came after the measured runs below and still need live evaluation.

Run `python research/trajectory_counts.py FILE` on a local exported `trajectory.json` to count recorded reads, writes and shell requests. The tool emits no commands, filenames or brief text. Recorded repeats compare the command strings in the export. Inspect the truncation count before treating two commands as identical. A shell command may write files independently of the write tool.

To reproduce the local [authoring comparison](evidence/gemma-authoring.json), run the following from the source root with PyYAML installed. Supply the four original study folders in chronological order. The utility checks their live results, export records, model alias, dataset revision, kit, call and token limits. The operator must independently confirm the LM Studio model and WSL networking configuration. The code cannot recover those details from an alias. The output contains only public identifiers, experiment settings and aggregate numbers.

```sh
python -m research.authoring_comparison "$RECOVERY" "$MODULES" "$SYNTAX" "$GROUPED"
```

For the mechanical pilot, Figure 1D of the PLE paper describes the engineering decision: the recommended cooling equipment must meet the load and hydraulic requirements for its life-cycle cost to be meaningful. After grading, check whether the issued package links the chosen equipment to those feasibility calculations and the 25-year comparison. Record a missing package, an unsupported engineering claim, and an evaluator startup fault separately. [PLE paper, Figure 1 and §5.3](https://arxiv.org/html/2610.30537v2#S1)

Use a Linux or WSL checkout, Docker, uv, and Harbor 0.20.0 with websockets. Accept the gated dataset terms and keep the Hugging Face and model credentials in a local env file outside the entry. Use one explicit judge across model families. The evaluator's setup guide covers the proxy, credentials and resource requirements. [Official evaluator guide](https://github.com/google-research/ple/blob/main/eval/README.md)

Run the following in Bash from the committed entry. Set `KIT`, `RUNS`, and `LOCAL_ENV` for the machine. The runner clones the **committed HEAD** into a new folder, sets the condition in that clone's manifest and records source and evaluator revisions in `study.json`. This example prepares the cooling task for a new trial. The historical [cooling result](cooling-pilot.md) used a separate OpenAI configuration and spending guard.

```bash
KIT="$HOME/ple"
RUNS="$HOME/atlas-runs"
LOCAL_ENV="$HOME/atlas-ple.env"
MODEL_A=google-cloud/gemini-4-neon
MODEL_B=google-cloud/gpt-oss-120b

uv run --with pyyaml python research/study.py run \
  --entry . --kit "$KIT" --env-file "$LOCAL_ENV" --out "$RUNS/pilot" \
  --model "$MODEL_A" --variant verified --cap 12 \
  --tasks heat-rejection-life-cycle-cost --attempts 1 --prepare-only
```

Preparation prints a command to run from the kit directory. Running that command initiates inference and can incur model charges. The call cap includes review and retries. A call cap alone cannot enforce a dollar ceiling. For a self-hosted model, pass its supported `openai-compatible/<id>` and `--model-base-url` as documented by the kit.

## Compare models and budgets

The matrix command prepares six isolated checkouts and prints six commands. Preparation requires a clean tracked source revision and runs locally without invoking the evaluator. Use a fresh output directory. The default model pair requires the [PLE model proxy](https://github.com/google-research/ple/blob/main/docs/models.md). For a different pair supply two supported IDs and the corresponding credentials in the external env file. Use a fixed judge endpoint and model for every judged task, and record the judge and provider version in the study notes.

```bash
STUDY="$RUNS/paired"
uv run --with pyyaml python research/study.py matrix \
  --entry . --kit "$KIT" --env-file "$LOCAL_ENV" --out "$STUDY" \
  --model-a "$MODEL_A" --model-b "$MODEL_B"
```

The four 32-call conditions compare baseline with verified on both models. Two more verified conditions test 16 and 64 calls on model A. Running every printed command costs up to 6,032 harness requests across 174 task attempts plus judge usage. Each command allows one evaluator attempt and one concurrent task. Time and price the two families on a small matched subset first. The historical single-task estimate cannot price this study.

Run the approved commands from `$KIT` one at a time. Preserve interrupted runs and follow the evaluator's retry or regrade instructions. The kit fetches the current dataset revision for each live run. Compare `tasks_revision` in each `run/results.json` against the first completed run before continuing. The report requires matching judge name, code, evaluator, dataset revision and measured task IDs. For pilot reports, prepare the same subset with `run --tasks` and pass `--pilot` to the report.

### Separate diagnosis from comparisons

Use `measured_scores()` for diagnosis when a saved deliverable earned a score but the harness crashed or the endpoint stopped it. Such scores cannot support a controlled comparison. Ordinary policy stops, including an exhausted call budget, remain in the denominator when the evaluator measured them. Compare the same task cohort and token ceiling under clean harness commits. Preserve the complete results, export and original trial logs.

Use the evaluator's normal dataset resolution so it records the repository and revision. An explicit `--tasks-dir` omits this provenance even when it points at a local cache. If a grader reruns, keep evidence of the same judge and exact dataset revision. Exclude regrades with an override, a revision fallback or unverified provenance. The evaluator can retain the original revision in its report even after an override, so check the replay command and logs before publishing.

## Make the figures and inspect losses

Run from the Atlas directory after all six conditions complete. Existing installations with a private `~/fieldcheck.env` can use that path for `LOCAL_ENV`. The report copies the tracked architecture diagram alongside both measured figures. Regenerate the standalone cover and diagram with `uv run --with matplotlib python research/illustrate.py`.

```bash
uv run --with pyyaml --with matplotlib python research/study.py report \
  "$STUDY"/{a-base32,a-verify32,b-base32,b-verify32,a-verify16,a-verify64} \
  --focus a-verify32 --cost seconds --out "$STUDY/report"
```

Use `conditions.csv` for the cross-model table. `paired.csv` reports baseline and verified means, score, call, time and token differences plus improved, tied and regressed task counts. In `tasks.csv`, match `delta_vs_baseline` on the same task across the two verified 32-call conditions. Inspect both shared gains and model-specific losses in the listed trials. Blank usage means incomplete evidence. Use `--cost calls` or `--cost tokens` when all tasks have complete telemetry. Runtime covers harness execution for the recorded trial. Judge and infrastructure retry costs require separate accounting.

`scaling.csv` compares adjacent caps with fixed-seed paired bootstrap intervals over tasks. The chart footer reports the observed incremental score and interval at the last budget step. Its upper endpoint estimates plausible gain over that tested interval only. Our exploratory plateau rule requires three tested budgets, all 29 tasks, an increase in measured compute and a 95% interval wholly within ±0.01 score. A wide interval leaves the plateau unresolved. Repeated runs are needed to assess model and judge variability.

For each task that lost credit in the focus condition, compare the saved file, verifier feedback and protocol transcript. In `failure-review.csv`, enter one primary cause and an evidence locator such as an output sheet and cell plus a verifier log line. Use consistent categories such as drawing misread, wrong code clause, unit error, ungradable deliverable or early stop. Leave ambiguous cases unlabeled. Rerun the report with `--annotations "$STUDY/report/failure-review.csv"`. Its chart accounts for every task, including full-credit tasks and unresolved losses. `score-vs-cost.png` and `failure-breakdown.png` come only from measured runs.

Compare one initially promising change that regressed with one that improved. Trace one quantity from the original estimate to the final deliverable for the case study selected before the runs, `engineers-estimate-check`. Separate observed actions from the published professional workflow used for comparison.

## Prepare the competition entry

Choose the final model and cap from the measured trade-off. For a complete sponsored condition, reuse the selected clone and its own captured artifacts. Each `--no-export` run preserves these under `run/artifacts/`. The following example assumes the 32-call verified condition won that comparison. Run it only after confirming every task was measured, inspecting the generated files and verifying that the condition commit still matches `study.json`. [Official artifact rules](https://github.com/google-research/ple/blob/main/docs/artifacts.md)

```bash
CANDIDATE="$STUDY/a-verify32"
ENTRY="$CANDIDATE/entry"
cd "$KIT"
uv run python -m kit artifacts "$ENTRY" --from "$CANDIDATE/run"
uv run python -m kit artifacts "$ENTRY"
git -C "$ENTRY" status --short
```

For a local development model, import the original export first. In `submission.yaml`, switch only `model_api` to a sponsored model and remove the local `model_base_url`. Leave the exported manifest untouched. Expect a [harness change warning](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/kit/artifacts.py#L2909-L2926). Changes to code, environment settings or the call cap require fresh measurements for this comparison.

Review artifact warnings, missing tasks, secrets and file limits before staging. The sponsored smoke test uses `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` from the external settings file and may consume credits.

Plan the release note before measurement. Include a dated `DEVELOPMENT.md` entry describing the configuration and checks already performed in the source commit used by the study. For publication, use a separate fresh worktree on that source commit's parent, replay the source change with `git cherry-pick --no-commit`, then copy the selected condition's reviewed manifest and exported artifacts into it. Set `ENTRY` to this worktree. This keeps the measured source, including the guide, intact while staging the guide in the release commit. Preserve the original study clone. If the staged guide fails validation or the release differs outside the permitted files, stop and reconcile the candidate before release.

```bash
git -C "$ENTRY" add -- artifacts submission.yaml DEVELOPMENT.md
(cd "$ENTRY" && python scripts/check_kt.py --staged) || exit 1
git -C "$ENTRY" commit -m "Record measured PLE development artifacts"
uv run python -m kit artifacts "$ENTRY"
uv run python -m kit check "$ENTRY" --env-file "$LOCAL_ENV"
git -C "$ENTRY" rev-parse HEAD
```

The selected clone has a detached HEAD. Ensure the exact checked commit is published to the project repository before referencing its SHA. Include the repository link, judge disclosure, cover, architecture and two measured figures in the draft. [Competition requirements](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview)

## Check the draft offline

We keep the release SHA separate from the measured revision. From a clean Git checkout, run the export below with the [QA dependencies](../qa/README.md) installed. It expands the first-line `git rev-parse HEAD` marker, pins the four figure URLs and writes the review files under `local-runs/writeup-qa/`. The body keeps the measured revision `729e278`. Use the exported Markdown for Kaggle. The Project Links description is “Python harness, cooling pilot measurements, verification tests, and the 25-task paired two-model study.”

Run the evidence checker with PyYAML and Pillow. Omit `--study` to list missing evidence before a full report exists.

```bash
node qa/preview.mjs
python research/check_release.py --sha "$(git rev-parse HEAD)" \
  --study "$STUDY/report" --writeup local-runs/writeup-qa/writeup.md
```

The [checker](check_release.py) compares the first-line SHA, word count, model table and judge disclosure with the local report. It checks paired task coverage, scaling, failure annotations and four PNGs. Exit 1 lists gaps. Exit 0 covers local consistency only. Inspect the original traces, figure contents, published commit, official kit results and Kaggle gallery and Project Links separately. This command never submits a writeup.
