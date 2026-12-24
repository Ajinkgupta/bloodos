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
# Blood's TLS library, from the commit the compiler was released from. Only the client's sources.
tls=0d07ddcf89721ce27cff19f8a346029fc0f28937
if [ "$(cat third_party/tls/COMMIT 2>/dev/null)" != "$tls" ]; then
    src=$(mktemp -d)
    git -C "$src" init -q
    git -C "$src" remote add origin https://github.com/anomalyco/blood
    git -C "$src" sparse-checkout set pkg/tls
    git -C "$src" fetch -q --depth 1 --filter=blob:none origin "$tls"
    git -C "$src" checkout -q FETCH_HEAD
    rm -rf third_party/tls
    mkdir -p third_party/tls
    (cd "$src/pkg/tls" && find . -name '*.blood' ! -name '*_tests.blood' ! -name package.blood ! -path './io/*' | tar cf - -T -) | tar xf - -C third_party/tls
    cp "$src/LICENSE" third_party/tls/
    printf 'Package {\n    name: "tls"\n    caps: [.Fs]\n}\n' > third_party/tls/package.blood
    echo "$tls" > third_party/tls/COMMIT
    rm -rf "$src"
fi
# Mozilla's root certificates as published by the curl project.
ca=cacert-2026-12-03.pem
sum=e356a5219f234da64b8589947e3a6f1ed9fc0906358c8d354d804bf3c0ff2f12
if ! echo "$sum  third_party/ca.pem" | sha256sum -c --status 2>/dev/null; then
    curl -fsSL -o third_party/ca.pem.new "https://curl.se/ca/$ca"
    echo "$sum  third_party/ca.pem.new" | sha256sum -c --quiet
    mv third_party/ca.pem.new third_party/ca.pem
fi
echo "toolchain ready: Blood $version, Limine $limine"
