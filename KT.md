# Atlas Caliper knowledge transfer

Use this guide to run the first example, follow a task through the code and understand what the next operator can recover. Atlas is a Python project. It uses model inference, Python tools and file checks. There is no model training step for onboarding.

## First ten minutes

**Testing on another laptop** — Share the complete source ZIP and the [short setup guide](START-HERE.md). Install uv once, then use **Start Atlas.cmd** on Windows. Option 1 runs a Python-only sample. Option 2 opens the assisted workspace. Option 3 runs a three-case consistency check with local Gemma. Options 2 and 3 require the local model and LM Studio. The guide includes equivalent terminal commands. The original laptop's GPU, model weights, credentials and saved history are outside the ZIP. A standalone HTML agent map shows a fixed synthetic example without running inference.

**Open the engineering workspace** by running `python Atlas.py` in the repository root or extracted source archive. [Atlas.py](Atlas.py) tries the current interpreter and falls back to the project's `.venv` when core imports are missing. Add `--no-browser` to print the private loopback URL. The first example needs no keys. For a fresh checkout without dependencies, use uv.

```sh
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py
```

Start on **Findings**. The synthetic pipe schedule has 54 cm in P-02, although 1.8 m × 3 = 540 cm. The recomputed 23 m satisfies the 25 m limit. Expand the row, inspect **Activity** and **Evidence**, then download the ZIP. **Recheck copy** starts a separate unsaved local job. It verifies the proposed bytes and unchanged brief against the original review before linking both records. All five checks should pass. Inspect the parent link and changed digest. Use **New project** for your own trusted files or **Examples** for two more schedules. Stop the server with Ctrl+C. See the [workspace guide](deploy/workspace/README.md) for limits and model settings.

The previous interactive ZIP still opens the three-number calculator. In source, open it via **Workspace help** or `python -m deploy web`. Select **Unit mismatch**, change 10 to 1000 and click **Run check**. The standalone calculator accepts synthetic numbers only.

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

**Atlas Caliper is one agent with six roles.** The competition harness uses one model. The local workspace runs six Python steps and can request help from one model. The batch verifier only runs Python checks.

**Open Roles 6** in the top navigation. In the [interactive view](deploy/workspace/README.md#see-how-the-six-roles-connect), select each role to see its input, actual review evidence, output and code location. The **Workspace** view reads the selected report and shows the recorded number of model calls. The **PLE competition** view explains the routing logic. It does not invoke a model or benchmark. Opening the map from History uses the displayed historical record. Returning to Review and opening the map there uses the current job.

![Six workspace roles connected through a shared review record](qa/agent-map.png)

For example, select **General engineering** to see 54 cm versus 540 cm, then **App & corrections** to see the proposed copy. **Reviewer** still holds the original. The separately rechecked copy has its own ID. All six roles can complete while a discrepancy remains open. The controller passes data through a shared record. The roles do not need separate accounts, API keys or messaging services.

### Engineering workspace

For actual local inference, run `python Atlas.py --lm-studio` in the project Python environment with LM Studio, its CLI and `google/gemma-3-4b` installed. Select **Gemma 3 4B · Local AI** and consent before each run. A fresh session loads the model locally. The startup example and **Recheck copy** always use the deterministic path. See [setup and cleanup](deploy/workspace/README.md#local-gemma) and [local evidence](qa/local-gemma.md).

The [workspace controller](deploy/workspace_jobs.py) executes six roles sequentially on one job. In local mode each role is deterministic Python. In assisted mode one selected model can supply one note and flag per role, at most six calls per review. These roles run in a restricted workflow separate from the competition harness. Neither an agent shell nor an external app writer is available.

| Role | Activities | Context passed forward |
| --- | --- | --- |
| Intake | Validate files, register the original brief, hash each upload and check the parent when rechecking | Job ID, input names, sizes, fingerprints, brief and parent reference |
| Drawing | Read selected PDF text or DXF and IFC inventories in a separate parser process | Summaries, excerpts, manual review warnings |
| Spreadsheet | Read CSV and XLSX with bounded sizes and shapes | Headings, rows, origin and warnings for the verifier, limited samples for display |
| General engineering | Match issued rows, convert quantities and test explicit overall limits | Applied requirements, expected and issued values, tolerances, differences and proposed changes |
| App and corrections | Record proposed changes, write eligible copies to the job folder and reread their contents | Verified change register and downloadable CSV names. The originals remain untouched |
| Reviewer | Check the calculated outcomes, outstanding warnings and model status | Final checked, hold or error state and a requirement for human sign-off |

The browser polls the job record during work. Each event records a role, state, time and activity. The private worker holds the full input tables only while checking. The model adapter passes the original brief and bounded role evidence with earlier model observations. When an evidence list exceeds 2,800 characters, Atlas preserves whole entries and marks omissions. The reviewer receives a fresh view without prior model observations or flags. All flags still apply to the final decision. Each run starts without cross-project memory.

In the local Gemma profile, Intake, Drawing and Spreadsheet return structured notes and flags. General engineering, App and Reviewer instead select an evidence ID, a summary or a request for human review. IDs such as `check_1` refer to the zero-based position in the audit record's `checks` array, and `repair_0` refers to its first repair. Atlas displays the recorded values. It offers up to eight checks or repairs and prioritizes mismatches. Other configured gateways use the original note-and-flag format. A model cannot overwrite a calculation or clear a hold. The audit JSON distinguishes accepted, stopped and skipped observations and tracks available token counts by role. Stopped or skipped model requests can coexist with completed Python checks.

### PLE competition harness

The [verified workflow](research/figures/architecture.png) groups four possible specialisms between Intake and Reviewer. The role numbers identify responsibilities. The controller can repeat or skip roles. Python file checks consume no model calls. With a four-call cap the controller initially reserves two calls, and with eight it reserves three. The [memo diagnostic](research/figures/memo-diagnostic.png) shows how failed checks can leave the Reviewer with no turn. The evaluator's separate rubric judge operates outside the agent budget.

**One agent uses the same language model for all six roles.** Only the roles needed for a task run. A role is a prompt and a set of responsibilities. They share the same call allowance. The deterministic verifier uses Python. Temporary development assistants and the optional customer checklist assistant are separate from this runtime.

| Role | When it works | What it receives and passes on |
| --- | --- | --- |
| Intake | First worker turn | Reads the original instruction and task environment. Records deliverables, acceptance criteria, paths, initial evidence and the next area of work. |
| General | Mixed work or no specialist match | Reads the ledger and tool results. Performs calculations, coordinates files, requests checks, records a checkpoint and proposes completion. |
| Spreadsheet | Workbook, CSV or spreadsheet cue | Reads sheets, cells and units. Writes required tables, identifies target cells and maps independently sourced quantities to saved values. |
| Drawing | PDF, IFC, DXF or drawing cue | Inspects available drawing text, regions and geometry. Returns source locations, measurements and uncertainties. A bounding box alone cannot settle a clash decision. |
| App | A task app is available or explicitly selected | Discovers the app tools, retrieves records and carries out requested operations. Records replies and evidence. Confirm the resulting app state before reporting success. |
| Reviewer | Verified completion with enough budget, except simple cases | Starts a fresh conversation on the same model. Reads the brief, machine findings and author claims. Can inspect and check, then accept or return issues for repair. Correlated model errors are possible. |

[serve.py](serve.py) and [taskbridge.py](taskbridge.py) receive a PLE task over WebSocket. [harness.py](harness.py) creates a fresh `Project` for that session. A worker supplies actions and can specify `next_role`. The requesting role owns the actions already proposed. An explicit valid handoff selects the next worker. Automatic routing checks spreadsheet cues, then drawing cues, then app availability, with general as the fallback. It also considers requested outputs and the original instruction. This is a loop. A task can revisit a role.

For a new Word file, a verified worker can request `write` with plain text at an absolute output path named exactly in the brief and declared in the task ledger. The controller packages simple paragraphs as OOXML and creates the file only if absent inside the task workspace. It reads the saved bytes back. The Python preflight checks saved DOCX packages up to 64 MB for required parts, XML roots and links before Reviewer receives the file record; larger packages are held for separate review. Existing Word files, paths outside the task workspace, symlinked parents and app-only outputs are excluded from this writer; use task-side document tools for those cases. Package validity does not prove layout or engineering correctness. The frozen local evaluation predates this change.

### Example of a handoff

For a brief containing `Current permit: West volume <= 9,000 gal/year.` and `West power >= 20 kW.`, intake records the required workbook. The worker supplies candidate designs and cites each active clause with the exact source line and unit. The spreadsheet role maps the values to the issued workbook. A saved annual volume of 9,300 gallons exceeds the cap by 300. The verifier reopens the saved bytes, reports the margin and holds completion. The author must repair the design or explain an unresolved issue. A lower cost cannot offset the violated limit.

The optional `rank_options` field `"brief_limits":{"asset":"West"}` activates [original-brief verification](brief_limits.py) together with a `saved` mapping. The narrow reader checks complete standalone clauses for the named asset and records matching line numbers. It rejects inconsistent units, missing active clauses and stale citations. Failed tracked citations remain pending until resolved. Existing locked checks stay in force. See [test_feasibility_flow.py](tests/test_feasibility_flow.py) for exact payloads and repair paths. A skipped check supplies no evidence. Attachments, conditional terms, unsupported prose and transcribed values need independent review.

## How context moves within one PLE task

For a local OpenAI-compatible model with JSON Schema, `research/study.py run --structured-turns` requests one read-only intake action. In verified mode, when Python has identified a ZIP destination directly from the brief and no app is connected, each subsequent worker turn supplies one Python module of up to 24 lines, the next role and an optional completion summary. The controller writes the module under a unique name in the task container. It requires a complete write before execution. A nonzero exit or timeout prevents the requested completion. The reserved checkpoint still inspects saved work. Other tasks use the ordinary worker protocol with a compact retry after a format error. Every reply is capped at 1,200 tokens and uses text only. The three-error stop, budget and fresh reviewer still apply. The sponsored configuration leaves this local diagnostic off.

For an App-role format retry after the current task has loaded an MCP catalog, the one-action recovery contract can select `app_call` for a server and tool name from that catalog. It sends the app arguments as a bounded JSON string and decodes an object locally before the usual task-app call. An unknown server or tool, malformed arguments and a call without a loaded catalog remain blocked. The compact retry uses the same task call budget and does not change the intake contract, file verifier or independent review. This source change has only offline fixture evidence; the frozen local study predates it.

In the run metrics, `repairs` counts requests for corrections. `script_turns`, `script_exec_requests` and `script_exit_zero` distinguish proposed modules, execution requests and successful process exits. `truncated_replies` counts explicit length stops. `changed_file_rechecks` counts consecutive preflight comparisons where the digest of at least one previously observed output changed. A first observation is excluded. Only the saved-file checks and grader can establish whether the change helped.

The local structured worker now sees a short Python syntax example. On an unsuccessful process exit with a syntax error attributed to that module, the controller remembers its source digest for the current task. Repeating the same source consumes a model call and counts as a format error before any new write. A different module can still run. Runtime errors alone allow the same program to be retried after an input changes. See `script_syntax_errors` and `repeated_invalid_scripts`.

When the PLE bridge explicitly reports the registered ZIP path missing, the next structured package turn replaces the listing example with the exact destination and instructions to save and reopen the archive. Two consecutive missing checks prompt a different approach. A successful read, a permissions error or an invalid archive clears the missing count. File checks and independent review still decide whether a result is ready.

The local worker may group multiple Python lines in one JSON string. Validation applies to the reconstructed source with a maximum of 24 physical lines and 500 characters per line. Literal backslash escapes and indentation are preserved. Only the isolated task container can run this source.

After the grouped-line pilot, local structured workers gained two recovery instructions. An unsuccessful script reporting a missing import increments `script_import_errors` and prompts a standard library alternative. An incomplete response temporarily reduces the limit to eight physical lines. A valid response restores the 24-line limit. Neither change installs packages, increases the call budget or overrides a hold. The [local measurements](research/evaluation-41836f9.md#did-the-agent-turn-a-request-into-a-file) predate these two changes.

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
| Engineering workspace uploads and session | [Web application](deploy/workspace/index.html), [loopback server](deploy/workspace_server.py) and OS temporary directories | Files in the page remain selected until removed, replaced or closed. The worker normally cleans temporary files on completion. A crash may leave files. Reports including limited previews and proposed CSVs stay in RAM for the last 12 jobs until shutdown or eviction. A recheck stores its parent ID, original fingerprint and proposal name. |
| Saved workspace history | `local-runs/workspace/history.sqlite3` or a private `ATLAS_WORKSPACE_DIR` | Explicit opt-in stores up to 100 reports. Archive reads and writes purge reports aged seven days or more. No background deletion timer. The disk copy omits raw uploads, samples, excerpts and proposal files. It retains the brief, filenames, headings, findings, fingerprints, changes, activity, costs and notes. These can contain project data. Local SQLite has no built-in access control or encryption here. |
| Workspace exports, models and benchmarks | Browser downloads, approved gateway, public pilot notes and optional study folder | Downloaded evidence may contain previews. The user manages copies. The provider has its own retention policy. The dashboard reads existing evidence, never starts a benchmark job or merges pilots into a dev-set estimate. |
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

For an approved batch job, an independent operator runs [fingerprint](deploy/README.md#bind-a-batch-job-to-an-approved-snapshot) on the frozen project, project ID and plan. The supervisor supplies that protected digest to `review --project-id ... --approved-digest ...`. The CLI rejects a missing approval before reading project files or creating a report directory. A mismatch stops the job before document parsing and model use. For trusted synthetic exercises, explicitly pass `review --local-demo`; it disables model advice and labels the JSON and HTML as unapproved. The project copy lives in a temporary directory during an approved command, and the plan stays in memory. The supervisor must secure temporary storage and clean up after interrupted jobs. Atlas publishes the HTML report first and `report.json` last. Require a valid exit status, `approval_mode: approved_batch`, and matching evidence before accepting a batch report. The operator sets retention for approvals, reports and source snapshots. A digest still needs an independently authenticated approval record.

Run a separate `review` for each immutable snapshot using the same approved plan and `--project-id site_42`. Store each output in a new authorized location. Use the command below in a source environment with customer dependencies. The two reports are the only history selected for comparison.

```sh
python -m deploy compare --before revision-01/report.json --after revision-02/report.json
```

The command checks the v1 report structure, project label, plan hash, filenames, counts and numerical consistency. It returns the number of changed file digests, changed check verdicts by position and the overall status of each report. A changed value can stay within tolerance. Inspect the JSON to compare values. The operator chooses the order. Exit 0 means the second report passed, 1 means it is on hold, and 2 means the comparison failed. A new plan or an older unlabelled report requires a fresh series. No previous report is loaded into a model automatically.

The interactive JSON is an example record. Only the CLI's full v1 reports can be compared. Before using real data, the customer must assign an owner for authentication, access isolation, immutable snapshots, retention periods, secure backups, deletion and audit evidence. Digests and labels alone cannot authenticate a report. Use [the deployment review](research/production.md) for the engineering, security and human acceptance gates. The current release supports a supervised synthetic trial. No unattended engineering approval, tenancy service or compliance certification is included.

## Configuration and safe operations

| Purpose | Minimum configuration |
| --- | --- |
| Engineering workspace | No keys for default local checks. Use trusted inputs on a private workstation. For assisted mode set `ATLAS_WORKSPACE_AI=1`, `ATLAS_MODEL_BASE_URL`, `ATLAS_WORKSPACE_MODELS`, `ATLAS_RUN_LIMIT_USD` and a private `ATLAS_MODEL_KEY` for remote use. Consent is required for every run. Use provider-side limits as well. See [configuration and evidence limits](deploy/workspace/README.md). |
| Static sample, offline Docker demo, local review and comparison | No credentials. For customer jobs use a read-only snapshot, separate approved policy, isolated process with quotas and a fresh output directory. The CLI has no listener. |
| Optional customer advisor | Administrator enables `ATLAS_ADVISOR_ENABLED=1` and sets `ATLAS_MODEL_BASE_URL`, `ATLAS_MODEL_NAME`, `ATLAS_MODEL_KEY` with approved egress, then requests `--advise`. The model sees structured counts and verdicts and chooses predefined checklist items. It cannot override the verdict. Requested advice that fails puts the review on hold. |
| PLE public development tasks | Accepted Hugging Face access and a read-only `HF_TOKEN` for gated downloads. The kit uses Linux or WSL, Docker and uv. |
| PLE model and grading | Use `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` for the configured sponsored model. A separate OpenAI experiment uses `OPENAI_API_KEY`. A compatible private endpoint uses its explicit base URL and `MODEL_API_KEY` as needed. Pin `JUDGE_BASE_URL`, `JUDGE_API_KEY` and `JUDGE_MODEL` for comparable judged runs. |

Use [atlas.env.example](atlas.env.example) as a template for an external private file such as `~/atlas.env` on Linux. Set its permissions to 600. Select it explicitly in the study runner. Avoid overwriting existing credentials. The customer package needs none of the competition keys. Never put tokens in the repository, reports or chat.

**Troubleshooting.** For a demo error, verify the ZIP digest, extract all files, check the local Docker context and use a writable output parent. For a check on hold, inspect the failed stage, unit and source location. Correct the snapshot or obtain a newly approved plan, then run in a fresh directory. Keep the old evidence. When a permit ID is already locked, use the reserved ID returned by the tool, such as `permit-cited`. Both checks remain active. A pending asset spelling may be corrected for case only. A full registry conflict requires human review. A missing model connection or provider limit must be resolved before interpreting any evaluation result.

## Evidence and next experiment

For an interrupted local comparison, wait until the original evaluator and any grader replays have stopped. Preserve the original results and export before regrading. Compare every previously measured trial, grade and export row with its saved copy, including measured zeros. A failed judge must grade the original output again. Only unmeasured infrastructure failures can receive a new worker trial. The [study guide](research/README.md#local-study-at-729e278) explains how to combine the separate records. Keep the local worker and judge available through all retries and stop on conflicting evidence.

- The [local study guide](research/README.md#local-study-at-729e278) records the four prepared conditions, model aliases, 29-task controls and recovery rules. For the deadline, the private local queue prioritizes two complete verified eight-call conditions: Gemma first, then Qwen. The four-call and baseline Gemma conditions remain prepared but deferred. The [separate fire memo diagnostic](research/evidence/729e278-memo.json) demonstrates why a local rubric score cannot confirm file integrity. Check the original export, the verifier copies and the final error before classifying a loss. Use a clean analysis checkout for reporting so the measured entry stays unchanged.
- If an ordinary local judge replay fails on criterion IDs, follow [the judge-format guide](research/serving.md#missing-local-rubric-grades). The private fifth-attempt guard requires four byte-identical interruption snapshots, no completed replay marker and the exact saved fourth verifier error. Only the judge endpoint receives a schema that fixes criterion count and IDs; the worker files and already valid grades are retained. The local adapter accepts the pinned grader instructions, forwards the model's reply unchanged and has a bounded eight-hour lifetime with a three-hour idle limit. Disclose any constrained grades separately from ordinary local grades.
- The private Windows disk guard reads C: free space each poll and checks the exact Linux queue PID, process group, session and command before signaling. A transient WSL probe failure now causes a bounded probe timeout and retry with a disk-space warning. If Linux cannot be reached, the guard does not signal an unverified process; an operator must stop the Docker work from Windows before disk is exhausted.

- The [structured recovery test](research/evaluation-41836f9.md#follow-up-on-structured-recovery) used eight calls from one local model on the cooling task. It reached two preflight checks, passed neither and scored zero. Use the [offline draft checker](research/README.md#check-the-draft-offline) to list outstanding evidence. The [draft](research/writeup.md) describes one agent with six roles and identifies the public development commit separately from local measurements.

- In **Benchmarks**, read the single-task local Gemma diagnostic separately from historical cooling runs, the offline checks and the six planned study conditions. The [evaluation record](research/evaluation-41836f9.md) pins the tested source, kit and cache. The offline audit registered 12 of 16 listed ZIP paths on 12 tasks. Four tasks had partial coverage. The [expanded audit](research/evidence/747b74d-audit.json) held 48 invalid fixtures and accepted 12 structurally valid ZIPs. One remained on hold for another check. Neither the other 17 briefs nor the missing four ZIP paths contributed any file probes. All six study entries passed validation. The planned 174 attempts still require model access, judge configuration and a budget.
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

**Local grading recovery** — See [missing local rubric grades](research/serving.md#missing-local-rubric-grades) for handling malformed judge replies and tracking the effect of constrained decoding. The evaluation judge runs outside the six Atlas roles. This development helper is separate from the submitted harness.

**Local disk-bound grading** — The [private prebuilt image workflow](research/serving.md#disk-bound-local-image-reuse) prepares a separate copied task directory and manifest for a local-only evaluation condition. It binds each eligible task to the pinned image digest, checks all copied files against the cached dataset and leaves the official kit, original run and competition agent unchanged. The Docker-only image control passed without model scoring. The private `local-runs/study-729e278/prebuilt_regrade.py` checks the original result and export hashes, copies the completed run, and can replay its four judge failures through the kit's `--regrade` and `--tasks-dir`. The private `prebuilt_followup.py` prepares all twenty-nine copied task definitions and, after the first replay, can launch only missing Gemma tasks and a separate Qwen condition. Its Windows bridge routes Qwen worker requests and Gemma rubric requests on distinct loopback ports. Run `prebuilt_followup.py status` to update the separate `prebuilt-index.html` view and a local script containing only validated aggregate counts. The retry-aware original dashboard shows those separate counts above its frozen original results, including when opened from `file://`; `refresh_original.py` regenerates that page without starting evaluation. Do not treat this modified staging as an unmodified competition measurement or a customer onboarding step.

For the separate local comparison, a validated completed Gemma attempt can hand off to Qwen even if infrastructure failures leave grades missing. The bridge checks for another evaluator, proves actual local Qwen and Gemma completions, and waits for the separate judge adapter. After Qwen finishes, `prebuilt_followup.py partial-report` can publish fifty-eight task rows with explicit measured flags and source hashes. It leaves full twenty-nine-task means empty until both models have all twenty-nine grades; a paired descriptive mean states its measured denominator.

## Activity log

### 2026-12-29 Require approval for customer batch review

- **Agents** The customer batch verifier is deterministic Python. An independent human approver authorizes the project ID, plan and snapshot digest; the verifier then checks the captured bytes. The optional checklist advisor runs only after approval and verification. The PLE agent's Intake, General, Spreadsheet, Drawing, App and Reviewer roles are unchanged.
- **Activities** The `review` CLI now refuses an absent project ID or approved digest before reading inputs or creating output. `--local-demo` is an explicit offline sample route, cannot request advice or carry an approved digest, and marks its report as unapproved. The separate `demo` command keeps its synthetic two-case exercise. The Docker acceptance helper checks that an unapproved invocation is rejected.
- **Shared context** The supervisor passes the non-secret project ID and approved SHA-256 digest from an independent approval record. Approved review captures the plan and full project inventory, compares their digest, then passes a temporary project copy and parsed plan to the verifier; the advisor receives only bounded verdict counts when enabled. Local demo passes the supplied plan and files directly to the verifier and no data to a model. PLE task ledgers, role handoffs and fresh Reviewer context are unchanged.
- **Storage and retention** Approved input copies live in an OS temporary directory during the command; plan bytes live in RAM. New `report.json` and `report.html` files persist in the operator's private output directory until the operator removes them. They record `approval_mode` and, for a matching approved batch, the digest and file count. The external approval record remains under the customer's own access and retention policy. Workspace history and PLE per-task context storage are unchanged.
- **Checks** Focused offline approval, history and demo tests passed (100 tests). The new tests check refusal before file reads or output creation, explicit demo marking and rejection of demo mixed with approval or model advice. The exact-image Docker acceptance helper now includes the same refusal case; a rebuilt Docker image has not yet been tested. These are local synthetic checks, not PLE competition scores.

### 2026-12-29 Prepare reproducible development figures

- **Agents** Atlas remains one worker with Intake, General, Spreadsheet, Drawing, App and Reviewer roles; Gemma is the separate local rubric judge and Qwen is the second worker condition. The plotting script is an offline analysis helper, not another runtime agent.
- **Activities** Built a private extractor and plotting workflow for score versus worker calls, score versus worker tokens, and a 29-task Gemma outcome breakdown. The current preview uses validated Gemma 27/29 evidence and marks Qwen pending. It keeps the two solar startup failures unmeasured and separates positive rubric grades with invalid Word structure from unassessed formats. Existing architecture art already shows one agent with six roles and remains the architecture figure.
- **Shared context** The extractor reads saved result and export rows, pinned study metadata, task telemetry and the offline artifact audit. It does not read live Qwen rows before its completed-run marker or feed plot data into either worker. Task ledgers, fresh Reviewer context and model handoffs are unchanged.
- **Storage and retention** The generator, data JSON, PNG/SVG previews, tests and rerun instructions remain in the ignored private local-runs research directory until final review. The data file contains task IDs, validated scores, compute counts and hashes, with no raw model replies or keys. Frozen results, customer storage and per-task context lifetime are unchanged.
- **Checks** Three focused figure tests passed. The preview visibly labels modified local task staging, Gemma as local judge, 27/29 measured Gemma, Qwen pending, and the absence of a 29-task mean. The outcome chart counts each of the twenty-nine tasks once and draws the two missing solar grades separately from zeros. Final Qwen data, public provenance and Kaggle gallery updates remain pending; no paid call or Kaggle submission occurred.

### 2026-12-29 Prepare a candid Kaggle working writeup

- **Agents** Atlas remains one runtime agent with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. The local Gemma rubric judge is separate from those roles, and Qwen is a second worker condition. This documentation step adds no runtime agent.
- **Activities** Prepared a private 1,450-word working Kaggle writeup from validated Gemma 27/29 evidence, the two unmeasured solar startup failures, the earlier cooling pilot, and the saved document-format audit. It marks Qwen results and final cohort figures as pending, keeps the old first-fifteen plots labeled as checkpoints, and makes no full-cohort or winning claim. The Kaggle draft has not yet been changed.
- **Shared context** The writer used pinned study summaries, source revisions, local score state and existing cited evidence. It did not pass raw worker conversations between tasks or feed the writeup back into the running evaluator. The six-role task ledger and fresh Reviewer context are unchanged.
- **Storage and retention** The working Markdown remains in the ignored local-runs directory until final figures and Qwen results are available. It contains aggregate findings and source links, not keys or customer files. Existing task evidence and customer context retention are unchanged.
- **Checks** The working draft is under the 2,000-word writeup limit at approximately 1,450 whitespace words. Gemma's twenty-seven saved grades are stated as twenty zeros and seven positive local rubric scores, with two missing solar grades kept distinct. The artifact audit is explicitly a structural check, and Qwen is not assigned a score. The top commit SHA, two-model table and final plots still require an update before saving the Kaggle draft. No paid call or Kaggle submission occurred.

### 2026-12-29 Complete the Gemma attempt and start the local Qwen comparison

- **Agents** The pinned evaluator runs one Atlas worker with Intake, General, Spreadsheet, Drawing, App and Reviewer roles per task. Intake records the brief; General and the specialist roles produce saved evidence; Reviewer checks that evidence in a fresh view. Gemma has finished its worker attempt and remains the separate local rubric judge. Qwen is now the second worker in a separate twenty-nine-task condition; the judge is outside the six Atlas roles.
- **Activities** The audited Gemma copy and retry now validate twenty-seven measured tasks out of twenty-nine. Wind saved a measured zero; both solar tasks remain unmeasured after app `HealthcheckError`. Cached solar image history includes the pinned Dockerfile's attempted PostgreSQL 13 install, but the resulting image has only PostgreSQL 17; the install shell chain can mask its package failure. No unchanged solar retry was launched. A completed-attempt handoff flag now lets Qwen run despite those missing grades. The Windows loopback bridge passed a real synthetic Qwen completion, switched back to Gemma, passed another synthetic completion and started a separate judge adapter before the isolated Qwen evaluator launched. A private partial report command now preserves all fifty-eight measured or missing states and withholds full-cohort means until valid.
- **Shared context** Each model starts each task from its own brief and six-role task ledger. Within a task, role outputs and file evidence pass to General and a fresh Reviewer view through the existing handoff; raw model conversations do not transfer between tasks or between Gemma and Qwen. Only pinned cohort IDs, validated score state and provenance guide the comparison and retry selection. Six-role handoff behavior is unchanged.
- **Storage and retention** Task files, results, exports, bridge tickets and source hashes stay in private local study storage until operator cleanup. The bridge uses loopback ports and transient LM Studio model loading; its synthetic responses are checked and not stored in the guide. The dashboard stores validated aggregate counts, while an eventual partial report stores per-task score state and evidence hashes. Frozen original results, customer storage and per-task context lifetime are unchanged.
- **Checks** The original fifteen-grade result and export hashes stayed fixed. All twenty-nine copied task definitions passed manifest verification; the completed Gemma retry validated twenty-seven of twenty-nine with two missing solar rows and no mean. Fifteen offline handoff and partial-report tests passed, including missing-score blanks and explicit paired denominator. Windows bridge eligibility and free ports passed; real Qwen and Gemma local completions returned HTTP 200 with the expected loaded model, and the judge adapter bound before the Qwen evaluator started. C: remained above the 45 GiB guard. These are local modified-staging measurements, not unmodified competition scores; no paid call or Kaggle submission occurred.

### 2026-12-29 Record solar startup as unmeasured

- **Agents** The frozen Gemma run still uses one Atlas worker with Intake, General, Spreadsheet, Drawing, App and Reviewer roles, plus a separate local rubric judge. Intake and the specialists would process the solar brief after environment readiness; the worker never started for this trial. Qwen has not started.
- **Activities** The solar supplemental app did not reach its startup healthcheck within the pinned grace period and retries. Harbor ended the trial with `HealthcheckError` and advanced to solar witness. The saved solar row is unmeasured; the validated Gemma count remains twenty-six of twenty-nine.
- **Shared context** No solar worker ledger or Reviewer handoff was produced because environment setup failed. Solar witness starts a separate task; no raw model conversation transfers between tasks. Earlier measurements only determine pending IDs. Existing six-role handoff behavior is unchanged.
- **Storage and retention** The healthcheck log and unmeasured result remain private in the WSL retry directory until operator cleanup. The local dashboard retains only aggregate counts and pinned provenance. Frozen original outputs, customer storage and per-task context lifetime are unchanged.
- **Checks** The pinned task gives a 600-second start period, five-second polling and 24 consecutive post-grace retries. The Harbor log recorded failed checks, no readiness sentinel and `HealthcheckError`; saved `results.json` has `measured=false`, `kind=evaluator` for solar. C: stayed near 72 GiB. No zero was substituted, no paid call and no Kaggle submission occurred.

### 2026-12-29 Let App recovery continue after task-tool discovery

- **Agents** Atlas remains one worker with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records requirements; App discovers and calls task MCP tools; General coordinates deliverables; Reviewer checks saved work in a fresh context. Spreadsheet and Drawing keep their prior file work. The separate local rubric judge is unchanged.
- **Activities** A local structured App turn that fails JSON formatting can now recover with one `app_call` after the current task has loaded its MCP tool catalog. The compact contract pins the server and tool name to that catalog, requires bounded JSON object arguments and then uses the existing MCP client path. Intake remains read-only; the three-error stop and shared model-call budget remain in force. The frozen evaluation still uses the earlier revision.
- **Shared context** The recovery turn receives the current task brief, role ledger, bounded correction and recent app discovery observation. The controller reads only tool names already discovered in this task; it does not import another task's catalog or raw conversation. A successful app response enters the usual observation ledger and later Reviewer view. Other role handoffs are unchanged.
- **Storage and retention** The discovered MCP catalog, correction and app response stay in the current task's in-memory `Project` and task evidence until normal task teardown. This recovery path creates no extra persistent cache or model transcript. A recovered `app_call` can change the task app through its existing MCP operation; that app's storage and retention rules are unchanged. Existing context lifetime and customer storage are unchanged.
- **Checks** Three focused offline tests passed: discovered App recovery calls an in-memory task tool after one invalid reply, unknown servers and tool names remain blocked, and duplicate-key, non-object or oversized encoded arguments are rejected. The existing nine structured-turn tests passed. These tests measure protocol behavior only; no new PLE score gain, paid call or Kaggle submission is claimed.

### 2026-12-29 Validate roof, seismic and shoring checkpoints

- **Agents** The frozen local run still uses one Atlas worker with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records requirements, specialists and General prepare evidence, and Reviewer checks saved work in a fresh view. Gemma is the worker and separate rubric judge; Qwen has not started.
- **Activities** The missing-task retry persisted measured zeros for roof-deck design, seismic diaphragm shear and shoring design. The validated isolated Gemma count is twenty-six of twenty-nine, with solar supplemental review running and three tasks pending. These results belong to the frozen 729e278 worker, before the later guarded DOCX writer revision.
- **Shared context** Each task starts its own brief and role ledger; no raw model conversation carries between roof, seismic, shoring and solar. Earlier measurements only select pending IDs. Six-role handoffs and the fresh Reviewer context are unchanged.
- **Storage and retention** Saved results, exports and trial evidence stay in the private WSL retry directory until operator cleanup. The dashboard mirror stores aggregate counts and pinned provenance only. Frozen original results, customer storage and per-task context lifetime are unchanged.
- **Checks** The provenance-aware validator accepted Gemma 26/29 and Qwen 0/29, with full-cohort means withheld. Roof, seismic and shoring each have `measured=true`, `kind=ok`, score 0.000 in saved results. Solar's local environment was up; C: had about 72 GiB free. No paid calls or Kaggle submission occurred.

### 2026-12-29 Gate new Word outputs on real OOXML structure

- **Agents** Atlas remains one runtime agent with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records exact paths and criteria; specialists prepare the content; General coordinates issue; Reviewer checks saved evidence in a fresh conversation if the call budget permits. The separate local rubric judge is outside these roles. No runtime agent or call cap was added.
- **Activities** Added a bounded basic DOCX renderer for a verified `write` action to a new, exact brief-declared output under the task working directory. The task protocol writes a random scratch package, then task-side Python installs it with an exclusive create and no-follow flag, reads it back and compares bytes. The deterministic file preflight rejects small files whose `.docx` name hides invalid OOXML. Existing destinations, linked parents, app-only paths and complex Word edits require separate task-side work; no existing customer file is silently replaced.
- **Shared context** The active worker still passes its task ledger, output path and model-authored text to the controller. The package writer receives only that action and the original brief path for authorization; Reviewer receives the saved-file inspection record when reached. Raw conversation and document text are not passed between tasks. This source revision does not alter the running frozen study or the handoff rules.
- **Storage and retention** Plain text is packaged in memory. A random scratch file under the task workspace is removed by the installer or a best-effort cleanup on failure; task teardown handles a lost bridge. The new DOCX remains in the task workspace and its evaluator evidence until normal task cleanup. No raw text, customer file or key is added to this guide. Customer storage policy and existing role-context lifetime are unchanged.
- **Checks** The focused Windows tests passed for package structure, exact-path guards and invalid bytes. Eleven WSL tests passed, covering a new valid package, preflight rejection of plain text, validation above 4 MB, early rejection of compressed oversized XML, a hold beyond 64 MB, cleanup after a short scratch write, no overwrite of an existing file and a symlinked parent. The broader local harness, parser-guard and Word suite passed twenty-eight Windows tests, with five POSIX-only tests skipped there and run in WSL. Four pinned PLE briefs name exact `/filesystem/*.docx` outputs with task workdir `/filesystem`; an app-only memo path remains outside this writer. These are offline checks on a new source revision; no 29-task score gain, paid call or Kaggle submission is claimed.

### 2026-12-29 Validate the pre-application checkpoint

- **Agents** One Atlas worker still uses Intake, General, Spreadsheet, Drawing, App and Reviewer roles; Gemma supplies the local worker and separate rubric judge. Qwen has not started. Intake records the brief, specialists and General prepare evidence, and Reviewer checks saved work in a fresh view.
- **Activities** The ten-task Gemma retry saved a 0.025641 rubric grade for pre-application capacity response and advanced to roof deck. The validated local count is twenty-three of twenty-nine Gemma tasks, with six pending.
- **Shared context** Each task uses a separate brief, role ledger and saved outputs; no raw model conversation passes to roof deck. The earlier measurements only determine which task IDs remain. Six-role handoffs and fresh Reviewer context are unchanged.
- **Storage and retention** The new checkpoint, export and captured evidence stay privately under the WSL retry directory until operator cleanup. The local dashboard mirror holds aggregate counts and pinned revisions. Frozen original results, customer storage and task-context retention are unchanged.
- **Checks** The provenance-aware validator accepted Gemma 23/29 and Qwen 0/29, with no full-cohort means. Pre-application is `measured=true`, `kind=ok`, score 0.025641. Its deliverable format has not yet been audited, so this score is rubric evidence only. C: remained near 72 GiB; no paid call or Kaggle submission occurred.

### 2026-12-29 Audit submitted document structure separately from rubric grades

- **Agents** Atlas remains one worker with six roles: Intake, General, Spreadsheet, Drawing, App and Reviewer. Gemma is the separate local rubric judge for the current frozen worker condition; Qwen has not started. The audit is an offline Python check, not another runtime agent.
- **Activities** Audited captured outputs from the twenty-two saved Gemma task grades and separated explicit task output candidates from app startup and sidecar files. Checked candidate `.docx` packages for minimal Word OOXML structure without changing the rubric scores or live evaluator. This found a format defect that a rubric score alone did not expose.
- **Shared context** The audit reads saved capture manifests and output bytes only. It does not receive Atlas role conversations, feed a result into the active worker, or change Reviewer handoffs. The positive local judge grades remain separate from deterministic document validity.
- **Storage and retention** The private audit helper, offline tests and `artifact-validity.json` remain under the ignored local study directory until operator cleanup. The frozen original results, live task outputs, customer storage and per-task role-context lifetime are unchanged. No raw customer content or keys are added to this guide.
- **Checks** Eleven focused offline audit tests passed. Of 214 captured paths in the twenty-two saved Gemma tasks, 207 app runtime files were excluded and seven files were output candidates. Five candidate `.docx` files were checked; zero had minimal valid OOXML structure and five were invalid. Five of six positive rubric rows had invalid `.docx` outputs; the positive landscape `.txt` row was outside this DOCX check. These are format findings, not measurements of engineering correctness. No paid call or Kaggle submission occurred.

### 2026-12-29 Validate the permission memo checkpoint

- **Agents** Atlas still uses one worker with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records requirements, specialists and General work on task evidence, and Reviewer checks saved outputs in a fresh view. Local Gemma serves the worker and the separate rubric judge; Qwen has not started.
- **Activities** The Gemma missing-task retry saved a measured zero for footing settlement and a 0.977273 rubric grade for permission-to-operate, then moved to the pre-application capacity task. The validated local count is twenty-two of twenty-nine Gemma tasks, with seven pending.
- **Shared context** Each task receives its own brief and role ledger. The permission memo's positive rubric grade does not establish a valid document format or engineering acceptance. The next task receives no raw conversation from these trials. Six-role handoffs and Reviewer isolation are unchanged.
- **Storage and retention** The live result, export and captured task evidence remain private under the WSL retry directory until operator cleanup. The local progress page stores aggregate counts and pinned provenance, with no raw model content. Original fifteen-grade outputs, the copied four-grade result, customer storage and task-context lifetime are unchanged.
- **Checks** The provenance-aware local validator accepted Gemma 22/29 and Qwen 0/29 with both full-cohort means withheld. Footing is `measured=true`, `kind=ok`, score 0.000; permission memo is `measured=true`, `kind=ok`, score 0.977273. A separate deterministic captured-file format audit is pending. C: remained near 72 GiB; no paid call or Kaggle submission occurred.

### 2026-12-29 Show separate live study counts on the original dashboard

- **Agents** Atlas remains one worker with six roles: Intake records the brief, General coordinates deliverables, Spreadsheet handles tables and units, Drawing reads plans, App uses project tools, and Reviewer checks saved evidence in a fresh view. Gemma is a separate local rubric judge; Qwen remains the planned second worker. The dashboard change adds no runtime agent or role.
- **Activities** Added a prominent isolated-study card above the frozen original run status. The local study publishes a validated count script alongside its progress JSON so the card refreshes from a `file://` page; a read-only helper regenerates the original page. Counts remain labeled by evaluation method, and neither partial run shows a 29-task mean.
- **Shared context** The card receives only model names, validated task counts, scope and update time from the local progress checkpoint. Atlas role ledgers, task files, Reviewer context and handoff rules are unchanged; no task conversation is transferred through the dashboard.
- **Storage and retention** The count script, JSON, HTML and Playwright smoke test remain in the ignored private `local-runs/study-729e278` directory until operator cleanup. The frozen source result and export, trial artifacts, customer storage and per-task context lifetime are unchanged. No keys, raw model replies or customer content are added to the guide.
- **Checks** The local validator accepted the saved Gemma 21/29 and Qwen 0/29 checkpoint with both means withheld. Python syntax checks passed. Playwright opened the page as `file://` and confirmed the frozen 15/58 headline, separate 21/29 and 0/29 counts, study link and no page error. No paid call or Kaggle submission occurred.

### 2026-12-29 Record the first saved missing-task measurement

- **Agents** Atlas remains one worker agent with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records the brief; specialists process their evidence; General coordinates the deliverable; Reviewer checks saved work in a fresh view. Gemma is the local worker and separate rubric judge in this trial. Qwen has not started.
- **Activities** The backfeed task's prebuilt app took several minutes to reach its startup sentinel, then passed the Harbor healthcheck. The live Gemma retry saved a measured zero for backfeed and advanced to footing settlement. The separate progress view now shows twenty of twenty-nine Gemma tasks measured, with nine pending.
- **Shared context** Backfeed used its own task brief, role ledger and saved outputs. The next footing task starts a separate ledger; raw model conversation is not passed between tasks. The previous nineteen measurements only determined the retry selection. Role handoffs and Reviewer isolation are unchanged.
- **Storage and retention** The backfeed checkpoint, export and task logs remain private under the WSL retry directory until operator cleanup. The local progress page carries aggregate counts, revisions and no raw conversation. The original fifteen-grade run and copied four-grade result remain untouched; customer storage and task-context lifetime are unchanged.
- **Checks** The official retry `results.json` and `export.json` both persisted; the result lists backfeed as `measured=true`, `kind=ok`, score 0.000. The audited local validator accepted the checkpoint and withheld a mean because nine tasks remain unmeasured. C: had about 72 GiB free and no task-image rebuild was observed. No paid call or Kaggle submission occurred.

### 2026-12-29 Start ten missing Gemma tasks from audited copies

- **Agents** Atlas still has one worker agent with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records requirements; the specialists handle calculations, tables, drawings or project apps; Reviewer checks saved evidence in a fresh view. Gemma 3 4B is the local worker and separate rubric judge for this run. Qwen has not started.
- **Activities** Verified all twenty-nine copied task definitions and their seventeen local prebuilt image bindings, then launched a new Gemma condition on exactly the ten tasks that remain unmeasured after the copied four-task judge replay. The run uses the pinned entry, kit-supported `--tasks-dir`, one task at a time, and a 45 GiB C: reserve that stops only its own evaluator process group.
- **Shared context** Each new task starts its own worker role ledger from that task's brief and copied task files; no previous task's raw model conversation is passed forward. The earlier nineteen saved Gemma measurements are used only to select the missing ten and are not rewritten. The fresh Reviewer context and six-role handoff rules are unchanged. The separate judge receives local rubric requests through the constrained adapter.
- **Storage and retention** The new run, launch manifest, log and eventual trial evidence live privately under the WSL study directory until operator cleanup. The manifest binds the copied task SHA, selected IDs, model and kit commit. Only aggregate counts and pinned revisions reach the local progress page. The frozen original results, customer storage and role-context lifetime are unchanged.
- **Checks** Eleven offline provenance and retry tests passed. The all-task override verified against the pinned dataset and kit, local Gemma and constrained judge probes passed, and C: had 73 GiB free at launch. The evaluator PID and process group were both 17011; its command listed exactly ten missing IDs and a local worker URL. The run is active and has no newly persisted grades yet. No paid calls or Kaggle submission occurred.

### 2026-12-29 Launch isolated local grading and prepare follow-up

- **Agents** Atlas still has one runtime agent with Intake, General, Spreadsheet, Drawing, App and Reviewer roles. Intake records requirements; the specialists read task sources or project apps; General coordinates calculations and deliverables; Reviewer checks saved evidence in a fresh view. A separate local Gemma judge grades rubric items. Qwen is a planned alternate worker, not an added Atlas agent.
- **Activities** Launched the four failed Gemma judge gradings on a private copy with the audited prebuilt task definitions and a disk watchdog. Added a separate local progress view that labels the active replay without claiming a new grade. Prepared private all-task override, bounded missing-task retries for both models, judge-only replay for saved grader failures, a Qwen runner and a dedicated local worker/judge bridge. Follow-up runs require at least 45 GiB free and stop only their own evaluator process group if that reserve is crossed; these runs have not started.
- **Shared context** The first replay reads the existing saved deliverables, original task brief and four copied task definitions. No worker turn is rerun in this step. Future Gemma retries will select only still-unmeasured tasks; the Qwen condition starts from the same twenty-nine pinned tasks with its own worker record. Task ledger, six-role handoffs and fresh Reviewer context are unchanged.
- **Storage and retention** The original fifteen results remain unchanged. The copied run, local image manifest, trial logs and future model traces stay private in the WSL study directory. The progress HTML and JSON hold aggregate counts and pinned revisions only. The temporary Qwen bridge uses loopback and a ticket with a heartbeat; it does not persist raw model conversations. Existing role context retention is unchanged.
- **Checks** The original result and export hashes matched their frozen values. The isolated copied replay completed four saved-deliverable grades: emergency spillway 0.918919, fire solve 1.000000, fire test memo 0.346154 and landscape sheet 0.831169. All four report `ok; graded again`, and the copied result now has nineteen of twenty-nine measurements. Its exit code 1 and printed 0.141 mean reflect ten remaining unmeasured evaluator failures, so the separate progress page withholds a cohort mean. The prior fifteen result and export rows stayed unchanged, C: stayed near 73 GiB free, and no verifier exception or image rebuild appeared in this replay. Python compilation, original twenty-nine-row validation and eleven offline provenance, retry, manifest and disk-guard tests passed. This is a modified local staging result, not an unmodified competition score; no paid call or Kaggle submission occurred.

### 2026-12-29 Isolate the four-task local judge replay

- **Agents** Atlas remains one agent with six runtime roles: Intake records requirements, General coordinates calculations, Spreadsheet handles tables and units, Drawing handles plans and models, App uses available project tools, and Reviewer checks saved evidence in a fresh view. The separate local Gemma rubric judge grades deliverables; no new Atlas role or agent was added.
- **Activities** Added a private Linux runner that checks fixed hashes for the original fifteen-grade result and export, verifies the four prebuilt task copies, makes a separate run copy and supports an explicit four-task judge replay. Added a separate progress page and a link from the original dashboard. The replay command is prepared but has not run.
- **Shared context** Worker role handoffs and the task ledger are unchanged. The copied evaluator receives the original saved deliverables and the four audited task definitions. The judge receives only its existing rubric requests through the local format adapter. The original fifteen measurements are compared row by row after any replay.
- **Storage and retention** The source run, pinned dataset and kit are unchanged. The optional copy, manifest, evaluator log and trial evidence remain private under the WSL study directory until the operator removes them. Aggregate counts and provenance are written to private local progress files; no raw model conversation or customer content enters this guide. Existing role context expires with each task.
- **Checks** Python compilation passed, and a read-only status call reported fifteen of twenty-nine Gemma measurements, zero new regrades and no mean. The fixed result and export SHA-256 values matched the frozen source. The Docker-only control in the preceding entry passed. No new scoring, paid calls, Qwen trial or Kaggle submission occurred.

### 2026-12-29 Prepare a separate local prebuilt-image condition

- **Agents** Atlas remains one worker with six roles. Intake records the brief; Drawing reads design files; Spreadsheet maps sheets and units; App uses available project tools; General engineering calculates and assembles work; Reviewer checks saved evidence in a fresh request. Gemma is a separate local rubric judge. No runtime role or call budget changed.
- **Activities** Added a local-only helper to prepare a copied task directory with one pinned Docker image digest reference per eligible task. It can select the four failed Gemma judge gradings or all 29 tasks. Added a private manifest, strict offline comparison and an operator control procedure. The `repo@sha256` alias is proven on this local Docker daemon, not as a portable registry digest. The helper never starts evaluation or changes the official kit, cached dataset or scored run.
- **Shared context** Role handoffs are unchanged: the per-task ledger and bounded observations pass between roles in RAM and task files; Reviewer receives a fresh packet of brief, checks and claims. The local judge reads captured deliverables outside Atlas. The override passes no model conversation or score between tasks, and existing task context still ends with each session.
- **Storage and retention** The four copied pinned task folders and digest-only manifest remain in the private WSL study directory until operator cleanup. Original worker files, fifteen saved grades, dataset cache, kit, Docker images, key locations and customer storage remain unchanged. No raw prompt, answer, deliverable or key enters the repository.
- **Checks** The helper prepared and verified four copied tasks against every original file except the single TOML insertion, checked each environment hash against its image tag, inspected local digest aliases and linux/amd64 image IDs, and matched each original staged verifier's `FROM` line. Two offline tests detected a changed copied file, image ID and extra TOML change. Docker Compose created one stopped fire-test control container with `--no-build --pull never`; its image ID matched the manifest, then its exact project container and network were removed. Python compilation passed. No model, grader or new score ran; the prebuilt condition remains separate from the fifteen measured local grades.

### 2026-12-29 Resume with the constrained local judge

- **Agents** Atlas remains one worker with six roles. Gemma 3 4B is the separate local judge; its request formatter is an operational endpoint and not another Atlas role. Qwen remains the second planned worker after Gemma finishes.
- **Activities** Stopped the fourth official judge replay after its verifier recorded a missing rubric criterion and no reward. Verified a synthetic allowed 15-criterion request through Docker, the judge-only adapter and local Gemma, then stopped the test adapter. With no task containers running, compacted Docker's detached data disk a third time. Restarted Docker, the Ubuntu relay and the bounded judge adapter, then resumed the official fifth replay under an exact-PID disk guard.
- **Shared context** The fifth replay uses the same original worker deliverables, pinned source, kit, dataset and task cohort. Only the judge request gains a schema fixing rubric row count and IDs; Gemma still supplies the score and reasoning. The original fifteen measured grades and export were not rewritten.
- **Storage and retention** Offline compaction reduced Docker's VHDX from 214.00 to 162.87 GiB and restored C: to about 118 GiB free. All eighteen pinned study images remained. Private adapter, relay, replay and watchdog logs stay under `local-runs/`; no prompt or answer text is logged by the adapter.
- **Checks** The Docker-origin synthetic adapter request returned HTTP 200 with all fifteen IDs including 14. Docker Desktop 29.2.1, the eighteen image tags, the local model and the adapter preflight responded after compaction. Queue PID 680 and disk guard PID 42212 were active at the 15-of-58 checkpoint; the fifth replay has not produced a new grade yet.

### 2026-12-29 Prepare an audited local judge-format replay

- **Agents** Atlas remains one worker with six runtime roles. Gemma 3 4B remains the separate local rubric judge for the planned Gemma and Qwen workers. The request formatter is a judge endpoint adapter, not another Atlas role or a replacement judge model.
- **Activities** The fourth official replay built the emergency spillway verifier, then its Gemma judge omitted criterion 14 after three attempts; the verifier returned no reward and the queue was stopped. The private guard now permits at most one fifth attempt only after checking four interrupted, unchanged snapshots and that exact official error. For that attempt only, the recovery helper routes `JUDGE_BASE_URL` to a local request formatter. Extended its bounded idle period beyond the first task's long Docker build. No scored replay was started with the formatter.
- **Shared context** The formatter reads the grader's existing rubric header and adds a JSON schema that fixes the required row count and criterion IDs. It passes the original task prompt, model, token limit and all worker deliverables through unchanged; Gemma still supplies every score, decision, reason and evidence field. The original model response goes back to the pinned grader unchanged. No task memory is shared between worker roles or across conditions.
- **Storage and retention** Fifteen valid grades, their export, four pre-replay snapshots and the fourth error logs remain in the private WSL study directory. Private adapter/test logs stay under `local-runs/`; the adapter logs HTTP status only, not prompts or answers. The synthetic request file was removed and the test adapter stopped. Existing keys and customer files are unchanged.
- **Checks** The fourth task recorded `RewardFileNotFoundError` with a missing criterion 14, not a measured zero. All four logs have interruption markers, no completed replay marker exists, and a read-only preflight selected attempt five. Eighteen synthetic guard tests, four formatter tests, three adapter tests and Python compilation passed. A synthetic 15-criterion local Gemma call returned all IDs including 14. A Docker-origin dummy request was rejected by the adapter's system-prompt guard; a separate allowed Docker-to-adapter-to-Gemma synthetic request returned HTTP 200 with all fifteen IDs, including 14. No new grade or two-model result is claimed.

### 2026-12-29 Bound the disk guard output read

- **Agents** Atlas remains one worker with six runtime roles and a separate local Gemma judge. The Windows disk guard is operational support, not another Atlas role.
- **Activities** A replacement guard survived transient WSL probe failures but later waited for stdout EOF after a WSL launcher exited. The private guard now reads one JSON line asynchronously with a 750 ms bound. Replaced only the stalled guard process while the official evaluation continued.
- **Shared context** The guard reads the exact Linux queue identity and Windows free space. It sends no prompt, answer, grade or task memory across roles or conditions. A missing or mismatched identity never authorizes a signal.
- **Storage and retention** The private script and short logs remain under `local-runs/`. Original worker trials, fifteen saved grades, exports and regrade snapshots remain unchanged.
- **Checks** PowerShell syntax and injected probe-failure tests passed. A Windows child kept stdout open for four seconds after its parent exited; the bounded read returned in 955 ms. The replacement guard was alive at the 15-of-58 checkpoint; a live WSL fixture test was unavailable during the Docker build.

### 2026-12-29 Keep the local disk guard alive through probe failures

- **Agents** The Atlas worker still has six runtime roles, and Gemma remains the separate local judge. The Windows disk guard runs outside the agent and does not add a role or affect the Gemma-to-Qwen handoff.
- **Activities** The first two exact-PID guards exited when one WSL process probe failed during a Docker build. Updated the private guard to bound each probe to six seconds, log a transient failure and retry instead of exiting. It still checks the exact queue PID, process group, session and command before any interrupt. The active evaluation and scorer were not changed by this edit.
- **Shared context** The guard reads only the queue process identity and Windows free-disk value. It passes no prompt, answer, grade or task memory between the worker, judge or conditions. An unavailable WSL probe never authorizes a process signal.
- **Storage and retention** The private script and its short status logs remain under `local-runs/`; previously saved trials, grades, exports and replay snapshots stay in the same WSL run directory. No key or customer content is recorded. A continuously unavailable WSL service still requires an operator to stop Docker work before free space is exhausted.
- **Checks** Windows PowerShell parsed the updated script. Test mode logged and survived one and two injected probe failures without signaling a process, and production mode rejected failure injection. A live fixture probe could not be completed while WSL was timing out under the build; the replacement guard stayed running and logged retries. No new grade is claimed.

### 2026-12-29 Restart the guarded two-model study

- **Agents** Atlas still runs one worker with six roles. Gemma 3 4B is the local judge for both planned workers; the separate Qwen bridge waits for the Gemma condition to finish and is not an Atlas role.
- **Activities** With the evaluation stopped and no task containers running, compacted Docker's detached WSL data disk again. A Docker Desktop startup race left its engine unavailable; used Docker's supported forced stop, terminated only its own WSL distribution, and started the engine cleanly. Restored the Ubuntu loopback relay, verified BuildKit access to the package host that had failed, and resumed the two-condition queue with the fourth judge replay guard.
- **Shared context** The frozen source, kit, dataset, task cohort, saved worker trials and first fifteen grades remain the same. The judge replay reads the original deliverables; the model relay carries local requests without adding task memory. No paid inference was enabled.
- **Storage and retention** The second offline compaction reduced Docker's VHDX from 173.54 to 163.72 GiB, leaving about 118 GiB free on C: before the resumed build. All required study images and prior score files were retained. The private queue, logs, model bridge and exact-PID disk watchdog remain under `local-runs/`.
- **Checks** Docker Desktop 29.2.1 and the local model preflight responded. A fresh BuildKit HEAD request to the previously failing wheel host returned HTTP 200 without downloading the wheel. The retry-aware dashboard showed fifteen of fifty-eight grades when queue PID 812 resumed; Windows watchdog PID 52864 verified its exact process identity. The fourth replay is running, so no new grade or full comparison is claimed.

### 2026-12-29 Guard the fourth local judge replay

- **Agents** The study still uses one Atlas worker with six roles and a separate Gemma 3 4B local judge. The recovery guard runs outside those roles; it does not add an agent or alter the planned Gemma and Qwen workers.
- **Activities** Inspected the official third replay after the two-run priority change. The emergency-spillway Docker verifier build failed when package-host DNS failed, and the fire-solve verifier was interrupted during a coordinated queue stop. Extended the private replay guard to permit one fourth attempt only when all three earlier replays were interrupted with untouched scored files. The official evaluator and worker harness remain unchanged.
- **Shared context** A replay reopens the original saved deliverables for the separate judge; it does not rerun the worker. The guard compares the original result and export bytes with each pre-replay snapshot and reads only interruption markers. No task memory or grade is transferred to another task.
- **Storage and retention** The scored `results.json` and `export.json`, three snapshots and replay logs remain in the private local run directory. The new guard and its synthetic tests are private under `local-runs/`. Existing Docker images, model settings and key storage are unchanged.
- **Checks** Thirteen synthetic guard tests passed. Read-only preflight found three interruption snapshots, no completed replay marker and byte-identical saved results and export, so the next attempt is four. The dashboard still has fifteen measured results; no new grade or two-model comparison is claimed.

### 2026-12-29 Prioritize the two-model development comparison

- **Agents** Atlas still has one agent with six runtime roles. Gemma 3 4B remains the separate local rubric judge. Qwen3 4B Instruct is the second worker, selected only after Gemma's 29 verified eight-call tasks are measured; the model bridge is not an Atlas role.
- **Activities** The private recovery queue and dashboard now target Gemma verified eight calls and Qwen verified eight calls on the same 29 tasks. The prepared Gemma four-call and baseline eight-call conditions are deferred to protect the deadline; the two-run result cannot establish a verification ablation or call-budget scaling. The model handoff guard requires the Gemma condition to finish before Qwen starts. The public harness and frozen condition commits are unchanged.
- **Shared context** Each condition still uses the same pinned task cohort, source revision, kit, dataset and separate local judge. Trials, grades and output files are not copied between workers. The bridge passes only a fresh request ticket and local model traffic; task memory stays within each task.
- **Storage and retention** Existing graded results, exports, replay snapshots and all four condition directories remain private and intact. The dashboard and bridge ticket files remain under `local-runs/` until operator cleanup. No new key, external service or prompt log was introduced.
- **Checks** The queue change was checked offline for the two-condition order, dashboard count and model-handoff eligibility. No new competition score is claimed; the live queue must restart at a safe boundary to load this change.

### 2026-12-29 Resume the local study with disk and model guards

- **Agents** The frozen study still evaluates one Atlas agent with six roles. Gemma 3 4B is the separate local judge. A dormant bridge waits to switch the single laptop GPU to the Qwen worker only after the three Gemma conditions finish; it adds no Atlas role.
- **Activities** Stopped Docker Desktop and WSL after checking for active jobs, then compacted Docker's detached data disk with Administrator DiskPart. Restarted Docker and local model relays. Updated the private recovery helper to distinguish two disk-interrupted regrades from completed judge attempts, preserving their snapshots. Resumed the official local regrade under a disk-space guard. The Qwen watcher now starts its WSL relay after binding the Windows bridge and cleans up its own relay on exit.
- **Shared context** The original condition commits, task cohort, saved outputs and valid grades remain fixed. The regrade uses the same files, and each retry selects only unmeasured tasks. Model relays forward authenticated local requests without adding task memory. The Qwen bridge activates only for its fresh request ticket.
- **Storage and retention** Docker's VHDX shrank from 227.56 to 162.10 GiB, returning C: to 119.81 GiB free before restart. All 18 pinned study images and existing results were retained. Private snapshots, logs, relays and the exact-PID watchdog remain under `local-runs/`; no prompt text is logged by the relays.
- **Checks** DiskPart exited successfully, Docker retained the required images, and the cached study check still reported fifteen grades. The recovery guard passed eight synthetic checks and confirmed both interrupted snapshots matched current results and exports byte for byte. The official first task build completed and the next began. No new grade or two-model comparison was claimed at this checkpoint. The Qwen handoff passed local dummy endpoint and unauthorized-request tests without model inference.

### 2026-12-29 Pause the local study after Docker disk growth

- **Agents** The frozen Gemma condition still uses one Atlas agent with six roles. Its separate local judge has fifteen saved grades. No worker role or model was changed.
- **Activities** Recovered Docker Desktop and tested temporary authenticated Windows-to-WSL model relays. The official regrade invoked Harbor's Docker build, so the queue was stopped before Windows free space fell below its guard. Removed 36 cache records from that interrupted Atlas build and three completed Atlas pilot images. The four-condition study remains paused for more C: space.
- **Shared context** The recovery script keeps the original condition clone, saved deliverables and measured grades. Relays only forward local model requests. No task content is carried into another task or a paid service.
- **Storage and retention** Private relay scripts, process logs and disk-guard records stay under `local-runs/`. The 18 images required by pending tasks, unrelated Docker containers and volumes, and original trial results remain. Docker's virtual disk retained its temporary expansion after cleanup.
- **Checks** Docker and the local model passed readiness checks. The disk guard passed a synthetic stop test. The actual interruption targeted only the Atlas process group. The cleanup verified exact cache and image IDs. Fifteen of 116 planned task results remain graded, and C: has about 27 GiB free. No new score or full-study comparison is claimed.

### 2026-12-29 Sync the checkpoint to the Kaggle draft

- **Agents** Atlas remains one agent with six roles. The evaluator judge is separate. No new runtime agent or role was added.
- **Activities** Updated the private Kaggle description with the audited fifteen-task checkpoint and confirmed its title and subtitle. The Media Gallery now has the cover, architecture, checkpoint score-versus-calls plot and checkpoint failure breakdown. Left the writeup as a draft.
- **Shared context** The public evidence file and checked figures supplied the draft copy. The Kaggle editor did not feed text into the agent's task record or change role handoffs.
- **Storage and retention** The four images and description remain in Kaggle's private draft. Their source figures and sanitized checkpoint evidence remain in this repository. Detailed task logs and model context stay local.
- **Checks** Reloaded the Kaggle page and confirmed the draft status, development SHA and all four gallery items persisted. The description labels fifteen measured and fourteen unmeasured tasks. The full two-model study and 29-task figures remain pending.

### 2026-12-29 Audit the incomplete fifteen-task checkpoint

- **Agents** One frozen Gemma worker uses the same six Atlas roles. The separate local Gemma judge produced a full-credit result for an invalid Word file. No Reviewer turn occurred in the fifteen measured tasks.
- **Activities** The checkpoint reader checked each recorded score, call count and file capture against the evaluator export. Two interim figures show score versus calls and the measured failure and missing-grade breakdown. The remaining fourteen tasks have no grade.
- **Shared context** Atlas role handoffs are unchanged. The analysis reads saved task metrics and verifier outputs after each task, without passing one task's content into another.
- **Storage and retention** Public evidence keeps task identifiers, aggregate counts, grade and failure category. Private WSL trial files and the detailed review remain local. Runtime context and storage are unchanged.
- **Checks** Fifteen results account for 118 calls and 43 preflights. The invalid 877-byte Word package was independently tested for ZIP structure. Figures label unmeasured tasks and make no 29-task score claim. Browser tests check wording, word limit, figures and mobile layout.

### 2026-12-29 Check local judge response structure before replay

- **Agents** Atlas still uses one agent with Intake, Spreadsheet, Drawing, App, General engineering and Reviewer roles. The local evaluator grades captured outputs separately. The helper gives no role access to the rubric.
- **Activities** The optional judge formatter checks the incoming contract and fixes each expected index in the response schema. Gemma supplies the judgments. The original kit validates replies and calculates credit. Preserve every first valid measurement, including zero.
- **Shared context** The formatter reads the trusted grader message header and ignores candidate content when selecting IDs. No judge response enters the worker history. Context passed between Atlas roles is unchanged.
- **Storage and retention** The helper handles a request in memory and writes nothing. Keep before-and-after exports and replay provenance in the private study directory for the review period. Agent storage and retention are unchanged.
- **Checks** Synthetic cases cover 60 sparse IDs, conflicting candidate text, malformed headers, other models and unchanged grade fields. All 14 cached rubric contracts accepted the synthetic request in an offline compatibility check. This checks request construction only and establishes no score change.

### 2026-12-29 Record the first nine measured tasks separately

- **Agents** The frozen eight-call Gemma condition uses one agent with six roles. Every measured task reached the call limit. No preflight passed and the Reviewer had no turn.
- **Activities** The [interim evidence](research/evidence/729e278-first-nine.json) distinguishes measured zeroes from missing grades. On four ZIP tasks, all 27 module executions exited successfully and all 16 archive read attempts failed to find the requested file. This is an ordered subset of one condition.
- **Shared context** Role handoffs are unchanged. The report reads the evaluator export, call metrics, file captures and tool requests after the trials. These data never enter another task.
- **Storage and retention** The repository keeps aggregate counts and revision identifiers. Individual trial records, the detailed snapshot and the local dashboard stay private. Runtime context and storage are unchanged.
- **Checks** The report checks each measured result against its export and runtime telemetry. Browser tests check the counts and word limit. The private snapshot passed Playwright checks for navigation, layout and CSV downloads at three widths.

### 2026-12-29 Direct ZIP repairs to the missing deliverable

- **Agents** Intake binds the output path. The active specialist sees the missing archive guidance even when the previous specialist requested completion. Reviewer still needs successful file checks.
- **Activities** The controller counts consecutive missing reads for the registered archive. It asks the worker to save real calculations and check the closed ZIP before requesting review. It adds no model calls or automatic file writes.
- **Shared context** The next structured package turn receives the registered path and repair instructions. The count comes from the task bridge's path-specific error. A successful script exit alone supplies no evidence of delivery.
- **Storage and retention** The count lives in the task's Project object until the next different read outcome or task end. No new prompt, file content or credential is stored. Existing metrics and trace retention are unchanged.
- **Checks** The archive tests cover two missing reads, a role change, successful repair, denied access, a different path and invalid bytes. This is a development change. The ongoing study uses the frozen earlier harness and cannot measure its effect.

### 2026-12-28 Keep OpenAI credentials separate from local inference

- **Agents** Intake, the four specialist roles and Reviewer share the same model client. The evaluator's judge has separate settings.
- **Activities** The client reads an explicit model key first. Only the direct OpenAI API can inherit an OpenAI key. With no credential the client omits the authorization header.
- **Shared context** Task handoffs are unchanged. The client adds credentials to the HTTP request outside the role messages and recorded evidence.
- **Storage and retention** The change adds no credential store. Keep private configuration outside the repository. Existing task files, metrics and retention are unchanged.
- **Checks** Mock requests cover direct OpenAI, a blank key, local inference, a lookalike hostname, HTTP and an explicit local key. These tests use synthetic credentials. The ongoing local study keeps its original pinned checkout.

### 2026-12-28 Reuse verified Docker environments during local evaluation

- **Agents** The same agent uses Intake, General engineering, Spreadsheet, Drawing, App and Reviewer. The evaluator prepares containers outside those six roles. No prompt, model setting or call budget changed.
- **Activities** Removed obsolete Atlas test image tags and documented how to reuse identical environments. The private recovery queue can start with a smaller Windows disk reserve when the 17 task image tags and the harness are already available. Cold builds retain the normal checks.
- **Shared context** Only the base environment is reused. Intake still gets a separate brief for each trial. The specialist roles work on that trial’s files and the Reviewer sees its selected evidence. The judge uses the task’s own tests.
- **Storage and retention** The image mapping and original trials stay in the private study directory for review and retries. Docker holds shared layers until their last reference is removed and space is reclaimed. Role context and report retention are unchanged.
- **Checks** Compared complete environment digests, contents, types, permissions and owners before sharing images. Nine simulated storage checks covered missing or malformed images, ordinary starts and falling free space. These checks carry no task score.

### 2026-12-28 Describe the saved-file checks in the subtitle

- **Agents** Intake records requirements for the four specialist roles. The Reviewer receives selected file evidence when the deterministic checks and call budget permit.
- **Activities** The subtitle explains the format, data and unit checks. The two scores remain in the first finding with their task context. They come from separate examples.
- **Shared context** The six roles and per-task handoff are unchanged. Neither worker prompts nor the separate judge received new context.
- **Storage and retention** Storage and retention are unchanged. The public writeup and private Kaggle draft contain the summary. Local traces stay private.
- **Checks** The browser suite checks the concise subtitle and both scores in the first finding at mobile and desktop widths. Only the title and subtitle changed in the writeup.

### 2026-12-28 Lead the writeup with the engineering review workflow

- **Agents** The title names one agent and six roles. Intake records requirements. Drawing, Spreadsheet, Project app and General engineering handle the assigned work. Reviewer checks the evidence.
- **Activities** The project name and purpose now lead the writeup. The subtitle and opening retain both measured examples and their limitations.
- **Shared context** Context is unchanged. The roles share a per-task record and Reviewer receives selected evidence in a fresh conversation.
- **Storage and retention** Storage is unchanged. The writeup lives in Git and the private Kaggle draft. The local task records remain separate from the public evidence.
- **Checks** Compare the description before and after the title edit, check the word count and render the writeup on phone and desktop in all three test browsers.

### 2026-12-28 Consolidate ZIP input checks and browser test setup

- **Agents** One agent still uses six roles. Intake identifies the requested ZIP and members. Drawing, Spreadsheet, Project app and General engineering use the recorded requirements. Reviewer checks selected evidence after file inspection.
- **Activities** Both ZIP parsers share the same character and line bounds. The permit reader keeps its own line handling. The launcher still checks workspace dependencies before selecting Python. Playwright uses one server launcher and loopback guard for the calculator, workspace and six-role consent flows. Static memo checks run once per suite. Both report links, all three engines and both viewport sizes remain covered.
- **Shared context** Role handoffs and call budgets are unchanged. Each interactive test server receives a separate temporary history. Only the consent test uses a local model fixture. Its synthetic notes never enter benchmark runs.
- **Storage and retention** Runtime storage and retention are unchanged. Test histories are removed on shutdown. Local references, generated previews and caches stay outside Git. The obsolete calculator screenshot was removed. The study still runs its original source revision.
- **Checks** The full local suite passed 1,435 Python tests and 91 subtests. All 46 browser and writeup tests passed with Chromium, Firefox and WebKit. Ruff found no Pyflakes errors in tracked Python files. These results cover software behavior and the presentation of existing evidence.

### 2026-12-28 Protect the first measured grade during local recovery

- **Agents** Atlas still uses one agent with six roles. Intake records requirements. Drawing, Spreadsheet, Project app and General engineering work on those requirements. Reviewer assesses saved evidence. The external rubric judge is separate from Reviewer.
- **Activities** The private local runner waits for the original evaluator to release its lock. It preserves measured zeros, snapshots evidence before a judge replay and limits worker retries to two batches of unmeasured tasks. After three complete Gemma conditions, the Qwen worker and Gemma judge can take turns on one GPU through a second loopback port. That port closes when recovery finishes.
- **Shared context** Task context is unchanged. The model switch uses a run identifier and status signals. It does not pass worker conversation history to the judge or to the next task.
- **Storage and retention** Agent memory still ends with the task. The operator keeps original reports, replay snapshots and logs privately until cleanup. The temporary model switch retains no prompt log. The laptop scripts and dashboard are local experiment aids, outside the distributed harness.
- **Checks** Offline recovery tests accepted a valid replay and rejected four changes to trial or grade history. Four start and finish cases and both local endpoints passed. A read-only Docker probe reached the model listing. These checks do not establish a full development score.

### 2026-12-28 Make the cooling comparison easier to audit

- **Agents** The same agent has six roles. Intake, Drawing and Spreadsheet shared the eight calls in the memo probe. Reviewer had no turn. The Project app and General engineering roles were unused there.
- **Activities** The writeup pairs the two file failures, compares the seven cooling runs by primary failure, records the two-sentence pilot cost note and separates offline ZIP tests from the unfinished study. Manual spot checks of rubric judgments for both workers are planned. No score changed.
- **Shared context** Context is unchanged. Workers share the per-task record. A separate Reviewer conversation receives selected evidence when the checks and budget allow it. The external rubric judge can use the same weights, so its score is not an independent assessment.
- **Storage and retention** Storage is unchanged. Per-task memory ends with the session. The public writeup and tests stay in Git history. Private traces and grader exports remain outside the repository until operator cleanup.
- **Checks** The Playwright writeup suite checks the subtitle, each failure label, all seven measured scores and token totals, the position of the cost note, the false-positive caveat and the three offline findings. The draft keeps the original source links. The separate memo score stays outside the 29-task comparison.

### 2026-12-28 Explain the review budget in the diagrams

- **Agents** One agent still uses six roles. Intake reads the brief, Drawing and Spreadsheet handle source data, Project app checks project records, General engineering assembles the result, and Reviewer examines evidence in a fresh conversation when possible.
- **Activities** The architecture diagram distinguishes model calls from Python checks and shows both call caps. The separate memo chart reads measured call counts from the diagnostic JSON. Its score applies to one local probe only.
- **Shared context** Context is unchanged. Worker roles share per-task sources, units and file paths. The Reviewer receives selected evidence. The chart reads only the published aggregate record.
- **Storage and retention** Storage is unchanged. Task memory ends with the session. Private trials remain outside Git until cleanup. The chart generator and PNG files stay in repository history.
- **Checks** Regenerate both diagrams with `python -c "from research.illustrate import architecture, memo_diagnostic; architecture(); memo_diagnostic()"`. Review the rendered images and run `node --test qa/writeup.test.mjs` to verify the layout, captions, role counts and budget wording.

### 2026-12-28 Local evaluation and document integrity

- **Agents** Atlas remains one agent with six roles. Intake assigned the fire memo, Drawing and Spreadsheet took the remaining turns. Neither General engineering nor App nor Reviewer received a call in that diagnostic. The evaluator used the same local Gemma weights for grading outside the agent.
- **Activities** Added a reproducible memo audit, validation of retries for missing tasks only, and a four-condition renderer for measured scores and reviewed failures. The diagnostic used eight calls and earned 0.302885 despite a plain-text file with a Word extension. It is excluded from the full comparison.
- **Shared context** Runtime context is unchanged. Worker roles see a common per-task record and Reviewer starts fresh with selected evidence. The analysis reads immutable task records, telemetry and export identifiers. It never feeds judge feedback or previous scores into a live task.
- **Storage and retention** Storage and retention are unchanged. Task memory ends at session close. Private WSL trials, exports and logs stay outside Git until operator cleanup. Aggregate evidence stays in the repository history. No private memo, gated input or raw conversation is included.
- **Checks** The memo audit compared the exported bytes with two verifier copies and verified the normalized score. Tests cover missing measurements, retry identity, measured zeros, evidence labels, near-tied scores and invalid documents. The Python suite passed 1,435 tests and 91 subtests. The writeup passed nine Playwright checks. Only complete measured conditions may produce the two competition charts.

### 2026-12-28 Local trial comparison and recovery from missing imports

- **Agents** Atlas is one agent with six roles. Intake records requirements. Drawing extracts measurements and Spreadsheet maps data to tables. App operates available tools. General coordinates calculations and files. Reviewer checks the evidence in a fresh conversation on the same model. The new recovery instructions apply to structured package work when no task app is available.
- **Activities** Added a comparison of four local runs to Benchmarks and documented why each stopped. The worker now suggests standard library alternatives after a missing import and limits the next module to eight physical lines after an incomplete response. A valid response restores the 24-line limit.
- **Shared context** The task's Project keeps the import error count, shorter reply flag and prior observations. A change of worker role retains them. Reviewer still receives the brief, findings and claims separately. The call budget and completion checks are unchanged.
- **Storage and retention** Storage is unchanged. Worker context lasts for one task in RAM and scratch files stay in the isolated task environment. Aggregate counts in research/evidence remain in Git history. Raw trial logs stay in private WSL storage until operator cleanup. Customer data retention is unchanged.
- **Checks** 1,353 Python tests and 91 subtests passed, as did 45 Playwright tests. The three new cooling trials each scored zero. Clean PLE kit validation and build passed at `8b33884`. The proxy check and artifact check remain open. Scripted regression tests and an isolated CSV-to-ZIP example verified the subsequent recovery changes without a new scored run.

### 2026-12-28 Validate grouped Python source by physical lines

- **Agents** One agent still uses six roles. Only the structured ZIP worker parser changed. Intake and Reviewer keep their previous behavior.
- **Activities** Accepted grouped source while enforcing the same overall line count and width limits. Kept the execution and write checks intact.
- **Shared context** The same code reaches the task bridge whether the JSON groups adjacent lines or supplies them individually. No additional tools or context fields were introduced.
- **Storage and retention** Context and storage are unchanged. The read-only replay used the previous directory observation locally and discarded the reply without running generated code.
- **Checks** 108 tests and 28 subtests passed, including boundary lengths, invalid inputs, indentation and literal escape handling. A two-call replay of the previous diagnostic observed three strings with embedded newlines in two. The earlier parser rejected this reply. The replay was ungraded.

### 2026-12-28 Prevent duplicate syntax failures

- **Agents** The same single agent and six roles remain. Python guides the active specialist toward executable statements. Intake and the fresh reviewer keep their existing responsibilities.
- **Activities** Added a short code example and a check that rejects a previously observed syntax failure before another write. Exit counters still distinguish requests from successes.
- **Shared context** A specialist can see that the interpreter rejected a preceding module. A corrected source gets a new scratch path. The original task requirements, registered checks and independent review context are unchanged.
- **Storage and retention** Rejected source digests stay in the project object for this task only. The run metrics store two integer counts. The existing task container and private trace retention are unchanged.
- **Checks** 105 focused tests and 28 subtests passed. In the prior local Gemma cooling run at `747b74d`, all seven generated modules failed Python syntax despite valid JSON. The score was zero. The new tests distinguish syntax failures from retriable runtime errors.

### 2026-12-28 Test ZIP acceptance and track actual authoring

- **Agents** One PLE agent still serves six roles. Intake identifies the destination. Drawing, Spreadsheet, Project app and General engineering share evidence. Reviewer checks the saved result. Only verified local ZIP tasks without apps use the new module format.
- **Activities** Added compact authoring to the local structured mode, checks for complete script writes, separate execution counters, a read-only trajectory counter and positive ZIP controls alongside the four invalid cases.
- **Shared context** The handoff includes the next role, prior module, task tool results and any failed checks. The controller compares output fingerprints between adjacent preflights. It keeps the existing call allowance and isolated reviewer context.
- **Storage and retention** Task scripts live under the task container's temporary directory. Only previous fingerprints remain in memory for comparison. Existing trajectory and metric retention is unchanged. The new audit and counter expose aggregate counts only. Neither uploads data.
- **Checks** 103 focused tests and 28 subtests passed, including a simulated intake, module, preflight and reviewer sequence. An offline dry run accepted 12 structurally valid synthetic ZIPs and held 48 invalid ones. The old cooling trace recorded four shell requests including three repeats, 16 file read requests and no file write requests. These counts cannot establish a task score.

### 2026-12-28 Role handoffs, draft evidence and batch validation

- **Agents** Atlas Caliper uses one PLE agent with six roles. Intake records the requirements. Drawing and Spreadsheet collect sources and values. Project app handles tool operations. General engineering assembles the answer. Reviewer checks selected evidence in a fresh conversation. Python coordinates the work and verifies the files.
- **Activities** Changed the workspace navigation to Roles and documented each handoff in the private writeup. Added an offline release check, optional batch approval, safer report publication, Docker acceptance tests and workspace recovery tests.
- **Shared context** The competition task record and call budget are unchanged. The local workspace still keeps a separate record per job. The approved batch path binds the project ID, plan and input files to one digest before processing.
- **Storage and retention** Role context and workspace retention are unchanged. The batch command holds the plan in memory and normally removes its private project copy on exit. Operators keep approvals and completed reports under their retention policy. HTML is written first and JSON last. Local trial logs stay outside the repository.
- **Checks** Passed 1,272 Python tests, 91 subtests, 45 browser tests and 12 synthetic Docker cases. Windows used simulated link metadata in five tests. Linux rejected a real symbolic link. The private draft retained the six-role table after reload. The local draft check counted 1,916 words including Markdown and flagged missing full-study evidence. The new single-task Gemma test scored zero. No production deployment or competition submission occurred.

### 2026-12-28 PLE action validation

- **Agents** Intake chooses one initial read, a specialist can recover after malformed output and the reviewer keeps its fresh view. No new agents or credentials were added.
- **Activities** Added an opt-in JSON Schema contract for OpenAI-compatible diagnostics and local validation of every returned field. The general parser rejects duplicate keys and nonfinite values.
- **Shared context** The recovery request carries the existing brief, action history and bounded correction. A successful action enters the usual ledger. Invalid replies cannot issue a write through the compact intake contract.
- **Storage and retention** The study manifest includes the three turn settings and the existing metrics include a structured request count. Task storage and retention are unchanged. The synthetic smoke uses a fictional CSV in memory.
- **Checks** Targeted parser, harness and budget tests passed. A real local Gemma 3 4B request read the fictional survey on the first call, with 610 input tokens, 164 output tokens and zero format errors. This is a smoke check only.

### 2026-12-28 Second-laptop testing and evaluation evidence

- **Agents** The workspace still runs Intake, Drawing, Spreadsheet, General engineering, App and Reviewer in order. One optional Gemma model supplies observations. Python calculates quantities, proposes a copy and evaluates holds. The separate PLE harness routes work dynamically and uses a deterministic preflight verifier.
- **Activities** Added a Windows menu and setup guide for running the sample, selecting Gemma or comparing three synthetic schedules. Added an offline ZIP audit, validated six study configurations and exposed bounded benchmark summaries. The competition run and the customer sample have separate results.
- **Shared context** Workspace role handoffs and the fresh reviewer view are unchanged. The audit gives the harness a brief and synthetic file response. It compares registered paths to the public manifest externally. Each probe starts a new project. The browser sees selected totals and hashes only.
- **Storage and retention** Existing review history and temporary-job behavior are unchanged. The comparison uses temporary directories. uv caches dependencies and LM Studio manages its local weights and logs. Only aggregate evidence under `research/evidence/` travels with the source. Private trial logs and cached tasks stay outside Git until removed by the operator.
- **Checks** A clean Windows copy ran option 3 with local Gemma. All 18 observations were accepted. The original schedule and the breached limit stayed on hold, and the corrected schedule passed. The offline HTML map worked at 360 and 1,440 pixels. Harness `41836f9` passed kit validation and build. Preflight held 48 synthetic failures. Both Gemma competition trials scored zero after three invalid actions each, before file checks. The two-model study has no completed conditions. See the [evaluation record](research/evaluation-41836f9.md) for scope and setup failures.

### 2026-12-28 Live local model validation

- **Agents** One local Gemma 3 4B model assists Intake, Drawing and Spreadsheet with observations. General engineering, App and Reviewer select verified evidence or request more review. Python retains control of quantities, proposed copies and holds.
- **Activities** Added an optional LM Studio launcher, constrained responses, per-role usage, a paired three-case check and an opt-in real-browser test. An early model response misread a valid limit and invented a row value. Limiting the numerical roles to source-backed selections addressed those errors on the test schedules.
- **Shared context** The selected profile receives the brief, bounded evidence and earlier notes except during fresh review. Numerical roles select from recorded checks, changes and summaries. The run reports both attempted calls and accepted observations. PLE routing and task memory are unchanged.
- **Storage and retention** The audit record now includes observation status, selected IDs and available per-role token counts. Existing session and opt-in history limits are unchanged. The comparison uses temporary jobs. Documentation and the browser screenshot contain synthetic evidence only. The local model application controls its own logs.
- **Checks** The final controlled comparison accepted 18 local responses across three assisted runs. Both arms held a wrong row, passed its correction and held a violated cap. The Chromium check verified consent, per-role token totals and downloaded JSON. A fresh launch and shutdown released the model and server. No paid endpoint or PLE evaluation ran.

### 2026-12-28 Interactive agent map

- **Agents** The workspace shows Intake registering sources, Drawing inventorying documents, Spreadsheet extracting rows, General engineering checking values, App preparing copies and Reviewer assessing the remaining findings. The separate PLE diagram explains specialist selection and repair loops.
- **Activities** Added the Agents tab, role details, actual model-call counts, shortcuts from current and historical reports, a storage explanation and a portable synthetic HTML walkthrough.
- **Shared context** The view reads the selected review ID, role events, evidence, proposals, warnings and usage. It adds no model requests or handoffs. Workspace and competition runtime context remain unchanged.
- **Storage and retention** The existing 12-job memory window and opt-in SQLite history with a 100-report limit and seven-day pruning on access are unchanged. The portable HTML and screenshots contain a synthetic example only and stay wherever the operator saves them.
- **Checks** Verified the role diagram, local versus simulated model usage, original and corrected values, mobile layout, PLE view and standalone HTML with external requests blocked. No paid model calls or competition runs were made.

### 2026-12-28 Engineering workspace and traceable corrections

- **Agents** The workspace uses six bounded roles. Intake fingerprints sources, Drawing reads documents, Spreadsheet extracts tables, General engineering verifies quantities, App records and reopens corrected copies, and Reviewer decides whether checks remain on hold. Each can receive a model observation after explicit opt-in. Competition role routing remains unchanged.
- **Activities** Added source uploads, engineering briefs, three examples, live activity, verification, linked rechecks, HTML and JSON reports, CSV corrections, ZIP downloads, local history, model selection, cost estimates and a read-only benchmark dashboard. The original calculator remains available.
- **Shared context** A single per-run record carries the original brief, hashes, selected excerpts, table evidence, checks, issues, change register and timed events. The reviewer omits earlier model narratives. Rechecks match the proposed bytes and brief against the identified parent. A model flag or failed call cannot turn a hold into a pass.
- **Storage and retention** Temporary files normally clear at job completion. Up to 12 recent jobs and proposals remain in server memory. Opt-in SQLite history strips previews, excerpts and proposals, retains up to 100 reports and prunes seven-day-old rows on access. Downloaded files remain with the operator. PLE context and storage are unchanged.
- **Checks** 1,111 Python tests and 63 subtests passed. All 45 Playwright checks passed, including desktop and mobile reviews, downloads, parent links, history and a loopback gateway simulation for consent, role handoffs and cost. Verified the sample CSV in a fresh uv environment. No paid model, new PLE evaluation, deployment or submission ran.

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
