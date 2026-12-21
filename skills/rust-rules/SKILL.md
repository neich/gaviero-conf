---
name: rust-rules
description: Rust mistakes that rustc and default clippy do not catch - text cut inside a character, tasks and child processes that outlive their owner, blocking work on async threads, failures that are only logged, false SAFETY claims, Windows differences, random hash order in output, settings files overwritten after a parse error. Use when writing, changing or reviewing Rust code, above all with tokio, child processes, unsafe or OS calls.
paths: ["**/*.rs", "*.rs", "crates/**"]
---

# Rust rules

The project's own instruction files, `[lints]`, `clippy.toml` and CI win over this skill. Unless asked, do not run `cargo fmt`, add lints, or change the edition, toolchain or dependencies.

## Text

1. **Cut text only at a character boundary.** `&s[..400]` panics when byte 400 is inside `é`. Use the project's truncation helper if it has one, else `&s[..s.floor_char_boundary(400)]` (check the MSRV) or `char_indices`.
2. **An offset is valid only in the string it came from.** Offsets found in `s.to_lowercase()` do not fit `s`. To step past a match, add the matched character's `len_utf8()`, not 1.

## Tasks

3. **Every spawned task has an owner that stops it.** Dropping a `JoinHandle` detaches the task; it keeps running. Use `JoinSet` or an abort-on-drop guard. If detaching is intended, say so in a comment.
4. **A producer notices when its receiver is gone.** `send().is_err()` fires only on the next event, which may never come. Race the wait against `tx.closed()` in `select!`.
5. **Check each `select!` branch for cancellation safety** in the docs of the installed version. Pin outside the loop any future that must survive an iteration.
6. **Blocking work goes through `spawn_blocking`:** SQLite, directory walks, model inference, hashing, large parses. Once started it cannot be aborted, so long jobs need their own stop flag.
7. **Hold no lock across `.await`, I/O or long computation.** Copy what you need and drop the guard. Clippy's `await_holding_lock` does not see `tokio::sync::Mutex`.

## Child processes

8. **Set `kill_on_drop(true)`** on every tokio `Command` whose owner can be cancelled. It kills only the direct child, not its descendants.
9. **End of output is not success.** Check the exit status or the protocol's final message. Read stdout and stderr at the same time, or a full pipe blocks the child.

## Failures

10. **A failed step changes the returned status.** A log line alone reports lost work as done. Use `let _ =` on a `Result` only when the failure is harmless.

## Unsafe and OS calls

11. **A `// SAFETY:` comment must be true, not just present.** Name the condition and who guarantees it. "Tests are single-threaded" is false under plain `cargo test`.
12. **No `env::set_var` in tests that share a process.** Pass the value as a parameter, or run the case in a child process.
13. **"Cannot open" is not "does not exist".** Access denied (`EPERM`, Windows `ERROR_ACCESS_DENIED`) means a process is alive. Convert ids with `try_from`: a negative pid makes `kill` target a group.
14. **Windows paths differ.** `canonicalize` returns a `\\?\` prefix and separators may be mixed. Normalise both sides before comparing or storing.

## Data and files

15. **Hash order must not reach output, prompts, files or scheduling.** `HashMap` and `HashSet` iterate in a different order each run. Sort first, or use `BTreeMap` or a `Vec`. This includes "take the first" and "take 20" from a set.
16. **A file that does not parse is not empty.** Only a missing file (`ErrorKind::NotFound`) is. Reading with `.ok()` and `unwrap_or_default()`, then writing back, deletes the user's other settings after one trailing comma. Return an error and leave the file alone.

## Before you finish

- For a bug, write the failing test first.
- Run `cargo check --all-targets`, the touched crate's tests, and clippy with the project's flags. No new warnings.
- In the summary, name every new dependency, `unsafe` block, `#[allow]` and detached task.

Partly adapted from [effective-rust](https://github.com/Altair-Bueno/effective-rust) (MIT OR Apache-2.0); rule 15 from [BeautifulRust](https://github.com/morganlinton/BeautifulRust) (MIT).
