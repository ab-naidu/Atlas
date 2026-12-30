# Atlas Caliper customer onboarding

## Engineering workspace in the source checkout

Run `python Atlas.py` from the repository root to try an example, review trusted schedules and download a corrected CSV. See the [workspace guide](workspace/README.md) for a fresh installation, accepted file formats, model consent, report history and limitations. The workspace is a local single-user trial. It is separate from the batch image and standalone calculator described below.

## Batch verifier

Use this self-hosted edition to check a declared CSV or Excel table and independently recalculate quantities from project files. It runs one job per project. A local HTML report shows differences, units and allowed tolerances. A JSON report supports automation. The optional model prioritizes next steps. An authorized engineer decides whether to issue the work.

This edition is for a controlled customer pilot. Its input is an engineer-approved plan and a read-only project snapshot. It cannot author designs, interpret unlisted requirements, perform CAD review or edit project apps. The PLE agent has broader permissions and belongs in the competition sandbox. Review the [release gates and security responsibilities](../research/production.md) before processing real project data.

## Interactive browser sample

Start here when sharing a demo. Extract the interactive ZIP and run `python Atlas.py` using Python 3.11 or 3.12. From a source checkout, use `uv run --python 3.12 --with-requirements deploy/requirements.lock python -m deploy web`. The standalone ZIP bundles the Python dependencies. Only the source command may need to download them. See [the walkthrough](ui/START-HERE.md).

The web command binds a temporary loopback address. Only synthetic length, count and issued total are accepted. No customer files or model credentials are needed. Keep the address private. Use `--no-browser` to print the local address instead of opening a browser. Ctrl+C stops the server. The optional browser download holds one synthetic example. For revision comparisons use full CLI review reports.

## Static reports in the Docker bundle

Extract the entire offline bundle to a private folder. Install Python 3.10 or later and start a local Docker engine with Linux amd64 support. Open a terminal in the extracted folder and run the following.

```sh
python deploy/start.py
```

The launcher verifies the bundled archive against its manifest, loads the local image if needed, and runs with networking disabled. Use a trusted distribution channel and verify the ZIP digest separately. Anyone able to replace the bundle can also replace the manifest. A source checkout omits the large image files. With uv and Python dependencies available from cache or PyPI, the equivalent from source is `uv run --python 3.12 --with-requirements deploy/requirements.lock python -m deploy demo`.

Open the printed `index.html`. The two examples use four lengths of 2.5 m. The first saves the correct 1,000 cm. The second saves 10 cm and should be on hold. Follow both links and inspect the source fingerprints. The sample needs no accounts, API keys or uploaded files. Rerunning creates a fresh folder under `~/Atlas-Caliper-demo`. Use `--out PARENT` to choose another location.

## Compare two reviews

For a project over time, add `--project-id site_42` to each `review` command. Choose a non-secret label with 1–64 ASCII letters, digits, hyphens or underscores, starting with a letter or digit. Keep the approved plan byte-identical and store each run in a new private folder. Compare only two reports the operator is authorized to read. From the repository root with the customer dependencies installed, substitute the directory containing the demo index for RUN.

```sh
python -m deploy compare --before "RUN/bad/report.json" --after "RUN/good/report.json"
```

The order is your choice. This example illustrates a repair. Expect one changed file and calculation 1 moving from mismatch to pass. Exit 0 means the second report checked, 1 means hold, and 2 means the reports could not be compared. The comparison lists changed verdicts, so two different saved numbers can both pass without a verdict change. Inspect both JSON files for numerical differences.

The command reads only the supplied files. It requires completed v1 reports, matching labels, plan digests, referenced filenames and check counts. A new plan starts a new series. There is no automatic search or expiry. The label does not grant access or prove provenance. Keep private reports in a protected project store, verify signatures separately and enforce retention there.

## First review in Docker

Use Docker with Linux containers. From the Atlas repository root, run these commands in Bash or WSL. The first build needs access to the official Python image and PyPI. The review runs offline. Use a new private working directory. Choose an unprivileged UID with access to the mounted files.

```bash
docker build -t atlas-caliper:review -f deploy/Dockerfile .
umask 077
WORK=$(mktemp -d)
mkdir "$WORK/reports"
flags=(--rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges
       --memory 1g --cpus 1 --pids-limit 64 --tmpfs /tmp:rw,noexec,nosuid,size=192m)
if [ "$(id -u)" != 0 ]; then flags+=(--user "$(id -u):$(id -g)"); fi
docker run "${flags[@]}" --mount "type=bind,source=$WORK,target=/out" \
  atlas-caliper:review init /out/sample
docker run "${flags[@]}" --mount "type=bind,source=$WORK/sample,target=/in,readonly" \
  --mount "type=bind,source=$WORK/reports,target=/out" atlas-caliper:review \
  review --project /in/project --plan /in/policy/checks.json --out /out/first --local-demo
printf '%s\n' "$WORK/reports/first/report.html"
```

Use a non-root shell on native Linux so the owner of the two mounted directories can write reports. The image default UID is 10001. On Windows, Docker Desktop can mount a private NTFS directory with its default user. This first review is an unapproved, offline sample. Its JSON has `approval_mode: local_demo` and its HTML says it is a local demo. Do not use this path for a customer batch.

## Verify a frozen batch image

Run the following in an unprivileged Linux or WSL shell in a clean checkout. The build needs registry access. The tests run the resulting image by ID on synthetic data with no model credentials, no network, a read-only root, CPU and memory limits, and a private scratch area. They check isolation, file integrity, numerical outcomes, retries, a model outage and recovery. A nonzero exit blocks promotion.

```bash
set -eu
umask 077
RUN=$(mktemp -d)
docker build --iidfile "$RUN/image.id" -f deploy/Dockerfile .
IMAGE=$(cat "$RUN/image.id")
python3 scripts/check_batch.py "$IMAGE" > "$RUN/acceptance.json"
cat "$RUN/acceptance.json"
```

Keep the image ID and acceptance record together. Rebuild after any code or dependency change and rerun the check. The [pull request workflow](../.github/workflows/batch.yml) repeats this test. Passing this test validates the synthetic batch cases only.

## Bind a batch job to an approved snapshot

An independent reviewer should verify the source revision, scope, plan and expected quantity before approving its fingerprint. In that trusted context, compute the fingerprint over the **same bytes** that will be staged for the job. Use a non-sensitive project ID.

```sh
python -m deploy fingerprint --project sample/project --plan sample/policy/checks.json --project-id Plant-11
```

Keep that lowercase SHA-256 in a separately access-controlled approval record. The record needs its own identity, authorization and audit controls. A digest alone proves no person's identity. Never calculate a fresh expected value inside the job from the files being reviewed.

The production batch `review` route refuses to start unless the operator supplies both `--project-id` and `--approved-digest`. It rejects `--local-demo` combined with a digest or model advice. The gate runs before project file reads and output creation. To run the approved example, use `IMAGE` from the verified build and `WORK` and `flags` from the first Docker review. Supply `APPROVED_DIGEST` through the trusted job configuration. The example writes to a new output directory.

```bash
docker run "${flags[@]}" --pull never \
  --mount "type=bind,source=$WORK/sample,target=/in,readonly" \
  --mount "type=bind,source=$WORK/reports,target=/out" "$IMAGE" \
  review --project /in/project --plan /in/policy/checks.json \
  --project-id Plant-11 --approved-digest "${APPROVED_DIGEST:?Missing approved fingerprint}" \
  --out /out/bound-review
```

Bound review captures a temporary copy and checks the entire inventory before parsing project data or requesting advice. A completed or held bound report records `approval_mode: approved_batch`; verify its `approved_digest` against the independent approval record. The fingerprint covers the case-sensitive ID, plan hash and file hashes keyed by relative path. The project may have 1–48 nonempty regular files, up to 16 MiB each and 64 MiB combined, eight nested directories and 128 total entries. The separate plan is limited to 64 KiB. Linked files and directories are rejected. Keep the mounts immutable and use a private output directory for each run.

Exit 0 means the declared checks passed and human review is still required. Exit 1 indicates a hold, including a changed input or plan. Exit 2 indicates a setup or publication error. Treat any other exit, timeout or missing `report.json` as an incomplete job. Atlas publishes HTML first and the complete JSON last. Before accepting results, match `approved_digest`, `approved_files` and the project ID against the approval record. Recover by retrying the trusted image and original approved snapshot into a new directory. Preserve the failed run under the operator's retention policy.

## Local alternative for trusted sample files

These PowerShell commands run from the repository root with Python 3.12 and uv. Use a fresh working directory for each onboarding exercise.

```powershell
uv venv --python 3.12 .venv-customer
uv pip install --python .venv-customer/Scripts/python.exe --require-hashes -r deploy/requirements.lock
$Python = ".\.venv-customer\Scripts\python.exe"
$Work = Join-Path $HOME "Atlas-Caliper-demo"
& $Python -m deploy init $Work
& $Python -m deploy review --project "$Work/project" --plan "$Work/policy/checks.json" --out "$Work/first" --local-demo
```

Open `first/report.html` in a browser. The sample has four lengths of 2.5 metres and a saved total of 1,000 cm. The expected status is **Checks complete**. In a disposable copy, change the saved total to 10 and rerun with a fresh output path. The result should be **Review on hold** with a −990 cm difference. Emptying the data row must also hold the package.

## Configure a project

1. The project owner stages a private snapshot and keeps prior issues immutable. Use regular files only. Limit each file to 16 MiB and each job to 48 files. Run under a job supervisor with a wall-clock limit. Restrict access to the project, plan and output separately.
2. A qualified engineer starts from [checks.json](example/policy/checks.json). Store the approval, plan hash, tolerances, issue revision and owner separately from the supplied files. A model or uploaded file must never set these controls. Use relative paths within the snapshot. For an archive use a ZIP path and the exact relative `member`.
3. Declare 1–24 table contracts. CSV uses named `columns` and `min_data_rows`. Workbooks use `sheets`, each with `name`, `columns` and a positive minimum. For example, `{"path":"issued.xlsx","sheets":[{"name":"Schedule","columns":["Item","Load"],"min_data_rows":3}]}`. Use unique headings in the first 50 rows, within 128 columns for Excel. Save recalculated values. The checker does not run macros or implement Excel's full formula engine.
4. Specify 1–12 calculations per job and at most 12 named file inputs each. CSV references have a one-based data row and a column. Excel references use a sheet and cell. JSON inputs use a list of keys. Each reference has a Pint unit. Set the target to a declared table. Choose a physically meaningful tolerance. Acceptance requires an absolute difference at most `atol + rtol × abs(expected)` in target units. Defaults are zero and 0.001. Review exact row locators and check that the evidence is independent.
5. Inspect the outputs with the engineer who owns the decision. Use a fresh output directory on every run. JSON contains sensitive filenames, hashes and calculated values. Protect and expire both outputs according to the customer's retention rules. Validate the project and policy hashes against the approved snapshot. For a frozen deployment record the Git revision and image digest in your job log.

For CSV calculations, put unique headings in the first row and use integer data row numbers from 1 to 10,000. Each target column must be declared. Each input must come from a file and cannot point to the target cell. Review inputs for copies or shared upstream errors. Duplicate plan keys are rejected. The packaged `uniform_series_factor` method expects file references for first year, last year, nominal growth, inflation and real discount. See [the example test](../tests/test_deployment.py) for the exact field names.

| Exit | Operator action |
| --- | --- |
| 0 | Declared checks passed. Review omitted requirements, drawing transcriptions, safety and design feasibility before sign-off. |
| 1 | Hold the issue. Inspect the indicated contract or calculation, resolve missing data or model availability, and rerun with a new output location. |
| 2 or any other abnormal exit | Treat the run as incomplete. Check permissions, configuration and resource usage. Discard partial results. |

## Optional AI assistance

Default operation requires **no key**. To enable advice, a deployment administrator provisions `ATLAS_ADVISOR_ENABLED=1`, `ATLAS_MODEL_BASE_URL` ending in `/v1` on an approved HTTPS host, `ATLAS_MODEL_NAME` and a scoped `ATLAS_MODEL_KEY` from the customer's secret store. Add `--advise` to `review`. Only use this option in an isolated environment where egress is restricted to the approved gateway. The offline Docker example intentionally has no connectivity. Set a gateway request and spend ceiling before enabling it.

The model receives a fixed checklist and the status, table count and calculation verdicts. It can select two to four predefined steps in one OpenAI-compatible Chat Completions request. All report wording comes from local code. No project files, paths, numbers, prompts from customers or raw model text are included in that exchange beyond the structured diagnostic counts and verdicts. A failed requested advisory leaves the job on hold. Do not use a personal key for a customer. Hugging Face, Kaggle and PLE proxy credentials are unnecessary here.
