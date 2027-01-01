# Private model serving for Atlas Caliper

These are development commands. The competition entry keeps its sponsored model, CPU-only runtime and evaluator-provided key. No local model server, judge credentials, SSH configuration or model weights belong in that entry. The examples use the [PLE local-model guide](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/docs/local-models.md) and [evaluator](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/eval/README.md).

## Configure private credentials

[atlas.env.example](../atlas.env.example) is an empty template. For a Linux or WSL evaluation, run this Bash command from the repository root to create a private copy outside the checkout. It preserves an existing file.

```bash
( set -C; umask 077; cat atlas.env.example > "$HOME/atlas-ple.env" )
```

Uncomment and fill only required variables in that private file. Pass it as `--env-file "$HOME/atlas-ple.env"` to the evaluator. Do not put credentials in the manifest, source, logs or writeup.

| Use | Required access |
| --- | --- |
| Offline verification and QA | No API keys. The optional customer advisor has separate [gateway settings](../deploy/README.md#optional-ai-assistance). |
| Public development tasks | Approved [Hugging Face dataset](https://huggingface.co/datasets/google/physical-engineerings-last-exam) access plus a [read token](https://huggingface.co/settings/tokens) as `HF_TOKEN` or an authenticated local Hugging Face session. |
| Direct OpenAI experiment | `OPENAI_API_KEY` for `openai/<model>`. The harness only falls back to this variable for `https://api.openai.com/v1`. |
| Local or custom model | For the pinned PLE kit, supply the local model base URL and a nonempty `MODEL_API_KEY` for the worker. See [local Gemma configuration](ple-setup.md#a-local-gemma-on-the-research-branch). The standalone Atlas workspace needs neither setting. |
| Local sponsored-model experiment | `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` for a configured gateway. The official Vertex AI option also needs Google Cloud application default credentials, project access and billing on the proxy host. |
| Judged development tasks | For an explicit OpenAI-compatible judge set `JUDGE_BASE_URL`, `JUDGE_API_KEY` and `JUDGE_MODEL`. Record the exact judge across conditions. Check the [fallback rules](https://github.com/google-research/ple/blob/main/eval/README.md). |
| Hosted competition | The organizer injects model settings. Keep the entry free of personal keys. |

## Laptop pilot

This Windows laptop has an RTX 5060 Laptop GPU with about 8 GiB of VRAM and a local Gemma 3 4B model. In PowerShell check for an existing server first. Start the following only on free ports. These commands use [LM Studio model loading](https://lmstudio.ai/docs/cli/local-models/load) and [loopback serving](https://lmstudio.ai/docs/cli/serve/server-start).

```powershell
lms.exe ps
lms.exe server status
lms.exe load google/gemma-3-4b --gpu max --context-length 32768 --identifier atlas-local --ttl 3600
lms.exe server start --bind 127.0.0.1 --port 1234
(Invoke-RestMethod -Uri "http://127.0.0.1:1234/v1/models").data.id
```

Check for `atlas-local` and confirm actual GPU memory usage with `nvidia-smi`. If loading fails, try a smaller context and measure the sum of prompt and completion tokens before increasing the call cap. A short-context run may fail on real engineering documents. Record any changed limits as a separate condition.

### Gemma turn formatting

We used the alias `atlas-ple-gemma`. Load that identifier instead of `atlas-local` for this configuration and select `openai-compatible/atlas-ple-gemma` in the local entry. Gemma's chat template can reject consecutive user messages with HTTP 400. [The model client](../model_client.py) joins adjacent user content for that alias before sending it to LM Studio. The brief, observations and image parts retain their order. An intervening assistant message keeps the turns separate. Other aliases keep their original formatting. We added this fix after the frozen 29-task study and tested it separately offline. We did not score the fix in that study.

Run `python -m pytest -q tests/test_structured_turns.py` to exercise the local request shape offline. A successful HTTP response confirms that the server accepted the request. Task completion and the verifier score require separate checks.

## Missing local rubric grades

Use the [kit's replay procedure](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/eval/README.md) on the original captured files. An absent or extra criterion ID can invalidate an entire judge response. Keep infrastructure failures separate. A completed grade of zero is final.

The local comparison uses ordinary grading first, including the kit's retries and an ordinary `--regrade` if needed. If the remaining judge failures are index mismatches, a second explicit replay may use [LM Studio structured output](https://lmstudio.ai/docs/developer/openai-compat/structured-output) on the judge endpoint alone. Apply the same eligibility rule to each condition. Keep the model, original prompt, token limit and kit fixed. Preserve both pre-replay exports, trial paths and the record of which tasks used the fallback. Disclose the number of constrained replays per condition and compare the shared subset graded without constraints. A decoding constraint can affect the model's decisions even when the instructions are identical.

[The request formatter](judge_format.py) is a library for a local judge server. It starts no service and makes no model calls. Pass the original request body as bytes and supply the known system instructions from the pinned grader independently.

```python
from research.judge_format import format_request

formatted = format_request(request_bytes, expected_system=trusted_grader_instructions)
```

Forward the result only to the same local Gemma judge. Return the model response unchanged to the kit. The formatter reads the rubric header and the declared grade schema, then fixes the length and criterion index at each position. The model still supplies every score, pass decision, reason and evidence field. Keep rejected inputs, invalid replies and unavailable grades out of the measured set. Never fill missing rows or rerun a worker to replace its grade. Check tuple support with synthetic messages before using this option.

### Disk-bound local image reuse

Harbor 0.20 rebuilds a task's agent image from `environment/Dockerfile` during replay even when the pinned PLE kit has already built the same environment as `plebench-task-<id>:<environment-hash>`. For a **separate local-only condition**, [the override helper](../scripts/ple_prebuilt_override.py) can copy the pinned task folders into a private directory and add one `[environment].docker_image` line with the local image's digest reference. The pinned kit, dataset cache and original scored run stay intact. The kit still generates the verifier's `tests/Dockerfile` from the same content-tagged base. Tasks without a pinned image remain unchanged in `--mode all` and can still require a Docker build.

Prepare only after the original run has stopped. Give the helper the original run, parent of the pinned dataset revision, clean kit and a new private output path. Use `--mode failed --expected 4` for the four Gemma judge failures. Use `--mode all --expected 29` for a later complete worker condition. The helper does **not** grade tasks or copy the run. Its manifest records the source revision, kit SHA, original result hash, task file hashes, image IDs and digest references without prompts, deliverables or keys. Run its `verify` command again immediately before any evaluation. Check that each image is present as linux/amd64, each copied task differs only by that one TOML line, and each original staged verifier names the expected `FROM` tag. The `repo@sha256:...` reference is a local Docker `RepoDigests` alias that resolves to the image ID on this daemon; it is not proof that a registry can serve the same digest on another machine. Keep builds and pulls disabled in the control.

The cheap first control uses a unique Docker Compose project with Harbor's prebuilt template: run `config`, then `create --no-build --pull never`, inspect the stopped container's image ID against the manifest, and remove that exact project. This establishes local image resolution without a model, grader or score. A model judge can vary between trials, so equal scores alone are not proof of image equivalence. The first scored continuation is the full four-task replay on a private run copy: the official `--regrade` command has no one-task filter.

The official CLI accepts `--tasks-dir` for a worker run and for `--regrade`. Regrade on a **separate copy** of the original run with `--tasks-dir` pointing to the prepared `tasks/` folder. Keep the prebuilt condition and its manifest separate in reports: `--regrade` retains the earlier run's dataset metadata even when a task-dir override is used. This is a local evaluator staging change, not an unmodified official competition measurement. Never silently merge it with the original condition.

## Optional TPU worker

Use only an already authorized single-host **v6e-8** VM with eight TPU chips and sufficient disk space for the checkpoint. Verify quota, credit coverage, private connectivity and a shutdown plan with the VM owner. No TPU creation is included. Credits can expire and a running VM may continue to accrue charges after inference stops.

In PowerShell connect to an existing Cloud TPU API VM from a network with a private route. Keep this SSH session open. For a Compute Engine managed TPU use that service's SSH configuration for the same loopback forward. [Cloud TPU SSH flags](https://docs.cloud.google.com/sdk/gcloud/reference/compute/tpus/tpu-vm/ssh)

```powershell
$Project = Read-Host "Google Cloud project"
$Zone = Read-Host "TPU zone"
$Vm = Read-Host "Existing TPU VM name"
gcloud.cmd compute tpus tpu-vm ssh $Vm --project=$Project --zone=$Zone --worker=0 --internal-ip --ssh-flag="-L 127.0.0.1:18000:127.0.0.1:8000"
```

In the remote VM Bash session, use an isolated x86-64 Python 3.12 environment. This adapts the [TorchTPU installation](https://docs.vllm.ai/projects/vllm-torchtpu/en/latest/getting_started/installation/) and [v6e-8 reference configuration](https://docs.vllm.ai/projects/vllm-torchtpu/en/latest/deployment/v6e_recipes/) for the [GPT-OSS checkpoint](https://huggingface.co/openai/gpt-oss-120b). Select or capture one model revision before any measurements. Keep the resulting version records with the experiment.

```bash
set -eu
uv venv --python 3.12 "$HOME/atlas-tpu"
source "$HOME/atlas-tpu/bin/activate"
UV_TORCH_BACKEND=cpu uv pip install vllm-torchtpu
uv pip freeze > "$HOME/atlas-tpu/serving.lock"
REV=$(python -c 'from huggingface_hub import model_info; print(model_info("openai/gpt-oss-120b").sha)')
printf '%s\n' "$REV" > "$HOME/atlas-tpu/model-revision.txt"
vllm serve openai/gpt-oss-120b --revision "$REV" --served-model-name gpt-oss-120b \
  --host 127.0.0.1 --port 8000 --tensor-parallel-size 8 --enable-expert-parallel \
  --kv-cache-dtype fp8 --max-model-len 16384 --max-num-batched-tokens 4096 \
  --gpu-memory-utilization 0.92 --async-scheduling \
  --enable-auto-tool-choice --tool-call-parser openai --reasoning-parser openai_gptoss
```

The 16,384-token reference context is a starting point for a connectivity check. Verify supported parser flags with `vllm serve --help` and test representative long prompts plus reserved output capacity before any sweep. A context failure invalidates that calibration. Record the deployed package lock, model revision, sampling settings and context limit. The SSH endpoint on the laptop is `http://127.0.0.1:18000/v1`. Stop serving with Ctrl+C when finished. Closing the tunnel leaves the VM allocated.

## Protect both endpoints on Docker Desktop

In Ubuntu WSL with Docker Desktop integration, set `KIT` to the clean PLE checkout. These commands use the kit's [Caddy gate](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions/local-model/host/Caddyfile). Each gate has a separate key. Docker publishes it only on [host loopback](https://docs.docker.com/engine/network/port-publishing/). `host.docker.internal` must reach the Windows host from each container. Use a trusted private host, since other processes on it can reach loopback. The model servers must accept the corresponding gate credentials.

```bash
KIT="$HOME/atlas-runs/dec27/ple"
RUNS=$(mktemp -d "$HOME/atlas-gates.XXXXXXXX")
printf 'Keep this path for the experiment: %s\n' "$RUNS"
start_atlas_gate() (
  set -euC
  umask 077
  name=$1
  port=$2
  upstream=$3
  MODEL_API_KEY=$(openssl rand -hex 24)
  export MODEL_API_KEY
  printf 'MODEL_API_KEY=%s\n' "$MODEL_API_KEY" > "$RUNS/$name.env"
  docker run --detach --rm --name "atlas-$name-gate" \
    -p "127.0.0.1:$port:8090" -e MODEL_API_KEY \
    -e "MODEL_SERVER=host.docker.internal:$upstream" \
    --mount "type=bind,src=$KIT/sample_submissions/local-model/host/Caddyfile,dst=/etc/caddy/Caddyfile,readonly" \
    caddy:2
)
start_atlas_gate laptop 8090 1234
# Only after the authorized TPU server and tunnel are running
# start_atlas_gate tpu 8091 18000
```

Verify the path from a disposable Docker container before sending a project. The probe requests only the model list, checks for a 401 without authentication and requires the configured model alias. If the probe fails, check Desktop networking, gate credentials, upstream bind address and SSH forwarding. Do not publish an unauthenticated port to the LAN.

```bash
probe_atlas_gate() (
  set -eu
  export MODEL_API_KEY=$(cut -d= -f2 "$RUNS/$1.env")
  docker run --rm -i -e MODEL_API_KEY python:3.12-slim python - "$2" "$3" <<'PY'
import json, os, sys, urllib.error, urllib.request
url = "http://host.docker.internal:" + sys.argv[1] + "/v1/models"
try:
    urllib.request.urlopen(url, timeout=10)
except urllib.error.HTTPError as exc:
    assert exc.code == 401, exc.code
else:
    raise RuntimeError("Unauthenticated model list was accessible")
headers = {"Authorization": "Bearer " + os.environ["MODEL_API_KEY"]}
with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as reply:
    assert sys.argv[2] in {row["id"] for row in json.load(reply)["data"]}
print("Gate and model ID verified")
PY
)
probe_atlas_gate laptop 8090 atlas-local
# probe_atlas_gate tpu 8091 gpt-oss-120b
```

## One cooling task

Start in the root of a clean, committed Linux checkout of Atlas containing this version of the study runner. Use the same kit revision as above. Set up the [gated dataset](https://huggingface.co/datasets/google/physical-engineerings-last-exam) in WSL through the approved Hugging Face login. Install Harbor as specified by the PLE evaluator. The cooling task uses deterministic grading. The configured judge makes no scoring calls on that task.

```bash
ENTRY=$(git rev-parse --show-toplevel)
cd "$ENTRY"
uv run --with pyyaml python research/study.py run --entry . --kit "$KIT" \
  --model openai-compatible/atlas-local --model-base-url http://localhost:8090/v1 \
  --variant verified --cap 12 --tasks heat-rejection-life-cycle-cost --attempts 1 \
  --env-file "$RUNS/laptop.env" --out "$RUNS/cooling" --prepare-only
cd "$KIT"
uv run python -m kit validate "$RUNS/cooling/entry"
uv run python eval/run.py "$RUNS/cooling/entry" --no-export --trials 1 \
  --out "$RUNS/cooling/run" --attempts 1 --env-file "$RUNS/laptop.env" \
  --model-base-url http://localhost:8090/v1 --tasks heat-rejection-life-cycle-cost
```

The last command **starts inference**. Use it only after checking the prepared entry. The launcher preserves a placeholder HTTPS address in the isolated development manifest and passes the private runtime URL via the evaluator's flag. Run a separate directory per attempt and retain failed results. Verify a measured non-zero score from the official grader before advancing.

## Judge and study configuration after the pilot gate

For an explicit laptop judge, put the following in a **new** private environment file in WSL. This example routes the agent to the TPU gate and the judge to the laptop gate. It requires both working gates. For Linux Docker Engine without Desktop, replace the judge hostname with the host's reachable private bridge address and bind the gate on that interface. Keep the server itself on loopback.

```bash
(
  set -euC
  umask 077
  {
    cat "$RUNS/tpu.env"
    printf 'JUDGE_BASE_URL=http://host.docker.internal:8090/v1\nJUDGE_MODEL=atlas-local\n'
    sed 's/^MODEL_API_KEY=/JUDGE_API_KEY=/' "$RUNS/laptop.env"
  } > "$RUNS/tpu-with-judge.env"
)
```

A 4B Gemma judge gives a provisional estimate. Calibrate on rubric examples against independent engineering review and test context capacity before relying on it. Record the alias, resolved model and quantization. Keep one explicit judge across families. An alternate open-weight judge is a separate experiment. Never describe a local result as a leaderboard score.

For a sponsored Neon and self-hosted GPT-OSS comparison, configure `$RUNS/neon-with-judge.env` with the same three `JUDGE_*` settings and the authorized sponsored proxy's `MODEL_PROXY_URL` and `MODEL_PROXY_KEY`. Use a trusted secret manager. Clear unrelated inherited credentials and confirm the example judge is independent of the sponsored proxy. This command only prepares six isolated runs.

```bash
cd "$ENTRY"
uv run --with pyyaml python research/study.py matrix --entry . --kit "$KIT" \
  --out "$RUNS/paired" --model-a google-cloud/gemini-4-neon \
  --model-a-env-file "$RUNS/neon-with-judge.env" \
  --model-b openai-compatible/gpt-oss-120b --model-b-base-url http://localhost:8091/v1 \
  --model-b-env-file "$RUNS/tpu-with-judge.env"
```

The [study guide](README.md) describes matching, grading, and final export. Only a sponsored entry is eligible for the final kit check. Stop gates you started with `docker stop atlas-laptop-gate` and `docker stop atlas-tpu-gate` as applicable. Stop a dedicated LM Studio server with `lms.exe server stop`, then unload `atlas-local` with `lms.exe unload atlas-local`. Keep private env files outside the entry and revoke temporary access after the study.
