#!/usr/bin/env bash
# Run from the repository root with uv and a sanitizer-capable C11 compiler.
set -euo pipefail

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
uv build --out-dir "$work/dist"
cp examples/counter/counter.smal "$work/"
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
for strategy in table matrix switch; do
    smal generate counter.smal --dispatch "$strategy" -o "$strategy"
    test -s "$strategy/counter.h"
    test -s "$strategy/counter.c"
    smal verify counter.smal --dispatch "$strategy"
done
smal report counter.smal --format json -o report.json
python -c 'import json, sys; assert json.load(sys.stdin)["status"] == "PASS"' < report.json
