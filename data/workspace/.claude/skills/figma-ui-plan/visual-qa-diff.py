#!/usr/bin/env python3
"""
visual-qa-diff.py — Compare Figma export vs implementation screenshot
Generates pixelmatch diff image + structured discrepancy report.

Usage: python3 visual-qa-diff.py <figma.png> <impl.png> [--output <diff.png>] [--threshold 0.1]
Output: JSON report to stdout + diff image
"""

import json
import sys
import argparse
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFont
    import numpy as np
except ImportError:
    print("Install dependencies: pip install Pillow numpy", file=sys.stderr)
    sys.exit(1)


def pixel_diff(img1_path: str, img2_path: str, threshold: float = 0.1) -> dict:
    """Compare two images and return structured diff report."""
    img1 = Image.open(img1_path).convert("RGBA")
    img2 = Image.open(img2_path).convert("RGBA")

    # Resize to match if dimensions differ
    if img1.size != img2.size:
        target_size = max(img1.size[0], img2.size[0]), max(img1.size[1], img2.size[1])
        if img1.size != target_size:
            img1 = img1.resize(target_size, Image.LANCZOS)
        if img2.size != target_size:
            img2 = img2.resize(target_size, Image.LANCZOS)

    arr1 = np.array(img1, dtype=np.float32)
    arr2 = np.array(img2, dtype=np.float32)

    # Per-pixel difference
    diff = np.abs(arr1 - arr2)
    # Consider pixel different if any channel differs by > threshold*255
    diff_mask = np.any(diff > threshold * 255, axis=2)
    total_pixels = diff_mask.size
    diff_pixels = np.sum(diff_mask)
    diff_percent = round(float(diff_pixels / total_pixels * 100), 2)

    # Generate diff visualization (red overlay on different areas)
    diff_img = img2.copy()
    draw = ImageDraw.Draw(diff_img)
    if diff_pixels > 0:
        # Find bounding boxes of diff regions
        ys, xs = np.where(diff_mask)
        if len(ys) > 0:
            # Draw rectangles around clusters of differences
            step = 20
            for y_start in range(0, len(ys), step):
                for x_start in range(0, len(xs), step):
                    y_end = min(y_start + step, len(ys))
                    x_end = min(x_start + step, len(xs))
                    if y_end - y_start >= step // 2 and x_end - x_start >= step // 2:
                        y_min, y_max = ys[y_start:y_end].min(), ys[y_start:y_end].max()
                        x_min, x_max = xs[x_start:x_end].min(), xs[x_start:x_end].max()
                        if (y_max - y_min) > 5 and (x_max - x_min) > 5:
                            draw.rectangle(
                                [x_min, y_min, x_max, y_max],
                                outline="red",
                                width=2
                            )

    return {
        "dimensions": {"width": img2.size[0], "height": img2.size[1]},
        "totalPixels": int(total_pixels),
        "diffPixels": int(diff_pixels),
        "pixelDiffPercent": diff_percent,
        "passed": diff_percent < 2.0,
        "diffImage": diff_img
    }


def main():
    parser = argparse.ArgumentParser(description="Visual QA: Figma vs Implementation diff")
    parser.add_argument("figma", help="Path to Figma export PNG")
    parser.add_argument("impl", help="Path to implementation screenshot PNG")
    parser.add_argument("--output", "-o", default=None, help="Output diff image path")
    parser.add_argument("--threshold", "-t", type=float, default=0.1, help="Color difference threshold (0.0-1.0)")
    parser.add_argument("--report", "-r", default=None, help="Output JSON report path")
    args = parser.parse_args()

    if not Path(args.figma).exists():
        print(f"ERROR: Figma export not found: {args.figma}", file=sys.stderr)
        sys.exit(1)
    if not Path(args.impl).exists():
        print(f"ERROR: Implementation screenshot not found: {args.impl}", file=sys.stderr)
        sys.exit(1)

    result = pixel_diff(args.figma, args.impl, args.threshold)

    # Save diff image
    diff_path = args.output or args.impl.replace("impl-", "diff-")
    result["diffImage"].save(diff_path)
    result["diffImagePath"] = diff_path
    del result["diffImage"]  # Remove PIL object from JSON output

    # Save report
    report = {
        "figmaExport": args.figma,
        "implExport": args.impl,
        **result
    }

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        with open(args.report, "w") as f:
            json.dump(report, f, indent=2)
        print(f"[visual-qa] Report: {args.report}")

    # Output JSON to stdout
    print(json.dumps(report, indent=2))

    # Exit with status
    if result["passed"]:
        print(f"[visual-qa] PASS — {result['pixelDiffPercent']}% diff (< 2% threshold)")
        sys.exit(0)
    else:
        print(f"[visual-qa] FAIL — {result['pixelDiffPercent']}% diff (>= 2% threshold)")
        sys.exit(1)


if __name__ == "__main__":
    main()
