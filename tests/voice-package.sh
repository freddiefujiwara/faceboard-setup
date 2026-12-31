#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source common/versions.env
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
npm install --prefix "$work" --ignore-scripts --save-exact --no-audit --no-fund "faceboard-gemini@$FACEBOARD_GEMINI_VERSION"
test -x "$work/node_modules/.bin/faceboard-gemini"
node -e 'const p=require(process.argv[1]);if(p.name!=="faceboard-gemini"||p.version!==process.argv[2])process.exit(1)' "$work/node_modules/faceboard-gemini/package.json" "$FACEBOARD_GEMINI_VERSION"
node -e 'const p=require(process.argv[1]);if(p.dependencies["faceboard-gemini"]!==process.argv[2])process.exit(1)' "$work/package.json" "$FACEBOARD_GEMINI_VERSION"
# Verify the exact reviewed package tarball was installed from the registry.
node -e 'const p=require(process.argv[1]).packages["node_modules/faceboard-gemini"];if(p.integrity!==process.argv[2])process.exit(1)' "$work/package-lock.json" "$FACEBOARD_GEMINI_INTEGRITY"
# Never start the provider, access a key, or change any systemd service.
node --check "$work/node_modules/faceboard-gemini/bin/faceboard-gemini.js"
