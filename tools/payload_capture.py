"""Capture calibrated height and view-space normals for one .blend.

Run under Blender:
    blender -b <file>.blend --python tools/payload_capture.py -- --out <payload_root>

Renders the built-in Position and Normal passes to 32-bit EXR siblings of the
colour frames and writes a calibration sidecar. Everything is in-memory; the
.blend is never saved, which the plan requires because they are LFS tracked.
"""
import argparse
import json
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402
import resolve_textures  # noqa: E402

ROLL_EPS = 1e-4


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--ground-z", type=float, default=0.0)
    p.add_argument("--ground-z-ranges", default=None,
                   help='JSON [[first_frame, last_frame, z], ...] anchoring frame '
                        'ranges separately; must cover the whole frame range')
    p.add_argument("--raw-to-final-scale", type=float, default=1.0)
    p.add_argument("--screen-px-per-texel", type=float, default=1.0)
    p.add_argument("--resolution-divisor", type=int, default=1,
                   help="render at 1/N the authored resolution")
    p.add_argument("--quality", default="hd")
    p.add_argument("--force", action="store_true")
    p.add_argument("--remove-material", default=None,
                   help="delete every face using this material before rendering")
    p.add_argument("--also-colour", action="store_true",
                   help="render the colour pass too, into an output_noblack tree")
    p.add_argument("-noshadow", "--noshadow", action="store_true")
    p.add_argument("--material", action="store_true",
                   help="also render the AO + emission material pass")
    p.add_argument("--ao-distance", type=float, default=1.0)
    p.add_argument("--ao-samples", type=int, default=64)
    p.add_argument("--force-material", action="store_true",
                   help="re-render the material pass without re-rendering position/normal")
    p.add_argument("--emission-exclude", default="",
                   help="comma-separated material name fragments whose emission is "
                        "zeroed before the material pass")
    return p.parse_args(argv)


def mute_emission(fragments):
    """Zero emission on materials that use it for flat shading, not for glow.

    grassland's `Bush` and `grass_006` drive an Emission shader so foliage
    renders unlit. That is a legitimate Emission pass reading, but it is not
    what the B channel is for: a consumer would bloom the grass. Runs after
    the colour and position/normal passes, in memory, so nothing else sees it.
    """
    muted = []
    for mat in bpy.data.materials:
        if not any(f and f.lower() in mat.name.lower() for f in fragments):
            continue
        if not mat.use_nodes:
            continue
        for node in mat.node_tree.nodes:
            if node.type == 'EMISSION':
                node.inputs['Strength'].default_value = 0.0
                muted.append(mat.name)
            elif node.type == 'BSDF_PRINCIPLED':
                inp = node.inputs.get('Emission Strength')
                if inp is not None and not inp.is_linked:
                    inp.default_value = 0.0
                    muted.append(mat.name)
    return sorted(set(muted))


def strip_material(name):
    """Delete faces using `name`, in memory only.

    grassland's walls, slopes and bridge carry a material literally called
    `void`: flat vertical panels standing in front of the real rock, which
    render as opaque black because the lighting is top-down. Removing them
    exposes the actual cliff face rather than punching a hole in the sprite.
    """
    removed = 0
    for ob in [o for o in bpy.data.objects if o.type == 'MESH']:
        idx = {i for i, s in enumerate(ob.material_slots)
               if s.material and name.lower() in s.material.name.lower()}
        if not idx:
            continue
        me = ob.data
        if me.users > 1:
            me = me.copy()
            ob.data = me
        bm = bmesh.new()
        bm.from_mesh(me)
        kill = [f for f in bm.faces if f.material_index in idx]
        removed += len(kill)
        if kill:
            bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(me)
        bm.free()
    return removed


def hide_shadow_catchers(scene):
    """Omit shadow-only ground meshes and keep the scene lighting intact."""
    for obj in scene.objects:
        if obj.type == 'MESH' and (
                obj.is_shadow_catcher or obj.name.split(".")[0] in
                {"ShadowPlane", "ShadowCatcher"}):
            obj.hide_render = True


def variant_dir(path, quality, noblack=False, noshadow=False):
    """Retarget an `output*` path component at one quality/variant tree.

    Matching on the exact string "output" was only correct while HD was the
    only quality: at SD the component is "output_sd", the rewrite silently did
    nothing, and the stripped colour render landed back on top of the regular
    frames it was supposed to sit beside.
    """
    parts = os.path.normpath(path).split(os.sep)
    for i, part in enumerate(parts):
        if part.startswith("output"):
            parts[i] = quality_mod.output_dirname(quality, noblack, noshadow)
    return os.sep.join(parts)


def calibrate(scene, camera):
    """texels_per_BU by camera-frame projection.

    Not ortho_scale / resolution_y: Blender fits ortho_scale to the LARGER
    frame dimension, so on a landscape render that is the width and dividing
    by the height yields exactly half.
    """
    if camera.data.type != 'ORTHO':
        raise SystemExit("camera %r is %s, expected ORTHO" % (camera.name, camera.data.type))
    frame = camera.data.view_frame(scene=scene)
    view_h = max(v.y for v in frame) - min(v.y for v in frame)
    eff_y = int(scene.render.resolution_y * scene.render.resolution_percentage / 100)
    q = camera.matrix_world.to_quaternion()
    screen_up = q @ Vector((0.0, 1.0, 0.0))
    screen_right = q @ Vector((1.0, 0.0, 0.0))
    world_z = Vector((0.0, 0.0, 1.0))
    up_dot = screen_up.dot(world_z)
    right_dot = screen_right.dot(world_z)
    # Projection-based roll rejection: a rolled camera puts world Z on the
    # horizontal axis, which an Euler check would not catch.
    if abs(up_dot) <= ROLL_EPS:
        raise SystemExit("camera %r: screen up is orthogonal to world Z" % camera.name)
    if abs(right_dot) > ROLL_EPS:
        raise SystemExit("camera %r is rolled: screen_right.z=%.6g" % (camera.name, right_dot))
    return (eff_y / view_h) * abs(up_dot), float(up_dot), float(right_dot)


def render_material(scene, vl, args, payload_dir, n_frames):
    """Render AO + emission into one packed EXR per frame, under Cycles.

    EEVEE's AO pass is unusable here: it is a fixed-radius screen-space
    approximation, and fast_gi distance, thickness, bias, ray count and
    raytracing all move it by under 1% on grassland_walls (mean 0.988).
    Cycles traces it properly against world.light_settings.distance, and an
    AO-only pass costs ~0.6 s/frame - cheaper than the EEVEE colour frame.

    R = AO, G = emission luminance, A = alpha. Packing both into one image
    keeps this to a single extra render per frame, as the normal+Z pass does.
    """
    sub = os.path.join(payload_dir, "material")
    have = len(os.listdir(sub)) if os.path.isdir(sub) else 0
    if have == n_frames and not (args.force or args.force_material):
        print("SKIP %s/material (%d frames present)" % (os.path.basename(payload_dir), have))
        return None

    try:
        scene.render.engine = 'CYCLES'
    except TypeError as exc:
        raise SystemExit("cannot select Cycles for the material pass: %s" % exc)
    scene.cycles.device = 'CPU'
    scene.cycles.samples = args.ao_samples
    scene.cycles.use_denoising = False
    if scene.world is None:
        # Several blends (grassland_exits, ...) ship without a world. Cycles
        # carries the AO radius on world.light_settings, so one is created
        # purely to hold that; it is never saved and contributes no lighting
        # to an AO pass.
        scene.world = bpy.data.worlds.new("MaterialCaptureWorld")
    scene.world.light_settings.distance = args.ao_distance

    muted = mute_emission([f.strip() for f in args.emission_exclude.split(",") if f.strip()])
    vl.use_pass_ambient_occlusion = True
    vl.use_pass_emit = True

    ng = bpy.data.node_groups.new("MaterialCapture", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    rl.layer = vl.name
    available = {s.name for s in rl.outputs}
    for needed in ("Ambient Occlusion", "Emission", "Alpha"):
        if needed not in available:
            raise SystemExit("render layer has no %s output (have %s)"
                             % (needed, sorted(available)))
    bw = ng.nodes.new("CompositorNodeRGBToBW")
    comb = ng.nodes.new("CompositorNodeCombineColor")
    comb.mode = 'RGB'
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(rl.outputs["Ambient Occlusion"], comb.inputs["Red"])
    ng.links.new(rl.outputs["Emission"], bw.inputs[0])
    ng.links.new(bw.outputs[0], comb.inputs["Green"])
    ng.links.new(rl.outputs["Alpha"], comb.inputs["Alpha"])
    ng.links.new(comb.outputs[0], out.inputs[0])

    scene.render.filepath = sub + "/"
    bpy.ops.render.render(animation=True)
    return {"engine": "CYCLES", "ao_distance": args.ao_distance,
            "ao_samples": args.ao_samples, "emission_muted": muted}


def main():
    args = parse_args()
    scene = bpy.context.scene
    if len(scene.view_layers) != 1:
        raise SystemExit("expected exactly 1 view layer, found %d" % len(scene.view_layers))
    vl = scene.view_layers[0]
    camera = scene.camera
    if camera is None:
        raise SystemExit("scene has no camera")

    resolve_textures.resolve()

    key = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
    payload_dir = os.path.join(args.out, key)
    colour_dir = os.path.dirname(bpy.path.abspath(scene.render.filepath).rstrip("/") + "/x")

    div = max(1, args.resolution_divisor)
    if div > 1:
        for axis in ("resolution_x", "resolution_y"):
            value = getattr(scene.render, axis)
            if value % div:
                raise SystemExit("%s is %d, which the divisor %d does not divide exactly"
                                 % (axis, value, div))
            setattr(scene.render, axis, value // div)
    if div > 1:
        # Same pixel-units trap as the resolution: an unscaled 1.5 px filter is
        # N times too wide at 1/N and thins fences, chains and foliage out of
        # the coverage mask.
        scene.render.filter_size = scene.render.filter_size / div
    # A texel now spans `div` screen pixels; carrying that here is what keeps
    # the height equation's three factors from silently cancelling.
    screen_px_per_texel = args.screen_px_per_texel * div

    texels_per_bu, up_dot, right_dot = calibrate(scene, camera)

    stripped = strip_material(args.remove_material) if args.remove_material else 0
    if args.noshadow:
        hide_shadow_catchers(scene)
    if args.also_colour:
        cdir = variant_dir(colour_dir, args.quality, noblack=True, noshadow=args.noshadow)
        want = scene.frame_end - scene.frame_start + 1
        have = len([f for f in os.listdir(cdir) if f.lower().endswith(".png")]) \
            if os.path.isdir(cdir) else 0
        if have < want or args.force:
            os.makedirs(cdir, exist_ok=True)
            scene.render.filepath = cdir + os.sep
            bpy.ops.render.render(animation=True)
        print("COLOUR %s -> %s (%d faces stripped)" % (key, cdir, stripped))

    vl.use_pass_position = True
    vl.use_pass_normal = True
    vl.pass_alpha_threshold = 0.5
    if vl.pass_alpha_threshold != 0.5:
        raise SystemExit("pass_alpha_threshold did not take")

    # Position and Normal are data, not colour: any view transform corrupts them.
    scene.view_settings.view_transform = 'Raw'
    scene.view_settings.look = 'None'
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.display_settings.display_device = 'sRGB'

    ims = scene.render.image_settings
    ims.file_format = 'OPEN_EXR'
    ims.color_mode = 'RGBA'
    ims.color_depth = '32'
    ims.exr_codec = 'NONE'

    ng = bpy.data.node_groups.new("PayloadCapture", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    rl.layer = vl.name
    out = ng.nodes.new("NodeGroupOutput")

    available = {s.name for s in rl.outputs}
    for needed in ("Position", "Normal"):
        if needed not in available:
            raise SystemExit("render layer has no %s output (have %s)" % (needed, sorted(available)))

    frames = list(range(scene.frame_start, scene.frame_end + 1))

    ranges = json.loads(args.ground_z_ranges) if args.ground_z_ranges else None
    if ranges:
        uncovered = [f for f in frames
                     if not any(a <= f <= b for a, b, _ in ranges)]
        if uncovered:
            raise SystemExit("ground_z_ranges leave frames uncovered: %s" % uncovered[:8])
        for f in frames:
            if sum(1 for a, b, _ in ranges if a <= f <= b) > 1:
                raise SystemExit("ground_z_ranges overlap at frame %d" % f)

    for socket in ("Position", "Normal"):
        sub = os.path.join(payload_dir, socket.lower())
        expected = len(frames)
        have = len([f for f in os.listdir(sub)]) if os.path.isdir(sub) else 0
        # >= not ==: frames appended beyond the blend's own range (the tall
        # water ledges) legitimately leave more files here than the blend emits.
        if have >= expected and not args.force:
            print("SKIP %s/%s (%d frames present)" % (key, socket.lower(), have))
            continue
        for link in list(ng.links):
            ng.links.remove(link)
        ng.links.new(rl.outputs[socket], out.inputs[0])
        scene.render.filepath = sub + "/"
        bpy.ops.render.render(animation=True)

    # Same exposure as the character rig: a blend whose camera is animated needs
    # a basis per frame, or every frame but one decodes its normals against the
    # wrong rotation. 96 of 97 tileset blends hold the camera still, so this is
    # normally a single repeated matrix; ruins/old_ruins_stairs is the exception.
    cam_by_frame = {}
    for f in frames:
        scene.frame_set(f)
        cam_by_frame[str(f)] = [list(r) for r in camera.matrix_world]
    scene.frame_set(frames[0])
    import numpy as _np
    cam_moves = max(
        float(_np.abs(_np.array(cam_by_frame[str(frames[0])])
                      - _np.array(v)).max()) for v in cam_by_frame.values())

    os.makedirs(payload_dir, exist_ok=True)
    material = render_material(scene, vl, args, payload_dir, len(frames)) \
        if args.material else None
    sidecar = {
        "key": key,
        "blend": bpy.data.filepath,
        "colour_dir": variant_dir(colour_dir, args.quality),
        "payload_dir": payload_dir,
        "texels_per_bu": texels_per_bu,
        "ground_z": args.ground_z,
        "ground_z_ranges": ranges,
        "raw_to_final_scale": args.raw_to_final_scale,
        "screen_px_per_texel": screen_px_per_texel,
        "resolution_divisor": div,
        "resolution": [
            int(scene.render.resolution_x * scene.render.resolution_percentage / 100),
            int(scene.render.resolution_y * scene.render.resolution_percentage / 100),
        ],
        "frames": [scene.frame_start, scene.frame_end],
        "camera_matrix_world": [list(r) for r in camera.matrix_world],
        "camera_matrix_by_frame": cam_by_frame,
        "camera_moves": cam_moves > 1e-4,
        "screen_up_dot_world_z": up_dot,
        "screen_right_dot_world_z": right_dot,
    }
    if material:
        sidecar["material"] = material
    old = {}
    side_path = os.path.join(payload_dir, "calibration.json")
    if os.path.isfile(side_path):
        old = json.load(open(side_path))
    if material is None and "material" in old:
        sidecar["material"] = old["material"]
    with open(side_path, "w") as fh:
        json.dump(sidecar, fh, indent=2)
    print("CAPTURED %s texels_per_bu=%.5f frames=%d ground_z=%s colour_dir=%s"
          % (key, texels_per_bu, len(frames), ranges or args.ground_z, colour_dir))


if __name__ == "__main__":
    main()
