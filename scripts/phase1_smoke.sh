#!/usr/bin/env bash
# Two cached fixture chunks. Never read or update the production database.
set -euo pipefail
umask 077
impl=$(cd "$(dirname "$0")/.." && pwd)
base=$(cd "${1:-$impl}" && pwd)
export PYTHONPATH="$impl/src" PATH="$base/.venv/bin:$PATH"
smoke=$(mktemp -d)
echo "Local smoke workspace: $smoke"
cp -R "$base/config" "$impl/prompts" "$impl/facts" "$smoke/"
mkdir "$smoke/data"
cp -R "$base/data/fsm_text" "$base/data/fsm_img" "$smoke/data/"
export XW_ROOT="$smoke"
python - <<'PY'
from xw.config import Config
cfg = Config.load()
if cfg.data_dir.resolve() != cfg.root / "data" or cfg.wiki_dir.resolve() != cfg.root / "wiki":
    raise SystemExit("The configured paths leave the isolated workspace")
if cfg.llm.reasoning_effort != "none" or cfg.verify.consensus_runs != 2 or not cfg.verify.require_local_pass:
    raise SystemExit("Expected reasoning off and two required verifier passes")
PY
xw doctor --smoke
xw init
xw ingest "$impl/tests/fixtures/xenforo_thread.html" --source thenewx \
    --url https://example.invalid/threads/control-arm.202/
time xw extract --source thenewx --limit 2
time xw verify
xw census > "$smoke/after.json"
python - "$smoke/after.json" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    report = json.load(f)
work = report["verification"]
counts = report["counts"]
if (counts["chunks"] != 2 or counts["chunks_status"].get("pending") or
        not work["complete"] or not work["expected"] or not counts["decoys"]["decoys"]):
    raise SystemExit("Insufficient verified model coverage. Inspect the local manifest.")
print(f'{counts["facts"]} facts, {work["expected"]} verified keys')
PY
xw export --preview "$smoke/view"
xw qa --preview "$smoke/view"
