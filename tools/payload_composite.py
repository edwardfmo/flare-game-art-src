"""Composite float height + view-space normals into the grassland payload atlas.

Run under Blender (needs numpy and bpy's EXR reader):
    blender -b --python tools/payload_composite.py -- --log <json> --payload <dir> --out <dir>

Replays the operation list recorded by composite_log.py so the payload lands on
exactly the texels the colour atlas uses. Height and normal are carried as
floats and quantised exactly once, at the end.

Ownership, per the plan:
  1. the topmost source layer whose own alpha byte is >= 128 wins;
  2. else, if the composited alpha is >= 128, the topmost layer with alpha > 0;
  3. else abort naming the texel - a covered texel is never sentinelled.
One layer supplies both height and normal; they are never mixed or averaged.
"""
import argparse
import json
import os
import sys

import bpy
import numpy as np


WATERFALL_CURTAIN_START_Z = 0.97
WATERFALL_CURTAIN_FULL_Z = 0.22
WATERFALL_NORMAL_BLEND = 0.82

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import payload_codec as codec  # noqa: E402
import quality as quality_mod  # noqa: E402

CACHE_LIMIT = 24
MAX_FLIP_RATIO = 0.25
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
    """Return HxWx4 float64, top-down.

    Blender stores pixels bottom-up; PIL, and therefore every destination
    coordinate in the operation log, is top-down. The flip is not cosmetic.
    """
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


def frame_payload(colour_png, calib_by_dir):
    """Resolve a colour frame to its (position, normal, calibration, frame) siblings."""
    d = quality_mod.base_output_dir(os.path.dirname(colour_png))
    c = calib_by_dir.get(d)
    if c is None:
        raise SystemExit("no payload capture for colour dir %s (frame %s)" % (d, colour_png))
    stem = os.path.splitext(os.path.basename(colour_png))[0]
    pos = os.path.join(c["payload_dir"], "position", stem + ".exr")
    nrm = os.path.join(c["payload_dir"], "normal", stem + ".exr")
    for p in (pos, nrm):
        if not os.path.isfile(p):
            raise SystemExit("missing payload frame %s" % p)
    return pos, nrm, c, int(stem)


def ground_z_for(c, frame):
    """A blend may span several anchor planes - grassland_walls carries both the
    full cliffs and the half-height water cliffs in one frame range."""
    for a, b, z in (c.get("ground_z_ranges") or []):
        if a <= frame <= b:
            return z
    return c["ground_z"]


def camera_matrix_for(c, frame):
    """Per-frame camera, falling back to the single matrix for static rigs."""
    by = c.get("camera_matrix_by_frame") or {}
    return by.get(str(frame), c["camera_matrix_world"])


def view_normal(world_n, matrix_world):
    m = np.array(matrix_world, dtype=np.float64)[:3, :3]
    m = m / np.linalg.norm(m, axis=0, keepdims=True)
    return world_n @ np.linalg.inv(m).T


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

        h_own = np.zeros((H, W), dtype=np.float64)
        n_own = np.zeros((H, W, 2), dtype=np.float32)
        has_own = np.zeros((H, W), dtype=bool)
        h_sub = np.zeros((H, W), dtype=np.float64)
        n_sub = np.zeros((H, W, 2), dtype=np.float32)
        has_sub = np.zeros((H, W), dtype=bool)
        comp_a = np.zeros((H, W), dtype=np.float64)
        nz_min = 1.0
        n_total = 0
        n_flipped = 0

        for i, op in enumerate(ops):
            pos_p, nrm_p, c, frame_no = frame_payload(op["src"], calib_by_dir)
            colour = read_image(op["src"])
            pos = read_image(pos_p)
            nrm = read_image(nrm_p)
            if op["crop"]:
                l, t, r, b = op["crop"]
                colour, pos, nrm = colour[t:b, l:r], pos[t:b, l:r], nrm[t:b, l:r]
            th, tw = colour.shape[0], colour.shape[1]
            dx, dy = op["dest"]
            x0, y0 = max(0, dx), max(0, dy)
            x1, y1 = min(W, dx + tw), min(H, dy + th)
            if x0 >= x1 or y0 >= y1:
                continue
            sx0, sy0 = x0 - dx, y0 - dy
            sub = (slice(sy0, sy0 + (y1 - y0)), slice(sx0, sx0 + (x1 - x0)))
            dst = (slice(y0, y1), slice(x0, x1))

            a_byte = np.floor(np.clip(colour[sub][..., 3], 0.0, 1.0) * 255.0 + 0.5)
            z_m = codec.height_from_world_z(
                pos[sub][..., 2], ground_z_for(c, frame_no), c["texels_per_bu"],
                c["raw_to_final_scale"], c["screen_px_per_texel"])
            wn = nrm[sub][..., :3]
            vn = view_normal(wn.reshape(-1, 3),
                             camera_matrix_for(c, frame_no)).reshape(wn.shape)
            ln = np.linalg.norm(vn, axis=-1)
            good = ln > 1e-6
            vn[good] /= ln[good][..., None]
            # Two-sided. EEVEE renders unculled, so single-sided art legitimately
            # shows back-facing polygons; the visible side is the one facing the
            # camera, so those normals are mirrored. A wrong world->view basis
            # would mirror most of the corpus, which MAX_FLIP_RATIO catches.
            back = good & (vn[..., 2] < 0.0)
            vn[back] *= -1.0

            # The waterfall curtain is encoded with a deliberately softened
            # normal so directional lights do not break it into dark facets.
            # Horizontal water remains byte-for-byte on the original path;
            # the blend starts only where the source mesh turns downward.
            if str(c.get("key", "")).endswith("_waterfall"):
                world_len = np.linalg.norm(wn, axis=-1)
                world_good = world_len > 1e-6
                abs_world_z = np.ones_like(world_len)
                abs_world_z[world_good] = np.abs(wn[..., 2][world_good]) / world_len[world_good]
                curtain = np.clip(
                    (WATERFALL_CURTAIN_START_Z - abs_world_z)
                    / (WATERFALL_CURTAIN_START_Z - WATERFALL_CURTAIN_FULL_Z),
                    0.0, 1.0)
                curtain = curtain * curtain * (3.0 - 2.0 * curtain)
                blend = (curtain * WATERFALL_NORMAL_BLEND)[..., None]
                camera_facing = np.zeros_like(vn)
                camera_facing[..., 2] = 1.0
                vn = vn * (1.0 - blend) + camera_facing * blend
                ln = np.linalg.norm(vn, axis=-1)
                good = ln > 1e-6
                vn[good] /= ln[good][..., None]

            strong = a_byte >= 128
            weak = a_byte > 0
            if strong.any():
                n_total += int(strong.sum())
                n_flipped += int((back & strong).sum())
                nz_min = min(nz_min, float(vn[..., 2][strong].min()))
            for mask, hb, nb, flag in ((strong, h_own, n_own, has_own),
                                       (weak, h_sub, n_sub, has_sub)):
                if not mask.any():
                    continue
                hs, ns, fs = hb[dst], nb[dst], flag[dst]
                hs[mask] = z_m[mask]
                ns[mask] = vn[..., :2][mask]
                fs[mask] = True

            af = np.clip(colour[sub][..., 3], 0.0, 1.0)
            ca = comp_a[dst]
            comp_a[dst] = af + ca * (1.0 - af)
            if (i + 1) % 50 == 0:
                print("   %d/%d" % (i + 1, len(ops)))

        flip_ratio = n_flipped / max(n_total, 1)
        if flip_ratio > MAX_FLIP_RATIO:
            raise SystemExit("%.1f%% of covered normals faced away from the camera; "
                             "that is a world->view basis error, not single-sided art"
                             % (100.0 * flip_ratio))
        if nz_min < -1e-6:
            raise SystemExit("a normal survived the two-sided flip with nz=%.6f" % nz_min)

        covered = np.floor(np.clip(comp_a, 0.0, 1.0) * 255.0 + 0.5) >= 128
        rule2 = covered & ~has_own & has_sub
        orphan = covered & ~has_own & ~has_sub
        if orphan.any():
            ys, xs = np.nonzero(orphan)
            raise SystemExit("%d covered texels have no owner, first at (x=%d, y=%d)"
                             % (orphan.sum(), xs[0], ys[0]))

        height = np.where(has_own, h_own, h_sub)
        nxy = np.where(has_own[..., None], n_own, n_sub).astype(np.float64)
        use = has_own | has_sub

        raw = np.clip((np.clip(height, codec.HEIGHT_MIN_M, codec.HEIGHT_MAX_M)
                       + codec.HEIGHT_OFFSET_M) / (codec.HEIGHT_SCALE_M / 65536.0)
                      + 0.5, 0, 65535).astype(np.int64)
        out = np.zeros((H, W, 4), dtype=np.uint8)
        out[..., 2] = np.where(use, (raw >> 8) & 0xFF, codec.GROUND_B)
        out[..., 3] = np.where(use, raw & 0xFF, codec.GROUND_A)

        rg = np.clip(np.floor((nxy * 0.5 + 0.5) * 255.0 + 0.5), 0, 255).astype(np.uint8)
        sentinel = use & (rg[..., 0] == 0) & (rg[..., 1] == 0)
        if sentinel.any():
            ys, xs = np.nonzero(sentinel)
            raise SystemExit("valid normal encoded to the (0,0) missing sentinel at "
                             "(x=%d, y=%d)" % (xs[0], ys[0]))
        out[..., 0] = np.where(use, rg[..., 0], codec.FLAT_NORMAL_R)
        out[..., 1] = np.where(use, rg[..., 1], codec.FLAT_NORMAL_G)
        out[~covered] = codec.UNCOVERED_RGBA

        stem = os.path.splitext(sheet["file"])[0] + "_h"
        out.tofile(os.path.join(args.out, stem + ".raw"))
        meta = {
            "file": stem + ".png",
            "size": [W, H],
            "covered_texels": int(covered.sum()),
            "owner_rule1": int((covered & has_own).sum()),
            "owner_rule2": int(rule2.sum()),
            "height_min_m": float(height[use].min()) if use.any() else 0.0,
            "height_max_m": float(height[use].max()) if use.any() else 0.0,
            "min_view_nz": nz_min,
            "normals_flipped_pct": 100.0 * flip_ratio,
        }
        json.dump(meta, open(os.path.join(args.out, stem + ".json"), "w"), indent=2)
        print("   covered=%d rule1=%d rule2=%d height=[%.3f, %.3f] m min_nz=%.4f flipped=%.2f%%"
              % (meta["covered_texels"], meta["owner_rule1"], meta["owner_rule2"],
                 meta["height_min_m"], meta["height_max_m"], nz_min, 100.0 * flip_ratio))


main()
