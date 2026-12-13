#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
python=.venv/bin/python

if [[ ! -x "$python" ]]; then
    printf 'The Xterra virtual environment is missing. Run scripts/bootstrap.sh first.\n' >&2
    exit 1
fi

decoder="$PWD/data/image-archive-tools"
if [[ -d "$decoder/PIL" ]]; then
    export PYTHONPATH="$decoder${PYTHONPATH:+:$PYTHONPATH}"
fi

"$python" -u - <<'PY'
import runpy
import sys
from pathlib import Path

import yaml

try:
    from PIL import Image
except ImportError:
    sys.exit('Install Pillow with .venv/bin/python -m pip install Pillow, then rerun this script.')

contact = ""
for settings in (Path("config/settings.yaml"), Path("config/settings.local.yaml")):
    if settings.is_file():
        crawl = (yaml.safe_load(settings.read_text()) or {}).get("crawl", {})
        contact = crawl.get("contact", contact)
if not contact:
    sys.exit("Set crawl.contact in config/settings.local.yaml before retrying.")

script = "scripts/archive_images.py"
for options in (
    ("--local-backup", "--retry", "--contact", contact),
    ("--local-backup", "--retry-redirects", "--contact", contact),
    ("--verify",),
):
    sys.argv = [script, *options]
    runpy.run_path(script, run_name="__main__")
PY
