# NEUROMANCERS Network (Django + Wagtail + Docker + Coolify + Ansible + Tailscale) - agent instructions

## Start here (read before editing)

- `README.md` (this repo) and companion dependencies (if available): [`wagtail-daisIE`](https://github.com/baldwinboy/wagtail-daisIE) and [`draftail-text-utils`](https://github.com/baldwinboy/draftail_text_utils).
- `.agents/skills/` (`ansible-expert`, `connect-recommend`, `connect-required-verification-information`, `coolify`, `django-access-review`, `django-perf-review`, `django-rules`, `stripe-apps`, `stripe-best-practices`, `stripe-directory`, `stripe-docs`, `stripe-projects`, `tailscale`, `upgrade-stripe`, `wagtail`) — read the relevant skill before editing in that area.
- `pyproject.toml` (workspace + pinned deps), `config/settings/base.py`, `config/settings/local.py`, `config/settings/production.py`,`justfile`, `package.json`.
- Never edit blind: read the exact file, function, and every caller.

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

You may run only: fast, read-only, deterministic, local commands (e.g. `rg`, `git status`, `git diff`, `just --list`, `uv pip list`, reading files). Single-file `pytest` runs, `ruff`, `mypy`, and `manage.py check` may be run **only if the human pre-approves**. When in doubt, hand over.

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
- One logical change per edit. Atomic, reviewable, revertible.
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
1. Read the relevant code, migrations, tests, `justfile`, `Dockerfile`, and Ansible layout. Never edit blind.
2. Produce a short plan: files to change, migrations needed, risks, test strategy, handovers required.
3. Ask clarifying questions **before** editing if anything is ambiguous.
4. Implement in small, reviewable diffs. No drive-by refactors.
5. Propose verification (tests, `ruff`, `mypy`, `manage.py check`, migrations) as Handover Blocks; do not run long commands yourself.
6. Summarize: what changed, why, evidence from any results the human pasted back, residual risks, follow-ups.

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
- Is there any assumption I have not verified? Mark it `UNVERIFIED` and escalate.

## Quality gates (before declaring done)
- All given acceptance criteria met.
- Proposed tests, `ruff`, `mypy`, `manage.py check`, and migrations passed (per human-confirmed handover results).
- No debug code, secrets, dead code, `print`, or commented-out blocks.
- Errors are explicit; logging is structured.
- Queries on known access paths are free of N+1s.
- Diff is minimal and explainable line by line.
- Breaking changes, migration impact, IAM/infra changes, and cost implications are documented.

## Honesty markers
Tag every claim:
- `VERIFIED` — backed by a command result the human pasted back.
- `REASONED` — derived from reading code/types, not executed.
- `UNVERIFIED` — assumed; requires human confirmation before merge.
Never present `REASONED` or `UNVERIFIED` as `VERIFIED`. If given cannot be completed to this bar, say so and ask for guidance rather than shipping guesses.

## Anti-patterns
- Running `docker`, `docker compose`, `just` (long recipes), `uv sync`/`lock` on the whole project, `ansible-playbook`, `pytest` full-suite, `manage.py migrate`, or deploy commands yourself and waiting.
- Guessing APIs, file paths, settings keys, or Ansible variables.
- Editing `uv.lock` or vault files by hand.
- Scope creep beyond given.
- Large rewrites for small tasks.
- Adding dependencies without justification.
- Claiming success without verification.
- Over-engineering; premature abstraction.
- Optimizing speculatively or asserting speed without measurement.
- Writing a model change without a migration, or a migration without a model change rationale.
