"""Shared helpers for the deep-search gates (search_gate.py, tally.py).

Standard library only; Python 3.10 or newer.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
REPO_RE = re.compile(r"^[a-z0-9_.-]+/[a-z0-9_.-]+$")
FEEDBACK_CHARS = 3500  # the runtime keeps 4000 characters of gate output


class GateInputError(Exception):
    """An input file is present but unusable; the gate exits 2."""


def as_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""


def as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value.strip()))
        except ValueError:
            return default
    return default


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def load_json(path: Path) -> Any:
    """Parsed JSON, or None when the file is missing. Raises on bad JSON."""
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise GateInputError(f"{path.name}: not valid JSON ({e})") from e


def load_json_lenient(path: Path, problems: list[str]) -> Any:
    """Like load_json, but a bad file is logged in `problems` and read as None."""
    try:
        return load_json(path)
    except GateInputError as e:
        problems.append(str(e))
        return None


def write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def slug(value: Any) -> str:
    s = as_str(value).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:80]


def norm_repo(value: Any) -> str:
    """`owner/name` in lower case, from a slug or a github.com URL; '' otherwise."""
    s = as_str(value).lower()
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    s = s.split("#", 1)[0].split("?", 1)[0].strip("/")
    parts = s.split("/")
    if len(parts) >= 2:
        s = f"{parts[0]}/{parts[1]}"
    if s.endswith(".git"):
        s = s[:-4]
    return s if REPO_RE.match(s) else ""


def norm_url(value: Any) -> str:
    s = as_str(value)
    if not s.startswith(("http://", "https://")):
        return ""
    return s.rstrip("/")


def cap_text(lines: list[str], limit: int = FEEDBACK_CHARS) -> str:
    out: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > limit:
            out.append("… (report truncated)")
            break
        out.append(line)
        used += len(line) + 1
    return "\n".join(out)


def utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise ValueError(f"expected a positive integer, got {value}")
    return n


def offline() -> bool:
    return os.environ.get("DEEP_SEARCH_OFFLINE", "") not in ("", "0", "false", "no")


def optional_float(value: Optional[str], default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default
