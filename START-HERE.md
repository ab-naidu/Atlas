# Test Atlas Caliper on your laptop

Extract the **entire** Atlas workspace ZIP into a new folder. Find `Atlas.py` and `requirements.txt` together. Use the built-in synthetic schedule first. The local tests need no API key, `.env`, Hugging Face access, Docker, WSL or Kaggle account. Keep your local browser URL private.

## 1. Try the sample

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once. Open a new terminal in this folder. The first launch may download Python 3.12 and the project libraries.

- **Windows** — Double-click **Start Atlas.cmd** and choose **1**. If you already use Python and prefer a virtual environment, see the [PowerShell setup](deploy/workspace/README.md#start-from-a-source-checkout-or-source-zip).
- **Terminal** — Run the command below from the extracted folder. The command is the same in PowerShell, macOS Terminal and Linux shells on systems with compatible Python packages.

```sh
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py
```

1. **Findings** should flag P-02. Three lengths of 1.8 m total 540 cm. The sample records 54 cm.
2. Open **Roles**. Select a role to inspect inputs, evidence and handoffs. The **PLE competition** view explains how one agent uses six roles. This first review runs Python checks with **0 model calls**.
3. Choose **Recheck copy**. The corrected copy should pass all five checks. The original stays on hold. **Download ZIP** exports the selected report.
4. Open **Benchmarks** and find **Did the agent write and run code?** Compare **Python modules** with **Grouped lines**. The table shows actual local model tests. The ZIP checks farther down use synthetic data. Reading either section makes no model calls.
5. Press **Ctrl+C** in the terminal before switching modes. Closing the browser leaves the server running.

## 2. Test all six roles with Gemma

Install and open [LM Studio](https://lmstudio.ai/download). In a new terminal, run [the model download command](https://lmstudio.ai/docs/cli/local-models/get) once and confirm that the model key appears in the installed list.

```sh
lms get google/gemma-3-4b
lms ls
```

Choose a model format your machine can load. The workspace uses one model with an 8,192-token context and one request at a time. The original test laptop used an RTX 5060. Atlas has no GPU model requirement. If the model does not fit, use the sample in step 1.

Leave the LM Studio local server stopped for a fresh run. Atlas starts it on loopback. If another application owns a running server, see [how to reuse a matching model](deploy/workspace/README.md#local-gemma).

Choose **2** in the Windows launcher or run the following command.

```sh
uv run --python 3.12 --with-requirements requirements.txt python Atlas.py --lm-studio
```

**The automatic example still uses Python only.** Select **Gemma 3 4B · Local AI** under **Review mode**, approve the sample evidence and click **Run review**. In **Roles**, check for six accepted observations. Check the per-role token counts in **Activity**. A completed workflow with skipped observations is only a partial model test. The P-02 discrepancy should remain on hold.

Intake, Drawing and Spreadsheet summarize evidence. General engineering, App and Reviewer select recorded findings or request human review. Python verifies quantities and controls the final checks. The sample contains no drawings. See the [agent map](qa/agent-map.png) and [context guide](KT.md#how-many-agents-run).

## 3. Run the automated comparison

Stop the previous workspace with **Ctrl+C**. Choose **3** in the launcher or run this command. It uses synthetic inputs in temporary folders and calls local Gemma up to 18 times.

```sh
uv run --python 3.12 --with-requirements requirements.txt python scripts/check_local_model.py
```

| Case | Expected Python and assisted results |
| --- | --- |
| Wrong row, 25 m cap | `hold` |
| Corrected rows, 25 m cap | `checked` |
| Corrected rows, 20 m cap | `hold` |

A passing comparison exits with code 0 and reports six accepted observations per case. It checks that verification and proposed corrections agree. Model wording, flags, speed and token use can vary. See [measured examples](qa/local-gemma.md).

## Troubleshooting

- **The old pipe calculator appears.** Check that you extracted the full workspace ZIP. Close the old tab and use the new address printed by `Atlas.py`.
- **`uv` or `lms` is missing.** Reopen your terminal after installation. Open LM Studio once and check [its CLI setup](https://lmstudio.ai/docs/cli).
- **Gemma is missing or cannot load.** Check `lms ls` for `google/gemma-3-4b`, `lms ps` for active models and `lms server status` for the server. The name used during a review is `atlas-caliper-gemma`.
- **Sharing a test result.** Send only the synthetic comparison output after checking it for private details. Keep project files, model logs, keys and session URLs private.

This workspace is a local, single-operator review tool. Running these samples provides no competition score. The [PLE study](research/README.md) uses separate infrastructure.
