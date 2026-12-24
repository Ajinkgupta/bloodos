#!/bin/sh
# Install the pinned Blood compiler and fetch the pinned bootloader. Needs git, curl, clang, llvm.
set -eu
version=$1; limine=$2
cd "$(dirname "$0")/.."
if [ ! -x "$HOME/.blood/toolchains/v$version/blood" ]; then
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    curl -fsSL -o "$tmp/install.sh" "https://raw.githubusercontent.com/anomalyco/blood/v$version/tools/install/install.sh"
    sh "$tmp/install.sh" --version "$version" # verifies the release archive's SHA-256
fi
if [ ! -d third_party/limine ]; then
    git clone -q --depth 1 -b v9.x-binary https://github.com/limine-bootloader/limine third_party/limine
fi
have=$(git -C third_party/limine rev-parse HEAD)
if [ "$have" != "$limine" ]; then
    git -C third_party/limine fetch -q --depth 1 origin "$limine"
    git -C third_party/limine checkout -q "$limine"
fi
echo "toolchain ready: Blood $version, Limine $limine"
