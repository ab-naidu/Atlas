# Atlas Caliper engineering workspace

Use a private laptop and trusted examples. This is a local review tool for one operator. It does not run the PLE shell, access Kaggle, or require Hugging Face or OpenAI keys for local checks.

## Start from a source checkout or source ZIP

Extract the entire folder. Open a terminal there. If the project environment is ready, run `python Atlas.py`. Otherwise install [uv](https://docs.astral.sh/uv/) and run the following from the folder containing `Atlas.py`.

```sh
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py
```

For a conventional environment on Windows, run these commands once with Python 3.12 and use the final command on later starts.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe Atlas.py
```

The first installation needs a connection to a package registry. Keep the terminal open. The browser uses a random local URL that must stay private. If a tab fails to open, copy the address from the terminal. Add `--no-browser` to print it without opening a tab. Stop with Ctrl+C. If the old calculator is still open, close that tab and use the new URL from the full checkout.

## First review

1. The built-in CSV runs automatically and locally. Select **P-02** to see the calculation. Three sections of 1.8 m require 540 cm. The saved 54 cm is short by 486 cm. The recomputed total is 23 m and the 25 m cap still passes.
2. **Activity** shows the six sequential roles and model usage. **Evidence** shows the applied checks, source fingerprint and a bounded preview. **Download ZIP** includes an HTML report, machine-readable JSON, results CSV and available proposed CSVs. Protect exports as project data.
3. **Recheck copy** reruns an eligible single-table proposal through local checks in a separate unsaved review. It compares the proposed bytes and original brief before linking the reports. Use **View original review** while the parent is available. Proposals never overwrite sources. A corrected numeric total cannot solve a violated design limit.
4. Try **Examples** for other schedules. Select **New project**, enter a name and brief, then choose files. The first file you add to an example replaces its sample attachment. Select **Run review**. Check the model and retention settings before each run.

## See how the six roles connect

Select **Roles 6** at the top of the workspace or **How the 6 roles work together** below **Run review**. In **History**, open a report and choose **Roles** or use the link in its **Activity** view. Check the project name and short review ID above the diagram. A proposal and its recheck have different IDs.

![Six connected roles with the selected role's calculation and shared record](../../qa/agent-map.png)

Each step shows its state. For example, **No drawings** means the role found no drawing files to inspect. Select any role to see its inputs, what it did, what it passed on and which Python file handled it. **6 of 6 complete** describes workflow progress. The report can still be on hold. **0 model calls** means the local Python workflow handled this review.

The **PLE competition** view shows one agent with six roles. Python selects the role for each turn, using one model and a shared task record. The diagram explains the architecture without running an evaluation. Read [the handoff and context guide](../../DEVELOPMENT.md#how-many-agents-run) for the full comparison.

To share a portable demonstration, generate one HTML file from the built-in pipe example. The script refuses to replace an existing file. The recipient can open the HTML directly in a browser. It contains synthetic evidence only and has no live connection to your reviews.

```sh
python scripts/pack_agent_map.py local-runs/Atlas-Agent-Map-Offline.html
```

## Supported evidence

Choose one to six unique filenames, up to 8 MiB per file and 12 MiB combined. Use simple names starting with a letter, digit or underscore. Maximum 500 combined data rows, 64 columns and eight sheets per workbook. Include a single header row. Use a trusted, values-only export when working with spreadsheet formulas.

| Input | What the workspace can verify |
| --- | --- |
| CSV or XLSX | Quantity per item × whole count in the destination unit, with row identifiers and independent conversion of proposed corrections. Multiple sheets can be inspected. A corrected CSV preserves table data only, without workbook formulas or formatting. |
| PDF | Selectable text on the first eight pages, up to 1,200 characters per page. The report shows up to four excerpts per document. Scans need separate OCR. |
| Text DXF | Entity counts, layers and selected text. |
| IFC STEP | Product inventory and sampled names via IfcOpenShell. |

PDF and drawing evidence requires human review. The tool cannot certify geometry, code compliance or design suitability. Warnings, skipped work and unsupported requests place a review on hold. A passed review covers only declared checks.

Use a brief like “Check the pipe schedule for unit errors. The total length must not exceed 25 m. Propose corrections and verify them.” Write each inclusive limit as a separate complete sentence, with a quantity and a unit. Use at most 16 limits and one unambiguous schedule per constrained quantity. Rows use a relative tolerance of one part in a billion. Inclusive limits use exact arithmetic.

| Quantity | Example headers |
| --- | --- |
| Length | `section,length_m,count,total_cm` |
| Power | `id,power_W,quantity,total_kW` |
| Mass | `item,mass_kg,qty,total_g` |
| Volume | `id,volume_m3,count,total_L` |
| Area | `id,area_m2,count,total_cm2` |
| Energy | `id,energy_Wh,count,total_kWh` |

A source and an issued table can also be separate, for example `id,length_m,count` and `id,total_cm`. Use unique matching identifiers. Only an unambiguous single-row pair can omit them. Expand any check row to inspect its calculation. If the revised file is unavailable, inspect individual changes in **Downloads** and verify an independently edited snapshot. The [verifier](../workspace_checks.py) lists the accepted units and language.

## Context and history

The six roles use one job record. Intake registers the brief and hashes. Drawing and spreadsheet roles extract evidence. General engineering recomputes rows and supported limits. App prepares a change register and reads back safe CSV proposals. Reviewer checks whether the results can be reported without a hold. No role can approve a design. See [DEVELOPMENT.md](../../DEVELOPMENT.md) for the data flow and the separate PLE workflow.

The server holds the last 12 jobs and their proposed files in process memory. Temporary uploads normally disappear at job completion. A crash can leave files in the OS temporary directory. Files chosen in the browser remain selected until replaced, removed or the page closes. Closing the tab leaves the server running.

**Save report locally** writes a separate copy to `local-runs/workspace/history.sqlite3`. Set `ATLAS_WORKSPACE_DIR` before startup to choose a private local directory. History retains the last 100 saved reports, purging entries seven days old on the next archive access. There is no background deletion timer. This is an unencrypted local database. Keep it out of cloud sync and Git. Saved records omit raw file bytes, preview rows, document excerpts and downloadable proposals. The brief, hashes, file and column names, row labels, calculations, findings and model notes can still be sensitive. Downloaded archives include current evidence previews and remain on disk until you remove them. A fresh run never reads another report as model memory.

## Optional model assistance

### Local Gemma

Use a private workstation with LM Studio open, `lms` in PATH and `google/gemma-3-4b` already installed. Check the installed model with `lms ls`. From the project Python environment, run the following command.

```powershell
python Atlas.py --lm-studio
```

Atlas looks for the installed weights. On a fresh session it loads one model with an 8,192-token context and one prediction at a time, then starts a loopback server on the configured LM Studio port. Allow time for startup. The launch option uses the alias `atlas-caliper-gemma` and ignores externally configured model profiles. It downloads no weights and requires no provider key. If a server is already active, Atlas will only reuse the matching loaded alias. It leaves existing sessions alone. If you control an existing server and want to reuse it, load the installed model there with `lms load google/gemma-3-4b --identifier atlas-caliper-gemma --context-length 8192 --parallel 1`. Ensure that server is private and accessible on loopback.

The default automatic example still runs without a model. Choose **Gemma 3 4B · Local AI** under **Review mode**, authorize the selected evidence and select **Run review**. Open **Roles** to see how many calls returned accepted notes. **Activity** includes per-role input and output tokens. **Download ZIP** includes audit JSON with the selected finding IDs. Closing the browser leaves Atlas running. Press Ctrl+C in the terminal for a normal shutdown. Atlas attempts to stop only the server and model it started. If interrupted during startup or forcibly terminated, check `lms ps` and `lms server status`.

Local Gemma produces short observations for Intake, Drawing and Spreadsheet. Check these against the originals. For General engineering, App and Reviewer it selects a verified finding ID, a summary, or an additional human review request. Atlas renders the quantities from the verifier. A selected finding can still omit other relevant findings, so inspect the entire report. An invalid response stops further model calls and leaves the job on hold. The Python checks continue. Local model logs may have their own retention. See the [three-case comparison](../../qa/local-gemma.md).

### Other configured gateways

Only the workspace operator configures a gateway. Local checks remain the default. Use a private process environment. Never put keys in the source tree or browser. Here is a zero-price example for an already running local Chat Completions compatible service. Change the model name and port to match your own server.

```powershell
$env:ATLAS_WORKSPACE_AI = '1'
$env:ATLAS_MODEL_BASE_URL = 'http://127.0.0.1:8000/v1'
$env:ATLAS_WORKSPACE_MODELS = '[{"name":"local-model","input_usd":0,"output_usd":0}]'
$env:ATLAS_RUN_LIMIT_USD = '0'
python Atlas.py
```

For a remote service use an approved HTTPS base ending in `/v1`. Supply `ATLAS_MODEL_KEY` through your environment or secret manager, set positive input and output prices in USD per million tokens for each model, and set an approved dollar estimate per run. Up to eight models can share one base URL. The workspace reads no project `.env` automatically. A malformed configuration leaves only local checks available.

Select a model and consent before each assisted review. The gateway receives the brief and role-specific evidence including names, previews, excerpts and findings. Earlier observations accompany later roles except the reviewer. The gateway must support `/chat/completions`, `max_tokens`, standard usage counts and a JSON note and flag. There is at most one request per role. The preflight estimate reserves 12,288 input and 400 output tokens per next call at the configured rates. Incomplete usage or malformed replies stop model requests and hold the review. Provider-side limits remain necessary. The operator must approve data retention and access terms before any customer content leaves the machine.

## Benchmarks

Open **Did the agent write and run code?** to compare the four later local Gemma runs. A write request may only save a temporary Python file. Check the script exit counts, then the saved-file checks, then the task score. All rows concern one cooling task. The **Offline ZIP checks** panel reports synthetic file tests on cached briefs separately. These tests cannot produce a competition score.

**Benchmarks** reads the public [pilot report](../../research/cooling-pilot.md) and recognized aggregate evidence if locally available. A clean checkout can show fewer runs than the research machine. To load exported study results, set `ATLAS_STUDY_REPORTS` to the absolute directory containing matching `conditions.csv` and `tasks.csv` before starting. See [study guide](../../research/README.md). The dashboard does not start evaluations, spend money, submit an entry or turn a single-task diagnostic into a development-set score.
