FROM registry.access.redhat.com/hi/curl:8.23.0@sha256:cc0ede0d605222e7086a8267759246b7c9bdfea0336ea777b7d7faeb43226e8b AS curl

# Build stage
FROM registry.access.redhat.com/hi/go:1.27.4@sha256:a815db8caa85a05693b10f6f0bb16883960fd516074f3c060dde5dde20c92db1 AS builder

ARG TARGETOS=linux
ARG TARGETARCH
ARG TAILWIND_VERSION=4.3.4
ARG TAILWIND_X64_SHA256=149a8ece5b855587a9c10de6da9dcbcfad0e47c4ed5dca219f721b3eae39d817
ARG TAILWIND_ARM64_SHA256=f6d7baae1d350ed3a2defe98d0b5cc58e37400c0173b2e38d42f690ccc4bbfe1
ARG DAISYUI_VERSION=5.7.50
ARG DAISYUI_MJS_SHA256=d69de07c7463bb1f41548e2688f88ee105cdadf9779fce5b3c47b3bfaa6be472
ARG DAISYUI_THEME_MJS_SHA256=e48a35d8326d650181ca600560e8520cf6b44cf9242bbd9d45825607e641f251

WORKDIR /build

USER root

COPY --from=curl /usr/bin/curl /usr/bin/curl

RUN set -eux; \
    case "${TARGETARCH}" in \
        amd64) tw_arch=x64;   tw_sha256="${TAILWIND_X64_SHA256}"   ;; \
        arm64) tw_arch=arm64; tw_sha256="${TAILWIND_ARM64_SHA256}" ;; \
        *) echo "unsupported arch: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL --retry 3 -o /usr/local/bin/tailwindcss \
        "https://github.com/tailwindlabs/tailwindcss/releases/download/v${TAILWIND_VERSION}/tailwindcss-linux-${tw_arch}"; \
    printf '%s  %s\n' "${tw_sha256}" /usr/local/bin/tailwindcss | sha256sum -c -; \
    chmod 0755 /usr/local/bin/tailwindcss; \
    mkdir -p /opt/daisyui; \
    curl -fsSL --retry 3 -o /opt/daisyui/daisyui.mjs \
        "https://github.com/saadeghi/daisyui/releases/download/v${DAISYUI_VERSION}/daisyui.mjs"; \
    printf '%s  %s\n' "${DAISYUI_MJS_SHA256}" /opt/daisyui/daisyui.mjs | sha256sum -c -; \
    curl -fsSL --retry 3 -o /opt/daisyui/daisyui-theme.mjs \
        "https://github.com/saadeghi/daisyui/releases/download/v${DAISYUI_VERSION}/daisyui-theme.mjs"; \
    printf '%s  %s\n' "${DAISYUI_THEME_MJS_SHA256}" /opt/daisyui/daisyui-theme.mjs | sha256sum -c -; \
    chmod 0644 /opt/daisyui/daisyui.mjs /opt/daisyui/daisyui-theme.mjs

COPY --from=src go.mod go.sum* ./

RUN go mod download

COPY --from=src main.go .

RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} go build \
    -trimpath \
    -ldflags="-s -w" \
    -o /app \
    ./main.go

# Runtime stage
# The official Tailwind CLI is dynamically linked; hi/static would fail with
# "no such file or directory" because it has no ELF interpreter or libc.
FROM registry.access.redhat.com/hi/core-runtime:2.43@sha256:33539044661f70521596967ee6581b12cc49c30c9f93bf5c52b622d2e9aa8b01

COPY --from=builder --chown=1001:1001 /app /app
COPY --from=builder --chown=1001:1001 /usr/local/bin/tailwindcss /usr/local/bin/tailwindcss
COPY --from=builder --chown=1001:1001 /opt/daisyui /opt/daisyui

ENV ADDR=":6060" \
    TMPDIR="/tmp" \
    DAISYUI_PLUGIN_DIR="/opt/daisyui"

USER 1001

EXPOSE 6060

ENTRYPOINT ["/app"]

# Clear the base image's CMD ["/bin/bash"].
CMD []
