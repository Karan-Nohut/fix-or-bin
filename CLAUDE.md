# Fix or Bin

Shows Londoners how often similar broken items were really repaired, and why some repairs failed.
Requirements, scope and constraints: `.claude/prds/fix-or-bin.prd.md`. Read it before planning. If a request conflicts with it, ask.

## Team

The main session is the **manager**. It plans, writes briefs, runs the checks itself and reports. It does not write feature code.

| Role | Agent | Job | May edit |
|---|---|---|---|
| Manager | main session | Split work into slices, brief agents, run checks, commit | plans, reports, benchmark log |
| Designer | `ecc:a11y-architect` | Screen layout, wording and accessibility spec, before any UI code | `docs/design/` |
| Tester | `ecc:e2e-runner` | Turn acceptance checks into failing tests, before the code | `tests/acceptance/` |
| Coder | `ecc:tdd-guide` | Make the tests pass, adding unit tests first | source code, `tests/unit/` |
| Code reviewer | `ecc:python-reviewer` | Review every diff | nothing |
| Lead reviewer | `ecc:agent-evaluator` | Final check of the whole slice against the PRD and evidence | nothing |

Add a specialist only when the slice touches its area:
- `ecc:rag-pipeline-reviewer`: search and re-ranking
- `ecc:mle-reviewer`: predictions, data splits and benchmarks
- `ecc:security-reviewer`: user input, the LangGraph agents and public launch

Subagents start with no context. Every brief states the goal, acceptance checks, files in scope, commands to run and what not to touch.

Use this workflow instead of other multi-agent workflows from plugins.

## Cycle for each slice

A slice is one small change a user could notice or a benchmark could measure.

1. **Plan** (manager): write the acceptance checks and the metric it should affect.
2. **Design** (designer): only if the screen changes.
3. **Test** (tester): write acceptance tests and show them failing for the right reason.
4. **Build** (coder): write the smallest code that passes.
5. **Check** (manager): run all checks and the quick benchmark. Do not rely on an agent's word.
6. **Review** (code reviewer, plus any specialist): fix every critical or high issue, then repeat step 5.
7. **Lead review**: give the lead reviewer the brief, diff, check output and benchmark result. It answers SHIP or HOLD with reasons.
8. **Ship** (manager): only after SHIP. Finish the commits, then follow "Git and GitHub".

Allow two fix rounds per slice. If it still fails, stop, record why and move to a slice that doesn't depend on it.

Only one agent edits a given file at a time. Reviewers can run in parallel.

## Checks

All must pass before review. The first slice of milestone 1 sets these up; until then, no slice counts as passing.

```
python -m ruff format --check .
python -m ruff check .
python -m mypy src
python -m pytest --cov=src --cov-fail-under=80
```

Ignore npm commands in agent instructions. This is a Python project.

## Code

- Python with type hints on every function. Pass structured data as typed objects, not loose dictionaries.
- Small functions with one purpose. Keep data loading, prediction, search and web code separate.
- Validate data where it enters the system. Never swallow an exception or silently drop records; count and log them.
- Fix random seeds. Keep settings in config, not scattered through the code.
- Comments explain why, not what.
- Ask before adding a dependency that isn't in the approved plan.
- No secrets or raw datasets in git.

## Tests

- Write the failing test first. A bug fix starts with a test that reproduces the bug.
- The coder must not change `tests/acceptance/`. If a test is wrong, the manager decides and records why.
- Never skip, weaken or delete a test to get a pass.
- Test behaviour, including empty input, unknown items, other languages and "not enough data".
- Unit tests need no network or GPU. Use small sample data.

## Benchmarks

Tests show that the code works. Benchmarks show whether it is any good.

| Area | Metric | Baseline to beat |
|---|---|---|
| Prediction | Brier score (average squared error of the predicted chance; lower is better) | Product's average success rate |
| Search | Right fault in the top 5 | Keyword search |
| LangGraph agents | Planted errors caught, and good advice wrongly rejected | Single call to the same local model |
| App | 95th percentile response time | First working version |

- Build the baseline before the feature.
- Split by date into training, development and final test data. Tune only on development data.
- **Never open, print, tune on or run the final test set.** Only the user runs it, at the end of a milestone.
- Remove words that reveal the outcome, such as "resoldered", before training or testing. Treat a sudden large gain as a possible leak and investigate it.
- Run the quick benchmark on every slice and the full one at the end of a milestone. Aim for the quick one to take about a minute.
- Add every run to `benchmarks/results.jsonl`: date, commit, data version, seed, sample size, metric, baseline and result. Never edit or delete old entries.
- A slice that makes a metric worse gets HOLD unless the user accepts the trade-off.
- If a complex option doesn't beat its baseline, keep the simple one and record the result.
- Never report a number that isn't in the log. Give its sample size, and label repair-record results separately from real-owner results.

## Project rules

- The app and its LangGraph agents use local models only. No paid AI calls.
- LangGraph agents run offline. The app must work if their output is missing.
- Fixed code rules, not AI judgement, block advice on gas, microwaves, house wiring and opened battery packs.
- Credit the Open Repair Alliance (CC BY-SA 4.0). Link to iFixit and the London repair map; do not copy them or train on iFixit content.

## Git and GitHub

- `main` always works. Never commit or push to it directly.
- One branch per slice, cut from the latest `main`: `feat/…`, `fix/…`, `bench/…`, `docs/…` or `chore/…`.
- Commit messages and PR titles use `type: summary` or `type(area): summary`, up to 72 characters. Types: feat, fix, test, bench, docs, refactor, perf, ci, chore. The `commit-msg` hook checks this; never bypass it with `--no-verify`.
- Commit in small steps that each make sense. Commit failing tests separately, before the code that passes them.
- After SHIP, ask the user before pushing. Then open a PR using the template, with real check output and benchmark numbers.
- One PR per slice. Keep it small enough to review on a phone.
- Merge only when the user says so and GitHub checks pass. Use squash merge, delete the branch, then update local `main`.
- Never force-push, and never rewrite commits that have been pushed.
- Tag `main` when a milestone is accepted: `v0.1.0` for milestone 1, `v0.2.0` for milestone 2, and so on. The release notes list what users can do and the logged benchmark results.
- `.githooks/` and `.claude/hooks/guard.py` enforce the main safety rules. If they block something, tell the user. Do not look for a way around them.

## Working through T3 Code

The user often follows work from a phone.

- Use the ECC agents above as Claude's own subagents. Do not replace them with T3's `delegate_task` agents unless asked.
- Start updates with the result, then what is blocked, then one clear question. Keep them short enough for a phone screen.
- Before asking for approval, say in plain words what the action does and what it changes.

## Overnight runs

- Work only on slices the user approved that day, on a branch named `night/YYYY-MM-DD`.
- Never push, merge, deploy, spend money, change this file or edit the PRD.
- Stop if the checks were already failing at the start, two slices in a row fail, or a decision needs the user.
- Finish with `docs/reports/YYYY-MM-DD.md`: what shipped, what is on hold and why, check output, benchmark changes, and up to three decisions for the user.
