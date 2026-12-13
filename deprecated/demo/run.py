"""Start the ARGUS demo server.

Usage (from the project root):
    python demo/run.py

Then open http://127.0.0.1:7860 and paste in your database path or URL.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))

import uvicorn


def main() -> None:
    print("ARGUS demo server  →  http://127.0.0.1:7860\n")
    uvicorn.run(
        "demo.backend:app",
        host="127.0.0.1",
        port=7860,
        reload=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
