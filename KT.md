# Atlas Caliper knowledge transfer

Use this guide to run the first example, follow a task through the code and understand what the next operator can recover. Atlas is a Python project. It uses model inference, Python tools and file checks. There is no model training step for onboarding.

## First ten minutes

**Start the interactive sample** by running `python Atlas.py` in the repository root or the extracted interactive ZIP. The ZIP includes its dependencies and supports Python 3.11 and 3.12. In the repository, [Atlas.py](Atlas.py) uses the current interpreter and tries the project's `.venv` if Pint or openpyxl is missing. Add `--no-browser` to print the local address without opening a tab. Neither path requires API keys. For a fresh checkout without dependencies, use uv.

```sh
uv run --python 3.12 --with-requirements deploy/requirements.lock python Atlas.py
```

Click **Unit mismatch**, change the issued total from 10 to 1000 and click **Run check**. Open **Calculation evidence** to see the values, formula and file fingerprints. On the next try enter 3 m, two sections and 600 cm. Download the sample JSON to keep a copy. Stop the local server with Ctrl+C. The interactive sample has no customer file upload, model call or competition access.

### Static reports and project handoff

1. **Open the sample.** In the customer ZIP, extract everything and open `sample/index.html`. No software installation is needed to read these static examples. Four lengths of 2.5 m total 1,000 cm. Compare the passing report with the 10 cm report, where the difference is −990 cm.
2. **Reproduce the result.** With Python 3.10+ and a running local Docker engine supporting Linux amd64, run `python deploy/start.py` in the extracted folder. The launcher checks the image archive, uses local Docker and prints a new index path. It has no API key requirement. From a source checkout, use the command below. The first source run can require network access for dependencies.
3. **Trace one number.** Under the generated run, read `projects/good/survey.csv`, `policy/checks.json`, `projects/good/issued.csv` and `good/report.json`. Identify the length, count, destination unit, expected value, saved value, tolerance and verdict. Open the equivalent bad report and find the changed input digest.
4. **Practice the handoff.** Follow [customer onboarding](deploy/README.md) to stage a sample snapshot, choose an approved plan and run a second revision. The reviewer must be able to reproduce the decision from the protected snapshot and corresponding report.
5. **Choose a track.** The customer verifier works on declared checks and never starts the competition agent. Use [the PLE study guide](research/README.md) for benchmark development. Keep the competition shell, model credentials and app permissions out of customer jobs.

```sh
uv run --python 3.12 --with-requirements deploy/requirements.lock python -m deploy demo
```

## How many agents run

**One PLE harness uses one configured language model in six sequential roles.** Only the roles needed for a task run. A role is a prompt and a set of responsibilities. They share the same call allowance. The deterministic verifier uses Python. Temporary development assistants and the optional customer checklist assistant are separate from this runtime.

| Role | When it works | What it receives and passes on |
| --- | --- | --- |
| Intake | First worker turn | Reads the original instruction and task environment. Records deliverables, acceptance criteria, paths, initial evidence and the next area of work. |
| General | Mixed work or no specialist match | Reads the ledger and tool results. Performs calculations, coordinates files, requests checks, records a checkpoint and proposes completion. |
| Spreadsheet | Workbook, CSV or spreadsheet cue | Reads sheets, cells and units. Writes required tables, identifies target cells and maps independently sourced quantities to saved values. |
| Drawing | PDF, IFC, DXF or drawing cue | Inspects available drawing text, regions and geometry. Returns source locations, measurements and uncertainties. A bounding box alone cannot settle a clash decision. |
| App | A task app is available or explicitly selected | Discovers the app tools, retrieves records and carries out requested operations. Records replies and evidence. Confirm the resulting app state before reporting success. |
| Reviewer | Verified completion with enough budget, except simple cases | Starts a fresh conversation on the same model. Reads the brief, machine findings and author claims. Can inspect and check, then accept or return issues for repair. Correlated model errors are possible. |

[serve.py](serve.py) and [taskbridge.py](taskbridge.py) receive a PLE task over WebSocket. [harness.py](harness.py) creates a fresh `Project` for that session. A worker supplies actions and can specify `next_role`. The requesting role owns the actions already proposed. An explicit valid handoff selects the next worker. Automatic routing checks spreadsheet cues, then drawing cues, then app availability, with general as the fallback. It also considers requested outputs and the original instruction. This is a loop. A task can revisit a role.

### Example of a handoff

For a brief containing `Current permit: West volume <= 9,000 gal/year.` and `West power >= 20 kW.`, intake records the required workbook. The worker supplies candidate designs and cites each active clause with the exact source line and unit. The spreadsheet role maps the values to the issued workbook. A saved annual volume of 9,300 gallons exceeds the cap by 300. The verifier reopens the saved bytes, reports the margin and holds completion. The author must repair the design or explain an unresolved issue. A lower cost cannot offset the violated limit.

The optional `rank_options` field `"brief_limits":{"asset":"West"}` activates [original-brief verification](brief_limits.py) together with a `saved` mapping. The narrow reader checks complete standalone clauses for the named asset and records matching line numbers. It rejects inconsistent units, missing active clauses and stale citations. Failed tracked citations remain pending until resolved. Existing locked checks stay in force. See [test_feasibility_flow.py](tests/test_feasibility_flow.py) for exact payloads and repair paths. A skipped check supplies no evidence. Attachments, conditional terms, unsupported prose and transcribed values need independent review.

## How context moves within one task

| Context | Where it lives | What the next step sees |
| --- | --- | --- |
| Instruction and task identity | Session and `Project` in RAM | Original brief, working directory, available apps and target paths. Workers cannot replace the original brief used by the citation reader. |
| Working ledger | [harness.py](harness.py) | Requirements, deliverables, evidence, checkpoint, version records, prior findings, recent candidate rankings and pending or matched citations. Up to 80 evidence entries are retained. Recent complete entries fit a roughly 18,000-character evidence budget. Up to 12 file version records and six recent rankings are shown. |
| Actions and observations | [work_session.py](work_session.py) and `Project` | On verified tasks over 2,000 instruction characters or with ZIP outputs, keep at most 28 assistant and tool exchanges with bounded excerpts totaling 152,000 UTF-8 bytes. Older turns can drop under the worker's 244,000-byte text budget. Shorter histories use about 32,000 characters. Up to three images are queued for the next view. |
| Numerical and file checks | [task_tools.py](task_tools.py) and task files | Saved-file paths, archive members, source references, units, limits, check IDs, fingerprints and failures. A check reopens the artifact. Editing the author's narrative cannot repair the saved file. The check registry is bounded at 12 IDs. |
| Review | Fresh request in `Project.review` | Original instruction, machine reports, up to 12 recent observations, up to eight recent app replies and a separate statement of author claims. The reviewer may request up to three read-only actions per inspection turn. Issues return to the author for repair and another check when budget permits. |

**Memory boundary.** Each new task starts fresh. There is no shared chat database, automatic learning from other customers, background indexing or guaranteed resume after interruption. A summary in RAM can lose details. Preserve a critical fact in a source file, stable evidence reference or registered check. A fresh reviewer still shares the underlying model and task environment.

The verified path checks saved deliverables and may reserve calls for repair and review. A short, simple text task can skip model review. Baseline skips automatic completion checks and reviewer calls. The model and all worker roles share `PLE_MAX_CALLS` (default 64, range 1–256). `PLE_TOKEN_BUDGET` defaults to 1,500,000 reported tokens. Output and call limits are separate. A terminal provider rejection or exhausted budget can leave a partial result. Do not count a saved file as reviewer approval.

## What survives over time

| Data | Where to find it | Retention and recovery |
| --- | --- | --- |
| PLE ledger and author/reviewer turns | In the live Python process | Ends with the task. No Atlas restoration file. The evaluator, service logs and inference provider may have separate retention. |
| Browser sample | [Local Python server](deploy/demo_server.py), [browser page](deploy/ui/index.html) and OS temporary directory | The page submits three numbers to a loopback address with a fresh private URL. A temporary project, two CSVs and a report are cleaned up at the end of each normal request. The current result stays in the page until an edit, reload or close. Downloaded JSON and browser history remain under user control. A crash may leave temporary files. |
| PLE deliverables and app edits | Evaluator working directory and task app state | The evaluator controls capture and resets. Scratch under `/tmp` is temporary. Export required artifacts before cleanup. |
| PLE telemetry | `PLE_METRICS` JSON on stderr, typically `run/<trial>/agent/serve.log` in a study | Supervisor manages access and deletion. `role_calls` counts model attempts including retries. `role_path` records changes in role order. `role_actions` counts requested actions under their requesting role. It does not prove an action succeeded. `cited_checks` and `citation_holds` track registered and unresolved checks. Keep full logs private. |
| Public development inputs | On the evaluation machine under `~/.cache/plebench/tasks/<dataset-revision>/tasks` | Reused locally under dataset access terms. Keep out of Git, customer bundles, screenshots and public logs. |
| Study records | `<condition>/study.json`, `entry/`, then `run/results.json`, `run/export.json` and trial files after execution and export | Each experiment uses a fresh directory. Preserve source, dataset, model, judge, kit revision and task list together. Preparing a manifest creates no score. |
| Customer inputs and report | Operator's approved snapshot and policy plus a new output directory containing `report.html` and `report.json` | Files remain until the operator expires them. No automatic deletion or cloud sync. JSON includes source names, digests, UTC time, calculations and optional project label. Protect reports as project data. |
| Local QA and releases | Ignored `local-runs/` folders on the developer machine | Fixtures, synthetic previews, evaluation diagnostics and bundles are local. Browser QA may replace previews. Keep an immutable release copy separately. |
| Change history | This guide and Git | Code and the activity log remain as long as the repository history is retained. Keep client data, keys, raw prompts and task content out of Git. |

### Compare project revisions safely

Run a separate `review` for each immutable snapshot using the same approved plan and `--project-id site_42`. Store each output in a new authorized location. Use the command below in a source environment with customer dependencies. The two reports are the only history selected for comparison.

```sh
python -m deploy compare --before revision-01/report.json --after revision-02/report.json
```

The command checks the v1 report structure, project label, plan hash, filenames, counts and numerical consistency. It returns the number of changed file digests, changed check verdicts by position and the overall status of each report. A changed value can stay within tolerance. Inspect the JSON to compare values. The operator chooses the order. Exit 0 means the second report passed, 1 means it is on hold, and 2 means the comparison failed. A new plan or an older unlabelled report requires a fresh series. No previous report is loaded into a model automatically.

The interactive JSON is an example record. Only the CLI's full v1 reports can be compared. Before using real data, the customer must assign an owner for authentication, access isolation, immutable snapshots, retention periods, secure backups, deletion and audit evidence. Digests and labels alone cannot authenticate a report. Use [the deployment review](research/production.md) for the engineering, security and human acceptance gates. The current release supports a supervised synthetic trial. No unattended engineering approval, tenancy service or compliance certification is included.

## Configuration and safe operations

| Purpose | Minimum configuration |
| --- | --- |
| Static sample, offline Docker demo, local review and comparison | No credentials. For customer jobs use a read-only snapshot, separate approved policy, isolated process with quotas and a fresh output directory. The CLI has no listener. |
| Optional customer advisor | Administrator enables `ATLAS_ADVISOR_ENABLED=1` and sets `ATLAS_MODEL_BASE_URL`, `ATLAS_MODEL_NAME`, `ATLAS_MODEL_KEY` with approved egress, then requests `--advise`. The model sees structured counts and verdicts and chooses predefined checklist items. It cannot override the verdict. Requested advice that fails puts the review on hold. |
| PLE public development tasks | Accepted Hugging Face access and a read-only `HF_TOKEN` for gated downloads. The kit uses Linux or WSL, Docker and uv. |
| PLE model and grading | Use `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` for the configured sponsored model. A separate OpenAI experiment uses `OPENAI_API_KEY`. A compatible private endpoint uses its explicit base URL and `MODEL_API_KEY` as needed. Pin `JUDGE_BASE_URL`, `JUDGE_API_KEY` and `JUDGE_MODEL` for comparable judged runs. |

Use [atlas.env.example](atlas.env.example) as a template for an external private file such as `~/atlas.env` on Linux. Set its permissions to 600. Select it explicitly in the study runner. Avoid overwriting existing credentials. The customer package needs none of the competition keys. Never put tokens in the repository, reports or chat.

**Troubleshooting.** For a demo error, verify the ZIP digest, extract all files, check the local Docker context and use a writable output parent. For a check on hold, inspect the failed stage, unit and source location. Correct the snapshot or obtain a newly approved plan, then run in a fresh directory. Keep the old evidence. When a permit ID is already locked, use the reserved ID returned by the tool, such as `permit-cited`. Both checks remain active. A pending asset spelling may be corrected for case only. A full registry conflict requires human review. A missing model connection or provider limit must be resolved before interpreting any evaluation result.

## Evidence and next experiment

- The historical cooling pilot scored zero. A later single-task diagnostic at `cf45580` recorded 0.328571, failed the hard gate and ended before live review. Neither measures the current release. The earlier [draft](research/writeup.md) must be reconciled with eligible results before submission.
- A private synthetic replay used eight fictional cases in three orders. Original direct choices were correct on 9/24. Supplying the recorded bounds to the ranker gave 21 correct and three wrong. Checking those same bounds against standardized original lines left 21 correct and held the three errors. Coverage was 87.5%. The replay supplied the relevant lines. It measures consistency, with no evidence yet of live extraction accuracy or a competition gain.
- The next meaningful comparison is the same 29 public tasks, same model, same judge and 32 calls each for baseline and verified. Start with a small metered calibration to verify artifact export and grading. Count every zero, hold, timeout and ungradable result. Analyze paired per-task differences, hard passes, output completeness, reviewer repairs, cost and elapsed time. Keep the 16- and 64-call and second-model experiments separate. Six prepared conditions total 174 task attempts and up to 6,032 model requests before judging.
- Gate wider use on a reproducible improvement and independent review of false approvals, missed requirements and customer-specific risks. Treat benchmark performance and customer acceptance as distinct decisions. Winning chances remain unmeasured.

## Maintenance and verification

Keep [AGENTS.md](AGENTS.md) with the repository. For every change set, refresh the affected sections above and prepend one dated activity entry below. Preserve older entries. Document roles, actions, context passed, retention and validation, even when the answer is unchanged. Run the staged check before each commit. The pull request workflow also checks the committed diff once available on the remote. The check validates structure and retained history. A reviewer must verify accuracy.

```sh
uv run --offline python -m pytest -q tests research/test_study.py
npm --prefix qa test
python scripts/check_kt.py --staged
```

The offline test command assumes dependencies have been cached. For first-time setup see [the root instructions](README.md#run-tests) and [Playwright](qa/README.md). Check the exact committed revision in a clean Linux checkout with the official kit before running any paid evaluation.

## Activity log

### 2026-12-28 Repository launcher

- **Agents** The sample runs the existing Python verifier. The six competition roles and the model advisor stay inactive.
- **Activities** Added the missing repository entry point for `python Atlas.py` and routed the browser regression suite through it.
- **Shared context** The launcher forwards web options to the existing demo. It adds no task context or cross-session memory.
- **Storage and retention** The sample still uses temporary files, and user-requested downloads stay local. No credentials or dependencies are installed by the launcher.
- **Checks** Startup passed with the project environment and a base Python missing both review dependencies. The default launch returned hold and checked over local HTTP with the browser opener intercepted. All 24 focused Python tests and 10 interactive Playwright checks passed across Chromium, Firefox and WebKit.

### 2026-12-28 Interactive onboarding

- **Agents** The browser invokes the Python verifier. The six PLE roles and optional customer advisor remain inactive.
- **Activities** Added a pipe assembly schematic, editable measurements, passing and failing examples, evidence view, JSON download, loopback server and [offline ZIP builder](scripts/pack_web.py).
- **Shared context** The browser sends only length, count and issued total to the local verifier. The response contains the result, values, tolerance and fingerprints. Editing an input invalidates the previous result.
- **Storage and retention** Requests use temporary synthetic files. The web server keeps no project history. Downloaded records, browser history and the local archive are controlled by the user. The review container stays separate.
- **Checks** 917 Python tests plus 63 subtests. All 34 Playwright checks passed. They exercised Chromium, Firefox and WebKit at two sizes, including input rejection, correction, evidence and JSON export. The synthetic demo measures one calculation and supplies no PLE score.

### 2026-12-28 Onboarding, role tracing and permit evidence

- **Agents** Intake and the four author roles share the existing ledger. The reviewer receives a fresh packet. The customer demo and comparison use Python only.
- **Activities** Added a reproducible two-outcome demo, offline launcher, explicit report comparison and role telemetry. Fixed same-cell evidence checks and packaged the present-worth calculation. Bound optional permit checks to original source lines and retained stricter checks during repair.
- **Shared context** The next worker sees pending citation IDs and matched line evidence. Action counters attribute work to the requesting role. Two explicitly selected customer reports can be compared without sharing chats or reading other projects.
- **Storage and retention** PLE role state expires with the job. The evaluator controls exported logs. The customer controls each report folder and its expiry. The offline image stays local and outside Git. This log preserves future handoffs.
- **Checks** 900 Python tests plus 63 subtests, 24 Playwright checks including demo and report navigation, local Docker archive load and network-disabled launch, report comparison, correct and incorrect present-worth fixtures, and synthetic permit replays. No new paid evaluation or Kaggle submission.

### 2026-12-27 Historical work through f770f70

- **Agents** Intake, author roles and the reviewer used the same underlying model. Python readers supplied file and numerical evidence.
- **Activities** Added explicit archive target validation, saved workbook constraints, deferred cost calculations, earlier checks under budget pressure and terminal provider error handling.
- **Shared context** Required files, check IDs, ranking results and budget information stayed in the active task. Inspection reopened the saved output.
- **Storage and retention** Trial files, diagnostic reports and the cached development set remained private to the evaluation environment. Experimental results belong to the measured revision.
- **Checks** Offline source and image checks passed on that revision. The six comparison configurations were prepared without scored runs.
