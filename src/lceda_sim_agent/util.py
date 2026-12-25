# -*- coding: utf-8 -*-
"""Small shared helpers."""
from __future__ import annotations

import json
import os
import time
from typing import Any


def now_stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def dump_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)
        f.write("\n")
