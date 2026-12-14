#!/usr/bin/env bash
# Runs the eval cases one at a time and prints a progress bar with the time and the money spent so far.
# EVAL_BUDGET_USD caps the agent runs of the whole suite (default 5); the judge's cost is shown but not capped.
# EVAL_CASE limits the run to the cases whose name matches the glob (default: every case).
# EVAL_ARGS adds flags to every claude plugin eval call, such as --keep-temp to keep the traces.
set -euo pipefail
shopt -s extglob
cd "$(dirname "$0")/.."

budget=${EVAL_BUDGET_USD:-5}
pattern=${EVAL_CASE:-*}
out="evals/results/$(date -u +%Y-%m-%dT%H-%M-%SZ)"
mkdir -p "$out"

cases=()
for file in evals/*/case.yaml; do
  name=$(basename "$(dirname "$file")")
  # shellcheck disable=SC2053
  [[ $name == $pattern ]] && cases+=("$name")
done
total=${#cases[@]}
runs=0
judge=0
completed=0
start=$SECONDS

money() { awk -v a="$1" 'BEGIN { printf "%.2f", a }'; }
add() { awk -v a="$1" -v b="$2" 'BEGIN { print a + b }'; }

bar() {
  local done=$1 filled empty
  filled=$((total ? done * 20 / total : 20))
  empty=$((20 - filled))
  printf '[%s%s] %d/%d  %dmin  US$ %s agent + US$ %s judge' \
    "$(printf '%*s' "$filled" '' | tr ' ' '#')" "$(printf '%*s' "$empty" '' | tr ' ' '-')" \
    "$done" "$total" $(((SECONDS - start) / 60)) "$(money "$runs")" "$(money "$judge")"
}

for index in "${!cases[@]}"; do
  name=${cases[$index]}
  left=$(awk -v b="$budget" -v s="$runs" 'BEGIN { printf "%.2f", b - s }')
  if awk -v l="$left" 'BEGIN { exit !(l <= 0) }'; then
    echo "Budget of US$ $budget reached: the remaining cases did not run."
    break
  fi
  echo "$(bar "$index")  running $name"
  # shellcheck disable=SC2086
  claude plugin eval . --case "$name" --scaffold --judge-model sonnet --max-cost-usd "$left" --no-publish \
    --allow-tools Edit Write --output-dir "$out/$name" ${EVAL_ARGS:-} >"$out/$name.log" 2>&1 || true
  result="$out/$name/aggregate-result.json"
  if [[ -f $result ]]; then
    runs=$(add "$runs" "$(jq '.costUsd // 0' "$result")")
    judge=$(add "$judge" "$(jq '[.cases[].arms[][]?.judgeCostUsd // 0] | add // 0' "$result")")
  else
    echo "  $name left no result: see $out/$name.log"
  fi
  completed=$((index + 1))
done

echo "$(bar "$completed")  done"
echo
printf '%-28s %8s %8s\n' case with without
for name in "${cases[@]}"; do
  result="$out/$name/aggregate-result.json"
  [[ -f $result ]] || continue
  jq -r '.cases[] | [.name, (.aggregates.passRate // "-"), (.aggregates.passRateWithout // "-")] | @tsv' "$result" |
    while IFS=$'\t' read -r case with without; do printf '%-28s %8s %8s\n' "$case" "$with" "$without"; done
done
echo "Results in $out"
