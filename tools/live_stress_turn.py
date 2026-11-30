#!/usr/bin/env python3
"""Execute one saved live Harness turn in a fresh process."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from project_agent import run_agent


def main() -> int:
    request_path, receipt_path = map(Path, sys.argv[1:3])
    request = json.loads(request_path.read_text())
    request["journal_root"] = Path(request["journal_root"])
    if request.get("workspace_root"):
        request["workspace_root"] = Path(request["workspace_root"])
    result = run_agent(**request)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    temp = receipt_path.with_suffix(receipt_path.suffix + ".tmp")
    temp.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    temp.replace(receipt_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
