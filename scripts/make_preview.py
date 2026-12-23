#!/usr/bin/env python3
"""Turn rendered frames into an animated WebP, a labelled contact sheet or a comparison strip.

    python make_preview.py anim out/ink --out ink.webp --width 480 --fps 24 --every 2
    python make_preview.py sheet a.png b.png c.png --labels one two three --out sheet.png
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def pick(frames: list, every: int) -> list:
    """Every Nth frame, always keeping the last one so the end state is shown."""
    if every < 1:
        raise ValueError("every must be at least 1")
    chosen = frames[::every]
    if frames and chosen[-1] != frames[-1]:
        chosen.append(frames[-1])
    return chosen


def fit(image, width: int):
    from PIL import Image
    if image.width <= width:
        return image
    return image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)


def animate(folder: Path, out: Path, width: int, fps: float, every: int, quality: int) -> int:
    from PIL import Image
    paths = sorted(folder.glob("*.png"))
    if not paths:
        raise ValueError(f"no PNG frames in {folder}")
    frames = [fit(Image.open(p).convert("RGB"), width) for p in pick(paths, every)]
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=round(1000 * every / fps),
                   loop=0, quality=quality, method=6)
    return len(frames)


def sheet(paths: list[Path], labels: list[str], out: Path, width: int, columns: int) -> None:
    from PIL import Image, ImageDraw
    tiles = [Image.open(p).convert("RGB") for p in paths]
    columns = columns or len(tiles)
    gap, bar = 4, 18
    tile_w = (width - gap * (columns - 1)) // columns
    tiles = [fit(t, tile_w) for t in tiles]
    tile_w, tile_h = max(t.width for t in tiles), max(t.height for t in tiles)
    rows = (len(tiles) + columns - 1) // columns
    extra = bar if labels else 0
    canvas = Image.new("RGB", (columns * tile_w + gap * (columns - 1), rows * (tile_h + extra) + gap * (rows - 1)),
                       (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    for index, tile in enumerate(tiles):
        x = (index % columns) * (tile_w + gap)
        y = (index // columns) * (tile_h + extra + gap)
        canvas.paste(tile, (x, y))
        if labels:
            draw.text((x + 4, y + tile_h + 3), labels[index], fill=(20, 20, 20))
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() in (".jpg", ".jpeg", ".webp"):
        canvas.save(out, quality=88)
    else:
        canvas.save(out, optimize=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build previews from rendered frames (needs Pillow).")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("anim", help="animated WebP from a folder of PNG frames")
    p.add_argument("folder")
    p.add_argument("--out", required=True)
    p.add_argument("--width", type=int, default=480)
    p.add_argument("--fps", type=float, default=24)
    p.add_argument("--every", type=int, default=1)
    p.add_argument("--quality", type=int, default=75)
    p = sub.add_parser("sheet", help="contact sheet or side-by-side comparison")
    p.add_argument("images", nargs="+")
    p.add_argument("--labels", nargs="*", default=[])
    p.add_argument("--out", required=True)
    p.add_argument("--width", type=int, default=960)
    p.add_argument("--columns", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        if args.command == "anim":
            print(f"{animate(Path(args.folder), Path(args.out), args.width, args.fps, args.every, args.quality)} frames -> {args.out}")
        else:
            if args.labels and len(args.labels) != len(args.images):
                parser.error("give one label per image")
            sheet([Path(i) for i in args.images], args.labels, Path(args.out), args.width, args.columns)
            print(args.out)
    except ImportError:
        print("error: this script needs Pillow: python -m pip install pillow", file=sys.stderr)
        return 2
    except (ValueError, OSError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
