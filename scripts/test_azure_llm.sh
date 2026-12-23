#!/usr/bin/env bash
# Prove the SEAL Azure Cognitive Services key and deployment before blaming STRATUM. Does not print the key.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

read_env() {
  local key="$1"
  if [ -f .env ]; then
    grep -E "^${key}=" .env | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'"
  fi
}

KEY="${OPENAI_API_KEY:-$(read_env OPENAI_API_KEY)}"
KEY="${KEY:-${AZURE_OPENAI_API_KEY:-$(read_env AZURE_OPENAI_API_KEY)}}"
ENDPOINT="${OPENAI_BASE_URL:-$(read_env OPENAI_BASE_URL)}"
ENDPOINT="${ENDPOINT:-${AZURE_OPENAI_ENDPOINT:-$(read_env AZURE_OPENAI_ENDPOINT)}}"
ENDPOINT="${ENDPOINT:-https://exxondemofdr.cognitiveservices.azure.com/openai/v1}"
MODEL="${OPENAI_MODEL:-$(read_env OPENAI_MODEL)}"
MODEL="${MODEL:-${STRATUM_LLM_ECONOMICAL_MODEL:-$(read_env STRATUM_LLM_ECONOMICAL_MODEL)}}"
MODEL="${MODEL:-gpt-5-mini}"

if [ -z "$KEY" ]; then
  echo "OPENAI_API_KEY is empty. Paste the same Cognitive Services key SEAL uses into .env, then re-run."
  exit 1
fi

case "$ENDPOINT" in
  */openai/v1|*/openai/v1/) ;;
  *) ENDPOINT="${ENDPOINT%/}/openai/v1" ;;
esac

echo "POST ${ENDPOINT%/}/chat/completions  model=${MODEL}"
curl -sS "${ENDPOINT%/}/chat/completions" \
  -H "Authorization: Bearer ${KEY}" \
  -H "api-key: ${KEY}" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"${MODEL}\",\"messages\":[{\"role\":\"user\",\"content\":\"Reply with exactly: PONG\"}]}"
echo
