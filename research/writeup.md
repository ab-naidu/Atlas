Development SHA · `e915df46e5d652ae6c8c135420b65a73905b0b0a` · [Atlas repository](https://github.com/ab-naidu/Atlas)

# Atlas Caliper — Four reads of a cooling study, zero gradable items

**Our agent delivered eight files and scored 0.000 out of 1.000.** The trace shows four reads of the same ZIP after assembly. All three workbooks opened, yet the official verifier found no usable sheet data for either evaluated site. When we audited the saved package, nine of its 18 worksheets contained just one populated row. The difference between opening a file and finding the evidence for a decision was enough to change what we check before handing work back.

We built Atlas Caliper for Physical-Engineering’s Last Exam (PLE), where an agent works with project files and tools to produce a deliverable another person can use. In the PLE paper, 70.4% of runs that scored zero had delivered files. That percentage describes many different failures. Our single mechanical engineering pilot let us follow one of them from the first attempt to open the output to the point where grading stopped. [Han et al., section 5.3](https://arxiv.org/html/2610.30537v2#S5.SS3)

## What would an engineer need to sign off?

The public task, `heat-rejection-life-cycle-cost`, asks which combination of cooling equipment, pumps and piping can remove enough heat at the permitted water flow for the lowest cost over 25 years. A low price can be misleading. A small pump might use less electricity because it cannot move enough water through the system. We used the following review sequence to compare the trace with the work a licensed mechanical engineer would need to check. It draws on published engineering guidance and the task description. [PLE paper, Figure 1D](https://arxiv.org/html/2610.30537v2#S1)

**1. Establish the operating conditions.** For each site, collect the heat load, the allowed flow, and the temperatures entering and leaving the equipment. Record the source and units of each value. For an evaporative cooling tower, the moisture content of the outside air affects how cold the water can get. The relevant air measurement is the wet-bulb temperature. A catalogue rating taken at a different condition needs further checking. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

One model response can request several operations. In our trace, steps 2 through 17 contained 16 command actions. They included attempts to read documents, inspect workbooks and examine drawing data. One command encountered a missing Python module. The worker continued exploring. A command that opens a source gives us evidence of access. To establish that the right number reached the recommendation, we would also need to locate the selected value, its units and the calculation that consumed it.

**2. Follow one quantity across disciplines.** Take water flow. At steady state, the heat carried away by water is its mass flow per second times its specific heat times the temperature drop. Holding heat load and specific heat fixed, halving the allowed temperature drop doubles the required mass flow. That sensitivity gives a reviewer a quick independent check. The flow must also be attainable through the chosen piping with the selected pump. A reviewer should be able to trace the same operating point from the thermal calculation into the pump selection and then the energy estimate. [ASHRAE Handbook, Cooling Towers](https://handbook.ashrae.org/Handbooks/S20/SI/S20_Ch40/S20_ch40_si.aspx)

The agent’s assembly script created drawings and workbooks from provisional design inputs. The captured evidence does not establish that the selected operating point passed those checks. Fixing a missing worksheet requires editing the package. Choosing a pump that can deliver the required flow requires revisiting the design.

**3. Compare feasible options on the same basis.** An engineer would retain alternatives that satisfy the required duty, then put purchase and operating costs on the same time basis. Electricity costs recur, while a purchase might happen once. Discounting each payment to the same date gives comparable totals. To check the claim that one alternative wins, a reviewer needs enough information to recalculate its cost and compare it with the next feasible option. [NIST Handbook 135, Life Cycle Costing Manual](https://nvlpubs.nist.gov/nistpubs/hb/2025/NIST.HB.135e2025.pdf)

The verifier stopped at workbook validation, before scoring the numbers. The run leaves open whether either site could meet its cooling load and whether the proposed equipment would minimize cost. We cannot attribute the zero to any particular hydraulic or financial error.

**4. Review the issued package.** At step 18 the agent tried to read the declared ZIP and found no file. Step 19 ran the assembly script. Steps 20 through 23 read the same ZIP path. The trace shows no intervening write or command to change it. The harness recorded two checks and two requests for corrections and exhausted its 12 model requests before review finished. The repair counter alone can mislead. We would count a repair as demonstrated only when a later observation shows that the saved output changed and the failing check then passed.

## What we learned by reopening the ZIP

The package held three Excel workbooks, three DXF drawing files, one CSV and one Markdown file. Each workbook contained six worksheets. Their populated row counts followed the same sequence in all three workbooks.

| Sheet position | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Populated rows per workbook | 3 | 1 | 2 | 2 | 1 | 1 |

We added a check that counts populated rows and flags a single row of text labels. When we replayed it offline, **six sheets triggered possible header-only warnings**. A title sheet may legitimately have one row. Requiring two rows everywhere would send the worker back to edit valid sheets. A better question is whether a table the brief explicitly requires has a row beneath its named columns.

The verifier identified missing or empty sheet data without pinpointing the responsible sheet or parser behavior. Our replay found leads for inspection. Establishing the cause requires changing the suspect output and rerunning the official grader under controlled conditions. The original score still stands. [Pilot measurements and conditions](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md)

## How the revised harness handles a handoff

![Atlas Caliper workflow from intake to saved-file checks, review and repair](figures/architecture.png)

*Figure 1. One model handles several roles in sequence. Python checks the declared outputs before the reviewer spends a model call.*

At intake, the worker records the requested paths and acceptance criteria. Where the brief specifies a table, it can also record the archive member, sheet, column names and minimum data rows. The worker routes subsequent turns to spreadsheet, drawing or project-app specialists. These roles share the brief, source notes and output list. Keeping the source next to the value helps a later turn recover the evidence when older tool responses drop out of context.

When the worker proposes completion, the harness reopens declared files, checks their declared structure and repeats registered numerical comparisons. For example, our scripted regression reads four 2.5-metre conduit segments from a CSV. The worker initially saves 10 centimetres in a JSON file. The checker converts the expected 10 metres into 1,000 centimetres, detects the mismatch, and reads back the corrected value after repair. This test exercises the handoff with known inputs. A mistaken transcription from a drawing could still pass arithmetic checks if every later calculation reused it. [Regression test](https://github.com/ab-naidu/Atlas/blob/main/tests/test_harness.py)

For substantive work, a fresh conversation with the same model reviews the brief, tool observations and author’s claims. The reviewer can inspect additional evidence and request a specific correction. At a 12-call cap the revised policy reserves three requests for the final stages. The intent is to leave time for a verdict, a correction and a second look. A slow tool or an exhausted token budget can still end the session first. That leaves fewer opportunities to explore source material. If the worker has yet to produce a useful first version, reaching review earlier may reduce the score. This trade-off motivates the comparison below.

## What the pilot cost

The text-only OpenAI GPT-6.1 Terra pilot took 206 seconds. The provider reported 186,431 input tokens and 10,122 output tokens across 12 requests. The estimated charge was US$0.28 at the published rates used for the pilot. The task used a deterministic verifier. The evaluator recorded `gpt-6.1-terra` as its fallback judge configuration and made **zero judge calls**. No local or open-weight judge contributed to the score.

We ran the pilot at isolated revision `b3be1fc78574c4edbc1f6543ff84f76b117fa074`, with a spending guard and a local WSL networking adjustment. The official kit revision began with `5cf736f8` and the public dataset revision with `cff3e546`. The worksheet replay and revised routing policy came later. [Reproduction details](https://github.com/ab-naidu/Atlas/blob/main/research/cooling-pilot.md#budget-and-reproducibility)

## Will review pay for itself across models?

| Model | Condition | Tasks scored | Call limit | Score | Input + output tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| GPT-6.1 Terra | Earlier pilot | 1 | 12 | 0.000 | 196,553 |
| Gemini 4 Neon | Planned baseline and verified | 0 | 32 | Pending | Pending |
| GPT-OSS 120B | Planned baseline and verified | 0 | 32 | Pending | Pending |

For each family we plan to compare the same 29 development tasks with the same judge, dataset and evaluator revisions. The baseline and verified versions share the worker and tools. The verified version adds automatic output checks, reserved capacity and fresh review. Their paired score difference measures the combined policy. To isolate the value of review alone, we would need a separate condition with the file checks enabled and the reviewer disabled.

We will examine tasks that improved, tied or regressed for each model. A useful result would show which corrections transferred across families and whether a loss came from shorter drafting time or an incorrect review. For every lost score we will record an evidence location and a primary cause when supported. Ambiguous cases will stay visible in the denominator.

For Neon, our proposed competition model, the additional 16- and 64-call runs will show what each increase in effort buys. We will plot measured scores against actual usage and compare adjacent budgets on matched tasks. We would call a step flat only if cost rose and its entire paired 95% bootstrap interval fell within ±0.01 score units. That interval describes variation across tasks. Repeated runs would be needed to estimate model variability. With a single measured point, both the plateau and the remaining performance gains are unresolved. [Experiment design](https://github.com/ab-naidu/Atlas/blob/main/research/README.md)
