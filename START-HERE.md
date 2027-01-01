# Test Atlas Caliper on your laptop

**Start with the sample on `main`.** It opens a private browser workspace and checks a synthetic pipe schedule. Install Git and uv, then run the three commands below. Only the last option needs access to the Physical-Engineering’s Last Exam (PLE) dataset.

| What you want to test | What you need | Expected result |
| --- | --- | --- |
| [Try the web app](#try-the-web-app) | uv, browser, full source folder | Find a unit error and verify a corrected copy |
| [Use local AI](#use-local-ai) | Add LM Studio and Gemma 3 4B | Inspect six role observations and usage |
| [Check the submitted harness](#check-the-submitted-harness) | Git and uv | Run 17 tests with scripted replies |
| [Evaluate real PLE tasks](research/ple-setup.md) | Personal dataset approval, read token, Docker, PLE kit and a model endpoint | Run a development task and inspect its grade |

The first three options require **no PLE approval, API key, `.env` file, Docker, WSL or Kaggle account**. First use needs an internet connection for packages and, if selected, model weights. Keep credentials out of the repository.

## Try the web app

Install [Git](https://git-scm.com/install/) and [uv](https://docs.astral.sh/uv/getting-started/installation/). On Windows with WinGet, skip any tool you already have and then reopen PowerShell.

```powershell
winget install --id Git.Git -e --source winget
winget install --id astral-sh.uv -e
```

In PowerShell, macOS Terminal or a Linux shell, start from the directory where you want to keep Atlas. uv can install Python 3.12 and the required libraries. Use a platform with compatible Python packages.

```sh
git clone https://github.com/ab-naidu/Atlas.git
cd Atlas
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py
```

Already have the repository? Open the folder containing `Atlas.py` and `requirements.txt` and run only the last command. To skip Git for the demo, [download the source ZIP](https://github.com/ab-naidu/Atlas/archive/refs/heads/main.zip) and extract **all** files first. Windows users can double-click **Start Atlas.cmd** and select **1**. A [Python virtual environment](deploy/workspace/README.md#start-from-a-source-checkout-or-source-zip) also works.

Keep the terminal open. If the browser does not open, copy the new `http://127.0.0.1:…` address from the terminal into your browser. The address is private to that session.

1. In **Findings**, open **P-02**. Three sections of 1.8 m should total **540 cm**. The schedule records **54 cm**, so the review is on hold.
2. Open **Roles** and select a role to inspect its inputs, evidence and handoffs. Expect **0 model calls**. The **PLE competition** diagram explains the competition agent without launching it.
3. Return to the review and choose **Recheck copy**. The corrected copy should pass all five checks. The original remains on hold. **Download ZIP** exports the selected report, including HTML, JSON and CSV files.
4. Open **Benchmarks** to see recorded experiments. Viewing the charts makes no model calls.
5. Press **Ctrl+C** in the terminal to stop the server before changing modes. Closing the browser alone leaves it running.

For your own test, choose **New project**, add a trusted synthetic CSV, describe the units and limits, and select **Run review**. See [supported columns, file types and limits](deploy/workspace/README.md#supported-evidence) before uploading anything. A passing report covers the declared checks only. A human still reviews the engineering decision.

## Use local AI

Install and open [LM Studio](https://lmstudio.ai/download) once. Check its [hardware requirements](https://lmstudio.ai/docs/app/system-requirements). On Windows, LM Studio recommends at least 16 GB of RAM and 4 GB of dedicated video memory. Atlas does not require a particular GPU. Use the Python sample if the model does not fit.

Open a new terminal in the Atlas folder, [download the model](https://lmstudio.ai/docs/cli/local-models/get) once and confirm `google/gemma-3-4b` appears in the list. This downloads a model, separate from the gated engineering tasks.

```sh
lms get google/gemma-3-4b
lms ls
```

For a fresh session, leave the LM Studio local server stopped. Atlas starts it on loopback with an 8,192-token context and one request at a time. If another application owns a running server, follow [the model reuse instructions](deploy/workspace/README.md#local-gemma). Choose **2** in the Windows launcher or run the following command.

```sh
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py --lm-studio
```

The automatic example still runs Python only. Under **Review mode**, select **Gemma 3 4B · Local AI**, approve the sample evidence and click **Run review**. In **Roles**, look for six accepted observations. Check token counts in **Activity**. Skipped observations indicate a partial model test. P-02 should still be on hold.

One agent uses six roles. Intake, Drawing and Spreadsheet summarize available evidence. The sample contains no drawings. General engineering, App and Reviewer select recorded findings or request human review. Python checks the quantities. See the [role diagram](qa/agent-map.png) and [developer guide](DEVELOPMENT.md#how-many-agents-run).

### Run the automated comparison

Stop the workspace with **Ctrl+C**. Choose **3** in the launcher or run this command from the Atlas folder. It uses synthetic inputs in temporary folders and calls local Gemma up to 18 times.

```sh
uv run --python 3.12 --with-requirements requirements.txt python scripts/check_local_model.py
```

| Test | Expected result with and without Gemma |
| --- | --- |
| Wrong row, 25 m cap | `hold` |
| Corrected rows, 25 m cap | `checked` |
| Corrected rows, 20 m cap | `hold` |

A passing comparison exits with code 0 and reports six accepted observations per case. It compares checks and proposed corrections. Model wording, flags, speed and token counts can vary. See [previous measurements](qa/local-gemma.md).

## Check the submitted harness

The default `main` branch contains post-study changes. For the submitted version, open a **new terminal in the parent directory** and use a separate checkout. These tests use scripted model replies and real file checks. They exercise the agent loop without fetching the dataset.

```sh
git clone --branch ple-competition-729e278 --single-branch https://github.com/ab-naidu/Atlas.git Atlas-Competition
cd Atlas-Competition
git switch --detach c3b79d7e99df5596e029a86cd846f9a6f51b684c
git rev-parse HEAD
uv run --python 3.12 --with-requirements requirements.txt --with pytest python -m pytest -q tests/test_harness.py
```

Confirm [the full commit](https://github.com/ab-naidu/Atlas/tree/c3b79d7e99df5596e029a86cd846f9a6f51b684c) and **17 passed**. For the current `main` branch, see the [complete test suite](README.md#run-tests) and [Playwright browser checks](qa/README.md).

## Evaluate real PLE tasks

Use the [PLE setup guide](research/ple-setup.md) for the separate Linux or WSL environment. It covers individual Hugging Face approval, where to store `HF_TOKEN`, a token access check, Docker, worker and judge settings, a one-task trial and the full development set. Cloud calls can cost money. The laptop demo and scripted tests generate no competition score.

## Troubleshooting

- **Cannot find Atlas.py or the old calculator opens.** Check your working directory and extract the whole source ZIP if applicable. Close the old tab and use the latest address printed by Atlas.
- **`uv` or `lms` is missing.** Reopen the terminal after installation. Launch LM Studio once and check [CLI setup](https://lmstudio.ai/docs/cli).
- **Gemma cannot load.** Check `lms ls` for the model, `lms ps` for loaded models and `lms server status` for conflicts. The workspace uses the alias `atlas-caliper-gemma`.
- **Sharing test results.** Share only reviewed synthetic results, the tested Git SHA and the failing step. Keep keys, project files, model logs and private browser URLs on your machine.
