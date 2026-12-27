---
name: "gated-run"
description: "Plan and execute in one turn: write a gated plan (gated-plan format), then run it to the end without pausing (execute-plan rules), with independent-agent gates. Verifies instead of interviewing, records defaults as auto decisions, and stops only on hard blocks. Use when the user wants a gated plan written and executed in the same run, or invokes /gated-run."
argument-hint: "<goal>"
---

# Gated run: plan and execute in one turn

The user's prompt gives the goal. In this turn: verify, write a gated plan, execute it, pass its gates and report. Don't pause for approval between planning and execution, and don't narrate progress: the output folder's `log.md` holds it. The "Plan conventions" section at the end defines paths, the output folder, scratch, decision entries, statuses, hard blocks, gates and git.

## 1. Simplest first

This applies to the solution and to the process.

- Choose the smallest change that meets the goal. Reuse existing code, patterns and tools. Add no new dependencies, abstractions, config or files unless the goal needs them.
- Use the fewest milestones and steps that keep every step verifiable. Most runs need one milestone. Add another only when later work builds on an earlier part that should be proven first, such as a schema before the code that uses it.
- If the goal is one obvious change with no dependent steps, skip the plan: make the change, verify it, report. No plan and no output folder; temporary files still go to scratch.
- Spend tool calls on facts the plan needs, not on background reading.

## 2. Settle doubts without an interview

- Verify, in this session, every path, identifier, signature, version and API the plan will use. Use only tools in your tool list:
  - Repo: `repo_outline`, `node_doc`, `symbol_refs`, `blast_radius`. `memory_search` gives leads to confirm in the code.
  - Libraries: the installed version from the lockfile or manifest, then the API at that version from context7 or the installed source. Never use memory.
  - Known issues in pinned versions: WebSearch to find pages, WebFetch to read them. Only opened pages count. Never put secrets or private code in a query.
  - Large repos: parallel read-only explorer agents are allowed during planning only. Open each fact they report yourself.
- If you can't verify a doubt, pick the strongest default and record it as a decision entry with `Decided by: auto` and `Confirm by:`; list it in the plan's `## Decisions` marked `[auto]`. When verification settles a choice that had real alternatives, record it as `Decided by: evidence`. Don't ask.
- Ask only when planning hits a hard block (Plan conventions). Ask once, with all questions together and your recommended answer for each, and write nothing until you have the answers.
- Gates need fresh agents, and nobody is asked here to accept self-evaluated gates. If your tool list has no agent tool, write the plan with `Gates: fresh agent`, don't execute it, and report that `/execute-plan <path>` can run it where fresh agents are available.

## 3. Write the plan

Write the plan to `<root>/plans/<plan-slug>/<plan-slug>-v<N>.md` and its decision record to `<plan-slug>-v<N>/decisions.md` (Plan conventions).

```markdown
# <Goal>

Written by: gated-run
Gates: fresh agent
Output: plans/<plan-slug>/<plan-slug>-v<N>/
Request (verbatim): "<the user's words, with any earlier message they refer to; if long, save them as `request.md` in the output folder and give the path>"

## Executor instructions
To resume a stopped run: `/execute-plan <this file's path>`. Run the steps in order, one at a time, in the current working directory, and run each self-check. At each gate, evaluate as the `Gates:` line says and wait for the result; never skip a gate. Log in the output folder, never in this file. Everything else follows execute-plan and its Plan conventions.

## Context
Files to read first, current state, verified facts with `path:line` or command output.
Working tree at planning time: <`git status --short --untracked-files=all` output, "clean", or "not a git repo">

## Decisions
- D1: <choice the steps rely on> [auto] (options, reasons and what would confirm it in `decisions.md`)

## Constraints and non-goals
Sequential execution in the current working directory; no parallel agents, no worktrees, no git write actions (the user branches, commits and pushes); read-only git is fine. Not touched: <paths and areas>.

## Milestone 1: <name>
### Step 1.1: <imperative title>
Files: <paths>
Change: <exactly what: identifiers, signatures, types, config keys>
Self-check: <command + expected result, test, or concrete observable>

### Gate M1
Pass criteria:
- [ ] <mechanical criterion + how to check>
Max retries: 2

## Final gate
Pass criteria:
- [ ] Request covered: list the requirements in `Request (verbatim)` before reading the steps, then show that each is met, unless the user dropped or changed it (a `Decided by: user` entry in `decisions.md`)
- [ ] <criteria for the goal as a whole>
- [ ] Full build/test of the touched code: <command>
- [ ] Only planned files changed (git repos): every path in `git status --short --untracked-files=all` is in some step's `Files:`, under `plans/<plan-slug>/`, or listed under "Working tree at planning time"
Max retries: 2
```

- With one milestone, leave out `### Gate M1`. The final gate is the only gate.
- Gate criteria must be decidable mechanically by an agent that sees only the plan and the files, with no judgment calls.
- Each step is self-contained: repeat identifiers instead of writing "the function from earlier". Mark new identifiers as new.
- Leave out time estimates, motivation and tutorials.
- If a step can't be written concretely, a doubt is still open. Settle it under section 2.

If the user asked for a plan only, stop here and give the path. Otherwise start executing at once.

## 4. Execute

**Start.** Create `<output folder>/log.md` with `Status: In progress`, and log the start date and the plan file.

**Steps.** For each step, in order:
1. Make the change.
2. Run the self-check. If it fails, read the actual error before changing anything, then fix and re-run, up to 2 attempts. If it still fails, it is a hard block.
3. Log one line with the self-check's actual result.

**Gates.** At each gate, follow "Independent gates" in the Plan conventions, and wait for the result.
- **PASS:** log a checkpoint (Plan conventions, "Checkpoints").
- **FAIL:** fix what failed and re-submit to a new fresh agent, up to `Max retries`. If it still fails, log a failure report (criterion, evidence, attempts), set `Status: Failed at <gate>` and stop.

After the final gate passes, set `Status: Complete`. Deviations and hard blocks follow the Plan conventions; after a hard block, if independent steps remain, say that they could proceed, but don't reorder the plan.

## 5. Report

When the run ends, write `<output folder>/report.md` and give the same report in chat:
- the plan path and the final status;
- each gate's result with its key evidence and report path;
- the decisions the user should review: every `auto` and `executor` entry, one line each, with `decisions.md`'s path;
- if the run stopped, exactly what is needed to continue. `/execute-plan <path>` resumes it.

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
