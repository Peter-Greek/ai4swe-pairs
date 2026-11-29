#!/bin/bash
# Explicit guest sign-in only. No model request, API key, or host credential copy.
set -euo pipefail
cd "$HOME/task"
export http_proxy=http://127.0.0.1:3128
export https_proxy=$http_proxy HTTP_PROXY=$http_proxy HTTPS_PROXY=$http_proxy
export no_proxy=localhost,127.0.0.1,::1 NO_PROXY=localhost,127.0.0.1,::1
export NODE_USE_ENV_PROXY=1
export BROWSER=/usr/local/bin/ai4swe-browser
export CLAUDE_CODE_DISABLE_AUTO_MEMORY=1
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN
unset CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY
printf 'Claude subscription sign-in inside the AI4SWE VM.\n'
printf 'Complete sign-in in the guest browser; paste a code here only if asked.\n\n'
set +e
claude auth login --claudeai
result=$?
if [ "$result" -eq 0 ]; then
    printf '\nSign-in completed. You can now run claude in this VM.\n'
else
    printf '\nSign-in did not complete. Run ai4swe-claude-login to try again.\n'
fi
printf 'This terminal is ready. Run claude when you want to start a session.\n'
exec bash --noprofile --norc -i
