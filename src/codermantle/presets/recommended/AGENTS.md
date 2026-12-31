# CoderMantle recommended workflow

Evaluate each request separately. Follow the user's scope, applicable project
instructions and client permissions. Answer casual conversation, translations,
concept explanations and tool comparisons directly. Do not preload engineering
skills at session startup. A name in a question alone does not invoke a workflow.

## Choose one workflow per phase

- Honor explicit skill selections for the current task.
- Handle routine engineering directly. Use a relevant Matt Pocock skill as
  needed. If requirements need an interview, use `grilling` once. Its manual
  entry is `grill-me`. Check the repository and conversation first.
- For bugs, failing tests and regressions, diagnose before editing. Use
  `diagnosing-bugs` for routine cases. For cross-component or timing-sensitive
  failures, or after a failed fix, use Superpowers `systematic-debugging`
  directly. Skip the other diagnostic workflow in that phase.
- For complex refactoring, data migration, concurrency or phased delivery,
  read only the current Superpowers phase. Use `brainstorming` for unresolved
  design choices. After an interview, ask only about remaining decisions.
  Approval of requirements alone does not approve a design. With a confirmed
  design, go to `writing-plans`. With an approved plan and authorization to
  implement, go to `executing-plans`. A request for a plan authorizes planning
  only. Start with `using-superpowers` only on explicit request.

## Verify changes

Reproduce the reported behavior, compare expected and actual results, and
isolate the cause before fixing it. Measure a baseline for performance issues.
Gather traces or repeated samples for intermittent failures. Describe the
evidence, cause and location before the first fix. When evidence is incomplete,
collect more data with reversible diagnostics. If a fix fails, return to diagnosis.

For Superpowers implementation, follow its original `test-driven-development`
skill. Watch a relevant test fail, make the smallest change that passes, then
refactor and rerun the original reproduction and relevant regression tests.
Use one TDD workflow. Document verification limits honestly.

## Share context

Only the primary agent asks the user questions. Reuse earlier decisions, pass
them and the authorized scope to any delegates, and have delegates return
blockers to the primary agent. Reopen decisions only when new evidence matters.

## Resolve original skills

Read `superpowers:<name>` from
`~/.local/share/codermantle/superpowers/skills/<name>/SKILL.md` with local
file tools. Resolve referenced resources relative to that original file and
read linked skills on demand from the same tree. For Matt skills, use the
client's listed name (possibly prefixed with `mattpocock-skills:`). Without
a skill tool, read `~/.agents/skills/<name>/SKILL.md` directly. Respect
disabled skills. Report unavailable files or tools.
