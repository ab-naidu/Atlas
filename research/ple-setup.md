# Test Atlas on the PLE development set

The [laptop demo and scripted tests](../START-HERE.md) are enough to check an installation. Continue here only to run real Physical-Engineering’s Last Exam (PLE) tasks. The public repository includes the harness. Hugging Face controls access to the task inputs and graders.

| Goal | Data access | Model access |
| --- | --- | --- |
| Validate the submitted files in step 1 | None | None |
| Check dataset access in step 2 | Personal read token | None |
| Run a new local Gemma experiment | Approved dataset access | A local endpoint reachable from Docker and the kit’s `MODEL_API_KEY` setting |
| Exercise the submitted model configuration | Approved dataset access for development tasks | A proxy serving Gemini 4 Neon. Inference can cost money. |

## 1. Set up a separate environment

Use Bash on Linux. On Windows, use Ubuntu in **WSL 2** with Docker Desktop integration enabled. Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) inside Linux and clone under your Linux home directory. A Windows checkout under `/mnt/c` can have incompatible line endings or symlink settings.

Use a fresh directory and the same shell for the commands below. They keep the research checkout, submitted entry, kit and run outputs separate. If any command fails, resolve it before continuing.

```bash
umask 077
ROOT="$HOME/atlas-ple"
KIT="$ROOT/ple"
ENTRY="$ROOT/Atlas-Competition"
RESEARCH="$ROOT/Atlas"
LOCAL_ENV="$HOME/atlas-ple.env"
mkdir -p "$ROOT/runs"
cd "$ROOT"
git clone --branch main --single-branch https://github.com/ab-naidu/Atlas.git Atlas
git clone --branch ple-competition-729e278 --single-branch https://github.com/ab-naidu/Atlas.git Atlas-Competition
git -C "$ENTRY" switch --detach c3b79d7e99df5596e029a86cd846f9a6f51b684c
git clone https://github.com/google-research/ple.git ple
git -C "$KIT" switch --detach 40357c967e22240509792623c54ffd4a61e044d3
cd "$KIT"
uv run python -m kit validate "$ENTRY"
uv run python -m kit artifacts "$ENTRY"
```

Expect validation to identify `google-cloud/gemini-4-neon`. The artifact inventory for this commit reports **10 usable, 14 empty and 5 missing**. The kit warns about the changed configuration and documentation. These are packaging checks. They neither download the development tasks nor measure a new score.

## 2. Request access and configure a read token

1. Each teammate downloading tasks signs in to their own Hugging Face account and requests access on [Google’s PLE dataset page](https://huggingface.co/datasets/google/physical-engineerings-last-exam). Read and accept the terms. Wait for approval before testing. Use the dataset only as permitted, including the restriction on training.
2. In that same account, open [Access Tokens](https://huggingface.co/settings/tokens). Create a **read** token with access to the approved dataset. A token alone does not grant dataset approval.
3. Create a private file **outside both repositories**. The command below preserves an existing file. If one exists, review it before reusing it. This example uses `~/atlas-ple.env` inside Linux. Use your preferred editor in place of `nano` if needed.

```bash
if [ ! -e "$LOCAL_ENV" ]; then
  (set -C; cat "$RESEARCH/atlas.env.example" > "$LOCAL_ENV")
fi
chmod 600 "$LOCAL_ENV"
nano "$LOCAL_ENV"
```

Uncomment the `HF_TOKEN=` line and paste the token after the equals sign in the editor. Leave unrelated lines commented. Save and close. Do not put tokens in commands, Git, screenshots, issue reports or shared messages. Do not share the dataset cache. The [example template](../atlas.env.example) contains no credentials. The workspace never requires this file.

**Verify access before downloading tasks.** From the kit directory, check the token in this specific file against the dataset. This sends an authenticated request to Hugging Face without printing the token, downloading task files or calling a model.

```bash
cd "$KIT"
uv run python - "$LOCAL_ENV" <<'PY'
import sys
from huggingface_hub import HfApi
from kit.check import read_env_file

token = read_env_file(sys.argv[1]).get("HF_TOKEN")
if not token:
    raise SystemExit("Set HF_TOKEN in the private file.")
HfApi().auth_check("google/physical-engineerings-last-exam", repo_type="dataset", token=token)
print("Dataset access confirmed.")
PY
```

If you get HTTP 401 or 403, check that the line is uncommented, the token is valid, its owner has approval and its scope permits this dataset. Use a fresh shell without conflicting exported keys. No OpenAI or Gemini API key is needed for this check.

## 3. Prepare Docker and the evaluator

Start Docker. For a full run, the [official evaluator guide](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/eval/README.md) recommends allocating at least 6 CPUs and 16.25 GB of memory to Docker Desktop. Allow about 10 GB for base images **plus** space for task images, caches and outputs. Individual task environments can require tens of GB more. Check both the Windows drive and the Docker virtual disk.

```bash
docker info --format '{{.ServerVersion}}'
docker system df
df -h "$HOME"
uv tool install harbor==0.20.0 --with websockets
export PATH="$HOME/.local/bin:$PATH"
harbor --version
```

Use Harbor 0.20.0 with WebSockets. If a compatible installation is already available, skip installation. Run one task at a time first. Keep the evaluator, task containers and their working files isolated from personal and customer projects.

## 4. Choose one model path

### A. Local Gemma on the research branch

This creates a new experimental checkout from `main`. The [study runner](study.py) changes only that copy’s model configuration. It uses the post-study Gemma message fix. This is a different condition from the submitted Neon entry.

On the model host, install [LM Studio](https://lmstudio.ai/download), download Gemma if needed and check for existing sessions. Use an available port and enough memory for the selected context. Stop the Atlas demo before starting a dedicated benchmark session.

```sh
lms get google/gemma-3-4b
lms ps
lms server status
lms load google/gemma-3-4b --identifier atlas-ple-gemma --context-length 32768 --parallel 1
lms server start --bind 127.0.0.1 --port 1234
```

Confirm that `lms ps` shows `atlas-ple-gemma`. This differs from the workspace alias `atlas-caliper-gemma`. A small context may reject long engineering briefs. Record any changes.

**Check Docker connectivity.** Keep LM Studio on loopback. Docker Desktop can route host requests differently from native Linux. The kit translates localhost to `host.docker.internal` inside the worker. On native Linux, or if the container cannot reach the service, follow the [kit’s authenticated gateway setup](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/docs/local-models.md) and use its Docker-reachable address. Do not expose an unauthenticated server to the network.

**Set the local worker credential.** In `~/atlas-ple.env` keep `HF_TOKEN` and add a nonempty `MODEL_API_KEY`. The [pinned PLE kit](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/kit/check.py#L777-L811) requires this setting for `openai-compatible/` workers. Use your local gateway’s key. If your own loopback server accepts requests without authentication and ignores the bearer value, `MODEL_API_KEY=local-only` satisfies the kit’s presence check. This placeholder provides no security. Never reuse a cloud key. Keep paid proxy and judge variables unset for a local-only experiment.

Back in the Linux shell, set `LOCAL_URL` to the reachable OpenAI-compatible base URL ending in `/v1`. The example assumes Docker Desktop can reach the host on port 1234. Do not include credentials in the URL.

```bash
cd "$RESEARCH"
LOCAL_URL="http://localhost:1234/v1"
uv run --python 3.12 --with pyyaml python research/study.py run \
  --entry "$RESEARCH" --kit "$KIT" --out "$ROOT/runs/gemma-one" \
  --model openai-compatible/atlas-ple-gemma --model-base-url "$LOCAL_URL" \
  --env-file "$LOCAL_ENV" --variant verified --cap 8 --structured-turns \
  --tasks data-hall-device-takeoff --trials 1 --attempts 1 --prepare-only
```

Preparation should create `runs/gemma-one/study.json` and print a command. It makes **zero model calls** and does not validate the endpoint. To run the trial, use `cd "$KIT"` and run the printed command once. The selected task uses automated checks and needs no rubric judge. A new attempt needs a fresh output directory.

### B. Gemini 4 Neon on the frozen competition branch

Use a separate private configuration if switching between a local and a paid provider. Set `HF_TOKEN` for development data and add `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` for an authorized proxy serving `google-cloud/gemini-4-neon`. A generic API key alone is insufficient. The [official proxy instructions](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/docs/models.md) explain the Vertex AI project, billing and authentication requirements. Organizer credentials are not included in Atlas.

**Both commands below can incur charges.** Confirm your authorized budget, proxy limits and model access first. The eight-call worker limit does not enforce a dollar ceiling. The first command tests the interface and tools. The second runs one development task.

```bash
cd "$KIT"
uv run python -m kit check "$ENTRY" --env-file "$LOCAL_ENV"
uv run python eval/run.py "$ENTRY" --env-file "$LOCAL_ENV" \
  --tasks data-hall-device-takeoff --trials 1 --attempts 1 --no-export \
  --out "$ROOT/runs/neon-one"
```

## 5. Check the result before all 29 tasks

Open `$ROOT/runs/gemma-one/run/results.json` for path A or `$ROOT/runs/neon-one/results.json` for path B. Check the task ID, `measured`, reward, captured files and any warnings. A measured zero is a score. A missing grade stays unmeasured. A run with no usable files can exit nonzero after recording its grades. Keep the original log and outputs for diagnosis.

For the full set, rubric tasks also need a judge. A local-only run can use the worker endpoint as the fallback judge when no other judge or proxy is configured. Check that the judge can run inside the Docker network. For a dedicated OpenAI-compatible judge, set `JUDGE_BASE_URL`, `JUDGE_API_KEY` and `JUDGE_MODEL` together. A configured sponsored proxy can also handle judging and may charge separately. Confirm the selected judge and any self-judging bias in your report. See [evaluator precedence and network requirements](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/eval/README.md#before-you-run).

- **Local Gemma** — Repeat preparation with `--out "$ROOT/runs/gemma-all"` and omit `--tasks data-hall-device-takeoff`. Run the newly printed command from the kit directory.
- **Neon** — Repeat only the `eval/run.py` command with `--out "$ROOT/runs/neon-all"` and omit `--tasks data-hall-device-takeoff`. Confirm funding for grading and all development tasks first.

Keep `--no-export` to preserve the entry’s existing artifacts. Save the Git revisions, dataset revision, model and judge IDs, settings and any environment changes alongside the results. A fresh download can use a different dataset revision. The [historical study](README.md#local-study-at-729e278) used modified staging for some tasks. New measurements belong in a separate report.

Keep raw inputs, conversation logs, task outputs, environment files and any saved reports private. They remain on disk until you remove them. Stop only model sessions you started. Check `lms ps` and `lms server status` first. For a dedicated session, use `lms server stop` and `lms unload atlas-ple-gemma`. Retain images needed for retries and avoid pruning unrelated Docker projects.
