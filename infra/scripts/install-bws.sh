#!/usr/bin/env bash
# Install or update the Bitwarden Secrets Manager CLI.
#
# Shared by the Ansible playbooks and .github/actions/install-bws so both
# install the same release with the same checksum verification. The official
# installer from bws.bitwarden.com selects the host architecture and validates
# the SHA-256 checksum.
#
# Usage: install-bws.sh [VERSION]
#   VERSION  optional X.Y.Z to install instead of the newest stable release
#
# Output: a final BWS_STATUS=changed or BWS_STATUS=unchanged line. Ansible uses
# it for changed_when; the GitHub action ignores it.
set -euo pipefail

readonly releases_url="https://api.github.com/repos/bitwarden/sdk-sm/releases?per_page=100"
readonly installer_url="https://bws.bitwarden.com/install"

workdir="$(mktemp -d)"
cleanup() { rm -rf "$workdir"; }
trap cleanup EXIT

fail() {
  printf 'install-bws: %s\n' "$1" >&2
  exit 1
}

for command_name in curl jq grep sort head mktemp sh unzip; do
  command -v "$command_name" >/dev/null 2>&1 \
    || fail "required command not found: ${command_name}"
done

latest_version() {
  local releases="$1"
  jq -r '[.[]
           | select(.draft == false and .prerelease == false)
           | .tag_name
           | select(test("^bws-v[0-9]+\\.[0-9]+\\.[0-9]+$"))]
          | sort_by(ltrimstr("bws-v") | split(".") | map(tonumber))
          | last // empty' "$releases"
}

installed_version() {
  local output
  output="$(bws --version 2>/dev/null || true)"
  printf '%s\n' "$output" | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n1 || true
}

at_least() {
  [ "$1" = "$2" ] || [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n1)" = "$1" ]
}

main() {
  local requested="${1:-}"
  local version current

  if [ -n "$requested" ]; then
    version="${requested#bws-v}"
    printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' \
      || fail "invalid version '${requested}' (expected X.Y.Z)"
  else
    curl -fsSL -H 'Accept: application/vnd.github+json' \
      "$releases_url" -o "$workdir/releases.json"
    version="$(latest_version "$workdir/releases.json")"
    [ -n "$version" ] || fail "could not resolve the newest stable bws-v* release"
    version="${version#bws-v}"
  fi

  current="$(installed_version)"
  if [ -n "$current" ] && at_least "$current" "$version"; then
    printf 'bws %s is current\nBWS_STATUS=unchanged\n' "$current"
    return 0
  fi

  curl -fsSL "$installer_url" -o "$workdir/install.sh"
  BWS_VERSION="$version" sh "$workdir/install.sh"

  current="$(installed_version)"
  [ "$current" = "$version" ] \
    || fail "expected bws ${version} after install, found '${current:-none}'"
  printf 'bws %s installed\nBWS_STATUS=changed\n' "$version"
}

main "$@"
