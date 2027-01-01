Development SHA · `729e278351c1439a036cae7480acb125489ef599` · [Atlas repository](https://github.com/ab-naidu/Atlas)

# Atlas Caliper — Can Engineers Use What the Agent Delivers?

*One agent, six roles and two local models. Atlas checks the format, data and units in saved engineering files before review.*

**On the same spillway task, Gemma scored 0.919 and Qwen scored 1.000. Both saved plain text as a Word document.** We compared each captured file with the copy the local grader received. The bytes matched. Neither the 1,832-byte Gemma file nor the 2,370-byte Qwen file was a valid Word package.

This distinction matters in engineering review. Can the recipient open the file? Does it contain the required evidence? Do the figures support the decision? A rubric score alone leaves the first question open.

## What the memo score could not establish

In a separate Physical-Engineering’s Last Exam (PLE) diagnostic, Gemma 3 4B drafted `fire-test-validation-memo` and served as the local rubric judge (`JUDGE_MODEL=atlas-ple-gemma`). The evaluator recorded **0.302885**. Another judge might score the same memo differently.

All 2,109 bytes of the `.docx` were printable UTF-8 text. Word requires an [Open XML package](https://learn.microsoft.com/en-us/office/open-xml/word/structure-of-a-wordprocessingml-document). The export and both verifier copies matched byte for byte. None was a ZIP.

![Memo diagnostic showing one Intake call, two Drawing calls, five Spreadsheet calls and no verified repair](figures/memo-diagnostic.png)

**Spreadsheet used 5 of 8 calls**, Drawing two and Intake one. The Reviewer had no turn left to confirm a repair. Both checks reported a ZIP error and requested correction, blocking review. No changed file was rechecked. The run took 161 seconds and used 36,940 input and 5,161 output tokens. [Diagnostic evidence](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-memo.json)

## What would an engineer need to sign off?

In the earlier [public cooling task](https://arxiv.org/html/2610.30537v2#S1), `heat-rejection-life-cycle-cost`, **the agent delivered eight files and scored 0.000 out of 1.000.** All three workbooks opened. The official verifier found no usable sheet data for either site.

Which cooling equipment, pumps and pipes meet the required duty at the lowest 25-year cost? An undersized pump can appear cheap because it moves too little water. We compared the trace with four checks a licensed mechanical engineer would make.

**1. Establish operating conditions.** Record each site's heat load, allowed flow, entering and leaving water temperatures, units and sources. Check catalogue ratings against site conditions, including wet-bulb temperature for an evaporative tower. Atlas inspected documents, drawings and workbooks. The trace cannot establish which values and units entered its calculations. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

**2. Trace water flow.** At steady state, heat removal equals mass flow rate times specific heat times temperature drop. With load and specific heat fixed, halving the allowed drop doubles the required flow. Check pump capacity through the piping, then carry that operating point into the energy estimate. Atlas used provisional inputs in drawings and workbooks. The operating point remained unverified. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

**3. Compare feasible options.** Discount purchase and recurring electricity costs to the same date for designs that meet the duty. The verifier stopped at workbook validation, so we cannot attribute the zero to a hydraulic or financial error. [NIST Handbook 135](https://nvlpubs.nist.gov/nistpubs/hb/2025/NIST.HB.135e2025.pdf)

**4. Review the issued package.** Step 18 found no ZIP at the declared path. Step 19 ran the assembly script. Steps 20–23 reread the same ZIP without changing it. Two checks and two correction requests exhausted the 12-call budget before review finished.

**A repair needs two observations.** The saved output changed, and the previously failing check passed.

## What we learned by reopening the ZIP

The ZIP held three Excel workbooks, three DXF drawings, one CSV and one Markdown file. All three workbooks had the same populated row counts across six sheets — 3, 1, 2, 2, 1, 1. Nine of 18 sheets had one populated row. Our offline check flagged six as possible headers without data.

**A title sheet may legitimately have one row.** A blanket two-row rule would flag valid sheets. Instead, we check whether a required table contains data beneath its named columns.

The official verifier did not identify a specific sheet or parser behavior. That would require a controlled edit and regrade. The original score stands. [Pilot measurements and conditions](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md)

## How the six roles share evidence

![Atlas Caliper workflow with six roles, a Python file check and a shared call budget](figures/architecture.png)

*Figure 1. The verified workflow for a multi-step task. Python checks saved outputs before the Reviewer sees them.*

**We built one agent with six roles sharing a single call budget.** The controller activates roles as needed and can revisit a step when evidence changes.

| Role | What it does and passes forward |
| --- | --- |
| Intake | Turns the brief into required files, acceptance criteria and a first assignment. |
| Drawing | Locates the governing revision, page and callout. Records the value, units and source. |
| Spreadsheet | Uses those inputs to populate required sheets and records formulas, columns and output paths. |
| Project app | Reads the current project record, makes a requested change and reads it back for confirmation. |
| General engineering | Resolves remaining constraints, compares options and assembles the deliverable. |
| Reviewer | Examines reopened files and check results in a fresh conversation. Returns a verdict or a specific repair request. |

The controller holds the brief, requirements, source notes, paths and recent tool results in memory for one task. Drawing can record a flow limit that Spreadsheet uses to compare pumps. General engineering can then reject an infeasible option. Reviewer sees the brief, selected observations, independent checks and author claims without inheriting the drafting conversation. Failed checks return to the worker. The next task starts fresh.

Python reopens declared files, checks structure and repeats registered comparisons. In a [regression test](https://github.com/ab-naidu/Atlas/blob/main/tests/test_harness.py), four 2.5-metre conduit sections in CSV require 1,000 cm. Atlas flags the saved 10 cm in JSON and rereads the correction. A transcription error could still pass if every calculation reused it.

With four calls, Atlas initially holds back two for review and repairs. With eight, it holds back three. If a file fails inspection, the worker can use the remaining calls to fix it. A reserve cannot guarantee a review.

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

All seven rows cover one cooling task. The top SHA identifies public development code. Grading was deterministic. The pilot listed `gpt-6.1-terra` as fallback but made **zero judge calls**. No local or open-weight judge contributed. Local Gemma used LM Studio, the WSL adjustment and dataset `a10b6d1`. Three evaluator startup failures remained ungraded.

- **Baseline** and **Verified** (`41836f9`) stopped after three invalid actions each. Verified used 11,920 extra tokens.
- **Structured recovery** (`6019c72`) listed the same directory four times. Both preflights requested corrections. No write followed. **Counting requests as repairs overstated progress.**
- **Python modules** (`747b74d`) delivered all seven scripts in valid JSON. All seven failed Python syntax checks. The model put English instructions inside scripts.
- **Syntax guidance** (`724b03f`) added a code example. Three replies failed validation before any write.
- **Grouped lines** (`8b33884`) let one script run. It failed because the task container lacked pandas. Three replies hit the 1,200-token limit.

No local cooling run produced a gradable package.

## What failed across the development tasks?

The [initial Gemma checkpoint](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-first-fifteen.json) covered 15 tasks in 118 calls. **Fourteen tasks scored 0.000. LES mesh scored 1.000 with an 877-byte plain text file named `.docx`.** That was a local judge false positive for file usability. Seven tasks lacked the requested ZIP. Two left the submission stub unchanged. None of 43 preflights passed. Reviewer never ran. Later guidance to reopen missing paths is unmeasured.

Four judge failures and ten evaluator or unstarted tasks initially lacked grades. We carried those 15 measurements forward once, regraded the four saved outputs and recovered eight further Gemma measurements. Of 27 grades, 20 were zero. Five of the seven positive results included an invalid Word package. The other two had no Word file to assess.

![Failure breakdown across all 29 development tasks for Gemma](figures/local-failure-breakdown.png)

## How did the two local workers compare?

Both workers used the verified [Atlas revision](https://github.com/ab-naidu/Atlas/commit/729e278351c1439a036cae7480acb125489ef599) with eight calls per task, locally cached images, modified task staging and the same 29 briefs. The memo diagnostic above is excluded. [Experiment design](https://github.com/ab-naidu/Atlas/blob/main/research/README.md) · [Task evidence](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-local-pair.json)

| Worker | Graded | Paired tasks | Paired mean | Mean worker tokens |
| --- | ---: | ---: | ---: | ---: |
| Gemma 3 4B | 27/29 | 25 | 0.203 | 37,853 |
| Qwen3 4B Instruct | 25/29 | 25 | 0.213 | 43,896 |

These descriptive means cover the same 25 tasks. A 29-task mean remains unavailable. Both solar environments failed before either worker ran. Qwen also lacks two rubric grades. Five positive results for each worker included invalid Word packages. The comparison uses local models and a modified evaluator setup. It establishes neither sponsored-model performance nor a reliable cross-model winner.

**Separate recovery checks.** Changing judge context or output constraints yielded 0.032787 and 0.307692 for Qwen. On repaired solar tasks Qwen scored 0.220779 and 0.940299 in eight calls each. Gemma recorded two zeros after HTTP 400 errors. Joining adjacent user messages let Gemma finish both. It awarded itself 1.000 for supplemental review. Witness testing scored 0.000 because 30 criteria lacked rendered evidence and four automated checks failed. We excluded all [diagnostics](https://github.com/ab-naidu/Atlas/blob/main/research/recovery-729e278.md) from paired means.

![Score versus worker tokens for paired Gemma and Qwen tasks](figures/local-score-vs-tokens.png)

Tokens cover worker input and output, excluding grading and setup. The four-call and baseline runs were deferred. This single budget cannot establish how scores scale or isolate the effect of verification. The first bottleneck is getting a usable file to review. I would test an earlier write followed by one targeted repair before increasing the call cap.

Gemma 3 4B judged both workers' rubric items, which may favor its own outputs. We used deterministic checks where available and independently inspected both spillway files. We [constrained the judge format](https://github.com/ab-naidu/Atlas/blob/main/research/serving.md#missing-local-rubric-grades) to retain required criterion IDs. All valid grades stand.

## Verified Capabilities

We checked all 29 cached briefs offline without model inference.

- **Path detection.** Atlas matched 12 of 16 listed ZIP paths across 12 tasks.
- **Invalid packages.** Atlas rejected all 48 invalid fixtures.
- **Valid structure.** Atlas accepted 12 structurally valid ZIPs. One still failed a separate check.

These checks measure file handling only. The memo showed why Atlas checks the file format. The cooling workbooks showed why it also inspects the rows inside a readable file. **Atlas detected the invalid Word package during the run and flagged six suspect sheets on offline replay.** A repair still needs a changed file that passes the failed check.
