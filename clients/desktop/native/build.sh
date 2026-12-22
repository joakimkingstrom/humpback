#!/bin/bash
# Builds widgets.node (for Apple silicon and Intel) into native/build/. scripts/after-pack.cjs
# runs this and puts it in the app's Resources.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build && mkdir build
for arch in arm64 x86_64; do
  swiftc -O -emit-library -module-name HumpbackNative -import-objc-header napi.h widgets.swift \
    -target "$arch-apple-macos12" -Xlinker -undefined -Xlinker dynamic_lookup -o "build/widgets-$arch.node"
done
lipo -create build/widgets-arm64.node build/widgets-x86_64.node -output build/widgets.node
rm build/widgets-arm64.node build/widgets-x86_64.node
