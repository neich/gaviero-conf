"""Report check of open-problem.gaviero: `report_check.py OUT_DIR [--max-words N]`.

The `reporter` runs it after writing OUT_DIR/final-report.md. It checks that

  - the `##` sections are exactly Answer, Avenues, Findings, Open and Run,
    in that order;
  - `## Avenues` has a table row for every avenue of solve/state.json that
    links avenues/<id>/report.md and gives the avenue's status in backticks
    exactly as the state does (copying solve-summary.md's table passes);
  - `## Findings` has a `###` subsection naming every positive or negative
    avenue, and links its avenues/<id>/report.md;
  - `## Open` names every other avenue;
  - `## Answer` has a Parts table row for every part of the problem, with
    the part's status in backticks exactly as the solve state rolls it up;
  - `## Findings`: the `###` subsection of every positive or negative
    avenue states its novelty in backticks (`replicates`, `extends`, `new`
    or `unassessed`);
  - `## Open` names every part that is contested, exhausted or uncovered;
  - `## Run` has every row of solve-summary.md's Run statistics table, with
    the state's values;
  - every relative link resolves to a file or folder under OUT_DIR;
  - the text outside table rows has at most --max-words words.

It writes OUT_DIR/final-report-check.json only when the report passes, so
that file's existence proves the check ran and passed.

Exit codes: 0 = pass, 1 = fail (problems printed), 2 = input error.
Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from solve_common import GateInputError, load_json, utf8_stdout, write_json  # noqa: E402
from solve_state import part_rollup, run_stat_rows  # noqa: E402

SECTIONS = ("Answer", "Avenues", "Findings", "Open", "Run")
CONCLUDED = ("positive", "negative")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    order: list[str] = []
    body: dict[str, list[str]] = {}
    current: Optional[str] = None
    for line in text.splitlines():
        if line.startswith("## "):
            name = line[3:].strip().split(" ")[0].strip(" —-:")
            order.append(name)
            current = name
            body.setdefault(name, [])
        elif current is not None:
            body[current].append(line)
    return order, body


def mentions(lines: list[str], aid: str) -> bool:
    pattern = re.compile(rf"(?<![A-Za-z0-9_.-]){re.escape(aid)}(?![A-Za-z0-9_-])")
    return any(pattern.search(line) for line in lines)


def subsection(lines: list[str], aid: str) -> list[str]:
    out: list[str] = []
    inside = False
    for line in lines:
        if line.startswith("### "):
            inside = mentions([line], aid)
        if inside:
            out.append(line)
    return out


def check(out: Path, max_words: int) -> list[str]:
    report_path = out / "final-report.md"
    if not report_path.is_file():
        return [f"{report_path} does not exist"]
    text = report_path.read_text(encoding="utf-8")
    state = load_json(out / "solve" / "state.json")
    avenues = state.get("avenues", {}) if isinstance(state, dict) else {}
    problems: list[str] = []

    order, body = sections(text)
    if tuple(order) != SECTIONS:
        problems.append(f"the ## sections must be exactly {', '.join(SECTIONS)} in that order (found: {', '.join(order) or 'none'})")

    table = [line for line in body.get("Avenues", []) if line.lstrip().startswith("|")]
    for aid, avenue in avenues.items():
        status = avenue.get("status", "")
        rows = [row for row in table if f"avenues/{aid}/report.md" in row]
        if not rows:
            problems.append(f"## Avenues has no table row linking avenues/{aid}/report.md")
        elif not any(f"`{status}`" in row for row in rows):
            problems.append(f"## Avenues: the row of {aid} must give its status as `{status}` (the solve state's)")

    findings = body.get("Findings", [])
    headings = [line for line in findings if line.startswith("### ")]
    for aid, avenue in avenues.items():
        if avenue.get("status") in CONCLUDED:
            if not mentions(headings, aid):
                problems.append(f"## Findings needs a ### subsection naming {aid} ({avenue['status']})")
            if not any(f"avenues/{aid}/report.md" in line for line in findings):
                problems.append(f"## Findings must link avenues/{aid}/report.md")
        elif not mentions(body.get("Open", []), aid):
            problems.append(f"## Open must name {aid} ({avenue.get('status')}) and what would settle it")

    answer_rows = [line for line in body.get("Answer", []) if line.lstrip().startswith("|")]
    for part in part_rollup(state if isinstance(state, dict) else {}):
        pid, status = part["id"], part["status"]
        rows = [row for row in answer_rows if re.search(rf"\|\s*{re.escape(pid)}\s*\|", row)]
        if not rows:
            problems.append(f"## Answer has no Parts table row for {pid} (copy the Parts table of solve-summary.md)")
        elif not any(f"`{status}`" in row for row in rows):
            problems.append(f"## Answer: the row of part {pid} must give its status as `{status}` (the solve state's)")
        if status in ("contested", "exhausted", "uncovered") and not mentions(body.get("Open", []), pid):
            problems.append(f"## Open must name part {pid} ({status}) and what would settle it")
    for aid, avenue in avenues.items():
        if avenue.get("status") in CONCLUDED:
            sub = subsection(findings, aid)
            novelty = avenue.get("novelty") or "unassessed"
            if sub and not any(f"`{novelty}`" in line for line in sub):
                problems.append(f"## Findings: the subsection of {aid} must state its novelty as `{novelty}`")
    run_rows = [line for line in body.get("Run", []) if line.lstrip().startswith("|")]
    for label, value in run_stat_rows(state if isinstance(state, dict) else {}):
        if not any(re.search(rf"\|\s*{re.escape(label)}\s*\|\s*{value}\s*\|", row) for row in run_rows):
            problems.append(f"## Run must copy the Run statistics table of solve-summary.md: no row `| {label} | {value} |`")

    for target in LINK.findall(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
            continue
        path = target.split("#", 1)[0]
        if path and not (out / path).exists():
            problems.append(f"link target {target} does not exist under {out}")

    words = sum(len(line.split()) for line in text.splitlines() if not line.lstrip().startswith("|"))
    if words > max_words:
        problems.append(f"the report has {words} words outside tables; at most {max_words} (be concise; details live in the avenue folders)")
    return problems


def main(argv: Optional[list] = None) -> int:
    utf8_stdout()
    parser = argparse.ArgumentParser(description="Check open-problem's final report.")
    parser.add_argument("out_dir")
    parser.add_argument("--max-words", type=int, default=1500)
    args = parser.parse_args(argv)
    out = Path(args.out_dir)
    try:
        problems = check(out, args.max_words)
    except GateInputError as exc:
        print(f"REPORT CHECK: INPUT ERROR: {exc}")
        return 2
    if problems:
        (out / "final-report-check.json").unlink(missing_ok=True)
        print(f"REPORT CHECK: FAIL — fix these {len(problems)} problem(s) in {out / 'final-report.md'} and run again:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    write_json(out / "final-report-check.json", {"status": "ok", "report": str(out / "final-report.md")})
    print("REPORT CHECK: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
