"""Pass gate of deep-search.gaviero: `search_gate.py OUT_DIR ITER [options]`.

Runs as the explore loop's `until command` after every pass N:

  1. rebuild OUT_DIR/candidates.json from every lane finding and checker audit
     (passes 1..N), merging the same candidate found by several lanes;
  2. check every candidate repository (`gh api repos/<o>/<r>`) and pinned
     package (OSV) once — results are cached in repos-cache.json and
     osv-cache.json;
  3. score the candidates, drop the unusable ones and write
     OUT_DIR/shortlist.json — on every pass, so the decide workflow always
     finds one even when the loop ends on max_iterations;
  4. render the readable documents (digest.py: candidates.md, one card per
     candidate in candidates/, one page per facet in facets/) — a failure
     is listed under input problems, never fatal;
  5. recount the pass, apply the stop rules and write metrics-vN.json;
  6. print a short report, which reaches the next pass as GATE_FEEDBACK.

Stop rules (exit 0): S0 the planner assigned no lanes; S1 two saturated passes
in a row (no new verified candidate and fewer than 3 new citable URLs);
S2 from pass 2, every facet explored, at least --min-verified verified
candidates and a full shortlist. Otherwise exit 1 (another pass).
Exit 2 = input error (the report says what).

Standard library only; Python 3.10 or newer. DEEP_SEARCH_OFFLINE=1 skips
gh and OSV (cached results are still used).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import digest  # noqa: E402
from gate_lib import (  # noqa: E402
    GateInputError,
    as_dict,
    as_int,
    as_list,
    as_str,
    cap_text,
    load_json,
    load_json_lenient,
    norm_repo,
    norm_url,
    offline,
    positive_int,
    slug,
    utf8_stdout,
    write_json,
)

TIER_POINTS = {"T1": 3, "T2": 2, "T3": 1}
KINDS = ("library", "config", "pattern", "upstream_fix", "workaround", "build", "service")
REPO_KINDS = ("library", "service", "build")
EVIDENCE_OK = ("supported", "partial")
VERDICT_RANK = {"verified": 3, "weak": 2, "unchecked": 1, "rejected": 0}
SATURATION_URLS = 3
MAX_PER_KIND = 2
MAX_REPO_CHECKS = 40
MAX_OSV_CHECKS = 40
NET_TIMEOUT = 20
OSV_URL = "https://api.osv.dev/v1/query"


# ── merge ────────────────────────────────────────────────────────────────────


def candidate_key(c: dict) -> str:
    repo = norm_repo(c.get("repo"))
    if repo and as_str(c.get("kind")) in REPO_KINDS:
        return repo
    return slug(c.get("key")) or slug(c.get("name"))


def _lane_meta(out: Path, n: int, problems: list[str]) -> tuple[dict[str, dict], dict[int, list]]:
    meta: dict[str, dict] = {}
    by_pass: dict[int, list] = {}
    for k in range(1, n + 1):
        items = load_json_lenient(out / f"lanes-v{k}.json", problems)
        if items is None:
            by_pass[k] = []
            continue
        if not isinstance(items, list):
            problems.append(f"lanes-v{k}.json: not a JSON array")
            by_pass[k] = []
            continue
        by_pass[k] = items
        for it in items:
            it = as_dict(it)
            lid = as_str(it.get("id"))
            if not lid:
                continue
            meta[lid] = {
                "pass": k,
                "facet": as_str(it.get("facet")),
                "lens": as_str(it.get("lens")),
                "family": as_str(it.get("family")) or "unknown",
                "tier": as_str(it.get("tier")),
            }
    return meta, by_pass


def _audit_index(out: Path, n: int, problems: list[str]) -> tuple[dict, dict, dict]:
    cand_rows: dict[tuple[str, str], dict] = {}
    ev_rows: dict[tuple[str, str, str], dict] = {}
    fidelity: dict[str, str] = {}
    for k in range(1, n + 1):
        audit = as_dict(load_json_lenient(out / f"audit-v{k}.json", problems))
        for row in as_list(audit.get("candidates")):
            row = as_dict(row)
            key = (as_str(row.get("lane")), as_str(row.get("candidate")))
            if all(key):
                cand_rows[key] = row
        for row in as_list(audit.get("evidence")):
            row = as_dict(row)
            key = (as_str(row.get("lane")), as_str(row.get("candidate")), as_str(row.get("evidence")))
            if all(key):
                ev_rows[key] = row
        for row in as_list(audit.get("fidelity")):
            row = as_dict(row)
            if as_str(row.get("lane")):
                fidelity[as_str(row.get("lane"))] = as_str(row.get("verdict"))
    return cand_rows, ev_rows, fidelity


def _new_entry(key: str, c: dict) -> dict:
    pkg = as_dict(c.get("package"))
    return {
        "key": key,
        "name": as_str(c.get("name")) or key,
        "kind": as_str(c.get("kind")) if as_str(c.get("kind")) in KINDS else "pattern",
        "summary": as_str(c.get("summary")),
        "how": [as_str(s) for s in as_list(c.get("how")) if as_str(s)],
        "applies_to": as_dict(c.get("applies_to")),
        "repo": norm_repo(c.get("repo")),
        "package": {
            "ecosystem": as_str(pkg.get("ecosystem")),
            "name": as_str(pkg.get("name")),
            "version": as_str(pkg.get("version")),
        },
        "risks": [as_str(r) for r in as_list(c.get("risks")) if as_str(r)],
        "effort": as_str(c.get("effort")),
        "found_by": [],
        "audits": [],
        "evidence": [],
    }


def _fill(entry: dict, c: dict) -> None:
    """Fill fields an earlier lane left empty; never overwrite."""
    for field in ("summary", "effort"):
        if not entry[field]:
            entry[field] = as_str(c.get(field))
    if not entry["how"]:
        entry["how"] = [as_str(s) for s in as_list(c.get("how")) if as_str(s)]
    if not entry["repo"]:
        entry["repo"] = norm_repo(c.get("repo"))
    pkg = as_dict(c.get("package"))
    for field in ("ecosystem", "name", "version"):
        if not entry["package"][field]:
            entry["package"][field] = as_str(pkg.get(field))
    for r in as_list(c.get("risks")):
        if as_str(r) and as_str(r) not in entry["risks"]:
            entry["risks"].append(as_str(r))


def build_ledger(out: Path, n: int, problems: list[str]) -> dict:
    meta, by_pass = _lane_meta(out, n, problems)
    cand_rows, ev_rows, fidelity = _audit_index(out, n, problems)
    candidates: dict[str, dict] = {}
    lanes: dict[str, dict] = {}
    for lid in sorted(meta, key=lambda x: (meta[x]["pass"], x)):
        m = meta[lid]
        finding = load_json_lenient(out / f"{lid}-lane-v{m['pass']}.json", problems)
        lanes[lid] = {
            **m,
            "delivered": isinstance(finding, dict),
            "outcome": as_str(as_dict(finding).get("outcome")) or ("missing" if finding is None else ""),
            "fidelity": fidelity.get(lid) or as_str(as_dict(finding).get("fidelity")),
        }
        if not isinstance(finding, dict):
            continue
        for c in as_list(finding.get("candidates")):
            if not isinstance(c, dict):
                continue
            ck = candidate_key(c)
            if not ck:
                problems.append(f"{lid}: a candidate has no key, name or repo")
                continue
            written = as_str(c.get("key")) or as_str(c.get("name"))
            entry = candidates.get(ck)
            if entry is None:
                entry = candidates[ck] = _new_entry(ck, c)
            else:
                _fill(entry, c)
            entry["found_by"].append({"lane": lid, "pass": m["pass"], "family": m["family"]})
            row = cand_rows.get((lid, written)) or cand_rows.get((lid, ck)) or {}
            entry["audits"].append({
                "lane": lid,
                "pass": m["pass"],
                "verdict": as_str(row.get("verdict")) if as_str(row.get("verdict")) in VERDICT_RANK else "unchecked",
                "version_fit": as_str(row.get("version_fit")) or "unknown",
                "fix_released": as_str(row.get("fix_released")) or "unknown",
                "contradicting_issues": [norm_url(u) for u in as_list(row.get("contradicting_issues")) if norm_url(u)],
                "reason": as_str(row.get("reason"))[:300],
            })
            for i, e in enumerate(as_list(c.get("evidence"))):
                e = as_dict(e)
                url = norm_url(e.get("url"))
                if not url:
                    continue
                eid = as_str(e.get("id")) or f"e{i + 1}"
                erow = ev_rows.get((lid, written, eid)) or ev_rows.get((lid, ck, eid)) or {}
                verdict = as_str(erow.get("verdict")) or "unchecked"
                item = {
                    "url": url,
                    "tier": as_str(e.get("tier")).upper(),
                    "kind": as_str(e.get("kind")),
                    "fetched": e.get("fetched") is True,
                    "date": as_str(e.get("date")),
                    "quote": as_str(e.get("quote"))[:400],
                    "supports": as_str(e.get("supports"))[:300],
                    "lane": lid,
                    "pass": m["pass"],
                    "family": m["family"],
                    "verdict": verdict,
                    "checked_via": as_str(erow.get("checked_via")),
                }
                old = next((x for x in entry["evidence"] if x["url"] == url), None)
                if old is None:
                    entry["evidence"].append(item)
                elif _ev_rank(item) > _ev_rank(old):
                    entry["evidence"][entry["evidence"].index(old)] = {**item, "pass": old["pass"]}
    return {"lanes": lanes, "by_pass": by_pass, "candidates": candidates}


def _ev_rank(e: dict) -> int:
    return {"supported": 3, "partial": 2, "unchecked": 1}.get(e["verdict"], 0)


def citable(e: dict) -> bool:
    return e["verdict"] in EVIDENCE_OK and e["fetched"] and e["tier"] in TIER_POINTS


# ── deterministic checks ─────────────────────────────────────────────────────


def check_repo(repo: str) -> dict:
    if offline():
        return {"checked": "skipped", "why": "offline"}
    gh = shutil.which("gh")
    if gh is None:
        return {"checked": "skipped", "why": "gh not installed"}
    jq = '{archived: .archived, pushed_at: .pushed_at, stars: .stargazers_count, license: (.license.spdx_id // ""), size_kb: .size}'
    try:
        p = subprocess.run([gh, "api", f"repos/{repo}", "--jq", jq], capture_output=True, text=True, timeout=NET_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"checked": "failed", "why": str(e)[:200]}
    if p.returncode != 0:
        return {"checked": "failed", "why": (p.stderr or p.stdout).strip()[:200]}
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"checked": "failed", "why": "gh returned no JSON"}
    return {"checked": "ok", **as_dict(data)}


def check_osv(ecosystem: str, name: str, version: str) -> dict:
    if offline():
        return {"checked": "skipped", "why": "offline"}
    body = json.dumps({"version": version, "package": {"name": name, "ecosystem": ecosystem}}).encode()
    req = urllib.request.Request(OSV_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=NET_TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"checked": "failed", "why": str(e)[:200]}
    ids = [as_str(v.get("id")) for v in as_list(as_dict(data).get("vulns")) if isinstance(v, dict)]
    return {"checked": "ok", "count": len(ids), "ids": ids[:20]}


def run_checks(out: Path, candidates: dict) -> dict:
    repos_path, osv_path = out / "repos-cache.json", out / "osv-cache.json"
    repos = as_dict(load_json_lenient(repos_path, []))
    osv = as_dict(load_json_lenient(osv_path, []))
    counts = {"repo_ok": 0, "repo_failed": 0, "repo_skipped": 0, "osv_ok": 0, "osv_failed": 0, "osv_skipped": 0}
    new_repo = new_osv = 0
    for c in candidates.values():
        repo = c["repo"]
        if repo:
            cached = as_dict(repos.get(repo))
            if as_str(cached.get("checked")) != "ok" and new_repo < MAX_REPO_CHECKS:
                fresh = check_repo(repo)
                new_repo += fresh["checked"] != "skipped"
                if fresh["checked"] == "ok" or not cached:
                    cached = repos[repo] = fresh
            c["maintenance"] = cached or {"checked": "skipped", "why": "check limit reached"}
            counts["repo_" + as_str(c["maintenance"].get("checked", "skipped"))] = counts.get("repo_" + as_str(c["maintenance"].get("checked", "skipped")), 0) + 1
        else:
            c["maintenance"] = {"checked": "n/a"}
        pkg = c["package"]
        if pkg["ecosystem"] and pkg["name"] and pkg["version"]:
            k = f"{pkg['ecosystem']}|{pkg['name']}|{pkg['version']}"
            cached = as_dict(osv.get(k))
            if as_str(cached.get("checked")) != "ok" and new_osv < MAX_OSV_CHECKS:
                fresh = check_osv(pkg["ecosystem"], pkg["name"], pkg["version"])
                new_osv += fresh["checked"] != "skipped"
                if fresh["checked"] == "ok" or not cached:
                    cached = osv[k] = fresh
            c["advisories"] = cached or {"checked": "skipped", "why": "check limit reached"}
            counts["osv_" + as_str(c["advisories"].get("checked", "skipped"))] = counts.get("osv_" + as_str(c["advisories"].get("checked", "skipped")), 0) + 1
        else:
            c["advisories"] = {"checked": "n/a"}
    write_json(repos_path, repos)
    write_json(osv_path, osv)
    return counts


# ── scoring ──────────────────────────────────────────────────────────────────


def _days_since(stamp: str, today: dt.date) -> Optional[int]:
    try:
        return (today - dt.date.fromisoformat(stamp[:10])).days
    except ValueError:
        return None


def assess(c: dict, today: dt.date) -> None:
    ranks = [VERDICT_RANK[a["verdict"]] for a in c["audits"]]
    best = max(ranks, default=1)
    c["verdict"] = next(v for v, r in VERDICT_RANK.items() if r == best)
    fits = [a["version_fit"] for a in c["audits"]]
    c["version_fit"] = "fits" if "fits" in fits else "does_not_fit" if "does_not_fit" in fits else "unknown"
    rel = [a["fix_released"] for a in c["audits"]]
    c["fix_released"] = next((v for v in ("yes", "no", "n/a") if v in rel), "unknown")
    c["contradicting_issues"] = sorted({u for a in c["audits"] for u in a["contradicting_issues"]})
    c["families"] = sorted({f["family"] for f in c["found_by"]})
    good = [e for e in c["evidence"] if citable(e)]
    c["citable_evidence"] = len(good)
    c["best_tier"] = min((e["tier"] for e in good), default="none")

    m, adv = c.get("maintenance", {}), c.get("advisories", {})
    score = TIER_POINTS.get(c["best_tier"], 0) + min(len(good), 4)
    score += {"verified": 3, "weak": 1}.get(c["verdict"], 0)
    score += {"fits": 2, "does_not_fit": -5}.get(c["version_fit"], 0)
    if m.get("archived") is True:
        score -= 5
    age = _days_since(as_str(m.get("pushed_at")), today) if m.get("pushed_at") else None
    if age is not None:
        score += 1 if age <= 365 else -1 if age > 730 else 0
    if as_int(adv.get("count")) > 0:
        score -= 2
    score += max(0, len(c["families"]) - 1)
    score -= min(len(c["contradicting_issues"]), 3)
    c["score"] = score

    reasons = []
    if c["verdict"] == "rejected":
        reasons.append("rejected by the checker")
    if m.get("archived") is True:
        reasons.append("repository archived")
    if c["version_fit"] == "does_not_fit":
        reasons.append("does not fit the pinned versions")
    c["drop_reason"] = "; ".join(reasons)
    c["status"] = "dropped" if reasons else "candidate"


def shortlist(candidates: dict, size: int) -> list[dict]:
    eligible = [
        c for c in candidates.values()
        if c["status"] != "dropped" and c["citable_evidence"] > 0 and c["verdict"] in ("verified", "weak")
    ]
    eligible.sort(key=lambda c: (-VERDICT_RANK[c["verdict"]], -c["score"], c["key"]))
    picked: list[dict] = []
    per_kind: dict[str, int] = {}
    for c in eligible:
        if len(picked) >= size:
            break
        if per_kind.get(c["kind"], 0) >= MAX_PER_KIND:
            continue
        per_kind[c["kind"]] = per_kind.get(c["kind"], 0) + 1
        picked.append(c)
    for c in picked:
        c["status"] = "shortlist"
    return picked


# ── metrics and stop rules ───────────────────────────────────────────────────


def pass_metrics(n: int, ledger: dict, facets: list[str]) -> dict:
    lanes, cands = ledger["lanes"], ledger["candidates"]
    this = {lid: l for lid, l in lanes.items() if l["pass"] == n}
    first_seen = {k: min(f["pass"] for f in c["found_by"]) for k, c in cands.items()}
    verified_pass: dict[str, int] = {}
    for k, c in cands.items():
        passes = [a["pass"] for a in c["audits"] if a["verdict"] == "verified"]
        if passes:
            verified_pass[k] = min(passes)
    urls_first: dict[str, int] = {}
    for c in cands.values():
        for e in c["evidence"]:
            if citable(e):
                urls_first[e["url"]] = min(urls_first.get(e["url"], e["pass"]), e["pass"])
    explored = {l["facet"] for l in lanes.values() if l["delivered"] and l["outcome"] != "blocked"}
    with_verified = {
        lanes[f["lane"]]["facet"]
        for c in cands.values() if c["verdict"] == "verified"
        for f in c["found_by"] if f["lane"] in lanes
    }
    new_verified = sum(1 for p in verified_pass.values() if p == n)
    new_urls = sum(1 for p in urls_first.values() if p == n)
    return {
        "pass": n,
        "lanes_assigned": len(this),
        "lanes_delivered": sum(1 for l in this.values() if l["delivered"]),
        "lanes_missing": sorted(lid for lid, l in this.items() if not l["delivered"]),
        "lanes_substituted": sorted(lid for lid, l in this.items() if l["fidelity"] == "substituted"),
        "candidates": len(cands),
        "new_candidates": sum(1 for p in first_seen.values() if p == n),
        "verified": sum(1 for c in cands.values() if c["verdict"] == "verified"),
        "new_verified": new_verified,
        "weak": sum(1 for c in cands.values() if c["verdict"] == "weak"),
        "dropped": sum(1 for c in cands.values() if c["status"] == "dropped"),
        "new_citable_urls": new_urls,
        "facets_unexplored": sorted(set(facets) - explored),
        "facets_without_verified": sorted(set(facets) - with_verified),
        "saturated": new_verified == 0 and new_urls < SATURATION_URLS,
    }


def evaluate_stop(n: int, metrics: dict, prev: Optional[dict], picked: list, size: int, min_verified: int) -> tuple[bool, str]:
    if metrics["lanes_assigned"] == 0:
        return True, "S0: the planner assigned no lanes"
    if metrics["saturated"] and prev is not None and prev.get("saturated") is True:
        return True, "S1: two saturated passes in a row"
    if (
        n >= 2
        and not metrics["facets_unexplored"]
        and metrics["verified"] >= min_verified
        and len(picked) >= min(size, min_verified)
    ):
        return True, "S2: every facet explored and enough verified candidates"
    return False, "continue"


# ── report ───────────────────────────────────────────────────────────────────


def report(n: int, stop: bool, rule: str, metrics: dict, cands: dict, picked: list, checks: dict, problems: list[str]) -> str:
    lines = [
        f"search gate, pass {n}: {'STOP' if stop else 'continue'} ({rule})",
        f"lanes: {metrics['lanes_delivered']}/{metrics['lanes_assigned']} delivered"
        + (f"; missing: {', '.join(metrics['lanes_missing'])}" if metrics["lanes_missing"] else "")
        + (f"; substituted: {', '.join(metrics['lanes_substituted'])}" if metrics["lanes_substituted"] else ""),
        f"candidates: {metrics['candidates']} (new {metrics['new_candidates']}), verified {metrics['verified']} "
        f"(new {metrics['new_verified']}), weak {metrics['weak']}, dropped {metrics['dropped']}; "
        f"new citable URLs {metrics['new_citable_urls']}{' — saturated' if metrics['saturated'] else ''}",
    ]
    if metrics["facets_unexplored"]:
        lines.append("facets not explored yet: " + ", ".join(metrics["facets_unexplored"]))
    if metrics["facets_without_verified"]:
        lines.append("facets without a verified candidate: " + ", ".join(metrics["facets_without_verified"]))
    lines.append(f"shortlist ({len(picked)}):")
    for c in picked:
        lines.append(f"  - {c['key']} [{c['kind']}] score {c['score']}, {c['verdict']}, best {c['best_tier']}, found by {', '.join(c['families'])}")
    needs = [
        c for c in cands.values()
        if c["status"] == "candidate" and (c["citable_evidence"] == 0 or c["version_fit"] == "unknown" or c["verdict"] != "verified")
    ]
    needs.sort(key=lambda c: -c["score"])
    if needs:
        lines.append("needs evidence (best first):")
        for c in needs[:8]:
            gaps = []
            if c["citable_evidence"] == 0:
                gaps.append("no citable evidence")
            elif c["best_tier"] == "T3":
                gaps.append("only T3 sources")
            if c["version_fit"] == "unknown":
                gaps.append("version fit unknown")
            if c["verdict"] != "verified":
                gaps.append(f"checker: {c['verdict']}")
            lines.append(f"  - {c['key']}: {'; '.join(gaps)}")
    dropped = [c for c in cands.values() if c["status"] == "dropped"]
    if dropped:
        lines.append("dropped (do not reassign): " + "; ".join(f"{c['key']} — {c['drop_reason']}" for c in dropped[:8]))
    lines.append(
        "checks: repos ok {repo_ok}, failed {repo_failed}, skipped {repo_skipped}; "
        "OSV ok {osv_ok}, failed {osv_failed}, skipped {osv_skipped}".format(**{k: checks.get(k, 0) for k in (
            "repo_ok", "repo_failed", "repo_skipped", "osv_ok", "osv_failed", "osv_skipped")})
    )
    if problems:
        lines.append("input problems: " + "; ".join(problems[:6]))
    return cap_text(lines)


# ── entry point ──────────────────────────────────────────────────────────────


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="deep-search explore gate")
    p.add_argument("out_dir")
    p.add_argument("iter", type=positive_int)
    p.add_argument("--shortlist", type=positive_int, default=4, help="shortlist size (default 4)")
    p.add_argument("--min-verified", type=positive_int, default=3, help="verified candidates for rule S2 (default 3)")
    p.add_argument("--today", default="", help="YYYY-MM-DD, for tests")
    return p


def main(argv: Optional[list] = None) -> int:
    utf8_stdout()
    args = _parser().parse_args(argv)
    out, n = Path(args.out_dir), args.iter
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    try:
        return _run(out, n, args.shortlist, args.min_verified, today)
    except GateInputError as e:
        print(f"search gate, pass {n}: input error — {e}")
        return 2


def _run(out: Path, n: int, size: int, min_verified: int, today: dt.date) -> int:
    if not out.is_dir():
        raise GateInputError(f"{out} is not a directory")
    if load_json(out / f"lanes-v{n}.json") is None:
        raise GateInputError(f"lanes-v{n}.json is missing")
    problems: list[str] = []
    problem = as_dict(load_json_lenient(out / "problem.json", problems))
    facets = [as_str(f.get("id")) for f in as_list(problem.get("facets")) if isinstance(f, dict) and as_str(f.get("id"))]

    ledger = build_ledger(out, n, problems)
    cands = ledger["candidates"]
    checks = run_checks(out, cands)
    for c in cands.values():
        assess(c, today)
    picked = shortlist(cands, size)

    metrics = pass_metrics(n, ledger, facets)
    prev = as_dict(load_json_lenient(out / f"metrics-v{n - 1}.json", problems)) if n > 1 else None
    stop, rule = evaluate_stop(n, metrics, prev or None, picked, size, min_verified)
    metrics.update({"stop": stop, "rule": rule, "checks": checks, "problems": problems})

    write_json(out / "candidates.json", {"pass": n, "lanes": ledger["lanes"], "candidates": cands})
    write_json(out / "shortlist.json", {
        "pass": n,
        "rule": f"verified before weak, then score; at most {MAX_PER_KIND} per kind; size {size}",
        "candidates": [c["key"] for c in picked],
        "entries": [
            {k: c[k] for k in ("key", "name", "kind", "summary", "score", "verdict", "best_tier", "families",
                               "version_fit", "fix_released", "repo", "package", "maintenance", "advisories",
                               "contradicting_issues", "citable_evidence")}
            for c in picked
        ],
    })
    try:
        digest.render(out)
    except (GateInputError, OSError) as e:
        problems.append(f"documents not rendered: {e}")
    write_json(out / f"metrics-v{n}.json", metrics)
    print(report(n, stop, rule, metrics, cands, picked, checks, problems))
    return 0 if stop else 1


if __name__ == "__main__":
    sys.exit(main())
