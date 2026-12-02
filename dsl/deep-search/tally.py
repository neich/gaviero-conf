"""Jury gate of deep-search.gaviero: `tally.py OUT_DIR ITER [--margin M]`.

Runs as the decide loop's `until command` after every pass N. Reads
OUT_DIR/shortlist.json, OUT_DIR/candidates.json and every juror's
OUT_DIR/scores-<juror>-vN.json (the juror id is its model family:
claude, gemini, deepseek …), then:

  1. totals each juror's rubric scores (six criteria, 0-3 each, max 18);
  2. drops a juror's score of a candidate that only the juror's own family
     found (self-preference, after PoLL's intra-model bias);
  3. ranks candidates by Borda points across jurors (mean total breaks ties);
     a candidate two or more jurors mark `blocking` cannot win;
  4. decides: the leader wins when at least two eligible jurors scored it, a
     majority of them (at least two) ranked it first, and its mean total
     beats the runner-up's by at least --margin points;
  5. writes decision-vN.json and decision.json (every pass) and
     disputes-v(N+1).json: criteria on which jurors' scores of the leader or
     the runner-up differ by 2 or more — the next pass's rebuttal works on
     exactly those;
  6. prints a short report, which reaches the next pass as GATE_FEEDBACK.

Exit codes: 0 = decided (or nothing to decide: empty shortlist, or every
candidate blocked), 1 = contested — run another pass, 2 = input error.
Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_lib import (  # noqa: E402
    GateInputError,
    as_dict,
    as_int,
    as_list,
    as_str,
    cap_text,
    load_json,
    load_json_lenient,
    positive_int,
    utf8_stdout,
    write_json,
)

CRITERIA = ("version_fit", "evidence", "maintenance", "known_issues", "constraints_fit", "effort_risk")
MAX_TOTAL = 3 * len(CRITERIA)
DISPUTE_SPREAD = 2
SCORES_RE = re.compile(r"^scores-([A-Za-z0-9][A-Za-z0-9_.-]*)-v(\d+)\.json$")


def juror_files(out: Path, n: int) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for p in sorted(out.glob(f"scores-*-v{n}.json")):
        m = SCORES_RE.match(p.name)
        if m and int(m.group(2)) == n:
            found[m.group(1)] = p
    return found


def read_scores(path: Path, keys: list[str], problems: list[str]) -> dict[str, dict]:
    """candidate key → {total, criteria, rationale, blocking}; unknown keys ignored."""
    data = as_dict(load_json_lenient(path, problems))
    out: dict[str, dict] = {}
    for row in as_list(data.get("scores")):
        row = as_dict(row)
        key = as_str(row.get("candidate"))
        if key not in keys:
            if key:
                problems.append(f"{path.name}: scores unknown candidate {key!r}")
            continue
        crit = as_dict(row.get("criteria"))
        values, missing = {}, []
        for c in CRITERIA:
            if c in crit:
                values[c] = max(0, min(3, as_int(crit[c])))
            else:
                values[c] = 0
                missing.append(c)
        if missing:
            problems.append(f"{path.name}: {key} lacks {', '.join(missing)} (scored 0)")
        out[key] = {
            "total": sum(values.values()),
            "criteria": values,
            "rationale": {k: as_str(v)[:300] for k, v in as_dict(row.get("rationale")).items()},
            "blocking": as_str(row.get("blocking"))[:300],
        }
    for key in keys:
        if key not in out:
            problems.append(f"{path.name}: does not score {key}")
    return out


def tally(keys: list[str], families: dict[str, list[str]], scores: dict[str, dict[str, dict]], margin: float) -> dict:
    jurors = sorted(scores)
    counted: dict[str, dict[str, dict]] = {k: {} for k in keys}
    excluded: dict[str, list[str]] = {k: [] for k in keys}
    for j in jurors:
        for k, s in scores[j].items():
            if families.get(k) == [j]:
                excluded[k].append(j)
            else:
                counted[k][j] = s

    borda = {k: 0.0 for k in keys}
    first: dict[str, Optional[str]] = {}
    for j in jurors:
        mine = sorted((k for k in keys if j in counted[k]), key=lambda k: (-counted[k][j]["total"], k))
        m = len(mine)
        for rank, k in enumerate(mine):
            borda[k] += 1.0 if m == 1 else (m - 1 - rank) / (m - 1)
        first[j] = mine[0] if mine else None

    rows = []
    for k in keys:
        totals = [s["total"] for s in counted[k].values()]
        blockers = [j for j, s in counted[k].items() if s["blocking"]]
        rows.append({
            "key": k,
            "borda": round(borda[k], 3),
            "mean": round(sum(totals) / len(totals), 2) if totals else 0.0,
            "jurors_counted": sorted(counted[k]),
            "excluded_jurors": sorted(excluded[k]),
            "first_votes": sorted(j for j, top in first.items() if top == k),
            "blocked": len(blockers) >= 2,
            "blocking_jurors": sorted(blockers),
        })
    rows.sort(key=lambda r: (r["blocked"], -r["borda"], -r["mean"], r["key"]))

    open_rows = [r for r in rows if not r["blocked"]]
    leader = open_rows[0] if open_rows else None
    runner = open_rows[1] if len(open_rows) > 1 else None
    if not keys:
        status, why = "empty", "the shortlist is empty"
    elif leader is None:
        status, why = "no_recommendation", "every shortlisted candidate is blocked by two or more jurors"
    else:
        eligible = len(leader["jurors_counted"])
        votes = len(leader["first_votes"])
        need = max(2, math.floor(eligible / 2) + 1)
        gap = leader["mean"] - (runner["mean"] if runner else 0.0)
        if eligible < 2:
            status, why = "contested", f"only {eligible} juror(s) could score {leader['key']}"
        elif votes < need:
            status, why = "contested", f"{leader['key']} has {votes} first-place vote(s); {need} needed"
        elif runner is not None and gap < margin:
            status, why = "contested", f"{leader['key']} leads {runner['key']} by {gap:.2f} < margin {margin}"
        else:
            status, why = "decided", f"{leader['key']}: {votes}/{eligible} first-place votes, lead {gap:.2f}"

    disputes = []
    for r in (leader, runner):
        if r is None:
            continue
        k = r["key"]
        for c in CRITERIA:
            vals = {j: s["criteria"][c] for j, s in counted[k].items()}
            if len(vals) >= 2 and max(vals.values()) - min(vals.values()) >= DISPUTE_SPREAD:
                disputes.append({
                    "candidate": k,
                    "criterion": c,
                    "scores": vals,
                    "rationales": {j: counted[k][j]["rationale"].get(c, "") for j in vals},
                })
    return {
        "status": status,
        "why": why,
        "leader": leader["key"] if leader else "",
        "runner_up": runner["key"] if runner else "",
        "margin": margin,
        "jurors": jurors,
        "ranking": rows,
        "disputes": disputes,
    }


def report(n: int, result: dict, missing: list[str], problems: list[str]) -> str:
    """The loop feeds this to the next pass's jurors, so it names no juror's
    scores or ranking (that would anchor them); decision-vN.json has those."""
    lines = [f"jury tally, pass {n}: {result['status'].upper()} — {result['why']}"]
    lines.append(f"juror files: {len(result['jurors'])}" + (f"; missing: {', '.join(missing)}" if missing else ""))
    if result["disputes"]:
        lines.append(f"disputes for pass {n + 1} (rebuttal researches these; details in disputes-v{n + 1}.json):")
        for d in result["disputes"]:
            spread = max(d["scores"].values()) - min(d["scores"].values())
            lines.append(f"  - {d['candidate']} / {d['criterion']}: scores differ by {spread}")
    if problems:
        lines.append("input problems: " + "; ".join(problems[:6]))
    return cap_text(lines)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="deep-search jury tally")
    p.add_argument("out_dir")
    p.add_argument("iter", type=positive_int)
    p.add_argument("--margin", type=float, default=1.5, help="lead in mean total needed to decide (default 1.5)")
    p.add_argument("--jurors", default="", help="comma-separated juror ids expected (reported when missing)")
    return p


def main(argv: Optional[list] = None) -> int:
    utf8_stdout()
    args = _parser().parse_args(argv)
    out, n = Path(args.out_dir), args.iter
    try:
        return _run(out, n, args.margin, [j for j in args.jurors.split(",") if j.strip()])
    except GateInputError as e:
        print(f"jury tally, pass {n}: input error — {e}")
        return 2


def _run(out: Path, n: int, margin: float, expected: list[str]) -> int:
    short = load_json(out / "shortlist.json")
    if short is None:
        raise GateInputError("shortlist.json is missing — run the deep-search workflow first")
    keys = [as_str(k) for k in as_list(as_dict(short).get("candidates")) if as_str(k)]
    problems: list[str] = []
    cands = as_dict(as_dict(load_json_lenient(out / "candidates.json", problems)).get("candidates"))
    families = {k: sorted({as_str(f.get("family")) for f in as_list(as_dict(cands.get(k)).get("found_by")) if isinstance(f, dict)}) for k in keys}

    files = juror_files(out, n)
    scores = {j: read_scores(p, keys, problems) for j, p in files.items()}
    missing = [j.strip() for j in expected if j.strip() and j.strip() not in files]
    result = tally(keys, families, scores, margin)
    if len(files) < 2 and result["status"] == "decided":
        result["status"], result["why"] = "contested", f"only {len(files)} juror file(s) this pass"
    result.update({"pass": n, "missing_jurors": missing, "problems": problems})

    write_json(out / f"decision-v{n}.json", result)
    write_json(out / "decision.json", result)
    write_json(out / f"disputes-v{n + 1}.json", result["disputes"])
    print(report(n, result, missing, problems))
    return 0 if result["status"] in ("decided", "empty", "no_recommendation") else 1


if __name__ == "__main__":
    sys.exit(main())
