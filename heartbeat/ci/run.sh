#!/usr/bin/env bash
# Runs a command; on failure puts the interesting part of its log into error annotations (readable over the API).
log=$(mktemp)
"$@" 2>&1 | tee "$log"
rc=${PIPESTATUS[0]}
if [ "$rc" != 0 ]; then
    python3 - "$log" "$*" <<'PY'
import re, sys
lines = open(sys.argv[1], errors="replace").read().splitlines()
hit = [i for i, l in enumerate(lines) if re.search(r"^(error|e:)|\berror(\[E\d+\])?:|FAIL|Exception|What went wrong|panicked", l)]
keep = sorted({j for i in hit for j in range(i, min(i + 8, len(lines)))})
text = "\n".join(lines[j] for j in keep) or "\n".join(lines[-60:])
tail = "\n".join(lines[-25:])
chunks = [text[i:i + 3500] for i in range(0, min(len(text), 21000), 3500)] + [tail[-3500:]]
for n, c in enumerate(chunks[:9]):
    print(f"::error title={sys.argv[2][:40]} #{n}::" + c.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))
PY
fi
exit "$rc"
