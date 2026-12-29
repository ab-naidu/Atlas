Development SHA · `729e278351c1439a036cae7480acb125489ef599` · [Atlas repository](https://github.com/ab-naidu/Atlas)

# Atlas Caliper — One Agent, Six Roles for Engineering Review

*Atlas reopens saved files to check their format, required data and units before review.*

**A local judge awarded 0.303 to a memo that failed both file checks. A cooling study with three readable workbooks scored 0.000.** We now ask three questions in order. Can the recipient open the file? Does it contain the requested evidence? Do the numbers support the decision?

## What the memo score could not establish

We ran `fire-test-validation-memo` as a separate diagnostic for Physical-Engineering’s Last Exam (PLE). Gemma 3 4B drafted the memo and served as the local rubric judge (`JUDGE_MODEL=atlas-ple-gemma`). The evaluator recorded **0.302885**. That score cannot tell us how another judge would assess the memo or whether an engineer could use it.

All 2,109 bytes of the `.docx` file were printable UTF-8 text. A Word document in this format requires an [Open XML package](https://learn.microsoft.com/en-us/office/open-xml/word/structure-of-a-wordprocessingml-document). The exported file and both verifier copies matched byte for byte. None was a ZIP package.

![Memo diagnostic showing one Intake call, two Drawing calls, five Spreadsheet calls and no verified repair](figures/memo-diagnostic.png)

**Spreadsheet used 5 of 8 calls**, Drawing used two and Intake used one, leaving no turn for the Reviewer to confirm a repair. Failed file checks also blocked review. The final message recorded the ZIP error twice. Both checks requested corrections, but the trace shows no recheck of a changed file. The run took 161 seconds and used 36,940 input and 5,161 output tokens. [Diagnostic evidence](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-memo.json)

## What would an engineer need to sign off?

In the earlier [public cooling task](https://arxiv.org/html/2610.30537v2#S1), `heat-rejection-life-cycle-cost`, **the agent delivered eight files and scored 0.000 out of 1.000.** All three workbooks opened. The official verifier found no usable sheet data for either site.

The task asks which combination of cooling equipment, pumps and piping removes the required heat at the permitted flow for the lowest cost over 25 years. A small pump may appear cheaper to run simply because it cannot move enough water. We compared the trace with four checks a licensed mechanical engineer would make.

**1. Establish operating conditions.** For each site, record the heat load, allowed flow, entering and leaving water temperatures, units and sources. For an evaporative tower, outdoor wet-bulb temperature captures the effect of air moisture on cooling. Check whether catalogue ratings apply at the site’s conditions. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

The agent inspected documents, drawings and workbooks. An access log cannot establish which value it selected, in which units, or where it used that value.

**2. Trace water flow across disciplines.** At steady state, heat removal equals mass flow per second times specific heat times the water temperature drop. Hold load and specific heat fixed and halve the allowed drop. The required mass flow doubles. Check that the selected pump can deliver that flow through the piping, then use the same operating point in the energy estimate. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

The assembly script used provisional inputs for drawings and workbooks. The trace does not establish that the operating point passed those checks. A missing worksheet requires a package edit. An undersized pump requires revisiting the design.

**3. Compare feasible options.** Keep only designs that meet the duty. Discount purchase and recurring electricity costs to the same date before comparing totals. [NIST Handbook 135](https://nvlpubs.nist.gov/nistpubs/hb/2025/NIST.HB.135e2025.pdf)

The verifier stopped at workbook validation. We cannot attribute the zero to a specific hydraulic or financial error.

**4. Review the issued package.** Step 18 found no file at the declared ZIP path. Step 19 ran the assembly script. Steps 20 through 23 read the same ZIP with no intervening write or command to change it. Atlas recorded two checks and two correction requests, then exhausted its 12 model requests before review finished.

**A repair needs two observations.** The saved output changed, and the previously failing check passed.

## What we learned by reopening the ZIP

The ZIP held three Excel workbooks, three DXF drawings, one CSV and one Markdown file. All three workbooks showed the same pattern across six sheets. Nine of 18 sheets had just one populated row.

| Sheet position | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Populated rows per workbook | 3 | 1 | 2 | 2 | 1 | 1 |

We added a check that counts populated rows and flags a lone row of text labels. On offline replay, six sheets triggered possible header-only warnings.

**A title sheet may legitimately have one row.** A blanket two-row rule would flag valid sheets. Instead, we check whether a required table contains data beneath its named columns.

The official verifier did not identify which sheet or parser behavior caused the failure. Establishing that would require changing the suspect output and rerunning the official grader under controlled conditions. The original score stands. [Pilot measurements and conditions](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md)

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

Workers share a Python record in memory for one task. It holds the brief, requirements, source notes, output paths and recent tool results. Drawing can record a flow limit and its source. Spreadsheet can use it in a pump comparison. General engineering can reject an infeasible option. The Reviewer receives the original brief, selected observations, independent checks and the author’s claims, without the full drafting history. Failed checks go back to the worker. The verifier reopens any repaired file. The next task starts fresh.

When the worker proposes completion, Atlas reopens declared files, checks their structure and repeats registered numerical comparisons. In a scripted regression, a CSV lists four 2.5-metre conduit segments. The worker saves 10 centimetres in JSON. The checker converts the expected 10 metres to 1,000 centimetres, flags the mismatch and reads the corrected value after repair. This tests the handoff with known inputs. A drawing transcription error could still pass if every calculation reused it. [Regression test](https://github.com/ab-naidu/Atlas/blob/main/tests/test_harness.py)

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

## What the first 15 grades show

**Fourteen tasks scored 0.000. LES mesh scored 1.000, but its 877-byte `.docx` was plain text and could not open as a Word package.** That is a local judge false positive for file usability. In the verified Gemma run at [`729e278`](https://github.com/ab-naidu/Atlas/commit/729e278351c1439a036cae7480acb125489ef599), seven zero-credit tasks lacked the requested ZIP, and two left the submission stub unchanged. None of 43 preflights passed. The Reviewer never ran. Workers now receive guidance to reopen missing paths. This change is unmeasured.

The [audited checkpoint](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-first-fifteen.json) has 15 grades from 118 calls. Four judge failures and ten evaluator or unstarted tasks remain unmeasured. This ordered subset cannot support a 29-task mean or a model comparison.

![Score versus calls for the incomplete 15-task checkpoint](figures/checkpoint-score-vs-calls.png)

![Failure breakdown for 15 measured and 14 unmeasured tasks](figures/checkpoint-failure-breakdown.png)

## What the full study will measure

We are testing four local conditions on the same 29 tasks. Gemma 3 4B runs with and without verification at eight calls and with verification at four. Qwen3 4B Instruct runs with verification at eight. We will compare normalized score against mean calls per task and account for all losses in the verified eight-call Gemma run. The memo diagnostic above is excluded. The full comparison is pending. [Experiment design](https://github.com/ab-naidu/Atlas/blob/main/research/README.md)

Gemma 3 4B is the local rubric judge and the worker in three conditions. That overlap may bias the comparison. We will prioritize deterministic checks and manually compare a sample of rubric judgments for both workers with their saved outputs. If ordinary retries still omit or add criterion IDs, we will [constrain the response format](https://github.com/ab-naidu/Atlas/blob/main/research/serving.md#missing-local-rubric-grades) when regrading those files and report the counts separately. All valid grades stand.

## Verified Capabilities

We checked all 29 cached briefs offline without model inference.

- **Path detection.** Atlas matched 12 of 16 listed ZIP paths across 12 tasks.
- **Invalid packages.** Atlas rejected all 48 invalid fixtures.
- **Valid structure.** Atlas accepted 12 structurally valid ZIPs. One still failed a separate check.

These checks measure file handling only. The memo showed why Atlas checks the file format. The cooling workbooks showed why it also inspects the rows inside a readable file. **Atlas detected the invalid Word package during the run and flagged six suspect sheets on offline replay.** A repair still needs a changed file that passes the failed check.
