# Atlas Caliper

Atlas Caliper is a Python agent harness for [Physical-Engineering’s Last Exam (PLE)](https://github.com/google-research/ple). We study whether rubric scores reflect the usability of the files an agent delivers.

**10 of 14 positive local grades involved an invalid Word document.** On the spillway task, Gemma scored 0.919 and Qwen scored 1.000. Both saved plain text with a `.docx` extension. Each file matched the copy received by the evaluator. The [task records](research/evidence/729e278-local-pair.json) report file checks separately from scores. We did not assess the file format for the other four positive grades.

[Start on a laptop](START-HERE.md) | [Developer guide](DEVELOPMENT.md) | [Run PLE tasks](research/ple-setup.md)

## Method

One agent uses **six roles** and a shared model-call budget. Intake records the requested outputs and constraints. The controller routes work among Drawing, Spreadsheet, Project app and General engineering. These roles pass source references, units, file paths and observations through a task record.

Python reopens saved files and checks supported requirements. A failed check can send the work back for repair. When checks pass and calls remain, the Reviewer examines the brief and selected evidence in a fresh conversation with the same model.

![Atlas verification loop showing role routing, Python file checks, review and repair under a shared budget](research/figures/architecture.png)

File structure is only one test. In an [earlier cooling study](research/cooling-pilot.md), all three workbooks opened, yet the evaluator found no usable sheet data. The [verification guide](research/verification.md) describes the checks for table rows, quantities, units and engineering constraints.

## Local evaluation

We used the same 29 development briefs and an eight-call cap per task. The [frozen study](research/README.md#local-study-at-729e278) recorded 52 of 58 possible grades. Both means below use only the **25 tasks graded for both models**.

| Worker | Graded tasks | Paired mean (n=25) | Mean worker tokens (n=25) |
| --- | ---: | ---: | ---: |
| Gemma 3 4B | 27/29 | 0.203 | 37,853 |
| Qwen3 4B Instruct | 25/29 | 0.213 | 43,896 |

Qwen used 16% more input and output tokens for a 0.010 higher mean score. Token counts exclude setup and grading. See [scores versus tokens](research/figures/local-score-vs-tokens.png) and [Gemma outcomes across all 29 tasks](research/figures/local-failure-breakdown.png).

### Limitations

- **Evaluation setup.** We modified task definitions to use cached Docker images. Gemma 3 4B graded rubric items for both workers, which may favor its own outputs.
- **Coverage.** We kept missing grades distinct from zeros and excluded [recovery runs under changed conditions](research/recovery-729e278.md). The comparison supports neither a full 29-task mean nor a model ranking.
- **Scope.** We tested one call budget without a matched baseline. These local scores cannot tell us whether verification or more calls improve performance. Official competition performance remains unmeasured.

## Reproduce the analysis

From the repository root, use [uv](https://docs.astral.sh/uv/) to regenerate both plots and print the paired means from the committed records. This step needs no model, API key or dataset access.

```sh
uv run --python 3.11 --with matplotlib python -m research.paired_figures --out local-runs/paired-figures
```

We measured [`729e278`](https://github.com/ab-naidu/Atlas/commit/729e278351c1439a036cae7480acb125489ef599) in the frozen 29-task study. We later added a [guarded Word writer](docx_output.py) and corrected [local Gemma message formatting](model_client.py). We tested [Word output](tests/test_docx_output.py) and [message formatting](tests/test_structured_turns.py) separately offline. Neither change was scored in the frozen study. See the [study protocol](research/README.md#running-the-local-comparison) for new trials.

## Run tests

```sh
uv run --python 3.11 --with-requirements requirements.txt --with pytest --with pyyaml --with matplotlib python -m pytest -q tests research/test_study.py research/test_paired_figures.py
```

[Role handoffs](DEVELOPMENT.md#how-context-moves-within-one-ple-task) · [Local demo](START-HERE.md) · [Deployment](deploy/README.md) · [Browser tests](qa/README.md) · [Apache 2.0 license](LICENSE)
