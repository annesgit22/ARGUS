#!/usr/bin/env python3
"""Convenience launcher: ``python run.py`` starts the web UI."""

import sys

from argus.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["serve"]))
