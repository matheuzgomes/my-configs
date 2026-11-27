#!/usr/bin/env bash
# Gera ~/.claude/settings.json: estado atual + base versionada + arquivo privado (fora do repo).
set -euo pipefail

if ! command -v jq >/dev/null 2>&1; then
  echo "jq não encontrado; instale (apt install jq / brew install jq)." >&2
  exit 1
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
current="$HOME/.claude/settings.json"
base="$script_dir/settings.base.json"
private="${CLAUDE_PRIVATE_SETTINGS:-$HOME/.config/my-configs/claude.private.json}"

check_only=false
case "${1:-}" in
  --check) check_only=true ;;
  "") ;;
  *) echo "Uso: $0 [--check]" >&2; exit 1 ;;
esac

if [[ ! -f "$base" ]]; then
  echo "settings.base.json não encontrado em $base" >&2
  exit 1
fi

for f in "$current" "$base" "$private"; do
  if [[ -f "$f" ]] && ! jq -se 'length == 1 and (.[0] | type == "object")' "$f" >/dev/null 2>&1; then
    echo "JSON inválido ou não é um objeto: $f" >&2
    exit 1
  fi
done

if [[ ! -f "$private" ]]; then
  echo "→ Arquivo privado não encontrado (esperado em $private); seguindo sem ele."
fi

# Arquivo ausente vira {}: settings.json e o privado são opcionais.
read_or_empty() {
  if [[ -f "$1" ]]; then cat "$1"; else echo '{}'; fi
}

# Objetos são mesclados fundo a fundo; arrays (como hooks) são substituídos pelo base.
merged=$(jq -s '.[0] * .[1] * .[2]' <(read_or_empty "$current") "$base" <(read_or_empty "$private"))

current_sorted=$(read_or_empty "$current" | jq -S .)
merged_sorted=$(jq -S . <<<"$merged")

if [[ "$current_sorted" == "$merged_sorted" ]]; then
  if [[ $check_only == true ]]; then
    exit 0
  fi
  echo "settings.json já está atualizado"
  exit 0
fi

diff -u -L atual <(echo "$current_sorted") -L novo <(echo "$merged_sorted") || true

if [[ $check_only == true ]]; then
  exit 1
fi

read -r -p "Aplicar? [s/N] " answer || answer=""
case "$answer" in
  s|S)
    mkdir -p "$HOME/.claude"
    if [[ -f "$current" ]]; then
      backup="$current.merge-bak-$(date +%s)"
      while [[ -e "$backup" ]]; do sleep 1; backup="$current.merge-bak-$(date +%s)"; done
      cp -p "$current" "$backup"
      echo "→ Backup: $backup"
      shopt -s nullglob
      backups=("$HOME/.claude"/settings.json.merge-bak-*)
      shopt -u nullglob
      if (( ${#backups[@]} > 3 )); then
        for old in "${backups[@]:0:${#backups[@]}-3}"; do
          rm -f "$old"
        done
      fi
    fi
    # mktemp cria o arquivo com modo 0600; o settings.json recebe esse modo ao ser movido.
    tmp=$(mktemp "$HOME/.claude/.settings.json.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    jq . <<<"$merged" > "$tmp"
    mv "$tmp" "$current"
    echo "settings.json atualizado"
    ;;
  *)
    echo "Nada foi gravado."
    ;;
esac
