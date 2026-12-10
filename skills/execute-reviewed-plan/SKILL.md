---
name: execute-reviewed-plan
description: Use when an approved implementation plan calls for checkpointed execution, isolated work or explicitly delegated tasks.
---

# Execute a reviewed plan

1. Read the approved plan, acceptance criteria and applicable repository
   instructions. Check the current branch and working tree. Follow
   [branch selection](../../DEVELOPMENT.md#branch-selection); a checklist
   is not permission to change branches underneath someone else's work.
2. If the plan requires isolation, run `git worktree list` first. Use a
   clean worktree for the intended topic branch. For a new topic branch,
   the Git command is `git worktree add -b <topic> <unused-path> <base>`.
   Check its HEAD and status. Leave unrelated edits, private inputs and
   caches in the original checkout. Run baseline tests in the isolated
   checkout and record any pre-existing failures.
3. Execute tasks inline by default. If delegation is explicitly selected,
   assign independent tasks with a stated test and a single writer per
   worktree. The contributor integrating the work checks each diff and runs
   the combined tests. A worker's completion message is not verification.
4. For each task, record the affected files, tests and result in the plan.
   Keep incomplete work open. If a blocker changes the approved scope,
   record it and seek a decision rather than silently dropping a requirement.
5. Check every acceptance criterion against the final diff and test results.
   Where independent review is required, use a reviewer who did not implement
   the change; the reviewer reports findings rather than editing the work.
   Apply the [quality gate](../assertive-quality-gate/SKILL.md). Commit, push,
   merge or remove a worktree only when authorized.
