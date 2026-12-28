#!/bin/bash
# Builds widgets.node and airplay.node (for Apple silicon and Intel) into native/build/.
# scripts/after-pack.cjs runs this and puts them in the app's Resources.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build && mkdir build
for module in widgets airplay; do
  for arch in arm64 x86_64; do
    swiftc -O -emit-library -module-name "HumpbackNative_$module" -import-objc-header napi.h "$module.swift" \
      -target "$arch-apple-macos12" -Xlinker -undefined -Xlinker dynamic_lookup -o "build/$module-$arch.node"
  done
  lipo -create "build/$module-arm64.node" "build/$module-x86_64.node" -output "build/$module.node"
  rm "build/$module-arm64.node" "build/$module-x86_64.node"
done
