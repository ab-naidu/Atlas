# Atlas Caliper

## PLE competition candidate

We froze the Python harness at [729e278](https://github.com/ab-naidu/Atlas/commit/729e278351c1439a036cae7480acb125489ef599). In [submission.yaml](submission.yaml) we select Gemini 4 Neon for evaluation. We keep the local study's verified mode, eight calls per task, structured text turns and 1,200 output tokens per call. The sponsored model has no measured score here.

We generated [the retained outputs](artifacts/manifest.json) with local Gemma 3 4B. Gemma also judged rubric items. We used cached Docker images with a modified staging procedure for the continuation. The official kit recognizes 10 usable tasks. Fourteen folders lack a gradable output and five tasks are absent. Both groups count as zero in artifact grading. We left out two unmeasured solar tasks, three tasks whose captures included application data and all optional conversation traces. The kit generated the manifest. We preserved every retained graded file byte for byte.

Our [research report](https://github.com/ab-naidu/Atlas/blob/0fa69debc441c8bc391905b2df677b21c3da309b/README.md) compares 25 tasks graded for both local workers. We kept recovery diagnostics separate. The report and post-study fixes on the research branch have a different revision from this candidate. The study measures local rubric credit. It cannot establish production readiness or sponsored performance.

Atlas Caliper checks engineering deliverables against a project brief and the numbers in source files. The local engineering workspace, batch verifier and PLE competition harness have different permissions.

| I want to | Start here |
| --- | --- |
| Test on a second laptop | [Fresh setup, local Gemma and expected results](START-HERE.md) · Windows users can open **Start Atlas.cmd** after installing uv |
| Try a review without keys or project files | [Engineering workspace](#try-the-interface) |
| Use my own schedules, configure an approved model or understand report retention | [Workspace guide](deploy/workspace/README.md) |
| See all six roles and how they connect | [Agent map](qa/agent-map.png) · [Roles and handoffs](KT.md#how-many-agents-run) · [Storage](KT.md#what-survives-over-time) |
| Try the self-hosted review tool on a sample project | [Customer onboarding](deploy/README.md) · [Deployment and risk review](research/production.md) |
| Validate a batch deployment | [Run the Docker acceptance checks](deploy/README.md#verify-a-frozen-batch-image) · [Verify the approved input fingerprint](deploy/README.md#bind-a-batch-job-to-an-approved-snapshot) |
| Reproduce the PLE research or evaluate the agent | [Study guide](research/README.md) · [Competition audit](research/competition-audit.md) · [Research writeup](https://github.com/ab-naidu/Atlas/blob/0fa69debc441c8bc391905b2df677b21c3da309b/research/writeup.md) |
| Run browser QA or inspect a local preview | [Playwright guide](qa/README.md) |

## Try the interface

From the repository root, start the workspace. Use the new private address each time. Keep the terminal open while reviewing files. Stop with Ctrl+C.

```sh
python Atlas.py
```

For a fresh checkout without the review dependencies, use [uv](https://docs.astral.sh/uv/). First use can download Python and the dependencies.

```sh
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py
```

1. Open **Findings**. Row P-02 lists 54 cm. Three 1.8 m sections require 540 cm. The entire schedule totals 23 m, within the 25 m limit.
2. Select **Roles 6** in the top navigation. Choose **General engineering** to see the 54 cm discrepancy. Select **App & corrections**, then **Reviewer** to follow the proposed change through the shared record. Toggle **PLE competition** to see how the research harness chooses specialists and repeats checks.
3. Return to **Review** and inspect **Activity** for the events and **Evidence** for rows and fingerprints. Select **Download ZIP** to keep the report, audit JSON, check table and verified proposal.
4. Select **Recheck copy** to run all five checks on the proposed CSV. Use **View original review** to trace the correction. Try **Examples** for power and mass or **New project** for a trusted file.

Local checks require no keys. Use synthetic or trusted files on a private machine. Schedule verification supports CSV and XLSX plus explicit numeric limits in the brief. PDF text and DXF/IFC inventories need manual interpretation. Optional model observations require server configuration and consent per run. See [limits, model settings and privacy](deploy/workspace/README.md). A qualified engineer must review results.

### Try all six roles with local AI

With LM Studio, its `lms` CLI and `google/gemma-3-4b` already installed, launch from the project environment.

```powershell
python Atlas.py --lm-studio
```

Select **Gemma 3 4B · Local AI** under **Review mode**, consent to the review and click **Run review**. Open **Roles** or **Activity** to inspect accepted observations, selected findings and token counts. The first automatic example still uses Python only. This launch option uses no cloud API key. [Setup and limits](deploy/workspace/README.md#local-gemma) · [Measured synthetic comparison](qa/local-gemma.md)

![Atlas engineering workspace showing the P-02 discrepancy, checked length limit and recheck action](qa/workspace-preview.png)

The original three-number calculator is available through **Workspace help** or `python -m deploy web`. The separate legacy interactive ZIP contains that calculator only. [Calculator walkthrough](deploy/ui/START-HERE.md) · [Calculator packaging](scripts/pack_web.py)

## Try a calculation locally

For a first run, use `python deploy/start.py` in the extracted **offline customer bundle** with Python 3.10+ and a running local Docker engine for Linux containers. The source checkout has no bundled image. From source with uv, use the command below. Both paths produce a clickable local page and two reports using synthetic data. One passes and one catches a 990 cm error.

```sh
uv run --python 3.12 --with-requirements deploy/requirements.lock python -m deploy demo
```

See [customer onboarding](deploy/README.md) for isolated deployment, project setup and comparing revisions. Use synthetic data until the customer has completed the [pilot controls](research/production.md).

Use Python 3.12 and uv from the repository root. These commands check the synthetic sample with no model, credentials or customer data. Dependencies download on first use. Each report needs a new directory.

```sh
uv run --python 3.12 --with-requirements deploy/requirements.lock python -m deploy init local-runs/sample
uv run --python 3.12 --with-requirements deploy/requirements.lock python -m deploy review --project local-runs/sample/project --plan local-runs/sample/policy/checks.json --out local-runs/review-01
```

Open `local-runs/review-01/report.html`. The sample checks whether four 2.5 metre segments total 1,000 cm. Replace the saved result in your copy of `issued.csv` with 10, then repeat the second command with `--out local-runs/review-02`. The review should show a −990 cm difference and exit 1. Human approval remains necessary for every job.

The customer image includes a table and quantity verifier and an optional, tightly scoped checklist assistant. Use the [isolated Docker instructions](deploy/README.md) for staging. Keep the competition server away from production networks and project credentials. It has a shell and app-write access inside its task environment.

## Competition research

Open **Benchmarks** to compare [local authoring runs](research/evidence/gemma-authoring.json) on one cooling task and the [offline ZIP controls](research/evidence/747b74d-audit.json) on 29 cached briefs. A temporary file write, a successful script and a verified deliverable are three separate milestones. The [study guide](research/README.md) explains how to reproduce the comparison.

The [original cooling pilot](research/cooling-pilot.md) received **0.000 on one public task**. The ZIP had eight files and three workbooks. The verifier found no gradable sheet data. The revised policy has no measured gain yet. See the partial development artifact coverage above.

![Atlas Caliper architecture](research/figures/architecture.png)

**Atlas Caliper is one agent with six roles.** Python routes one model through the roles a task needs. Intake records the brief and requested paths. Spreadsheet, drawing, app and general workers can hand off to one another. A reviewer receives a fresh conversation with source notes, observed evidence and the candidate conclusion. A deterministic Python verifier checks the declared files before review. It can reject missing columns inside a ZIP, flag stale caches in supported formulas, or compare a saved value with a separate calculation using Pint. PDF regions, text DXF inventories and IFC bounding boxes provide drawing evidence. Bounding boxes screen for possible overlaps. Detailed geometric and regulatory interpretation still requires additional work.

This competition configuration caps the agent at eight requests. The fallback without an explicit cap is 64 requests. Verified mode reserves three at caps of six or more and two at caps of four or five. Provider-reported usage above the token threshold stops subsequent requests. A provider or gateway must enforce any monetary ceiling. The reviewer uses the same model and can share its mistakes.

### Check quantities from the brief

In verified mode, [intake](brief_intake.py) reads the original instruction before the first model request. For a supported two-column takeoff it records the requested file, identifiers, counts, individual quantities, units and exact source phrases. The model can add checks. It cannot edit the original quantities. An example instruction follows.

> Write /project/route.csv with exactly the header Mark,Total_cm and one row per mark in order. R1 has 3 pieces each 2.5 m. R2 has 2 pieces each 50 mm. Convert total lengths to cm.

The [table reader](brief_table.py) reopens the saved bytes and checks that R1 has 750 cm and R2 has 10 cm. Swapping these values leaves the grand total unchanged and still fails verification. To exercise the failure and repair offline in an environment with the project dependencies installed, run the following from the repository root.

```sh
python -m unittest discover -s tests -p test_automatic_intake.py -v
```

This handles a single explicit path under the task working directory, a CSV or a named Excel sheet, and up to 64 rows of count times quantity. It supports selected length, mass, power and flow units and requires literal numeric totals. A recognized table with unresolved source requirements is held for human review. Other instructions continue through ordinary intake. In the run metrics, `brief_table_rows` counts registered rows and `brief_table_status` reports this check separately from general file validation. A pass covers only the declared table. The customer review CLI still requires an independently approved plan.

### Check a repeated ZIP layout

An [explicit ZIP destination](archive_destination.py) can be checked independently of a repeated layout. In verified mode the worker keeps a single, unambiguous instruction to deliver the ZIP at a named absolute path within the task working directory. A matching project directory anchors a relative appendix. Conflicting destinations and paths outside the working directory require explicit inspection. Atlas never silently moves the relative appendix to a different directory in those cases.

`archive_target_status` records the location and integrity check. A verified ZIP can still omit required deliverables. Use `brief_package_status` for the member schema and separate arithmetic or engineering checks for its contents. A partial inspection cannot establish ZIP integrity. See the [destination and handoff examples](tests/test_archive_workflow.py).

When the brief lists an explicit set of instances, filename templates and a Markdown workbook schema, [archive intake](archive_intake.py) records the member list and source lines before the first model call. It checks named keys in column A against saved values in B, including explicit numeric and token requirements. For a table requiring numeric values throughout, the verifier checks every populated row, including rows beyond the stated minimum. `brief_package_status` and `brief_package_members` report coverage. Unsupported layouts continue through ordinary intake.

The [worked example](tests/test_package_workflow.py) shows a late error in the second workbook blocking review until repaired. Passing this check confirms the recognized layout and value types. Physical calculations, agreement across files, scenario coverage and the design itself require separate checks.

### Verify annual energy

For a repeated workbook layout, Atlas can lock two independent arithmetic checks before drafting.

* [Interval energy](energy_intake.py) requires an explicit power sum, an exact total duration in hours, a sum of power times hours, a named destination and an exact comparison rule. The [reader](scenario_table.py) locates the table header, checks each populated row and compares the integrated kWh with a saved cell or a unique key in columns A and B.
* [Component energy](energy_balance.py) requires a stated component count and relative tolerance plus one unambiguous group of kWh keys. The absolute difference may be at most the stated fraction of the absolute reported total. A zero total requires exact agreement.

Check `energy_checks` and `energy_status` separately from the package result. A component sum alone cannot verify the operating hours, power model or source measurements. A recognized but unresolved exact equation requires human review. Unsupported phrasing may leave the check unmatched. See the [failure and repair examples](tests/test_intake_energy.py).

### Compare alternatives and verify saved limits

The verified worker can use [rank_options](feasible_options.py) to compare complete alternatives under cited upper and lower bounds. An infeasible alternative cannot win on cost. A tie returns the tied IDs and leaves the choice open. The worker must establish the governing document revision, effective date and scope for each limit. Compare each asset separately when allocations cannot be pooled.

For a spreadsheet, include `saved` to register those same bounds before writing the file. Atlas reopens the declared XLSX or ZIP member during preflight. A missing or duplicate key, an unsupported conversion or a violated limit holds the result for repair. The [reader](resource_limits.py) reports signed margins in the bound units. Negative margins indicate violations. An annual allocation requires an annual unit on both sides. Gallons are US liquid gallons. Use `verify_design` with kind `resource_limits` for a check without ranking.

```json
{
  "tool": "rank_options",
  "source": "Design brief section 2",
  "objective": "annual_cost",
  "direction": "min",
  "constraints": [
    {"name": "withdrawal", "op": "<=", "bound": 9000, "source": "Permit revision B section 3"}
  ],
  "options": [
    {"id": "A", "values": {"annual_cost": 170, "withdrawal": 9400}},
    {"id": "B", "values": {"annual_cost": 180, "withdrawal": 8500}}
  ],
  "saved": {
    "id": "permit", "path": "/work/design.zip", "member": "report.xlsx",
    "fields": {
      "withdrawal": {"sheet": "Meter", "key": "Annual", "unit": "kgal/year", "bound_unit": "gal/year"}
    }
  }
}
```

In this example B meets the limit. A workbook reporting 8.5 thousand gallons per year leaves 500 gallons per year of headroom. Ranking alone is advisory. Only mapped constraints are rechecked on disk. The author and reviewer must still verify source applicability, model inputs, the chosen alternative and its objective. Use [the integration tests](tests/test_feasibility_flow.py) to reproduce rejection and repair. Inspect `rankings`, `options_rejected`, `options_incomplete`, `resource_limits` and `resource_status` in the run log. An inactive check provides no evidence of compliance.

#### Check permit limits against the original brief

In verified mode, add `"brief_limits":{"asset":"West"}` to a saved ranking for a brief with simple standalone lines such as `Current permit: West volume <= 9,000 gal/year.` and `West power >= 20 kW.` Each constraint needs its complete original line in `source`, its exact `unit`, the correct numeric bound and direction, and a corresponding saved field. [The reader](brief_limits.py) checks the active set and records line numbers. An unresolved citation for a registered ID holds completion until corrected. Check [the working examples](tests/test_feasibility_flow.py) before using this feature. It is opt-in and limited to the supported line grammar. Attachments, conditional rules, natural language scope and the design assumptions still need review.

### Verify deferred operating costs

For a constant annual rate, use `reconcile` with `method` set to `uniform_series_factor` in place of `formula`. Compare the saved dimensionless factor with a [year-by-year calculation](present_worth.py). The five inputs are `first_year`, `last_year`, `nominal_growth`, `inflation` and `real_discount`. Each input needs a file reference or a cited value. Use dimensionless year indexes and specify rates as dimensionless fractions or percentages. Year zero is the price base. For two years of construction followed by three service years, include payments in years 3, 4 and 5. Both escalation and discounting run from year zero.

The method assumes end-of-year payments and the same annual quantity measured at base-date prices. Changing rates, dated price indices and replacement or salvage costs require separate calculations. Review the period, price basis and quantities independently.

## Run tests

```sh
uv run --python 3.12 --with-requirements requirements.txt --with pytest --with pyyaml --with matplotlib python -m pytest -q tests research/test_study.py
```

The suite uses synthetic files, a scripted endpoint and a local WebSocket. For browser tests, install the customer dependencies into a local Python environment and follow the [Playwright instructions](qa/README.md). The browser tests exercise generated customer reports and the offline writeup preview across Chromium, Firefox and WebKit at two widths.

## Configure private credentials

[atlas.env.example](atlas.env.example) is an empty template. On a new Linux or WSL laptop, create a private copy **outside** the repository. In Bash, run the following once. It preserves an existing file.

```bash
( set -C; umask 077; cat atlas.env.example > "$HOME/atlas.env" )
```

Uncomment and fill only required variables in that private file. Pass it as `--env-file "$HOME/atlas.env"` to the evaluator. Existing installations can keep using `$HOME/fieldcheck.env`. Do not put credentials in the manifest, source, logs or writeup.

| Use | Required access |
| --- | --- |
| Offline verification and QA | No API keys. The optional customer advisor has separate [gateway settings](deploy/README.md#optional-ai-assistance). |
| Public development tasks | Approved [Hugging Face dataset](https://huggingface.co/datasets/google/physical-engineerings-last-exam) access plus a [read token](https://huggingface.co/settings/tokens) as `HF_TOKEN` or an authenticated local Hugging Face session. |
| Local OpenAI experiment | `OPENAI_API_KEY` for `openai/<model>`. A supported local OpenAI-compatible server can use `MODEL_API_KEY` and an explicit model base URL. |
| Local sponsored-model experiment | `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` for a configured gateway. The official Vertex AI option also needs Google Cloud application default credentials, project access and billing on the proxy host. |
| Judged development tasks | For an explicit OpenAI-compatible judge set `JUDGE_BASE_URL`, `JUDGE_API_KEY` and `JUDGE_MODEL`. Record the exact judge across conditions. Check the [fallback rules](https://github.com/google-research/ple/blob/main/eval/README.md). |
| Hosted competition | The organizer injects model settings. Keep the entry free of personal keys. |

The [study guide](research/README.md) uses a clean Linux checkout of the [official kit](https://github.com/google-research/ple) at `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`. It explains how to prepare six comparisons without starting paid inference and export a selected run. The manifest provisionally targets `google-cloud/gemini-4-neon`. [Model configuration](https://github.com/google-research/ple/blob/main/docs/models.md)

Atlas Caliper and the upstream [Google PLE protocol bridge](https://github.com/google-research/ple/blob/main/docs/protocol.md) use the Apache License 2.0. The bridge retains its upstream notice.
