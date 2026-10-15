"""Render one character's equipment sheets: colour plus the _h payload.

Run under Blender:
    blender -b hero.blend --python tools/character_capture.py -- --out <dir> [options]

Mirrors the blend's own RenderAll: per equipment part it isolates the part and
its mask, rotates RenderPlatform through 8 directions, renders the frame range,
and pastes the frames into a (frames x 8) grid. Alongside each colour frame it
renders one packed EXR carrying the world normal in RGB and world Z in A, which
becomes the schema-3 _h sheet.

Unlike the tile atlas, every frame owns its own cell, so there is no compositing
and no ownership rule - each cell has exactly one source.

Nothing is written back to the .blend.
"""
import argparse
import glob
import json
import os
import shutil
import sys
from math import radians

import bpy
import numpy as np
from PIL import Image
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import payload_codec as codec  # noqa: E402

DIRECTIONS = 8
ROLL_EPS = 1e-4
# A character sweeps through 360 degrees, so a thin single-sided part such as a
# shield legitimately shows its back face in roughly half the directions - the
# kite shield measures 31%, rising smoothly from 0% facing the camera to 87%
# facing away. This bound only catches something pathological; the real guard on
# the world->view basis is assert_basis(), which does not depend on the art.
MAX_FLIP_RATIO = 0.75


def assert_basis(cam_basis, char):
    """World up must tilt toward an overhead camera, i.e. positive view Z.

    An inverted or mis-transposed basis flips this sign, and it is checkable
    without reference to any geometry. The grassland cameras give
    (0, 0.866, 0.5); the hero and heroine cameras give the same.
    """
    up_view = np.linalg.inv(cam_basis) @ np.array([0.0, 0.0, 1.0])
    if up_view[2] <= 0.0:
        raise SystemExit("%s: world up maps to view Z %.4f; the world->view basis "
                         "is inverted" % (char, up_view[2]))
    return up_view


def direction_camera_matrices(platform, camera):
    """The camera matrix at each of the eight directions.

    RenderPlatform parents the *camera and the lights*, not the character, so
    the rig orbits a stationary subject. A basis sampled once is therefore only
    valid for the direction it was sampled at; every other direction's
    view-space normals come out rotated by 45 degrees per step, which is a
    silent R/G error no basis self-check can catch (a basis spun about world Z
    still maps world up to positive view Z).

    Sampling here mirrors the render loop's own cumulative +45 degrees, and
    eight steps return the platform to its starting rotation. Blends whose
    platform turns the subject instead simply yield eight identical matrices,
    for which this is still correct.
    """
    mats = []
    for _ in range(DIRECTIONS):
        rot = platform.rotation_euler
        rot[2] = rot[2] + radians(45)
        platform.rotation_euler = rot
        bpy.context.view_layer.update()
        mats.append([list(r) for r in camera.matrix_world])
    return mats


def basis_of(matrix):
    m = np.array(matrix, dtype=np.float64)[:3, :3]
    return m / np.linalg.norm(m, axis=0, keepdims=True)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--parts", default=None,
                   help="comma-separated part names; default is every part")
    p.add_argument("--only-visible", action="store_true",
                   help="honour the viewport hide flag, as RenderAll does")
    p.add_argument("--holdout", action="store_true",
                   help="restore RenderAll's behaviour and let the body holdout "
                        "mask clip each part; off by default, since per-pixel "
                        "depth now resolves the same occlusion at runtime")
    p.add_argument("--colour-only", action="store_true")
    p.add_argument("--ground-z", type=float, default=0.0)
    p.add_argument("--force", action="store_true")
    p.add_argument("--list", action="store_true")
    p.add_argument("--keep-payload-frames", action="store_true")
    p.add_argument("--resolution-divisor", type=int, default=1,
                   help="render at 1/N the authored resolution")
    return p.parse_args(argv)


def calibrate(scene, camera):
    if camera.data.type != 'ORTHO':
        raise SystemExit("camera %r is %s, expected ORTHO" % (camera.name, camera.data.type))
    frame = camera.data.view_frame(scene=scene)
    view_h = max(v.y for v in frame) - min(v.y for v in frame)
    eff_y = int(scene.render.resolution_y * scene.render.resolution_percentage / 100)
    q = camera.matrix_world.to_quaternion()
    up = q @ Vector((0.0, 1.0, 0.0))
    right = q @ Vector((1.0, 0.0, 0.0))
    wz = Vector((0.0, 0.0, 1.0))
    if abs(up.dot(wz)) <= ROLL_EPS:
        raise SystemExit("camera %r: screen up is orthogonal to world Z" % camera.name)
    if abs(right.dot(wz)) > ROLL_EPS:
        raise SystemExit("camera %r is rolled: screen_right.z=%.6g" % (camera.name, right.dot(wz)))
    return (eff_y / view_h) * abs(up.dot(wz))


def enumerate_parts(scene, only_visible):
    """Equipment parts for hero/heroine, or one implicit part for everything else.

    Enemy and NPC blends have no `sets` collection: the whole scene is the
    subject and RenderAll emits a single sheet. They share the 8-direction grid
    layout, so they are modelled here as one unnamed part.
    """
    sets = bpy.data.collections.get("sets")
    if sets is None:
        name = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
        return [(None, None, 0, 0, name)]
    out = []
    for group in sets.children:
        for part in list(group.all_objects):
            if "equip_slot" not in part:
                continue
            if only_visible and part.hide_get():
                continue
            variants = [0]
            if "variant" in part:
                variants = list(range(0, int(part.id_properties_ui("variant").as_dict()["max"]) + 1))
            # heroine.blend renders every skinned part twice, as female and
            # female_dark. The saved state is whichever skin the artist last
            # used, so both must be driven explicitly or the output silently
            # becomes one arbitrary variant.
            skins = [0, 1] if "skin" in list(part.keys()) else [0]
            for sk in skins:
                for v in variants:
                    name = part.name + ("_alt%d" % v if v > 0 else "") + ("_dark" if sk else "")
                    out.append((group, part, v, sk, name))
    return out


def build_payload_tree(scene, view_layer):
    """Pack the world normal into RGB and world Z into A of one EXR.

    Position and Normal as separate passes would cost a third render per frame;
    over 8 directions x 32 frames x ~131 parts that is tens of hours.
    """
    ng = bpy.data.node_groups.new("CharacterPayload", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    rl.layer = view_layer.name
    out = ng.nodes.new("NodeGroupOutput")
    sep_n = ng.nodes.new("CompositorNodeSeparateColor"); sep_n.mode = 'RGB'
    sep_p = ng.nodes.new("CompositorNodeSeparateColor"); sep_p.mode = 'RGB'
    comb = ng.nodes.new("CompositorNodeCombineColor"); comb.mode = 'RGB'
    ng.links.new(rl.outputs["Normal"], sep_n.inputs[0])
    ng.links.new(rl.outputs["Position"], sep_p.inputs[0])
    ng.links.new(sep_n.outputs[0], comb.inputs["Red"])
    ng.links.new(sep_n.outputs[1], comb.inputs["Green"])
    ng.links.new(sep_n.outputs[2], comb.inputs["Blue"])
    ng.links.new(sep_p.outputs[2], comb.inputs["Alpha"])
    return ng, rl, comb, out


def read_exr(path):
    img = bpy.data.images.load(path, check_existing=False)
    try:
        img.colorspace_settings.name = 'Non-Color'
    except Exception:
        pass
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return buf.reshape(h, w, 4)[::-1].astype(np.float64)


def encode_frame(colour_png, payload_exr, cam_basis, calib):
    """One frame -> RGBA8 schema-3 payload tile."""
    col = np.asarray(Image.open(colour_png).convert("RGBA"))
    pay = read_exr(payload_exr)
    h, w = col.shape[0], col.shape[1]
    covered = col[..., 3] >= 128

    z_m = codec.height_from_world_z(pay[..., 3], calib["ground_z"], calib["texels_per_bu"],
                                   calib["raw_to_final_scale"], calib["screen_px_per_texel"])
    wn = pay[..., :3]
    vn = (wn.reshape(-1, 3) @ np.linalg.inv(cam_basis).T).reshape(wn.shape)
    ln = np.linalg.norm(vn, axis=-1)
    good = ln > 1e-6
    vn[good] /= ln[good][..., None]
    back = good & (vn[..., 2] < 0.0)
    vn[back] *= -1.0

    raw = np.clip((np.clip(z_m, codec.HEIGHT_MIN_M, codec.HEIGHT_MAX_M) + codec.HEIGHT_OFFSET_M)
                  / (codec.HEIGHT_SCALE_M / 65536.0) + 0.5, 0, 65535).astype(np.int64)
    rg = np.clip(np.floor((vn[..., :2] * 0.5 + 0.5) * 255.0 + 0.5), 0, 255).astype(np.uint8)

    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., 0] = rg[..., 0]
    out[..., 1] = rg[..., 1]
    out[..., 2] = (raw >> 8) & 0xFF
    out[..., 3] = raw & 0xFF
    out[~covered] = codec.UNCOVERED_RGBA
    sentinel = covered & (out[..., 0] == 0) & (out[..., 1] == 0)
    if sentinel.any():
        ys, xs = np.nonzero(sentinel)
        raise SystemExit("%s: valid normal encoded to the (0,0) missing sentinel at "
                         "(x=%d, y=%d); a unit normal cannot reach it"
                         % (os.path.basename(colour_png), xs[0], ys[0]))
    stats = (int(covered.sum()), int((back & covered).sum()))
    return Image.fromarray(out), stats


def main():
    args = parse_args()
    scene = bpy.data.scenes[0]
    view_layer = scene.view_layers[0]
    camera = scene.camera
    char = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
    parts = enumerate_parts(scene, args.only_visible)

    if args.list:
        for _, _, _, _, name in parts:
            print("PART %s" % name)
        print("TOTAL %d" % len(parts))
        return

    wanted = set(args.parts.split(",")) if args.parts else None
    if wanted:
        parts = [p for p in parts if p[4] in wanted]

    out_root = os.path.join(args.out, char)
    frames_root = os.path.join(out_root, "frames")
    os.makedirs(out_root, exist_ok=True)

    div = max(1, args.resolution_divisor)
    if div > 1:
        rx, ry = scene.render.resolution_x, scene.render.resolution_y
        if rx % div or ry % div:
            raise SystemExit("%dx%d does not divide by %d exactly" % (rx, ry, div))
        scene.render.resolution_x, scene.render.resolution_y = rx // div, ry // div
        scene.render.resolution_percentage = 100
    res_x = int(scene.render.resolution_x * scene.render.resolution_percentage / 100)
    res_y = int(scene.render.resolution_y * scene.render.resolution_percentage / 100)
    n_frames = scene.frame_end - scene.frame_start + 1
    texels_per_bu = calibrate(scene, camera)
    calib = {
        "character": char, "texels_per_bu": texels_per_bu, "ground_z": args.ground_z,
        "raw_to_final_scale": 1.0,
        # A texel now covers `div` screen pixels, so the height equation must
        # carry that or every height bakes at 1/div of its true value - the
        # exact failure the plan's D6 calls out.
        "screen_px_per_texel": float(div),
        "resolution_divisor": div,
        "frame_size": [res_x, res_y], "frames": n_frames, "directions": DIRECTIONS,
        "holdout_masks": bool(args.holdout),
        "sheet_size": [res_x * n_frames, res_y * DIRECTIONS],
        "camera_matrix_world": [list(r) for r in camera.matrix_world],
    }
    calib_path = os.path.join(out_root, "calibration.json")

    platform = bpy.data.objects.get("RenderPlatform")
    if platform is None:
        raise SystemExit("no RenderPlatform object in %s" % bpy.data.filepath)

    cam_mats = direction_camera_matrices(platform, camera)
    dir_bases = [basis_of(m) for m in cam_mats]
    for b in dir_bases:
        assert_basis(b, char)
    up_view = assert_basis(dir_bases[0], char)
    calib["camera_matrix_by_direction"] = cam_mats
    orbits = float(np.abs(np.array(cam_mats[0]) - np.array(cam_mats[DIRECTIONS // 2])).max())
    calib["rig_orbits_camera"] = orbits > 1e-4

    print("CHARACTER %s parts=%d frames=%d res=%dx%d texels_per_bu=%.5f sheet=%dx%d "
          "world_up_in_view=(%.3f, %.3f, %.3f) holdout=%s"
          % (char, len(parts), n_frames, res_x, res_y, texels_per_bu,
             calib["sheet_size"][0], calib["sheet_size"][1], *up_view,
             "on" if args.holdout else "off"))
    print("   rig: %s; using a per-direction view basis"
          % ("camera orbits the subject" if calib["rig_orbits_camera"]
             else "subject turns, camera fixed"), flush=True)
    if div > 1:
        print("   reduced 1/%d: spt=%.1f out=%s" % (div, float(div), out_root), flush=True)

    # The colour pass must reproduce the blend's own grade. hero.blend and
    # heroine.blend ship view_transform='Raw', so forcing 'Standard' would
    # apply a second sRGB encode and wash every sheet out.
    vs = scene.view_settings
    original_view = (vs.view_transform, vs.look, vs.exposure, vs.gamma)
    oi = scene.render.image_settings
    original_image = (oi.file_format, oi.color_mode, oi.color_depth)
    original_alpha_threshold = view_layer.pass_alpha_threshold

    ims = scene.render.image_settings
    sets_col = bpy.data.collections.get("sets")
    masks = bpy.data.collections.get("masks")
    if sets_col is not None:
        for g in list(sets_col.children):
            g.hide_render = True

    for idx, (group, part, variant, skin, name) in enumerate(parts, 1):
        colour_sheet_path = os.path.join(out_root, name + ".png")
        payload_sheet_path = os.path.join(out_root, name + "_h.png")
        done = os.path.exists(colour_sheet_path) and (
            args.colour_only or os.path.exists(payload_sheet_path))
        if done and not args.force:
            print("SKIP %s/%s (%d/%d)" % (char, name, idx, len(parts)), flush=True)
            continue
        print("PART %s/%s (%d/%d)" % (char, name, idx, len(parts)), flush=True)
        # calibration.json describes how the sheets on disk were made, so it is
        # only rewritten once something is actually rendered. A pure-skip run
        # must not relabel existing sheets with this run's --holdout setting.
        json.dump(calib, open(calib_path, "w"), indent=2)

        group_objects = []
        mask_objects = []
        if group is not None:
            group.hide_render = False
            group_objects = list(group.all_objects)
            for other in group_objects:
                other.hide_render = True
            part.hide_render = False
            if variant > 0:
                part["variant"] = variant
            if "skin" in list(part.keys()):
                part["skin"] = skin
        if masks is not None:
            if args.holdout and part is not None:
                masks.hide_render = False
                mask_objects = list(masks.all_objects)
                slot = part["equip_slot"]
                for m in mask_objects:
                    m.hide_render = (m.name != "mask_" + slot)
            else:
                # Default: render the part whole and let the depth payload decide
                # occlusion at runtime. The holdout clips against a fixed body mesh,
                # so a slimmer equipped torso leaves a hole neither part fills.
                masks.hide_render = True

        base = os.path.join(frames_root, group.name if group else "_scene", name)
        cdir, pdir = os.path.join(base, "colour"), os.path.join(base, "payload")
        os.makedirs(cdir, exist_ok=True)
        os.makedirs(pdir, exist_ok=True)

        for d in range(DIRECTIONS):
            # Cumulative +45 degrees, exactly as RenderAll steps it; eight steps
            # bring the platform back to its starting rotation.
            rot = platform.rotation_euler
            rot[2] = rot[2] + radians(45)
            platform.rotation_euler = rot

            have = len(glob.glob(os.path.join(cdir, "%d*.png" % d)))
            if have < n_frames or args.force:
                view_layer.use_pass_position = False
                view_layer.use_pass_normal = False
                view_layer.pass_alpha_threshold = original_alpha_threshold
                scene.compositing_node_group = None
                scene.render.use_compositing = False
                scene.view_settings.view_transform = original_view[0]
                scene.view_settings.look = original_view[1]
                scene.view_settings.exposure = original_view[2]
                scene.view_settings.gamma = original_view[3]
                ims.file_format = original_image[0]
                ims.color_mode = original_image[1]
                ims.color_depth = original_image[2]
                ims.color_mode = 'RGBA'
                ims.color_depth = '8'
                scene.render.filepath = os.path.join(cdir, str(d))
                bpy.ops.render.render(animation=True)

            if args.colour_only:
                continue
            havep = len(glob.glob(os.path.join(pdir, "%d*.exr" % d)))
            if havep < n_frames or args.force:
                view_layer.use_pass_position = True
                view_layer.use_pass_normal = True
                view_layer.pass_alpha_threshold = 0.5
                scene.view_settings.view_transform = 'Raw'
                scene.view_settings.look = 'None'
                ims.file_format = 'OPEN_EXR'
                ims.color_mode = 'RGBA'
                ims.color_depth = '32'
                ims.exr_codec = 'NONE'
                ng, rl, comb, go = build_payload_tree(scene, view_layer)
                for link in list(ng.links):
                    if link.to_node == go:
                        ng.links.remove(link)
                ng.links.new(comb.outputs[0], go.inputs[0])
                scene.render.filepath = os.path.join(pdir, str(d))
                bpy.ops.render.render(animation=True)
                bpy.data.node_groups.remove(ng)

        colour_files = sorted(glob.glob(os.path.join(cdir, "*.png")))
        expect = n_frames * DIRECTIONS
        if len(colour_files) != expect:
            raise SystemExit("%s: %d colour frames, expected %d" % (name, len(colour_files), expect))
        sheet = Image.new("RGBA", tuple(calib["sheet_size"]))
        psheet = Image.new("RGBA", tuple(calib["sheet_size"]))
        tx = ty = 0
        tot_cov = tot_back = 0
        for i, cf in enumerate(colour_files):
            sheet.paste(Image.open(cf), (tx, ty))
            if not args.colour_only:
                pf = os.path.join(pdir, os.path.splitext(os.path.basename(cf))[0] + ".exr")
                if not os.path.isfile(pf):
                    raise SystemExit("missing payload frame %s" % pf)
                # sorted() groups the frames direction-major, the same order the
                # render loop wrote them and the same order they tile onto the
                # sheet, so the row index selects that direction's camera.
                tile, (cov, back) = encode_frame(cf, pf, dir_bases[i // n_frames], calib)
                psheet.paste(tile, (tx, ty))
                tot_cov += cov; tot_back += back
            tx += res_x
            if tx >= calib["sheet_size"][0]:
                tx = 0
                ty += res_y
        sheet.save(colour_sheet_path)
        print("   wrote %s" % colour_sheet_path)
        if not args.colour_only:
            ratio = tot_back / max(tot_cov, 1)
            if ratio > MAX_FLIP_RATIO:
                raise SystemExit("%s: %.1f%% of covered normals faced away from the camera; "
                                 "that is a world->view basis error, not single-sided art"
                                 % (name, 100.0 * ratio))
            psheet.save(payload_sheet_path)
            print("   wrote %s  covered=%d flipped=%.2f%%"
                  % (payload_sheet_path, tot_cov, 100.0 * ratio))
            if not args.keep_payload_frames:
                shutil.rmtree(pdir, ignore_errors=True)

        if part is not None:
            part.hide_render = True
        if masks is not None:
            masks.hide_render = True
            for m in mask_objects:
                m.hide_render = False
        for other in group_objects:
            other.hide_render = False
        if group is not None:
            group.hide_render = True

    print("CHARACTER DONE %s" % char)


main()
