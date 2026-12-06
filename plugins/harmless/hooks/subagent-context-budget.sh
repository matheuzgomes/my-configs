#!/usr/bin/env bash
# Denies every tool call of a subagent whose context passed the budget, so long
# implementations are split across fresh subagents instead of growing one context.
# SUBAGENT_CONTEXT_BUDGET applies to every model; SUBAGENT_CONTEXT_BUDGET_HAIKU overrides it for Haiku.
set -euo pipefail

budget=${SUBAGENT_CONTEXT_BUDGET:-250000}
input=$(cat)
# The main chat sends no agent_id: leave before paying for jq on each of its tool calls.
[[ $input == *'"agent_id"'* ]] || exit 0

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

# The transcript does not hold the reply that makes this tool call yet, so the last usage
# line is one reply behind: the next prompt is that reply's input plus its output plus the
# tool results written after it (about 4 characters per token).
found=$(grep -nF '"cache_read_input_tokens"' -- "$file" | grep -vF '<synthetic>' | tail -n 1 || true)
[[ -z $found ]] && exit 0
number=${found%%:*}
read -r model context < <(jq -r '.message | "\(.model) \(.usage | .input_tokens + .cache_creation_input_tokens + .cache_read_input_tokens + .output_tokens)"' <<<"${found#*:}")
[[ -z ${context:-} ]] && exit 0
pending=$(tail -n "+$((number + 1))" -- "$file" | jq -rs '[.[] | select(.type == "user") | .message.content | if type == "array" then .[] else empty end | select(type == "object" and .type == "tool_result") | .content | tostring | length] | add // 0')
context=$((context + pending / 4))
# Haiku bills prompts over 100k tokens at 5x the price, so its agents hand back before that.
# Source: https://platform.claude.com/docs/en/models/haiku-5-5/overview
[[ $model == *haiku* ]] && budget=${SUBAGENT_CONTEXT_BUDGET_HAIKU:-95000}
(( context < budget )) && exit 0

jq -n --arg ctx "$context" --arg budget "$budget" '{hookSpecificOutput: {
  hookEventName: "PreToolUse",
  permissionDecision: "deny",
  permissionDecisionReason: "Context budget reached (\($ctx) of \($budget) tokens). Call no tool except SubagentHandback. Hand back now: what is done, what is left, which files you changed and whether the gates pass. The orchestrator dispatches a fresh subagent for the rest."
}}'
