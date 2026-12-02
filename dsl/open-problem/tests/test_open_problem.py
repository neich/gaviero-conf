"""Tests for plan_gate.py, solve_gate.py and report_check.py (stdlib unittest, offline).

    python -B -m unittest discover -s "$GAVIERO_ROOT/.gaviero/dsl/open-problem/tests" -v
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import plan_gate  # noqa: E402
import report_check  # noqa: E402
import solve_gate  # noqa: E402
from solve_common import e_value, sha256_file  # noqa: E402
from solve_state import effective_priorities, part_rollup, schedule_order, serves_open  # noqa: E402


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def avenue(aid, promise=2, impact=2, testability=2, cheapness=2, deps=(), parts=("P1",)):
    return {"id": aid, "title": f"{aid} — a distinct avenue about {aid * 3}", "parts": list(parts),
            "hypothesis": f"the {aid} mechanism explains the effect ({aid * 4})", "approach": "test it",
            "scores": {"promise": promise, "impact": impact, "testability": testability, "cheapness": cheapness},
            "depends_on": [{"id": d, "kind": k} for d, k in deps], "novelty": "new"}


def plan(avenues):
    return {"problem": "an open problem", "solved_when": "a test passes",
            "parts": [{"id": "P1", "text": "part one"}, {"id": "P2", "text": "part two"}], "avenues": avenues}


def card(aid, k, tests=None, data=None):
    return {
        "avenue": aid, "iteration": k, "testable": True, "hypothesis": "h", "prediction": "p",
        "data": data or [{"id": "d1", "source": "https://example.org/d1"}, {"id": "d2", "source": "https://example.org/d2"}],
        "tests": tests or [
            {"id": "t1", "kind": "primary", "data": ["d1"], "script": "tests/t1.py", "metric": "auc",
             "positive_if": {"op": ">=", "value": 0.7}, "negative_if": {"op": "<", "value": 0.55}, "min_n": 100,
             "basis": "field benchmark (test fixture)"},
            {"id": "t2", "kind": "replication", "data": ["d2"], "script": "tests/t2.py", "metric": "auc",
             "positive_if": {"op": ">=", "value": 0.65}, "min_n": 100, "basis": "field benchmark (test fixture)"},
            {"id": "s1", "kind": "sanity", "data": ["d1"], "script": "tests/s1.py", "metric": "rows",
             "positive_if": {"op": ">=", "value": 1000}},
        ],
    }


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="open-problem-test-"))
        self.out = self.tmp / "out"
        self.out.mkdir()
        self.data = self.tmp / "data"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def plan_gate(self, *extra) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = plan_gate.main([str(self.out), "--data-dir", str(self.data), "--no-venv", *extra])
        return code, buf.getvalue()

    def gate(self, *extra) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = solve_gate.main([str(self.out), "--audit-tier=high-deepseek", *extra])
        return code, buf.getvalue()

    def start(self, avenues, *extra) -> list:
        write(self.out / "avenues.json", plan(avenues))
        code, text = self.plan_gate()
        self.assertEqual(code, 0, text)
        code, text = self.gate(*extra)  # the warm-up pass
        self.assertEqual(code, 1, text)
        return self.queue()

    def queue(self) -> list:
        return read(self.out / "solve" / "queue.json")

    def state(self) -> dict:
        return read(self.out / "solve" / "state.json")

    def item(self, aid):
        return next(i for i in self.queue() if i["id"] == aid)

    def iter_dir(self, aid, k) -> Path:
        return self.out / "avenues" / aid / f"iter-{k}"

    def write_card(self, aid, k, doc=None) -> str:
        doc = doc or card(aid, k)
        folder = self.iter_dir(aid, k)
        for test in doc.get("tests", []):
            script = folder / test["script"]
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text("print('{}')\n", encoding="utf-8")
        write(folder / "card.json", doc)
        return sha256_file(folder / "card.json")

    def write_results(self, aid, k, sha, values, freeze=True, **extra):
        folder = self.iter_dir(aid, k)
        tests = []
        for tid, v in values.items():
            p_value = v[2] if len(v) > 2 else None
            write(folder / "results" / f"{tid}.json", {"observed": v[0], "n": v[1], "p_value": p_value})
            tests.append({"id": tid, "status": "ran", "observed": v[0], "n": v[1], "p_value": p_value,
                          "exit_code": 0, "outputs": [f"results/{tid}.json"], "command": f"python tests/{tid}.py"})
        if freeze:
            (folder / "results" / "pip-freeze.txt").write_text("numpy==2.0.0\n", encoding="utf-8")
        write(folder / "results.json",
              {"avenue": aid, "iteration": k, "card_sha256": sha, "tests": tests, "deviations": [], **extra})

    def write_audit(self, aid, k, sha, values, verdict="confirm", **extra):
        folder = self.iter_dir(aid, k)
        recomputed = []
        for tid, v in values.items():
            write(folder / "audit-rerun" / f"{tid}.json", {"observed": v[0], "n": v[1]})
            recomputed.append({"id": tid, "observed": v[0], "n": v[1], "exit_code": 0,
                               "outputs": [f"audit-rerun/{tid}.json"]})
        write(folder / "audit.json",
              {"avenue": aid, "iteration": k, "card_sha256": sha, "reproduced": True, "faithful": True,
               "recomputed": recomputed, "issues": [], "verdict": verdict, "reason": "r",
               "valid": True, "validity_issues": [], **extra})

    GOOD = {"t1": (0.81, 400), "t2": (0.74, 300), "s1": (5000, 5000)}

    def drive_to_positive(self, aid) -> None:
        sha = self.write_card(aid, 1)
        self.gate()
        self.write_results(aid, 1, sha, self.GOOD)
        self.gate()
        self.write_audit(aid, 1, sha, {"t1": (0.81, 400), "t2": (0.739, 300)})
        self.gate()


class PlanGateTest(Base):
    def test_valid_plan_writes_state_and_an_empty_warmup_queue(self):
        write(self.out / "avenues.json", plan([avenue("a1"), avenue("a2", deps=[("a1", "uses_results")])]))
        code, text = self.plan_gate()
        self.assertEqual(code, 0, text)
        self.assertEqual(self.queue(), [])
        state = self.state()
        self.assertEqual(state["order"], ["a1", "a2"])
        self.assertEqual(read(self.out / "solve" / "plan-check.json")["status"], "ok")
        self.assertTrue((self.out / "avenues" / "a1" / "STATUS.md").is_file())
        self.assertTrue((self.out / "solve-summary.md").is_file())
        self.assertIn("data_dir", read(self.out / "avenues" / "a2" / "avenue.json"))

    def test_problems_are_reported_and_nothing_is_written(self):
        bad = avenue("a2", deps=[("a9", "uses_results")])
        bad["scores"]["promise"] = 5
        bad["parts"] = ["P7"]
        write(self.out / "avenues.json", plan([avenue("a1"), bad]))
        code, text = self.plan_gate()
        self.assertEqual(code, 1)
        for fragment in ("unknown avenue 'a9'", "scores.promise", "part 'P7'"):
            self.assertIn(fragment, text)
        self.assertFalse((self.out / "solve" / "state.json").exists())
        self.assertFalse((self.out / "solve" / "plan-check.json").exists())

    def test_cycle_is_rejected(self):
        write(self.out / "avenues.json", plan([avenue("a1", deps=[("a2", "uses_results")]),
                                               avenue("a2", deps=[("a1", "needs_positive")])]))
        code, text = self.plan_gate()
        self.assertEqual(code, 1)
        self.assertIn("dependency cycle", text)

    def test_evidence_keys_are_checked_against_the_ledger(self):
        write(self.out / "ledger.json", {"claims": {"q1-p1#0": {"citable": "supported"}, "q2-p1#0": {"citable": "forbidden"}}})
        a1, a2, a3 = avenue("a1"), avenue("a2"), avenue("a3")
        a1["evidence"] = ["q1-p1#0"]
        a2["evidence"] = ["q2-p1#0"]
        a3["evidence"] = ["q9-p1#0"]
        write(self.out / "avenues.json", plan([a1, a2, a3]))
        code, text = self.plan_gate()
        self.assertEqual(code, 1)
        self.assertIn("'q2-p1#0' is forbidden", text)
        self.assertIn("'q9-p1#0' is not in ledger.json", text)
        self.assertNotIn("q1-p1#0", text)

    def test_too_many_avenues(self):
        write(self.out / "avenues.json", plan([avenue(f"a{i}") for i in range(4)]))
        code, text = self.plan_gate("--max-initial", "3")
        self.assertEqual(code, 1)
        self.assertIn("1-3 avenues", text)

    def test_restart_keeps_the_state_and_resets_the_queue(self):
        self.start([avenue("a1")])
        self.assertTrue(self.queue())
        write(self.out / "avenues.json", {"garbage": True})
        code, text = self.plan_gate()
        self.assertEqual(code, 0, text)
        self.assertIn("restart", text)
        self.assertEqual(self.queue(), [])
        self.assertEqual(self.state()["avenues"]["a1"]["status"], "active")
        self.assertEqual(read(self.out / "solve" / "plan-check.json")["mode"], "resume")

    def test_novelty_prior_art_and_negative_settles_are_validated(self):
        a1, a2, a3 = avenue("a1"), avenue("a2"), avenue("a3")
        del a1["novelty"]
        a2["novelty"] = "extends"
        a3["negative_settles"] = "yes"
        a4 = dict(avenue("a4"), novelty="replicates", prior_art=["doi:10.1/x"])
        write(self.out / "avenues.json", plan([a1, a2, a3, a4]))
        code, text = self.plan_gate()
        self.assertEqual(code, 1)
        for fragment in ("`novelty` must be one of", "`prior_art` must name the work it extends",
                         "`negative_settles` must be true or false"):
            self.assertIn(fragment, text)
        self.assertNotIn("avenue a4", text)

    def test_uncovered_part_is_a_warning(self):
        write(self.out / "avenues.json", plan([avenue("a1")]))
        code, text = self.plan_gate()
        self.assertEqual(code, 0, text)
        self.assertIn("part P2 is covered by no avenue", text)
        statuses = {p["id"]: p["status"] for p in self.state()["part_status"]}
        self.assertEqual(statuses, {"P1": "open", "P2": "uncovered"})

    def test_part_rollup_statuses(self):
        def av(aid, status, part, settles=False):
            return aid, {"id": aid, "status": status, "parts": [part], "negative_settles": settles}
        state = {
            "parts": [{"id": f"P{i}", "text": f"part {i}"} for i in range(1, 7)],
            "avenues": dict([av("pa", "positive", "P1"), av("nb", "negative", "P2", True),
                             av("pc", "positive", "P3"), av("nd", "negative", "P3", True),
                             av("ae", "active", "P4"),
                             av("nf", "negative", "P5"), av("ig", "inconclusive", "P5")]),
        }
        rows = {row["id"]: row for row in part_rollup(state)}
        self.assertEqual([rows[f"P{i}"]["status"] for i in range(1, 7)],
                         ["solved", "refuted", "contested", "open", "exhausted", "uncovered"])
        self.assertEqual((rows["P5"]["negative"], rows["P5"]["settling"]), (["nf"], []))

    def test_serves_open_follows_prerequisites(self):
        avenues = {
            "pre": {"id": "pre", "parts": ["P1"], "depends_on": []},
            "dep": {"id": "dep", "parts": ["P2"], "depends_on": [{"id": "pre", "kind": "needs_positive"}]},
            "x": {"id": "x", "parts": ["P1"], "depends_on": []},
        }
        self.assertEqual(serves_open(avenues, {"P1"}), {"pre": True, "dep": True, "x": False})

    def test_a_prerequisite_inherits_the_priority_of_its_dependent(self):
        avenues = {a["id"]: a for a in (
            {"id": "root-mid", "priority": 8, "index": 0, "depends_on": []},
            {"id": "prereq-low", "priority": 3, "index": 1, "depends_on": []},
            {"id": "dep-high", "priority": 14, "index": 2, "depends_on": [{"id": "prereq-low", "kind": "needs_positive"}]},
        )}
        self.assertEqual(effective_priorities(avenues)["prereq-low"], 14)
        self.assertEqual(schedule_order(avenues), ["prereq-low", "dep-high", "root-mid"])


class SolveGateTest(Base):
    def test_warmup_pass_schedules_designs_by_priority(self):
        queue = self.start([avenue("a1", promise=1), avenue("a2", promise=3), avenue("a3"), avenue("a4", promise=0)],
                           "--max-active", "2")
        self.assertEqual([i["id"] for i in queue], ["a2", "a3"])
        first = queue[0]
        self.assertEqual((first["phase"], first["step"], first["output"]), ("design", "i1-design", "iter-1/card.json"))
        self.assertNotIn("tier", first)
        for key in ("dir", "iter_dir", "prev_dir", "data_dir", "venv", "card_sha", "deps", "problems", "max_iter"):
            self.assertIn(key, first)

    def test_full_positive_path_with_audit_on_the_audit_tier(self):
        self.start([avenue("a1"), avenue("a2", deps=[("a1", "needs_positive")])])
        self.assertEqual([i["id"] for i in self.queue()], ["a1"])
        sha = self.write_card("a1", 1)
        code, _ = self.gate()
        self.assertEqual(code, 1)
        item = self.item("a1")
        self.assertEqual((item["phase"], item["card_sha"]), ("run", sha))
        self.write_results("a1", 1, sha, self.GOOD)
        self.gate()
        item = self.item("a1")
        self.assertEqual((item["phase"], item["tier"]), ("audit", "high-deepseek"))
        self.write_audit("a1", 1, sha, {"t1": (0.81, 400), "t2": (0.739, 300)})
        self.gate()
        state = self.state()
        self.assertEqual(state["avenues"]["a1"]["status"], "positive")
        self.assertEqual([i["id"] for i in self.queue()], ["a2"])  # its needs_positive prerequisite held
        self.assertIn("Conclusion (solve gate", (self.out / "avenues" / "a1" / "report.md").read_text(encoding="utf-8"))
        self.assertIn("`positive`", (self.out / "solve-summary.md").read_text(encoding="utf-8"))

    def test_audit_with_other_numbers_starts_another_iteration(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        self.write_results("a1", 1, sha, self.GOOD)
        self.gate()
        self.write_audit("a1", 1, sha, {"t1": (0.60, 400), "t2": (0.74, 300)})
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["status"], a1["iteration"], a1["phase"]), ("active", 2, "design"))
        self.assertIn("auditor got 0.6", a1["iterations"][0]["audit"])
        self.assertEqual(self.item("a1")["prev_dir"].rsplit("/", 1)[-1], "iter-1")

    def test_auditor_reject_and_missing_recompute(self):
        self.start([avenue("a1"), avenue("a2")])
        for aid in ("a1", "a2"):
            sha = self.write_card(aid, 1)
        self.gate()
        for aid in ("a1", "a2"):
            self.write_results(aid, 1, sha_of(self, aid), self.GOOD)
        self.gate()
        self.write_audit("a1", 1, sha_of(self, "a1"), {"t1": (0.81, 400), "t2": (0.74, 300)}, verdict="reject")
        self.write_audit("a2", 1, sha_of(self, "a2"), {"t1": (0.81, 400)})
        self.gate()
        avenues = self.state()["avenues"]
        self.assertIn("auditor rejected", avenues["a1"]["iterations"][0]["audit"])
        self.assertIn("did not recompute t2", avenues["a2"]["iterations"][0]["audit"])
        self.assertEqual(avenues["a2"]["iteration"], 2)

    def test_negative_blocks_needs_positive_and_releases_uses_results(self):
        self.start([avenue("a1", promise=3), avenue("a2", deps=[("a1", "needs_positive")]),
                    avenue("a3", deps=[("a1", "uses_results")])], "--max-active", "1")
        sha = self.write_card("a1", 1)
        self.gate("--max-active", "1")
        self.write_results("a1", 1, sha, {"t1": (0.50, 400), "t2": (0.52, 300), "s1": (5000, 5000)})
        self.gate("--max-active", "1")
        self.assertEqual(self.item("a1")["phase"], "audit")
        self.write_audit("a1", 1, sha, {"t1": (0.50, 400), "t2": (0.52, 300)})
        self.gate("--max-active", "1")
        avenues = self.state()["avenues"]
        self.assertEqual(avenues["a1"]["status"], "negative")
        self.assertEqual(avenues["a2"]["status"], "blocked")
        self.assertEqual([i["id"] for i in self.queue()], ["a3"])

    def test_negative_needs_the_minimum_sample(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        self.write_results("a1", 1, sha, {"t1": (0.50, 40), "t2": (0.52, 300), "s1": (5000, 5000)})
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual(a1["iteration"], 2)
        self.assertTrue(any("below its pre-declared min_n" in r for r in a1["iterations"][0]["reasons"]))

    def test_three_inconclusive_iterations_end_inconclusive(self):
        self.start([avenue("a1")])
        for k in (1, 2, 3):
            doc = card("a1", k)
            doc["prediction"] = f"variant {k}"
            sha = self.write_card("a1", k, doc)
            self.gate()
            self.write_results("a1", k, sha, {"t1": (0.62, 400), "t2": (0.66, 300), "s1": (5000, 5000)})
            code, _ = self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual(a1["status"], "inconclusive")
        self.assertEqual(code, 0)
        self.assertEqual(self.queue(), [])
        self.assertIn("done", self.state()["stopped"])

    def test_an_identical_card_on_the_next_iteration_is_refused(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        self.write_results("a1", 1, sha, {"t1": (0.62, 400), "t2": (0.66, 300), "s1": (5000, 5000)})
        self.gate()
        self.write_card("a1", 2)  # create the scripts of iteration 2
        (self.iter_dir("a1", 2) / "card.json").write_bytes((self.iter_dir("a1", 1) / "card.json").read_bytes())
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["iteration"], a1["phase"]), (2, "design"))
        self.assertTrue(any("identical to iteration 1" in p for p in a1["problems"]), a1["problems"])

    def test_followups_of_a_followup_are_not_added(self):
        self.start([avenue("a1")])
        state = self.state()
        gate = solve_gate.Gate(self.out, str(self.out), state, solve_gate._parser().parse_args([str(self.out)]))
        parent = dict(state["avenues"]["a1"], origin="followup")
        gate.add_followups(parent, {"followups": [{"title": "Brand new idea about glaciers", "hypothesis": "ice melts"}]})
        self.assertEqual(list(gate.avenues), ["a1"])

    def test_card_changed_after_freeze_voids_the_iteration(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        doc = card("a1", 1)
        doc["tests"][0]["positive_if"]["value"] = 0.5
        write(self.iter_dir("a1", 1) / "card.json", doc)
        self.write_results("a1", 1, sha, self.GOOD)
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual(a1["iteration"], 2)
        self.assertIn("changed after the gate froze it", a1["iterations"][0]["reasons"][0])

    def test_replication_on_primary_data_does_not_count(self):
        self.start([avenue("a1")])
        doc = card("a1", 1)
        doc["tests"][1]["data"] = ["d1"]
        sha = self.write_card("a1", 1, doc)
        self.gate()
        self.write_results("a1", 1, sha, self.GOOD)
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual(a1["phase"], "design")
        self.assertTrue(any("reuses data" in r for r in a1["iterations"][0]["reasons"]))

    def test_e_value_threshold_for_p_values(self):
        self.assertAlmostEqual(e_value(0.01), 5.0)
        self.start([avenue("a1"), avenue("a2")])
        for aid in ("a1", "a2"):
            doc = card(aid, 1)
            doc["tests"][0]["p_value"] = True
            self.write_card(aid, 1, doc)
        self.gate()
        weak = {"t1": (0.81, 400, 0.04), "t2": (0.74, 300, 0.04), "s1": (5000, 5000)}
        strong = {"t1": (0.81, 400, 0.01), "t2": (0.74, 300, 0.01), "s1": (5000, 5000)}
        self.write_results("a1", 1, sha_of(self, "a1"), weak)
        self.write_results("a2", 1, sha_of(self, "a2"), strong)
        self.gate()
        avenues = self.state()["avenues"]
        self.assertEqual(avenues["a1"]["phase"], "design")  # 2.5 * 2.5 = 6.25 < 20
        self.assertEqual(avenues["a2"]["phase"], "audit")   # 5 * 5 = 25 >= 20

    def test_failed_sanity_test_or_decisive_deviation_blocks_a_strong_verdict(self):
        self.start([avenue("a1"), avenue("a2")])
        for aid in ("a1", "a2"):
            self.write_card(aid, 1)
        self.gate()
        self.write_results("a1", 1, sha_of(self, "a1"), {**self.GOOD, "s1": (10, 10)})
        self.write_results("a2", 1, sha_of(self, "a2"), self.GOOD)
        results = read(self.iter_dir("a2", 1) / "results.json")
        results["deviations"] = [{"what": "changed the split", "why": "crash", "affects_decision": True}]
        write(self.iter_dir("a2", 1) / "results.json", results)
        self.gate()
        avenues = self.state()["avenues"]
        self.assertEqual(avenues["a1"]["phase"], "design")
        self.assertEqual(avenues["a2"]["phase"], "design")
        self.assertTrue(any("sanity" in r for r in avenues["a1"]["iterations"][0]["reasons"]))
        self.assertTrue(any("deviation" in r for r in avenues["a2"]["iterations"][0]["reasons"]))

    def test_invalid_card_is_retried_then_fails(self):
        self.start([avenue("a1")])
        bad = card("a1", 1)
        del bad["tests"][0]["negative_if"]
        self.write_card("a1", 1, bad)
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["status"], a1["phase"], a1["attempts"]), ("active", "design", 1))
        self.assertIn("negative_if", self.item("a1")["problems"])
        self.gate()
        self.assertEqual(self.state()["avenues"]["a1"]["status"], "failed")

    def test_untestable_card_closes_the_avenue(self):
        self.start([avenue("a1")])
        write(self.iter_dir("a1", 1) / "card.json",
              {"avenue": "a1", "iteration": 1, "testable": False, "untestable_reason": "no public data"})
        code, _ = self.gate()
        self.assertEqual(self.state()["avenues"]["a1"]["status"], "untestable")
        self.assertEqual(code, 0)

    def test_a_lost_step_adds_one_empty_pass_before_stopping(self):
        self.start([avenue("a1")])
        code, _ = self.gate()  # no card: the clone failed
        self.assertEqual(code, 1)
        code, _ = self.gate()  # second failure: the avenue fails, but this pass lost a step
        self.assertEqual(self.state()["avenues"]["a1"]["status"], "failed")
        self.assertEqual((code, self.queue()), (1, []))
        code, _ = self.gate()  # the empty pass
        self.assertEqual(code, 0)

    def test_followups_are_added_once_capped_and_one_generation_deep(self):
        self.start([avenue("a1")], "--max-active", "1")
        sha = self.write_card("a1", 1)
        self.gate("--max-active", "1")
        ideas = [("Lattice spectra explain the gap", "the spectral gap closes at criticality"),
                 ("Lattice spectra explain the gaps", "the spectral gap closes at criticality."),  # near-duplicate
                 ("Soil microbiome carbon flux under drought", "drought halves respiration"),
                 ("Transformer attention sparsity predicts recall", "sparse heads carry recall")]
        proposals = [{"title": t, "hypothesis": h, "why": "result",
                      "scores": {"promise": 3, "impact": 2, "testability": 2, "cheapness": 2}} for t, h in ideas]
        self.write_results("a1", 1, sha, {"t1": (0.62, 400), "t2": (0.66, 300), "s1": (5000, 5000)}, followups=proposals)
        code, text = self.gate("--max-active", "1")
        avenues = self.state()["avenues"]
        self.assertIn("near-duplicate", text)
        self.assertEqual(sorted(a for a in avenues if a != "a1"), ["a1-f1", "a1-f2"])  # capped at 2
        self.assertEqual(avenues["a1-f2"]["title"], "Soil microbiome carbon flux under drought")
        self.assertEqual(avenues["a1-f1"]["depends_on"], [{"id": "a1", "kind": "uses_results"}])
        self.assertEqual(avenues["a1-f1"]["status"], "pending")  # waits for a1 to conclude
        self.assertTrue((self.out / "avenues" / "a1-f1" / "avenue.json").is_file())

    def test_missing_state_stops_the_loop(self):
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("STOP", text)
        self.assertTrue((self.out / "solve" / "gate-error.md").is_file())

    def drive_to_audit(self, aid="a1", values=None):
        sha = self.write_card(aid, 1)
        self.gate()
        self.write_results(aid, 1, sha, values or self.GOOD)
        self.gate()
        self.assertEqual(self.item(aid)["phase"], "audit")
        return sha

    def test_card_without_basis_is_refused(self):
        self.start([avenue("a1")])
        doc = card("a1", 1)
        del doc["tests"][0]["basis"]
        self.write_card("a1", 1, doc)
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["phase"], a1["attempts"]), ("design", 1))
        self.assertIn("`basis`", self.item("a1")["problems"])

    def test_missing_or_disagreeing_outputs_send_the_run_back_then_fail(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        self.write_results("a1", 1, sha, self.GOOD)
        (self.iter_dir("a1", 1) / "results" / "t1.json").unlink()
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["phase"], a1["attempts"]), ("run", 1))
        self.assertIn("results/t1.json is missing", self.item("a1")["problems"])
        self.write_results("a1", 1, sha, self.GOOD)
        write(self.iter_dir("a1", 1) / "results" / "t2.json", {"observed": 0.5, "n": 300})
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual(a1["status"], "failed")
        self.assertIn("differs from results/t2.json", a1["reason"])

    def test_nonzero_exit_code_on_a_ran_test_is_a_problem(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        self.write_results("a1", 1, sha, self.GOOD)
        results = read(self.iter_dir("a1", 1) / "results.json")
        results["tests"][0]["exit_code"] = 1
        write(self.iter_dir("a1", 1) / "results.json", results)
        self.gate()
        self.assertIn("exit_code 1", self.item("a1")["problems"])

    def test_secondary_tests_need_no_output_file(self):
        self.start([avenue("a1")])
        doc = card("a1", 1)
        doc["tests"].append({"id": "x1", "kind": "secondary", "data": ["d1"], "script": "tests/x1.py", "metric": "m",
                             "positive_if": {"op": ">=", "value": 0}})
        sha = self.write_card("a1", 1, doc)
        self.gate()
        self.write_results("a1", 1, sha, {**self.GOOD, "x1": (1, 10)})
        (self.iter_dir("a1", 1) / "results" / "x1.json").unlink()
        self.gate()
        self.assertEqual(self.item("a1")["phase"], "audit")

    def test_missing_pip_freeze_is_only_a_flag(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        self.write_results("a1", 1, sha, self.GOOD, freeze=False)
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual(a1["phase"], "audit")
        self.assertTrue(any("pip-freeze.txt" in f for f in a1["iterations"][0]["flags"]), a1["iterations"][0]["flags"])

    def test_auditor_judging_the_card_invalid_starts_another_iteration(self):
        self.start([avenue("a1")])
        sha = self.drive_to_audit()
        self.write_audit("a1", 1, sha, {"t1": (0.81, 400), "t2": (0.74, 300)}, valid=False,
                         validity_issues=["primary metric is a proxy"])
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["iteration"], a1["phase"]), (2, "design"))
        self.assertIn("judged the card invalid", a1["iterations"][0]["audit"])
        self.assertIn("proxy", a1["iterations"][0]["audit"])
        self.assertIn("Validity issue (audit): primary metric is a proxy",
                      (self.out / "avenues" / "a1" / "STATUS.md").read_text(encoding="utf-8"))

    def test_auditor_outputs_are_checked_retried_then_inconclusive(self):
        self.start([avenue("a1")])
        sha = self.drive_to_audit()
        self.write_audit("a1", 1, sha, {"t1": (0.81, 400), "t2": (0.74, 300)})
        (self.iter_dir("a1", 1) / "audit-rerun" / "t1.json").unlink()
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["phase"], a1["attempts"]), ("audit", 1))
        self.assertIn("audit-rerun/t1.json is missing", self.item("a1")["problems"])
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["iteration"], a1["phase"]), (2, "design"))
        self.assertIn("auditor outputs missing or inconsistent", a1["iterations"][0]["audit"])

    def test_a_rejecting_auditor_needs_no_rerun_outputs(self):
        self.start([avenue("a1")])
        sha = self.drive_to_audit()
        self.write_audit("a1", 1, sha, {"t1": (0.81, 400), "t2": (0.74, 300)}, verdict="reject")
        shutil.rmtree(self.iter_dir("a1", 1) / "audit-rerun")
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["iteration"], a1["phase"]), (2, "design"))
        self.assertIn("auditor rejected", a1["iterations"][0]["audit"])

    def test_avenues_on_settled_parts_run_last(self):
        one = ("--max-active", "1")
        self.start([avenue("a1", promise=3, impact=3, testability=3, cheapness=3), avenue("a2", promise=3, impact=3),
                    avenue("a3", promise=0, parts=("P2",))], *one)
        self.assertEqual([i["id"] for i in self.queue()], ["a1"])
        sha = self.write_card("a1", 1)
        self.gate(*one)
        self.write_results("a1", 1, sha, self.GOOD)
        self.gate(*one)
        self.write_audit("a1", 1, sha, {"t1": (0.81, 400), "t2": (0.739, 300)})
        self.gate(*one)
        state = self.state()
        self.assertEqual(state["avenues"]["a1"]["status"], "positive")
        self.assertEqual([i["id"] for i in self.queue()], ["a3"])  # a2 ranks higher but only covers the solved P1
        self.assertEqual({p["id"]: p["status"] for p in state["part_status"]}["P1"], "solved")

    def test_followup_novelty_defaults_to_unassessed(self):
        self.start([avenue("a1")])
        state = self.state()
        gate = solve_gate.Gate(self.out, str(self.out), state, solve_gate._parser().parse_args([str(self.out)]))
        parent = state["avenues"]["a1"]
        gate.add_followups(parent, {"followups": [
            {"title": "Lattice spectra explain the gap", "hypothesis": "the spectral gap closes",
             "novelty": "extends", "prior_art": ["doi:10.1/x"]},
            {"title": "Soil microbiome carbon flux under drought", "hypothesis": "drought halves respiration"}]})
        self.assertEqual((gate.avenues["a1-f1"]["novelty"], gate.avenues["a1-f1"]["prior_art"]), ("extends", ["doi:10.1/x"]))
        self.assertEqual(gate.avenues["a1-f2"]["novelty"], "unassessed")

    def test_summary_has_avenue_parts_and_run_tables(self):
        self.start([avenue("a1")])
        summary = (self.out / "solve-summary.md").read_text(encoding="utf-8")
        marks = ["## Avenues", "| Novelty |", "## Parts", "| P1 | `open` |", "| P2 | `uncovered` |", "## Run statistics"]
        positions = [summary.index(mark) for mark in marks]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("Novelty: new", (self.out / "avenues" / "a1" / "STATUS.md").read_text(encoding="utf-8"))

    def test_data_catalog_collects_manifests_with_roles(self):
        self.start([avenue("a1"), avenue("a2")])
        data = [{"id": "d1", "source": "https://example.org/d1", "role": "primary"},
                {"id": "d2", "source": "https://example.org/d2", "role": "replication"}]
        self.write_card("a1", 1, card("a1", 1, data=data))
        raw = self.tmp / "raw"
        raw.mkdir()
        (raw / "d1.csv").write_text("x\n1\n", encoding="utf-8")
        write(self.iter_dir("a1", 1) / "data-manifest.json", {"datasets": [
            {"id": "d1", "name": "one", "source": "https://example.org/d1",
             "files": [{"path": str((raw / "d1.csv").resolve()), "bytes": 4, "sha256": "x"}]},
            {"id": "d2", "name": "two", "source": "https://example.org/d2", "reused_from": "a0",
             "files": [{"path": str((raw / "missing.csv").resolve()), "bytes": 4, "sha256": "y"}]}]})
        manifest = self.iter_dir("a2", 1) / "data-manifest.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("not json", encoding="utf-8")
        self.gate()
        catalog = read(self.out / "solve" / "data-catalog.json")
        datasets = {d["id"]: d for d in catalog["datasets"]}
        self.assertEqual(len(catalog["datasets"]), 2)
        self.assertEqual((datasets["d1"]["role"], datasets["d1"]["files"][0]["exists"]), ("primary", True))
        self.assertEqual((datasets["d2"]["role"], datasets["d2"]["files"][0]["exists"], datasets["d2"]["reused_from"]),
                         ("replication", False, "a0"))
        self.assertEqual(len(catalog["unreadable"]), 1)
        self.assertTrue(catalog["unreadable"][0].endswith("data-manifest.json"))
        self.assertEqual(catalog["pass"], self.state()["pass"])

    def test_lessons_are_collected_deduplicated_and_capped(self):
        self.start([avenue("a1")])
        lessons_md = self.out / "solve" / "lessons.md"
        self.assertIn("No lessons yet.", lessons_md.read_text(encoding="utf-8"))
        entries = [("data-access", "Portal X needs no login"), ("data-access", "portal x needs NO login"),
                   ("environment", "Pin numpy below 3"), ("weird", "Odd topic note"),
                   ("tooling", "Use curl -L for redirects"), ("method", "L5 note"), ("method", "L6 note")]
        write(self.iter_dir("a1", 1) / "lessons-design.json",
              {"lessons": [{"topic": topic, "text": text} for topic, text in entries]})
        self.write_card("a1", 1)
        self.gate()
        text = lessons_md.read_text(encoding="utf-8")
        for fragment in ("## data-access", "## environment", "## tooling", "## other", "Portal X needs no login — a1 i1 design"):
            self.assertIn(fragment, text)
        for fragment in ("portal x needs NO login", "L5 note", "L6 note"):
            self.assertNotIn(fragment, text)

    def test_stats_count_steps_retries_and_lost_steps(self):
        self.start([avenue("a1")])
        self.gate()  # no card: a lost step, retried
        self.write_card("a1", 1)
        self.gate()
        state = self.state()
        self.assertEqual(state["stats"], {"steps": 2, "retries": 1, "lost_steps": 1,
                                          "audits_confirmed": 0, "audits_not_confirmed": 0})
        self.assertEqual(state["avenues"]["a1"]["retries"], 1)
        self.assertEqual(state["avenues"]["a1"]["lost_steps"], 1)
        summary = (self.out / "solve-summary.md").read_text(encoding="utf-8")
        for row in ("| Gate passes | 3 |", "| Steps checked | 2 |", "| Retries | 1 |", "| Lost steps | 1 |"):
            self.assertIn(row, summary)
        self.assertIn("Retries: 1; lost steps: 1", (self.out / "avenues" / "a1" / "STATUS.md").read_text(encoding="utf-8"))

    def test_audit_outcomes_are_counted(self):
        self.start([avenue("a1"), avenue("a2")])
        for aid in ("a1", "a2"):
            self.write_card(aid, 1)
        self.gate()
        for aid in ("a1", "a2"):
            self.write_results(aid, 1, sha_of(self, aid), self.GOOD)
        self.gate()
        self.write_audit("a1", 1, sha_of(self, "a1"), {"t1": (0.81, 400), "t2": (0.739, 300)})
        self.write_audit("a2", 1, sha_of(self, "a2"), {"t1": (0.60, 400), "t2": (0.74, 300)})
        self.gate()
        stats = self.state()["stats"]
        self.assertEqual(stats["audits_confirmed"], 1)
        self.assertEqual(stats["audits_not_confirmed"], 1)

    def test_stale_item_after_restart_is_ignored(self):
        self.start([avenue("a1")])
        sha = self.write_card("a1", 1)
        self.gate()
        write(self.out / "solve" / "queue.json", [{"id": "a1", "step": "i1-design"}])
        self.gate()
        a1 = self.state()["avenues"]["a1"]
        self.assertEqual((a1["phase"], a1["card_sha"]), ("run", sha))


def sha_of(test: Base, aid: str) -> str:
    return sha256_file(test.iter_dir(aid, 1) / "card.json")


class ReportCheckTest(Base):
    def finished_run(self):
        self.start([avenue("a1"), avenue("a2", promise=0)], "--max-active", "1")
        self.drive_to_positive("a1")
        state = self.state()
        self.assertEqual(state["avenues"]["a1"]["status"], "positive")

    def section_rows(self, name):
        rows, inside = [], False
        for line in (self.out / "solve-summary.md").read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                inside = line[3:].strip() == name
            elif inside and line.startswith("|"):
                rows.append(line)
        return "\n".join(rows)

    def report(self, table=None, findings=None, open_text=None, extra="", parts=None, run=None):
        rows = table or self.section_rows("Avenues")
        parts = parts if parts is not None else self.section_rows("Parts")
        run = run if run is not None else self.section_rows("Run statistics")
        findings = findings if findings is not None else "### a1 — the avenue\n\nNovelty `new`. It worked: t1 0.81. [details](avenues/a1/report.md)"
        open_text = (open_text if open_text is not None
                     else "- a2: still active when the run stopped.\n- P2: no avenue addressed it; needs a re-plan.")
        text = (f"# Final report\n\n## Answer\n\nPart P1 is solved by a1.{extra}\n\n{parts}\n\n## Avenues\n\n{rows}\n\n"
                f"## Findings\n\n{findings}\n\n## Open\n\n{open_text}\n\n## Run\n\nSix passes.\n\n{run}\n")
        (self.out / "final-report.md").write_text(text, encoding="utf-8")

    def check(self, *extra):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = report_check.main([str(self.out), *extra])
        return code, buf.getvalue()

    def test_a_report_built_from_the_summary_passes(self):
        self.finished_run()
        self.report()
        code, text = self.check()
        self.assertEqual(code, 0, text)
        self.assertEqual(read(self.out / "final-report-check.json")["status"], "ok")

    def test_wrong_status_missing_finding_open_and_links_fail(self):
        self.finished_run()
        rows = self.section_rows("Avenues").replace("`positive`", "`negative`")
        self.report(table=rows, findings="Nothing. [x](avenues/zz/report.md)", open_text="nothing")
        (self.out / "final-report-check.json").write_text("{}", encoding="utf-8")
        code, text = self.check()
        self.assertEqual(code, 1)
        for fragment in ("status as `positive`", "### subsection naming a1", "## Open must name a2", "avenues/zz/report.md does not exist"):
            self.assertIn(fragment, text)
        self.assertFalse((self.out / "final-report-check.json").exists())

    def test_word_cap(self):
        self.finished_run()
        self.report(extra=" word" * 200)
        code, text = self.check("--max-words", "100")
        self.assertEqual(code, 1)
        self.assertIn("words outside tables", text)

    def test_report_needs_parts_novelty_and_run_statistics(self):
        self.finished_run()
        self.report(parts="", findings="### a1 — the avenue\n\nIt worked. [details](avenues/a1/report.md)", run="")
        code, text = self.check()
        self.assertEqual(code, 1)
        for fragment in ("no Parts table row for P1", "novelty as `new`", "Run statistics table"):
            self.assertIn(fragment, text)
        self.report(parts=self.section_rows("Parts").replace("`solved`", "`open`"))
        code, text = self.check()
        self.assertIn("row of part P1 must give its status as `solved`", text)

    def test_open_must_name_unsettled_parts(self):
        self.finished_run()
        self.report(open_text="- a2: still active when the run stopped.")
        code, text = self.check()
        self.assertEqual(code, 1)
        self.assertIn("## Open must name part P2 (uncovered)", text)


if __name__ == "__main__":
    unittest.main()
