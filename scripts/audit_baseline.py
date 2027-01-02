#!/usr/bin/env python3
"""Audit baseline dark icons in module/DarIconComplete-NoMount/ for quality defects."""

import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image

BG_HEX = (0x22, 0x22, 0x22)


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


BG_LUM = float(
    0.2126 * srgb_to_linear(np.array(BG_HEX[0]))
    + 0.7152 * srgb_to_linear(np.array(BG_HEX[1]))
    + 0.0722 * srgb_to_linear(np.array(BG_HEX[2]))
)


def real_image_format(path: Path) -> str:
    head = path.read_bytes()[:16]
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    if head[:3] == b"\xff\xd8\xff":
        return "JPEG"
    return "OTHER"


def audit_rec_night(path: Path, pkg_dir: Path, is_data: bool = False) -> dict:
    issues: list[str] = []
    metrics: dict = {}

    fmt = real_image_format(path)
    metrics["format"] = fmt
    if fmt != "PNG":
        issues.append(f"non-PNG({fmt})")

    im = Image.open(path)
    w, h = im.size
    metrics["width"] = w
    metrics["height"] = h
    if (w, h) not in ((240, 240), (180, 180)):
        issues.append(f"odd-size({w}x{h})")

    arr = np.asarray(im.convert("RGBA"), dtype=np.uint8)
    rgb = arr[:, :, :3].astype(np.float32)
    alpha = arr[:, :, 3]

    sibling_names = {p.name for p in pkg_dir.iterdir() if p.is_file()}
    is_single = len(sibling_names) == 1
    is_game = "game_app.png" in sibling_names or is_data
    metrics["single_file"] = is_single
    metrics["is_game"] = is_game

    # 1. Corner alpha
    corners = [int(alpha[0, 0]), int(alpha[0, w - 1]), int(alpha[h - 1, 0]), int(alpha[h - 1, w - 1])]
    metrics["corners"] = corners
    if not is_game and any(c > 20 for c in corners):
        issues.append(f"opaque-corners({corners})")

    # 2. Corner watermark (small isolated cluster in bottom-right 12% corner)
    br = alpha[int(h * 0.88):, int(w * 0.88):] > 20
    br_px = int(br.sum())
    sep_col = int((alpha[int(h * 0.82):, int(w * 0.85)] > 20).sum())
    sep_row = int((alpha[int(h * 0.85), int(w * 0.82):] > 20).sum())
    if 2 <= br_px <= int(w * h * 0.015) and sep_col == 0 and sep_row == 0 and all(c < 10 for c in corners):
        issues.append(f"corner-watermark(br_px={br_px})")
        metrics["br_px"] = br_px

    # 3. White cutout fringe vs interior
    fg = alpha >= 25
    if int(fg.sum()) == 0:
        issues.append("empty")
        return {"issues": issues, "metrics": metrics}

    pad = np.pad(alpha < 15, 1, mode="constant", constant_values=True)
    has_trans_nb = pad[:-2, 1:-1] | pad[2:, 1:-1] | pad[1:-1, :-2] | pad[1:-1, 2:]
    edge = fg & ((alpha < 235) | has_trans_nb)
    interior = fg & (~edge)

    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = mx - mn
    pale = (mx > 200) & (sat < 45)

    b_tot = int(edge.sum())
    i_tot = int(interior.sum())
    if b_tot > 40 and i_tot > 100:
        br_ratio = float(pale[edge].mean())
        ir_ratio = float(pale[interior].mean())
        metrics["edge_white_ratio"] = round(br_ratio, 3)
        metrics["interior_white_ratio"] = round(ir_ratio, 3)
        if br_ratio > 0.25 and (br_ratio - ir_ratio) > 0.16:
            issues.append(f"white-fringe(b={br_ratio:.2f},i={ir_ratio:.2f})")

    # 4. Proper WCAG contrast against #222222 (avoids false positives on vivid red/blue)
    fg_eval = alpha >= 40
    if int(fg_eval.sum()) > 50:
        lin = srgb_to_linear(rgb[fg_eval])
        lum = 0.2126 * lin[:, 0] + 0.7152 * lin[:, 1] + 0.0722 * lin[:, 2]
        hi = np.maximum(lum, BG_LUM)
        lo = np.minimum(lum, BG_LUM)
        contrast = (hi + 0.05) / (lo + 0.05)
        chroma = sat[fg_eval] / 255.0
        low_neutral = (contrast < 2.5) & (chroma < 0.25)
        low_ratio = float(low_neutral.mean())
        med_contrast = float(np.median(contrast))
        metrics["median_contrast"] = round(med_contrast, 2)
        metrics["low_neutral_ratio"] = round(low_ratio, 3)
        if med_contrast < 1.9 or (low_ratio > 0.60 and float(np.percentile(contrast, 85)) < 3.0):
            issues.append(f"low-contrast(med={med_contrast:.2f},dark={low_ratio:.2f})")

    # 5. Bounding box & fill ratio on single-file icons (and severe outliers)
    ys, xs = np.where(alpha > 16)
    if len(xs) > 0:
        bw = int(xs.max() - xs.min() + 1)
        bh = int(ys.max() - ys.min() + 1)
        fill = max(bw, bh) / max(w, h)
        cx = (xs.min() + xs.max()) / 2.0 / w
        cy = (ys.min() + ys.max()) / 2.0 / h
        metrics["fill"] = round(float(fill), 3)
        metrics["center"] = [round(float(cx), 3), round(float(cy), 3)]
        if not is_game and fill < 0.46:
            issues.append(f"too-small({fill:.2f})")
        elif is_single and not is_game and fill > 0.90:
            issues.append(f"too-large({fill:.2f})")

    return {"issues": issues, "metrics": metrics}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit baseline NoMount dark icons.")
    parser.add_argument("--module", default="module/DarIconComplete-NoMount")
    parser.add_argument("--out", default="config/baseline-audit.json")
    args = parser.parse_args()

    repo = Path(__file__).resolve().parent.parent
    mod = repo / args.module
    out_path = repo / args.out

    results: list[dict] = []
    fake_pngs: list[dict] = []

    for section, base, is_data in [
        ("hdpi", mod / "my_product/media/theme/uxicons/hdpi", False),
        ("data", mod / "data/oplus/uxicons", True),
    ]:
        if not base.is_dir():
            continue
        for pkg_dir in sorted(base.iterdir()):
            if not pkg_dir.is_dir():
                continue
            # Check all rec_night*.png for fake PNG encoding (e.g., WebP disguised as .png)
            for fp in sorted(pkg_dir.glob("rec_night*.png")):
                rfmt = real_image_format(fp)
                if rfmt != "PNG":
                    fake_pngs.append({
                        "section": section,
                        "package": pkg_dir.name,
                        "file": fp.name,
                        "real_format": rfmt,
                    })
            rn = pkg_dir / "rec_night.png"
            if not rn.is_file():
                continue
            audit = audit_rec_night(rn, pkg_dir, is_data=is_data)
            if audit["issues"]:
                results.append({
                    "section": section,
                    "package": pkg_dir.name,
                    "issues": audit["issues"],
                    "metrics": audit["metrics"],
                })

    summary_counts: dict[str, int] = {}
    for r in results:
        for iss in r["issues"]:
            key = iss.split("(", 1)[0]
            summary_counts[key] = summary_counts.get(key, 0) + 1

    report = {
        "module": args.module,
        "flagged_count": len(results),
        "fake_png_count": len(fake_pngs),
        "issue_counts": dict(sorted(summary_counts.items())),
        "fake_pngs": fake_pngs,
        "flagged": results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"=== Baseline Audit: {args.module} ===")
    print(f"Flagged rec_night.png : {len(results)}")
    print(f"Issue breakdown       : {report['issue_counts']}")
    print(f"Fake-PNG rec_night*   : {len(fake_pngs)}")
    for fp in fake_pngs:
        print(f"  FAKE-PNG: {fp['section']}/{fp['package']}/{fp['file']} -> {fp['real_format']}")
    print(f"\nAll flagged ({len(results)}):")
    for r in results:
        print(f"  [{r['section']}] {r['package']}: {', '.join(r['issues'])}")
    print(f"\nSaved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
