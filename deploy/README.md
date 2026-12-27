# Atlas Caliper customer onboarding

Use this self-hosted edition to check a declared CSV or Excel table and independently recalculate quantities from project files. It runs one job per project. A local HTML report shows differences, units and allowed tolerances. A JSON report supports automation. The optional model prioritizes next steps. An authorized engineer decides whether to issue the work.

This edition is for a controlled customer pilot. Its input is an engineer-approved plan and a read-only project snapshot. It cannot author designs, interpret unlisted requirements, perform CAD review or edit project apps. The PLE agent has broader permissions and belongs in the competition sandbox. Review the [release gates and security responsibilities](../research/production.md) before processing real project data.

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
  review --project /in/project --plan /in/policy/checks.json --out /out/first
printf '%s\n' "$WORK/reports/first/report.html"
```

Use a non-root shell on native Linux so the owner of the two mounted directories can write reports. The image default UID is 10001. On Windows, Docker Desktop can mount a private NTFS directory with its default user.

## Local alternative for trusted sample files

These PowerShell commands run from the repository root with Python 3.12 and uv. Use a fresh working directory for each onboarding exercise.

```powershell
uv venv --python 3.12 .venv-customer
uv pip install --python .venv-customer/Scripts/python.exe --require-hashes -r deploy/requirements.lock
$Python = ".\.venv-customer\Scripts\python.exe"
$Work = Join-Path $HOME "Atlas-Caliper-demo"
& $Python -m deploy init $Work
& $Python -m deploy review --project "$Work/project" --plan "$Work/policy/checks.json" --out "$Work/first"
```

Open `first/report.html` in a browser. The sample has four lengths of 2.5 metres and a saved total of 1,000 cm. The expected status is **Checks complete**. In a disposable copy, change the saved total to 10 and rerun with a fresh output path. The result should be **Review on hold** with a −990 cm difference. Emptying the data row must also hold the package.

## Configure a project

1. The project owner stages a private snapshot and keeps prior issues immutable. Use regular files only. Limit each file to 16 MiB and each job to 48 files. Run under a job supervisor with a wall-clock limit. Restrict access to the project, plan and output separately.
2. A qualified engineer starts from [checks.json](example/policy/checks.json). Store the approval, plan hash, tolerances, issue revision and owner separately from the supplied files. A model or uploaded file must never set these controls. Use relative paths within the snapshot. For an archive use a ZIP path and the exact relative `member`.
3. Declare 1–24 table contracts. CSV uses named `columns` and `min_data_rows`. Workbooks use `sheets`, each with `name`, `columns` and a positive minimum. For example, `{"path":"issued.xlsx","sheets":[{"name":"Schedule","columns":["Item","Load"],"min_data_rows":3}]}`. Use unique headings in the first 50 rows, within 128 columns for Excel. Save recalculated values. The checker does not run macros or implement Excel's full formula engine.
4. Specify 1–12 calculations per job and at most 12 named file inputs each. CSV references have a one-based data row and a column. Excel references use a sheet and cell. JSON inputs use a list of keys. Each reference has a Pint unit. Set the target to a declared table. Choose a physically meaningful tolerance. Acceptance requires an absolute difference at most `atol + rtol × abs(expected)` in target units. Defaults are zero and 0.001. Review exact row locators and check that the evidence is independent.
5. Inspect the outputs with the engineer who owns the decision. Use a fresh output directory on every run. JSON contains sensitive filenames, hashes and calculated values. Protect and expire both outputs according to the customer's retention rules. Validate the project and policy hashes against the approved snapshot. For a frozen deployment record the Git revision and image digest in your job log.

| Exit | Operator action |
| --- | --- |
| 0 | Declared checks passed. Review omitted requirements, drawing transcriptions, safety and design feasibility before sign-off. |
| 1 | Hold the issue. Inspect the indicated contract or calculation, resolve missing data or model availability, and rerun with a new output location. |
| 2 or any other abnormal exit | Treat the run as incomplete. Check permissions, configuration and resource usage. Discard partial results. |

## Optional AI assistance

Default operation requires **no key**. To enable advice, a deployment administrator provisions `ATLAS_ADVISOR_ENABLED=1`, `ATLAS_MODEL_BASE_URL` ending in `/v1` on an approved HTTPS host, `ATLAS_MODEL_NAME` and a scoped `ATLAS_MODEL_KEY` from the customer's secret store. Add `--advise` to `review`. Only use this option in an isolated environment where egress is restricted to the approved gateway. The offline Docker example intentionally has no connectivity. Set a gateway request and spend ceiling before enabling it.

The model receives a fixed checklist and the status, table count and calculation verdicts. It can select two to four predefined steps in one OpenAI-compatible Chat Completions request. All report wording comes from local code. No project files, paths, numbers, prompts from customers or raw model text are included in that exchange beyond the structured diagnostic counts and verdicts. A failed requested advisory leaves the job on hold. Do not use a personal key for a customer. Hugging Face, Kaggle and PLE proxy credentials are unnecessary here.
