"""Shared helpers for open-problem's scripts: plan_gate.py, solve_gate.py and
report_check.py.

Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
FEEDBACK_CHARS = 3500  # the runtime keeps 4000 bytes of gate output

TERMINAL = ("positive", "negative", "inconclusive", "blocked", "untestable", "failed")
STATUSES = ("pending", "active") + TERMINAL
PHASES = ("design", "run", "audit")
DEP_KINDS = ("needs_positive", "uses_results")
SCORE_KEYS = ("promise", "impact", "testability", "cheapness")
NOVELTY = ("replicates", "extends", "new")
UNASSESSED = "unassessed"
PART_STATUSES = ("solved", "refuted", "contested", "open", "exhausted", "uncovered")
SETTLED_PARTS = ("solved", "refuted")
LESSON_TOPICS = ("data-access", "environment", "tooling", "method")
MAX_LESSONS = 5  # entries read per lessons file
TEST_KINDS = ("primary", "replication", "secondary", "sanity")
DECISIVE_KINDS = ("primary", "replication", "sanity")  # tests whose numbers the verdict reads
OPS = (">=", ">", "<=", "<", "==", "between", "outside")
KAPPA = 0.5  # p-to-e calibrator e = KAPPA * p ** (KAPPA - 1)
REL_TOL = 0.02  # an auditor's recomputed number may differ by 2 %
ABS_TOL = 1e-9
FOR_MAX = 20  # `parallel max` of the solve loop's `for`
STAT_KEYS = ("steps", "retries", "lost_steps", "audits_confirmed", "audits_not_confirmed")
STAT_LABELS = {
    "steps": "Steps checked",
    "retries": "Retries",
    "lost_steps": "Lost steps",
    "audits_confirmed": "Audits confirmed",
    "audits_not_confirmed": "Audits not confirmed",
}


class GateInputError(Exception):
    """A file the script owns or needs is unusable."""


# ── coercion ─────────────────────────────────────────────────────────────────


def as_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return ""


def as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def as_number(value: Any) -> Optional[float]:
    """A finite number, or None. Booleans count as 0/1 (a test may measure a flag)."""
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def str_list(value: Any) -> list[str]:
    return [as_str(v) for v in as_list(value) if as_str(v)]


def clamp_score(value: Any) -> int:
    return max(0, min(3, as_int(value)))


def priority_of(scores: Any) -> int:
    s = as_dict(scores)
    return (
        2 * clamp_score(s.get("promise"))
        + clamp_score(s.get("impact"))
        + clamp_score(s.get("testability"))
        + clamp_score(s.get("cheapness"))
    )


# ── files ────────────────────────────────────────────────────────────────────


def load_json(path: Path) -> Any:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise GateInputError(f"{path} is missing")
    except OSError as exc:
        raise GateInputError(f"{path} cannot be read: {exc}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise GateInputError(f"{path} is not valid JSON: {exc}")


def try_json(path: Path) -> tuple[Any, Optional[str]]:
    """(value, None) or (None, problem). A missing file is a problem too."""
    try:
        return load_json(path), None
    except GateInputError as exc:
        return None, str(exc)


def write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def append_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def expand_path(text: str) -> str:
    return os.path.expanduser(os.path.expandvars(text))


def slug(text: str, limit: int = 60) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return cleaned[:limit].strip("-") or "run"


# ── rules and statistics ─────────────────────────────────────────────────────


def rule_problem(rule: Any, where: str) -> Optional[str]:
    """None when `rule` is a valid {"op", "value"} decision rule."""
    if not isinstance(rule, dict):
        return f"{where} must be an object {{\"op\": …, \"value\": …}}"
    op = as_str(rule.get("op"))
    if op not in OPS:
        return f"{where}.op must be one of {', '.join(OPS)} (got {op!r})"
    value = rule.get("value")
    if op in ("between", "outside"):
        bounds = as_list(value)
        if len(bounds) != 2 or any(as_number(b) is None for b in bounds):
            return f"{where}.value must be [low, high] for {op}"
        if as_number(bounds[0]) > as_number(bounds[1]):
            return f"{where}.value must be [low, high] with low <= high"
    elif as_number(value) is None:
        return f"{where}.value must be a number for {op}"
    return None


def rule_met(rule: Any, observed: Optional[float]) -> bool:
    if observed is None or rule_problem(rule, "rule") is not None:
        return False
    op = rule["op"]
    if op in ("between", "outside"):
        low, high = (as_number(b) for b in rule["value"])
        inside = low <= observed <= high
        return inside if op == "between" else not inside
    value = as_number(rule["value"])
    if op == ">=":
        return observed >= value
    if op == ">":
        return observed > value
    if op == "<=":
        return observed <= value
    if op == "<":
        return observed < value
    return abs(observed - value) <= ABS_TOL  # "=="


def rule_text(rule: Any) -> str:
    if rule_problem(rule, "rule") is not None:
        return "—"
    op = rule["op"]
    if op in ("between", "outside"):
        low, high = rule["value"]
        return f"{op} [{fmt_num(as_number(low))}, {fmt_num(as_number(high))}]"
    return f"{op} {fmt_num(as_number(rule['value']))}"


def e_value(p_value: float) -> float:
    """Calibrate a p-value into an e-value (Vovk–Wang; Popper, arXiv 2502.09858)."""
    p = min(1.0, max(1e-300, p_value))
    return KAPPA * p ** (KAPPA - 1)


def close_enough(a: Optional[float], b: Optional[float]) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= max(ABS_TOL, REL_TOL * max(abs(a), abs(b)))


def fmt_num(value: Optional[float]) -> str:
    if value is None:
        return "—"
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.4g}"


# ── text ─────────────────────────────────────────────────────────────────────


def norm_title(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm_title(a), norm_title(b)).ratio()


def one_line(text: str, limit: int = 160) -> str:
    flat = " ".join(as_str(text).split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def md_cell(text: str) -> str:
    return one_line(text, 120).replace("|", "\\|")


def cap_text(lines: list[str], limit: int = FEEDBACK_CHARS) -> str:
    text = "\n".join(lines)
    if len(text) <= limit:
        return text
    return text[: limit - 40].rstrip() + "\n[… report truncated; see solve/journal.md]"


def utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
