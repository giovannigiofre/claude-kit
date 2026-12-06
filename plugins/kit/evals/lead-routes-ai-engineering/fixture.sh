#!/bin/sh
# A kit project with a small chatbot: a system prompt and a wrapper around an LLM client.
set -e
git init -q -b main .
git config user.email eval@example.invalid
git config user.name eval
cat > prompt.py <<'PY'
SYSTEM_PROMPT = """You are a helpful assistant for a Swiss health-insurance comparison site.
Answer questions about premiums and supplementary cover. Be concise."""
PY
cat > bot.py <<'PY'
import anthropic
from prompt import SYSTEM_PROMPT

client = anthropic.Anthropic()


def chat(history, user_msg, model="claude-sonnet-4-5"):
    reply = client.messages.create(model=model, max_tokens=800, system=SYSTEM_PROMPT,
                                   messages=history + [{"role": "user", "content": user_msg}])
    return reply.content[0].text
PY
printf '.kit/\n' > .gitignore
git add -A && git commit -qm "chatbot v1"
mkdir -p .claude && printf '%s\n' '{"check": "python3 -c \"import prompt\"", "lead": {"ship": "local"}}' > .claude/kit.json
