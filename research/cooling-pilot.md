# Cooling-system pilot

The earlier Atlas agent, then named FieldCheck, earned **0.000 out of 1.000** on one run of the public `heat-rejection-life-cycle-cost` task. The evaluator marked the result measured and the run status OK. The verifier received a ZIP and reported zero gradable items. This pilot predates the [local cooling comparisons](evaluation-41836f9.md) and the [separate memo diagnostic](evidence/729e278-memo.json).

| Measurement | Result |
| --- | ---: |
| Official trial duration | 206 seconds |
| Model requests with reported usage | 12 of 12 |
| Input tokens | 186,431 |
| Output tokens, including reasoning | 10,122 |
| Estimated model usage cost | US$0.28 |
| Deliverables in the submitted ZIP | 8 |

## Where the run lost credit

The ZIP contained three XLSX workbooks, three DXF drawings, a CSV and a Markdown file. The verifier located the workbooks for both evaluated sites but reported missing or empty sheets for each. The package passed ZIP integrity checks. All three workbooks declared six sheets. Each had the same sheet row counts of 3, 1, 2, 2, 1 and 1. The verifier did not identify the particular cell, sheet layout or parser behavior responsible, so the 0.000 gives no evidence about the accuracy of the hydraulic or financial calculations.

The first attempt to reopen the declared ZIP found no file. The worker subsequently created it, but the 12-request allowance expired before the independent review finished. We changed preflight to count populated rows on each sampled worksheet and flag a row of labels when it is the only populated row. Replaying that check offline on the original ZIP covered all 18 sheets, reported nine single-row sheets and raised six possible header-only warnings. The development score for the original run remains 0.000. Assessing a score gain requires a new matched run.

The PLE paper’s cooling-system example ties the 25-year cost decision to the thermal load and hydraulic limits. Those are the substantive checks to examine once the package can be graded. Han et al. also found that 70.4% of zero-scoring runs had delivered files, which makes a captured ZIP a poor proxy for success. The public PLE site’s leaderboard aggregates three trials per configuration across 56 hidden tasks. This pilot measures one public task under a different budget. [PLE paper, Figure 1D and §5.3](https://arxiv.org/html/2610.30537v2) · [Official PLE benchmark](https://ple-bench.com/)

## Budget and reproducibility

The pilot used `openai/gpt-6.1-terra` at the default service tier with text-only input, a shared 12-request limit, and a ceiling of 8,192 completion tokens per request. The task has a deterministic grader and used zero judge requests. OpenAI reported 186,395 cache-write tokens, 36 ordinary input tokens, zero cache reads, and 10,122 output tokens. At published standard rates and the default 30-minute cache lifetime, the estimated charge is **US$0.28364** before any account-specific billing adjustments. This estimate uses the API usage records. The provider invoice was not checked. [Terra model pricing](https://developers.openai.com/api/docs/models/gpt-6.1-terra) · [Prompt-cache billing](https://developers.openai.com/api/docs/guides/prompt-caching)

| Reproduction detail | Value |
| --- | --- |
| FieldCheck base commit | `f39de7af7978e9523838a2af1ea6060f650f9a40` |
| Isolated pilot commit with spending guard | `b3be1fc78574c4edbc1f6543ff84f76b117fa074` |
| Official kit revision | `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2` |
| Public dataset revision | `cff3e546812e6528c2671ee3a513136254361d78` |
| Ubuntu results | `~/fieldcheck-runs/openai-pilot-f39de7a/run-wsl/results.json` |

The initial launch failed during network isolation before any OpenAI connection. The measured run used a pilot-local WSL compatibility change to Harbor’s network sidecar that derives local destinations from the container’s routing tables. Local tests exercised allowed and blocked traffic. The evaluator driver and deterministic grader were unchanged. The pilot’s OpenAI development model and text-only configuration differ from the sponsored target declared for competition.
