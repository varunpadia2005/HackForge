## 1. Working Agreement with Codex

- **One task per branch, one branch per PR.** No task touches more than ~400 changed lines. If it needs more, split it.
- **Plan before code.** For every task, Codex first writes a short plan (files to touch, tests to add) and waits for approval on anything non-trivial.
- **Tests are part of the task.** No task is done without passing tests, `ruff`, and `mypy`.
- **No new dependencies** without asking and justifying.
- **No secrets in code.** Everything through env vars and `.env.example`.
- **Never fabricate data or endpoints.** If a site's structure is unclear, save the fixture and ask rather than guess.
- **Scrapers are tested against saved HTML/JSON fixtures**, never live sites, in CI.
- **Report format** at the end of each task: what changed, how to run it, what is not done, open questions.
- Never start the next task before the previous one is merged.

