#!/usr/bin/env bash
set -euo pipefail

root="${1:?Pass the vcpkg checkout directory}"
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
revision="$(sed -nE 's/^[[:space:]]*"baseline": "([0-9a-f]{40})"[,]?$/\1/p' "$project_root/vcpkg-configuration.json")"
if [[ ! "$revision" =~ ^[0-9a-f]{40}$ ]]; then
    echo "Invalid vcpkg registry revision" >&2
    exit 1
fi

if [[ ! -d "$root/.git" ]]; then
    git clone --no-checkout --filter=blob:none https://github.com/microsoft/vcpkg.git "$root"
fi
if [[ "$(git -C "$root" rev-parse HEAD)" != "$revision" || ! -f "$root/bootstrap-vcpkg.sh" ]]; then
    git -C "$root" fetch --depth 1 origin "$revision"
    git -C "$root" checkout --detach "$revision"
fi
tool_version="$(sed -n 's/^VCPKG_TOOL_RELEASE_TAG=//p' "$root/scripts/vcpkg-tool-metadata.txt")"
if [[ ! -x "$root/vcpkg" ]] || [[ "$("$root/vcpkg" version --disable-metrics)" != *"version $tool_version-"* ]]; then
    "$root/bootstrap-vcpkg.sh" -disableMetrics
fi
