Development SHA · `git rev-parse HEAD` · [Atlas repository](https://github.com/ab-naidu/Atlas)

# Atlas Caliper — Can Engineers Use What the Agent Delivers?

*One agent, six roles and two local models. Atlas checks the format, data and units in saved engineering files before review.*

**10 of 14 positive local grades involved an invalid Word document. On the spillway task, Gemma scored 0.919 and Qwen scored 1.000. Both saved plain text as `.docx`.** We confirmed that the 1,832-byte Gemma file and the 2,370-byte Qwen file matched the grader’s copies byte for byte.

We assessed file structure separately from rubric credit. We left the other four positive grades unclassified for format.

## What the memo score could not establish

In a separate Physical-Engineering’s Last Exam (PLE) diagnostic, Gemma 3 4B drafted `fire-test-validation-memo` and served as the local rubric judge (`JUDGE_MODEL=atlas-ple-gemma`). The evaluator recorded **0.302885**. Another judge might score the same memo differently.

All 2,109 bytes of the `.docx` were printable UTF-8 text. Word requires an [Open XML package](https://learn.microsoft.com/en-us/office/open-xml/word/structure-of-a-wordprocessingml-document). The export and both verifier copies matched byte for byte. None was a ZIP.

![Memo diagnostic showing one Intake call, two Drawing calls, five Spreadsheet calls and no verified repair](figures/memo-diagnostic.png)

**Spreadsheet used 5 of 8 calls**, Drawing two and Intake one. Two preflights reported ZIP errors and requested repairs. The worker used all three calls reserved for review and repair, leaving Reviewer zero turns. The totals cannot identify the role on each retry. No changed file was rechecked. The run took 161 seconds and used 36,940 input and 5,161 output tokens. [Diagnostic evidence](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-memo.json)

## What would an engineer need to sign off?

In the earlier [public cooling task](https://arxiv.org/html/2610.30537v2#S1), `heat-rejection-life-cycle-cost`, **the agent delivered eight files and scored 0.000 out of 1.000.** All three workbooks opened. The official verifier found no usable sheet data for either site.

Which cooling equipment, pumps and pipes meet the required duty at the lowest 25-year cost? An undersized pump looks cheap if it moves too little water. We compared Atlas with four checks a licensed mechanical engineer would make.

**1. Establish operating conditions.** Record each site’s heat load, allowed flow, entering and leaving water temperatures, units and sources. Compare [evaporative cooling tower ratings](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx) at the [site’s wet-bulb temperature](https://www.energy.gov/sites/default/files/2025-09/femp_mv_5_0_data-center-addendum_092025.pdf#page=47). Atlas inspected documents, drawings and workbooks. Its trace does not establish which values and units entered the calculations.

**2. Trace water flow.** At steady state, heat removal equals mass flow rate times specific heat times temperature drop. At fixed load and specific heat, halving the allowed drop doubles the required flow. Check pump capacity through the piping and use that operating point to estimate energy consumption. Atlas used provisional inputs in drawings and workbooks. The operating point remained unverified.

**3. Compare feasible options.** For designs that meet the duty, [discount purchase and electricity costs to the same date](https://nvlpubs.nist.gov/nistpubs/hb/2025/NIST.HB.135e2025.pdf). Workbook validation stopped the verifier before it could establish a hydraulic or financial error.

**4. Review the issued package.** Tool steps 18–23 spanned six actions within the 12-call model budget. Step 18 found no ZIP. Step 19 ran the assembly script. Steps 20–23 reread the same ZIP without changes. Two checks requested two corrections. The budget expired before review finished.

We count a repair only after the file changes and passes the failed check.

## What we learned by reopening the ZIP

The ZIP contained three Excel workbooks, three DXF drawings, one CSV and one Markdown file. Each workbook’s six sheets had 3, 1, 2, 2, 1 and 1 populated rows. Nine of 18 sheets had one row. Offline, we flagged six as possible headers without data.

**A title sheet may legitimately have one row.** A blanket two-row rule would flag valid sheets. Instead, we check whether a required table contains data beneath its named columns.

The verifier did not identify a sheet or parser behavior. Isolating the cause requires a controlled edit and regrade. The score stands. [Pilot measurements and conditions](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md)

## How the six roles share evidence

![Atlas Caliper workflow with six roles, a Python file check and a shared call budget](figures/architecture.png)

*Figure 1. The verified workflow for a multi-step task. Python checks saved outputs before the Reviewer sees them.*

**We built one agent with six roles sharing a single call budget.** The controller can skip or revisit roles.

| Role | What it does and passes forward |
| --- | --- |
| Intake | Turns the brief into required files, acceptance criteria and a first assignment. |
| Drawing | Locates the governing revision, page and callout. Records the value, units and source. |
| Spreadsheet | Uses those inputs to populate required sheets and records formulas, columns and output paths. |
| Project app | Reads the current project record, makes a requested change and reads it back for confirmation. |
| General engineering | Resolves remaining constraints, compares options and assembles the deliverable. |
| Reviewer | Examines reopened files and check results in a fresh conversation. Returns a verdict or a specific repair request. |

The controller keeps the brief, requirements, sources, paths and recent tool results in memory for one task. Drawing can pass a flow limit to Spreadsheet for pump comparison. General engineering rejects infeasible options. Reviewer receives selected evidence and author claims without the drafting conversation. Failed checks return to the worker. Each task starts fresh.

Python reopens declared files, checks structure and repeats registered comparisons. In a [regression test](https://github.com/ab-naidu/Atlas/blob/main/tests/test_harness.py), four 2.5-metre conduit sections in CSV require 1,000 cm. Atlas flags the saved 10 cm in JSON and rereads the correction. A transcription error could still pass if every calculation reused it.

With four calls, Atlas initially holds back two for review and repairs. With eight, it holds back three. Repair attempts can exhaust that reserve.

## What changed on the cooling task?

| Model | Condition | Tasks scored | Call limit | Score | Input + output tokens | Primary failure |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| GPT-6.1 Terra | Earlier pilot | 1 | 12 | 0.000 | 196,553 | No usable sheet data |
| Gemma 3 4B | Baseline | 1 | 8 | 0.000 | 28,343 | Three invalid actions |
| Gemma 3 4B | Verified | 1 | 8 | 0.000 | 40,263 | Three invalid actions |
| Gemma 3 4B | Structured recovery | 1 | 8 | 0.000 | 97,533 | Repeated reads without writes |
| Gemma 3 4B | Python modules | 1 | 8 | 0.000 | 88,877 | Invalid Python syntax |
| Gemma 3 4B | Syntax guidance | 1 | 8 | 0.000 | 40,162 | Validation failed before writing |
| Gemma 3 4B | Grouped lines | 1 | 8 | 0.000 | 65,907 | Missing pandas dependency |

> **Earlier pilot.** In 206 seconds, the text-only OpenAI GPT-6.1 Terra pilot used 12 requests, 186,431 input tokens and 10,122 output tokens, an estimated US$0.28 at the published rates for that run. It used isolated revision `b3be1fc78574c4edbc1f6543ff84f76b117fa074`, kit `5cf736f8`, dataset `cff3e546`, a spending guard and a local WSL networking adjustment, before the worksheet replay and routing revision. [Reproduction details](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md#budget-and-reproducibility)

All seven completed runs used the same cooling task and deterministic grading. The pilot listed `gpt-6.1-terra` as fallback but made **zero judge calls**. Local Gemma used LM Studio, the WSL adjustment and dataset `a10b6d1`. Three [separate local attempts](https://github.com/ab-naidu/Atlas/blob/main/research/evaluation-41836f9.md) aborted during evaluator startup. We excluded those ungraded attempts from the table.

- **Baseline** and **Verified** (`41836f9`) stopped after three invalid actions each. Verified used 11,920 extra tokens.
- **Structured recovery** (`6019c72`) listed the same directory four times. Both preflights requested corrections. No write followed. **Counting requests as repairs overstated progress.**
- **Python modules** (`747b74d`) delivered all seven scripts in valid JSON. All seven failed Python syntax checks. The model put English instructions inside scripts.
- **Syntax guidance** (`724b03f`) added a code example. Three replies failed validation before any write.
- **Grouped lines** (`8b33884`) let one script run. It failed because the task container lacked pandas. Three replies hit the 1,200-token limit.

No local cooling run produced a gradable package.

## What failed across the development tasks?

The [initial Gemma checkpoint](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-first-fifteen.json) covered 15 tasks in 118 calls. **Fourteen tasks scored 0.000. LES mesh scored 1.000 with an 877-byte plain text file named `.docx`.** That was a local judge false positive for file usability. Seven tasks lacked the requested ZIP. Two left the submission stub unchanged. None of 43 preflights passed. Reviewer never ran. Later guidance to reopen missing paths is unmeasured.

Four judge failures and ten evaluator or unstarted tasks initially lacked grades. We counted the 15 grades once, regraded four saved outputs and recovered eight more Gemma grades. Of 27 grades, 20 were zero. Five of seven positive results included invalid Word packages.

![Failure breakdown across all 29 development tasks for Gemma](figures/local-failure-breakdown.png)

## How did the two local workers compare?

We froze [Atlas `729e278`](https://github.com/ab-naidu/Atlas/commit/729e278351c1439a036cae7480acb125489ef599) for both local 4B workers. We used the same 29 briefs, verified mode, an eight-call cap and modified task staging with cached Docker images. We recorded 52 of 58 grades. The memo diagnostic above is excluded. [Experiment design](https://github.com/ab-naidu/Atlas/blob/main/research/README.md) · [Task evidence](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-local-pair.json)

| Worker | Graded | Paired tasks | Paired mean | Mean worker tokens |
| --- | ---: | ---: | ---: | ---: |
| Gemma 3 4B | 27/29 | 25 | 0.203 | 37,853 |
| Qwen3 4B Instruct | 25/29 | 25 | 0.213 | 43,896 |

On 25 shared tasks, Qwen used **16% more worker tokens** and scored **0.010 higher** on average. A 29-task mean remains unavailable. Both solar environments failed before either worker ran. Qwen also lacks two rubric grades. Each worker had five positive grades involving invalid Word packages. We cannot rank the models reliably. Official competition and sponsored-model scores remain unmeasured.

**Separate recovery checks.** Changing judge context or output constraints yielded 0.032787 and 0.307692 for Qwen. On repaired solar tasks Qwen scored 0.220779 and 0.940299 in eight calls each. Gemma recorded two zeros after HTTP 400 errors. A later diagnostic joined adjacent user messages at the endpoint. Gemma finished both. It awarded itself 1.000 for supplemental review. Witness testing scored 0.000 because 30 criteria lacked rendered evidence and four automated checks failed. We excluded all [diagnostics](https://github.com/ab-naidu/Atlas/blob/main/research/recovery-729e278.md) from paired means.

![Score versus worker tokens for paired Gemma and Qwen tasks](figures/local-score-vs-tokens.png)

Tokens include worker input and output, excluding grading and setup. We deferred the four-call and baseline runs. One budget cannot establish scaling or isolate verification’s effect. We would test an earlier write followed by one targeted repair before increasing the call cap.

Gemma 3 4B judged both workers' rubric items, which may favor its own outputs. We used deterministic checks where available and independently inspected both spillway files. We [constrained the judge format](https://github.com/ab-naidu/Atlas/blob/main/research/serving.md#missing-local-rubric-grades) to retain required criterion IDs. All valid grades stand.

## Verified Capabilities

We checked all 29 cached briefs offline without model inference.

- **Path detection.** Atlas matched 12 of 16 listed ZIP paths across 12 tasks.
- **Invalid packages.** Atlas rejected all 48 invalid fixtures.
- **Valid structure.** Atlas accepted 12 structurally valid ZIPs. One still failed a separate check.

These checks measure file handling only. **Atlas detected the invalid Word package during the run and flagged six suspect sheets on offline replay.** A readable workbook can still lack usable data.

**After the study**, we added a guarded OOXML writer (`docx_output.py`) and joined adjacent user messages for local Gemma (`model_client.py`). We tested [Word output](https://github.com/ab-naidu/Atlas/blob/main/tests/test_docx_output.py) and [Gemma formatting](https://github.com/ab-naidu/Atlas/blob/main/tests/test_structured_turns.py) separately offline. Neither was scored in the frozen 29-task study.

**Who signs off?** We propose a release rule informed by [NIST AI RMF GOVERN 3.2](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/). Atlas would flag unresolved checks. A qualified engineer would decide whether to release the work.
