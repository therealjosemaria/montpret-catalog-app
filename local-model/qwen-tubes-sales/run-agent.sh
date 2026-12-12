#!/bin/bash
set -e

AGENT="$1"
shift

BASE="$HOME/ai"
MODEL="$BASE/models/qwen/qwen2.5-1.5b-instruct-q4_k_m.gguf"
LLAMA="$BASE/runtime/llama.cpp/build/bin/llama-cli"

SYSTEM_PROMPT="$(cat "$BASE/agents/$AGENT/prompts/system.txt")"
INTENTS_FILE="$BASE/agents/$AGENT/intents.txt"

export LD_LIBRARY_PATH="$BASE/runtime/llama.cpp/build/bin:${LD_LIBRARY_PATH}"

USER_TEXT="$*"

# Intent gate (simple, fast, deterministic)
FALLBACK_FILE="$BASE/agents/$AGENT/fallback.txt"

if ! echo "$USER_TEXT" | tr '[:upper:]' '[:lower:]' | grep -q -f "$INTENTS_FILE"; then
  cat "$FALLBACK_FILE"
  exit 0
fi


"$LLAMA" \
  -m "$MODEL" \
  --system-prompt "$SYSTEM_PROMPT" \
  --temp 0.2 \
  -n 256 \
  -p "$USER_TEXT"
