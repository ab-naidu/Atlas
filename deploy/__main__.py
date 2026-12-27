"""Self-hosted Atlas Caliper. Local review only, without a listener or agent shell."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import shutil
import sys

from deploy.verify import verify


def show(value):
    if isinstance(value, float):
        return escape(f"{value:,.8g}")
    return escape(str(value))


def render(report):
    ready = report["status"] == "checked"
    title = "Checks complete" if ready else "Review on hold"
    accent = "#06665c" if ready else "#a33a15"
    message = ("Verify source revisions, design criteria and assumptions before signing off." if ready else
               "Keep this package on hold. Correct the flagged evidence and rerun the same approved plan.")
    items = []
    for number, r in enumerate(report["results"], 1):
        details = "".join(f"<div><dt>{label}</dt><dd>{show(r.get(key, '—'))}</dd></div>" for key, label in
                          [("expected", "Expected"), ("observed", "Saved"), ("units", "Units"),
                           ("residual", "Difference"), ("tolerance", "Tolerance")])
        items.append(f'<article><h3>Calculation {number} &nbsp;·&nbsp; {show(r["status"])}</h3><dl>{details}</dl></article>')
    if "error_type" in report:
        items.append(f'<article><h3>{show(report["stage"])} could not be verified</h3>'
                     '<p>Inspect the plan, filenames, required headings, data rows and formula caches.</p></article>')
    files = "".join(f"<li>{show(name)}<code>{digest}</code></li>" for name, digest in report["files"].items())
    advice = (f'<h2>Suggested review steps</h2><p class="advice">{show(report["advice"])}</p>'
              if "advice" in report else "")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Atlas Caliper · {title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f5f1;color:#153841;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:960px;margin:auto;padding:clamp(18px,5vw,56px);overflow-wrap:anywhere}}
header,footer{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px}}
header{{border-bottom:1px solid #b7cac4;padding-bottom:18px}}b{{font-size:22px;letter-spacing:-.5px}}
small,dt,footer{{color:#486168}}h1{{font-size:clamp(32px,6vw,60px);line-height:1.1;letter-spacing:-.035em;margin:36px 0 12px;color:{accent}}}
h2{{font-size:20px;margin:32px 0 12px}}h3{{font-size:16px;margin:0 0 12px;color:{accent}}}
article{{padding:22px;background:white;border-left:4px solid {accent};margin:12px 0;border-radius:4px}}
dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:14px;margin:0}}
dt{{font-size:14px}}dd{{margin:0;font-size:20px;font-variant-numeric:tabular-nums}}
ul{{list-style:none;padding:0}}li{{margin:12px 0}}code{{display:block;color:#426269;font-size:13px}}
.advice{{white-space:pre-line}}footer{{font-size:14px;margin-top:38px;border-top:1px solid #b7cac4;padding-top:16px}}
</style></head><body><main>
<header><b>Atlas Caliper</b><small>Engineering review &nbsp; / &nbsp; {report["utc"]}</small></header>
<h1>{title}</h1><strong>Human review required</strong><p>{message}</p>
<h2>Evidence</h2>{''.join(items)}{advice}<h2>Input fingerprints</h2>
<ul><li>Check plan<code>{show(report.get('plan_sha256','Unavailable'))}</code></li>{files}</ul>
<footer><span>Limited to the declared checks</span><span>Advisory model · {show(report['advisor'])}</span></footer>
</main></body></html>"""


def read_plan(path):
    if not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Invalid plan")
    return path.read_bytes()


def review(args):
    output = args.out.resolve()
    project = args.project.resolve()
    if output == project or project in output.parents:
        raise ValueError("Use a separate report directory")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
              "status": "hold", "files": {}, "results": [], "stage": "Check plan",
              "human_review_required": True, "advisor": "off"}
    try:
        plan = read_plan(args.plan)
        report["plan_sha256"] = sha256(plan).hexdigest()
        summary = verify(project, json.loads(plan), evidence=report)
        report.update(summary)
        report.pop("stage")
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    if args.advise and "error_type" not in report:
        from deploy.advisor import advise, AdvisorError
        try:
            report["advice"] = advise(summary)
            report["advisor"] = "enabled"
        except AdvisorError:
            report["advisor"] = "unavailable"
            report["status"] = "hold"
            report["advice"] = "Requested advice was unavailable. Verify the gateway configuration and review manually."
    payload = json.dumps(report, indent=2, allow_nan=False)
    (output / "report.json").write_text(payload + "\n", encoding="utf-8")
    (output / "report.html").write_text(render(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "human_review_required": True, "advisor": report["advisor"]}))
    return 0 if report["status"] == "checked" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="copy a synthetic project and check plan to a new directory")
    init.add_argument("destination", type=Path)
    run = sub.add_parser("review", help="check a read-only project and create a new private report directory")
    run.add_argument("--project", type=Path, required=True)
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--advise", action="store_true", help="request optional advice via the approved HTTPS gateway")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            shutil.copytree(Path(__file__).with_name("example"), args.destination)
            print("Created project/ and policy/checks.json. Use review to check the example.")
            return 0
        return review(args)
    except FileExistsError:
        parser.exit(2, "Destination exists. Choose a new directory to preserve prior evidence.\n")
    except (OSError, ValueError):
        parser.exit(2, "Use readable inputs and a new writable output directory outside the project.\n")


if __name__ == "__main__":
    sys.exit(main())
