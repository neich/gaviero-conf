---
name: recap
description: Explain briefly what this conversation was for and what came out of it, at two levels - plain language for a user (what, why, pitfalls, possible improvements) and a short technical version for a developer. Compares the work with the project memory - decisions that follow it, go against it, or are explained by it. Ends with the questions and decisions still open for the user. Use after a long or complex session, when the user has lost the thread or asks for a recap, a summary of the work done, or "what did we just do and why".
argument-hint: "[part or topic to focus on]"
---

# Recap the conversation

The user has lost the thread of a long piece of work. Explain what it was for and what came out of it, twice: in plain language, then for a developer. The reader is a person who wants to understand, not an agent that has to continue the work.

Focus asked for by the user (empty means the whole conversation): $ARGUMENTS

## 1. Go back over the conversation

Start at the user's first message and settle these four things:

- **Goal:** what the user wanted in the end. If it changed on the way, take the last version and note what changed it.
- **Result:** what exists now that did not exist before. Something tried and then dropped is not a result.
- **State of each result:** done and checked, done but not checked, or not done. Judge by what was run in the conversation, not by how sure the messages sound.
- **Left over:** known problems, questions that never got an answer, and anything the user still has to do or decide.

## 2. Look at the files you will name

Open them, read only. The user may have rejected or changed an edit after it was made. Where a file and the conversation disagree, report what is in the file and say that it differs.

Do no other work: no edits, no fixes, no new files. If you find a problem, put it in the recap.

## 3. Compare the work with the project memory

Gaviero keeps notes from earlier work. Collect the ones that bear on this conversation from two places:

- the `<project_memory>` blocks in the conversation, which the agent saw while it worked;
- gaviero `memory_search`: one search for the goal and one for each main decision.

First set aside the notes that this conversation produced. Gaviero stores notes after every turn, so a decision taken here comes back as a memory. A note that describes something done in this conversation is not earlier knowledge.

Sort the rest, and keep only the notes that change how the reader sees the work:

- **Followed:** the work agrees with the note. Write "because of" only if the conversation shows that the note was used; otherwise write "in line with".
- **Went against:** the work contradicts the note. Say whether the conversation gave a reason or nobody brought the note up. The note may be out of date, so leave it to the user to settle.
- **Background:** an earlier problem, limit or attempt that explains why the work matters, or that makes a pitfall more or less serious.
- **Now outdated:** the work made the note untrue.

Only read the memory: don't flag or change notes.

## 4. Write the recap in the chat

Use this shape. Leave out a part that has nothing in it.

```
**Goal:** one or two sentences.

## In plain words
**What was done:** …
**Why:** …
**Earlier decisions and lessons:** …
**Watch out for:** …
**Could be improved:** …

## For developers
**How it works now:** …
**Main changes:** file - what changed and what for
**Decisions:** what was chosen, over what, and why
**Project memory:** followed / went against / background / now outdated - the note (ref, date) and what it means here
**Checked / not checked:** …

## For you to decide
1. **The question?** What each option means for you; recommended: … because …
```

- **In plain words**, at most 180 words. Write for someone who uses the result and does not read code: say what it does for them, with no file or function names. Explain a technical word in a few words if you can't avoid it.
- **For developers**, at most 240 words. Give the least detail that makes the work understandable: the main flow, at most five changes grouped by purpose, and the decisions that would surprise a newcomer. No code blocks.
- Order both by importance, not by the order in which things happened. Mention a dropped attempt only where it explains a decision.
- **Watch out for** and **Could be improved** hold at most three points each, the ones that matter most to the user. Put "(new)" after a point that comes from neither the conversation nor the memory.
- **Earlier decisions and lessons** holds at most three points: what this work follows, goes against or makes outdated, and why that matters to the user. A conflict comes first.
- **Project memory** holds at most four notes. If none bears on the work, or you could not search the memory, say which.
- The developer part adds the technical side of a problem already named in plain words; it does not explain the problem again.
- **For you to decide**, at most 120 words, always comes last: at most four numbered questions, the most urgent first, in plain words. After each question, one sentence gives the options and the recommendation. Take them from questions the user never answered, choices the agent made without asking, conflicts with the memory, and known problems that need a yes or no.
- Leave out what the user has already settled, and what an agent could find out without the user. Recommend an option only if something in the conversation, the files or the memory supports it. If nothing is open, write "Nothing is waiting for your decision."
- The other parts say what the problem is; only this last one asks the user to choose. An improvement that is asked about here is left out of **Could be improved**.
- If the start of the conversation is missing, or you have only a summary of it, say so in one line above the goal, and don't guess what was in it.
