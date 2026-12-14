#!/usr/bin/env bash
# Checks hooks/guardlib/gitleaks.toml against the pinned gitleaks release:
# generated fake secrets must be found, and test data that the disabled
# generic-api-key rule used to flag must not be.
set -euo pipefail

version=8.30.1
sha256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
root=$(cd "$(dirname "$0")/.." && pwd)
config="$root/hooks/guardlib/gitleaks.toml"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

tarball="gitleaks_${version}_linux_x64.tar.gz"
curl -fsSL -o "$work/$tarball" "https://github.com/gitleaks/gitleaks/releases/download/v${version}/${tarball}"
echo "$sha256  $work/$tarball" | sha256sum -c -
tar -xzf "$work/$tarball" -C "$work" gitleaks

mkdir -p "$work/positive" "$work/negative"
python3 - "$work" <<'PY'
import random
import string
import sys
from pathlib import Path

work = Path(sys.argv[1])
rnd = random.Random(7)


def chars(n: int) -> str:
    return "".join(rnd.choice(string.ascii_letters + string.digits) for _ in range(n))


(work / "positive" / "settings.py").write_text(
    f'GITHUB_TOKEN = "ghp_{chars(36)}"\n'
    f'MONGO_URI = "mongodb+srv://app:{chars(16)}@cluster0.abcde.mongodb.net/prod"\n'
)
(work / "negative" / "test_payment.py").write_text(
    'pix_key = "123.456.789-09"\n'
    'MONGO_URI = "mongodb://localhost:27017/test"\n'
)
PY

report() {
    "$work/gitleaks" dir "$1" --config "$config" --no-banner --redact --exit-code 0 \
        --log-level error --report-format json --report-path "$work/report.json"
    python3 -c 'import json, sys; print(" ".join(sorted({f["RuleID"] for f in json.load(open(sys.argv[1]))})))' "$work/report.json"
}

found=$(report "$work/positive")
echo "positive: $found"
case " $found " in *" github-pat "*) ;; *) echo "missing github-pat" >&2; exit 1 ;; esac
case " $found " in *" credentialed-uri "*) ;; *) echo "missing credentialed-uri" >&2; exit 1 ;; esac

found=$(report "$work/negative")
echo "negative: ${found:-none}"
[ -z "$found" ] || { echo "false alarm: $found" >&2; exit 1; }
