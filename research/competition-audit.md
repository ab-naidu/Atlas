# Atlas competition audit

## Local study update

The [independent memo run](evidence/729e278-memo.json) earned 0.302885 with Gemma 3 4B as the local judge. The two verifier copies matched a 2,109-byte text file with a Word extension. Two preflights failed. This diagnostic does not contribute to the [four-condition local comparison](README.md#local-study-at-729e278). Check the full evidence separately before considering submission.

## Draft status on December 28, 2026

**Keep the writeup in draft.** The [current kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) and the earlier `5cf736f8` kit share the same 29 public task IDs and normalized manifest digest. Both support Gemini 4 Neon. The [sponsored check](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/kit/README.md#L114-L152) still needs `MODEL_PROXY_URL` and `MODEL_PROXY_KEY`. No passing sponsored smoke test has been recorded.

The [local Gemma tests](evaluation-41836f9.md) scored zero on the same cooling task in all six conditions. The [later comparison](evidence/gemma-authoring.json) separates model format errors, write requests, process exits and preflight results. The final script stopped at a missing pandas import. The [offline ZIP audit](evidence/747b74d-audit.json) used no grader. It accepted 12 valid structural fixtures and held 48 invalid ones. Outstanding evidence includes accepted development artifacts, two models measured on all 29 tasks with a common judge, score versus cost across budgets and an annotated failure breakdown. Run the [offline draft check](README.md#check-the-draft-offline) and verify the release commit and gallery separately.

## Historical review on December 27, 2026

| Severity | Finding at the published development commit | Evidence needed to close it |
| --- | --- | --- |
| Blocker | The Git tree contains zero `artifacts/` files. | Export the 29 development tasks with the official runner and commit the unpacked outputs with the harness. |
| Blocker | No passing pair of official checks exists for a complete entry. | On the release commit, record both exits, the artifact inventory, the Docker smoke result and the readiness verdict. |
| Blocker | The saved Kaggle draft has a cover and architecture figure. The score-versus-compute and 29-task failure figures are missing. | Produce both plots from actual run records and attach them. |
| Blocker | The saved draft names development and pilot revisions. Drafts are ineligible for judging. | Use one release SHA at the top and link the corresponding repository. Keep the entry in review until its owner authorizes submission. |
| High | One scored task on one development model, zero credit, no paired comparison. | Run a matched baseline and verified condition on the same 29 tasks for two model families. Record the judge, revisions and usage. |
| High | ZIP creation came late and the call budget expired before review completed. | Measure first-save time, check outcomes, review completion, repairs and lost drafting time. |
| High | Worksheet warnings alone cannot establish why grading failed. | Trace a required value from a supplied source through the actual calculation to its packaged sheet and cell. Test a repaired copy through the official evaluator. |
| Medium | The original study can plot a few budgets without establishing a plateau. | Compare adjacent intervals, report task-level uncertainty and flag unresolved headroom. |

**Qualification verdict.** Atlas cannot qualify in this state. The Top 100 cutoff depends on competing eligible entries. The single cooling run gives no defensible probability of winning. The published minimum for prize consideration is a mean of 0.138 over 56 hidden tasks with three runs each. A finalist must also be on the cost–score frontier and among its three highest scores. A cheaper entrant with at least the same score can eliminate a more expensive one. [Competition overview and evaluation](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview)

On December 27, the [Atlas draft](https://www.kaggle.com/competitions/physical-engineerings-last-exam/writeups/new-writeup-1797033997215) showed **Ready to Submit**. It still identified [development SHA b0ba782](https://github.com/ab-naidu/Atlas/tree/b0ba782661813e89400ab77133ecbb13a5027fc3) and the earlier pilot SHA. The form checklist confirms that the fields have been filled. The official evaluator checks the repository separately.

On the same day, all **180 of 180 entries inspected** on pages 1–9, Teams 1–180, displayed “Viewable at Hackathon close.” Additional pages existed. This sample establishes the visibility of those 180 rows only. Their writeup contents, scores and relative strengths were unavailable. The public projects below describe design choices. Their submission status and official rankings are unverified. [Kaggle writeups](https://www.kaggle.com/competitions/physical-engineerings-last-exam/writeups)

## Official checks on December 27

The clean Ubuntu kit at `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2` checked the renamed entry. The checks used no model credentials. The pilot's networking modifications stayed in a separate checkout.

| Command | Exit | Outcome |
| --- | ---: | --- |
| `uv run --offline python -m kit validate "$ENTRY"` | 0 | Atlas Caliper, Gemini 4 Neon, no additional egress. |
| `uv run --offline python -m kit artifacts "$ENTRY"` | 1 | Refused. No artifacts directory, zero of 29 tasks usable. |
| `uv run --offline python -m kit check "$ENTRY"` | 1 | Manifest passed. The model step stopped at missing `MODEL_PROXY_URL` and `MODEL_PROXY_KEY`. No live smoke result. |

The customer image has a separate Docker test. Its result cannot qualify the PLE entry. The next competition experiment should repeat the failed cooling task on the verified harness and its matched baseline, then inspect the exact files and grader feedback before funding the full study.

## Stage 1 editorial estimate

These provisional scores assess the evidence a reader can inspect. Judges score only eligible entries. The [original template](https://github.com/ab-naidu/Atlas/blob/b0ba782661813e89400ab77133ecbb13a5027fc3/research/writeup.md) had 771 whitespace-delimited words including placeholders. The saved Kaggle editor reported 514 words. The [revised local draft](writeup.md) had 1,716 whitespace-delimited words at review. All three rely on the same single scored pilot.

| Criterion | Original | Kaggle | Revised local | Evidence and remaining gaps |
| --- | ---: | ---: | ---: | --- |
| Insight and failures / 25 | 7 | 9 | 12 | Four ZIP reads with no intervening write and the 18-sheet replay explain why counting repair requests overstates demonstrated fixes. The precise grading cause and effect of repair remain open. |
| Engineering reasoning / 25 | 4 | 8 | 15 | The revision compares the observed trajectory with an engineer's review of heat duty, flow, pump feasibility and discounted cost. A worked source value linked to a saved calculation is still missing. |
| Cross-model transfer / 15 | 0 | 0 | 0 | The two planned model rows each have zero scored tasks. |
| Efficiency and scaling / 20 | 2 | 3 | 4 | The revision relates repeated reads to the exhausted budget and specifies a plateau test. A single measured point cannot establish marginal gains. |
| Clarity and visuals / 15 | 3 | 8 | 9 | The revised lead, step sequence, worksheet table and diagram explain the pilot clearly. Two required measured plots remain missing. |
| **Total / 100** | **16** | **28** | **40** | The increase reflects better documentation of an existing run. No new benchmark score or official rank follows from these estimates. |

## What changed locally

The [revised harness](../harness.py) routes intake and specialist turns through one model. The verified policy initially reserves three requests at a 12-call cap. Reopening checks declared ZIP members and table requirements, and a registered numerical comparison must return a pass to clear preflight. A missing declaration can still leave a required table unchecked. A time limit, failed tool or depleted token allowance can still prevent a completed repair. [Task tools](../task_tools.py) · [Numerical checks](../reconciliation.py)

The [drawing tools](../engineering_tools.py) now inventory ASCII DXF entities and layers and can compare two IFC bounding boxes. Binary DXF needs further inspection. Overlap requires exact geometry to confirm a clash. The [study runner](study.py) prepares six conditions and compares adjacent budgets using paired task intervals. Its plateau rule needs at least three budgets, 29 tasks, rising cost and a full interval within ±0.01. These changes still need scored evaluation.

## What public teams and reference implementations add

| Public design | What to test in Atlas |
| --- | --- |
| [ValeriaWong's single-model ensemble](https://github.com/ValeriaWong/agent-harness) describes direct, code-first and constraint-first attempts plus independent numerical, clause and completeness checks. | On disputed high-impact numbers, try one independent derivation. Compare successes and regressions at the same total request cap before paying for additional trajectories. |
| [Idris](https://github.com/samehbenhouria/ple-harness) describes wrapping up at 92% of available time. | Reserve wall time as well as calls. Test a slow tool followed by a late save. |
| [DigiDon96AK](https://github.com/DigiDon96AK/An-Autonomous-Agent-Harness-for-Physical-Engineering-s-Last-Exam) describes separate planning, work and checking budgets plus context summaries. | Retain source identifiers, constraints and open issues across summaries. Check for dropped requirements on long tasks. |
| [moruku36](https://github.com/moruku36/ple-agent-harness) documents mock tests and an unverified model adapter. | Verify the exact deployed image and tool request format with the target endpoint before scaling. |
| [Pi adapter](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions/pi-opus/harness.py) manages capabilities, retries, streaming and conversation compaction. | Atlas originally retained a rolling 62,000-character action history, separate evidence and up to three images. Test whether old constraints survive truncation and whether model context limits are respected. |
| [Hermes adapter](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions/hermes-opus/serve.py) schedules an early wrap-up and routes context summaries through the proxy. | The original three-call reminder leaves room for the worker to consume every request. Test enforced review capacity. |
| [Antigravity adapter](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions/agy-gemini/serve.py) can resume after stalls and preserve streamed text. | Atlas retries transient model faults and can return partial work. Test recovery from a lost response after a file or app write by checking existing state before retrying. |
| [Plan-verify sample](https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions/plan-verify) already includes three roles and bounded repairs. | Demonstrate the value of checking a packaged quantity against its source. Role count alone offers little differentiation. |

The original [engineering tools](https://github.com/ab-naidu/Atlas/blob/b0ba782661813e89400ab77133ecbb13a5027fc3/engineering_tools.py) sample up to 24 sheets, 120 rows and 40 columns, and ten recognized documents per ZIP. DXF gets a presence check. IFC can return a world-space bounding box, which is only a candidate filter for geometric clashes. The original [preflight](https://github.com/ab-naidu/Atlas/blob/b0ba782661813e89400ab77133ecbb13a5027fc3/harness.py#L163) forwards warnings and inconclusive calculations without forcing a repair. Distinguish an explicitly required missing data row from an optional title sheet. Check a known source and target with compatible units, evaluate formula caches independently, and report incomplete coverage.

## Choosing the sponsored model

Published **hidden benchmark** observations for selected pairs, averaged across three trials. Scores and US dollars per task below reflect the named harness, its model settings and the benchmark's accounting. These are external reference points. [PLE leaderboard](https://ple-bench.com/leaderboard)

| Model | Harness | Mean score | USD/task |
| --- | --- | ---: | ---: |
| Gemini 4 Neon | hermes | 0.525 | 18.13 |
| Gemini 4 Neon | claude-code | 0.519 | 10.71 |
| Gemini 4 Carbon | agy | 0.468 | 7.16 |
| Gemini 4 Hydrogen | claude-code | 0.430 | 4.79 |
| Gemini 4 Argon | claude-code | 0.411 | 8.51 |
| Claude Opus 5.5 | openhands | 0.486 | 14.87 |
| Gemini Helium | opencode | 0.484 | 3.24 |

Keep Neon provisional. On the displayed pairs, the cheaper Neon configuration saves $7.42 at a score difference of 0.006. Hydrogen beats Argon on score and cost with the same reference harness. Helium is a strong low-cost candidate if accepted by the competition kit. The [pinned kit](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/docs/models.md) lists eleven choices. The [current model list](https://github.com/google-research/ple/blob/main/docs/models.md) adds Helium. Neon qualifies in both. Test the same Atlas settings on Neon and a second family first. Compare prompt, cached and output usage at official rates before picking a release model. Personal development charges cannot establish the Stage 2 frontier.

## Release evidence

The audited commit includes `serve.py`, `harness.py`, the Apache 2.0 license and a valid Neon declaration. The live draft links [ab-naidu/Atlas](https://github.com/ab-naidu/Atlas). GitHub CLI confirmed the repository was public on December 27, so the private-repository app requirement does not apply. Keep the pilot SHA in the methods section. Put the SHA from the final release commit at the top of the external writeup.

Use the same source and kit revision throughout an experiment. The original study runner uses `--no-export`. For the chosen run, export the full official package or use the kit's documented import from that run. Record the actual development model and judge, including any sponsored model switch. Inspect provenance warnings. The original [pilot](cooling-pilot.md) used deterministic grading with zero judge calls. [Official artifact guide](https://github.com/google-research/ple/blob/main/docs/artifacts.md)

Check the unpacked tree for regular files, no Git LFS pointers or symlinks, a 95 MiB maximum per deliverable, 256 MiB and 2,000 deliverables per task, and 512 MiB and 10,000 files overall. Then run both checks from the official kit directory against the committed entry. The Docker check can use billed model calls. Preserve the logs and inspect individual task warnings even after a successful exit.

```bash
uv run python -m kit artifacts "$ENTRY"
uv run python -m kit check "$ENTRY" --env-file "$HOME/fieldcheck.env"
git -C "$ENTRY" rev-parse HEAD
```
