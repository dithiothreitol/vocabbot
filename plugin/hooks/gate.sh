#!/bin/sh
# VocabBot confirmation gate (PreToolUse). Reads the hook input on standard input,
# skips calls that cannot concern the gate, finds Python 3.10 or later and runs
# gate.py. On Windows a name can be a Microsoft Store placeholder or a Python that
# works from the same folder, so every candidate is tried by running it. Without
# Python the hook asks about a commit itself and says nothing about other calls,
# so the host's own permission flow applies to them.
input=$(cat)
case "$input" in
  *commit*--confirm*|*vocab_commit*|*'"file_path"'*|*'"notebook_path"'*) ;;
  *) exit 0 ;;
esac
here=$(dirname "$0")
works() {
  "$1" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1
}
for c in python3 python py; do
  command -v "$c" >/dev/null 2>&1 || continue
  if works "$c"; then
    printf '%s' "$input" | "$c" "$here/gate.py"
    exit 0
  fi
done
[ "$VOCABBOT_HOOK" = "off" ] && exit 0
case "$input" in
  *commit*--confirm*|*vocab_commit*)
    printf '%s\n' '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "VocabBot prosi o potwierdzenie zapisu zmiany. Podglądu nie widać, bo na tym komputerze nie działa Python 3.10 lub nowszy."}}'
    ;;
esac
exit 0
