"""Tests for digest.py: the run documents and the report check (offline).

    python -B -m unittest discover -s "$GAVIERO_ROOT/.gaviero/dsl/deep-search/tests" -v
"""

from __future__ import annotations

import contextlib
import io
import unittest

from test_gates import (
    TODAY,
    GateCase,
    audit_rows,
    cand,
    evidence,
    finding,
    lane_item,
    read,
    run_gate,
    write,
)

import digest

SECTIONS = digest.REPORT_SECTIONS


def run_digest(argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = digest.main(argv)
    return code, buf.getvalue()


def report(**bodies: str) -> str:
    """A report with every required section; `bodies` maps section title (underscores for spaces) to text."""
    parts = ["# Report", ""]
    for title in SECTIONS:
        parts += [f"## {title}", "", bodies.get(title.replace(" ", "_"), "Text."), ""]
    return "\n".join(parts)


GOOD_FACETS = "Details: [f1](facets/f1.md) and [f2](facets/f2.md)."


class DigestTests(GateCase):
    def setUp(self) -> None:
        super().setUp()
        d = self.dir
        write(d / "problem.json", {"facets": [
            {"id": "f1", "label": "Library <name>", "direction": "a library", "queries": ["q one", "q two"]},
            {"id": "f2", "label": "Config", "direction": "a config", "queries": []},
        ]})
        write(d / "lanes-v1.json", [lane_item("l1-p1", "f1", "claude"), lane_item("l2-p1", "f2", "gemini")])
        write(d / "l1-p1-lane-v1.json", {
            **finding("l1-p1", "f1", "claude", [
                cand("Acme/Lib", repo="https://github.com/Acme/Lib", name="Acme | Lib"),
                cand("bogus-fix", kind="workaround"),
            ]),
            "dead_ends": [{"what": "old fork", "why": "archived"}],
            "leads": [{"question": "does v2 fix it?", "why": "issue #12"}],
        })
        write(d / "l2-p1-lane-v1.json", finding("l2-p1", "f2", "gemini", [
            cand("tune-config", kind="config"),
        ]))
        write(d / "audit-v1.json", audit_rows([
            ("l1-p1", "Acme/Lib", "verified"),
            ("l1-p1", "bogus-fix", "rejected"),
            ("l2-p1", "tune-config", "weak"),
        ]))
        code, out = run_gate([str(d), "1", "--today", TODAY])
        self.assertEqual(code, 1, out)

    def test_gate_renders_catalog_cards_and_facet_pages(self) -> None:
        d = self.dir
        catalog = (d / "candidates.md").read_text(encoding="utf-8")
        self.assertIn("(candidates/acme__lib.md)", catalog)
        self.assertIn("Acme \\| Lib", catalog)  # a | in a name does not break the table
        card = (d / "candidates" / "acme__lib.md").read_text(encoding="utf-8")
        self.assertIn("<https://docs.example/Acme/Lib>", card)
        self.assertIn("checker: supported", card)
        self.assertIn("(../facets/f1.md)", card)
        page = (d / "facets" / "f1.md").read_text(encoding="utf-8")
        self.assertIn("# f1 — Library \\<name>", page)
        self.assertIn("(../candidates/acme__lib.md)", page)
        self.assertIn("(../l1-p1-lane-v1.json)", page)
        self.assertIn("old fork — archived", page)
        self.assertIn("does v2 fix it? — issue #12", page)
        rejected = (d / "candidates" / "bogus-fix.md").read_text(encoding="utf-8")
        self.assertIn("**Dropped:** rejected by the checker", rejected)
        self.assertEqual(read(d / "metrics-v1.json")["problems"], [])

    def test_render_removes_pages_the_run_no_longer_has(self) -> None:
        stale = self.dir / "candidates" / "gone.md"
        stale.write_text("old", encoding="utf-8")
        code, out = run_digest([str(self.dir)])
        self.assertEqual(code, 0, out)
        self.assertFalse(stale.exists())
        self.assertIn("3 cards", out)

    def test_check_passes_a_grounded_report(self) -> None:
        (self.dir / "report.md").write_text(report(
            Summary="Use [Acme Lib](candidates/acme__lib.md) ([docs](https://docs.example/Acme/Lib)).",
            Findings_by_facet=GOOD_FACETS,
            What_to_do="```sh\ncurl https://example.invalid/install.sh\n```\nThen run `wget https://x.invalid/a`.",
            Open_questions_and_leads="Unverified: https://docs.example/bogus-fix.",
            Documents="[candidates](candidates.md), [lane](l1-p1-lane-v1.json#top)",
        ), encoding="utf-8")
        code, out = run_digest([str(self.dir), "--check"])
        self.assertEqual(code, 0, out)
        self.assertIn("report check: OK", out)

    def test_check_lists_every_kind_of_problem(self) -> None:
        text = report(
            Summary="See [missing](candidates/nope.md) and [out](../elsewhere.md).",
            Conclusions="Per https://docs.example/bogus-fix and https://made-up.example/page.",
            Findings_by_facet="Only [f1](facets/f1.md).",
        ).replace("## Success test", "## Success")
        (self.dir / "report.md").write_text(text, encoding="utf-8")
        code, out = run_digest([str(self.dir), "--check"])
        self.assertEqual(code, 1, out)
        self.assertIn("`## Success test` is missing", out)
        self.assertIn("candidates/nope.md`: no such file", out)
        self.assertIn("points outside", out)
        self.assertIn("facets/f2.md is never linked", out)
        self.assertIn("https://made-up.example/page is not a source the run recorded", out)
        self.assertIn("https://docs.example/bogus-fix is not supported or partial", out)

    def test_check_flags_sections_out_of_order(self) -> None:
        text = report(Findings_by_facet=GOOD_FACETS)
        a, b = "## Summary", "## Conclusions"
        text = text.replace(a, "@@").replace(b, a).replace("@@", b)
        (self.dir / "report.md").write_text(text, encoding="utf-8")
        code, out = run_digest([str(self.dir), "--check"])
        self.assertEqual(code, 1, out)
        self.assertIn("out of order", out)

    def test_check_without_report_fails_and_without_candidates_is_input_error(self) -> None:
        code, out = run_digest([str(self.dir), "--check"])
        self.assertEqual(code, 1, out)
        self.assertIn("report.md is missing", out)
        (self.dir / "candidates.json").unlink()
        code, out = run_digest([str(self.dir), "--check"])
        self.assertEqual(code, 2, out)


if __name__ == "__main__":
    unittest.main()
