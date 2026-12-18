#!/usr/bin/env python3
"""Report runtime capabilities and an inventory of /input (no writes, no network)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qslib as Q


def main():
    input_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "/input")
    files = Q.list_input_files(input_dir) if input_dir.exists() else []
    info = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "stdlib_only": True,
        "modules": {m: importlib.util.find_spec(m) is not None
                    for m in ("json", "csv", "difflib", "re", "hashlib", "unicodedata")},
        "input_dir": str(input_dir),
        "input_exists": input_dir.exists(),
        "input_files": [{"path": Q.rel(p, input_dir), "size": p.stat().st_size} for p in files],
        "case_json_present": any(p.name == "case.json" for p in files),
        "task_md_present": any(p.name == "task.md" for p in files),
        "extensions": sorted({p.suffix.lower() for p in files}),
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
