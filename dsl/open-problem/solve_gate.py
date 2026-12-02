"""Solve gate of open-problem.gaviero: `solve_gate.py OUT_DIR [options]`.

Runs as the solve loop's `until command` after every pass. The loop has one
body, `for w in json "OUT_DIR/solve/queue.json" { worker }`: every item is
one step of one avenue — design, run or audit of iteration k. The gate

  1. checks what each step of the pass delivered:
       design  iter-k/card.json, the pre-registered test card. Valid → the
               gate freezes it (sha256) and schedules the run. A card saying
               `testable: false` closes the avenue as untestable; a primary
               or replication test without a `basis` is refused.
       run     iter-k/results.json. Every primary, replication and sanity
               test marked ran must have exit_code 0 and an output file
               results/<test>.json holding its numbers. The gate — not an
               agent — computes the verdict from the card's rules and the
               measured numbers:
                 strong positive candidate: every primary test meets its
                   positive rule at its minimum n, a replication test on
                   data no primary test used does too, sanity tests pass, and
                   when tests report p-values the product of their e-values
                   (e = 0.5/sqrt(p)) reaches 1/alpha;
                 strong negative candidate: a primary test meets its negative
                   rule at its minimum n;
               a changed card, a decision-affecting deviation or a failed
               sanity test voids both. A candidate is audited; otherwise the
               iteration is inconclusive.
       audit   iter-k/audit.json from another model family. The candidate
               stands only if the auditor confirms, reproduced the decisive
               tests and its numbers agree with the runner's within 2 % and
               give the same verdict, and the auditor judges the card valid
               (`valid: true`); the auditor's re-run outputs under
               audit-rerun/ are checked the same way as the runner's.
     A step that delivered nothing or an invalid file is retried once with
     the problems listed; a second failure ends the avenue as failed.
  2. adds follow-up avenues proposed in results.json (at most 2 per planned
     avenue, one generation deep, up to --max-avenues in total);
  3. blocks avenues whose `needs_positive` prerequisite ended non-positive,
     and starts ready avenues (prerequisites concluded) by effective priority
     until --max-active avenues are in progress; avenues that serve a part
     not yet solved or refuted go first (their prerequisites inherit that
     rank);
  4. writes solve/state.json (with `part_status`, one status per part),
     solve/queue.json (the next pass) and solve/queue-passN.json, the views
     (STATUS.md, status.json, solve-summary.md with its Parts table,
     solve/order.md), solve/data-catalog.json (every dataset of every
     data-manifest.json), solve/lessons.md (the workers' operational notes
     from iter-k/lessons-<phase>.json), solve/journal.md, and appends the
     gate's conclusion to avenues/<id>/report.md when an avenue concludes;
  5. prints a short report (it reaches the next pass as GATE_FEEDBACK).

An avenue ends `inconclusive` after --max-iter iterations without a strong,
audited verdict.

Exit codes: 0 = stop the loop (nothing left to run, or state.json unusable —
then solve/gate-error.md says why); 1 = run another pass. When the last pass
lost a step (an agent failed), the gate first schedules one empty pass so the
loop ends on a clean pass and the post-loop report still runs.
Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from solve_common import (  # noqa: E402
    DECISIVE_KINDS,
    FOR_MAX,
    LESSON_TOPICS,
    MAX_LESSONS,
    SAFE_ID,
    SETTLED_PARTS,
    STAT_KEYS,
    TEST_KINDS,
    GateInputError,
    append_text,
    as_dict,
    as_int,
    as_list,
    as_number,
    as_str,
    cap_text,
    close_enough,
    e_value,
    fmt_num,
    load_json,
    norm_title,
    one_line,
    rule_met,
    rule_problem,
    sha256_file,
    similar,
    str_list,
    try_json,
    utf8_stdout,
    write_json,
    write_text,
)
from solve_state import (  # noqa: E402
    STATUS_WORDS,
    avenue_dir,
    effective_priorities,
    is_terminal,
    iteration_record,
    new_avenue,
    part_rollup,
    serves_open,
    status_counts,
    test_row,
    write_views,
)

MAX_ATTEMPTS = 2
FOLLOWUPS_PER_AVENUE = 2
SIMILAR = 0.85
OUTPUT_OF = {"design": "card.json", "run": "results.json", "audit": "audit.json"}


# ── card, results, audit ─────────────────────────────────────────────────────


def validate_card(card: Any, aid: str, k: int, iter_dir: Path, prev_sha: str, sha: str) -> tuple[list[str], list[str]]:
    """(problems, warnings). An untestable card has no problems if it says why."""
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(card, dict):
        return ["card.json must be a JSON object"], warnings
    if as_str(card.get("avenue")) != aid:
        problems.append(f"card.avenue must be {aid!r}")
    if as_int(card.get("iteration"), -1) != k:
        problems.append(f"card.iteration must be {k}")
    if card.get("testable") is False:
        if not as_str(card.get("untestable_reason")):
            problems.append("a card with testable false needs `untestable_reason`")
        return problems, warnings
    if card.get("testable") is not True:
        problems.append("card.testable must be true or false")
    if not as_str(card.get("hypothesis")):
        problems.append("card.hypothesis is missing")
    if prev_sha and sha == prev_sha:
        problems.append(f"the card is identical to iteration {k - 1}'s: change the data, the design or the tests")

    data_ids: set[str] = set()
    for i, dataset in enumerate(as_list(card.get("data"))):
        dataset = as_dict(dataset)
        did = as_str(dataset.get("id"))
        if not SAFE_ID.fullmatch(did):
            problems.append(f"data[{i}].id {did!r} is not a safe id")
        elif did in data_ids:
            problems.append(f"data[{i}].id {did!r} is used twice")
        data_ids.add(did)
        if not as_str(dataset.get("source")):
            problems.append(f"data[{i}] ({did}) needs `source` (URL, DOI or how it is generated)")
    if not data_ids:
        problems.append("card.data must list at least one dataset")

    tests = as_list(card.get("tests"))
    test_ids: set[str] = set()
    primaries: list[dict] = []
    replications: list[dict] = []
    for i, test in enumerate(tests):
        test = as_dict(test)
        tid = as_str(test.get("id"))
        where = f"tests[{i}] ({tid or '?'})"
        if not SAFE_ID.fullmatch(tid):
            problems.append(f"{where}: id is not a safe id")
        elif tid in test_ids:
            problems.append(f"{where}: id used twice")
        test_ids.add(tid)
        kind = as_str(test.get("kind"))
        if kind not in TEST_KINDS:
            problems.append(f"{where}: kind must be one of {', '.join(TEST_KINDS)}")
        if not as_str(test.get("metric")):
            problems.append(f"{where}: `metric` is missing")
        used = str_list(test.get("data"))
        if not used:
            problems.append(f"{where}: `data` must name the dataset ids it uses")
        for did in used:
            if did not in data_ids:
                problems.append(f"{where}: dataset {did!r} is not in card.data")
        problem = rule_problem(test.get("positive_if"), f"{where}.positive_if")
        if problem:
            problems.append(problem)
        if kind == "primary" or test.get("negative_if") is not None:
            problem = rule_problem(test.get("negative_if"), f"{where}.negative_if")
            if problem:
                problems.append(problem)
        if kind in ("primary", "replication"):
            min_n = test.get("min_n")
            if isinstance(min_n, bool) or not isinstance(min_n, int) or min_n < 1:
                problems.append(f"{where}: min_n must be a positive integer for a {kind} test")
        if kind in ("primary", "replication") and not as_str(test.get("basis")):
            problems.append(f"{where}: `basis` (why these thresholds and min_n, with a source) is missing")
        script = as_str(test.get("script"))
        if not script:
            problems.append(f"{where}: `script` (path under the iteration folder) is missing")
        elif ".." in Path(script).parts or Path(script).is_absolute():
            problems.append(f"{where}: script must be a relative path inside the iteration folder")
        elif not (iter_dir / script).is_file():
            problems.append(f"{where}: script {script} does not exist in {iter_dir}")
        if kind == "primary":
            primaries.append(test)
        elif kind == "replication":
            replications.append(test)
    if not primaries:
        problems.append("the card needs at least one primary test")
    if not problems:
        primary_data = {d for t in primaries for d in str_list(t.get("data"))}
        if not any(set(str_list(t.get("data"))).isdisjoint(primary_data) for t in replications):
            warnings.append("no replication test on data the primary tests do not use: a positive cannot be strong this iteration")
    return problems, warnings


def results_problems(results: Any, aid: str, k: int, card: dict) -> list[str]:
    problems: list[str] = []
    if not isinstance(results, dict):
        return ["results.json must be a JSON object"]
    if as_str(results.get("avenue")) != aid:
        problems.append(f"results.avenue must be {aid!r}")
    if as_int(results.get("iteration"), -1) != k:
        problems.append(f"results.iteration must be {k}")
    card_ids = {as_str(as_dict(t).get("id")) for t in as_list(card.get("tests"))}
    if not isinstance(results.get("tests"), list):
        problems.append("results.tests must be a list")
    for i, test in enumerate(as_list(results.get("tests"))):
        tid = as_str(as_dict(test).get("id"))
        if tid not in card_ids:
            problems.append(f"results.tests[{i}].id {tid!r} is not a test of the card")
        if as_str(as_dict(test).get("status")) not in ("ran", "failed", "skipped"):
            problems.append(f"results.tests[{i}] ({tid}): status must be ran, failed or skipped")
    return problems


def measured(results: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for test in as_list(results.get("tests")):
        test = as_dict(test)
        tid = as_str(test.get("id"))
        if tid:
            out[tid] = test
    return out


def output_problems(entry: dict, iter_dir: Path, where: str, prefix: str) -> list[str]:
    """A decisive test's provenance: exit code 0, and its first output (under `prefix`) holds its numbers."""
    problems: list[str] = []
    code = entry.get("exit_code")
    if isinstance(code, bool) or not isinstance(code, int):
        problems.append(f"{where}: `exit_code` (the command's exit status, an integer) is missing")
    elif code != 0:
        problems.append(f'{where}: exit_code {code} — a test that did not exit 0 has status "failed"')
    outputs = str_list(entry.get("outputs"))
    if not outputs:
        problems.append(f"{where}: `outputs` must list the test's JSON output first ({prefix}<test id>.json)")
        return problems
    first = outputs[0].replace("\\", "/")
    if Path(first).is_absolute() or ".." in Path(first).parts or not first.startswith(prefix):
        problems.append(f"{where}: outputs[0] {first!r} must be a relative path under {prefix}")
        return problems
    data, problem = try_json(iter_dir / first)
    if problem:
        problems.append(f"{where}: {problem}")
        return problems
    if not isinstance(data, dict):
        problems.append(f"{where}: {first} must hold one JSON object")
        return problems
    for key in ("observed", "n", "p_value"):
        reported = as_number(entry.get(key))
        if reported is None:
            continue
        found = as_number(data.get(key))
        if found is None:
            problems.append(f"{where}: {first} has no numeric `{key}`, but {fmt_num(reported)} is reported")
        elif not close_enough(reported, found):
            problems.append(f"{where}: `{key}` {fmt_num(reported)} differs from {first}'s {fmt_num(found)}")
    return problems


def provenance_problems(results: dict, card: dict, iter_dir: Path) -> list[str]:
    kinds = {as_str(as_dict(t).get("id")): as_str(as_dict(t).get("kind")) for t in as_list(card.get("tests"))}
    problems: list[str] = []
    for i, test in enumerate(as_list(results.get("tests"))):
        test = as_dict(test)
        tid = as_str(test.get("id"))
        if as_str(test.get("status")) == "ran" and kinds.get(tid) in DECISIVE_KINDS:
            problems += output_problems(test, iter_dir, f"results.tests[{i}] ({tid})", "results/")
    return problems


def audit_output_problems(audit: Any, iter_dir: Path) -> list[str]:
    """Only a confirming audit must show its re-run outputs."""
    if not isinstance(audit, dict) or as_str(audit.get("verdict")) != "confirm":
        return []
    problems: list[str] = []
    for i, entry in enumerate(as_list(audit.get("recomputed"))):
        entry = as_dict(entry)
        problems += output_problems(entry, iter_dir, f"audit.recomputed[{i}] ({as_str(entry.get('id'))})", "audit-rerun/")
    return problems


def evaluate(card: dict, values: dict[str, dict], deviations: list, alpha: float) -> dict:
    """The gate's verdict for one iteration, from the card's rules alone."""
    rows: list[dict] = []
    reasons: list[str] = []
    by_kind: dict[str, list[dict]] = {kind: [] for kind in TEST_KINDS}
    for test in as_list(card.get("tests")):
        test = as_dict(test)
        tid = as_str(test.get("id"))
        got = as_dict(values.get(tid))
        ran = as_str(got.get("status")) == "ran"
        observed = as_number(got.get("observed")) if ran else None
        n = as_number(got.get("n")) if ran else None
        p_value = as_number(got.get("p_value")) if ran else None
        if p_value is not None and not 0 < p_value <= 1:
            p_value = None
        pos = rule_met(test.get("positive_if"), observed)
        neg = test.get("negative_if") is not None and rule_met(test.get("negative_if"), observed)
        min_n = as_int(test.get("min_n"), 0)
        n_ok = min_n <= 0 or (n is not None and n >= min_n)
        row = test_row(test, observed, n, p_value, pos, neg)
        row.update({"ran": ran, "n_ok": n_ok, "data": str_list(test.get("data")), "wants_p": test.get("p_value") is True})
        rows.append(row)
        by_kind.setdefault(row["kind"], []).append(row)
        if pos and neg:
            reasons.append(f"{tid}: observed {fmt_num(observed)} meets both its positive and negative rule")
        if not ran and row["kind"] in ("primary", "replication"):
            reasons.append(f"{tid} ({row['kind']}) did not run")
        elif ran and observed is None and row["kind"] in ("primary", "replication", "sanity"):
            reasons.append(f"{tid}: no numeric `observed` value")
        elif ran and not n_ok and row["kind"] in ("primary", "replication"):
            reasons.append(f"{tid}: n {fmt_num(n)} is below its pre-declared min_n {min_n}")

    primaries = by_kind["primary"]
    primary_data = {d for row in primaries for d in row["data"]}
    replications = [row for row in by_kind["replication"] if set(row["data"]).isdisjoint(primary_data)]
    if by_kind["replication"] and not replications:
        reasons.append("every replication test reuses data of a primary test: it does not count")
    contradictory = any(row["pos"] and row["neg"] for row in rows)

    sanity_failed = [row["id"] for row in by_kind["sanity"] if row["ran"] and not row["pos"]]
    sanity_missing = [row["id"] for row in by_kind["sanity"] if not row["ran"]]
    if sanity_failed:
        reasons.append(f"sanity test(s) failed: {', '.join(sanity_failed)}")
    if sanity_missing:
        reasons.append(f"sanity test(s) did not run: {', '.join(sanity_missing)}")
    decisive_deviation = [one_line(as_str(as_dict(d).get("what")), 100) for d in as_list(deviations)
                          if as_dict(d).get("affects_decision") is True]
    if decisive_deviation:
        reasons.append("deviation from the card that affects the decision: " + "; ".join(decisive_deviation))
    blocked = contradictory or bool(sanity_failed or sanity_missing or decisive_deviation)

    positive = bool(primaries) and all(r["ran"] and r["pos"] and r["n_ok"] for r in primaries) and any(
        r["ran"] and r["pos"] and r["n_ok"] for r in replications)
    if primaries and all(r["ran"] and r["pos"] and r["n_ok"] for r in primaries) and not positive:
        reasons.append("every primary test is positive but no independent replication is")
    combined: Optional[float] = None
    p_rows = [r for r in primaries + replications if r["ran"] and r["p_value"] is not None]
    missing_p = [r["id"] for r in primaries + replications if r["ran"] and r["wants_p"] and r["p_value"] is None]
    if p_rows:
        combined = math.prod(e_value(r["p_value"]) for r in p_rows)
    if positive and missing_p:
        positive = False
        reasons.append(f"test(s) {', '.join(missing_p)} declared a p-value but reported none")
    if positive and combined is not None and combined < 1 / alpha:
        positive = False
        reasons.append(f"combined e-value {fmt_num(combined)} is below 1/alpha = {fmt_num(1 / alpha)}")
    negative = any(r["ran"] and r["neg"] and r["n_ok"] for r in primaries)

    candidate = ""
    if not blocked:
        if positive and not negative:
            candidate = "positive"
        elif negative and not positive:
            candidate = "negative"
        elif positive and negative:
            reasons.append("primary tests point both ways")
    if not candidate and not reasons:
        reasons.append("no primary test crossed its positive or negative threshold")
    return {"candidate": candidate, "rows": rows, "e_value": combined, "reasons": reasons}


def audit_confirms(audit: Any, card: dict, results: dict, verdict: dict, frozen: str, alpha: float) -> tuple[bool, str]:
    if not isinstance(audit, dict):
        return False, "audit.json is not a JSON object"
    if as_str(audit.get("card_sha256")) != frozen:
        return False, "the auditor checked a different card (card_sha256 differs)"
    if as_str(audit.get("verdict")) != "confirm":
        return False, "auditor rejected: " + one_line(as_str(audit.get("reason")) or "no reason given", 200)
    if audit.get("reproduced") is not True:
        return False, "auditor did not reproduce the decisive tests"
    if audit.get("faithful") is not True:
        return False, "auditor found the code unfaithful to the card"
    if audit.get("valid") is not True:
        issues = [one_line(i, 100) for i in str_list(audit.get("validity_issues"))[:3]]
        return False, "auditor judged the card invalid: " + ("; ".join(issues) or "no issue given")
    blocking = [one_line(as_str(as_dict(i).get("what")), 100) for i in as_list(audit.get("issues"))
                if as_str(as_dict(i).get("severity")) == "blocking"]
    if blocking:
        return False, "blocking issue(s): " + "; ".join(blocking)
    recomputed = {as_str(as_dict(r).get("id")): as_dict(r) for r in as_list(audit.get("recomputed"))}
    runner = measured(results)
    decisive = [row for row in verdict["rows"] if row["kind"] in ("primary", "replication") and row["ran"]]
    for row in decisive:
        mine = recomputed.get(row["id"])
        if mine is None:
            return False, f"auditor did not recompute {row['id']}"
        if not close_enough(as_number(mine.get("observed")), row["observed"]):
            return False, f"{row['id']}: auditor got {fmt_num(as_number(mine.get('observed')))}, runner {fmt_num(row['observed'])}"
        if row["n"] is not None and as_number(mine.get("n")) is not None and not close_enough(as_number(mine.get("n")), row["n"]):
            return False, f"{row['id']}: auditor's n {fmt_num(as_number(mine.get('n')))} differs from the runner's {fmt_num(row['n'])}"
    merged = {tid: dict(entry) for tid, entry in runner.items()}
    for tid, mine in recomputed.items():
        if tid in merged:
            for key in ("observed", "n", "p_value"):
                if mine.get(key) is not None:
                    merged[tid][key] = mine[key]
    again = evaluate(card, merged, as_list(results.get("deviations")), alpha)
    if again["candidate"] != verdict["candidate"]:
        return False, f"with the auditor's numbers the verdict is {again['candidate'] or 'inconclusive'}, not {verdict['candidate']}"
    return True, "confirmed: reproduced, faithful, numbers agree"


# ── run memory: data catalog and lessons ─────────────────────────────────────


def _iteration_of(folder: Path) -> int:
    return as_int(folder.name.split("-", 1)[-1], 0)


def build_data_catalog(out: Path, avenues: dict[str, dict]) -> dict:
    """Every dataset of every iteration, from the data manifests (contract C9). No hashing."""
    datasets: list[dict] = []
    unreadable: list[str] = []
    for aid in sorted(avenues):
        paths = sorted(avenue_dir(out, aid).glob("iter-*/data-manifest.json"), key=lambda p: _iteration_of(p.parent))
        for manifest_path in paths:
            manifest, problem = try_json(manifest_path)
            if problem or not isinstance(manifest, dict):
                unreadable.append(str(manifest_path))
                continue
            card, _ = try_json(manifest_path.parent / "card.json")
            roles = {as_str(as_dict(d).get("id")): as_str(as_dict(d).get("role")) for d in as_list(as_dict(card).get("data"))}
            for dataset in as_list(manifest.get("datasets")):
                dataset = as_dict(dataset)
                did = as_str(dataset.get("id"))
                files = []
                for entry in as_list(dataset.get("files")):
                    entry = as_dict(entry)
                    path = as_str(entry.get("path"))
                    files.append({"path": path, "bytes": as_int(entry.get("bytes"), 0), "sha256": as_str(entry.get("sha256")),
                                  "exists": bool(path) and Path(path).is_absolute() and Path(path).is_file()})
                datasets.append({"avenue": aid, "iteration": _iteration_of(manifest_path.parent), "id": did,
                                 "name": as_str(dataset.get("name")), "source": as_str(dataset.get("source")),
                                 "license": as_str(dataset.get("license")), "retrieved": as_str(dataset.get("retrieved")),
                                 "role": roles.get(did, ""), "reused_from": as_str(dataset.get("reused_from")), "files": files})
    return {"datasets": datasets, "unreadable": unreadable}


def build_lessons(out: Path, avenues: dict[str, dict]) -> str:
    """solve/lessons.md from every iter-*/lessons-<phase>.json (contract C10)."""
    seen: set[str] = set()
    by_topic: dict[str, list[str]] = {topic: [] for topic in LESSON_TOPICS + ("other",)}
    for aid in sorted(avenues):
        paths = sorted(avenue_dir(out, aid).glob("iter-*/lessons-*.json"), key=lambda p: (_iteration_of(p.parent), p.name))
        for path in paths:
            doc, problem = try_json(path)
            if problem:
                continue
            phase = path.stem[len("lessons-"):]
            for lesson in as_list(as_dict(doc).get("lessons"))[:MAX_LESSONS]:
                lesson = as_dict(lesson)
                text = one_line(as_str(lesson.get("text")), 300)
                key = norm_title(text)
                if not text or key in seen:
                    continue
                seen.add(key)
                topic = as_str(lesson.get("topic"))
                topic = topic if topic in LESSON_TOPICS else "other"
                source = one_line(as_str(lesson.get("source")), 160)
                by_topic[topic].append(f"- {text} — {aid} i{_iteration_of(path.parent)} {phase}" + (f" ({source})" if source else ""))
    lines = ["# Lessons from this run", "",
             "Operational notes written by the workers: how to reach a source, install or run a tool, avoid a pitfall.",
             "They are not results, and the solve gate never reads them for a verdict. Rewritten after every pass.", ""]
    if not any(by_topic.values()):
        lines.append("No lessons yet.")
    for topic, items in by_topic.items():
        if items:
            lines += [f"## {topic}", "", *items, ""]
    return "\n".join(lines).rstrip() + "\n"


# ── the state machine ────────────────────────────────────────────────────────


class Gate:
    def __init__(self, out: Path, out_arg: str, state: dict, args: argparse.Namespace) -> None:
        self.out = out
        self.out_arg = out_arg.rstrip("/\\")
        self.state = state
        self.args = args
        self.avenues: dict[str, dict] = state["avenues"]
        self.lines: list[str] = []
        self.lost_step = False
        self.pass_n = int(state.get("pass", 0)) + 1
        state["pass"] = self.pass_n
        cfg = state.setdefault("config", {})
        cfg["max_iter"] = args.max_iter
        cfg["max_avenues"] = args.max_avenues
        cfg["max_active"] = args.max_active
        self.stats = state.setdefault("stats", {})
        for key in STAT_KEYS:
            self.stats[key] = as_int(self.stats.get(key), 0)

    def log(self, text: str) -> None:
        self.lines.append(text)

    def count_retry(self, avenue: dict) -> None:
        avenue["retries"] = as_int(avenue.get("retries"), 0) + 1
        self.stats["retries"] += 1

    def mark_lost(self, avenue: dict) -> None:
        self.lost_step = True
        avenue["lost_steps"] = as_int(avenue.get("lost_steps"), 0) + 1
        self.stats["lost_steps"] += 1

    def count_audit(self, confirmed: bool) -> None:
        self.stats["audits_confirmed" if confirmed else "audits_not_confirmed"] += 1

    def iter_dir(self, aid: str, k: int) -> Path:
        return avenue_dir(self.out, aid) / f"iter-{k}"

    def retry_or_fail(self, avenue: dict, problems: list[str], what: str) -> None:
        avenue["attempts"] = int(avenue.get("attempts", 0)) + 1
        avenue["problems"] = problems[:8]
        if avenue["attempts"] >= MAX_ATTEMPTS:
            self.conclude(avenue, "failed", f"{what} failed twice: {'; '.join(problems[:3])}")
        else:
            self.count_retry(avenue)
            self.log(f"{avenue['id']} i{avenue['iteration']} {avenue['phase']}: retry — {'; '.join(problems[:3])}")

    def next_iteration(self, avenue: dict, reason: str) -> None:
        k = avenue["iteration"]
        if k >= self.args.max_iter:
            self.conclude(avenue, "inconclusive", f"no strong conclusion after {k} iteration(s); last: {reason}")
            return
        avenue.update({"iteration": k + 1, "phase": "design", "attempts": 0, "card_sha": "", "problems": []})
        self.log(f"{avenue['id']} i{k} inconclusive ({one_line(reason, 120)}) → iteration {k + 1} design")

    def conclude(self, avenue: dict, status: str, reason: str) -> None:
        avenue.update({"status": status, "reason": one_line(reason, 300), "phase": "", "problems": [],
                       "concluded_pass": self.pass_n})
        self.log(f"{avenue['id']} → {status}: {one_line(reason, 160)}")
        report = avenue_dir(self.out, avenue["id"]) / "report.md"
        append_text(report, (
            f"\n\n## Conclusion (solve gate, pass {self.pass_n})\n\n"
            f"**Status: `{status}`** — {STATUS_WORDS.get(status, '')}.\n\n{reason}\n\n"
            f"Tests, numbers and audits per iteration: [STATUS.md](STATUS.md).\n"))

    # design ──────────────────────────────────────────────────────────────

    def step_design(self, avenue: dict) -> None:
        aid, k = avenue["id"], avenue["iteration"]
        iter_dir = self.iter_dir(aid, k)
        card_path = iter_dir / "card.json"
        card, problem = try_json(card_path)
        if problem:
            # A missing or unparsable `produces json` file means the clone failed.
            self.mark_lost(avenue)
            self.retry_or_fail(avenue, [problem], "design")
            return
        sha = sha256_file(card_path)
        prev = next((r.get("card_sha", "") for r in avenue.get("iterations", []) if r.get("iteration") == k - 1), "")
        problems, warnings = validate_card(card, aid, k, iter_dir, prev, sha)
        if problems:
            self.retry_or_fail(avenue, problems, "design")
            return
        record = iteration_record(avenue, k)
        if card.get("testable") is False:
            record.update({"verdict": "untestable", "reasons": [one_line(as_str(card.get("untestable_reason")), 300)]})
            self.conclude(avenue, "untestable", as_str(card.get("untestable_reason")))
            return
        record.update({"card_sha": sha, "flags": warnings})
        avenue.update({"card_sha": sha, "phase": "run", "attempts": 0, "problems": []})
        self.log(f"{aid} i{k} design: card frozen (sha {sha[:12]}) → run" + (f"; warning: {warnings[0]}" if warnings else ""))

    # run ─────────────────────────────────────────────────────────────────

    def load_frozen_card(self, avenue: dict) -> tuple[Optional[dict], Optional[str]]:
        card_path = self.iter_dir(avenue["id"], avenue["iteration"]) / "card.json"
        if not card_path.is_file():
            return None, "card.json disappeared after it was frozen"
        if sha256_file(card_path) != avenue.get("card_sha"):
            return None, "card.json changed after the gate froze it"
        card, problem = try_json(card_path)
        return (card, None) if not problem else (None, problem)

    def step_run(self, avenue: dict) -> None:
        aid, k = avenue["id"], avenue["iteration"]
        record = iteration_record(avenue, k)
        results_path = self.iter_dir(aid, k) / "results.json"
        results, problem = try_json(results_path)
        if problem:
            self.mark_lost(avenue)
            self.retry_or_fail(avenue, [problem], "run")
            return
        card, void = self.load_frozen_card(avenue)
        if void:
            record.update({"verdict": "inconclusive", "reasons": [void]})
            self.next_iteration(avenue, void)
            return
        problems = results_problems(results, aid, k, card)
        if not problems:
            problems = provenance_problems(results, card, self.iter_dir(aid, k))
        if problems:
            self.retry_or_fail(avenue, problems, "run")
            return
        self.add_followups(avenue, results)
        if as_str(results.get("card_sha256")) != avenue["card_sha"]:
            reason = "results.json names a different card (card_sha256 differs from the frozen card)"
            record.update({"verdict": "inconclusive", "reasons": [reason]})
            self.next_iteration(avenue, reason)
            return
        verdict = evaluate(card, measured(results), as_list(results.get("deviations")), self.args.alpha)
        record.update({"tests": verdict["rows"], "e_value": verdict["e_value"], "reasons": verdict["reasons"],
                       "candidate": verdict["candidate"]})
        if not (self.iter_dir(aid, k) / "results" / "pip-freeze.txt").is_file():
            flag = "results/pip-freeze.txt is missing: the run's environment is not recorded"
            if flag not in record.setdefault("flags", []):
                record["flags"].append(flag)
        if verdict["candidate"]:
            record["verdict"] = f"{verdict['candidate']} candidate"
            avenue.update({"phase": "audit", "attempts": 0, "problems": []})
            self.log(f"{aid} i{k} run: strong {verdict['candidate']} candidate → audit")
        else:
            record["verdict"] = "inconclusive"
            self.next_iteration(avenue, verdict["reasons"][0])

    def add_followups(self, parent: dict, results: dict) -> None:
        if parent.get("origin") != "plan":
            return
        known_parts = {p.get("id") for p in self.state.get("parts", [])}
        for proposal in as_list(results.get("followups")):
            proposal = as_dict(proposal)
            title, hypothesis = as_str(proposal.get("title")), as_str(proposal.get("hypothesis"))
            if not title or not hypothesis:
                continue
            if parent.get("followups", 0) >= FOLLOWUPS_PER_AVENUE:
                break
            if len(self.avenues) >= self.args.max_avenues:
                self.log(f"follow-up {one_line(title, 60)!r} of {parent['id']} not added: --max-avenues {self.args.max_avenues} reached")
                break
            if any(similar(title, a["title"]) >= SIMILAR or similar(hypothesis, a["hypothesis"]) >= SIMILAR
                   for a in self.avenues.values()):
                self.log(f"follow-up {one_line(title, 60)!r} of {parent['id']} skipped: near-duplicate of an avenue")
                continue
            parent["followups"] = parent.get("followups", 0) + 1
            fid = f"{parent['id']}-f{parent['followups']}"
            parts = [p for p in str_list(proposal.get("parts")) if p in known_parts] or list(parent.get("parts", []))
            entry = {"id": fid, "title": title, "hypothesis": hypothesis, "parts": parts,
                     "approach": as_str(proposal.get("approach")), "positive_if": as_str(proposal.get("positive_if")),
                     "negative_if": as_str(proposal.get("negative_if")), "why": as_str(proposal.get("why")),
                     "novelty": as_str(proposal.get("novelty")), "prior_art": str_list(proposal.get("prior_art")),
                     "depends_on": [{"id": parent["id"], "kind": "uses_results"}],
                     "scores": {key: as_dict(proposal.get("scores")).get(key, 1)
                                for key in ("promise", "impact", "testability", "cheapness")}}
            avenue = new_avenue(entry, "followup", parent["id"], len(self.avenues))
            self.avenues[fid] = avenue
            self.state.setdefault("order", []).append(fid)
            folder = avenue_dir(self.out, fid)
            folder.mkdir(parents=True, exist_ok=True)
            cfg = self.state.get("config", {})
            write_json(folder / "avenue.json", {**entry, "data_dir": str(Path(cfg.get("data_dir", "")) / fid),
                                                "venv": cfg.get("venv", "")})
            self.log(f"added follow-up {fid} (priority {avenue['priority']}): {one_line(title, 80)}")

    # audit ───────────────────────────────────────────────────────────────

    def step_audit(self, avenue: dict) -> None:
        aid, k = avenue["id"], avenue["iteration"]
        record = iteration_record(avenue, k)
        audit_path = self.iter_dir(aid, k) / "audit.json"
        audit, problem = try_json(audit_path)
        if problem:
            self.mark_lost(avenue)
            avenue["attempts"] = int(avenue.get("attempts", 0)) + 1
            if avenue["attempts"] < MAX_ATTEMPTS:
                avenue["problems"] = [problem]
                self.count_retry(avenue)
                self.log(f"{aid} i{k} audit: retry — {problem}")
                return
            record.update({"audit": "missing", "verdict": "inconclusive"})
            record["reasons"] = record.get("reasons", []) + ["the audit failed twice"]
            self.count_audit(False)
            self.next_iteration(avenue, "the audit failed twice")
            return
        problems = audit_output_problems(audit, self.iter_dir(aid, k))
        if problems:
            avenue["attempts"] = int(avenue.get("attempts", 0)) + 1
            if avenue["attempts"] < MAX_ATTEMPTS:
                avenue["problems"] = problems[:8]
                self.count_retry(avenue)
                self.log(f"{aid} i{k} audit: retry — {'; '.join(problems[:3])}")
                return
            record.update({"audit": "rejected — auditor outputs missing or inconsistent: " + one_line("; ".join(problems[:2]), 200),
                           "verdict": "inconclusive"})
            self.count_audit(False)
            self.next_iteration(avenue, "audit: auditor outputs missing or inconsistent")
            return
        issues = [one_line(i, 300) for i in str_list(as_dict(audit).get("validity_issues"))[:8]]
        if issues:
            record["validity_issues"] = issues
        card, void = self.load_frozen_card(avenue)
        results, problem = try_json(self.iter_dir(aid, k) / "results.json")
        if void or problem:
            reason = void or problem
            record.update({"audit": "void", "verdict": "inconclusive", "reasons": record.get("reasons", []) + [reason]})
            self.count_audit(False)
            self.next_iteration(avenue, reason)
            return
        verdict = evaluate(card, measured(results), as_list(results.get("deviations")), self.args.alpha)
        confirmed, why = audit_confirms(audit, card, results, verdict, avenue["card_sha"], self.args.alpha)
        if confirmed and verdict["candidate"]:
            record.update({"audit": why, "verdict": verdict["candidate"]})
            self.count_audit(True)
            self.conclude(avenue, verdict["candidate"], f"iteration {k}: {why}")
        else:
            record.update({"audit": f"rejected — {why}", "verdict": "inconclusive"})
            self.count_audit(False)
            self.next_iteration(avenue, f"audit: {why}")

    # scheduling ──────────────────────────────────────────────────────────

    def resolve_dependencies(self) -> None:
        changed = True
        while changed:
            changed = False
            for avenue in self.avenues.values():
                if avenue["status"] != "pending":
                    continue
                for dep in avenue.get("depends_on", []):
                    other = self.avenues.get(dep.get("id"))
                    if other is None:
                        self.conclude(avenue, "blocked", f"prerequisite {dep.get('id')} does not exist")
                        changed = True
                        break
                    if dep.get("kind") == "needs_positive" and is_terminal(other) and other["status"] != "positive":
                        self.conclude(avenue, "blocked", f"needs {other['id']} positive; it ended {other['status']}")
                        changed = True
                        break

    def ready(self) -> list[dict]:
        out = []
        for avenue in self.avenues.values():
            if avenue["status"] == "pending" and all(
                    is_terminal(self.avenues[d["id"]]) for d in avenue.get("depends_on", []) if d.get("id") in self.avenues):
                out.append(avenue)
        return sorted(out, key=self.rank_key())

    def rank_key(self):
        eff = effective_priorities(self.avenues)
        settled = {p["id"] for p in part_rollup(self.state) if p["status"] in SETTLED_PARTS}
        serves = serves_open(self.avenues, settled)
        return lambda a: (0 if serves[a["id"]] else 1, -eff[a["id"]], a.get("index", 0))

    def item(self, avenue: dict) -> dict:
        aid, k, phase = avenue["id"], avenue["iteration"], avenue["phase"]
        base = f"{self.out_arg}/avenues/{aid}"
        cfg = self.state.get("config", {})
        deps = []
        for dep in avenue.get("depends_on", []):
            other = self.avenues.get(dep.get("id"), {})
            deps.append(f"{dep.get('id')} ({dep.get('kind')}, {other.get('status', '?')}; "
                        f"{self.out_arg}/avenues/{dep.get('id')}/report.md)")
        problems = "; ".join(avenue.get("problems", [])) or "none"

        def clean(text: str) -> str:
            return as_str(text).replace("{{", "{ {").replace("}}", "} }")

        entry = {
            "id": aid,
            "step": f"i{k}-{phase}",
            "phase": phase,
            "iteration": str(k),
            "max_iter": str(self.args.max_iter),
            "title": clean(avenue.get("title", "")),
            "hypothesis": clean(avenue.get("hypothesis", "")),
            "parts": ", ".join(avenue.get("parts", [])),
            "dir": base,
            "iter_dir": f"{base}/iter-{k}",
            "prev_dir": f"{base}/iter-{k - 1}" if k > 1 else "",
            "output": f"iter-{k}/{OUTPUT_OF[phase]}",
            "data_dir": str(Path(cfg.get("data_dir", "")) / aid),
            "venv": cfg.get("venv", ""),
            "card_sha": avenue.get("card_sha", "") if phase != "design" else "",
            "deps": clean("; ".join(deps)) or "none",
            "problems": clean(one_line(problems, 1500)),
        }
        if phase == "audit" and self.args.audit_tier:
            entry["tier"] = self.args.audit_tier
        return entry

    def schedule(self) -> list[dict]:
        active = [a for a in self.avenues.values() if a["status"] == "active"]
        slots = self.args.max_active - len(active)
        key = self.rank_key()
        for avenue in self.ready()[: max(0, slots)]:
            avenue.update({"status": "active", "iteration": 1, "phase": "design", "attempts": 0,
                           "card_sha": "", "problems": []})
            self.log(f"{avenue['id']} starts (priority {avenue['priority']}): {one_line(avenue['title'], 80)}"
                     + ("; its parts are already settled" if key(avenue)[0] else ""))
            active.append(avenue)
        active.sort(key=self.rank_key())
        return [self.item(a) for a in active]


# ── main ─────────────────────────────────────────────────────────────────────


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Advance the open-problem solve loop by one pass.")
    parser.add_argument("out_dir")
    parser.add_argument("--pass", dest="loop_pass", default="", help="the loop's {{ITER}} (logged only)")
    parser.add_argument("--max-active", type=int, default=3)
    parser.add_argument("--max-iter", type=int, default=3)
    parser.add_argument("--max-avenues", type=int, default=20)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--audit-tier", default="", help="tier for audit steps; empty = the worker's own tier")
    return parser


def fatal(out: Path, message: str) -> int:
    solve = out / "solve"
    try:
        write_json(solve / "queue.json", [])
        write_text(solve / "gate-error.md", f"# Solve gate stopped the loop\n\n{message}\n\nFix the file and re-run the solve workflow.\n")
    except OSError:
        pass
    print(f"SOLVE GATE: STOP — {message}")
    return 0


def run(args: argparse.Namespace) -> int:
    out = Path(args.out_dir)
    solve = out / "solve"
    args.max_active = max(1, min(FOR_MAX, args.max_active))
    args.max_iter = max(1, args.max_iter)
    if not 0 < args.alpha < 1:
        args.alpha = 0.05
    try:
        state = load_json(solve / "state.json")
        if not isinstance(state, dict) or not isinstance(state.get("avenues"), dict):
            raise GateInputError(f"{solve / 'state.json'} is not a solve state")
    except GateInputError as exc:
        return fatal(out, f"{exc}. The strategist's plan_gate.py writes it before the loop starts.")
    queue, problem = try_json(solve / "queue.json")
    if problem or not isinstance(queue, list):
        queue = []

    gate = Gate(out, args.out_dir, state, args)
    for item in queue:
        aid = as_str(as_dict(item).get("id"))
        avenue = gate.avenues.get(aid)
        if avenue is None or avenue["status"] != "active":
            continue
        step = as_str(as_dict(item).get("step"))
        if step != f"i{avenue['iteration']}-{avenue['phase']}":
            continue  # a stale item (restart): the avenue moved on
        gate.stats["steps"] += 1
        {"design": gate.step_design, "run": gate.step_run, "audit": gate.step_audit}[avenue["phase"]](avenue)
    gate.resolve_dependencies()
    next_queue = gate.schedule()

    stop = False
    if not next_queue:
        for avenue in gate.avenues.values():
            if avenue["status"] == "pending":
                gate.conclude(avenue, "blocked", "its prerequisites never concluded")
        if gate.lost_step and queue:
            gate.log("every avenue is concluded; one empty pass follows so the loop ends on a clean pass")
        else:
            stop = True
            state["stopped"] = "done: every avenue concluded"

    catalog = build_data_catalog(out, gate.avenues)
    catalog = {"pass": gate.pass_n, **catalog}
    write_json(solve / "data-catalog.json", catalog)
    write_text(solve / "lessons.md", build_lessons(out, gate.avenues))
    write_json(solve / "queue.json", next_queue)
    write_json(solve / f"queue-pass{gate.pass_n}.json", next_queue)
    state["part_status"] = part_rollup(state)
    write_json(solve / "state.json", state)
    write_views(out, state)

    counts = status_counts(state)
    head = (f"SOLVE GATE pass {gate.pass_n}" + (f" (loop ITER {args.loop_pass})" if args.loop_pass else "")
            + ": " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    plan = "; ".join(f"{i['id']} i{i['iteration']} {i['phase']}" + (f" [{i['tier']}]" if i.get("tier") else "")
                     for i in next_queue) or "nothing"
    parts_line = "Parts: " + (", ".join(f"{p['id']} {p['status']}" for p in state["part_status"]) or "none")
    report = [head, parts_line] + [f"- {line}" for line in gate.lines] + [("Stop: " + state["stopped"]) if stop else f"Next pass: {plan}"]
    append_text(solve / "journal.md", f"\n## Pass {gate.pass_n}\n\n" + "\n".join(report[1:]) + "\n")
    print(cap_text(report))
    return 0 if stop else 1


def main(argv: Optional[list] = None) -> int:
    utf8_stdout()
    return run(_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
