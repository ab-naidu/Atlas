"""Run three known-answer schedule comparisons on installed local Gemma. No external model."""
from base64 import b64encode
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deploy.workspace_jobs import SAMPLES, Workspace
from deploy.workspace_agents import NUMERIC_ROLES, ROLES, observation_choices
from deploy.workspace_lmstudio import local_gemma


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def compare(model, folder):
    _require(model.public()["local"] and model.structured and model.cap == model.incoming == model.outgoing == 0,
             "This comparison requires a zero-price local model.")
    ws = Workspace(folder, {model.name: model})
    sample = SAMPLES["pipe"]
    corrected = sample["csv"].replace("1.8,3,54\n", "1.8,3,540\n")
    results = []
    for case, text, limit, expected, differing in [
        ("row_error", sample["csv"], 25, "hold", [3]),
        ("corrected", corrected, 25, "checked", []),
        ("limit_exceeded", corrected, 20, "hold", [0]),
    ]:
        pair = []
        for assisted in (False, True):
            key = ws.start({
                "project": "Synthetic comparison " + case,
                "brief": sample["brief"].replace("25 m", f"{limit} m"),
                "model": model.name if assisted else "local", "consent": assisted, "save": False,
                "files": [{"name": sample["file"], "data": b64encode(text.encode()).decode()}],
            })
            ws.worker.join()
            pair.append(ws.read(key))
        (control, original), (run, proposals) = pair
        _require(len(control["checks"]) == 5 and control["status"] == expected
                 and control["usage"]["calls"] == 0 and control["checks"][-1]["observed"] == 23
                 and [c["row"] for c in control["checks"] if c["status"] != "pass"] == differing,
                 "Unexpected deterministic control.")
        _require(control["checks"] == run["checks"] and control["repairs"] == run["repairs"]
                 and original == proposals and len(proposals) == (case == "row_error"),
                 "Assisted run changed the verifier output.")
        events, usage = run["events"], run["usage"]
        _require([e["role"] for e in events] == list(ROLES) and usage["calls"] == 6
                 and usage["usd"] == 0 and not usage["incomplete"]
                 and all(e.get("advisory") == "accepted" and e.get("note") for e in events),
                 "Not all six local observations were accepted.")
        for field in ("input", "output"):
            _require(usage[field] == sum(e["tokens"][field] for e in events) > 0, "Token counts disagree.")
        for event in events:
            if event["role"] in NUMERIC_ROLES:
                options = observation_choices(event["role"], control)
                _require(options.get(event.get("focus")) == event["note"], "Unverified numeric observation.")
        results.append({"case": case, "control": control["status"], "assisted": run["status"],
                        "checks": len(run["checks"]), "mismatch_rows": differing, "usage": usage,
                        "notes": len(events), "flags": [e["role"] for e in events if e["flag"]],
                        "focus": {e["role"]: e["focus"] for e in events if "focus" in e},
                        "duration_ms": run["duration_ms"]})
    return results


def main():
    with TemporaryDirectory(prefix="atlas-local-comparison-") as folder, local_gemma() as model:
        results = compare(model, folder)
    print(json.dumps({"synthetic": True, "model": model.name, "comparisons": results}, indent=2))
    return int(any(row["control"] != row["assisted"] for row in results))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        sys.exit(str(exc))
