#!/usr/bin/env bash
# Reinstala as skills globais do lock (~/.agents/.skill-lock.json, ou $XDG_STATE_HOME/skills/ quando definido).
# Uma chamada `npx skills add` por fonte; o CLI é que grava o lock, este script não escreve nele.
set -euo pipefail

usage() {
  echo "Uso: $0 [--dry-run]" >&2
  exit 2
}

dry_run=false
if (( $# > 1 )); then usage; fi
case "${1:-}" in
  "") ;;
  --dry-run) dry_run=true ;;
  *) usage ;;
esac

if ! command -v jq >/dev/null 2>&1; then
  echo "jq não encontrado; instale (apt install jq / brew install jq)." >&2
  exit 1
fi

if ! command -v npx >/dev/null 2>&1; then
  echo "npx não encontrado; instale o Node.js." >&2
  exit 1
fi

if [[ -n "${XDG_STATE_HOME:-}" ]]; then
  lock="$XDG_STATE_HOME/skills/.skill-lock.json"
else
  lock="$HOME/.agents/.skill-lock.json"
fi

if [[ ! -f "$lock" ]]; then
  echo "Lock não encontrado em $lock. Rode: stow --no-folding agents" >&2
  exit 1
fi

SKILLS_CLI="${SKILLS_CLI:-skills@1.8.1}"
SKILLS_AGENTS="${SKILLS_AGENTS:-claude-code codex}"
read -r -a agents <<< "$SKILLS_AGENTS"
(( ${#agents[@]} )) || { echo "SKILLS_AGENTS vazio" >&2; exit 2; }

jq -r '.skills // {} | to_entries[] | select(.value.sourceType != "github")
  | "pulando \(.key) (sourceType \(.value.sourceType))"' "$lock"

groups=$(jq -r '
  [.skills // {} | to_entries[] | select(.value.sourceType == "github")]
  | sort_by(.value.source, .key)
  | group_by(.value.source)[]
  | [.[0].value.source] + [.[].key]
  | @tsv' "$lock")

count=0
failed=()
while IFS= read -r line; do
  [[ -n "$line" ]] || continue
  IFS=$'\t' read -r -a fields <<< "$line"
  source="${fields[0]}"
  names=("${fields[@]:1}")

  cmd=(npx -y "$SKILLS_CLI" add "$source" -g -y)
  for agent in "${agents[@]}"; do cmd+=(-a "$agent"); done
  for name in "${names[@]}"; do cmd+=(-s "$name"); done

  if [[ "$dry_run" == true ]]; then
    out=$(printf '%q ' "${cmd[@]}"); echo "${out% }"
    continue
  fi

  if "${cmd[@]}" </dev/null; then
    source_ok=true
    for name in "${names[@]}"; do
      if [[ ! -e "$HOME/.agents/skills/$name" && ! -e "$HOME/.claude/skills/$name" ]]; then
        failed+=("$source: $name ausente")
        source_ok=false
      fi
    done
    if [[ "$source_ok" == true ]]; then
      count=$((count + 1))
    fi
  else
    failed+=("$source")
  fi
done <<< "$groups"

if [[ "$dry_run" == true ]]; then
  exit 0
fi

if (( ${#failed[@]} == 0 )); then
  echo "✓ $count fontes restauradas"
  exit 0
fi

echo "✗ $count fontes restauradas; falharam:" >&2
printf '   %s\n' "${failed[@]}" >&2
exit 1
