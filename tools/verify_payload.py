"""Exhaustively verify a generated payload atlas against its colour atlas.

Run under Blender (PIL + numpy):
    blender -b --python tools/verify_payload.py -- --build <dir> --colour <dir>

Scans every texel, not a lattice: once R/G carry normals there is no channel
left whose constancy a sample could stand in for.
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import payload_codec as codec  # noqa: E402

TH = 384
TW = 192
DECORATION_M = 0.10
PLANE_TOL_M = 0.002


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--build", required=True)
    p.add_argument("--colour", required=True)
    return p.parse_args(argv)


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    return bool(ok)


def main():
    args = parse_args()
    failures = 0
    for colour_name in ("tileset_grassland.png", "tileset_grassland_water.png"):
        stem = os.path.splitext(colour_name)[0] + "_h"
        pay_path = os.path.join(args.build, stem + ".png")
        col_path = os.path.join(args.colour, colour_name)
        if not os.path.isfile(pay_path):
            print("== %s ==\n  [FAIL] payload missing: %s" % (colour_name, pay_path))
            failures += 1
            continue
        meta = json.load(open(os.path.join(args.build, stem + ".json")))
        pay = np.asarray(Image.open(pay_path).convert("RGBA"))
        col = np.asarray(Image.open(col_path).convert("RGBA"))
        print("== %s -> %s ==" % (colour_name, stem + ".png"))

        ok = check("dimensions match colour atlas", pay.shape == col.shape,
                   "%s vs %s" % (pay.shape, col.shape))
        failures += not ok
        if pay.shape != col.shape:
            continue

        R, G, B, A = pay[..., 0], pay[..., 1], pay[..., 2], pay[..., 3]
        uncovered = (R == 0) & (G == 0) & (B == 128) & (A == 0)
        covered = ~uncovered
        col_cov = col[..., 3] >= 128

        mism = int((covered != col_cov).sum())
        failures += not check("coverage equals colour alpha>=128 exactly", mism == 0,
                              "%d mismatching texels" % mism)

        nx = R[covered].astype(np.float64) / 255.0 * 2.0 - 1.0
        ny = G[covered].astype(np.float64) / 255.0 * 2.0 - 1.0
        r2 = nx * nx + ny * ny
        slack = 1.0 + 2.0 * (2.0 / 255.0)
        bad = int((r2 > slack).sum())
        failures += not check("decoded normals inside the unit disc", bad == 0,
                              "%d texels exceed 1 (max %.4f)" % (bad, r2.max() if r2.size else 0))

        sent = int(((R == 0) & (G == 0) & covered).sum())
        failures += not check("no (0,0) normal sentinel on covered texels", sent == 0,
                              "%d texels" % sent)

        raw = B.astype(np.int64) * 256 + A.astype(np.int64)
        z = (raw - codec.HEIGHT_ZERO_CODE).astype(np.float64) * codec.HEIGHT_UNIT_M
        zc = z[covered]
        failures += not check("height finite and in range",
                              bool(np.isfinite(zc).all())
                              and bool((np.abs(zc) <= codec.HEIGHT_OFFSET_M).all()),
                              "[%.3f, %.3f] m" % (zc.min(), zc.max()) if zc.size else "empty")

        sat = int(((raw == 0) | (raw == 65535)).sum() * covered.any())
        failures += not check("no height saturation", sat == 0, "%d texels at an endpoint" % sat)

        if colour_name == "tileset_grassland.png":
            # Rows 0-1 are the floor and stone-path tiles: flat geometry at
            # world z = 0, so every covered texel must be the ground sentinel.
            band = slice(0, 2 * TH)
            fb, fa = B[band], A[band]
            fcov = covered[band]
            n = int(fcov.sum())
            exact = int(((fb == 128) & (fa == 0) & fcov).sum())
            failures += not check("flat floor rows decode to the ground sentinel",
                                  n > 0 and exact == n, "%d/%d texels" % (exact, n))

            def band(r0, r1, c0=0, c1=16):
                m = np.zeros(covered.shape, dtype=bool)
                m[r0 * TH:r1 * TH, c0 * TW:c1 * TW] = True
                return m & covered

            def anchored_top(label, mask, min_below):
                zz = z[mask]
                n = zz.size
                # Counted as a tolerance, not as the exact ground-sentinel byte:
                # at the 1 mm quantum a face sampled at a pixel centre lands a
                # code or two off the plane without being misanchored.
                on_plane = int((np.abs(zz) <= PLANE_TOL_M).sum())
                # Rim decoration - loose rocks, grass tufts - legitimately stands
                # proud of the walkable plane, so this allows a few cm rather
                # than demanding nothing exceed 0.
                a = check("%s sit on the 0 reference plane" % label,
                          n > 0 and zz.max() <= DECORATION_M and on_plane > n * 0.01,
                          "max %+.3f m, %.2f%% within %.0f mm of the plane"
                          % (zz.max() if n else 0, 100.0 * on_plane / max(n, 1),
                             PLANE_TOL_M * 1000))
                b = check("%s descend below the top plane" % label,
                          n > 0 and zz.min() < min_below,
                          "min %+.3f m" % (zz.min() if n else 0))
                return (not a) + (not b)

            # Row 2 plus row 3 cols 0-9 are the full cliffs; row 3 cols 10-15
            # hold the tent and trunk, which stand on the ground plane.
            failures += anchored_top("cliff rows", band(2, 3) | band(3, 4, 0, 10), -1.5)
            # Rows 23-24 are the no-water cliffs, rendered from the half-height
            # water frames, so they fall about half as far.
            failures += anchored_top("no-water cliff rows",
                                     band(23, 24) | band(24, 25, 0, 10), -0.5)
            failures += anchored_top("slope rows", band(25, 27), -0.5)

        print("  stats: covered=%d  rule1=%d  rule2=%d  height=[%.3f, %.3f] m  min_view_nz=%.4f"
              % (meta["covered_texels"], meta["owner_rule1"], meta["owner_rule2"],
                 meta["height_min_m"], meta["height_max_m"], meta["min_view_nz"]))

    print("\nVERIFY %s (%d failures)" % ("OK" if failures == 0 else "FAILED", failures))
    if failures:
        raise SystemExit(1)


main()
