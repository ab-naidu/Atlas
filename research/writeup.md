Submission commit `[40-character SHA of the final repository with artifacts]`

# FieldCheck — verifying the saved deliverable

[Insert the observed change in mean score, matched task count, model and added compute. Name one class of errors that accounted for a measurable share of the difference.]

## Why reopen a file?

Han et al. found that among PLE runs earning zero credit, 25.3% ended without a gradable deliverable and 70.4% delivered files that still earned zero. That distinction motivates two questions for FieldCheck. Did the recipient get the requested files? Can a reviewer reproduce the engineering decision from what was saved? [PLE paper, §5.3](https://arxiv.org/html/2610.30537v2#S5.SS3)

An engineering agent can calculate the right quantity and still deliver a spreadsheet with the wrong unit or a formula pointing to the wrong cell. FieldCheck makes the saved deliverable available for another inspection before the task ends. The working agent records requirements and source locations, then uses the task's files and tools to create the requested outputs. When a task warrants another review, a fresh call to the same model compares the brief, saved-file observations and recorded evidence. An actionable finding returns to the working agent for repair within the shared call budget.

![FieldCheck architecture](figures/architecture.png)

## What the first pilot caught

One text-only GPT-6.1 Terra pilot on the public cooling-system cost study earned 0.000 in 206 seconds for an estimated US$0.28. The agent delivered an eight-file ZIP. Both evaluated sites failed workbook validation before numerical grading. The verifier did not identify the exact layout issue. We added per-sheet population checks and replayed them on the saved ZIP. Of its 18 sheets, nine had a single populated row and six triggered a possible header-only warning. A matched scored run is needed to measure the effect on credit. [Pilot measurements and conditions](cooling-pilot.md)

## What happened on a civil estimate

We selected the public `engineers-estimate-check` task before running the comparisons. An engineer checking an estimate traces quantities and prices to the scope, records assumptions, and looks for omissions and double counting. A reviewer should be able to reconstruct why an amount changed. This comparison uses Washington State DOT's published review workflow. [WSDOT cost-estimating manual, chapters 2 and 6](https://www.wsdot.wa.gov/publications/manuals/fulltext/M3034/EstimatingGuidelines.pdf)

[Name the requested artifact and one material quantity. Follow it from the source page or cell, through the agent's observed operation, into the saved output. Give the baseline and verified outcomes, the grader's observation, and the point where the agent followed or departed from the professional workflow. Identify any remaining uncertainty.]

## What verification changed

The official PLE leaderboard reports performance across 56 hidden tasks with three trials per model and harness. Our development experiment compares configurations on the same public tasks. A single cooling-system pilot can show which files were delivered, what credit they earned and how much inference was used. Estimating a verification effect requires the matched baseline. [PLE benchmark](https://ple-bench.com/) · [Official leaderboard](https://ple-bench.com/leaderboard)

[State dataset revision, kit revision, judge model and the full cohort. For a local judge, describe its endpoint family and exact model identifier. Quote one evidenced loss and one intervention that failed or regressed. Report the paired score difference and improved/tied/regressed counts. The baseline ablates both automatic reopening and independent review, so the measured difference is attributable to the combined intervention.]

[Insert the annotated failure-breakdown.png. Explain the denominator, the assignment of one primary cause per task with lost credit, and the count of unclassified tasks.]

## Does the effect transfer?

| Model | Condition | Call cap | Tasks | Mean score | Mean calls | Mean input + output tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Family A] | Baseline | [cap] | [n] | [score] | [calls] | [tokens] |
| [Family A] | Verified | [cap] | [n] | [score] | [calls] | [tokens] |
| [Family B] | Baseline | [cap] | [n] | [score] | [calls] | [tokens] |
| [Family B] | Verified | [cap] | [n] | [score] | [calls] | [tokens] |

[Compare relative effects by model, including a task where their behavior differed. Use “unavailable” for missing usage.]

## What the next call bought

[Insert score-vs-cost.png. Identify the cost axis and the change between adjacent budgets. If the curve is still rising, state that the tested range has not established a plateau. Identify the remaining error category with the largest documented opportunity. State the chosen sponsored model and cap, why they were selected, and how judge or run variability limits that conclusion.]

[Project Links in Kaggle: add the GitHub repository URL. Set figures/cover.png as the Media Gallery cover. Replace editorial brackets and check the final word count.]
