#!/usr/bin/env bash
# Run from the repository root with uv and a sanitizer-capable C11 compiler.
set -euo pipefail

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
uv build --out-dir "$work/dist"
cp examples/counter/counter.smal examples/templates/enums.h.j2 "$work/"
cd "$work"
unset PYTHONPATH
uv venv --python "${1:-python3}" .venv
uv pip install --python .venv/bin/python dist/*.whl
test -x .venv/bin/smal
export PATH="$work/.venv/bin:$PATH"

smal --version
smal validate counter.smal
smal simulate counter.smal increment increment increment --save-trace trace.jsonl > simulation.jsonl
smal replay counter.smal trace.jsonl > replay.jsonl
cmp simulation.jsonl replay.jsonl
python - <<'PY'
import json
from pathlib import Path

steps = [json.loads(line) for line in Path("trace.jsonl").read_text().splitlines()]
assert [step["result"] for step in steps] == ["accepted", "accepted", "refused"]
assert [step["context"]["count"] for step in steps] == [1, 2, 2]
PY
smal analyze counter.smal
smal check counter.smal
smal diagram counter.smal -o counter.mmd
grep -q 'stateDiagram-v2' counter.mmd
smal generate counter.smal -o host --template enums.h.j2 --prefix device
printf '#include "host/enums.h"\ndevice_state_t state = DEVICE_STATE_READY;\n' > host.c
"${CC:-cc}" -std=c11 -Wall -Wextra -Werror -pedantic -fsyntax-only host.c
for strategy in table matrix switch; do
    smal generate counter.smal --dispatch "$strategy" -o "$strategy"
    test -s "$strategy/counter.h"
    test -s "$strategy/counter.c"
    smal verify counter.smal --dispatch "$strategy"
done
smal report counter.smal --format json -o report.json
python -c 'import json, sys; assert json.load(sys.stdin)["status"] == "PASS"' < report.json
