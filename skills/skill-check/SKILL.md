---
name: "skill-check"
description: "Test a skill change before keeping it. Renders the skill the way gaviero does, runs the old and new versions on a small throwaway task at least 3 times each, and counts what the agent did. Also holds the rules for writing skills. Use when creating or editing a skill, or when asked whether a skill works."
---

# Check a skill change

A skill edit that reads well can do nothing, or break the rule next to it. Judge it by what agents do with it, not by how it reads.

`skill_check.py` below means `python3 <this skill's base directory>/scripts/skill_check.py` (`python` on Windows). `--help` lists every option.

## 1. Rules for writing the change

- Say what the agent must do, in the order it must do it. Name a file it needs, with its path, in the first step.
- Describe a failure instead of quoting an example of it, and don't spell out a forbidden command: agents copy the example and run the command.
- Stronger words ("MUST", capitals) are not a fix. Move the rule to the step where it applies, or make it a check with visible output. A silent "check that…" tends to be skipped.
- When you shorten a skill, list its conditions and exceptions first and confirm each one survived.
- Gaviero loads only the skills the user names. A skill that builds on another must tell the agent to read that file.
- Gaviero erases a dollar sign followed by a name, unless the skill declares that argument. Write environment variables as `${NAME}`.
- Add a rule only for a failure you have seen, and prefer changing a rule to adding one.

The first four come mostly from small tests in one project (github.com/pbakaus/impeccable): good defaults, not laws. In our own first test, naming the file in `gated-plan-strict` made no clear difference: opened in 8/10 runs before and 10/10 after on Sonnet, 3/3 both ways on Opus.

## 2. Render it (always; free)

`skill_check.py render <SKILL.md> "<arguments>"` prints what the agent receives and warns about erased names. Read the part you changed. For a typo or a plain clarification, stop here.

## 3. Compare versions (when the change should alter behaviour)

1. **State the claim** as something visible in a run: a file opened, a command run, a file written, a line in the output. If you can't, there is nothing to test: say so.
2. **Get the old version** into scratch, in a folder with the skill's name: `git -C <repo> archive HEAD skills/<name> | tar -x -C <scratch>/<dir>`. For a new skill, use `--arm none=` as the old version; it runs the task with no skill.
3. **Build a small fixture and a task** in scratch: the few files needed, and the message a user would type after the skill's name. The task must give the old version a real chance to fail. Don't mention the test in the task, the fixture or the folder names; the agent sees its path.
4. **Write the checks before you see results**, as regular expressions over the event lines (`TOOL <name> <ok|error> <input>`, `SAID <text>`, `FILE <new|changed|deleted> <path>`). Include one or two for neighbouring rules the edit could break.
5. **Pilot with `--runs 1`**, and read the events of every arm. Fix the fixture or the permissions if the agent was blocked by the setup.
6. **Run at least 3 per arm**, on the model the skill is used with. Add a weaker model if the strong one always succeeds.

```
skill_check.py run <out> --task task.txt --fixture <dir> --arm old=<old>/SKILL.md --arm new=<new>/SKILL.md --runs 3
skill_check.py count <out> --check 'opens the guide=^TOOL (Read|Bash) ok .*guide\.md'
```

`count` is free and takes several output folders, so add runs instead of repeating them, but only pool runs with the same setup. Runs use the user's Claude account: multiply the pilot's cost, and ask before going past about 5 USD.

The script's permission rules let the agent write only in its copy of the fixture, and read that copy, the skill's own folder and any `--read <dir>`. Add `--read <skills folder>` when the skill refers to other skills: gaviero makes that folder readable and lists it in the prompt. Never pass a folder that holds secrets. `--allow 'Bash(python3 *)'` lets it run programs, which can write anywhere: use it only when the skill needs it.

## 4. Read the result

- **Open the events of every run that missed a check** before explaining it. A check says that something didn't happen, not why; the fixture or the check itself may be at fault.
- A run that timed out, hit its budget or failed is not a miss. `count` leaves it out and says so.
- Small counts prove little. 0/3 against 3/3 is still p = 0.10; 0/5 against 5/5 is convincing; with 10 per arm, look for a gap of 6 or more. For anything less, say "no difference shown".
- Decide how many runs you will do, then stop. Adding runs until a gap appears finds gaps that aren't there.
- If the old version already passes, the change isn't needed for this task. Drop it, unless it costs nothing and you say that its effect is unproven.

Report the counts per arm and model, what the misses had in common, the cost, and what you did not test. Keep the runs in scratch, and leave the skill change uncommitted unless the user asks.
