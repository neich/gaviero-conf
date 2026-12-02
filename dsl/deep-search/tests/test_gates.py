"""Tests for search_gate.py and tally.py (stdlib unittest, offline).

    python -B -m unittest discover -s "$GAVIERO_ROOT/.gaviero/dsl/deep-search/tests" -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
os.environ["DEEP_SEARCH_OFFLINE"] = "1"

import search_gate  # noqa: E402
import tally  # noqa: E402

TODAY = "2026-11-26"


def write(path: Path, data) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def lane_item(lid: str, facet: str, family: str) -> dict:
    return {"id": lid, "facet": facet, "lens": "survey", "family": family, "tier": "high",
            "question": "q", "sources": "docs", "queries": "a | b", "start_from": "", "avoid": "", "done_when": "d"}


def evidence(eid: str, url: str, tier: str = "T1") -> dict:
    return {"id": eid, "url": url, "tier": tier, "kind": "vendor_doc", "fetched": True,
            "date": "2026-10-01", "quote": "it works", "supports": "s"}


def cand(key: str, kind: str = "library", repo: str = "", ev=None, **extra) -> dict:
    c = {"key": key, "name": key, "kind": kind, "summary": "s", "how": ["step"],
         "applies_to": {"versions": ">=1"}, "repo": repo,
         "package": {"ecosystem": "", "name": "", "version": ""},
         "evidence": ev if ev is not None else [evidence("e1", f"https://docs.example/{key}")],
         "risks": [], "effort": "S"}
    c.update(extra)
    return c


def finding(lid: str, facet: str, family: str, candidates, outcome: str = "found") -> dict:
    return {"lane": lid, "facet": facet, "family": family, "outcome": outcome, "fidelity": "exact",
            "summary": "s", "candidates": candidates, "dead_ends": [], "leads": [], "clones": [], "search_log": []}


def audit_rows(rows) -> dict:
    """rows: (lane, key, verdict[, version_fit]) — every e1 supported."""
    cands, evs = [], []
    for r in rows:
        lane, key, verdict = r[0], r[1], r[2]
        fit = r[3] if len(r) > 3 else "fits"
        cands.append({"lane": lane, "candidate": key, "verdict": verdict, "version_fit": fit,
                      "fix_released": "n/a", "contradicting_issues": [], "reason": ""})
        evs.append({"lane": lane, "candidate": key, "evidence": "e1",
                    "verdict": "supported" if verdict != "rejected" else "not_supported", "checked_via": "fetch"})
    return {"pass": 1, "evidence": evs, "candidates": cands, "fidelity": [], "saturation": ""}


def run_gate(argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = search_gate.main(argv)
    return code, buf.getvalue()


def run_tally(argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = tally.main(argv)
    return code, buf.getvalue()


class GateCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="deep-search-test-"))
        write(self.dir / "problem.json", {"facets": [{"id": "f1"}, {"id": "f2"}]})

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


class SearchGateTests(GateCase):
    def pass1(self) -> None:
        d = self.dir
        write(d / "lanes-v1.json", [lane_item("l1-p1", "f1", "claude"), lane_item("l2-p1", "f2", "gemini")])
        write(d / "l1-p1-lane-v1.json", finding("l1-p1", "f1", "claude", [
            cand("Acme/Lib", repo="https://github.com/Acme/Lib"),
            cand("tune-config", kind="config"),
            cand("bogus-fix", kind="workaround"),
        ]))
        write(d / "l2-p1-lane-v1.json", finding("l2-p1", "f2", "gemini", [
            cand("acme/lib", repo="acme/lib", ev=[evidence("e1", "https://github.com/acme/lib/releases")]),
        ]))
        write(d / "audit-v1.json", audit_rows([
            ("l1-p1", "Acme/Lib", "verified"),
            ("l1-p1", "tune-config", "weak"),
            ("l1-p1", "bogus-fix", "rejected"),
            ("l2-p1", "acme/lib", "verified"),
        ]))

    def test_merges_one_candidate_found_by_two_families(self) -> None:
        self.pass1()
        code, out = run_gate([str(self.dir), "1", "--today", TODAY])
        self.assertEqual(code, 1, out)  # S2 needs pass 2
        c = read(self.dir / "candidates.json")["candidates"]
        self.assertIn("acme/lib", c)
        self.assertEqual(c["acme/lib"]["families"], ["claude", "gemini"])
        self.assertEqual(c["acme/lib"]["verdict"], "verified")
        self.assertEqual(len(c["acme/lib"]["evidence"]), 2)
        self.assertEqual(c["bogus-fix"]["status"], "dropped")
        short = read(self.dir / "shortlist.json")
        self.assertEqual(short["candidates"], ["acme/lib", "tune-config"])  # verified before weak
        m = read(self.dir / "metrics-v1.json")
        self.assertEqual((m["new_verified"], m["lanes_delivered"]), (1, 2))

    def test_missing_lane_file_is_reported_not_fatal(self) -> None:
        self.pass1()
        (self.dir / "l2-p1-lane-v1.json").unlink()
        code, out = run_gate([str(self.dir), "1", "--today", TODAY])
        self.assertEqual(code, 1)
        self.assertIn("missing: l2-p1", out)
        self.assertEqual(read(self.dir / "metrics-v1.json")["facets_unexplored"], ["f2"])

    def test_s0_no_lanes_stops(self) -> None:
        self.pass1()
        run_gate([str(self.dir), "1", "--today", TODAY])
        write(self.dir / "lanes-v2.json", [])
        code, out = run_gate([str(self.dir), "2", "--today", TODAY])
        self.assertEqual(code, 0, out)
        self.assertIn("S0", out)

    def test_s1_two_saturated_passes_stop(self) -> None:
        d = self.dir
        for n in (1, 2):
            write(d / f"lanes-v{n}.json", [lane_item(f"l1-p{n}", "f1", "claude")])
            write(d / f"l1-p{n}-lane-v{n}.json", finding(f"l1-p{n}", "f1", "claude", [], outcome="nothing_found"))
        self.assertEqual(run_gate([str(d), "1", "--today", TODAY])[0], 1)
        code, out = run_gate([str(d), "2", "--today", TODAY])
        self.assertEqual(code, 0, out)
        self.assertIn("S1", out)

    def test_s2_coverage_stops_from_pass_2(self) -> None:
        self.pass1()
        run_gate([str(self.dir), "1", "--today", TODAY])
        d = self.dir
        write(d / "lanes-v2.json", [lane_item("l3-p2", "f1", "deepseek")])
        write(d / "l3-p2-lane-v2.json", finding("l3-p2", "f1", "deepseek", [cand("other-pattern", kind="pattern")]))
        write(d / "audit-v2.json", audit_rows([("l3-p2", "other-pattern", "verified"), ("l3-p2", "x", "weak")]))
        # tune-config verified this pass too, so three verified candidates exist
        a = read(d / "audit-v2.json")
        a["candidates"].append({"lane": "l1-p1", "candidate": "tune-config", "verdict": "verified",
                                "version_fit": "fits", "fix_released": "n/a", "contradicting_issues": [], "reason": ""})
        write(d / "audit-v2.json", a)
        code, out = run_gate([str(d), "2", "--today", TODAY, "--min-verified", "3"])
        self.assertEqual(code, 0, out)
        self.assertIn("S2", out)

    def test_cached_archived_repo_and_misfit_are_dropped(self) -> None:
        self.pass1()
        write(self.dir / "repos-cache.json", {"acme/lib": {"checked": "ok", "archived": True, "pushed_at": "2020-01-01T00:00:00Z"}})
        a = read(self.dir / "audit-v1.json")
        a["candidates"][1]["version_fit"] = "does_not_fit"  # tune-config
        write(self.dir / "audit-v1.json", a)
        run_gate([str(self.dir), "1", "--today", TODAY])
        c = read(self.dir / "candidates.json")["candidates"]
        self.assertIn("repository archived", c["acme/lib"]["drop_reason"])
        self.assertIn("does not fit", c["tune-config"]["drop_reason"])
        self.assertEqual(read(self.dir / "shortlist.json")["candidates"], [])

    def test_at_most_two_per_kind(self) -> None:
        d = self.dir
        write(d / "lanes-v1.json", [lane_item("l1-p1", "f1", "claude")])
        libs = [cand(f"lib{i}", kind="library") for i in range(3)] + [cand("cfg", kind="config")]
        write(d / "l1-p1-lane-v1.json", finding("l1-p1", "f1", "claude", libs))
        write(d / "audit-v1.json", audit_rows([("l1-p1", c["key"], "verified") for c in libs]))
        run_gate([str(d), "1", "--today", TODAY])
        short = read(d / "shortlist.json")["candidates"]
        self.assertEqual(sum(1 for k in short if k.startswith("lib")), 2)
        self.assertIn("cfg", short)

    def test_missing_lanes_file_is_input_error(self) -> None:
        code, out = run_gate([str(self.dir), "1"])
        self.assertEqual(code, 2)
        self.assertIn("lanes-v1.json is missing", out)

    def test_runs_through_sh_with_gaviero_root(self) -> None:
        """The workflow's own command line, expanded by sh as the loop does."""
        root = os.environ.get("GAVIERO_ROOT")
        if not root or shutil.which("sh") is None or not (Path(root) / ".gaviero/dsl/deep-search/search_gate.py").is_file():
            self.skipTest("needs sh and GAVIERO_ROOT pointing at this install")
        self.pass1()
        cmd = f"{sys.executable} -B $GAVIERO_ROOT/.gaviero/dsl/deep-search/search_gate.py {self.dir} 1 --shortlist 4"
        p = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True,
                           env={**os.environ, "DEEP_SEARCH_OFFLINE": "1"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("search gate, pass 1: continue", p.stdout)


def score_row(key: str, total_each: int, blocking: str = "", **override) -> dict:
    crit = {c: total_each for c in tally.CRITERIA}
    crit.update(override)
    return {"candidate": key, "criteria": crit, "rationale": {c: "r" for c in tally.CRITERIA}, "blocking": blocking}


class TallyTests(GateCase):
    def setup_jury(self, found_by: dict[str, list[str]]) -> None:
        keys = list(found_by)
        write(self.dir / "shortlist.json", {"pass": 3, "candidates": keys, "entries": []})
        write(self.dir / "candidates.json", {"candidates": {
            k: {"found_by": [{"lane": f"l-{f}", "pass": 1, "family": f} for f in fams]} for k, fams in found_by.items()}})

    def scores(self, juror: str, n: int, rows) -> None:
        write(self.dir / f"scores-{juror}-v{n}.json", {"juror": juror, "pass": n, "scores": rows, "spot_checks": []})

    def test_clear_leader_is_decided(self) -> None:
        self.setup_jury({"a": ["claude", "gemini"], "b": ["deepseek", "claude"]})
        for j in ("claude", "gemini", "deepseek"):
            self.scores(j, 1, [score_row("a", 3), score_row("b", 1)])
        code, out = run_tally([str(self.dir), "1"])
        self.assertEqual(code, 0, out)
        d = read(self.dir / "decision.json")
        self.assertEqual((d["status"], d["leader"]), ("decided", "a"))
        self.assertEqual(read(self.dir / "disputes-v2.json"), [])

    def test_self_family_score_is_dropped(self) -> None:
        self.setup_jury({"a": ["gemini"], "b": ["claude", "deepseek"]})
        self.scores("gemini", 1, [score_row("a", 3), score_row("b", 0)])
        self.scores("claude", 1, [score_row("a", 1), score_row("b", 3)])
        self.scores("deepseek", 1, [score_row("a", 1), score_row("b", 3)])
        run_tally([str(self.dir), "1"])
        d = read(self.dir / "decision.json")
        row_a = next(r for r in d["ranking"] if r["key"] == "a")
        self.assertEqual(row_a["excluded_jurors"], ["gemini"])
        self.assertEqual(d["leader"], "b")

    def test_split_jury_is_contested_with_disputes(self) -> None:
        self.setup_jury({"a": ["claude", "gemini", "deepseek"], "b": ["claude", "gemini", "deepseek"]})
        self.scores("claude", 1, [score_row("a", 3), score_row("b", 1)])
        self.scores("gemini", 1, [score_row("a", 1), score_row("b", 3)])
        self.scores("deepseek", 1, [score_row("a", 2), score_row("b", 2, version_fit=3)])
        code, out = run_tally([str(self.dir), "1"])
        self.assertEqual(code, 1, out)
        self.assertEqual(read(self.dir / "decision.json")["status"], "contested")
        disputes = read(self.dir / "disputes-v2.json")
        self.assertTrue(any(x["criterion"] == "evidence" for x in disputes))
        # the loop feeds stdout to the next jurors: no juror's scores in it
        for j in ("claude=", "gemini=", "deepseek=", "borda", "mean"):
            self.assertNotIn(j, out)

    def test_two_blockers_remove_the_leader(self) -> None:
        self.setup_jury({"a": ["claude", "gemini"], "b": ["claude", "gemini"]})
        for j in ("claude", "gemini", "deepseek"):
            self.scores(j, 1, [score_row("a", 3, blocking="unsafe" if j != "deepseek" else ""), score_row("b", 1)])
        run_tally([str(self.dir), "1"])
        d = read(self.dir / "decision.json")
        self.assertEqual(d["leader"], "b")
        self.assertTrue(next(r for r in d["ranking"] if r["key"] == "a")["blocked"])

    def test_empty_shortlist_ends_the_loop(self) -> None:
        self.setup_jury({})
        code, _ = run_tally([str(self.dir), "1"])
        self.assertEqual(code, 0)
        self.assertEqual(read(self.dir / "decision.json")["status"], "empty")

    def test_one_juror_is_not_enough(self) -> None:
        self.setup_jury({"a": ["claude", "gemini"], "b": ["claude"]})
        self.scores("deepseek", 1, [score_row("a", 3), score_row("b", 0)])
        code, _ = run_tally([str(self.dir), "1"])
        self.assertEqual(code, 1)
        self.assertEqual(read(self.dir / "decision.json")["status"], "contested")

    def test_missing_shortlist_is_input_error(self) -> None:
        code, out = run_tally([str(self.dir), "1"])
        self.assertEqual(code, 2)
        self.assertIn("shortlist.json is missing", out)


if __name__ == "__main__":
    unittest.main()
