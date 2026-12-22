#!/bin/bash
# Builds the Mac widget (HumpbackWidget.appex, unsigned, for Apple silicon and Intel) into
# macos-widget/build/. Its version is the app's (the first argument). scripts/after-pack.cjs runs
# this, then puts the widget into the app and signs it.
set -euo pipefail
cd "$(dirname "$0")"
version="${1:-0.0.0}"
# (The project is kept in the repository; it's made again only when xcodegen is there.)
if command -v xcodegen > /dev/null; then xcodegen generate --quiet; fi
rm -rf build
xcodebuild -project HumpbackWidget.xcodeproj -target HumpbackWidget -configuration Release \
  MARKETING_VERSION="$version" SYMROOT="$PWD/build/xcode" OBJROOT="$PWD/build/obj" -quiet build
mv build/xcode/Release/HumpbackWidget.appex build/
