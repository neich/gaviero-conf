---
name: "gated-plan"
description: "Use instead of implementation-plan for any plan an AI agent will execute unattended: questions the user first, then writes a versioned plan (plans/<plan-slug>/<plan-slug>-v<N>.md) with independent-agent gates, run by /execute-plan."
---

# Gated plans for unattended AI execution

The user's prompt gives the goal. Produce a plan a frontier AI model can execute start to finish without a human, verified by independent agents. Code is the main case; the same rules apply to research, docs, or data work. The "Plan conventions" section at the end defines paths, the output folder, scratch, decision entries, statuses, hard blocks, gates and git.

**Simplest first.** Plan the smallest change that meets the goal. Reuse existing code, patterns and tools; add no new dependencies, abstractions, config or files unless the goal needs them. Use the fewest milestones and steps that keep every step verifiable.

## 1. Resolve every doubt before writing

- Interview the user about anything you cannot verify yourself, relentlessly, until you share an understanding of every decision the plan needs. Ask as many questions as needed.
- Walk the design tree: settle the root decisions first, then the decisions that depend on them, one branch at a time. Batch questions only when their answers are independent of each other; later questions build on earlier answers.
- Each question carries your recommended answer.
- If the codebase or the tools under "Verification resources" can answer a question, explore instead of asking.
- Keep every question that came up, with the options considered and the answer, for the decision record (`Decided by: user`). When verification settles a choice that had real alternatives without asking, record it too (`Decided by: evidence`).
- Do not draft the plan until every branch is resolved. Then summarise the decisions in a few lines and have the user confirm the summary. An unresolved doubt in the plan becomes a guess during execution.
- Verify facts before they enter the plan: read the repo for paths, signatures, conventions; check installed versions/docs for APIs. Anything you can't verify becomes a question, not an assumption.

### Verification resources

Verify with tools before asking the user: every fact checked is one question fewer. Use only tools that are actually in your tool list, and never assume one exists.

- **Repo:** gaviero `repo_outline` and `node_doc` for structure and signatures; `symbol_refs` for callers and callees; `blast_radius` for what a change affects and which tests cover it. Use them to write non-goals and to pick the commands for self-checks. Use `memory_search` for earlier decisions and gotchas, and treat its results as leads to confirm in the code.
- **Libraries:** find the installed version in the lockfile or manifest. Then read the API at that version: context7 (`resolve-library-id`, then `query-docs`), or the installed source (`node_modules`, site-packages, `~/.cargo/registry`, vendored code). Never pin a version or an API from memory.
- **Known issues:** WebSearch and WebFetch for deprecations, breaking changes and open bugs in the pinned versions (changelogs, release notes, issue trackers). A claim counts only if you opened the page; a search snippet is a lead. Never put secrets or private code in a search query.
- **Large repos:** before drafting, you may launch read-only explorer subagents in parallel, one per area, to gather facts. This is plan authoring; the no-parallel-agents rule applies to execution only. Open each fact an explorer reports yourself before it enters the plan.
- **Literature:** if a milestone depends on what published research says, run `/deep-research` first and have the plan cite its report. Take exact values from the report's `## Implementation notes`, and check its `.evidence.md` file for details the report summarised. Turn the report's "Decisions left open" into questions for the user. Don't research the literature inside this skill.
- **Gate evaluators:** gates default to fresh agents (`Gates: fresh agent`). If your tool list has no agent tool, or the user says the executing session won't have one, ask whether self-evaluated gates are acceptable, recommending no, and record the answer in the plan's `Gates:` line.

The verification is done when every path, identifier, version and API in the plan was read in this session; everything else is a question for the user.

## 2. Write for the AI executor

It runs in a fresh session with no memory of this conversation.

Cut: time estimates, effort sizing, motivation, tutorials, "familiarize yourself" steps.

State exactly:
- File paths, identifiers, signatures, types, config keys.
- Existing files to use as style reference and what to copy from them.
- Library names with pinned versions and the real API to use.
- Step order by dependency.
- Non-goals: what not to touch or refactor.

Each step is self-contained: repeat identifiers rather than "the function from earlier". If a step can't be written concretely, a decision is still open: go back to section 1.

The execution model is the Plan conventions' "Execution and git": state it in every plan's `## Constraints and non-goals`.

## 3. Verification and gates

- **Every step** has a self-check the executor runs: command + expected result, test that must pass, or concrete observable.
- **Each milestone and the end** have an independent gate (Plan conventions, "Independent gates"):
  - The evaluator works on the same working directory (no worktree), runs while the executor waits, and does not modify files.
  - The gate lists mechanical pass criteria; the evaluator re-runs the checks itself and returns PASS/FAIL with evidence per criterion.
  - Write criteria the evaluator can decide without judgment calls or asking anyone.
- **On FAIL**: the executor fixes and re-submits, up to the gate's `Max retries` (default 2). Still failing: a failure report in `log.md` (criterion, evidence, attempts), `Status: Failed at <gate>`, no further milestones.
- **On PASS**: a checkpoint in `log.md` (Plan conventions, "Checkpoints") so a fresh session can resume from it. No git commit, tag or snapshot.

## 4. Output

Write the plan to `<root>/plans/<plan-slug>/<plan-slug>-v<N>.md` and its decision record to `<root>/plans/<plan-slug>/<plan-slug>-v<N>/decisions.md` (Plan conventions). Tell the user both paths, and that `/execute-plan <plan path>` runs the plan.

The plan uses this shape:

```markdown
# <Goal>

Written by: gated-plan
Gates: <fresh agent | self-evaluated (accepted by the user on <date>)>
Output: plans/<plan-slug>/<plan-slug>-v<N>/
Request (verbatim): "<the user's words, with any earlier message they refer to; if long, save them as `request.md` in the output folder and give the path>"

## Executor instructions
Run with `/execute-plan <this file's path>`. Run the steps in order, one at a time, in the current working directory, and run each self-check. At each gate, evaluate as the `Gates:` line says and wait for the result; never skip a gate. Log in the output folder, never in this file. Everything else follows execute-plan and its Plan conventions.

## Context
Files to read first, current state, verified facts with `path:line` or command output.
Working tree at planning time: <`git status --short --untracked-files=all` output, "clean", or "not a git repo">

## Decisions
- D1: <choice the steps rely on> (options and reasons in `decisions.md`)

## Constraints and non-goals
Sequential execution in the current working directory; no parallel agents, no worktrees, no git write actions (the user branches, commits and pushes); read-only git is fine. Not touched: <paths and areas>.

## Milestone 1: <name>
### Step 1.1: <imperative title>
Files: <paths>
Change: <exactly what>
Self-check: <command / test / observable>

### Gate M1
Pass criteria:
- [ ] <mechanical criterion + how to check>
Max retries: <n, default 2>

## Milestone 2: ...

## Final gate
Pass criteria:
- [ ] Request covered: list the requirements in `Request (verbatim)` before reading the steps, then show that each is met, unless the user dropped or changed it (a `Decided by: user` entry in `decisions.md`)
- [ ] <criteria for the goal as a whole>
- [ ] Full build/test of the touched code: <command>
- [ ] Only planned files changed (git repos): every path in `git status --short --untracked-files=all` is in some step's `Files:`, under `plans/<plan-slug>/`, or listed under "Working tree at planning time"
Max retries: <n, default 2>
```

With one milestone, its gate is the final gate: leave out `### Gate M1`.

<!-- plan-conventions v2: keep identical in gated-plan, gated-plan-strict, gated-run, gated-batch, light-plan and execute-plan; change all six together. -->
## Plan conventions

Shared by gated-plan, gated-plan-strict, gated-run, gated-batch, light-plan and execute-plan. The rest of each skill adds to these rules and says so where it departs from them.

**Root.** `<root>` is the top folder of the git repository the work happens in; outside a git repository, the working directory.

**Plan file.** Every plan is `<root>/plans/<plan-slug>/<plan-slug>-v<N>.md`. `<plan-slug>` is short kebab-case (lowercase letters, digits, hyphens), or the user's name for the plan; the folder and the file share it. If the folder exists for a different goal, pick another slug; never write into another plan's folder. A new plan is `-v1`. A plan may be edited in place until its execution starts, that is, while its output folder's `log.md` is missing or still says `Status: Not started`. After that, any change is the next version beside it (the highest `N` in the folder, compared as a number, plus 1), starting with `Supersedes: <plan-slug>-v<N>.md` and a one-line summary of the change. Never overwrite or delete a version that has run, and never edit a plan file while it runs.

**Output folder.** Every document a plan version produces goes in `<root>/plans/<plan-slug>/<plan-slug>-v<N>/`:
- `log.md`: the `Status:` line at the top, then one entry per event, in order: start and resume dates, one line per step with its self-check result, deviation pointers, gate verdicts, checkpoints, failure and stop reports.
- `decisions.md` (gated-batch: one `T<k>-decisions.md` per task): every question that came up, as decision entries.
- `gates/<gate-file>-<attempt>.md`: each gate or independent check report, verbatim. `<gate-file>` is the gate's heading in lowercase with hyphens (`gate-m1`, `final-gate`, `check-m1`, `final-check`); attempts are numbered on, never reused, even after a fresh retry budget: e.g. `gates/gate-m1-1.md`, `gates/final-gate-3.md`.
- `report.md`: the final report, the same one given in chat.
- `plan-review.md` (gated-plan-strict): the plan review reports.
- Any other document the plan produces that has no destination of its own.

Deliverables the plan gives a destination (code, docs, data) go there. A new version's folder stands alone: its `log.md` opens with what it carries over (finished milestones or tasks, their files and hashes, and the previous folder's path), and its decision records start as copies of the previous version's.

**Scratch.** Temporary files that are not documentation and can be deleted without losing the result (repro scripts, build and test output, downloads, clones, experiments) go in `<scratch>/plans/<plan-slug>-v<N>/` (without a plan, in `<scratch>/`), never in `<root>`, `/tmp` or the home folder. `<scratch>` is the first folder of the session's `<scratch_folders>` list, which gaviero builds from its `agent.permissions.scratchFolders` setting (`TMPDIR` points into it). Without that list, take the setting from the first of `<root>/.gaviero/settings.json`, the workspace's `.gaviero/settings.json` and `${GAVIERO_ROOT}/.gaviero/settings.json` that sets it, printing only that key, never the rest of these files, which hold secrets: `python -c "import json,sys;print(json.load(open(sys.argv[1])).get('agent',{}).get('permissions',{}).get('scratchFolders'))" <settings.json>`. Resolve `~` to the home folder and a relative entry against the folder holding that `.gaviero/`. If none sets it, ask once while planning and record the answer as a decision entry; in an unattended run, a step that needs temporary files is a hard block. A script or input needed to reproduce a kept result is documentation: it belongs in the output folder. No git worktrees, in scratch or anywhere.

**Decision entries.** Each entry in a decision record:

```markdown
## D<n>: <the question, as it came up>
Raised: <planning | Step <n.m> | <gate>>
Options:
- <option>: <what it means, its cost or risk>
Choice: <the option taken, or `open`>
Decided by: <user | auto | evidence | executor>
Why: <the reason, with evidence: `path:line`, command output, or the user's words>
Confirm by: <`auto` only: what would confirm the choice>
```

`user`: the user answered it. `auto`: a default taken without asking. `evidence`: verified facts settled a choice that had real alternatives. `executor`: a deviation during execution, also logged in `log.md` as `Deviation D<n> at Step <n.m>: <one line>`. Number entries in order; never edit one; a later entry that changes an earlier one says `Supersedes: D<n>`. The plan lists only the choices its steps rely on, one line each, `D<n>: <choice>`, marked `[auto]` when nobody confirmed it.

**Status.** `log.md`'s `Status:` is one of `Not started`, `In progress`, `Blocked at Step <n.m>`, `Blocked at <gate>`, `Blocked at resume check (was: <previous status>)`, `Failed at <gate>` or `Complete`, where `<gate>` is the gate's or check's heading (`Gate M2`, `Final gate`, `Check M1`, `Final check`). gated-batch adds its own states.

**Deviations and hard blocks.** The test: is there a low-risk default a competent engineer would confidently pick, or is this a call that belongs to the user? If there is one, take the strongest default, record it as an `executor` decision and continue: a renamed file, function or API with an obvious equivalent; an underspecified detail any reasonable choice meets; a stale assumption with a straightforward fix; a harmless reorder or merge of sub-steps; a typo or missing boilerplate. Otherwise it is a hard block: stop, set `Status: Blocked at Step <n.m>` (or `Blocked at <gate>`), and log what is needed to continue. Hard blocks:
- interpretations differ materially and a wrong pick is costly to undo;
- credentials, access or external resources are missing and nothing can replace them;
- the plan contradicts itself or the codebase in a way that isn't a typo, and fixing it means a redesign;
- the next action is destructive or irreversible and the plan doesn't authorize it: deleting data or files, migrations on shared systems, deploys, sending messages, publishing, payments;
- continuing would change scope, touch a non-goal, or make a budget or priority call that belongs to the user;
- a check would pass only by loosening, skipping or special-casing it (a test, expected value, threshold or suppression) and the plan doesn't call for that, even if the check looks wrong: log why. Adding a check, or fixing a typo or renamed path in its command, is not loosening;
- a pinned dependency can't be used, or would need upgrading or swapping.

Anything a plan's `## Hard stops` covers is never a deviation. Never reorder steps or tasks to work around a block.

**Independent gates.** A gate is evaluated by a fresh agent, given only the plan path, the gate name and read access to the working directory, never the executor's transcript or reasoning, and told:

> Evaluate `<gate>` in `<plan path>`. Re-run every check yourself and trust no claim in `<output folder>`. Do not modify files or run git write commands; put any temporary file in `<scratch>/plans/<plan-slug>-v<N>/`. Return PASS or FAIL per criterion with the command output or `path:line` behind it, mark anything you could not check as NOT RUN, and end with an overall PASS or FAIL. Overall PASS needs every criterion to PASS: NOT RUN is not a PASS, and a skipped suite or a run where no test matched is NOT RUN. Compare every changed test, expected value and threshold with the plan (read-only `git diff` in a git repo): one loosened without the plan calling for it is a FAIL.

Save each report as `gates/<gate-file>-<attempt>.md` and log the verdict. If only NOT RUN criteria prevent a PASS, make them runnable and re-submit; if you can't, it is a hard block (`Blocked at <gate>`). With no way to spawn a fresh agent, a gate may be self-evaluated only if the plan's `Gates:` line records that the user accepted it: evaluate from a fresh re-read of the plan and the files only, and log it as `self-evaluated`. Otherwise the run is `Blocked at <gate>`.

**Checkpoints.** On each gate PASS, log a checkpoint: the gate, its report's path, and each file changed since the last checkpoint with its content hash (`sha256sum`, or `Get-FileHash` on Windows), leaving out everything under `<root>/plans/<plan-slug>/`. Whenever a later step changes a file that already has a logged hash, log its new hash right after. On resume, every logged file must still have its latest logged hash; if any differs, set `Status: Blocked at resume check (was: <previous status>)`, list the files and stop. The user clears it by logging the current hashes as accepted; the run then resumes from the `was` status.

**Execution and git.** Steps, milestones and gates run one at a time, in order, in the current working directory: no parallel agents while executing, no worktrees or isolated copies of the repo (no `git worktree`, `EnterWorktree` or `isolation: "worktree"`). Leave every change uncommitted; the user branches, commits and pushes. Never run git commands that change state (`branch`, `checkout`, `switch`, `add`, `commit`, `stash`, `reset`, `restore`, `merge`, `rebase`, `cherry-pick`, `tag`, `pull`, `push`) or open PRs. Read-only git (`status`, `diff`, `log`) is fine. Skip a plan's git step and log `Skipped — git left to user`, saying where a commit would naturally go.

**Older plans.** A plan file with its own `## Progress log` and `Status:` line predates these conventions: keep logging there, under the rules it states.
<!-- /plan-conventions -->
