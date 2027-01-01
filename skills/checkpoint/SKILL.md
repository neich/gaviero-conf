---
name: checkpoint
description: Recap a conversation that has become too complex and prepare it for a reset, so that a fresh agent can continue in the same tab. Gives the recap (what was done and why, compared with the project memory), everything the next agent needs, the open questions, and the ways the work could go on. Use when the user wants to clear the context and continue, or asks for a checkpoint, a hand-over, or a recap with a reset. For a recap only, use recap.
argument-hint: "[part or topic to focus on]"
---

# Checkpoint the conversation

A series of decisions and changes has become hard to follow. Write one reply with two readers: the user, who wants to see where the work stands and choose how to go on, and a fresh agent, who has to continue it. After the reset that agent sees this reply, the files and the project memory, and nothing else.

First read `${GAVIERO_ROOT}/.gaviero/skills/recap/SKILL.md` in full (`~/.gaviero/skills/recap/SKILL.md` if `GAVIERO_ROOT` is unset), unless its text is already in this prompt: gaviero loads only the skills the user names. If you can't read it, tell the user and stop. Follow all of it, then add the three parts below. Their limits come on top of the recap's.

Focus asked for by the user (empty means the whole conversation): $ARGUMENTS

A focus narrows the recap and the ways forward. **For the next session** always covers the whole conversation.

The order of the reply is: goal, **In plain words**, **For developers**, **For the next session**, **For you to decide**, **Ways forward**, and the closing lines.

## 1. For the next session

Write this part for the agent, under the heading `## For the next session`. At most 350 words, one line per item, with exact names and values. It holds what the files and the project memory don't show:

- **Rules from the user:** every limit, preference and choice they stated, including those for work that has not started.
- **Tried and dropped:** what it was and why it was dropped, with the error text word for word.
- **Values and reasons:** why each number, name or setting chosen here is what it is.
- **State:** the exact commands that reproduce or check the problem, with their last result; suspected causes, each marked confirmed or not confirmed.
- **Not done:** the steps agreed but not finished, in order.

Then go through the user's messages one by one, and add any request, limit or choice that is missing. Leave out detours that have nothing to do with the goal. Refer to an open question by its number instead of repeating it.

## 2. Ways forward

After **For you to decide**, write `## Ways forward`: the directions the work could take from here, for the user to choose from. At most 130 words, in plain words.

- Give two to four, lettered A, B, C, so that the user can answer "1 yes, B". They are different directions, not the steps of one plan: for example finish the current approach, make it simpler, replace a part of it, or stop here.
- For each, say in one or two sentences what the user gets and what it costs or risks.
- Include a direction that nobody raised in the conversation if the files, the memory or the problems found support it, and put "(new)" after it.
- Don't offer again what the user has ruled out, and don't turn a question from **For you to decide** into a direction.
- Recommend one, with the reason.

If the work is finished and nothing found in it calls for more, write "The work is finished; nothing needs to follow." instead.

## 3. Closing lines

End the reply with these lines, as they are:

> **To continue with a fresh agent in this tab:** press Ctrl+C with nothing selected, then Space to mark this exchange, then type `/handoff`. Gaviero should say that it carries 1 kept exchange. Your next message takes this checkpoint along. The old messages stay here for you to read, but the agent no longer sees them.
>
> **If an earlier exchange in this tab is still marked ★:** type `/keep clear` first. Then press Ctrl+C and go up to this reply with ↑ before you press Space.
>
> If something above is wrong or missing, tell me first and I'll write it again.
