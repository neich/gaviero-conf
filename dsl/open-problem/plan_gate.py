"""Plan gate of open-problem.gaviero: `plan_gate.py OUT_DIR [options]`.

The `strategist` runs it from its shell after writing OUT_DIR/avenues.json,
before the solve loop starts. It

  1. validates avenues.json: problem parts, avenues, scores, dependencies
     (ids, kinds, no cycles), evidence keys (against ledger.json), novelty
     and prior_art, negative_settles; warns about parts no avenue covers;
  2. orders the avenues: priority = 2·promise + impact + testability +
     cheapness; a prerequisite inherits the highest priority of the avenues
     that depend on it; among avenues whose prerequisites are all placed the
     highest effective priority goes first;
  3. writes solve/state.json, solve/order.md, solve-summary.md, one folder
     per avenue (avenue.json, status.json, STATUS.md), the run's data folder
     and virtual environment, solve/queue.json = [] (the loop's first pass is
     an empty warm-up, so a failing agent can never abort the run on pass 1)
     and, last, solve/plan-check.json.

Restart: when solve/state.json already exists nothing is re-planned. The
queue is reset to [] and plan-check.json rewritten; the solve gate
re-schedules every interrupted step after the warm-up pass.

Exit codes: 0 = plan accepted, 1 = avenues.json has problems (printed;
nothing written), 2 = usage or I/O error.
Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from solve_common import (  # noqa: E402
    DEP_KINDS,
    NOVELTY,
    SAFE_ID,
    SCORE_KEYS,
    STAT_KEYS,
    GateInputError,
    append_text,
    as_dict,
    as_list,
    as_str,
    expand_path,
    load_json,
    slug,
    str_list,
    utf8_stdout,
    write_json,
    write_text,
)
from solve_state import avenue_dir, new_avenue, part_rollup, schedule_order, write_views  # noqa: E402

MAX_PARTS = 8


def find_cycle(avenues: list[dict]) -> Optional[list[str]]:
    graph = {a["id"]: [d["id"] for d in a["depends_on"]] for a in avenues}
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> Optional[list[str]]:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if nxt not in graph:
                continue
            if state.get(nxt) == 1:
                return stack[stack.index(nxt):] + [nxt]
            if state.get(nxt) is None:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in graph:
        if state.get(node) is None:
            found = visit(node)
            if found:
                return found
    return None


def validate(plan: Any, ledger: Optional[dict], max_initial: int) -> tuple[list[str], list[str]]:
    """(problems, warnings) of an avenues.json document."""
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(plan, dict):
        return ["avenues.json must be a JSON object"], warnings
    if not as_str(plan.get("problem")):
        problems.append("`problem` (the problem restated) is missing")
    if not as_str(plan.get("solved_when")):
        problems.append("`solved_when` (the observable success test) is missing")

    parts = as_list(plan.get("parts"))
    part_ids: set[str] = set()
    if not 1 <= len(parts) <= MAX_PARTS:
        problems.append(f"`parts` must list 1-{MAX_PARTS} parts (got {len(parts)})")
    for i, part in enumerate(parts):
        pid = as_str(as_dict(part).get("id"))
        if not SAFE_ID.fullmatch(pid):
            problems.append(f"parts[{i}].id {pid!r} is not a safe id ([A-Za-z0-9][A-Za-z0-9_.-]*)")
        elif pid in part_ids:
            problems.append(f"parts[{i}].id {pid!r} is used twice")
        part_ids.add(pid)
        if not as_str(as_dict(part).get("text")):
            problems.append(f"parts[{i}].text is missing")

    avenues = as_list(plan.get("avenues"))
    if not 1 <= len(avenues) <= max_initial:
        problems.append(f"`avenues` must list 1-{max_initial} avenues (got {len(avenues)})")
    ids: list[str] = []
    for i, avenue in enumerate(avenues):
        aid = as_str(as_dict(avenue).get("id"))
        if not SAFE_ID.fullmatch(aid) or len(aid) > 40:
            problems.append(f"avenues[{i}].id {aid!r} is not a safe id of at most 40 characters")
        elif aid in ids:
            problems.append(f"avenues[{i}].id {aid!r} is used twice")
        ids.append(aid)
    known = set(ids)
    claims = as_dict(as_dict(ledger).get("claims")) if ledger is not None else None

    cleaned: list[dict] = []
    for i, raw in enumerate(avenues):
        avenue = as_dict(raw)
        aid = ids[i] if i < len(ids) else f"#{i}"
        where = f"avenue {aid}"
        for field in ("title", "hypothesis", "approach"):
            if not as_str(avenue.get(field)):
                problems.append(f"{where}: `{field}` is missing")
        aparts = [as_str(p) for p in as_list(avenue.get("parts"))]
        if not aparts:
            problems.append(f"{where}: `parts` must name at least one part id")
        for pid in aparts:
            if pid not in part_ids:
                problems.append(f"{where}: part {pid!r} is not in `parts`")
        scores = as_dict(avenue.get("scores"))
        for key in SCORE_KEYS:
            value = scores.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 3:
                problems.append(f"{where}: scores.{key} must be an integer 0-3 (got {value!r})")
        novelty = as_str(avenue.get("novelty"))
        if novelty not in NOVELTY:
            problems.append(f"{where}: `novelty` must be one of {', '.join(NOVELTY)} (got {novelty!r})")
        prior = avenue.get("prior_art")
        if prior is not None and (not isinstance(prior, list) or any(not as_str(p) for p in prior)):
            problems.append(f"{where}: `prior_art` must be a list of non-empty strings (ledger claim keys, DOIs or URLs)")
        elif novelty in ("replicates", "extends") and not str_list(prior):
            problems.append(f"{where}: `prior_art` must name the work it {novelty} (ledger claim keys, DOIs or URLs)")
        settles = avenue.get("negative_settles")
        if settles is not None and not isinstance(settles, bool):
            problems.append(f"{where}: `negative_settles` must be true or false")
        deps = []
        for j, dep in enumerate(as_list(avenue.get("depends_on"))):
            dep = as_dict(dep)
            did, kind = as_str(dep.get("id")), as_str(dep.get("kind"))
            if did not in known:
                problems.append(f"{where}: depends_on[{j}] names unknown avenue {did!r}")
            elif did == aid:
                problems.append(f"{where}: depends on itself")
            if kind not in DEP_KINDS:
                problems.append(f"{where}: depends_on[{j}].kind must be needs_positive or uses_results (got {kind!r})")
            deps.append({"id": did, "kind": kind})
        evidence = [as_str(e) for e in as_list(avenue.get("evidence")) if as_str(e)]
        if evidence and claims is None:
            problems.append(f"{where}: cites evidence keys but OUT_DIR has no ledger.json; drop `evidence` or run the exploration first")
        elif claims is not None:
            for key in evidence:
                claim = claims.get(key)
                if claim is None:
                    problems.append(f"{where}: evidence key {key!r} is not in ledger.json")
                elif as_str(as_dict(claim).get("citable")) == "forbidden":
                    problems.append(f"{where}: evidence key {key!r} is forbidden (not supported, retracted or unresolvable)")
        if not evidence and claims:
            warnings.append(f"{where}: cites no ledger claim")
        cleaned.append({"id": aid, "depends_on": deps})

    covered = {as_str(p) for a in avenues for p in as_list(as_dict(a).get("parts"))}
    for pid in sorted(part_ids - covered):
        warnings.append(f"part {pid} is covered by no avenue: it will show as uncovered")

    if not problems:
        cycle = find_cycle(cleaned)
        if cycle:
            problems.append("dependency cycle: " + " -> ".join(cycle))
    return problems, warnings


def make_venv(venv: Path) -> tuple[bool, str]:
    if (venv / "bin" / "python").exists() or (venv / "Scripts" / "python.exe").exists():
        return True, "exists"
    try:
        venv.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run([sys.executable, "-m", "venv", str(venv)], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"could not create: {exc}"
    if done.returncode != 0:
        return False, f"could not create: {done.stderr.strip()[:300]}"
    return True, "created"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate and order open-problem avenues.")
    parser.add_argument("out_dir")
    parser.add_argument("--data-dir", required=True, help="root of the bulk-data folders (outside the synced tree)")
    parser.add_argument("--max-initial", type=int, default=12)
    parser.add_argument("--max-avenues", type=int, default=20)
    parser.add_argument("--max-iter", type=int, default=3)
    parser.add_argument("--no-venv", action="store_true", help="do not create the virtual environment (tests)")
    return parser


def main(argv: Optional[list] = None) -> int:
    utf8_stdout()
    args = _parser().parse_args(argv)
    out = Path(args.out_dir)
    solve = out / "solve"
    state_path = solve / "state.json"

    try:
        if state_path.exists():
            state = load_json(state_path)
            if not isinstance(state, dict) or not isinstance(state.get("avenues"), dict):
                raise GateInputError(f"{state_path} is not a solve state")
            write_json(solve / "queue.json", [])
            write_views(out, state)
            write_json(solve / "plan-check.json", {"status": "ok", "mode": "resume", "avenues": len(state["avenues"]),
                                                   "pass": state.get("pass", 0), "order": state.get("order", [])})
            append_text(solve / "journal.md", f"\n## Restart (after gate pass {state.get('pass', 0)})\n\n- plan kept; queue reset to [] for a warm-up pass\n")
            print(f"PLAN GATE: OK (restart) — {len(state['avenues'])} avenues kept from {state_path}; "
                  f"queue reset to [], the solve gate re-schedules interrupted steps. Do not edit avenues.json.")
            return 0

        plan = load_json(out / "avenues.json")
        ledger_path = out / "ledger.json"
        ledger = load_json(ledger_path) if ledger_path.exists() else None
    except GateInputError as exc:
        print(f"PLAN GATE: INPUT ERROR: {exc}")
        return 2

    max_initial = max(1, min(args.max_initial, args.max_avenues))
    problems, warnings = validate(plan, ledger, max_initial)
    if problems:
        print(f"PLAN GATE: FAIL — fix these {len(problems)} problem(s) in {out / 'avenues.json'} and run again:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    data_root = Path(expand_path(args.data_dir)) / slug(f"{Path.cwd().name}-{args.out_dir}")
    venv = data_root / "venv"
    venv_ok, venv_note = (False, "skipped (--no-venv)") if args.no_venv else make_venv(venv)

    avenues: dict[str, dict] = {}
    for index, entry in enumerate(plan["avenues"]):
        avenue = new_avenue(entry, "plan", "", index)
        avenues[avenue["id"]] = avenue
    state = {
        "version": 1,
        "out_dir": args.out_dir,
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "pass": 0,
        "stopped": "",
        "config": {"data_dir": str(data_root), "venv": str(venv), "max_iter": args.max_iter,
                   "max_avenues": args.max_avenues},
        "problem": as_str(plan.get("problem")),
        "solved_when": as_str(plan.get("solved_when")),
        "parts": [{"id": as_str(p.get("id")), "text": as_str(p.get("text"))} for p in plan["parts"]],
        "avenues": avenues,
        "order": [],
        "stats": {key: 0 for key in STAT_KEYS},
    }
    state["order"] = schedule_order(avenues)
    state["part_status"] = part_rollup(state)

    try:
        data_root.mkdir(parents=True, exist_ok=True)
        for aid, entry in zip(avenues, plan["avenues"]):
            folder = avenue_dir(out, aid)
            folder.mkdir(parents=True, exist_ok=True)
            write_json(folder / "avenue.json", {**entry, "data_dir": str(data_root / aid), "venv": str(venv)})
        write_json(state_path, state)
        write_json(solve / "queue.json", [])
        write_views(out, state)
        write_text(solve / "journal.md", "# Solve journal\n\nOne section per gate pass, written by plan_gate.py and solve_gate.py.\n\n"
                   f"## Plan\n\n- {len(avenues)} avenues; order: {', '.join(state['order'])}\n- data: {data_root}\n- venv: {venv_note}\n")
        write_json(solve / "plan-check.json", {"status": "ok", "mode": "fresh", "avenues": len(avenues), "order": state["order"],
                                               "data_dir": str(data_root), "venv": str(venv), "venv_ok": venv_ok,
                                               "venv_note": venv_note, "warnings": warnings})
    except OSError as exc:
        print(f"PLAN GATE: I/O ERROR: {exc}")
        return 2

    print(f"PLAN GATE: OK — {len(avenues)} avenues, schedule order: {', '.join(state['order'])}")
    print(f"  data folder: {data_root}; venv: {venv} ({venv_note})")
    for warning in warnings:
        print(f"  warning: {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
