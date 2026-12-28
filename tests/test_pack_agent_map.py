"""Pack a genuine local pipe review with small, isolated UI fixtures."""

from base64 import b64encode
from hashlib import sha256
import json
import re

import pytest

from deploy import workspace_agents
from scripts import pack_agent_map as pack


PAGE = """<nav>Other workspace pages</nav>
<!-- agent-map-start -->
<section id="agentsPage" hidden><p hidden>Extra details</p></section>
<!-- agent-map-end --><footer>Unrelated footer</footer>"""


@pytest.fixture
def assets(tmp_path, monkeypatch):
    root = tmp_path / "assets"
    root.mkdir()
    for name, text in {
        "index.html": PAGE, "workspace.css": "main{margin:auto}", "agents.css": "#agentsPage{padding:8px}",
        "agents.js": "export function createAgentMap(){return {show(report){document.title=report.project}}}",
    }.items():
        (root / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(pack, "ASSETS", root)
    return root


def test_pipeline_and_single_file_csp(assets, tmp_path, monkeypatch):
    def blocked(*args):
        pytest.fail("Packaging must not configure or call a model")

    monkeypatch.setattr(workspace_agents, "_request", blocked)
    monkeypatch.setattr(workspace_agents, "profiles", blocked)
    output = tmp_path / "offline" / "agent map.html"
    pack.build(output)
    assert list(output.parent.iterdir()) == [output]
    html = output.read_bytes().decode()
    assert "Synthetic offline example" in html and html.index("<header") < html.index('<main class="wrap">')
    assert '<section id="agentsPage"><p hidden>' in html
    assert "Other workspace pages" not in html and "Unrelated footer" not in html
    assert "main{margin:auto}" in html and "#agentsPage{padding:8px}" in html
    assert "default-src 'none'" in html and "connect-src 'none'" in html
    assert " src=" not in html and " href=" not in html
    script, = re.findall(r'<script type="module">(.*?)</script>', html, re.S)
    digest = b64encode(sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in html
    report = json.loads(script.split("createAgentMap().show(")[1].removesuffix(");"))
    assert report["sample"] == "pipe" and report["status"] == "hold"
    assert report["model"] == "local" and report["usage"]["calls"] == 0 and not report["save"]
    assert [event["role"] for event in report["events"]] == list(workspace_agents.ROLES)
    assert report["downloads"] == [report["repairs"][0]["proposal"]]
    assert report["repairs"][0]["verified"] and report["repairs"][0]["after"] == 540


def test_script_delimiters_in_report_stay_inside_json(assets):
    value = {"text": "</ScRiPt><script>alert('unexpected')</script>&\u2028"}
    html = pack.render(value)
    assert html.lower().count("</script>") == 1 and html.lower().count("<script") == 1
    assert json.loads(html.split("createAgentMap().show(")[1].split(");</script>")[0]) == value


@pytest.mark.parametrize("index", [PAGE * 2, PAGE.replace("agent-map-end", "other"),
                                   PAGE.replace("agentsPage", "unknown")])
def test_no_substitute_when_map_is_missing_or_ambiguous(assets, index):
    (assets / "index.html").write_text(index)
    with pytest.raises(ValueError):
        pack.render({})


def test_preserve_prior_output_before_running_a_job(tmp_path, monkeypatch):
    output = tmp_path / "existing.html"
    output.write_text("keep this")
    monkeypatch.setattr(pack, "sample_report", lambda: pytest.fail("Unexpected job"))
    with pytest.raises(FileExistsError):
        pack.build(output)
    assert output.read_text() == "keep this"
