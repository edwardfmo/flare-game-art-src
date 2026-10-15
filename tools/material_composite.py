"""Composite the AO + emission material pass into a base_m atlas.

Run under Blender (needs numpy and bpy's EXR reader):
    blender -b --python tools/material_composite.py -- --log <json> --payload <dir> --out <dir>

Replays the same operation list as payload_composite.py, with the same
ownership rules, so base_m lands on exactly the texels the colour atlas and the
_h payload use. Kept separate from payload_composite.py so the verified height
path is not disturbed; the shared cost is re-reading the colour frames, which
the cache absorbs.

    R = ambient occlusion      G = roughness (constant today)
    B = emission mask          A = spare
"""
import argparse
import json
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import payload_codec as codec  # noqa: E402
import quality as quality_mod  # noqa: E402

CACHE_LIMIT = 24
_cache = {}
_order = []


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--log", required=True)
    p.add_argument("--payload", required=True)
    p.add_argument("--out", required=True)
    return p.parse_args(argv)


def read_image(path):
    """Return HxWx4 float64, top-down; Blender stores bottom-up but the log is PIL."""
    if path in _cache:
        return _cache[path]
    img = bpy.data.images.load(path, check_existing=False)
    try:
        img.colorspace_settings.name = 'Non-Color'
    except Exception:
        pass
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    arr = buf.reshape(h, w, 4)[::-1].astype(np.float64)
    _cache[path] = arr
    _order.append(path)
    while len(_order) > CACHE_LIMIT:
        _cache.pop(_order.pop(0), None)
    return arr


def load_calibrations(payload_root):
    calib = {}
    for entry in sorted(os.listdir(payload_root)):
        side = os.path.join(payload_root, entry, "calibration.json")
        if os.path.isfile(side):
            c = json.load(open(side))
            calib[quality_mod.base_output_dir(c["colour_dir"])] = c
    return calib


def material_frame(colour_png, calib_by_dir):
    d = quality_mod.base_output_dir(os.path.dirname(colour_png))
    c = calib_by_dir.get(d)
    if c is None:
        raise SystemExit("no capture for colour dir %s (frame %s)" % (d, colour_png))
    if "material" not in c:
        raise SystemExit("%s was captured without --material; re-run the capture stage"
                         % c["payload_dir"])
    stem = os.path.splitext(os.path.basename(colour_png))[0]
    path = os.path.join(c["payload_dir"], "material", stem + ".exr")
    if not os.path.isfile(path):
        raise SystemExit("missing material frame %s" % path)
    return path


def main():
    args = parse_args()
    doc = json.load(open(args.log))
    calib_by_dir = load_calibrations(args.payload)
    os.makedirs(args.out, exist_ok=True)
    print("calibrations: %d" % len(calib_by_dir))

    for sid, sheet in doc["sheets"].items():
        W, H = sheet["size"]
        ops = [o for o in doc["ops"] if o["sheet"] == sid]
        print("=== %s %dx%d  ops=%d ===" % (sheet["file"], W, H, len(ops)))

        own = np.zeros((H, W, 2), dtype=np.float64)
        sub_v = np.zeros((H, W, 2), dtype=np.float64)
        has_own = np.zeros((H, W), dtype=bool)
        has_sub = np.zeros((H, W), dtype=bool)
        comp_a = np.zeros((H, W), dtype=np.float64)

        for i, op in enumerate(ops):
            mat_p = material_frame(op["src"], calib_by_dir)
            colour = read_image(op["src"])
            mat = read_image(mat_p)
            if colour.shape[:2] != mat.shape[:2]:
                raise SystemExit("material frame %s is %s, colour is %s"
                                 % (mat_p, mat.shape[:2], colour.shape[:2]))
            if op["crop"]:
                l, t, r, b = op["crop"]
                colour, mat = colour[t:b, l:r], mat[t:b, l:r]
            th, tw = colour.shape[0], colour.shape[1]
            dx, dy = op["dest"]
            x0, y0 = max(0, dx), max(0, dy)
            x1, y1 = min(W, dx + tw), min(H, dy + th)
            if x0 >= x1 or y0 >= y1:
                continue
            sx0, sy0 = x0 - dx, y0 - dy
            src = (slice(sy0, sy0 + (y1 - y0)), slice(sx0, sx0 + (x1 - x0)))
            dst = (slice(y0, y1), slice(x0, x1))

            a_byte = np.floor(np.clip(colour[src][..., 3], 0.0, 1.0) * 255.0 + 0.5)
            vals = mat[src][..., :2]
            for mask, buf, flag in ((a_byte >= 128, own, has_own),
                                    (a_byte > 0, sub_v, has_sub)):
                if not mask.any():
                    continue
                bs, fs = buf[dst], flag[dst]
                bs[mask] = vals[mask]
                fs[mask] = True

            af = np.clip(colour[src][..., 3], 0.0, 1.0)
            comp_a[dst] = af + comp_a[dst] * (1.0 - af)
            if (i + 1) % 50 == 0:
                print("   %d/%d" % (i + 1, len(ops)))

        covered = np.floor(np.clip(comp_a, 0.0, 1.0) * 255.0 + 0.5) >= 128
        orphan = covered & ~has_own & ~has_sub
        if orphan.any():
            ys, xs = np.nonzero(orphan)
            raise SystemExit("%d covered texels have no owner, first at (x=%d, y=%d)"
                             % (orphan.sum(), xs[0], ys[0]))

        vals = np.where(has_own[..., None], own, sub_v)
        use = has_own | has_sub
        ao = np.clip(vals[..., 0], 0.0, 1.0)
        em = np.clip(vals[..., 1], 0.0, 1.0)

        out = np.zeros((H, W, 4), dtype=np.uint8)
        out[..., 0] = np.floor(ao * 255.0 + 0.5).astype(np.uint8)
        out[..., 1] = codec.ROUGHNESS_CONST
        out[..., 2] = np.floor(em * 255.0 + 0.5).astype(np.uint8)
        out[..., 3] = codec.MATERIAL_SPARE
        out[~use] = codec.UNCOVERED_MATERIAL_RGBA
        out[~covered] = codec.UNCOVERED_MATERIAL_RGBA

        stem = os.path.splitext(sheet["file"])[0] + "_m"
        out.tofile(os.path.join(args.out, stem + ".raw"))
        aoc = ao[covered]
        meta = {
            "file": stem + ".png",
            "size": [W, H],
            "covered_texels": int(covered.sum()),
            "ao_min": float(aoc.min()) if aoc.size else 1.0,
            "ao_mean": float(aoc.mean()) if aoc.size else 1.0,
            "ao_p5": float(np.percentile(aoc, 5)) if aoc.size else 1.0,
            "emissive_texels": int((em[covered] > 0.0).sum()),
        }
        json.dump(meta, open(os.path.join(args.out, stem + ".json"), "w"), indent=2)
        print("   covered=%d ao=[%.3f mean %.3f p5 %.3f] emissive=%d"
              % (meta["covered_texels"], meta["ao_min"], meta["ao_mean"],
                 meta["ao_p5"], meta["emissive_texels"]))


main()
