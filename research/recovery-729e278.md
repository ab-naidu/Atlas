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

## Why both Gemma solar requests failed

Both original solar environments failed at startup. After the database and service account repair, Gemma could begin each task. Its second model request failed in both cases. The local server recorded a system message followed by two consecutive user messages and an error requiring alternating roles. The two user messages carried the brief and the project record. This was a chat template error before grading.

For the follow-up we kept the frozen entry, repaired application images, eight-call limit, task definitions and local judge. An adapter applied the [Gemma formatting function](../model_client.py) at the endpoint. It joined adjacent user content with a blank line, preserving the original order. No system or assistant turn was added. The judge's already alternating input stayed unchanged. The original HTTP 400 attempts remain in the table above. We tested the [formatting fix](../tests/test_structured_turns.py) separately offline and did not score it in the frozen 29-task study.

### Local Gemma follow-up on January 1, 2027

Gemma used all eight calls on each task. Each first request was already compatible. The adapter joined adjacent user messages on the next seven calls per task, for 14 of 16 worker requests in total. All 16 returned HTTP 200. Supplemental review used one Intake, two Spreadsheet and five App calls. Witness testing used one Intake, two Drawing and five App calls. Each recorded two checks and two repair requests. Neither reached Reviewer. A repair request does not prove a file changed.

| Task | Worker tokens, input + output | Passed criteria | Weighted points | Local score |
| --- | ---: | ---: | ---: | ---: |
| Solar supplemental review | 20,243 + 3,357 | 22/22 | 77/77 | 1.000 |
| Solar witness test package | 26,028 + 2,935 | 0/34 | 0/67 | 0.000 |

For supplemental review the grader used a 972-byte Markdown file and a 929-byte text file. Gemma graded its own work. We checked the two file sizes, unique criterion IDs and weighted pass calculation. No independent engineer has validated the answers.

For witness testing, the verifier bound no files to the 30 criteria that required a rendering. It recorded those as `not_rendered` and failed the four programmatic checks. We do not infer that the entire workspace was empty. This zero followed a completed worker run and differs from the earlier HTTP failure zero.

The evaluator exited 0. Both scores matched the saved grade, results and export. The [sanitized retry record](evidence/729e278-solar-retry.json) includes the adapter and client fingerprints, call counts and original failure reference. Both retries used local inference only. They cover the same two cases under changed conditions, so the original 52 grades, six recovery records and 25-task means remain unchanged.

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
