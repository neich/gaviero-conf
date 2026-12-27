---
name: execute-plan
description: Execute a plan autonomously, start to finish, without pausing to ask permission. Built for plans written by gated-plan, gated-plan-strict, gated-run, gated-batch and light-plan (plans/<plan-slug>/<plan-slug>-v<N>.md with steps, self-checks and gates or checks; output in plans/<plan-slug>/<plan-slug>-v<N>/); also runs other structured plans such as PLAN.md, a roadmap doc or a pasted plan. Resolves small deviations with the strongest default and records them; stops only at hard stops, failed gates or hard blocks; resumes where the last run stopped. Use when the user asks to execute, run or implement a plan end-to-end, or invokes /execute-plan.
argument-hint: "[plan path | plan slug]"
---

# Execute Plan

Run the whole plan in one continuous run and hand back a clean record. Asking before each step is a failure mode, not caution. Don't narrate progress in chat: the log holds it. The "Plan conventions" section at the end defines paths, the output folder, scratch, decision entries, statuses, hard blocks, gates and git; this skill applies them.

## 1. Find the plan

Plans live at `<root>/plans/<plan-slug>/<plan-slug>-v<N>.md`. The latest version has the highest `N`, compared as a number (`-v10` beats `-v9`).

- **A plan file under `plans/`:** run exactly that file. If a newer version exists, still run the named one and note it in the log.
- **A plan slug or its folder:** run the latest version in `plans/<plan-slug>/`.
- **A plan pasted or attached in chat:** save it as `plans/<plan-slug>/<plan-slug>-v1.md` (slug from its title), then run that file.
- **A plan file elsewhere** (`PLAN.md`, `ROADMAP.md`, …): leave it untouched and run it from where it is. Its output folder is `plans/<plan-slug>/<plan-slug>-v<N>/`, with the slug from its file name or title; its `log.md` starts with `Source: <path>` and the file's content hash. If a folder under `plans/` already has a `log.md` with that `Source:` path, it is the same plan: with the same hash, resume in that folder; with a different hash, the file changed, so start fresh in the next `N` and log the earlier folder's path. Otherwise use `-v1`, or another slug if that folder belongs to a different plan. An external file with its own `## Progress log` is an older plan (below), not left untouched.
- **Nothing named:** look in `plans/*/`. One plan folder: run its latest version. Several: ask which. No `plans/` folder: look for `PLAN.md`, `plan.md`, `IMPLEMENTATION_PLAN.md`, `ROADMAP.md` or similar; if there are several candidates or none, ask which.

When you have to ask, ask before doing anything else: starting on the wrong plan wastes the run. Running `/execute-plan` on a plan is the request to run or resume it; don't ask again for that.

Then read the whole plan before acting, and classify it:
- **Older plan:** the plan file has its own `## Progress log` with a `Status:` line. Keep logging there and follow the rules the plan states; sections 3 and 4 fill only what they leave out, and nothing goes to an output folder unless those rules say so. Unless they say otherwise, resume from the step after its last passed checkpoint once `git status`, `git diff --stat` and the files that checkpoint lists show nothing changed since. If anything changed, it is a hard block: log the files and stop.
- **Gated plan:** it has gate sections (`### Gate M<n>`, `## Final gate`). Follow section 3.
- **Other plan:** anything else, including light-plan plans (`### Check M<n>`, `## Final check`). Follow section 4.

## 2. Precedence

The plan file wins over this skill. Its executor instructions, execution model, `## Hard stops`, gates, retry limits and failure handling apply as written; this skill fills only what the plan leaves out.

## 3. Gated plans

**Header.** Read the plan's header lines: `Written by:`, `Gates:` (`fresh agent`, or `self-evaluated` with the date the user accepted it), `Output:` and, for strict plans, `Review: required`. With `Review: required`, run only if the last report in `<output folder>/plan-review.md` is PASS; otherwise it is a hard block: don't execute an unreviewed plan.

**Start or resume.** Read `<output folder>/log.md`.
- Missing, or `Status: Not started`: create it if needed, set `Status: In progress`, log the start date and the plan file, and begin at the first step. If the log opens with a carry-over from an earlier version, first check the carried-over hashes as a resume does (Plan conventions, "Checkpoints"), then skip the milestones or tasks it lists as finished.
- `Status: Complete`: report that and do nothing.
- Anything else: log `Resumed <date>` and run the resume check (Plan conventions, "Checkpoints") before touching the status. Then set `Status: In progress` and continue from the status you found; after `Blocked at resume check (was: <s>)`, from `<s>`, provided the user has logged the current hashes as accepted (if not, the block stands: stop):
  - after `Failed at <gate>` or `Blocked at <gate>`: re-run that gate with a fresh retry budget;
  - after `Blocked at Step <n.m>`: re-run that step's self-check first, and redo its change only if the check fails, with 2 fresh attempts;
  - otherwise: at the step after the last logged one.

**Steps.** For each step, in order:
1. If the plan has `## Hard stops`, check the step against them. On a match, don't act: log a stop report (step, condition hit, what is needed to continue), set `Status: Blocked at Step <n.m>`, and end the run.
2. Make the change. Use the versions the plan pins, and read their API at that version with context7 (if available) or the installed source.
3. Run the step's self-check. On failure, read the actual error before changing anything, then fix and re-run, up to 2 attempts. Still failing: hard block.
4. Log one line with the self-check's actual result.

**Gates.** At each gate, follow "Independent gates" in the Plan conventions. Never skip a gate.
- **PASS:** log a checkpoint (Plan conventions, "Checkpoints").
- **FAIL:** fix what failed and re-submit to a new fresh agent, up to the gate's `Max retries` (default 2). Still failing: log a failure report (criterion, evidence, attempts), set `Status: Failed at <gate>`, and stop. A crossed hard stop fails with no retry.

After the final gate passes, set `Status: Complete`.

## 4. Other plans

Start, resume and log in `<output folder>/log.md` as in section 3; never edit the plan file. If the plan has `## Executor instructions`, they decide order, checks and stops. Otherwise treat each phase, stage or numbered item as a step, in order. Run any check the plan gives. Where it gives none, choose a concrete check (a command and its expected result, a test, an observable), run it, and record the choice as an `executor` decision. Same 2-attempt limit as section 3.

A `### Check M<n>` or `## Final check` section is a check: when its milestone or the run ends, re-run every item yourself against the actual files, never reusing earlier output, with the same 2-attempt limit, then `Failed at <check>`. Make it an independent check (Plan conventions, "Independent gates") when the plan's instructions call for one. There are no gates unless the plan defines them; if it does, run them as in section 3. At the end, re-run every check against the final state before setting `Status: Complete`.

## 5. Report

When the run ends (finished, blocked, or failed at a gate), write `<output folder>/report.md` and give the same report in chat: the plan path and the final status; each gate's result with its key evidence and report path; the decisions the user should review (`auto` and `executor` entries); and, if stopped, exactly what is needed to continue, plus any later steps that don't depend on the stopped one and could proceed if the user allows (never reorder them yourself). Where the plan's executor instructions define the report, follow them.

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
