#!/usr/bin/env bash
# Runs productdoc from a cache built from scripts/productdoc-previews/package-lock.json, the committed lock that pins
# product-doc; its version lives in scripts/productdoc-previews/package.json. productdoc_cache.py builds the cache once
# and takes the Google Fonts import out of the mermaid renderer, so the reader's browser asks no font host for anything.
# validate, serve and list run productdoc's bin.js; snippet, check and setup run the Python scripts beside this one.
# Nothing else runs: share, login and update are the commands that reach the network.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DO_NOT_TRACK=1 DIFFMAP_TELEMETRY=0 NPM_CONFIG_UPDATE_NOTIFIER=false

case "${1:-}" in
  validate | serve | list)
    cache="$(python3 "$here/productdoc_cache.py")"
    exec node "$cache/node_modules/product-doc/bin.js" "$@"
    ;;
  snippet | check | setup)
    exec python3 "$here/productdoc_${1}.py" "${@:2}"
    ;;
  *)
    echo "productdoc.sh: only validate, serve, list, snippet, check and setup run here, got '${1:-}'" >&2
    exit 2
    ;;
esac
