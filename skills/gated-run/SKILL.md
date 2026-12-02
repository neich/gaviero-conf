---
name: "gated-run"
description: "Plan and execute in one turn: write a gated plan (gated-plan format), then run it to the end without pausing (execute-plan rules), with independent-agent gates. Verifies instead of interviewing, records defaults as assumptions, and stops only on heavy blocks. Use when the user wants a gated plan written and executed in the same run, or invokes /gated-run."
argument-hint: "<goal>"
---

# Gated run: plan and execute in one turn

The user's prompt gives the goal. In this turn: verify, write a gated plan, execute it, pass its gates and report. Don't pause for approval between planning and execution, and don't narrate progress. The plan's progress log holds it.

## 1. Simplest first

This applies to the solution and to the process.

- Choose the smallest change that meets the goal. Reuse existing code, patterns and tools. Add no new dependencies, abstractions, config or files unless the goal needs them.
- Use the fewest milestones and steps that keep every step verifiable. Most runs need one milestone. Add another only when later work builds on an earlier part that should be proven first, such as a schema before the code that uses it.
- If the goal is one obvious change with no dependent steps, skip the plan: make the change, verify it, report.
- Spend tool calls on facts the plan needs, not on background reading.

## 2. Settle doubts without an interview

- Verify, in this session, every path, identifier, signature, version and API the plan will use. Use only tools in your tool list:
  - Repo: `repo_outline`, `node_doc`, `symbol_refs`, `blast_radius`. `memory_search` gives leads to confirm in the code.
  - Libraries: the installed version from the lockfile or manifest, then the API at that version from context7 or the installed source. Never use memory.
  - Known issues in pinned versions: WebSearch to find pages, WebFetch to read them. Only opened pages count. Never put secrets or private code in a query.
  - Large repos: parallel read-only explorer agents are allowed during planning only. Open each fact they report yourself.
- If you can't verify a doubt, pick the strongest default and record it under `## Assumptions` with what would confirm it. Don't ask.
- Ask only when planning hits a heavy block (section 5). Ask once, with all questions together and your recommended answer for each, and write nothing until you have the answers.

## 3. Write the plan

Path, relative to the repo root: `plans/<plan-name>/<plan-name>-v<N>.md`. `<plan-name>` is short kebab-case (or the user's name for it), shared by the folder and the file. A new plan starts at `-v1`. Revising an existing plan means writing the next `N` beside it, starting with `Supersedes: <plan-name>-v<N-1>.md` and a one-line summary of the change. Never overwrite a version or write into another plan's folder.

```markdown
# <Goal>

Written and executed by gated-run. To resume a stopped run: `/execute-plan <this file's path>`.
Executor: run steps in order, one at a time, in the current working directory; run each self-check; at each gate spawn a fresh evaluator and wait for it; log everything; never skip a gate; no worktrees, no git write commands.

## Context
Files to read first, current state, verified facts with `path:line` or command output.

## Assumptions
- <default taken instead of asking> — confirmed by: <what would confirm it>

## Constraints and non-goals
Sequential execution in the current working directory; no parallel agents, no worktrees, no git write actions (the user branches, commits and pushes). Not touched: <paths and areas>.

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
- [ ] <criteria for the goal as a whole>
- [ ] Full build/test of the touched code: <command>
- [ ] Non-goals untouched: <check, e.g. `git diff --stat` lists only the planned files>
Max retries: 2

## Progress log
Status: In progress
```

- With one milestone, leave out `### Gate M1`. The final gate is the only gate.
- Gate criteria must be decidable mechanically by an agent that sees only the plan and the files, with no judgment calls.
- Each step is self-contained: repeat identifiers instead of writing "the function from earlier". Mark new identifiers as new.
- Leave out time estimates, motivation and tutorials.
- If a step can't be written concretely, a doubt is still open. Settle it under section 2.

If the user asked for a plan only, stop here and give the path. Otherwise start executing at once.

## 4. Execute

**Steps.** Before the first step, log the start date. Then, for each step in order:
1. Make the change.
2. Run the self-check. If it fails, read the actual error before changing anything, then fix and re-run, up to 2 attempts. If it still fails, treat it as a heavy block.
3. Log one line with the self-check's actual result.

**Gates.** At each gate, spawn a fresh agent. Never give it your transcript or reasoning. Give it the plan path, the gate name and read access to the working directory, and tell it:

> Evaluate `<gate>` in `<plan path>`. Re-run every check yourself and trust no claim in the progress log. Do not modify files or run git write commands. Return PASS or FAIL per criterion with the command output or `path:line` behind it, mark anything you could not check as NOT RUN, and end with an overall PASS or FAIL.

Wait for the result.
- **PASS:** log a checkpoint with the gate, its evidence and the files changed since the last checkpoint.
- **FAIL:** fix what failed and re-submit to a new fresh agent, up to `Max retries`. If it still fails, log a failure report (criterion, evidence, attempts), set `Status: Failed at <gate>` and stop.
- **No agent tool available:** evaluate the gate yourself from a fresh re-read of the plan and the files only. Log the result as `self-evaluated` and say so in the report.

After the final gate passes, set `Status: Complete`.

## 5. Deviations and heavy blocks

**Deviation.** When a competent engineer would confidently pick a low-risk default, take the strongest one, log it and continue. Examples: a renamed file or API with an obvious equivalent, an underspecified detail, a stale assumption with a straightforward fix, harmless reordering, typos. Log it as:

```
- Deviation: <what didn't match the plan>
  Resolution: <what you did instead>
  Why: <one line>
```

**Heavy block.** Stop, set `Status: Blocked at <step>`, log what is needed to continue and report, when:
- Interpretations differ materially and a wrong pick is costly to undo.
- Credentials, access or external resources are missing and nothing can replace them.
- The plan contradicts the codebase and fixing it means a redesign, not an adaptation.
- The next action is destructive or irreversible beyond the plan's files: deleting data, migrations on shared systems, deploys, sending messages, publishing, payments.
- Continuing would change scope, touch a non-goal, or upgrade or swap a pinned dependency.

If independent steps remain after a block, say that they could proceed, but don't reorder the plan.

**Git.** Leave every change uncommitted. Never create or enter a worktree. Never run git commands that change state (`branch`, `checkout`, `switch`, `add`, `commit`, `stash`, `reset`, `restore`, `merge`, `rebase`, `cherry-pick`, `tag`, `pull`, `push`) or open PRs. Read-only git (`status`, `diff`, `log`) is fine. If the plan has a git step, skip it and log `Skipped — git left to user`.

## 6. Report

Report once, when the run ends:
- the plan path and the final status;
- each gate's result with its key evidence;
- the assumptions and deviations the user should review;
- if the run stopped, exactly what is needed to continue. `/execute-plan <path>` resumes from the last checkpoint.
