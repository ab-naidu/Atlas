"""Package an interactive Atlas Caliper agent map from one offline pipe example."""

import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "deploy" / "workspace"


def sample_report():
    from deploy.workspace_jobs import SAMPLES, Workspace

    sample = SAMPLES["pipe"]
    with TemporaryDirectory(prefix="atlas-map-") as folder:
        workspace = Workspace(folder, {})
        key = workspace.start({
            "project": sample["name"], "brief": sample["brief"],
            "model": "local", "consent": False, "save": False,
            "files": [{"name": sample["file"], "data": b64encode(sample["csv"].encode()).decode()}],
        })
        workspace.worker.join()
        report, copies = workspace.read(key)
        if (not report or report["sample"] != "pipe" or report["status"] != "hold"
                or report["usage"]["calls"] or not copies):
            raise ValueError("The offline pipe review did not produce the expected example.")
        return {**report, "downloads": list(copies)}


def render(report):
    def asset(name):
        return (ASSETS / name).read_text(encoding="utf-8")

    index = asset("index.html")
    start, end = "<!-- agent-map-start -->", "<!-- agent-map-end -->"
    if index.count(start) != 1 or index.count(end) != 1 or index.index(start) > index.index(end):
        raise ValueError("Expected one marked agent map in the workspace.")
    section = index.split(start)[1].split(end)[0].strip()
    section, changed = re.subn(r'(<section\s+id="agentsPage")\s+hidden(?=[\s>])', r"\1", section)
    if changed != 1:
        raise ValueError("Expected one hidden agentsPage section.")
    css = asset("workspace.css") + "\n" + asset("agents.css")
    module = asset("agents.js")
    if "</style" in css.lower() or "</script" in module.lower() or re.search(r"(?m)^\s*import\b", module):
        raise ValueError("Use self-contained workspace styles and an import-free agent map module.")
    data = json.dumps(report, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    script = f"{module}\n;createAgentMap().show({data});"
    digest = b64encode(sha256(script.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Agent map · Atlas Caliper</title>
<style>{css}
.map-brand{{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:16px 0}}
</style></head><body>
<header class="top"><div class="wrap map-brand">
<div class="brand">Atlas <span>Caliper</span></div><span class="badge">Synthetic offline example</span>
</div></header>
<main class="wrap">{section}</main>
<script type="module">{script}</script>
</body></html>
"""


def build(destination):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Choose a new output file to preserve the existing map.")
    html = render(sample_report())
    destination.parent.mkdir(exist_ok=True, parents=True)
    with destination.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(html)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        build(args.destination)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    print(args.destination.resolve())
