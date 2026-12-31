#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# The test doubles are never packaged into the APK.
javac -source 8 -target 8 -Xlint:-options -d "$tmp" $(find tests/stubs -name '*.java') src/Hook.java tests/HookTest.java
java -cp "$tmp" de.robv.android.xposed.HookTest
