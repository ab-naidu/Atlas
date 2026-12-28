# Atlas Caliper evaluation on 28 December 2026

**The study has no 29-task model scores yet.** All six configurations passed kit validation. The offline audit detected one listed ZIP on each of 12 applicable tasks, covering 12 of 16 paths. The separate local calibration below tests how one small model handles a single task.

## What ran

| Evidence | Scope | Result |
| --- | --- | --- |
| Release | Atlas `41836f9` | Kit validation and build passed. The sponsored model check requires the proxy. No releasable task artifacts were available. |
| [Prepared conditions](evidence/41836f9-matrix.json) | 2 models, 6 conditions | 6 validated, 0 of 174 attempts executed |
| [Offline intake and preflight](evidence/41836f9-audit.json) | 29 briefs, 12 ZIP tasks | 8 tasks matched all listed ZIPs, 4 matched one of two. All 48 synthetic invalid files were held. |
| [Gemma pilot](evidence/41836f9-gemma.json) | 1 cooling task, 2 variants | Both scored zero and stopped after three invalid actions. |

## Measurement boundaries

- The evaluated harness was `41836f91f16f9d30a7740af739aa09ec914d9395`. The audit runner and dashboard were added afterward. The local checkout of [google-research/ple](https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2) was `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`.
- The [development manifest](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/eval/dev_set.yaml) records its original export at `b3857a3fea39a695e18f845d4a88f29442e96e75`. The audit and the measured pilot used cached task revision `a10b6d1b56534e2b029615b9df903e13d0a20ad7`. The cache was used offline. No check for newer gated revisions was performed.
- The six conditions pair baseline and verified at 32 calls on Gemini 4 Neon and GPT-OSS 120B. Two additional verified Neon conditions use 16 and 64 calls. The ceiling is 6,032 harness calls. Each condition has 12 checks-only tasks, 14 rubric tasks and three mixed tasks. This leaves 102 attempts requiring judge access across the six conditions. The model proxy, second serving endpoint, common judge and a separately approved study budget are still needed.

## What the ZIP audit established

The harness read each brief without apps. The audit compared registered ZIP paths against the public collection list only after initialization. The manifest tells the evaluator which paths to collect. It does not establish whether multiple listed ZIPs are alternatives or independently required. None of the registered ZIPs pointed outside the list. The remaining 17 briefs had no declared ZIPs and contributed no archive probes.

For each of the 12 registered paths, four new projects exercised a missing file, zero bytes, corrupt bytes and a valid ZIP with no entries. The audit counted a hold only when it had the expected cause at the right path. It ran against the pinned harness using its Linux dependencies, with networking disabled. Earlier dry runs under Python 3.10 and a minimal environment lacking openpyxl produced unrelated errors. Those errors were excluded from the successful holds. The probes use no model, no submitted files and no grader. They do not test valid-file acceptance or engineering correctness.

## Checking for false holds

A [second audit](evidence/747b74d-audit.json) used source `747b74dceaef27c65b12c6aadded0610b5fcccf4` and kit `40357c967e22240509792623c54ffd4a61e044d3` with the same 29 cached briefs. It reproduced all 48 holds on invalid cases. The earlier audit could not rule out a verifier that rejected every file.

All 12 structurally valid synthetic ZIPs passed their file checks. Eleven had only a registered destination and received a small JSON member. One had a full member layout. It passed that layout check and remained on hold for a separate check. This distinguishes two questions an operator needs to ask. Can the file be read, and do the numbers satisfy the brief? These controls exercise only the first question. Four listed paths remain unmatched.

## Local Gemma calibration

One local `google/gemma-3-4b` model ran via LM Studio under the alias `atlas-ple-gemma` with a 32,768-token context and a single concurrent request. Both conditions used the same public cooling task, `heat-rejection-life-cycle-cost`, one trial and an eight-call cap. The checks-only grader used no judge model. There were no paid API calls.

The first verified attempt timed out downloading a container dependency. The baseline and a verified retry then failed while applying Harbor's network policy on WSL. All three startup failures are unmeasured. The measured pair used the prior [WSL compatibility adjustment](cooling-pilot.md#budget-and-reproducibility). The isolated local peer tests confirmed denial, explicit allowance and renewed denial. The driver and public manifest matched the pinned kit. The network sidecar configuration differed. These runs are local diagnostics.

| Variant | Score | Calls | Input + output tokens | Evaluator seconds | Format errors |
| --- | --- | --- | --- | --- | --- |
| Baseline | 0 | 3 | 22,234 + 6,109 = 28,343 | 184 | 3 |
| Verified | 0 | 3 | 35,501 + 4,762 = 40,263 | 183 | 3 |

Both runs stopped with `invalid_turns` after three consecutive rejected actions. Neither recorded a file request, preflight, check or repair. The verified run used 11,920 additional tokens with no score change. The study reader validated both measured scores and generated the paired pilot report. The evaluator processes returned exit code 1 at artifact review. Neither run produced a submission-ready package.

This pair never reached the stage needed to measure the benefit of independent review. A subsequent constrained intake request read a fictional survey on its first call with zero format errors.

## Follow-up on structured recovery

On the same cooling task we tested source `6019c72046adc2ec2fd2f277e962d68e55465fca` in local condition `e7ca5f442da223b36aabc541e5207dbc0fdb5040`. We kept the local model, eight-call cap, cached task, WSL compatibility adjustment and checks-only grader. We enabled `--structured-turns` in verified mode, used text only and capped replies at 1,200 tokens. The controller requested structured output on four calls. One model supplied all turns.

The study reader validated a score of **0.000** after 234 seconds and 92,301 input plus 5,232 output tokens. We recorded four format errors, 16 file requests, 16 checks, two preflights and two requests for corrections. Neither preflight passed. A request count alone cannot establish a successful read. This time the run stopped at the call budget. Artifact review returned exit code 1 because there were no files to accept. No judge model ran.

This run reached a later failure without improving the score. Several settings changed at once. Keep this result separate from the earlier pair in the workspace and the planned 29-task comparisons. The newer public kit `40357c96` retained the same development set. Its local cancellation check with the smoke task disabled reported `ready: false`.

## Did the agent turn a request into a file?

The [four local runs](evidence/gemma-authoring.json) used one Gemma 3 4B model in LM Studio, one attempt each on the same cooling brief, the same WSL adjustment and the same checks-only grader. They retained the eight-call limit, 1,200-token response limit and text-only setting. Each row has its own source and generated condition commit. An early setup check without a local placeholder stopped before inference and is excluded. The [export helper](authoring_comparison.py) verified the official task scores, captured revisions and token counts. It does not establish that a single code change caused a difference.

| Protocol | Source | Calls | Tokens | Seconds | Write requests | Scripts with exit code 0 | Preflights passed | Score |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Structured recovery | `6019c72` | 8 | 97,533 | 234 | 0 | — | 0 / 2 | 0.000 |
| Python modules | `747b74d` | 8 | 88,877 | 74 | 7 | 0 / 7 | 0 / 2 | 0.000 |
| Syntax guidance | `724b03f` | 4 | 40,162 | 85 | 0 | — | — | 0.000 |
| Grouped lines | `8b33884` | 6 | 65,907 | 166 | 1 | 0 / 1 | 0 / 1 | 0.000 |

A write request can create a temporary script. An exit code of zero means that the process finished successfully. The independent verifier reopens the actual deliverable. Only the task grader supplies the score. A dash denotes no corresponding attempts or counter.

The recovery run repeated the same directory listing four times. Its two requests for corrections led to no recorded writes. The next run produced seven syntactically valid JSON messages containing invalid Python. Each script failed before producing a deliverable. A code example and a repeat guard then produced three rejected replies before any script could run. A separate read-only local replay found a formatting discrepancy. Gemma grouped adjacent Python lines inside JSON strings. The old parser rejected this representation. No replayed code was executed or scored.

The final run kept the physical line bounds while accepting grouped lines. One module reached the task container and failed on a missing `pandas` import. Three calls hit the reply limit. No issued package passed preflight. All four runs earned a measured zero and the kit refused the incomplete artifact sets. None counts toward the planned matrix.

Before scaling, test a small file workflow using available task-side libraries, verify the output independently, and confirm the grader can read it. The task container has its own Python environment. Adding packages to the harness environment alone cannot resolve a task-side import.

In a separate packaging check we used the unmodified [PLE kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) on Atlas `8b33884693b8150fb63caccd35378061421219fc`. Validation passed and the build produced a 194 MiB bundle in 569 seconds. The sponsored model check still needed `MODEL_PROXY_URL` and `MODEL_PROXY_KEY`. The artifact check found none of the 29 required task results. This build did not run inference.

## Changes after the last scored trial

The next local worker prompt asks for standard library tools, optional import checks and a smaller step after an incomplete response. [Scripted regression tests](../tests/test_module_recovery.py) simulated a missing import with and without a truncated reply and reached the real ZIP preflight and a mock review. Separately, an isolated non-root Docker process ran the fixed CSV example without third-party packages, wrote 10.0 metres to a ZIP and read the result back. That process ran with a read-only root, temporary storage, no host mounts and no external network. This confirms the example works. The model has yet to demonstrate it can choose that recovery on the cooling task. These changes have no PLE score.

For another run, use the [study guide](README.md) and preserve every startup failure separately. Measure successful action parsing, first file access, first completed deliverable, verifier entry, score and elapsed time before scaling. Keep all scores, including zeros. A one-task comparison cannot establish cross-model generalization, a score versus cost curve or winning odds.
