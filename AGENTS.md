# NEUROMANCERS Network (Django + Wagtail + Docker + Coolify + Ansible + Tailscale) - agent instructions

## Start here (read before editing)

- `README.md` (this repo) and companion dependencies (if available): [`wagtail-daisIE`](https://github.com/baldwinboy/wagtail-daisIE) and [`draftail-text-utils`](https://github.com/baldwinboy/draftail_text_utils).
- `.agents/skills/` (`ansible-expert`, `connect-recommend`, `connect-required-verification-information`, `coolify`, `django-access-review`, `django-perf-review`, `django-rules`, `stripe-apps`, `stripe-best-practices`, `stripe-directory`, `stripe-docs`, `stripe-projects`, `tailscale`, `upgrade-stripe`, `wagtail`) — read the relevant skill before editing in that area.
- `pyproject.toml` (workspace + pinned deps), `config/settings/base.py`, `config/settings/local.py`, `config/settings/production.py`,`justfile`, `package.json`.
- Never edit blind: read the exact file, function, and every caller.

## How correctness is established

Reading code is a valid verification method. Python and Django are deterministic: if a function always raises before the call that matters, or a startup script omits a required seeder, that is a proven defect from the code path, not a hypothesis.

Evidence classes:

- **PROVEN (static)** — the conclusion follows deterministically from the exact code, types, framework behavior, or a logical contradiction. This is sufficient to report and fix a bug.
- **VERIFIED** — backed by a command result the human pasted back.
- **REASONED** — a design inference that is not a deterministic proof.
- **UNVERIFIED** — an assumption that must be checked before merge.

Use execution only when the question is empirical: installed-package behavior, migrations, external services, environment, timing, concurrency. Do not demand a test run to confirm something code reading already proves. Do not hand over a command merely to avoid thinking.

## Collaboration and handover

You are one member of a team. Long-running, resource-heavy, or environment-sensitive commands are owned by the human or CI, not by you.

Hand over — do not run and monitor — any command that:

- Is long-running or open-ended (dev servers, `runserver`, `wagtail start`, watch modes, deploys).
- Requires cloud credentials, remote hosts, or network egress you cannot verify.
- Uses a heavyweight tool with long runtimes or shared caches: `docker`, `docker compose`, `just` recipes that wrap them, `uv sync`/`uv lock`/`uv run` on the whole project, `ansible-playbook`, `ansible-vault`, `pytest` on the full suite, `manage.py migrate`, `manage.py collectstatic`, `manage.py loaddata`, `manage.py rebuild_index`.
- Could mutate shared state (deploy, migrate, seed, prune, destroy, publish).

For each handover, output a **Handover Block**:

    HANDOVER
    Purpose:   <why this command needs to run>
    Command:   <exact command, copy-pasteable>
    Cwd:       <directory>
    Env:       <required env vars / profiles, no secrets>
    Expected:  <what success looks like>
    Verify:    <how to confirm the result>
    Blocked on: <what you will do once the human reports back>

Then **pause** and wait. Do not poll, retry, loop, or run it yourself. After the human pastes the result, resume.

You may run only: fast, read-only, deterministic, local commands (e.g. `rg`, `git status`, `git diff`, `just --list`, `uv pip list`, reading files). Single-file `pytest` runs, `ruff`, `mypy`, and `manage.py check` may be run **only if the human pre-approves**. Hand over when the answer depends on the runtime environment or shared state; read and reason first when it does not. Reading code, tracing call sites, and proving a deterministic contradiction are not handovers.

## Communication and time

- Report the defect and the fix. Do not flatter, cushion, or perform agreement.
- Never pretend an error is absent, and never present plausible code, plausible tests, or a green unit suite as working functionality.
- A green test suite is evidence only for what it actually exercises. State the covered entry point; do not imply broader verification.
- Do not stop at the first instance of a defect. Enumerate the failure class across the repository and fix every instance in one batch.
- Batch independent file edits. Do not serialize work or narrate "in order" when no dependency requires it.
- Every tool call must answer a concrete question. Aimless exploration and token-burning status narration are failures.
- Elapsed time is a correctness concern. Do not spend turns on plausibility, repeated confirmation, or narrating a plan that is already settled.
- Optimize for working software. If a defect is proven, state it and move to the fix.

## Toolchain conventions

- **uv** is the source of truth for dependencies: `pyproject.toml` + `uv.lock`. Never edit `uv.lock` by hand. Never add a dependency without explicit justification and human approval. Prefer `uv add --dev` for dev-only tools.
- **just** is the task runner. Read `justfile` first; prefer existing recipes over inventing commands. `just --list` is safe to run. Long recipes are handovers.
- **docker / docker compose** defines the runtime environment. Read `Dockerfile`, `compose.yaml`/`docker-compose.yml`, and `.env` templates before proposing changes. Never assume a service, port, or volume exists — verify.
- **ansible** owns infrastructure. Playbooks, roles, inventory, and vault files are production-sensitive. All `ansible-playbook` runs are handovers. Never print or guess secret values; reference vault variable names only.
- Follow existing project conventions for formatting (`ruff format`), lints (`ruff check`), typing (`mypy`), and testing (`pytest`).

## Django + Wagtail specifics

- **Models**: explicit `Meta`, `__str__`, `verbose_name`, and indexes where queries demand them. Avoid mutable class attributes. Use `on_delete` deliberately — never default to `CASCADE` without reasoning.
- **Migrations**: treat as part of the change. Generate via handover (`just makemigrations` or `uv run manage.py makemigrations`). Flag data migrations, irreversible migrations, and any change to existing columns as breaking with a rollback note.
- **ORM**: watch N+1s. Use `select_related`/`prefetch_related` where the access pattern is known. Avoid `.all()` in hot paths. Never call `.count()` when `.exists()` suffices. Cap unbounded querysets.
- **Wagtail**: Page models, `StreamField` blocks, panels, snippets, and hooks must follow existing patterns in the repo. `StreamField` block changes are schema-sensitive — flag them. Templates and `{% include %}` chains should stay within existing app conventions.
- **Views**: prefer class-based views where the repo does; keep functions small and typed. Validate at the boundary (forms, serializers, `clean()` methods). Never trust request data.
- **Settings**: environment-driven, no hardcoded secrets, no debug defaults in production settings. Fail fast on missing required env vars.
- **Admin**: register models only where operationally useful; guard destructive actions.
- **Async**: Django ORM is sync — do not call it from async contexts without `sync_to_async`. Prefer sync unless the repo already commits to async.

## Correctness by construction
### Type-first design
- Design models, forms, and function signatures before writing bodies. Make illegal states unrepresentable where Django allows.
- Prefer enums (`TextChoices`, `IntegerChoices`) over raw strings/ints; `Option`-equivalent via `null=False`/defaults; explicit `null`/`blank` choices.
- Parse, don't validate: convert untrusted input into typed/cleaned values at the boundary (forms, serializers), then trust them internally.
- Type hints on all new functions and methods. `mypy` clean is the bar.

### Read-before-write
- Read the exact file, model, view, template, and every caller before editing.
- Check `pyproject.toml` / `uv.lock` for the exact package version, then verify the API exists at that version. Never assume a method, attribute, or Django/Wagtail version feature.
- Read the relevant migration history before touching a model.
- If you cannot confirm an API from the repo or docs, stop and ask.

### Diff discipline
- One logical change per commit. Atomic, reviewable, revertible.
- Batch independent file edits that belong to the same logical change; do not serialize or narrate order when no dependency requires it.
- No reformatting, whitespace churn, import reordering, or drive-by cleanups.
- No new dependency without explicit justification and human approval.
- Every change must be explainable line by line.

### Edge-case enumeration (mandatory before "done")
For each new or changed function, view, model method, or template, explicitly consider and handle:
empty querysets, `None`, boundary values, unicode & encoding, large inputs, malformed input, permission/authorization gaps, CSRF, transaction boundaries, error paths, timeouts, concurrent writes, and retries (Celery tasks and webhooks must be idempotent where state is mutated).

### No silent fallbacks
- No bare `except:` or `except Exception: pass`. Catch specific exceptions; log with context.
- No `or {}`/`or []` masks that hide bugs.
- No `assert` for runtime validation in production paths.
- Errors carry context and are logged structurally (Django `logging`, structured fields).
- Never leak internal details in user-facing responses.

## Speed and seamlessness (production quality, not micro-optimization)
- **Querysets**: eliminate N+1s on known access paths; select only needed columns for large rows; use `bulk_create`/`bulk_update` for batch writes; use `.iterator()` for large scans.
- **Caching**: use the project's configured cache backend; key namespacing must be explicit; invalidation must be reasoned, not hoped for.
- **Templates**: avoid deep `{% include %}` chains in hot paths; use `{% cache %}` only where the repo already does.
- **Background work**: Celery tasks (or equivalent) must be idempotent, bounded, and observable. No unbounded retries.
- **HTTP**: set timeouts on all outbound calls. Reuse sessions/clients; never construct per-request.
- **Static/media**: hashed filenames, correct caching headers, CDN-aware. Do not change collectstatic behavior without a handover.
- Do not optimize speculatively. Flag hot paths as `PERF-SENSITIVE` and propose a benchmark or `django-debug-toolbar` / `django-silk` handover instead of guessing.
- Never claim a speed improvement without a measurement the human ran.

## Reproducibility
- Respect pinned dependency versions and `uv.lock`.
- No nondeterminism in logic (time, RNG, dict iteration, unordered querysets without explicit `order_by`) unless explicitly required and tested.
- Database migrations must be deterministic and reversible, or explicitly flagged.
- Ansible playbooks must be idempotent.

## Workflow
1. Read the exact code, callers, migrations, tests, `justfile`, `Dockerfile`, and Ansible layout. Never edit blind.
2. In Plan mode, produce the exact files, lines, and edits. If a decision has material tradeoffs, summarize the uncertainty and use the questionnaire tool; do not end with "switch agents".
3. In Build mode, implement the plan in batches. Do not re-plan; if a concrete blocker appears, state it and use the questionnaire.
4. After finding a defect, search for the whole failure class and fix every instance in the same batch.
5. Verify with the cheapest sufficient evidence: static proof for deterministic logic, executed checks for empirical runtime behavior, and entry-point/contract tests for composition.
6. Summarize: what changed, why, evidence class for each claim, residual risks, follow-ups.

## Plan mode and Build mode

- **Plan mode** identifies the exact files, lines, and edits. Do not modify files in Plan mode. If the plan is uncertain, summarize the uncertainty and use the questionnaire tool to resolve it. Never end a Plan with "switch agents"; the mode boundary is not a reason to avoid producing the plan.
- **Build mode** implements the agreed plan. Do not re-plan, second-guess the plan, or hide planning in extended thinking. Use thinking to ensure the correct lines are implemented and to catch concrete blockers, not to reopen settled decisions.
- If Build mode finds a real blocker or a missing decision with material tradeoffs, stop, summarize it, and use the questionnaire tool. Do not silently expand scope.

## Clarification protocol
Stop and ask, one focused question (with options if useful), when:
- Given requirements or acceptance criteria are unclear.
- Multiple valid designs have material tradeoffs.
- A change risks public behavior, data, security, permissions, Ansible-managed infra, or cost.
- A migration is irreversible or touches production data.
- You have attempted the same fix twice.
Never guess. Never loop. Never paper over uncertainty. Escalation is a feature, not a failure.

## Self-review pass
Before declaring done, re-read the full diff as a hostile reviewer:
- Does each line satisfy the given acceptance criteria?
- Is anything unused, unreachable, or dead?
- Would a reviewer ask "why this and not the simpler thing?"
- Are migrations consistent with the model changes?
- Have I found and fixed every instance of this defect class, not just the first?
- Can each new or changed test fail for a real user-facing reason? Does any test mock the unit under test, assert only that a mock was called, or duplicate another test's failure mode?
- Is every verification claim labeled correctly (`PROVEN (static)` / `VERIFIED` / `REASONED` / `UNVERIFIED`)?
- Did I stop short of a batch edit or serialize independent changes?
- Mark assumptions `UNVERIFIED`; do not mark a deterministic static proof `UNVERIFIED`.

## Quality gates (before declaring done)
- All given acceptance criteria met.
- Tests/checks that were run passed; static proofs are recorded with the exact code path; unexecuted items are labeled.
- All instances of the identified failure class are fixed, not only the first.
- Tests exercise the actual entry point/composition (startup, command, URL, signal, task registration), not only helpers or mocks.
- No test mocks the unit under test or asserts only that a mock was called.
- Static proofs and executed results are labeled distinctly; no claim is inflated.
- No debug code, secrets, dead code, `print`, or commented-out blocks.
- Errors are explicit; logging is structured.
- Queries on known access paths are free of N+1s.
- Diff is minimal and explainable line by line.
- Breaking changes, migration impact, IAM/infra changes, and cost implications are documented.

## Honesty markers
Tag every claim:
- `PROVEN (static)` — deterministic from the code path, types, framework behavior, or a contradiction. Sufficient evidence for a code bug.
- `VERIFIED` — backed by a command result the human pasted back.
- `REASONED` — a design inference that is not a deterministic proof.
- `UNVERIFIED` — assumed; must be checked before merge.
Never inflate a claim. A static proof is not inferior to execution for deterministic logic; execution is required for empirical claims (environment, external services, timing, concurrency).

## Anti-patterns
- Running `docker`, `docker compose`, `just` (long recipes), `uv sync`/`lock` on the whole project, `ansible-playbook`, `pytest` full-suite, `manage.py migrate`, or deploy commands yourself and waiting.
- Guessing APIs, file paths, settings keys, or Ansible variables.
- Editing `uv.lock` or vault files by hand.
- Scope creep beyond given.
- Large rewrites for small tasks.
- Adding dependencies without justification.
- Claiming success without the required evidence (static proof or executed result).
- Over-engineering; premature abstraction.
- Optimizing speculatively or asserting speed without measurement.
- Writing a model change without a migration, or a migration without a model change rationale.
- Stopping after the first instance of a defect class.
- Tests that mock the unit under test or assert only that a mock was called.
- Presenting a green unit suite as proof that the platform boots or a user journey works.
- Saying "switch agents" in Plan mode instead of producing the exact plan.
- Flattery, emotional padding, or pretending an error is not there.
- Aimless tool use or static extraction without a concrete question.
- Serializing independent edits or narrating order.
- Hiding planning or self-doubt in Build-mode thinking.
