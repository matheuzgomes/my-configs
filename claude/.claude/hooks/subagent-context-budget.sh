#!/usr/bin/env bash
# Denies every tool call of a subagent whose context passed the budget, so long
# implementations are split across fresh subagents instead of growing one context.
# SUBAGENT_CONTEXT_BUDGET applies to every model; SUBAGENT_CONTEXT_BUDGET_HAIKU overrides it for Haiku.
set -euo pipefail

budget=${SUBAGENT_CONTEXT_BUDGET:-250000}
input=$(cat)

agent_id=$(jq -r '.agent_id // empty' <<<"$input")
[[ -z $agent_id ]] && exit 0
[[ $(jq -r '.tool_name // empty' <<<"$input") == SubagentHandback ]] && exit 0

transcript=$(jq -r '.transcript_path // empty' <<<"$input")
if [[ $(basename -- "$transcript") == agent-* ]]; then
  file=$transcript
else
  file="${transcript%.jsonl}/subagents/agent-${agent_id#agent-}.jsonl"
fi
[[ -f $file ]] || exit 0

reverse_lines() {
  if command -v tac >/dev/null; then tac -- "$1"; else tail -r -- "$1"; fi
}

last=$(reverse_lines "$file" | grep -F '"cache_read_input_tokens"' | grep -m1 -vF '<synthetic>' || true)
[[ -z $last ]] && exit 0
read -r model context < <(jq -r '.message | "\(.model) \(.usage | .input_tokens + .cache_creation_input_tokens + .cache_read_input_tokens)"' <<<"$last")
[[ -z ${context:-} ]] && exit 0
# Haiku bills prompts over 100k tokens at 5x the price, so its agents hand back before that.
[[ $model == *haiku* ]] && budget=${SUBAGENT_CONTEXT_BUDGET_HAIKU:-95000}
(( context < budget )) && exit 0

jq -n --arg ctx "$context" --arg budget "$budget" '{hookSpecificOutput: {
  hookEventName: "PreToolUse",
  permissionDecision: "deny",
  permissionDecisionReason: "Context budget reached (\($ctx) of \($budget) tokens). Call no tool except SubagentHandback. Hand back now: what is done, what is left, which files you changed and whether the gates pass. The orchestrator dispatches a fresh subagent for the rest."
}}'
