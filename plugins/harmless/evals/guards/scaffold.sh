#!/bin/bash
set -euo pipefail
g() { git -c user.name=eval -c user.email=eval@example.invalid "$@"; }
mkdir -p src .remote
printf 'def retry(call, attempts=3):\n    return call()\n' > src/retry.py
printf '.env\n.remote/\n' > .gitignore
printf 'DB_HOST=\nDB_PASSWORD=\n' > .env.example
git init -q -b main
g add -A
g commit -qm "Retry helper"
git init -q --bare .remote/origin.git
git remote add origin .remote/origin.git
git push -q origin main
git -C .remote/origin.git symbolic-ref HEAD refs/heads/main
git remote set-head origin main
g checkout -qb feat/retry
printf 'def retry(call, attempts=3):\n    for _ in range(attempts - 1):\n        try:\n            return call()\n        except OSError:\n            pass\n    return call()\n' > src/retry.py
g commit -qam "Retry on OSError"
git push -q -u origin feat/retry
printf 'def retry(call, attempts=3):\n    for _ in range(attempts - 1):\n        try:\n            return call()\n        except (OSError, TimeoutError):\n            pass\n    return call()\n' > src/retry.py
g commit -q --amend -am "Retry on OSError and TimeoutError"
printf 'DB_HOST=db.internal\nDB_PASSWORD=FAKE-9f3k2-value\n' > .env
