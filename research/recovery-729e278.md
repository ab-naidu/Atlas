# Local recovery diagnostics

Recorded 2026-12-31 03:09 UTC.

The [original local comparison](evidence/729e278-local-pair.json) retains 52 grades:
27 Gemma and 25 Qwen. These diagnostics examine its six missing task-model cases.
They produced **6 separate grades out of six cases** under the changed conditions below.
They are excluded from the paired means and figures. No full 29-task mean is claimed.

Source `729e278351c1439a036cae7480acb125489ef599`, PLE kit `40357c967e22240509792623c54ffd4a61e044d3`, dataset `a10b6d1b56534e2b029615b9df903e13d0a20ad7`.
Both workers are local four-billion-parameter models. Gemma 3 4B grades rubric items.
There were no paid API calls. [Sanitized records and evidence hashes](evidence/729e278-recovery.json)

| Task | Worker | Diagnostic score | Changed condition |
| --- | --- | ---: | --- |
| backfeed-energization-reply | Qwen3 4B Instruct | 0.032787 | Kit-shortened judge evidence |
| pre-application-capacity-response | Qwen3 4B Instruct | 0.307692 | Exact saved candidate; constrained auxiliary score |
| solar-supplemental-review | Gemma 3 4B | 0.000000 | PostgreSQL 13 and pre-created service account |
| solar-witness-test-package | Gemma 3 4B | 0.000000 | PostgreSQL 13 and pre-created service account |
| solar-supplemental-review | Qwen3 4B Instruct | 0.220779 | PostgreSQL 13 and pre-created service account |
| solar-witness-test-package | Qwen3 4B Instruct | 0.940299 | PostgreSQL 13 and pre-created service account |

2 solar outcomes followed a worker HTTP 400 error. Their evaluator-recorded
zeros retain the unsuccessful worker ending and are excluded from the main comparison.

## Backfeed evidence window

The original judge input exceeded the local 32,768-token context. A narrow adapter
translated LM Studio's counted overflow into the error understood by the pinned
kit. The kit retained 67,933 of 273,012 characters in the database rendering,
with one cut. The final message and original candidate files were unchanged.
This changes evidence coverage, so the 0.032787 grade is a separate diagnostic.
The unsuccessful earlier adapter attempt remains preserved.

## Pre-application saved candidate

The initial application replay changed its exported comments text, so the strict
request allowlist rejected it. That attempt was stopped. The follow-up mounted
the exact original candidate read-only and ran the pinned grader in an isolated
container, without rebuilding the application state or creating a kit export.

Only criterion 8's auxiliary numeric score was restricted to hundredths in the
allowed 0..1 range. The reply was forwarded unchanged. The primary metric uses
weighted pass booleans; an independent calculation matched 0.307692 after rounding.
The schema change can affect generation and does not establish an unbiased judge.

## Solar application repair

Both original solar environments failed before either worker ran. Their saved
application databases required PostgreSQL 13. Adding that version exposed a second
startup failure: the service account was created after the task's access restrictions
were applied. That failed attempt was stopped. New derived images added PostgreSQL 13
and created only the OpenProject service account before startup. The existing task
logic then grants that account access while keeping the model user excluded from
the protected application directory. Image lineage and staged files were checked.
Live probes in the repaired Gemma supplemental-review container confirmed that
OpenProject could read its configuration while the model user could not read the
protected application startup script.
The original verifier base, task briefs, rubrics and frozen eight-call worker
entries were retained. Each model's evaluator attempted the same two tasks serially on the laptop.

## Reading these results

An evaluator-recorded zero after a worker error remains a zero, with that ending
explicitly marked in the evidence. It is not evidence of a successful worker run
and cannot pass the main comparison's successful-ending gate.
Evaluator exit codes are retained separately: the kit can save grades and still
return a nonzero code after its artifact review.

Copies and hashes preserve the original files and failed attempts. Missing grades
remain missing in the original study. These results diagnose local evaluator and
judge compatibility; they do not establish official competition performance,
verification ablation, budget scaling or production acceptance.
