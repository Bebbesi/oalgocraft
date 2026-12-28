#!/usr/bin/env python3
"""Java 25 lazy-helper bytecode optimizer (patch_j25_w1_create_overrides_kt_26_4).

Delegates to the shared zero-risk OW2 ASM 9.11 lazy-helper COMPUTE_MAXS engine
in port/tools/j25_opt_core.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from j25_opt_core import cli_main


if __name__ == "__main__":
    raise SystemExit(cli_main('Java 25 lazy-helper bytecode optimizer (patch_j25_w1_create_overrides_kt_26_4)'))
