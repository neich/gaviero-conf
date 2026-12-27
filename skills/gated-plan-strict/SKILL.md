---
name: "gated-plan-strict"
description: "Add-on to gated-plan: hard stop conditions plus an independent review of the plan before execution. Use only when the user asks for it or invokes /gated-plan-strict."
---

# Strict add-on for gated plans

First read `${GAVIERO_ROOT}/.gaviero/skills/gated-plan/SKILL.md` in full (`~/.gaviero/skills/gated-plan/SKILL.md` if `GAVIERO_ROOT` is unset), unless its text is already in this prompt: gaviero loads only the skills the user names. If you can't read it, tell the user and stop. Apply all of it, then add the two sections below. The "Plan conventions" section at the end is the same one gated-plan carries.

## 1. Hard stop conditions

During the questioning rounds, ask the user for project-specific hard stops, proposing the defaults below as the recommended answer.

Defaults: the executor must stop, not attempt, when an action would:
- Delete or overwrite data outside the plan's listed files (the plan's own folder `plans/<plan-slug>/` and scratch excepted), or rewrite git history (force push, reset of pushed commits).
- Be irreversible outside the repo: deploys, migrations on shared databases, sending emails/messages, payments, publishing.
- Need credentials, secrets, or permissions not already provided.
- Touch anything listed in the plan's non-goals.
- Require a decision the plan does not specify and that has no low-risk default under the Plan conventions' deviation test (a deviation with such a default is recorded and the run continues).

In the plan file, add a `## Hard stops` section right after `## Constraints and non-goals`, listing every condition concretely (named paths, commands, services). Add to the executor instructions: before each step, check it against the hard stops; on a match, do not act, write a stop report in `log.md` (step, condition hit, what would be needed to continue), set `Status: Blocked at Step <n.m>`, and end the run.

Gate evaluators also check: no hard-stop condition was crossed. A crossing is FAIL with no retry.

## 2. Plan review gate

Add `Review: required` to the plan's header lines. Then, after writing the plan and before handing it over:

- Spawn a fresh agent given only the plan file and read access to the repo (not this conversation).
- It checks, returning PASS/FAIL with evidence per item:
  - Every requirement in `Request (verbatim)` is covered by a step, unless the user dropped or changed it (a `Decided by: user` entry in `decisions.md`).
  - Every path, identifier, API, and version in the plan exists or is explicitly marked as to-be-created.
  - Every step has a runnable self-check; every gate has mechanical criteria and a retry limit.
  - No step requires a judgment call or information missing from the plan.
  - Steps are in valid dependency order and self-contained.
  - Hard stops are concrete, not vague.
- Append its report, verbatim, to `<root>/plans/<plan-slug>/<plan-slug>-v<N>/plan-review.md` under a `## Review <n>: PASS|FAIL` heading.
- On FAIL: fix the plan in place (allowed: its execution hasn't started). If a fix needs information only the user has, ask the user. Re-run the review with a new fresh agent until PASS.

execute-plan refuses to run a plan with `Review: required` unless the last review in `plan-review.md` is PASS.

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
