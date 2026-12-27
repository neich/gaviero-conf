---
name: "gated-batch"
description: "Plan and execute a list of tasks, related or not, one after another in the order given. Interviews the user up front about every task (gated-plan depth) and confirms one summary, then writes one gated plan with a milestone and an independent-agent gate per task and runs the whole batch unattended under execute-plan rules. A failed or blocked task stops only itself and the tasks that depend on it. Records the run in the version's log.md, and each task's questions, options, choices and reasons in its own decisions file. With a leading `auto:`, it accepts its own recommended answers instead of asking and never stops except for hard blocks. Use when the user gives several tasks to run in sequence, or invokes /gated-batch."
argument-hint: "[auto:] <tasks: numbered or bulleted list, one per line, or a file path>"
---

# Gated batch: interview, plan and run a list of tasks

The user's prompt gives a list of tasks. They need not be related, but they run one after another, in the order given. In this run: verify, interview the user until every decision of every task is settled, confirm one summary (in auto mode, neither: you answer and nobody confirms), write one gated plan, execute it to the end, pass its gates and report.

The user's confirmation of the summary is the last stop. In auto mode there is no stop at all (section 3, "Auto mode"). From then on the run is unattended: don't ask for approval, don't pause between tasks, don't narrate progress. The output folder's `log.md` holds the run, and each task's `T<k>-decisions.md` holds every question that came up for that task. Code is the main case; the same rules apply to research, docs or data tasks. The "Plan conventions" section at the end defines paths, the output folder, scratch, decision entries, statuses, hard blocks, gates and git; this skill adds the batch rules.

## 1. Read the task list

- A leading `auto:` token, or a prompt that explicitly asks to accept every recommendation, turns on auto mode. Strip the token before reading the tasks.
- If the prompt names an existing gated-batch plan, write its next version (section 4): carry its `Done` tasks over and plan only the rest, using any answers the prompt gives.
- Take the tasks in the order given: numbered or bulleted items, or one per line. If the prompt names a file, read the list from it.
- Number them `T1`, `T2`, … in that order, and keep each one's wording verbatim for the plan's task table.
- If the split is unclear (a paragraph that may hold several tasks, an item that bundles two goals), ask about it in the first interview round, with your proposed split as the recommended answer.
- The order is binding. Never reorder tasks yourself; if a later task must come before an earlier one, ask.
- One task is a batch of one.

## 2. Simplest first

- For each task, choose the smallest change that meets it. Reuse existing code, patterns and tools. Add no new dependencies, abstractions, config or files unless the task needs them.
- One milestone per task. Give a task more only when its later work builds on an earlier part that should be proven first, such as a schema before the code that uses it.
- Spend tool calls on facts the plan needs, not on background reading.

## 3. Resolve every doubt before writing

### Verify first

Each fact you check is one question fewer. Use only tools that are actually in your tool list; never assume one exists.

- **Repo:** gaviero `repo_outline` and `node_doc` for structure and signatures; `symbol_refs` for callers and callees; `blast_radius` for what a change affects and which tests cover it. Use them to write non-goals, choose self-check commands and find tasks that touch the same code. `memory_search` gives earlier decisions and gotchas; confirm them in the code.
- **Libraries:** find the installed version in the lockfile or manifest, then read the API at that version: context7 (`resolve-library-id`, then `query-docs`) or the installed source (`node_modules`, site-packages, `~/.cargo/registry`, vendored code). Never pin a version or an API from memory.
- **Known issues:** WebSearch to find deprecations, breaking changes and open bugs in the pinned versions, WebFetch to read them. Only opened pages count; a search snippet is a lead. Never put secrets or private code in a query.
- **Many tasks or a large repo:** while planning you may launch read-only explorer agents in parallel, one per task or area. Open each fact they report yourself before it enters the plan. Execution stays strictly sequential.
- **Literature:** if a task depends on what published research says, run `/deep-research` first and cite its report. Take exact values from its `## Implementation notes`, check its `.evidence.md` file for details, and turn its "Decisions left open" into questions.
- **Gate evaluators:** check that you can spawn fresh agents. If you can't, ask whether self-evaluated gates are acceptable (recommend no) and record the answer in the plan's `Gates:` line.

Verification is done when every path, identifier, version and API in the plan was read in this session. Anything else is a question, not an assumption.

### Map dependencies between tasks

Task `Tj` depends on an earlier task `Ti` when:
- `Tj` changes, reads, builds or tests a file, module or package that `Ti` changes;
- `Tj`'s self-checks or gate commands build or test code that `Ti` changes; or
- `Tj`'s request assumes `Ti`'s result.

When unsure, record the dependency: a task that runs on top of a failed task's leftovers fails for the wrong reason. Dependencies decide what gets skipped when a task fails.

Plan a dependent task against the files as they will be after the tasks it depends on. In its context, mark each fact that comes from an earlier task's plan with that task's ID.

### Interview

- Interview the user about anything you can't verify, relentlessly, until you share an understanding of every decision each task needs. Ask as many questions as needed.
- Walk each task's design tree: root decisions first, then the decisions that depend on them, one branch at a time. Questions on different tasks are independent unless the tasks depend on each other, so one round can carry the next open question of every task. Within a task, batch only questions whose answers don't depend on each other.
- Prefix each question with its task ID and give your recommended answer.
- Keep every question that came up, with the options considered and the answer, for the task's decision record (`Decided by: user`). When verification settles a choice that had real alternatives without asking (an existing helper over a new one, a convention the code already follows), record it too, with `Decided by: evidence`. Batch-level questions (split, order, dependencies) go to the first task they affect.
- Ask the batch-level questions in the first round: an unclear split, an order that looks wrong, a dependency you couldn't verify.
- If the user names conditions the run must never cross, they become the plan's `## Hard stops`. A hard-stop match ends the whole run, not just the task.
- Don't write the plan until every branch of every task is resolved. A doubt left open becomes a guess in the unattended run.

### Confirm the summary

Present one summary:
- per task: its ID, a one-line restatement, its decisions and its non-goals;
- the dependency table and its effect: a failed or blocked task skips the tasks that depend on it, and the others still run;
- the hard stops, if any, and that a match ends the whole run;
- limits found while verifying, such as self-evaluated gates;
- that once confirmed, the batch runs unattended and the next message is the final report.

Revise it until the user confirms it.

### Auto mode

Auto mode changes only who answers. Verification, the dependency map and the design-tree walk stay as above. Every "ask" anywhere in this skill becomes an `auto` decision or a planning block, as follows.
- Don't ask. Answer each question with your recommended answer, then take the next questions in the tree from that answer, as if the user had given it.
- Record each one in the task's decision record with `Decided by: auto`, its options, why you recommended that answer (evidence, or "none") and `Confirm by:`, and mark its line under the plan's `Decisions:` with `[auto]`. Batch-level questions (split, dependencies) go to the first task they affect.
- Don't present the summary or wait for confirmation. The plan holds what the summary would have shown. Write it and start executing.
- Keep the given order. A task that needs a later task's result can't run in that order: it is blocked at planning.
- If you run `/deep-research`, give it a fully scoped question and tell it not to ask clarifying questions.
- A recommendation never authorizes a destructive or irreversible action the task's own wording doesn't ask for.
- A question blocks its task, instead of getting an `auto` answer, when:
  - answering it yourself would hit a hard block (Plan conventions): missing credentials, access or external resources, an unrequested destructive action, or a scope, non-goal, budget or priority call;
  - the answer is a fact or choice only the user holds, such as an account, an environment, a recipient or a secret value; or
  - you can't back an answer with evidence and a wrong pick is costly to undo.

  Set that task to `Blocked at planning` in `log.md` and plan no steps for it. Write the open question and your recommendation under its milestone, and as an entry in its decision record with `Choice: open`. Every task that depends on it is also `Blocked at planning — needs T<k>`, with no steps. Plan the other tasks as usual.
- No way to spawn fresh agents for gates is a hard block for the whole run: gate independence is never auto-accepted. Write the plan with `Gates: fresh agent`, don't execute it, and report that `/execute-plan <path>` can run it where fresh agents are available.

## 4. Write the plan

The plan is `<root>/plans/<plan-slug>/<plan-slug>-v<N>.md`, named for the batch; its output folder `<plan-slug>-v<N>/` holds (Plan conventions):
- `log.md`: the `Status:` line, a `## Task states` table, and every entry, in order;
- `T<k>-decisions.md`: one decision record per task;
- `gates/`, `report.md`, and any other document the batch produces.

Write the plan, `log.md` (`Status: Not started`, each task `Pending` or `Blocked at planning`) and a decision record for every task, even one with no entries yet, before executing.

A revision (`/gated-batch <plan path>` with answers, or a change after execution started) is the next version, with its own output folder, standing alone:
- its `log.md` opens with the carry-over: the previous folder's path, and each finished task with its files and their current content hashes; finished tasks stay `Done` and are not planned again;
- every task this version plans is `Pending` (or `Blocked at planning`); new tasks get new rows. Keep earlier task IDs, and never reuse an earlier milestone or step number for different work;
- its decision records start as copies of the previous version's; new answers are new entries (`Supersedes: D<n>` when one changes an earlier entry).

Keep earlier decisions, `auto` ones included, unless the prompt's answers change them. Keep the earlier version's mode unless the prompt starts with `auto:` or asks for the interview.

Write for an executor in a fresh session with no memory of this conversation; a resume is one. State exactly: file paths, identifiers, signatures, types and config keys; existing files to use as a style reference and what to copy from them; libraries with pinned versions and the real API to use; steps in dependency order; non-goals.

The `## Executor instructions` below are the batch's rules for this run and for any later `/execute-plan` resume. Copy them as written.

```markdown
# <Batch title>

Written by: gated-batch
Mode: <interactive (decisions confirmed by the user) | auto (decisions marked `[auto]` were not confirmed by the user)>
Gates: <fresh agent | self-evaluated (accepted by the user on <date>)>
Output: plans/<plan-slug>/<plan-slug>-v<N>/

## Executor instructions
Run or resume with `/execute-plan <this file's path>`; running it is the request, don't ask first. These rules add to execute-plan and override it where they differ, including its resume rules.
- **State.** `log.md` in the output folder holds the `Status:` line and a `## Task states` table; every "set" below means there. Never edit this file while it runs.
- **Order.** Run the tasks in task-table order, and each task's steps in order, one at a time, in the current working directory. Run every self-check. At each gate, follow the `Gates:` line; never skip a gate. If `Status: Not started`, check any carried-over hashes as **Resume** does, log the start date, set `Status: In progress` and run, in table order, every task that is not `Done`; otherwise follow **Resume**.
- **Decisions.** Record each deviation as a new entry in the task's `T<k>-decisions.md` (`Decided by: executor`, numbered on from the file's last entry) and log `Deviation T<k>/D<n> at Step <n.m>: <one line>`.
- **Before each task.** Re-read these instructions and the task's milestones. A task already `Blocked at planning` has no steps: log it and move on. If a task in its `Depends on` is not `Done`, set it to `Skipped — needs T<k>`, naming the first such task, log that and move on. Otherwise check its `Context` facts against the files: drift with an obvious fix is a deviation; drift that needs a redesign is a hard block. Then set the task to `In progress`.
- **A hard block stops the task, not the run.** That includes a self-check still failing after 2 attempts and every hard block in execute-plan's Plan conventions: set the task to `Blocked at Step <n.m>`. A gate still failing after `Max retries` sets it to `Failed at Gate M<n>`. Log a report (step or gate, what failed, what is needed to continue) and the files the task changed, leave its changes in place, and go on to the next task.
- **Stop the whole run** only when:
  - a step matches `## Hard stops`: don't act; set the task and `Status:` to `Blocked at Step <n.m>`;
  - a gate finds a hard stop crossed: FAIL with no retry; set both to `Failed at Gate M<n>`;
  - the cause would block every remaining task too (missing credentials or access, a broken toolchain, no way to evaluate gates): set both to `Blocked at Step <n.m>` or `Blocked at Gate M<n>`, wherever it happened.

  Log a stop report: where, the condition hit, what is needed to continue.
- **Checkpoints.** On each gate PASS, log a checkpoint as execute-plan's Plan conventions say ("Checkpoints"): each file changed since the last checkpoint with its content hash, nothing under `plans/<plan-slug>/`, and a new hash whenever a later task or gate fix changes a logged file. When the gate closes a task, set the task to `Done`.
- **End.** Run the final gate only when every task is `Done`: PASS sets `Status: Complete`; FAIL after `Max retries` sets `Status: Failed at Final gate`. Otherwise log `Final gate not run: <tasks not Done>` and set `Status:` to the state of the first task in table order that is `Failed` or `Blocked`.
- **Resume.** If `Status: Complete`, report that and stop. Otherwise don't continue from the last checkpoint. Log `Resumed <date>` and, before touching `Status:`, check that every file with a logged hash still has its latest logged hash, unless a `Failed` or `Blocked` task's report lists the file (the user may have fixed it). A mismatch stops the run: set `Status: Blocked at resume check (was: <previous status>)` and log the files; the user clears it by logging their current hashes as accepted. Then set `Status: In progress` and take every task that is not `Done`, in table order:
  - `In progress`: continue at the step after its last logged one.
  - `Blocked at Step <n.m>`: set it to `In progress` and re-run that step's self-check first; make the step's change only if the self-check fails, with 2 fresh attempts. Then continue with the task.
  - `Failed at Gate M<n>` or `Blocked at Gate M<n>`: set it to `In progress`, re-run that gate with a fresh retry budget, then continue with the task's remaining milestones.
  - `Skipped` or `Pending`: start at the before-each-task check.
  - `Blocked at planning`: leave it. It needs a new plan version: `/gated-batch <this file's path>` with the answer to its open question.

  Then apply **End**. If every task is `Done`, the final gate runs with a fresh retry budget, even if it failed before.
- **Report.** When the run ends, write `report.md` in the output folder and give the same report in chat: the plan path, the output folder and the final `Status:`; each task's final state with its gates' results, key evidence and report paths; one line per decision record with its path and how many entries `auto`, `evidence` and `executor` decided; for each task not `Done`, what is needed to continue and the files it left changed; and that `/execute-plan <this file's path>` resumes every task not `Done` except those `Blocked at planning`, which need `/gated-batch [auto:] <this file's path>` plus the answers.

## Tasks
| Task | Request (verbatim) | Milestones | Depends on | Decision record |
|------|--------------------|------------|------------|-----------------|
| T1 | "<user's words>" | M1 | — | `T1-decisions.md` |
| T2 | "<user's words>" | M2, M3 | T1 | `T2-decisions.md` |

## Constraints and non-goals
Sequential execution in the current working directory; no parallel agents, no worktrees or isolated copies of the repo, no git write actions (the user branches, commits and pushes). Read-only git (`status`, `diff`, `log`) is fine.
Working tree at planning time: <`git status --short --untracked-files=all` output, "clean", or "not a git repo">
Not touched by any task: <paths and areas>

## Hard stops
<Only if the user named any: each condition concretely, with paths, commands or services. Otherwise leave this section out.>

## Milestone 1: T1 — <task title>
Context: <files to read first; verified facts with `path:line` or command output; pinned library versions and the API to use; facts taken from an earlier task's plan, marked with its task ID>
Decisions: <one line per choice the steps rely on: `D<n>: <choice>`, marked `[auto]` when auto mode took it; options and reasons are in `T1-decisions.md`>
Non-goals: <what T1 must not touch>

### Step 1.1: <imperative title>
Files: <paths>
Change: <exactly what: identifiers, signatures, types, config keys>
Self-check: <command + expected result, test, or concrete observable>

### Gate M1
Closes: T1
Pass criteria:
- [ ] Request covered (only in the gate that closes the task): list the requirements in T1's `Request (verbatim)` before reading its steps, then show that each is met, unless the user dropped or changed it (a `Decided by: user` entry in `T1-decisions.md`)
- [ ] <mechanical criterion + how to check>
- [ ] Build/test of the code T1 touched: <command>
- [ ] Only planned files changed (git repos only): every path in `git status --short --untracked-files=all` is under `plans/<plan-slug>/`, is in the `Files:` of some step in this plan, or is listed under "Working tree at planning time"
Max retries: 2

## Milestone 2: T2 — <task title>, part 1
...

## Final gate
Run only when every task is `Done`.
Pass criteria:
- [ ] Every task's gate commands still pass on the final state: <commands>
- [ ] Full build/test of the touched code: <command>
- [ ] Non-goals untouched: <check, e.g. `git diff --stat` touches none of the paths under "Not touched by any task">
- [ ] Only planned files changed (git repos only): every path in `git status --short --untracked-files=all` is under `plans/<plan-slug>/`, is in the `Files:` of some step in this plan, or is listed under "Working tree at planning time"
Max retries: 2
```

`log.md` starts as:

```markdown
# Log: <batch title>

Status: Not started

## Task states
| Task | State |
|------|-------|
| T1 | Pending |
| T2 | Pending |

## Entries
```

- Number milestones `M1`, `M2`, … across the whole batch, and steps `<milestone>.<n>`.
- Every milestone ends with its own gate, even when its task has only one milestone: a passed gate is what makes a task `Done`. The gate of a task's last milestone carries `Closes: T<k>`. A task's context, decisions and non-goals go under its first milestone.
- A task `Blocked at planning` (auto mode) gets one milestone holding only its context, decisions and open question, with no steps and no gate.
- Gate criteria must be decidable mechanically by an agent that sees only the plan and the files, with no judgment calls.
- Each step is self-contained: repeat identifiers instead of writing "the function from earlier", and never point at another task's steps. Mark new identifiers as new.
- Leave out time estimates, effort sizing, motivation, tutorials and "familiarize yourself" steps.
- If a step can't be written concretely, a decision is still open: ask about it before writing anything else. In auto mode, settle it as section 3 "Auto mode" says.

If the user asked for a plan only, stop here and give the path; `/execute-plan <path>` runs it. Otherwise start executing at once.

## 5. Execute

Run the plan by its `## Executor instructions`. They decide task order, skips, when a task or the whole run stops, checkpoints, the final gate and resuming, so this run and a later `/execute-plan` follow the same rules. This section adds the mechanics.

**Log.** Log only in the output folder's `log.md`; never edit the plan file while it runs. Keep its `Status:` line current (the Plan conventions' values plus `Blocked at planning` and `Blocked at planning — needs T<k>`), and each task's state in its `## Task states` table: `Pending`, `In progress`, `Done`, `Blocked at planning`, `Blocked at planning — needs T<k>`, `Blocked at Step <n.m>`, `Blocked at Gate M<n>`, `Failed at Gate M<n>` or `Skipped — needs T<k>`. Append everything else under `## Entries`. Re-read the executor instructions before each task: a long batch gets compacted, and the file holds the rules, not your memory.

**Each step**, in order:
1. If the plan has `## Hard stops`, check the step against them. On a match, don't act: the run ends.
2. Make the change.
3. Run the self-check. If it fails, read the actual error before changing anything, then fix and re-run, up to 2 attempts. Still failing: hard block.
4. Log one line with the self-check's actual result.

**Gates.** Follow "Independent gates" in the Plan conventions, and wait for the result.
- **PASS:** log the checkpoint the executor instructions describe.
- **FAIL:** fix what failed and re-submit to a new fresh agent, up to the gate's `Max retries` (default 2). Still failing: log a failure report (criterion, evidence, attempts) and stop the task. A crossed hard stop fails with no retry and ends the run.

Deviations and hard blocks follow the Plan conventions, except that a hard block stops only its task, as the executor instructions say.

## 6. Report

When the run ends, write the report the executor instructions describe, in more detail:
- the plan path, the output folder and the final `Status:`;
- each task's final state, with its gates' results, key evidence and report paths;
- the decision records to review, one line per task: its path and how many entries were decided by `auto`, `evidence` and `executor`, naming the ones with the most at stake;
- for each task that isn't `Done`: what is needed to continue (for `Blocked at planning`, the open question and your recommendation), and the files it left changed;
- that `/execute-plan <plan path>` resumes every task that isn't `Done`, except tasks `Blocked at planning`: those need `/gated-batch [auto:] <plan path>` plus the answers, which writes the next version.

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
