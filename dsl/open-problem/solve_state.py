"""The solve state of open-problem.gaviero and the files rendered from it.

solve/state.json is the only record the solve gate trusts. plan_gate.py
creates it and solve_gate.py advances it; both rewrite the views below after
every change:

  avenues/<id>/status.json   the avenue's entry of state.json
  avenues/<id>/STATUS.md     the same, for people: status, iterations, tests
  solve-summary.md           the Avenues, Parts and Run statistics tables (the
                             final report copies them)
  solve/order.md             the avenues in schedule order, with priorities

Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import heapq
from pathlib import Path
from typing import Any

from solve_common import (
    NOVELTY,
    STAT_KEYS,
    STAT_LABELS,
    TERMINAL,
    UNASSESSED,
    as_dict,
    as_int,
    as_list,
    as_str,
    fmt_num,
    md_cell,
    one_line,
    priority_of,
    rule_text,
    write_json,
    write_text,
)

STATUS_WORDS = {
    "pending": "waiting for its turn or its prerequisites",
    "active": "in progress",
    "positive": "strong positive: pre-registered rule met, replicated, audited",
    "negative": "strong negative: pre-registered rule refuted it at the declared sample size, audited",
    "inconclusive": "no strong conclusion after its iterations",
    "blocked": "skipped: a prerequisite it needs to be positive was not",
    "untestable": "cannot be tested with public data or feasible computation",
    "failed": "agents failed to deliver a usable step twice",
}


def new_avenue(entry: dict, origin: str, parent: str, index: int) -> dict:
    return {
        "id": as_str(entry.get("id")),
        "title": as_str(entry.get("title")),
        "hypothesis": as_str(entry.get("hypothesis")),
        "parts": [as_str(p) for p in as_list(entry.get("parts")) if as_str(p)],
        "approach": as_str(entry.get("approach")),
        "positive_if": as_str(entry.get("positive_if")),
        "negative_if": as_str(entry.get("negative_if")),
        "evidence": [as_str(e) for e in as_list(entry.get("evidence")) if as_str(e)],
        "depends_on": [
            {"id": as_str(d.get("id")), "kind": as_str(d.get("kind"))}
            for d in as_list(entry.get("depends_on"))
            if isinstance(d, dict)
        ],
        "scores": {k: as_dict(entry.get("scores")).get(k, 0) for k in ("promise", "impact", "testability", "cheapness")},
        "priority": priority_of(entry.get("scores")),
        "origin": origin,
        "parent": parent,
        "index": index,
        "status": "pending",
        "reason": "",
        "iteration": 0,
        "phase": "",
        "attempts": 0,
        "card_sha": "",
        "problems": [],
        "iterations": [],
        "followups": 0,
        "concluded_pass": 0,
        "retries": 0,
        "lost_steps": 0,
        "novelty": as_str(entry.get("novelty")) if as_str(entry.get("novelty")) in NOVELTY else UNASSESSED,
        "prior_art": [as_str(p) for p in as_list(entry.get("prior_art")) if as_str(p)],
        "negative_settles": entry.get("negative_settles") is True,
    }


def effective_priorities(avenues: dict[str, dict]) -> dict[str, int]:
    """A prerequisite inherits the highest priority of what depends on it.

    eff(a) = max(priority(a), eff(b) for every b that depends on a). The
    dependency graph is acyclic (plan_gate.py rejects cycles; follow-ups
    only depend on their parent), so a memoised walk terminates.
    """
    dependents: dict[str, list[str]] = {aid: [] for aid in avenues}
    for aid, avenue in avenues.items():
        for dep in avenue.get("depends_on", []):
            if dep.get("id") in dependents:
                dependents[dep["id"]].append(aid)
    memo: dict[str, int] = {}

    def eff(aid: str, trail: frozenset) -> int:
        if aid in memo:
            return memo[aid]
        best = int(avenues[aid].get("priority", 0))
        for child in dependents[aid]:
            if child not in trail:
                best = max(best, eff(child, trail | {child}))
        memo[aid] = best
        return best

    return {aid: eff(aid, frozenset({aid})) for aid in avenues}


def part_rollup(state: dict) -> list[dict]:
    """One row per part: its status from the avenues that cover it."""
    avenues = state.get("avenues", {})
    rows: list[dict] = []
    for part in state.get("parts", []):
        pid = as_str(as_dict(part).get("id"))
        covering = [a for a in avenues.values() if pid in a.get("parts", [])]
        positive = [a["id"] for a in covering if a.get("status") == "positive"]
        negative = [a["id"] for a in covering if a.get("status") == "negative"]
        settling = [a["id"] for a in covering if a.get("status") == "negative" and a.get("negative_settles") is True]
        live = [a["id"] for a in covering if a.get("status") in ("pending", "active")]
        if not covering:
            status = "uncovered"
        elif positive and settling:
            status = "contested"
        elif positive:
            status = "solved"
        elif settling:
            status = "refuted"
        elif live:
            status = "open"
        else:
            status = "exhausted"
        rows.append({"id": pid, "text": as_str(as_dict(part).get("text")), "status": status, "positive": positive,
                     "negative": negative, "settling": settling, "live": live, "avenues": [a["id"] for a in covering]})
    return rows


def serves_open(avenues: dict[str, dict], settled: set[str]) -> dict[str, bool]:
    """True when an avenue covers a part not in `settled`, or is a (transitive) prerequisite of one that does."""
    dependents: dict[str, list[str]] = {aid: [] for aid in avenues}
    for aid, avenue in avenues.items():
        for dep in avenue.get("depends_on", []):
            if dep.get("id") in dependents:
                dependents[dep["id"]].append(aid)
    memo: dict[str, bool] = {}

    def walk(aid: str, trail: frozenset) -> bool:
        if aid in memo:
            return memo[aid]
        parts = avenues[aid].get("parts", [])
        result = not parts or any(p not in settled for p in parts)
        if not result:
            result = any(walk(child, trail | {child}) for child in dependents[aid] if child not in trail)
        memo[aid] = result
        return result

    return {aid: walk(aid, frozenset({aid})) for aid in avenues}


def schedule_order(avenues: dict[str, dict]) -> list[str]:
    """Kahn's algorithm: among avenues whose prerequisites are all placed, the
    highest effective priority first (ties: plan order)."""
    eff = effective_priorities(avenues)
    remaining = {aid: {d["id"] for d in a.get("depends_on", []) if d.get("id") in avenues} for aid, a in avenues.items()}
    heap = [(-eff[aid], avenues[aid].get("index", 0), aid) for aid, deps in remaining.items() if not deps]
    heapq.heapify(heap)
    placed: list[str] = []
    while heap:
        _, _, aid = heapq.heappop(heap)
        placed.append(aid)
        for other, deps in remaining.items():
            if aid in deps:
                deps.discard(aid)
                if not deps and other not in placed:
                    heapq.heappush(heap, (-eff[other], avenues[other].get("index", 0), other))
    # A cycle would leave avenues unplaced; plan_gate.py refuses those plans.
    placed.extend(aid for aid in sorted(avenues, key=lambda a: avenues[a].get("index", 0)) if aid not in placed)
    return placed


def avenue_dir(out: Path, aid: str) -> Path:
    return Path(out) / "avenues" / aid


def iteration_record(avenue: dict, k: int) -> dict:
    for record in avenue.get("iterations", []):
        if record.get("iteration") == k:
            return record
    record = {"iteration": k, "card_sha": "", "verdict": "", "candidate": "", "audit": "",
              "e_value": None, "reasons": [], "tests": [], "flags": []}
    avenue.setdefault("iterations", []).append(record)
    return record


# ── views ────────────────────────────────────────────────────────────────────


def outcome_line(avenue: dict) -> str:
    status = avenue.get("status", "")
    records = avenue.get("iterations", [])
    last = records[-1] if records else {}
    if status in ("positive", "negative") and last:
        decisive = [t for t in last.get("tests", []) if t.get("kind") in ("primary", "replication")]
        parts = [f"{t['id']} {t.get('metric', '')} {fmt_num(t.get('observed'))}" for t in decisive]
        text = "; ".join(parts)
        if last.get("e_value") is not None:
            text += f"; e-value {fmt_num(last['e_value'])}"
        return text + "; audit confirmed"
    if avenue.get("reason"):
        return avenue["reason"]
    if status == "active":
        return f"iteration {avenue.get('iteration')} — {avenue.get('phase')}"
    if last.get("reasons"):
        return last["reasons"][0]
    return STATUS_WORDS.get(status, "")


def summary_lines(state: dict) -> list[str]:
    avenues = state["avenues"]
    order = [aid for aid in state.get("order", []) if aid in avenues]
    order += [aid for aid in avenues if aid not in order]
    max_iter = state.get("config", {}).get("max_iter", 3)
    lines = [
        "| # | Avenue | Title | Parts | Novelty | Status | Iter. | Outcome | Details |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for rank, aid in enumerate(order, 1):
        a = avenues[aid]
        title = a.get("title", "")
        if a.get("origin") == "followup":
            title += f" (follow-up of {a.get('parent')})"
        lines.append(
            f"| {rank} | {aid} | {md_cell(title)} | {', '.join(a.get('parts', []))} | {a.get('novelty', UNASSESSED)} | "
            f"`{a.get('status')}` | {a.get('iteration', 0)}/{max_iter} | {md_cell(outcome_line(a))} | "
            f"[report](avenues/{aid}/report.md) · [status](avenues/{aid}/STATUS.md) |"
        )
    return lines


def run_stat_rows(state: dict) -> list[tuple[str, int]]:
    stats = as_dict(state.get("stats"))
    rows = [("Gate passes", as_int(state.get("pass"), 0))]
    rows += [(STAT_LABELS[key], as_int(stats.get(key), 0)) for key in STAT_KEYS]
    return rows


def status_counts(state: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for avenue in state["avenues"].values():
        counts[avenue["status"]] = counts.get(avenue["status"], 0) + 1
    return counts


def render_summary(state: dict) -> str:
    counts = status_counts(state)
    count_text = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    stopped = state.get("stopped") or "running"
    lines = [
        "# Solve summary",
        "",
        "Written by the solve gate after every pass. Links are relative to this",
        "folder. Status is decided by the gate from the frozen test cards, the",
        "measured numbers and the audits — never by an agent's own verdict.",
        "",
        f"- Problem: {one_line(state.get('problem', ''), 300)}",
        f"- Solved when: {one_line(state.get('solved_when', ''), 300)}",
        f"- Gate passes: {state.get('pass', 0)}; state: {stopped}; avenues: {count_text}",
        "",
    ]
    lines += ["## Avenues", ""]
    lines += summary_lines(state)
    lines += ["", "## Parts", "",
              "| Part | Status | Positive | Negative | In progress | Text |",
              "|---|---|---|---|---|---|"]
    for part in part_rollup(state):
        negative = ", ".join(aid + (" (settles)" if aid in part["settling"] else "") for aid in part["negative"]) or "—"
        lines.append(f"| {part['id']} | `{part['status']}` | {', '.join(part['positive']) or '—'} | {negative} | "
                     f"{', '.join(part['live']) or '—'} | {md_cell(part['text'])} |")
    lines += ["", "## Run statistics", "", "| Counter | Value |", "|---|---|"]
    lines += [f"| {label} | {value} |" for label, value in run_stat_rows(state)]
    return "\n".join(lines) + "\n"


def render_order(state: dict) -> str:
    avenues = state["avenues"]
    eff = effective_priorities(avenues)
    lines = [
        "# Schedule order",
        "",
        "priority = 2·promise + impact + testability + cheapness (0-15). A prerequisite",
        "inherits the highest priority of the avenues that depend on it (effective).",
        "Avenues whose prerequisites are all concluded go first, highest effective",
        "priority first; at most MAX_ACTIVE run at once.",
        "",
        "| # | Avenue | Title | Priority | Effective | Depends on | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    for rank, aid in enumerate(state.get("order", []), 1):
        a = avenues.get(aid)
        if a is None:
            continue
        deps = ", ".join(f"{d['id']} ({d['kind']})" for d in a.get("depends_on", [])) or "—"
        lines.append(f"| {rank} | {aid} | {md_cell(a.get('title', ''))} | {a.get('priority')} | {eff[aid]} | {deps} | `{a.get('status')}` |")
    return "\n".join(lines) + "\n"


def render_status(state: dict, avenue: dict) -> str:
    aid = avenue["id"]
    max_iter = state.get("config", {}).get("max_iter", 3)
    deps = ", ".join(
        f"{d['id']} ({d['kind']}, now `{state['avenues'].get(d['id'], {}).get('status', '?')}`)"
        for d in avenue.get("depends_on", [])
    ) or "none"
    lines = [
        f"# {aid} — {avenue.get('title', '')}",
        "",
        "Written by the solve gate; do not edit.",
        "",
        f"- **Status: `{avenue.get('status')}`** — {STATUS_WORDS.get(avenue.get('status', ''), '')}",
    ]
    if avenue.get("reason"):
        lines.append(f"- Reason: {avenue['reason']}")
    lines += [
        f"- Iteration: {avenue.get('iteration', 0)} of {max_iter}"
        + (f", next step: {avenue.get('phase')}" if avenue.get("status") == "active" else ""),
        f"- Hypothesis: {one_line(avenue.get('hypothesis', ''), 400)}",
        f"- Parts: {', '.join(avenue.get('parts', [])) or '—'}; priority {avenue.get('priority')}; origin {avenue.get('origin')}"
        + (f" (from {avenue.get('parent')})" if avenue.get("parent") else ""),
        f"- Novelty: {avenue.get('novelty', UNASSESSED)}"
        + (f"; prior art: {', '.join(avenue['prior_art'])}" if avenue.get("prior_art") else "")
        + ("; a strong negative settles its parts" if avenue.get("negative_settles") else ""),
        f"- Depends on: {deps}",
        f"- Retries: {as_int(avenue.get('retries'), 0)}; lost steps: {as_int(avenue.get('lost_steps'), 0)}",
    ]
    if avenue.get("problems"):
        lines.append(f"- Problems with the last attempt: {'; '.join(avenue['problems'])}")
    for record in avenue.get("iterations", []):
        k = record.get("iteration")
        lines += ["", f"## Iteration {k}", ""]
        sha = record.get("card_sha", "")
        lines.append(f"- Card: [iter-{k}/card.json](iter-{k}/card.json)" + (f", frozen sha256 `{sha[:16]}…`" if sha else ""))
        if record.get("verdict"):
            lines.append(f"- Verdict: **{record['verdict']}**" + (f" (candidate {record['candidate']})" if record.get("candidate") else ""))
        if record.get("audit"):
            lines.append(f"- Audit: {record['audit']} — [iter-{k}/audit.json](iter-{k}/audit.json)")
        if record.get("e_value") is not None:
            lines.append(f"- Combined e-value: {fmt_num(record['e_value'])}")
        for reason in record.get("reasons", []):
            lines.append(f"- {reason}")
        for flag in record.get("flags", []):
            lines.append(f"- Flag: {flag}")
        for issue in record.get("validity_issues", []):
            lines.append(f"- Validity issue (audit): {issue}")
        if record.get("tests"):
            lines += [
                "",
                "| Test | Kind | Metric | Positive if | Negative if | Observed | n | min n | p | + | − |",
                "|---|---|---|---|---|---|---|---|---|---|---|",
            ]
            for t in record["tests"]:
                lines.append(
                    f"| {t.get('id')} | {t.get('kind')} | {md_cell(t.get('metric', ''))} | {t.get('positive_rule', '—')} | "
                    f"{t.get('negative_rule', '—')} | {fmt_num(t.get('observed'))} | {fmt_num(t.get('n'))} | "
                    f"{fmt_num(t.get('min_n'))} | {fmt_num(t.get('p_value'))} | {'yes' if t.get('pos') else 'no'} | "
                    f"{'yes' if t.get('neg') else 'no'} |"
                )
        lines.append("")
        lines.append(f"Files: [results](iter-{k}/results.json) · [analysis](iter-{k}/analysis.md) · [tests](iter-{k}/tests/) · [data manifest](iter-{k}/data-manifest.json)")
    lines += ["", f"Narrative: [report.md](report.md)"]
    return "\n".join(lines) + "\n"


def test_row(test: dict, observed: Any, n: Any, p_value: Any, pos: bool, neg: bool) -> dict:
    return {
        "id": as_str(test.get("id")),
        "kind": as_str(test.get("kind")),
        "metric": as_str(test.get("metric")),
        "positive_rule": rule_text(test.get("positive_if")),
        "negative_rule": rule_text(test.get("negative_if")) if test.get("negative_if") is not None else "—",
        "observed": observed,
        "n": n,
        "min_n": test.get("min_n"),
        "p_value": p_value,
        "pos": pos,
        "neg": neg,
    }


def write_views(out: Path, state: dict) -> None:
    out = Path(out)
    for aid, avenue in state["avenues"].items():
        folder = avenue_dir(out, aid)
        write_json(folder / "status.json", avenue)
        write_text(folder / "STATUS.md", render_status(state, avenue))
    write_text(out / "solve-summary.md", render_summary(state))
    write_text(out / "solve" / "order.md", render_order(state))


def is_terminal(avenue: dict) -> bool:
    return avenue.get("status") in TERMINAL
