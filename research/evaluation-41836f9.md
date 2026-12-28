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

The study reader validated a score of **0.000** after 234 seconds and 92,301 input plus 5,232 output tokens. We recorded four format errors, 16 file requests, 16 checks, two preflights and two repair attempts. Neither preflight passed. A request count alone cannot establish a successful read. This time the run stopped at the call budget. Artifact review returned exit code 1 because there were no files to accept. No judge model ran.

This run reached a later failure without improving the score. Several settings changed at once. Keep this result separate from the earlier pair in the workspace and the planned 29-task comparisons. The newer public kit `40357c96` retained the same development set. Its local cancellation check with the smoke task disabled reported `ready: false`.

For another run, use the [study guide](README.md) and preserve every startup failure separately. Measure successful action parsing, first file access, first completed deliverable, verifier entry, score and elapsed time before scaling. Keep all scores, including zeros. A one-task comparison cannot establish cross-model generalization, a score versus cost curve or winning odds.
