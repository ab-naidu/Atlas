"""The onboarding page only displays verified values from the two synthetic demos."""

from html.parser import HTMLParser

import pytest

from deploy.demo_page import render_demo


def report(valid):
    outcome = "pass" if valid else "mismatch"
    return {"status": "checked" if valid else "hold", "calculations": [outcome],
            "results": [{"status": outcome, "units": "centimeter", "expected": 1000,
                         "observed": 1000 if valid else 10, "residual": 0 if valid else -990}]}


class OfflinePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        assert tag not in {"form", "script", "input", "iframe", "link", "object", "embed"}
        for name, value in attrs:
            assert name not in {"src", "srcset", "action", "contenteditable"} and not name.startswith("on")
            if name == "href":
                assert tag == "a"
                self.links.append(value)


def test_offline_summary_and_only_two_local_reports():
    page = render_demo(report(True), report(False))
    parser = OfflinePage()
    parser.feed(page)
    assert parser.links == ["good/report.html", "bad/report.html"]
    assert "url(" not in page and "@import" not in page and "default-src 'none'" in page
    assert "<h1>Your first Atlas review</h1>" in page and "Human review required" in page
    assert "Checks complete" in page and "Review on hold" in page
    assert "<dd>0 cm</dd>" in page and "<dd>-990 cm</dd>" in page
    assert "Unexpected result" not in page


@pytest.mark.parametrize("data", [{}, {"status": "hold", "error_type": "ValueError"},
                                  report(True), {**report(False), "calculations": ["inconclusive"]}])
def test_unconfirmed_error_is_not_described_as_detected(data):
    page = render_demo(report(True), data)
    assert "Unexpected result" in page
    assert "Review on hold" not in page and "990 cm short" not in page


@pytest.mark.parametrize("value", ["<script>bad()</script>", True, float("nan"), float("inf"), 10**400])
def test_no_untrusted_content_or_invalid_numbers(value):
    data = report(True)
    data["results"][0]["observed"] = value
    data["advice"] = "<script>bad()</script>"
    page = render_demo(data, report(False))
    assert "Unexpected result" in page and "Checks complete" not in page
    assert "Unavailable" in page and "bad()" not in page
