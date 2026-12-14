# syntax=docker/dockerfile:1

# Build stage: install dependencies, collect static assets and compile
# translations. Runtime secrets are not available here, so both commands use
# config.settings.build.
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim@sha256:7cf77f594be8042dab6daa9fe326f90962252268b4f120a7f5dccce4d947e6c1 AS python-build-stage

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0

ARG APP_HOME=/app

WORKDIR ${APP_HOME}

ENV PATH="${APP_HOME}/.venv/bin:$PATH"

RUN apt-get update && apt-get install --no-install-recommends -y \
  build-essential \
  libpq-dev \
  gettext \
  && rm -rf /var/lib/apt/lists/*

# Requirements are installed here to ensure they will be cached.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY . ${APP_HOME}

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev

RUN DATABASE_URL="sqlite:///:memory:" \
    DJANGO_SETTINGS_MODULE="config.settings.build" \
    python manage.py collectstatic --noinput

RUN DATABASE_URL="sqlite:///:memory:" \
    DJANGO_SETTINGS_MODULE="config.settings.build" \
    python manage.py compilemessages

# Keep runtime files only. Most of these are already excluded by
# .dockerignore; this is a belt-and-braces guard for any future exceptions.
RUN rm -rf \
    ${APP_HOME}/.agents \
    ${APP_HOME}/.devcontainer \
    ${APP_HOME}/.github \
    ${APP_HOME}/backups \
    ${APP_HOME}/compose \
    ${APP_HOME}/docs \
    ${APP_HOME}/go \
    ${APP_HOME}/infra \
    ${APP_HOME}/node_modules \
    ${APP_HOME}/tests \
    ${APP_HOME}/.actrc \
    ${APP_HOME}/.dockerignore \
    ${APP_HOME}/.editorconfig \
    ${APP_HOME}/.env.example \
    ${APP_HOME}/.gitattributes \
    ${APP_HOME}/.gitignore \
    ${APP_HOME}/.pre-commit-config.yaml \
    ${APP_HOME}/.python-version \
    ${APP_HOME}/.readthedocs.yml \
    ${APP_HOME}/docker-bake.hcl \
    ${APP_HOME}/justfile \
    ${APP_HOME}/package-lock.json \
    ${APP_HOME}/package.json \
    ${APP_HOME}/pyproject.toml \
    ${APP_HOME}/uv.lock \
    ${APP_HOME}/.node-version \
    ${APP_HOME}/.stylelintignore \
    ${APP_HOME}/AGENTS.md \
    ${APP_HOME}/CONTRIBUTORS.txt \
    ${APP_HOME}/README.md \
    ${APP_HOME}/ROADMAP.md \
    ${APP_HOME}/merge_production_dotenvs_in_dotenv.py \
    ${APP_HOME}/neuromancers_network.code-workspace \
    ${APP_HOME}/skills-lock.json \
    ${APP_HOME}/stylelint.config.mjs \
    ${APP_HOME}/daily/pyproject.toml \
    ${APP_HOME}/getpronto/pyproject.toml \
    ${APP_HOME}/whereby/pyproject.toml \
    ${APP_HOME}/neuromancers_network/conftest.py

RUN find ${APP_HOME} -path ${APP_HOME}/.venv -prune -o \
    -type d -name __pycache__ -prune -exec rm -rf {} +
FROM ghcr.io/bitwarden/bws:2.1.0@sha256:3927158c53ac5a17d6cbe59fc3e1353e426f168bf246dbfe3668f6de5eaa107f AS bws-cli

# Container scripts are staged once so the run stage needs a single COPY.
FROM scratch AS scripts

COPY --chmod=0755 compose/production/django/entrypoint /entrypoint
COPY --chmod=0755 compose/production/django/start /start
COPY --chmod=0755 compose/production/django/start-init /start-init
COPY --chmod=0755 compose/production/django/celery/worker/start /start-celeryworker
COPY --chmod=0755 compose/production/django/celery/beat/start /start-celerybeat

FROM python:3.14-slim-bookworm@sha256:3fe1a0b6c2d6b2ebb572906cdabeca75aeb558c0c17db5ffefbcf8094871c32b AS python-run-stage

ARG APP_HOME=/app

WORKDIR ${APP_HOME}

RUN addgroup --system --gid 10000 django \
  && adduser --system --uid 10000 --ingroup django --home /home/django django \
  && mkdir -p /home/django /var/log/django /var/lib/bootstrap \
  && chown -R django:django /home/django /var/log/django /var/lib/bootstrap

RUN apt-get update && apt-get install --no-install-recommends -y \
  ca-certificates \
  libpq5 \
  && rm -rf /var/lib/apt/lists/*

COPY --from=bws-cli /bin/bws /usr/local/bin/bws

COPY --from=scripts /entrypoint /start /start-init /start-celeryworker /start-celerybeat /

COPY --from=python-build-stage --chown=django:django ${APP_HOME} ${APP_HOME}

# Bake the validated source revision into the image so /api/health can prove
# which commit is running. CI passes this as a build argument.
ARG GIT_COMMIT_SHA=unknown
ENV GIT_COMMIT_SHA=${GIT_COMMIT_SHA}
LABEL org.opencontainers.image.revision=${GIT_COMMIT_SHA}

ENV PATH="${APP_HOME}/.venv/bin:$PATH"

# Management commands (bootstrap, Celery, checks) must never fall back to the
# developer settings, which import dev-only packages absent from this image.
ENV DJANGO_SETTINGS_MODULE=config.settings.production

EXPOSE 5000

USER django

ENV PYTHONDONTWRITEBYTECODE=1
ENV MALLOC_ARENA_MAX=2

ENTRYPOINT ["/entrypoint"]
