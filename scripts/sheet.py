"""Render a complete reference page for reading and print its native text."""
import argparse
import hashlib
import math
import json
from pathlib import Path

import pymupdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output_png", type=Path)
    parser.add_argument("--page", type=int, default=1, help="1-based page number")
    parser.add_argument("--dpi", type=int, default=160)
    parser.add_argument("--clip", type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"),
                        help="displayed page rectangle in points, origin at top left")
    args = parser.parse_args()
    if args.dpi <= 0 or args.output_png.suffix.lower() != ".png":
        parser.error("Use a positive DPI and a .png output.")
    with pymupdf.open(args.source) as document:
        if not 1 <= args.page <= len(document):
            parser.error(f"Expected a page between 1 and {len(document)}.")
        page = document[args.page - 1]
        clip = pymupdf.Rect(args.clip) if args.clip else page.rect
        if not all(math.isfinite(x) for x in clip) or clip.is_empty or clip not in page.rect:
            parser.error("Clip must be a nonempty rectangle inside the displayed page")
        pix = page.get_pixmap(dpi=args.dpi, alpha=False, clip=clip)
        evidence = {"file": args.source.name, "pages": len(document), "page": args.page,
                    "rotation_deg": page.rotation, "page_rect_pt": list(page.rect),
                    "image_px": [pix.width, pix.height], "dpi": args.dpi, "clip_pt": list(clip),
                    "native_text": page.get_text("text", sort=True, clip=clip * page.derotation_matrix)}
        image = pix.tobytes("png")
    with args.source.open("rb") as stream:
        evidence["source_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    args.output_png.parent.mkdir(parents=True, exist_ok=True)
    with args.output_png.open("xb") as output:
        output.write(image)
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
