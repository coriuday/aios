#!/usr/bin/env bash
# ── ai — quick AI query wrapper ───────────────────────────────────────────────
# Usage: ai "your query here"
#        ai --code "write a script"
#        ai --voice
#        ai -i  (interactive)
exec python3 "${AIOS_DIR:-$HOME/.aios}/core/ai-shell/aish.py" "$@"
