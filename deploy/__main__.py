"""Atlas Caliper file checks, engineering workspace and synthetic demo."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory, mkdtemp

from deploy.history import SCHEMA, compare, decode, project_tag
from deploy.verify import verify


def show(value):
    if isinstance(value, float):
        return escape(f"{value:,.8g}")
    return escape(str(value))


def render(report):
    ready = report["status"] == "checked"
    title = "Checks complete" if ready else "Review on hold"
    accent = "#06665c" if ready else "#a33a15"
    mode_notice = ("<p><strong>Local demo only. No approved project snapshot was supplied.</strong></p>"
                   if report["approval_mode"] == "local_demo" else "")
    message = ("Verify source revisions, design criteria and assumptions before signing off." if ready else
               "Keep this package on hold. Correct the flagged evidence and rerun the same plan."
               if report["approval_mode"] == "local_demo" else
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
    approval = (f'<li>Approved snapshot · {show(report["approved_files"])} project files'
                f'<code>{show(report["approved_digest"])}</code></li>' if "approved_digest" in report else "")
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
<h1>{title}</h1>{mode_notice}<strong>Human review required</strong><p>{message}</p>
<h2>Evidence</h2>{''.join(items)}{advice}<h2>Input fingerprints</h2>
<ul>{approval}<li>Check plan<code>{show(report.get('plan_sha256','Unavailable'))}</code></li>{files}</ul>
<footer><span>Limited to the declared checks</span><span>Advisory model · {show(report['advisor'])}</span></footer>
</main></body></html>"""


def read_plan(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Invalid plan")
    return path.read_bytes()


def _publish(report, output):
    """Prepare both files privately. The final JSON rename is the completion marker."""
    with TemporaryDirectory(dir=output, prefix=".staging-") as staging:
        folder = Path(staging)
        for name, text in (("report.html", render(report)),
                           ("report.json", json.dumps(report, indent=2, allow_nan=False) + "\n")):
            with (folder / name).open("x", encoding="utf-8") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
        os.replace(folder / "report.html", output / "report.html")
        try:
            os.replace(folder / "report.json", output / "report.json")
        except BaseException:
            (output / "report.html").unlink(missing_ok=True)
            raise


def _evaluate(project, plan, report):
    report["stage"] = "Check plan"
    report["plan_sha256"] = sha256(plan).hexdigest()
    return verify(project, decode(plan), evidence=report)


def create_report(project, plan_path, output, *, request_advice=False, project_id=None, approved_digest=None):
    try:
        output = output.resolve()
        resolved_project = project.resolve()
        resolved_plan = plan_path.resolve()
    except RuntimeError as exc:
        raise ValueError("Cannot resolve linked paths") from exc
    if output.is_relative_to(resolved_project) or resolved_plan.is_relative_to(resolved_project):
        raise ValueError("Separate the project, plan and report")
    if project_id is not None or approved_digest is not None:
        project_id = project_tag(project_id)
    if approved_digest is not None:
        from deploy.approval import require_digest, snapshot
        require_digest(approved_digest)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {"schema": SCHEMA, "project_id": project_id,
              "approval_mode": "approved_batch" if approved_digest is not None else "local_demo",
              "utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
              "status": "hold", "files": {}, "results": [], "stage": "Check plan",
              "human_review_required": True, "advisor": "off"}
    try:
        if approved_digest is None:
            summary = _evaluate(resolved_project, read_plan(plan_path), report)
        else:
            report["stage"] = "Snapshot approval"
            with snapshot(project, plan_path, project_id) as captured:
                if captured.digest != approved_digest:
                    raise ValueError("Snapshot does not match approval")
                report.update(approved_digest=captured.digest, approved_files=captured.file_count)
                summary = _evaluate(captured.project, captured.plan, report)
        report.update(summary)
        report.pop("stage")
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    if request_advice and "error_type" not in report:
        from deploy.advisor import advise, AdvisorError
        try:
            report["advice"] = advise(summary)
            report["advisor"] = "enabled"
        except AdvisorError:
            report["advisor"] = "unavailable"
            report["status"] = "hold"
            report["advice"] = "Requested advice was unavailable. Verify the gateway configuration and review manually."
    _publish(report, output)
    return report


def review(args):
    report = create_report(args.project, args.plan, args.out, request_advice=args.advise,
                           project_id=args.project_id, approved_digest=args.approved_digest)
    print(json.dumps({"status": report["status"], "human_review_required": True, "advisor": report["advisor"]}))
    return 0 if report["status"] == "checked" else 1


def demo(parent):
    """Exercise both outcomes of the real verifier in a fresh, private run."""
    parent = (parent if parent is not None else Path.home() / "Atlas-Caliper-demo").expanduser().resolve()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix="run-", dir=parent))
    example = Path(__file__).with_name("example")
    plan = root / "policy" / "checks.json"
    plan.parent.mkdir()
    shutil.copyfile(example / "policy" / plan.name, plan)
    print("Atlas Caliper offline demo | Four lengths of 2.5 m should total 1,000 cm.")
    success = True
    reports = []
    for name, saved, expected_status, expected_calculation in (
        ("good", 1000, "checked", "pass"),
        ("bad", 10, "hold", "mismatch"),
    ):
        project = root / "projects" / name
        project.mkdir(parents=True)
        shutil.copyfile(example / "project" / "survey.csv", project / "survey.csv")
        (project / "issued.csv").write_text(f"total_cm\n{saved}\n", encoding="utf-8")
        output = root / name
        report = create_report(project, plan, output, project_id="synthetic-lengths")
        reports.append(report)
        if report["status"] != expected_status or report.get("calculations") != [expected_calculation]:
            success = False
        residual = report["results"][0].get("residual") if report["results"] else None
        difference = f" | Difference {residual:,g} cm" if residual is not None else ""
        print(f"{name.capitalize()} sample | Saved {saved:,} cm | {report['status']}{difference}")
        print(f"  {output / 'report.html'}\n  {output / 'report.json'}")
    if not success:
        print("Unexpected demo result. Inspect both reports before continuing.", file=sys.stderr)
        return 1
    from deploy.demo_page import render_demo
    index = root / "index.html"
    index.write_text(render_demo(*reports), encoding="utf-8")
    print(f"Start here | {index}")
    print("Demo passed. The deliberate error was caught. Human review is still required.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m deploy", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    demo_cmd = sub.add_parser("demo", help="run two synthetic reviews offline, without API keys")
    demo_cmd.add_argument("--out", type=Path, metavar="PARENT",
                          help="parent for a fresh run directory (default ~/Atlas-Caliper-demo)")
    web = sub.add_parser("web", help="open the interactive sample on this computer only")
    web.add_argument("--port", type=int, default=0, help="local port (default selects a free port)")
    web.add_argument("--no-browser", action="store_true", help="print the local address without opening it")
    workspace = sub.add_parser("workspace", help="review engineering files on this computer")
    workspace.add_argument("--port", type=int, default=0, help="local port (default selects a free port)")
    workspace.add_argument("--no-browser", action="store_true", help="print the local address without opening it")
    workspace.add_argument("--lm-studio", action="store_true",
                           help="offer an installed Gemma 3 4B model through local LM Studio")
    init = sub.add_parser("init", help="copy a synthetic project and check plan to a new directory")
    init.add_argument("destination", type=Path)
    fingerprint = sub.add_parser("fingerprint", help="hash a project ID, complete file inventory and plan offline")
    fingerprint.add_argument("--project", type=Path, required=True)
    fingerprint.add_argument("--plan", type=Path, required=True)
    fingerprint.add_argument("--project-id", required=True)
    run = sub.add_parser("review", help="check an approved project snapshot and create a private report directory")
    run.add_argument("--project", type=Path, required=True)
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--project-id", help="optional stable non-secret project ID for comparing revisions")
    run.add_argument("--approved-digest", help="separately approved SHA-256 fingerprint; requires --project-id")
    run.add_argument("--local-demo", action="store_true",
                     help="explicit unapproved, offline review for trusted local samples only")
    run.add_argument("--advise", action="store_true", help="request optional advice via the approved HTTPS gateway")
    diff = sub.add_parser("compare", help="compare completed report files with the same project ID and plan")
    diff.add_argument("--before", type=Path, required=True, help="earlier report.json")
    diff.add_argument("--after", type=Path, required=True, help="later report.json")
    args = parser.parse_args(argv)
    if args.command in {"web", "workspace"}:
        try:
            if args.command == "web":
                from deploy.demo_server import serve
            else:
                from deploy.workspace_server import serve
        except ModuleNotFoundError as exc:
            if args.command == "workspace":
                parser.exit(2, "Use the full source checkout with the root requirements.txt for the workspace.\n")
            if exc.name != "deploy.demo_server":
                raise
            parser.exit(2, "Use the source checkout or interactive sample ZIP for web mode. "
                        "The isolated review image supports the static demo only.\n")
        if not 0 <= args.port <= 65535:
            parser.exit(2, "Choose a local port from 0 to 65535.\n")
        try:
            if args.command == "workspace" and args.lm_studio:
                from deploy.workspace_lmstudio import local_gemma
                try:
                    with local_gemma() as model:
                        return serve(port=args.port, open_browser=not args.no_browser, models={model.name: model})
                except ValueError as exc:
                    parser.exit(2, f"Local model unavailable. {exc}\n")
            return serve(port=args.port, open_browser=not args.no_browser)
        except OSError:
            parser.exit(2, "Could not start the local demo. Try a free port and check local permissions.\n")
    try:
        if args.command == "demo":
            return demo(args.out)
        if args.command == "compare":
            try:
                comparison = compare(args.before, args.after)
            except (OSError, ValueError):
                parser.exit(2, "Use two completed reports with the same project ID, plan and input file names.\n")
            print(json.dumps(comparison))
            return 0 if comparison["after"] == "checked" else 1
        if args.command == "init":
            shutil.copytree(Path(__file__).with_name("example"), args.destination)
            print("Created project/ and policy/checks.json. Use review to check the example.")
            return 0
        if args.command == "fingerprint":
            from deploy.approval import snapshot
            with snapshot(args.project, args.plan, args.project_id) as captured:
                digest = captured.digest
            print(digest)
            return 0
        if args.local_demo:
            if args.approved_digest is not None or args.advise:
                parser.exit(2, "Local demo cannot use an approved digest or model advice.\n")
        elif args.approved_digest is None:
            parser.exit(2, "Batch review requires --project-id and --approved-digest. "
                        "Use --local-demo only for trusted offline samples.\n")
        if args.approved_digest is not None:
            from deploy.approval import require_digest
            try:
                project_tag(args.project_id)
                require_digest(args.approved_digest)
            except ValueError:
                parser.exit(2, "Provide a valid project ID and a 64-character lowercase SHA-256 fingerprint.\n")
        return review(args)
    except FileExistsError:
        if args.command == "demo":
            parser.exit(2, "Choose a writable parent directory for --out. Existing files are preserved.\n")
        parser.exit(2, "Destination exists. Choose a new directory to preserve prior evidence.\n")
    except (OSError, ValueError):
        if args.command == "fingerprint":
            parser.exit(2, "Check the project ID, snapshot limits, regular files and separate plan.\n")
        if args.command == "demo":
            parser.exit(2, "Check the bundled examples and use --out with a writable parent directory.\n")
        parser.exit(2, "Use readable inputs and separate plan and output paths outside the project. "
                      "Project IDs may contain 1–64 letters, digits, underscores and hyphens.\n")


if __name__ == "__main__":
    sys.exit(main())
