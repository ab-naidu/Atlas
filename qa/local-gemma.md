# Local Gemma integration check

On 2026-12-28, Atlas Caliper ran the six workspace roles against an installed Gemma 3 4B model on a Windows laptop through LM Studio. All 18 responses in the final three-case comparison passed validation. Python produced the same checks and proposed file bytes with and without assistance.

## What the model did

Intake, Drawing and Spreadsheet generated short observations from limited evidence. For General engineering, App and Reviewer, Gemma selected a finding ID or requested extra review. Atlas supplied the displayed quantities from its own check records. The reviewer received a fresh view. All cases used synthetic CSV data. The drawing role had no drawing to inspect.

In an early run, unconstrained replies included Markdown instead of JSON. A later run with valid JSON incorrectly claimed 23 m exceeded 25 m and invented a row measurement. Grounding the three numerical roles in verifier evidence prevented those claims. An intermediate version still requested unnecessary review when no edits were required. The final version explicitly states the difference between no row changes, unresolved checks and a passed schedule.

## Final comparison

| Built-in pipe schedule | Python only | Assisted | Selected evidence | Input / output tokens | Assisted time |
| --- | --- | --- | --- | --- | --- |
| 54 cm issued instead of 540 cm, 25 m cap | Hold | Hold | P-02 mismatch and proposed row correction | 1,907 / 115 | 5.64 s |
| Corrected rows, 23 m total, 25 m cap | Checked | Checked | Passing limit, no edit required | 1,877 / 113 | 5.25 s |
| Corrected rows, 23 m total, 20 m cap | Hold | Hold | Exceeded limit, no row edit proposed | 1,878 / 113 | 5.16 s |

Each case ran five deterministic checks and six local model calls. The 18 calls used 6,003 reported tokens in total. There were no paid API calls. The times exclude starting LM Studio and loading weights. Earlier diagnostic runs and the browser check are separate from these totals. These are the same three cases used to refine the prompts. They establish integration behavior on known inputs. They cannot demonstrate a model accuracy improvement, a PLE score or deployment readiness.

![Local Gemma browser review showing the verified P-02 discrepancy](atlas-gemma.png)

## Reproduce

From the repository root with the project Python environment, installed LM Studio CLI and local `google/gemma-3-4b` weights, run the following command. It runs only the built-in schedules, uses temporary storage and prints aggregate results. It returns a failure if outcomes disagree or the evidence changes. Model observations and timing can vary across runtimes.

```powershell
python scripts/check_local_model.py
```

For the optional browser check, first run `python Atlas.py --lm-studio` with the default LM Studio port 1234. In a second terminal use `node qa/live-local.mjs`. This requires the repository `.venv` and [Playwright Chromium](README.md). The test starts its own isolated workspace, confirms consent, verifies the downloaded JSON including per-role usage and writes a synthetic screenshot under `local-runs/customer-qa/`. It uses the already loaded local model. Finish by pressing Ctrl+C in the first terminal. The default offline test suite makes no live model requests.
