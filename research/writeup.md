Development SHA · `729e278351c1439a036cae7480acb125489ef599` · [Atlas repository](https://github.com/ab-naidu/Atlas)

# Atlas Caliper — When a broken Word file earns partial credit

**A memo earned 0.303 from a local judge even though the saved file failed both of Atlas’s checks.** The file had a `.docx` extension. Its entire 2,109 bytes were printable UTF-8 text. A Word document in this format needs an [Open XML package](https://learn.microsoft.com/en-us/office/open-xml/word/structure-of-a-wordprocessingml-document). The exported file and both verifier copies matched byte for byte. None was a ZIP package.

We ran `fire-test-validation-memo` as a separate diagnostic for Physical-Engineering’s Last Exam (PLE). Gemma 3 4B drafted the answer and also served as the local rubric judge (`JUDGE_MODEL=atlas-ple-gemma`). The evaluator recorded 0.302885. This score cannot tell us how a different judge would assess the memo or whether an engineer could use it.

![Memo diagnostic showing one Intake call, two Drawing calls, five Spreadsheet calls and no verified repair](figures/memo-diagnostic.png)

The agent spent its eight calls before a reviewer could see the file. The final message recorded the ZIP error twice. Both checks requested corrections, but the harness recorded no recheck of a changed file. The run used 36,940 input and 5,161 output tokens in 161 seconds. [Diagnostic evidence](https://github.com/ab-naidu/Atlas/blob/main/research/evidence/729e278-memo.json)

A previous cooling study showed the opposite failure. **The agent delivered eight files and scored 0.000 out of 1.000.** All three workbooks opened, yet the official verifier found no usable sheet data for either site. Nine of 18 worksheets contained just one populated row. We now ask three questions in order. Can the recipient open the file? Does it contain the requested evidence? Do the numbers support the decision?

## What would an engineer need to sign off?

The [public cooling task](https://arxiv.org/html/2610.30537v2#S1), `heat-rejection-life-cycle-cost`, asks which combination of cooling equipment, pumps and piping can remove enough heat at the permitted water flow for the lowest cost over 25 years. A low price can be misleading. A small pump might use less electricity because it cannot move enough water through the system. We used the following review sequence to compare the trace with the work a licensed mechanical engineer would need to check. It draws on published engineering guidance and the task description.

**1. Establish the operating conditions.** For each site, collect the heat load, the allowed flow, and the temperatures entering and leaving the equipment. Record the source and units of each value. For an evaporative cooling tower, the moisture content of the outside air affects how cold the water can get. The relevant air measurement is the wet-bulb temperature. A catalogue rating taken at a different condition needs further checking. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

The agent inspected documents, workbooks and drawings. A review would need to show the selected value, units and downstream calculation. An access log alone cannot establish that chain.

**2. Follow one quantity across disciplines.** Take water flow. At steady state, the heat carried away by water is its mass flow per second times its specific heat times the temperature drop. Holding heat load and specific heat fixed, halving the allowed temperature drop doubles the required mass flow. That sensitivity gives a reviewer a quick independent check. The flow must also be attainable through the chosen piping with the selected pump. A reviewer should be able to trace the same operating point from the thermal calculation into the pump selection and then the energy estimate. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

The agent’s assembly script created drawings and workbooks from provisional design inputs. The captured evidence does not establish that the selected operating point passed those checks. Fixing a missing worksheet requires editing the package. Choosing a pump that can deliver the required flow requires revisiting the design.

**3. Compare feasible options on the same basis.** Retain alternatives that satisfy the required duty. Discount purchase and recurring electricity costs to the same date, then compare totals for each feasible option. [NIST Handbook 135](https://nvlpubs.nist.gov/nistpubs/hb/2025/NIST.HB.135e2025.pdf)

The verifier stopped at workbook validation. We cannot attribute the zero to any particular hydraulic or financial error.

**4. Review the issued package.** At step 18 the agent tried to read the declared ZIP and found no file. Step 19 ran the assembly script. Steps 20 through 23 read the same ZIP path. The trace shows no intervening write or command to change it. The harness recorded two checks and two requests for corrections and exhausted its 12 model requests before review finished. The repair counter alone can mislead. We would count a repair as demonstrated only when a later observation shows that the saved output changed and the failing check then passed.

## What we learned by reopening the ZIP

The package held three Excel workbooks, three DXF drawing files, one CSV and one Markdown file. Each workbook contained six worksheets. Their populated row counts followed the same sequence in all three workbooks.

| Sheet position | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Populated rows per workbook | 3 | 1 | 2 | 2 | 1 | 1 |

We added a check that counts populated rows and flags a single row of text labels. When we replayed it offline, **six sheets triggered possible header-only warnings**. A title sheet may legitimately have one row. Requiring two rows everywhere would send the worker back to edit valid sheets. A better question is whether a table the brief explicitly requires has a row beneath its named columns.

The verifier identified missing or empty sheet data without pinpointing the responsible sheet or parser behavior. Our replay found leads for inspection. Establishing the cause requires changing the suspect output and rerunning the official grader under controlled conditions. The original score still stands. [Pilot measurements and conditions](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md)

## How the six roles share evidence

![Atlas Caliper workflow with six roles, a Python file check and a shared call budget](figures/architecture.png)

*Figure 1. The verified workflow for a multi-step task. Python checks saved outputs before the Reviewer sees them.*

**We built one agent with six roles sharing a single call budget.** Only the roles needed for a task run. A specialist can return to an earlier step when evidence changes.

| Role | What it does and passes forward |
| --- | --- |
| Intake | Turns the brief into required files, acceptance criteria and a first assignment. |
| Drawing | Locates the governing revision, page and callout. Records the value, units and source. |
| Spreadsheet | Uses those inputs to populate required sheets and records formulas, columns and output paths. |
| Project app | Reads the current project record, makes a requested change and reads it back for confirmation. |
| General engineering | Resolves remaining constraints, compares options and assembles the deliverable. |
| Reviewer | Examines reopened files and check results in a fresh conversation. Returns a verdict or a specific repair request. |

The Python controller keeps a per-task record in memory. Each worker sees the brief, requirements, source notes, output paths and recent tool results. For example, Drawing can record a flow limit with its source, Spreadsheet can use it in a pump comparison, and General engineering can reject an infeasible option. The reviewer sees the original brief, selected observations, independent checks and the author’s claims without inheriting the full drafting conversation. A failed check goes back to the worker. The verifier reopens the repaired file. The next task starts with a new record.

When the worker proposes completion, the harness reopens declared files, checks their declared structure and repeats registered numerical comparisons. For example, our scripted regression reads four 2.5-metre conduit segments from a CSV. The worker initially saves 10 centimetres in a JSON file. The checker converts the expected 10 metres into 1,000 centimetres, detects the mismatch, and reads back the corrected value after repair. This test exercises the handoff with known inputs. A mistaken transcription from a drawing could still pass arithmetic checks if every later calculation reused it. [Regression test](https://github.com/ab-naidu/Atlas/blob/main/tests/test_harness.py)

With four calls, Atlas initially holds back two for review and repairs. With eight, it holds back three. If a file fails inspection, the worker can use the remaining calls to fix it. A reserve cannot guarantee a review.

## What the cooling pilot cost

The text-only OpenAI GPT-6.1 Terra pilot took 206 seconds. The provider reported 186,431 input tokens and 10,122 output tokens across 12 requests. The estimated charge was US$0.28 at the published rates used for the pilot. The task used a deterministic verifier. The evaluator recorded `gpt-6.1-terra` as its fallback judge configuration and made **zero judge calls**. No local or open-weight judge contributed to the score.

We ran the pilot at isolated revision `b3be1fc78574c4edbc1f6543ff84f76b117fa074`, with a spending guard and a local WSL networking adjustment. The official kit revision began with `5cf736f8` and the public dataset revision with `cff3e546`. The worksheet replay and revised routing policy came later. [Reproduction details](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md#budget-and-reproducibility)

## What changed on the cooling task?

| Model | Condition | Tasks scored | Call limit | Score | Input + output tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| GPT-6.1 Terra | Earlier pilot | 1 | 12 | 0.000 | 196,553 |
| Gemma 3 4B | Baseline | 1 | 8 | 0.000 | 28,343 |
| Gemma 3 4B | Verified | 1 | 8 | 0.000 | 40,263 |
| Gemma 3 4B | Structured recovery | 1 | 8 | 0.000 | 97,533 |
| Gemma 3 4B | Python modules | 1 | 8 | 0.000 | 88,877 |
| Gemma 3 4B | Syntax guidance | 1 | 8 | 0.000 | 40,162 |
| Gemma 3 4B | Grouped lines | 1 | 8 | 0.000 | 65,907 |

Each row in this table covers the same cooling task. The SHA above identifies public development code. Local Gemma runs used LM Studio, the WSL networking adjustment and automatic grading on dataset revision `a10b6d1`. No LLM judge ran on the cooling task. Three evaluator startup failures were ungraded.

At `41836f9`, both variants stopped after three invalid actions. Verified used 11,920 extra tokens. With structured recovery at `6019c72`, the agent listed the same directory four times. Both preflights requested corrections. No write followed. **Counting requests as repairs overstated progress.**

At `747b74d` all seven Python modules arrived in valid JSON but failed Python syntax. The model wrote English instructions inside the scripts. After adding a code example at `724b03f`, three replies failed validation before any write. At `8b33884`, accepting grouped lines let one script run. It failed because the task container lacked pandas. Three replies hit the 1,200-token limit. No local run produced a gradable package.

Separately, we read all 29 cached briefs without inference. Atlas matched 12 of 16 listed ZIP paths across 12 tasks. Four tasks had partial coverage. It rejected 48 invalid fixtures and accepted 12 structurally valid ZIPs. One still failed a separate check. These checks measure file handling only.

## What the full study will measure

We are testing four local conditions on the same 29 tasks. Gemma 3 4B runs with and without verification at eight calls, plus a verified four-call run. Qwen3 4B Instruct runs with verification at eight calls. The local judge remains Gemma 3 4B. The worker and judge therefore share a model in three conditions. We will compare normalized score against mean calls per task and account for all losses in the eight-call Gemma verified run. The memo diagnostic above is excluded. The full comparison is pending. [Experiment design](https://github.com/ab-naidu/Atlas/blob/main/research/README.md)
