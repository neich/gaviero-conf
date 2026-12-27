#!/usr/bin/env python3
"""See a skill as gaviero puts it in the prompt, and compare versions of a skill on a real task.

  skill_check.py render <SKILL.md> [message]
      Print the rendered skill. Warns on stderr about every $NAME that gaviero erases.
  skill_check.py run <out-dir> --task FILE --arm NAME=SKILL.md [--arm NAME=SKILL.md ...]
      Run the task with each arm, --runs times, through `claude -p`. `--arm none=` runs it with no skill.
      Uses your Claude account. Writes <arm>-<n>.events.txt (one line per event) and the raw traces.
  skill_check.py count <out-dir> [<out-dir> ...] --check 'LABEL=REGEX' [--check ...]
      Per arm, in how many runs a line of the events matches. Free: reads the saved files only.

Exit 0 when done, 1 on bad input or when a run gave no result."""
import argparse, concurrent.futures, filecmp, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

TOKEN = re.compile(r"(\\*)\$(?:ARGUMENTS\[\s*([0-9]+)\s*\]|(ARGUMENTS)|([0-9]+)|([A-Za-z_][A-Za-z0-9_-]*))?")
READ_ONLY = ("<read_only_folders>\nThese folders are outside the workspace and available for reading only. "
             "Read and search them when they help; never create, edit, move or delete files in them, and do not "
             "run commands that write there.\n{}\n</read_only_folders>")


def substitute(body, args, raw, names=()):
    """Port of gaviero's skills/template.rs. Returns (text, erased names)."""
    erased, bare = [], False

    def token(m):
        nonlocal bare
        slashes, bracket, whole, digit, name = m.groups()
        if len(slashes) % 2:
            return slashes[:-1] + m.group(0)[len(slashes):]
        if whole:
            bare = True
            return slashes + raw
        if name in names:
            digit = names.index(name)
        elif name:
            erased.append(name)
            return slashes
        index = bracket if bracket is not None else digit
        if index is None:
            return slashes + "$"
        return slashes + (args[int(index)] if int(index) < len(args) else "")

    text = TOKEN.sub(token, body)
    return text + (f"\nARGUMENTS: {raw}" if args and not bare else ""), erased


def split_frontmatter(text):
    m = re.match(r"\ufeff?[\r\n]*---\r?\n(.*?)\n---\n?", text, re.S)
    return (m.group(1), text[m.end():]) if m else ("", text)


def render(skill_md, message):
    """The prompt for `$skill message`: the first line is the arguments, the rest stays the user's text."""
    path = Path(skill_md).resolve()
    head, body = split_frontmatter(read(path))
    declared = re.search(r"^arguments:(.*)$", head, re.M | re.I)
    names = re.findall(r"[\w-]+", declared.group(1)) if declared else []
    if declared and not names:
        sys.exit(f"{path}: write `arguments` on one line, [a, b]; this script reads no other form")
    first, _, rest = message.partition("\n")
    text, erased = substitute(body, first.split(), first.strip(), names)
    folder = path.parent
    extra = any(p.name.lower() != "skill.md" for p in folder.iterdir())
    base = f"Base directory for this skill: {folder}\n\n" if extra else ""
    block = f'<skill name="{folder.name}">\n{base}{text}\n</skill>'
    return "\n\n".join(p for p in (rest.strip(), block) if p), sorted(set(erased)), folder if extra else None


def read(path):
    return Path(path).read_text(encoding="utf-8")


def write(path, text):
    Path(path).write_text(text, encoding="utf-8")


def changed_files(before, after):
    files = lambda root: {p.relative_to(root) for p in root.rglob("*") if p.is_file()} if root else set()
    old, new = files(before), files(after)
    for rel in sorted(old | new):
        if rel.parts[0] == ".git":
            continue
        if rel not in old:
            yield f"FILE new {rel}"
        elif rel not in new:
            yield f"FILE deleted {rel}"
        elif not filecmp.cmp(before / rel, after / rel, shallow=False):
            yield f"FILE changed {rel}"


def events(trace):
    """One line per event: SAID <text>, TOOL <name> <ok|error|unanswered> <input>, END <how>."""
    messages = []
    for line in trace.splitlines():
        try:
            messages.append(json.loads(line))
        except ValueError:
            continue
    blocks = [b for m in messages if m.get("type") in ("assistant", "user")
              for b in (m["message"]["content"] if isinstance(m["message"]["content"], list) else [])]
    answers = {b["tool_use_id"]: "error" if b.get("is_error") else "ok" for b in blocks if b["type"] == "tool_result"}
    out = []
    for b in blocks:
        if b["type"] == "text":
            out.append("SAID " + " ".join(b["text"].split()))
        elif b["type"] == "tool_use":
            given = json.dumps(b["input"], ensure_ascii=False)
            out.append(f"TOOL {b['name']} {answers.get(b['id'], 'unanswered')} {given}")
    end = next((m for m in messages if m.get("type") == "result"), None)
    how = "no-result" if end is None else "error" if end.get("is_error") else end["subtype"]
    return out, how, (end or {}).get("total_cost_usd") or 0


def one_run(opt, label, prompt, folder, work):
    if opt.fixture:
        shutil.copytree(opt.fixture, work, symlinks=True)
    else:
        work.mkdir(parents=True)
    reads = [str(Path(r).resolve()) for r in opt.read]
    cmd = [shutil.which("claude") or "claude", "-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence",
           "--model", opt.model, "--max-budget-usd", str(opt.budget), "--setting-sources", "project",
           "--strict-mcp-config", "--permission-mode", "dontAsk", "--tools", opt.tools]
    if opt.effort:
        cmd += ["--effort", opt.effort]
    if reads:
        cmd += ["--append-system-prompt", READ_ONLY.format("\n".join(f"- {r}" for r in reads))]
    for d in reads + ([str(folder)] if folder else []):
        cmd += ["--add-dir", d]
    cmd += ["--allowedTools", "Edit(/**)", *opt.allow]  # "/" is the working directory here; this rule covers Write too
    # The session this script may be running in must not leak into the test.
    keep = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "GAVIERO_ROOT")
    env = {k: v for k, v in os.environ.items() if k in keep or not k.startswith(("CLAUDE", "GAVIERO_"))}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    try:
        p = subprocess.run(cmd, input=prompt, cwd=work, env=env, capture_output=True, encoding="utf-8",
                           errors="replace", timeout=opt.timeout)
        trace, err, late = p.stdout, p.stderr, False
    except subprocess.TimeoutExpired as e:
        partial = e.stdout or ""
        trace = partial if isinstance(partial, str) else partial.decode("utf-8", "replace")
        err, late = "timed out", True
    lines, how, cost = events(trace)
    lines += changed_files(Path(opt.fixture) if opt.fixture else None, work)
    lines.append(f"END {'timeout' if late else how} cost_usd={cost:.3f}")
    write(opt.out / f"{label}.trace.jsonl", trace)
    write(opt.out / f"{label}.events.txt", "\n".join(lines) + "\n")
    if err.strip():
        write(opt.out / f"{label}.stderr.txt", err)
    print(label, lines[-1], flush=True)
    return lines[-1].startswith("END success")


def run(opt):
    opt.out = Path(opt.out).resolve()
    if opt.out.exists() and any(opt.out.iterdir()):
        sys.exit(f"{opt.out} is not empty: use a new folder")
    task = read(opt.task).strip()
    arms = {}
    for arm in opt.arm:
        name, _, path = arm.partition("=")
        if not re.fullmatch(r"\w+", name) or name in arms:
            sys.exit(f"bad or repeated arm name: {name!r}")
        prompt, erased, folder = render(path, task) if path else (task, [], None)
        if erased:
            print(f"warning: {name}: gaviero erases {', '.join('$' + e for e in erased)}", file=sys.stderr)
        arms[name] = (prompt, folder)
    opt.out.mkdir(parents=True, exist_ok=True)
    for name, (prompt, _) in arms.items():
        write(opt.out / f"{name}.prompt.md", prompt)
    version = subprocess.run([shutil.which("claude") or "claude", "--version"], capture_output=True, text=True).stdout.strip()
    setup = {k: v for k, v in vars(opt).items() if k not in ("out", "go")}
    hashes = {n: hashlib.sha256(p.encode()).hexdigest() for n, (p, _) in arms.items()}
    write(opt.out / "setup.json", json.dumps({**setup, "claude": version, "prompt_sha256": hashes}, indent=1))
    # Arms alternate, and the work folders carry numbers, so the agent cannot see which arm it is.
    jobs = [(f"{a}-{n}", *arms[a]) for n in range(1, opt.runs + 1) for a in arms]
    with concurrent.futures.ThreadPoolExecutor(opt.jobs) as pool:
        done = list(pool.map(lambda j: one_run(opt, *j[1], opt.out / "work" / f"{j[0]:02}"), enumerate(jobs, 1)))
    return all(done)


def count(opt):
    checks = [c.partition("=")[::2] for c in opt.check]
    arms, lost = {}, []
    for out in opt.out:
        found = sorted(Path(out).glob("*.events.txt"))
        if not found:
            sys.exit(f"{out}: no *.events.txt")
        for f in found:
            text = read(f)
            end = text.splitlines()[-1]
            runs = arms.setdefault(f.name.split("-")[0], [])
            if end.startswith("END success"):
                runs.append(text)
            else:
                lost.append(f"{f}: {end}")
    width = max([len(l) for l, _ in checks] + [5])
    print(" " * width, *(f"{a:>8}" for a in arms))
    for label, regex in checks:
        hits = [f"{sum(bool(re.search(regex, t, re.M)) for t in runs)}/{len(runs)}" for runs in arms.values()]
        print(f"{label:<{width}}", *(f"{h:>8}" for h in hits))
    for l in lost:
        print("no result, left out:", l)
    return not lost


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(required=True)
    p = sub.add_parser("render")
    p.add_argument("skill")
    p.add_argument("message", nargs="?", default="")
    p.set_defaults(go=None)
    p = sub.add_parser("run")
    p.add_argument("out")
    p.add_argument("--task", required=True, help="file with the message a user would type after $skill")
    p.add_argument("--arm", action="append", required=True)
    p.add_argument("--fixture", help="folder copied afresh for every run; the agent's working directory")
    p.add_argument("--read", action="append", default=[], help="extra read-only folder, announced as gaviero does")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--jobs", type=int, default=3, help="runs at the same time")
    p.add_argument("--model", default="opus")
    p.add_argument("--effort")
    p.add_argument("--tools", default="Read,Grep,Glob,Edit,Write,Bash")
    p.add_argument("--allow", action="append", default=[], help="extra permission rule, e.g. 'Bash(python3 *)'")
    p.add_argument("--budget", type=float, default=1.0, help="cost cap per run, in USD")
    p.add_argument("--timeout", type=int, default=900, help="seconds per run")
    p.set_defaults(go=run)
    p = sub.add_parser("count")
    p.add_argument("out", nargs="+")
    p.add_argument("--check", action="append", required=True)
    p.set_defaults(go=count)
    opt = ap.parse_args()
    if opt.go:
        sys.exit(0 if opt.go(opt) else 1)
    text, erased, _ = render(opt.skill, opt.message)
    print(text)
    for name in erased:
        print(f"warning: gaviero erases ${name}; write ${{{name}}}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (OSError, re.error) as e:
        sys.exit(f"{type(e).__name__}: {e}")
