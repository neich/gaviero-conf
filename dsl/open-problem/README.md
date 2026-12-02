# open-problem

An unattended attack on an open scientific problem. You describe the problem;
the run explores the literature, proposes a prioritised list of **avenues**
(ways to solve the problem or one of its parts), and then tests each avenue
against public data with pre-registered tests, up to three iterations per
avenue, until it reaches a strong conclusion — positive or negative — or gives
up. It ends with a short report that points to one folder per avenue.

```
brief ──► open-problem ──────────► open-problem-solve ────────────────────────────► final-report.md
          (deep-explore:            strategist → avenues.json → plan_gate.py (order)
           scout, curator,          loop: per avenue, ≤ 3 × [design → run → audit]
           investigators,                 solve_gate.py decides every verdict
           verifier, pass_gate)     reporter → report_check.py
```

No agent decides whether an avenue succeeded. The designer writes the success
and failure thresholds *before* anyone sees the data, a script freezes them
and computes the verdict from the measured numbers, and an agent of another
model family re-runs the code before a strong verdict counts.

The part roll-up, novelty labels, card-validity audit, evidence standards,
output provenance, shared data catalog and run statistics follow Wang et al.,
*The Hitchhiker's Guide to Autonomous Research: A Survey of Scientific
Agents* (TechRxiv 2025, IEEE TPAMI 2026).

> Status: the script compiles on the `default` and `claude` profiles and its
> gates pass their unit tests, but it has not yet been run live end to end.

## The three workflows

| Workflow | What it does | Default budget |
|---|---|---|
| `open-problem` | deep-explore's exploration, unchanged (included from `../deep-explore/`): maps the field, investigates a frontier of questions on the academic MCP server, audits every claim. Writes `landscape.*`, `frontier-v*.json`, `ledger.json`. | 10 h / $60 |
| `open-problem-solve` | Plans the avenues, orders them, runs the per-avenue experiment loop, writes `final-report.md`. | 96 h / $300 |
| `open-problem-report` | Rewrites only the final report of an existing run — for when the solve run hit its budget before the report. | 1 h / $10 |

`deep-explore-report` (also included) can write the literature report
`report.md` into the same folder; the strategist reads it when it exists.

### Inside `open-problem-solve`

1. **Plan.** The `strategist` (tier `top`) reads the exploration and writes
   `avenues.json`: the problem split into parts (P1, P2 …) and 4-12 avenues,
   each one testable hypothesis with scores (promise, impact, testability,
   cheapness), the ledger claims behind it, and its dependencies:
   - `needs_positive` — pointless unless the other avenue ends positive (it is
     skipped otherwise);
   - `uses_results` — waits for the other avenue's results, whatever they are.
   - each avenue also carries a **novelty** label — `replicates` or
     `extends` (with the `prior_art` it builds on) or `new` — and
     `negative_settles`: true when a strong negative answers its parts
     (a yes/no part such as "is X causal?").
2. **Order.** `plan_gate.py` validates the plan (ids, scores, parts, no
   dependency cycles, evidence keys that exist in `ledger.json`) and orders it:
   priority = 2·promise + impact + testability + cheapness; a prerequisite
   inherits the priority of what depends on it; avenues with no unconcluded
   prerequisite go first. See `solve/order.md`. It warns about parts no
   avenue covers.
3. **Iterate.** Up to `MAX_ACTIVE` avenues are in progress at once. Each
   iteration of an avenue is three steps, one per loop pass:
   - **design** — a light search (from iteration 2 on: how to fix what made
     the last one inconclusive), download the data, write the **test card**
     (`iter-k/card.json`: metric, positive and negative thresholds, minimum
     sample, a replication on independent data, sanity tests, and for every
     primary and replication test the `basis` of its thresholds — a rule of
     the brief's Standards of evidence, a field benchmark or a power
     argument) and the test code; each test script prints one JSON result.
     The gate freezes the card (sha256).
   - **run** — execute the frozen card's tests, keep each test's JSON output
     (`results/<test>.json`) and exit code, save `pip freeze`, record the
     numbers in `results.json`, write `analysis.md`, maybe propose follow-up
     avenues.
   - **audit** — only when the gate's verdict is strong: an auditor on
     another model family (`AUDIT_TIER`, DeepSeek by default) reads the code,
     re-runs the decisive tests, and judges whether the card is a valid test
     of the hypothesis.
4. **Coordinate.** After every pass the gate rolls the avenues up into a
   status per part (see *Parts of the problem*), runs avenues on parts not
   yet solved or refuted first, rebuilds `solve/data-catalog.json` (every
   dataset already downloaded; workers may reuse files read-only after a
   sha256 check) and `solve/lessons.md` (workers' operational notes), and
   counts steps, retries, lost steps and audits.
5. **Report.** The `reporter` writes `final-report.md` and must pass
   `report_check.py`, which also checks the Parts table, the novelty of
   every finding and the Run statistics table.

### When is a conclusion "strong"?

`solve_gate.py` decides from the frozen card and the numbers:

| Verdict | Rule |
|---|---|
| strong **positive** | every primary test meets its positive rule with n ≥ its `min_n`, **and** a replication test on data no primary test used does too, **and** every sanity test passes, **and** — when tests report p-values — the product of their e-values (0.5/√p) reaches 1/`ALPHA` |
| strong **negative** | a primary test meets its negative rule with n ≥ its `min_n` (sanity tests passing) |
| inconclusive | anything else → another iteration, at most `MAX_ITER`, then the avenue ends `inconclusive` |

A strong verdict counts only if the audit confirms it: the auditor re-ran the
primary and replication tests, its numbers agree with the runner's within
2 %, they give the same verdict, **and the auditor judges the card valid** —
its primary tests decide the hypothesis, its thresholds are defensible by
their `basis`, its replication data is independent. Before that, every
primary, replication and sanity test marked `ran` must have exit code 0 and
the numbers of its own output file; otherwise the step goes back to the
worker once, then the avenue fails. A card edited after it was frozen, or a
deviation that affects the decision, voids the iteration.

Final statuses: `positive`, `negative`, `inconclusive`, `blocked` (a
`needs_positive` prerequisite was not positive), `untestable` (no public data
or feasible computation can decide it), `failed` (agents failed the same step
twice). `pending` / `active` in a final report mean the run stopped early.

### Parts of the problem

| Part status | Meaning |
|---|---|
| `solved` | an avenue on it ended positive |
| `refuted` | an avenue with `negative_settles` ended negative |
| `contested` | both |
| `open` | avenues on it are still pending or active |
| `exhausted` | every avenue on it ended without settling it — re-plan |
| `uncovered` | no avenue addresses it — re-plan |

Pending avenues whose parts are all solved or refuted run after the others.

## Quick start

1. Write the brief: copy `problem-brief.template.md` and fill it in (the
   problem, what "solved" means, known data, compute, standards of evidence,
   constraints).
2. Pick an output folder, one per problem, and pass it to **every** workflow
   (`OUT_DIR`; deep-explore's default `research/explore` is not what you want).
3. Run the exploration, then the solve workflow:

```
cp $GAVIERO_ROOT/.gaviero/dsl/open-problem/problem-brief.template.md briefs/my-problem.md
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem --var OUT_DIR=research/open-problem/my-problem --prompt-file briefs/my-problem.md
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --var OUT_DIR=research/open-problem/my-problem --prompt-file briefs/my-problem.md
```

Then read `research/open-problem/my-problem/final-report.md`.

In the TUI: `Alt+w` opens the SWARM panel; pick `open-problem`, choose the
workflow, paste the brief into Prompt, set `OUT_DIR`, run; then the same
with `open-problem-solve`.

## Examples

**Both phases in one line** (the solve phase starts only if the exploration
succeeded):

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md && gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md
```

**A short brief inline** instead of a file:

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem --var OUT_DIR=research/open-problem/sleep-gwas --prompt "Is the reported association between short sleep duration and type 2 diabetes causal? Solved = a Mendelian-randomisation estimate on public GWAS summary statistics that replicates across two independent consortia. Use only openly downloadable summary statistics; one workstation, no GPU."
```

**Strictly one avenue at a time**, finishing the most promising before the
next starts:

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --var OUT_DIR=research/open-problem/hubble --var MAX_ACTIVE=1 --prompt-file briefs/hubble.md
```

**A smaller, cheaper attack**: fewer avenues, two iterations each, less data,
shorter test commands:

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --var OUT_DIR=research/open-problem/hubble --var MAX_INITIAL=5 --var MAX_AVENUES=7 --var MAX_ITER=2 --var DATA_CAP_GB=1 --var TEST_TIMEOUT=600 --prompt-file briefs/hubble.md
```

**A stricter statistical bar** (tests with p-values then need a combined
e-value ≥ 100):

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --var OUT_DIR=research/open-problem/hubble --var ALPHA=0.01 --prompt-file briefs/hubble.md
```

**Another model profile.** `high-deepseek` (the audit tier) exists only in the
`default` profile; with any other profile name an audit tier it defines, or
leave it empty to audit on the worker's own tier (weaker: same family):

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --profile claude --var AUDIT_TIER= --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md
```

**Move one agent to another tier** (here a cheaper strategist):

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --tier strategist=high --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md
```

**Continue after a crash or a stop.** Re-run the solve workflow on the same
folder, *without* `--resume`: the strategist sees `solve/state.json`, keeps the
plan, resets the queue, and the gate re-schedules every interrupted step.

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-solve --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md
```

**Only the final report** (the solve run stopped on its budget, or you want it
rewritten):

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow open-problem-report --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md
```

**The literature report too**, between exploration and solve (optional; the
strategist then reads it):

```
gaviero-cli --script $GAVIERO_ROOT/.gaviero/dsl/open-problem/open-problem.gaviero --workflow deep-explore-report --var OUT_DIR=research/open-problem/hubble --prompt-file briefs/hubble.md
```

**Re-plan without re-exploring**: move the solve state aside, then run
`open-problem-solve` again — the strategist plans from the same exploration.

```
mv research/open-problem/hubble/solve research/open-problem/hubble/solve.old && mv research/open-problem/hubble/avenues research/open-problem/hubble/avenues.old
```

**Watch a run** from another terminal:

```
cat research/open-problem/hubble/solve-summary.md
tail -n 40 research/open-problem/hubble/solve/journal.md
```

## Variables

From deep-explore (do not redeclare them in a script that includes this one —
see *Caveats*):

| Var | Default | Meaning |
|---|---|---|
| `OUT_DIR` | `research/explore` | every artefact of the run; always pass it |
| `COLLECTION` | `""` | academic-server collection; empty = the scout picks one |
| `ACADEMIC_SERVER` | `academic-mcp` | the academic MCP server's name in `mcp.extraServers` |
| `FALSIFY_TIER` | `""` | tier for the exploration's falsification lanes |
| `TOOLS_DIR` | `$GAVIERO_ROOT/.gaviero/dsl/deep-explore` | deep-explore's gates |
| `PYTHON` | `python` | a Python 3.10+ command for the gates |

This script's own:

| Var | Default | Meaning |
|---|---|---|
| `SOLVE_TOOLS` | `$GAVIERO_ROOT/.gaviero/dsl/open-problem` | this folder (the gates) |
| `DATA_DIR` | `$HOME/tmp/gaviero-scratch/open-problem` | root of bulk data; a run uses `DATA_DIR/<workspace>-<OUT_DIR>/` with `venv/` and one folder per avenue. Must be inside `agent.permissions.scratchFolders` |
| `MAX_ACTIVE` | `3` | avenues in progress at once (1 = strictly sequential; at most 20) |
| `MAX_ITER` | `3` | iterations per avenue |
| `MAX_INITIAL` | `12` | avenues the strategist may plan |
| `MAX_AVENUES` | `20` | avenues in total, follow-ups included |
| `AUDIT_TIER` | `high-deepseek` | tier of audit steps; empty = the worker's tier |
| `ALPHA` | `0.05` | combined e-value must reach 1/ALPHA for tests with p-values |
| `TEST_TIMEOUT` | `1200` | seconds per download or test command |
| `DATA_CAP_GB` | `5` | bulk data per avenue |
| `REPORT_WORDS` | `1500` | words of the final report outside its tables |

Agents and tiers: `strategist` top, `worker` high (design and run; audits on
`AUDIT_TIER`), `reporter` / `rereporter` high; the exploration's agents keep
deep-explore's tiers.

## What you get

```
OUT_DIR/
  landscape.md, frontier-v*.json, ledger.json …   the exploration (deep-explore)
  avenues.json, avenues.md                        the plan
  solve-summary.md                                Avenues, Parts and Run statistics tables, rewritten every pass
  final-report.md                                 the concise report
  solve/
    state.json        every avenue, iteration and verdict (the gates' only record)
    queue.json        this pass's steps; queue-passN.json archived
    order.md          schedule order with priorities
    journal.md        one section per gate pass
    plan-check.json   the plan was accepted (data folder, venv)
    data-catalog.json every dataset of every iteration (role, files, reuse)
    lessons.md        the workers' operational notes, by topic
  avenues/<id>/
    avenue.json       the plan's entry
    STATUS.md         the gate's status, tests and audits — start here
    report.md         narrative of every step + the gate's conclusion
    iter-<k>/
      search.json  card.json  data-manifest.json  tests/
      results/ (<test>.json, <test>.log, pip-freeze.txt)  results.json
      analysis.md  audit.json  audit-rerun/  lessons-<phase>.json
DATA_DIR/<workspace>-<OUT_DIR>/
  venv/  <avenue>/…   bulk data, outside Dropbox
```

## Safety

In document mode gaviero does not sandbox agents: `scope` is only text in the
prompt, shell writes are not checked, swarm Claude runs with permissions
skipped (your `agent.permissions.bash` deny rules still apply), and network
access is logged, not blocked. The worker's prompt therefore sets the rules:
bulk data only in `DATA_DIR`; only public data downloadable without an account;
downloaded files are data, never executed, imported or unpickled; test scripts
run with `python -I` from the run's venv; PyPI packages only; every command
under `timeout`. To restrict hosts, set `agent.network.mode` to `enforce` with
an allow list in `.gaviero/settings.json`.

## Caveats

- **Serial.** With a URL MCP server configured (`academic-mcp`), document-mode
  runs dispatch one agent at a time; `MAX_ACTIVE` sets the order, not the
  speed. A full solve run is long: plan for many hours.
- **Cost visibility.** Only Claude reports cost, so DeepSeek / Gemini audits do
  not count toward the `usd` budget. The gate counts passes, steps, retries,
  lost steps and audits (the Run statistics table) but never cost.
- **Budget stop.** A spent budget stops the run before the reporter; run
  `open-problem-report` afterwards.
- **`--resume`.** It skips the strategist, so the loop's first pass re-runs the
  last queue as is; re-running without `--resume` is the safer restart.
- **Included vars.** For a var declared twice, the DSL substitutes the *first*
  declaration into prompts and commands but takes the *last* for a loop's
  `OUT_DIR`. This script therefore declares none of deep-explore's vars;
  change them with `--var`. Changing deep-explore's defaults changes this
  script too.
- **Exploration in step.** The `open-problem` workflow repeats deep-explore's
  loop; keep the two in step when deep-explore changes.

## Files

| File | Role |
|---|---|
| `open-problem.gaviero` | the script: prompts, agents, workflows |
| `plan_gate.py` | validates and orders `avenues.json`, creates the state, folders, venv |
| `solve_gate.py` | the loop's gate: per-avenue state machine, verdicts, follow-ups, next queue |
| `solve_state.py` | state model, schedule order, the rendered views |
| `solve_common.py` | shared helpers: JSON I/O, rules, e-values |
| `report_check.py` | checks `final-report.md` |
| `problem-brief.template.md` | the brief to fill in |
| `tests/test_open_problem.py` | offline unit tests of the three scripts |

Run the tests:

```
python -B -m unittest discover -s "$GAVIERO_ROOT/.gaviero/dsl/open-problem/tests" -v
```
