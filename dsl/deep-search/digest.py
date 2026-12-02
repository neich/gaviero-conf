"""Readable documents of a deep-search run, and the check of its report.

    digest.py OUT_DIR            render the documents
    digest.py OUT_DIR --check    check OUT_DIR/report.md against them

search_gate.py renders the documents on every pass, and the `report` agent
renders them again before it writes report.md, so a run made before this
script existed gets them too. Rendering reads candidates.json, problem.json,
lanes-vN.json and the lane files, and writes under OUT_DIR:

  candidates.md          every candidate in one table, each linking its card
  candidates/<card>.md   one card per candidate: status and checks, how to
                         apply it, risks, the checker's audits and every
                         evidence item with its verdict
  facets/<facet>.md      one page per facet: its candidates, and every lane
                         that worked it (question, outcome, summary, dead
                         ends, leads, its lane file)

A card is named after the candidate key with "/" written "__"
(ggml-org/llama.cpp -> candidates/ggml-org__llama.cpp.md). Pages in
candidates/ and facets/ that the run no longer produces are removed.

--check reads OUT_DIR/report.md and lists:
  - the required `##` sections that are missing or out of order;
  - relative links to files that do not exist under OUT_DIR;
  - facet pages the report never links;
  - web links the run never recorded (not an evidence URL, a contradicting
    issue or a candidate repository in candidates.json);
  - web links to evidence the checker did not find supported or partial,
    outside the sections where unverified leads belong.
URLs inside code (fenced blocks and `inline`) are commands, not citations,
and are not checked.

Exit 0: rendered, or no problems; 1: problems (listed); 2: input error.
Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_lib import (  # noqa: E402
    GateInputError,
    as_dict,
    as_int,
    as_list,
    as_str,
    load_json,
    load_json_lenient,
    norm_url,
    utf8_stdout,
)

REPORT_SECTIONS = (
    "Summary",
    "Conclusions",
    "What to do",
    "Findings by facet",
    "Success test",
    "Open questions and leads",
    "Rejected and dead ends",
    "How the search went",
    "Documents",
)
UNVERIFIED_SECTIONS = ("Open questions and leads", "Rejected and dead ends")
EVIDENCE_OK = ("supported", "partial")
TIERS = ("T1", "T2", "T3")
STATUS_ORDER = {"shortlist": 0, "candidate": 1, "dropped": 2}
VERDICT_ORDER = {"verified": 0, "weak": 1, "unchecked": 2, "rejected": 3}
MAX_PRINTED = 60

LINK_RE = re.compile(r"\[(?:[^\]\\]|\\.)*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
FENCE_RE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


# ── formatting ───────────────────────────────────────────────────────────────


def one_line(value: Any, limit: int = 0) -> str:
    s = " ".join(as_str(value).split())
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


def escape(s: str) -> str:
    """Keep `<name>` and `*glob*` in recorded text visible in a markdown viewer."""
    return s.replace("<", "\\<").replace("*", "\\*")


def md(value: Any, limit: int = 0) -> str:
    return escape(one_line(value, limit))


def cell(value: Any, limit: int = 0) -> str:
    return md(value, limit).replace("|", "\\|") or "—"


def link_text(value: Any) -> str:
    return md(value).replace("[", "\\[").replace("]", "\\]").replace("|", "\\|")


def para(value: Any) -> str:
    return escape("\n".join(line.rstrip() for line in as_str(value).splitlines()).strip())


def card_name(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", key.replace("/", "__")) + ".md"


def facet_name(fid: str) -> str:
    return (re.sub(r"[^A-Za-z0-9_.-]", "-", fid).strip("-.") or "facet") + ".md"


def citable(e: dict) -> bool:
    return as_str(e.get("verdict")) in EVIDENCE_OK and e.get("fetched") is True and as_str(e.get("tier")) in TIERS


def maintenance_text(m: dict) -> str:
    checked = as_str(m.get("checked"))
    if checked == "ok":
        parts = [f"pushed {as_str(m.get('pushed_at'))[:10] or 'unknown'}",
                 "archived" if m.get("archived") is True else "not archived"]
        if as_str(m.get("stars")):
            parts.append(f"{as_str(m.get('stars'))} stars")
        if as_str(m.get("license")):
            parts.append(f"licence {as_str(m.get('license'))}")
        return ", ".join(parts)
    if checked in ("failed", "skipped"):
        return f"check {checked}: {one_line(m.get('why'), 120) or 'no reason given'}"
    return "n/a"


def advisories_text(a: dict) -> str:
    checked = as_str(a.get("checked"))
    if checked == "ok":
        n = as_int(a.get("count"))
        ids = ", ".join(as_str(i) for i in as_list(a.get("ids")) if as_str(i))
        return f"{n} (OSV){': ' + ids if ids else ''}"
    if checked in ("failed", "skipped"):
        return f"check {checked}: {one_line(a.get('why'), 120) or 'no reason given'}"
    return "n/a"


def write_if_changed(path: Path, text: str) -> None:
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ── loading ──────────────────────────────────────────────────────────────────


def load_run(out: Path) -> dict:
    data = load_json(out / "candidates.json")
    if not isinstance(data, dict):
        raise GateInputError("candidates.json is missing or not an object — run search_gate.py first")
    problems: list[str] = []
    problem = as_dict(load_json_lenient(out / "problem.json", problems))
    lanes = {lid: as_dict(l) for lid, l in as_dict(data.get("lanes")).items()}
    cands = {key: as_dict(c) for key, c in as_dict(data.get("candidates")).items()}

    plans: dict[str, dict] = {}
    for k in sorted({as_int(l.get("pass")) for l in lanes.values() if as_int(l.get("pass")) > 0}):
        for item in as_list(load_json_lenient(out / f"lanes-v{k}.json", problems)):
            item = as_dict(item)
            if as_str(item.get("id")):
                plans[as_str(item.get("id"))] = item
    findings = {
        lid: as_dict(load_json_lenient(out / lane_file(lid, l), problems))
        for lid, l in lanes.items()
    }

    facets: dict[str, dict] = {}
    for f in as_list(problem.get("facets")):
        f = as_dict(f)
        fid = as_str(f.get("id"))
        if fid:
            facets[fid] = f
    for l in lanes.values():
        fid = as_str(l.get("facet"))
        if fid and fid not in facets:
            facets[fid] = {"id": fid, "label": "", "direction": "(not in problem.json)"}

    cand_facets: dict[str, list[str]] = {}
    for key, c in cands.items():
        seen: list[str] = []
        for f in as_list(c.get("found_by")):
            fid = as_str(as_dict(lanes.get(as_str(as_dict(f).get("lane")))).get("facet"))
            if fid and fid not in seen:
                seen.append(fid)
        cand_facets[key] = seen
    return {"pass": as_int(data.get("pass")), "problem": problem, "lanes": lanes, "plans": plans,
            "findings": findings, "candidates": cands, "facets": facets, "cand_facets": cand_facets}


def lane_file(lid: str, lane: dict) -> str:
    return f"{lid}-lane-v{as_int(lane.get('pass'))}.json"


def sort_key(c: dict) -> tuple:
    return (STATUS_ORDER.get(as_str(c.get("status")), 3), VERDICT_ORDER.get(as_str(c.get("verdict")), 4),
            -as_int(c.get("score")), as_str(c.get("key")))


def found_by_text(c: dict) -> str:
    seen: list[str] = []
    for f in as_list(c.get("found_by")):
        f = as_dict(f)
        s = f"{as_str(f.get('lane'))} ({as_str(f.get('family'))})"
        if s not in seen:
            seen.append(s)
    return ", ".join(seen)


# ── rendering ────────────────────────────────────────────────────────────────


def render(out: Path) -> dict:
    run = load_run(out)
    cards_dir, facets_dir = out / "candidates", out / "facets"
    cards_dir.mkdir(exist_ok=True)
    facets_dir.mkdir(exist_ok=True)

    cards = {}
    for key, c in run["candidates"].items():
        cards[card_name(key)] = render_card(key, c, run)
    pages = {}
    for fid in run["facets"]:
        pages[facet_name(fid)] = render_facet(fid, run)

    for folder, wanted in ((cards_dir, cards), (facets_dir, pages)):
        for name, text in wanted.items():
            write_if_changed(folder / name, text)
        for old in folder.glob("*.md"):
            if old.name not in wanted:
                old.unlink()
    write_if_changed(out / "candidates.md", render_catalog(run))
    return {"cards": len(cards), "facets": len(pages)}


def facet_links(fids: list[str], run: dict, prefix: str) -> str:
    out = []
    for fid in fids:
        out.append(f"[{link_text(fid)}]({prefix}facets/{facet_name(fid)})")
    return ", ".join(out) or "—"


def render_catalog(run: dict) -> str:
    cands = sorted(run["candidates"].values(), key=sort_key)
    count = lambda field, value: sum(1 for c in cands if as_str(c.get(field)) == value)  # noqa: E731
    lines = [
        "# Candidates",
        "",
        "[Report](report.md) · [Problem](problem.md) · Facets: "
        + facet_links(list(run["facets"]), run, ""),
        "",
        f"Search gate, pass {run['pass']}: {len(cands)} candidates — {count('status', 'shortlist')} shortlisted, "
        f"{count('verdict', 'verified')} verified, {count('verdict', 'weak')} weak, "
        f"{count('status', 'dropped')} dropped. Each card holds the candidate's evidence with the checker's verdicts.",
        "",
        "| Candidate | Kind | Facets | Status | Checker | Best tier | Version fit | Score | Families |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in cands:
        key = as_str(c.get("key"))
        name = link_text(as_str(c.get("name")) or key)
        lines.append(
            f"| [{name}](candidates/{card_name(key)}) | {cell(c.get('kind'))} | "
            f"{facet_links(run['cand_facets'].get(key, []), run, '')} | {cell(c.get('status'))} | "
            f"{cell(c.get('verdict'))} | {cell(c.get('best_tier'))} | {cell(c.get('version_fit'))} | "
            f"{cell(c.get('score'))} | {cell(', '.join(as_str(f) for f in as_list(c.get('families'))))} |"
        )
    return "\n".join(lines) + "\n"


def render_card(key: str, c: dict, run: dict) -> str:
    name = as_str(c.get("name")) or key
    lines = [
        f"# {md(name)}",
        "",
        f"`{key}` · {as_str(c.get('kind')) or 'unknown kind'} · status **{as_str(c.get('status')) or 'unknown'}** "
        f"(score {as_str(c.get('score')) or '—'}) · facets: {facet_links(run['cand_facets'].get(key, []), run, '../')}",
        "",
        "[Report](../report.md) · [All candidates](../candidates.md)",
        "",
        "| Checker | Version fit | Fix released | Best tier | Citable evidence | Found by |",
        "|---|---|---|---|---|---|",
        f"| {cell(c.get('verdict'))} | {cell(c.get('version_fit'))} | {cell(c.get('fix_released'))} | "
        f"{cell(c.get('best_tier'))} | {cell(c.get('citable_evidence'))} | {cell(found_by_text(c))} |",
        "",
    ]
    if as_str(c.get("drop_reason")):
        lines += [f"**Dropped:** {md(c.get('drop_reason'))}", ""]
    repo = as_str(c.get("repo"))
    if repo:
        lines.append(f"- **Repository:** [{repo}](https://github.com/{repo}) — {maintenance_text(as_dict(c.get('maintenance')))}")
    pkg = as_dict(c.get("package"))
    if any(as_str(pkg.get(f)) for f in ("ecosystem", "name", "version")):
        lines.append(
            f"- **Package:** {md(pkg.get('ecosystem')) or '—'} `{one_line(pkg.get('name')).replace('`', '') or '—'}` "
            f"{md(pkg.get('version'))} — advisories: {advisories_text(as_dict(c.get('advisories')))}"
        )
    if as_str(c.get("effort")):
        lines.append(f"- **Effort:** {md(c.get('effort'))}")
    if lines[-1] != "":
        lines.append("")

    lines += ["## Summary", "", para(c.get("summary")) or "(none recorded)", ""]
    how = [as_str(s) for s in as_list(c.get("how")) if as_str(s)]
    if how:
        lines += ["## How to apply", ""] + [f"{i}. {md(s)}" for i, s in enumerate(how, 1)] + [""]
    applies = as_dict(c.get("applies_to"))
    rows = [(k, md(applies.get(k))) for k in ("versions", "platforms", "notes") if as_str(applies.get(k))]
    if rows:
        lines += ["## Applies to", ""] + [f"- **{k}:** {v}" for k, v in rows] + [""]
    risks = [as_str(r) for r in as_list(c.get("risks")) if as_str(r)]
    if risks:
        lines += ["## Risks", ""] + [f"- {md(r)}" for r in risks] + [""]

    audits = [as_dict(a) for a in as_list(c.get("audits"))]
    if audits:
        lines += ["## Checker audits", "", "| Lane | Pass | Verdict | Version fit | Fix released | Reason |",
                  "|---|---|---|---|---|---|"]
        for a in audits:
            lines.append(f"| {cell(a.get('lane'))} | {cell(a.get('pass'))} | {cell(a.get('verdict'))} | "
                         f"{cell(a.get('version_fit'))} | {cell(a.get('fix_released'))} | {cell(a.get('reason'))} |")
        lines.append("")
    issues = [as_str(u) for u in as_list(c.get("contradicting_issues")) if as_str(u)]
    if issues:
        lines += ["## Open issues against it", ""] + [f"- <{u}>" for u in issues] + [""]

    evidence = [as_dict(e) for e in as_list(c.get("evidence"))]
    good = [e for e in evidence if citable(e)]
    other = [e for e in evidence if not citable(e)]
    lines += ["## Evidence", "", "### Citable (the checker found it supported or partial)", ""]
    lines += evidence_items(good) or ["(none)"]
    lines += ["", "### Not citable (unchecked, not supported, unreachable or not fetched)", ""]
    lines += evidence_items(other) or ["(none)"]
    return "\n".join(lines).rstrip() + "\n"


def evidence_items(items: list[dict]) -> list[str]:
    items = sorted(items, key=lambda e: (TIERS.index(as_str(e.get("tier"))) if as_str(e.get("tier")) in TIERS else 9,
                                         as_str(e.get("url"))))
    lines = []
    for i, e in enumerate(items, 1):
        meta = " · ".join(x for x in (
            f"**{as_str(e.get('tier')) or '—'}**",
            as_str(e.get("kind")),
            as_str(e.get("date")),
            f"checker: {as_str(e.get('verdict')) or 'unchecked'}",
            "" if e.get("fetched") is True else "not fetched",
            f"lane {as_str(e.get('lane'))} ({as_str(e.get('family'))})",
        ) if x)
        lines.append(f"{i}. {meta} — <{as_str(e.get('url'))}>")
        if as_str(e.get("supports")):
            lines.append(f"   - Supports: {md(e.get('supports'))}")
        if as_str(e.get("quote")):
            lines.append(f"   - Quote: “{md(e.get('quote'))}”")
    return lines


def render_facet(fid: str, run: dict) -> str:
    f = run["facets"][fid]
    label = md(f.get("label"))
    lines = [
        f"# {fid}{' — ' + label if label else ''}",
        "",
        "[Report](../report.md) · [All candidates](../candidates.md) · [Problem](../problem.md)",
        "",
    ]
    if as_str(f.get("direction")):
        lines += [f"**Direction:** {md(f.get('direction'))}", ""]
    queries = [one_line(q) for q in as_list(f.get("queries")) if as_str(q)]
    if queries:
        lines += ["**Queries:** " + " · ".join(f"`{q.replace('`', '')}`" for q in queries), ""]

    cands = sorted((c for k, c in run["candidates"].items() if fid in run["cand_facets"].get(k, [])), key=sort_key)
    count = lambda field, value: sum(1 for c in cands if as_str(c.get(field)) == value)  # noqa: E731
    lines += [
        "## Candidates",
        "",
        f"{len(cands)} candidates: {count('verdict', 'verified')} verified, {count('verdict', 'weak')} weak, "
        f"{count('status', 'dropped')} dropped.",
        "",
    ]
    if cands:
        lines += ["| Candidate | Kind | Status | Checker | Best tier | Version fit | Score | Found by |",
                  "|---|---|---|---|---|---|---|---|"]
        for c in cands:
            key = as_str(c.get("key"))
            lines.append(
                f"| [{link_text(as_str(c.get('name')) or key)}](../candidates/{card_name(key)}) | {cell(c.get('kind'))} | "
                f"{cell(c.get('status'))} | {cell(c.get('verdict'))} | {cell(c.get('best_tier'))} | "
                f"{cell(c.get('version_fit'))} | {cell(c.get('score'))} | {cell(found_by_text(c))} |"
            )
        lines.append("")

    lanes = sorted(((lid, l) for lid, l in run["lanes"].items() if as_str(l.get("facet")) == fid),
                   key=lambda x: (as_int(x[1].get("pass")), x[0]))
    lines += ["## Lanes", ""]
    if not lanes:
        lines += ["No lane worked this facet.", ""]
    for lid, l in lanes:
        plan, finding = as_dict(run["plans"].get(lid)), as_dict(run["findings"].get(lid))
        tier = as_str(l.get("tier"))
        lines += [f"### {lid} · pass {as_str(l.get('pass'))} · {as_str(l.get('lens')) or '—'} · "
                  f"{as_str(l.get('family')) or '—'}{' (' + tier + ')' if tier else ''}", ""]
        if as_str(plan.get("question")):
            lines.append(f"- **Question:** {md(plan.get('question'))}")
        if as_str(plan.get("done_when")):
            lines.append(f"- **Done when:** {md(plan.get('done_when'))}")
        fidelity = as_str(l.get("fidelity")) or "—"
        note = md(finding.get("fidelity_note"))
        lines.append(f"- **Outcome:** {as_str(l.get('outcome')) or '—'} · **fidelity:** {fidelity}{' — ' + note if note else ''}")
        name = lane_file(lid, l)
        lines.append(f"- **Lane file:** [{name}](../{name})" if l.get("delivered") else f"- **Lane file:** {name} (not delivered)")
        lines.append("")
        if as_str(finding.get("summary")):
            lines += [para(finding.get("summary")), ""]
        found = [as_str(c.get("key")) for c in cands if any(as_str(as_dict(x).get("lane")) == lid for x in as_list(c.get("found_by")))]
        if found:
            lines += ["**Candidates:** " + ", ".join(
                f"[{link_text(as_str(run['candidates'][k].get('name')) or k)}](../candidates/{card_name(k)})" for k in found), ""]
        dead = [as_dict(d) for d in as_list(finding.get("dead_ends")) if as_str(as_dict(d).get("what"))]
        if dead:
            lines += ["**Dead ends**", ""] + [
                f"- {md(d.get('what'))}{' — ' + md(d.get('why')) if as_str(d.get('why')) else ''}" for d in dead
            ] + [""]
        leads = [as_dict(d) for d in as_list(finding.get("leads")) if as_str(as_dict(d).get("question"))]
        if leads:
            lines += ["**Leads**", ""] + [
                f"- {md(d.get('question'))}{' — ' + md(d.get('why')) if as_str(d.get('why')) else ''}" for d in leads
            ] + [""]
    return "\n".join(lines).rstrip() + "\n"


# ── report check ─────────────────────────────────────────────────────────────


def recorded_urls(run: dict) -> tuple[set[str], set[str]]:
    """(citable, recorded): URLs normalised as norm_url does, plus their fragment-free forms."""
    good: set[str] = set()
    known: set[str] = set()

    def add(target: set[str], url: str) -> None:
        u = norm_url(url)
        if u:
            target.add(u)
            target.add(u.split("#", 1)[0].rstrip("/"))

    for c in run["candidates"].values():
        for e in as_list(c.get("evidence")):
            e = as_dict(e)
            add(known, as_str(e.get("url")))
            if citable(e):
                add(good, as_str(e.get("url")))
        for u in as_list(c.get("contradicting_issues")):
            add(good, as_str(u))
            add(known, as_str(u))
        if as_str(c.get("repo")):
            add(good, f"https://github.com/{as_str(c.get('repo'))}")
            add(known, f"https://github.com/{as_str(c.get('repo'))}")
    return good, known


def strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub("", FENCE_RE.sub("", text))


def sections(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = [("", "")]
    for line in text.splitlines():
        if line.startswith("## "):
            out.append((line[3:].strip(), ""))
        else:
            title, body = out[-1]
            out[-1] = (title, body + line + "\n")
    return out


def clean_url(u: str) -> str:
    return u.rstrip(".,;:!?*_'\"")


def url_in(url: str, pool: set[str]) -> bool:
    u = norm_url(clean_url(url))
    if not u:
        return False
    if u in pool or u.split("#", 1)[0].rstrip("/") in pool:
        return True
    # a URL with ")" in it is cut there by URL_RE
    return any(p.startswith(u + "(") for p in pool)


def check_report(out: Path) -> tuple[list[str], dict]:
    run = load_run(out)
    path = out / "report.md"
    if not path.is_file() or not path.read_text(encoding="utf-8").strip():
        return ["report.md is missing or empty"], {}
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []

    found = [t for t, _ in sections(text) if t]
    at = 0
    for want in REPORT_SECTIONS:
        if want not in found:
            problems.append(f"section `## {want}` is missing")
            continue
        idx = found.index(want)
        if idx < at:
            problems.append(f"section `## {want}` is out of order (expected order: {', '.join(REPORT_SECTIONS)})")
        at = max(at, idx)

    root = out.resolve()
    linked: set[Path] = set()
    internal = 0
    for target in LINK_RE.findall(strip_code(text)):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) or target.startswith("#"):
            continue
        internal += 1
        rel = urllib.parse.unquote(target.split("#", 1)[0].split("?", 1)[0])
        dest = (out / rel).resolve()
        if root != dest and root not in dest.parents:
            problems.append(f"link `{target}` points outside {out}")
        elif not dest.exists():
            problems.append(f"link `{target}`: no such file under {out}")
        else:
            linked.add(dest)
    facets_dir = (out / "facets").resolve()
    for page in sorted(facets_dir.glob("*.md")):
        if page not in linked:
            problems.append(f"facet page facets/{page.name} is never linked")

    good, known = recorded_urls(run)
    web = 0
    for title, body in sections(text):
        for url in URL_RE.findall(strip_code(body)):
            web += 1
            if url_in(url, good):
                continue
            where = f"## {title}" if title else "the top of the report"
            if not url_in(url, known):
                problems.append(f"{where}: {clean_url(url)} is not a source the run recorded")
            elif title not in UNVERIFIED_SECTIONS:
                problems.append(f"{where}: {clean_url(url)} is not supported or partial evidence; "
                                f"cite it only under {' or '.join('## ' + s for s in UNVERIFIED_SECTIONS)}, as unverified")
    return problems, {"internal_links": internal, "web_links": web}


# ── entry point ──────────────────────────────────────────────────────────────


def main(argv: Optional[list] = None) -> int:
    utf8_stdout()
    p = argparse.ArgumentParser(description="deep-search run documents and report check")
    p.add_argument("out_dir")
    p.add_argument("--check", action="store_true", help="check OUT_DIR/report.md instead of rendering")
    args = p.parse_args(argv)
    out = Path(args.out_dir)
    try:
        if not out.is_dir():
            raise GateInputError(f"{out} is not a directory")
        if args.check:
            problems, stats = check_report(out)
            if not problems:
                print(f"report check: OK ({stats['internal_links']} document links, {stats['web_links']} web links)")
                return 0
            print(f"report check: {len(problems)} problem(s)")
            for line in problems[:MAX_PRINTED]:
                print(f"  - {line}")
            if len(problems) > MAX_PRINTED:
                print(f"  … and {len(problems) - MAX_PRINTED} more")
            return 1
        counts = render(out)
        print(f"digest: wrote candidates.md, {counts['cards']} cards in candidates/, {counts['facets']} facet pages in facets/")
        return 0
    except GateInputError as e:
        print(f"digest: input error — {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
