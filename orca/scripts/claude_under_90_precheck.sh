#!/bin/sh
# Zero-token automation precheck: exit 0 iff Claude weekly usage is strictly below 90%,
# exit 1 when >= 90% or when usage is empty/unreadable.
set -e

NIGHT_PY="${KIT_NIGHT_PY:-$HOME/.local/share/claude-kit/main/plugins/kit/hooks/scripts/night.py}"
[ -f "$NIGHT_PY" ] || exit 1

if [ -x "$NIGHT_PY" ]; then
  RAW=$("$NIGHT_PY" usage 2>/dev/null || true)
else
  RAW=$(python3 "$NIGHT_PY" usage 2>/dev/null || true)
fi

U=$(printf '%s' "$RAW" | tr -dc '0-9.')
[ -n "$U" ] || exit 1

awk -v u="$U" 'BEGIN { if (u !~ /^[0-9]+(\.[0-9]+)?$/) exit 1; exit !(u + 0 < 90) }'
