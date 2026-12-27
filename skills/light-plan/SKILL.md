---
name: "light-plan"
description: "Plan and implement a medium-complexity task in one run, evidence-first: short written plan, per-step checks, one final verification, no per-milestone gates. Milestones only when one prompt asks for separate independent pieces of work. Use for work too involved for a plain prompt (several files or dependent steps) but not worth gated-plan plus execute-plan, or when the user asks for a light or quick plan or invokes /light-plan."
---

# Light plan

The user's prompt gives the goal. Write a short formal plan, then implement it in the same run. The plan keeps the work honest and resumable; it is not a deliverable to polish. The "Plan conventions" section at the end defines paths, the output folder, scratch, decision entries, statuses, hard blocks, independent checks and git.

## Evidence rules

These apply in every section below.

- **No guessing.** If a plan entry or claim depends on a file, read it; on runtime behavior, run it; on a library's API, check the installed version or docs, using Context7 if available, never memory. Do not invent function names, flags, paths, or config keys. Do not plan a bug fix before reading the failing code path or reproducing the bug.
- **Cite and label.** Cite evidence inline (`src/auth.rs:142`, command output, test results). Label claims when it matters: **verified** (read or ran it in this session), **inferred** (state the reasoning), **assumed** (say what would confirm it).
- **"Works" means ran.** "This works" or "this is fixed" requires having run it. After a change, try to falsify it. Report incomplete evidence as incomplete, and a check you could not run as not run.
- **No blanket hedging.** State verified facts plainly. Confidence tracks the evidence.

## 1. Check the fit

**Simplest first.** Choose the smallest change that meets the goal. Reuse existing code, patterns and tools; add no new dependencies, abstractions, config or files unless the goal needs them. Use the fewest steps that keep every step verifiable.

Read the code involved first, then choose:

- **Too small** (one obvious change, no dependent steps): skip the plan and just do it. No plan and no output folder; the evidence rules still apply, and temporary files still go to scratch.
- **Fits**: up to 8 steps, one coherent goal, every step verifiable from this working directory. Continue with a flat list of steps.
- **Independent goals**: the user's prompt asks for separate pieces of work, each its own dependency graph with no step needing another's result, for example two unrelated features in one prompt. Use one milestone per goal, up to 3 milestones with up to 8 steps each.
- **Too big** (a single goal needing more than 8 steps, more than 3 independent goals, or a migration or other change that is hard to undo): stop, say why, and recommend `gated-plan`, or `gated-batch` for a list of independent goals. Do not start.

Milestones are the exception. Never use them to divide one goal into phases or to fit a large task under the step limit. If any step of one goal depends on another goal's result, it is one dependency graph: treat it as a single goal.

## 2. Settle doubts

- Verify everything you can before writing the plan: paths, signatures, conventions, library APIs.
- Ask only what changes the outcome and that you cannot verify. By default, ask once, with all questions together, each carrying your recommended answer.
- Interview instead when an open decision has other decisions depending on it, or when the user asks to be grilled: walk the design tree, settling the root decisions first and then their dependents, one branch at a time, each question with your recommended answer. Explore the codebase instead of asking whenever it can answer. Stop when every branch is resolved, then state the decisions in a short summary before writing the plan.
- Anything smaller becomes a default you choose without asking: record it as an `auto` decision entry with what would confirm it.
- Record every question you asked as a `user` entry, and every choice verification settled between real alternatives as an `evidence` entry.
- If a check will be independent (section 5) and you cannot spawn a fresh agent, ask whether it may be self-evaluated, and record the answer as a `user` entry and in the plan's `Gates:` line.

## 3. Write the plan

Write the plan to `<root>/plans/<plan-slug>/<plan-slug>-v<N>.md` and its decision record to `<plan-slug>-v<N>/decisions.md` (Plan conventions).

```markdown
# <Goal>

Written by: light-plan
Output: plans/<plan-slug>/<plan-slug>-v<N>/
Request (verbatim): "<the user's words, with any earlier message they refer to; if long, save them as `request.md` in the output folder and give the path>"
Files to read first: <paths>
Evidence: <verified facts the plan relies on, each with path:line or command output>
Decisions: <one line per choice: `D<n>: <choice>`, `[auto]` when nobody confirmed it; details in `decisions.md`>
Working tree at planning time: <`git status --short --untracked-files=all` output, "clean", or "not a git repo">
Non-goals: <what not to touch or refactor>
Gates: <for independent checks: `fresh agent`, or `self-evaluated (user accepted <date>)`>

## Executor instructions
- Steps run in order, one at a time; each step's self-check must pass (2 fix attempts) before the next. Log one line per step in `log.md`.
- Milestones: a hard block or failed check stops only its own milestone; continue with the next. Final status: `Complete` if every milestone finished, else the state of the first one that stopped.
- Checks: when a milestone or the run ends, re-run every item of its check yourself against the actual files, never reusing earlier output (2 fix attempts), else `Failed at <check>`.
- Independent checks: <which checks, and why, or "none planned">; also any check whose milestone (or run) had a deviation that altered a step's design. Run them as the `Gates:` line says; without a fresh agent or recorded consent, `Blocked at <check>`.
- Resume: re-run the stopped step's self-check first; redo its change only if the check fails.

## Steps

### 1. <imperative title>
Files: <paths>
Change: <exactly what: identifiers, signatures, config keys>
Self-check: <command + expected result, test, or concrete observable>

### 2. ...

## Final check
- [ ] Request covered: list the requirements in `Request (verbatim)` before re-reading the steps, then show that each is met, unless the user dropped or changed it (a `Decided by: user` entry in `decisions.md`)
- [ ] <mechanical criterion + how to check>
- [ ] Falsification: <the input, edge case, or negative test most likely to break the change>
- [ ] Full test/build command for the touched code: <command>
- [ ] Only planned files changed (git repos): every path in `git status --short --untracked-files=all` is in some step's `Files:`, under `plans/<plan-slug>/`, or listed under "Working tree at planning time"
```

With independent goals, replace `## Steps` and `## Final check` with one `## Milestone <n>: <goal>` per goal. Each holds its own steps, numbered `<n>.1`, `<n>.2`, and its own `### Check M<n>` with the same items as the final check. Add a final `## Final check` only for what the goals share, such as the full build.

Leave out time estimates, motivation, and explanation. Every identifier in the plan was read in the repo, or is new and marked as new. If a step can't be written concretely, a decision is still open: settle it under section 2.

Tell the user the path, then start implementing without waiting for approval. If the user asked for a plan only, stop here.

## 4. Execute

Run the plan by its `## Executor instructions`, so this run and a later `/execute-plan` follow the same rules. Create `<output folder>/log.md` with `Status: In progress` and the start date. Then work through the steps in order, one at a time, in the current working directory.

1. Make the change.
2. Run the step's self-check. On failure, read the actual error before changing anything, then fix and re-run, up to 2 attempts. Still failing: hard block.
3. Log one line with the self-check's actual result, so a later session can resume from the last completed step.

To resume a stopped run later, use `/execute-plan`: it re-runs the stopped step's self-check first and redoes its change only if the check fails.

Do not pause between steps or narrate progress. Deviations and hard blocks follow the Plan conventions.

With milestones, a hard block stops only its own milestone: log it and continue with the next milestone. At the end, `Status:` is `Complete` only if every milestone finished; otherwise it is the state of the first milestone that stopped (`Blocked at Step <n.m>` or `Failed at Check M<n>`).

## 5. Final check

Re-run every item in the final check (with milestones, each `Check M<n>` when that milestone ends) yourself, against the actual files, and compare the diff with the plan. Do not reuse earlier output: run it again. Fix failures with the same 2-attempt limit; still failing: `Failed at Final check` (or `Failed at Check M<n>`).

Use an independent check instead of doing it yourself (Plan conventions, "Independent gates", with the check's heading as the gate name), only if the change touches authentication, permissions, secrets, persistence formats, or concurrency, if a deviation altered a step's design, or if the user asked for independent verification. With milestones, this is decided per milestone. Decide the planned ones while writing the plan and list them in its executor instructions. With no way to spawn a fresh agent, self-evaluate only if the `Gates:` line records the user's consent; otherwise the run is `Blocked at <check>`.

Before reporting, strike or flag any sentence you can't defend by pointing at something concrete from this session.

Then set the status, write `<output folder>/report.md`, and give the same report to the user: what changed, the final check results with the evidence, anything not run or still only assumed, and the decisions they should review (`auto` and `executor` entries).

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
