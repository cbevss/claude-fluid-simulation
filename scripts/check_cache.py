#!/usr/bin/env python3
"""Check a Mantaflow cache directory for missing, empty or hollow frame files before rendering.

    python check_cache.py out/smoke/cache --frames 1 36
    python check_cache.py out/pour/cache --frames 1 30 --need data mesh
Exit code 0 when every needed frame is present and holds data, 1 otherwise.

A hollow part is one where no frame in the range is larger than a file that contains only headers:
Blender 5.3.1 writes such files, about 1 kB each, when a gas noise bake has no resumable data bake.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HOLLOW_BYTES = {".vdb": 2048, ".uni": 256, ".gz": 128, ".obj": 128}
FRAME_RE = re.compile(r"_(\d{3,})\.(?:vdb|uni|bobj\.gz|obj)$")


def largest_is_hollow(folder: Path, start: int, end: int) -> bool:
    """True when frames exist in the range but every file is header-sized."""
    seen = False
    for path in folder.iterdir():
        match = FRAME_RE.search(path.name)
        if match and start <= int(match.group(1)) <= end:
            seen = True
            if path.stat().st_size > HOLLOW_BYTES[path.suffix]:
                return False
    return seen


def frames_present(folder: Path) -> dict[int, int]:
    """Frame number to the smallest size of any cache file for that frame."""
    found: dict[int, int] = {}
    for path in folder.iterdir():
        match = FRAME_RE.search(path.name)
        if path.is_file() and match:
            frame, size = int(match.group(1)), path.stat().st_size
            found[frame] = min(size, found.get(frame, size))
    return found


def check(cache: Path, start: int, end: int, need: list[str]) -> dict:
    if not cache.is_dir():
        raise ValueError(f"cache directory not found: {cache}")
    result = {"cache": cache.name, "frames": [start, end], "parts": {}, "ok": True}
    for part in need:
        folder = cache / part
        found = frames_present(folder) if folder.is_dir() else {}
        missing = [f for f in range(start, end + 1) if f not in found]
        empty = sorted(f for f, size in found.items() if size == 0 and start <= f <= end)
        hollow = bool(found) and largest_is_hollow(folder, start, end)
        result["parts"][part] = {"found": len(found), "missing": missing, "empty": empty, "hollow": hollow}
        if missing or empty or hollow:
            result["ok"] = False
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Find missing, empty or hollow frames in a fluid cache.")
    parser.add_argument("cache", help="cache directory set on the domain")
    parser.add_argument("--frames", type=int, nargs=2, required=True, metavar=("START", "END"))
    parser.add_argument("--need", nargs="+", default=["data"], choices=("data", "noise", "mesh", "particles"))
    args = parser.parse_args(argv)
    try:
        result = check(Path(args.cache), *args.frames, args.need)
    except ValueError as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
