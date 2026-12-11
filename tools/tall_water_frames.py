"""Render the water-darkened variant of a tileset's tall walls.

Run under Blender:
    blender -b grassland_walls.blend --python tools/tall_water_frames.py -- \
        --quality sd [--payload] [--noblack] [--force]

The blend is never saved. Also runs against snowplains_walls.blend, which has
the same meshes and frame schedule with snow materials; WALL_MATERIALS says
which materials and texture each blend uses.

grassland_walls.blend already holds a full-height dry wall on frames 1-26 and
two low water ledges on 27-78. The one combination it has no art for is a
full-height wall that has been in water, so that is all this adds: the same
Wall* geometry on the same frames, shaded with `RockfaceWaterline`.

Nothing is moved, copied or recombined. The only change is the material, which
blends rock_diffuse_wet.png to rock_diffuse.png by **world Z** so the wet band
sits a fixed height above z=0 rather than being stretched over the face by UV,
which is what assigning RockfaceWet to a 2.39 cliff would do. Because the
geometry is untouched, these tiles line up with the existing dry walls by
construction.

No water surface is drawn and there is only one animation state. The water
plane belongs to whatever the tile is stacked on, and with no water in the
tile there is nothing to animate, so the 26 frames land as 79-104.
"""
import argparse
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402
import resolve_textures  # noqa: E402
from payload_capture import hide_shadow_catchers  # noqa: E402

WATERLINE_TOP = 1.2
# Wetness is a hue shift, not a dimming. Measured over rock_diffuse_wet.png's
# wettest band against rock_diffuse.png, red loses 0.604 of its value where blue
# keeps 0.796 - water absorbs long wavelengths - so a scalar multiplier can only
# produce a greyer cliff, never the bluer one the artist's texture gives. These
# are those per-channel ratios, applied as a tint at z=0 fading to white at
# WATERLINE_TOP.
WET_TINT = (0.604, 0.671, 0.796, 1.0)
# Snow's wet wall darkens less: per channel, snow_wall_diffuse_wet.jpg's
# wettest band keeps 0.647/0.706/0.781 of snow_wall_diffuse.jpg where
# grassland's keeps 0.343/0.437/0.624. Scaling grassland's tint by that
# strength (t ** (ln snow / ln grass) per channel) gives snow's.
SNOW_WET_TINT = (0.815, 0.846, 0.887, 1.0)
# Per walls blend: the dry material on the full-height Wall* pieces, its wet
# counterpart (copied so its mapping and tiling survive), the dry diffuse
# image sampled in its place, and the tint at the waterline.
WALL_MATERIALS = {
    "grassland_walls": ("Rockface", "RockfaceWet", "rock_diffuse.png", WET_TINT),
    "snowplains_walls": ("ice_rock", "ice_faceWet", "snow_wall_diffuse.jpg", SNOW_WET_TINT),
}
SOURCE_BASE = 1            # the blend's own full-height dry walls
TILE_COUNT = 26
FIRST_NEW_FRAME = 79       # appended after the blend's own 78


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--quality", default="sd")
    p.add_argument("--payload", action="store_true")
    p.add_argument("--payload-root", default=None,
                   help="tileset payload root; position/ and normal/ are written "
                        "under <root>/<blend name>/ to match payload_capture.py")
    p.add_argument("--force", action="store_true")
    p.add_argument("--material", action="store_true",
                   help="render the AO + emission material pass instead of colour")
    p.add_argument("--ao-distance", type=float, default=1.0)
    p.add_argument("--ao-samples", type=int, default=64)
    p.add_argument("--emission-exclude", default="Bush,grass_006",
                   help="material name fragments whose emission is flat shading, not glow")
    p.add_argument("--noblack", action="store_true",
                   help="strip the void filler, matching the _noblack tileset build")
    p.add_argument("-noshadow", "--noshadow", action="store_true")
    return p.parse_args(argv)


def mute_emission(fragments):
    """Zero emission on materials using it for flat shading rather than glow.

    An Emission shader does not imply the surface should bloom: grassland's
    Bush and grass_006 use one so foliage renders unlit. Left in, they put
    22197 texels of lawn into the glow mask against 28224 of actual runes.
    """
    muted = []
    for mat in bpy.data.materials:
        if not mat.use_nodes or not any(f and f.lower() in mat.name.lower() for f in fragments):
            continue
        for node in mat.node_tree.nodes:
            if node.type == 'EMISSION':
                node.inputs['Strength'].default_value = 0.0
                muted.append(mat.name)
            else:
                inp = node.inputs.get('Emission Strength')
                if inp is not None:
                    inp.default_value = 0.0
                    muted.append(mat.name)
    return sorted(set(muted))


def material_tree(scene, view_layer):
    """AO into R, emission luminance into G, alpha into A - one packed EXR.

    Mirrors payload_capture.render_material so the appended frames decode
    identically. Cycles is required: EEVEE's AO pass is a fixed-radius
    screen-space approximation that reads ~0.99 flat here regardless of
    settings, while Cycles traces it against world.light_settings.distance.
    """
    try:
        scene.render.engine = 'CYCLES'
    except TypeError as exc:
        raise SystemExit("cannot select Cycles for the material pass: %s" % exc)
    scene.cycles.device = 'CPU'
    scene.cycles.use_denoising = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("MaterialCaptureWorld")
    view_layer.use_pass_ambient_occlusion = True
    view_layer.use_pass_emit = True

    ng = bpy.data.node_groups.new("TallWaterMaterial", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    rl.layer = view_layer.name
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
    return ng


def waterline_material(wet, dry_image, tint_colour):
    """Dry rock detail, darkened toward the waterline by world Z.

    Crossfading the wet and dry images by height does not work, because the wet
    image already carries its own baked vertical gradient: the fade then applies
    a gradient over a gradient, positioned by the mesh's UV rather than by
    height, and above WATERLINE_TOP it pins to untouched dry rock. On a 2.39
    cliff that left the top half bit-identical to the dry tile.

    So only one image is sampled - the dry one, through the node that carried
    the wet one so its Vector link and tiling survive - and wetness becomes a
    scalar multiplier driven by world Z. Rock detail then comes from a single
    source everywhere, and the gradient sits at the right height on any cliff.
    """
    mat = wet.copy()
    mat.name = "RockfaceWaterline"
    nt = mat.node_tree
    tex = next(n for n in nt.nodes
               if n.type == 'TEX_IMAGE' and n.image and 'wet' in n.image.name.lower())
    # Whatever the wet image fed (grassland: a reroute into the BSDF; snow: a
    # Mix) now receives the tinted dry image instead.
    targets = [link.to_socket for link in tex.outputs['Color'].links]
    if not targets:
        raise SystemExit("%s: wet diffuse image feeds nothing" % wet.name)
    tex.image = bpy.data.images[dry_image]
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    rng = nt.nodes.new('ShaderNodeMapRange')
    rng.inputs['From Min'].default_value = 0.0
    rng.inputs['From Max'].default_value = WATERLINE_TOP
    rng.inputs['To Min'].default_value = 0.0
    rng.inputs['To Max'].default_value = 1.0
    rng.clamp = True
    tint = nt.nodes.new('ShaderNodeMix')
    tint.data_type = 'RGBA'
    tint.blend_type = 'MIX'
    tint.inputs[6].default_value = tint_colour
    tint.inputs[7].default_value = (1.0, 1.0, 1.0, 1.0)
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.inputs['Factor'].default_value = 1.0
    nt.links.new(geo.outputs['Position'], sep.inputs['Vector'])
    nt.links.new(sep.outputs['Z'], rng.inputs['Value'])
    nt.links.new(rng.outputs['Result'], tint.inputs['Factor'])
    nt.links.new(tex.outputs['Color'], mix.inputs[6])
    nt.links.new(tint.outputs[2], mix.inputs[7])
    for socket in targets:
        nt.links.new(mix.outputs[2], socket)
    return mat


def strip_void(scene):
    """Delete the flat black filler, as the _noblack tileset build does."""
    import bmesh
    for ob in scene.objects:
        if ob.type != 'MESH':
            continue
        idx = {i for i, sl in enumerate(ob.material_slots)
               if sl.material and 'void' in sl.material.name.lower()}
        if not idx:
            continue
        ob.data = ob.data.copy()
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        kill = [f for f in bm.faces if f.material_index in idx]
        if kill:
            bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(ob.data)
        bm.free()


def payload_tree(scene, view_layer):
    """Route one render-layer socket at a time, as payload_capture.py does."""
    ng = bpy.data.node_groups.new("TallWaterPayload", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    rl = ng.nodes.new("CompositorNodeRLayers"); rl.scene = scene; rl.layer = view_layer.name
    out = ng.nodes.new("NodeGroupOutput")
    return ng, rl, out


def main():
    args = parse_args()
    scene = bpy.data.scenes[0]
    view_layer = scene.view_layers[0]
    resolve_textures.resolve()
    if args.noshadow:
        hide_shadow_catchers(scene)

    div = quality_mod.divisor(args.quality)
    if div > 1:
        rx, ry = scene.render.resolution_x, scene.render.resolution_y
        scene.render.resolution_x, scene.render.resolution_y = rx // div, ry // div
        scene.render.filter_size = scene.render.filter_size / div

    colour_dir = os.path.dirname(bpy.path.abspath(scene.render.filepath).rstrip("/") + "/x")
    base = quality_mod.base_output_dir(colour_dir)
    parts = base.split(os.sep)
    for i, p in enumerate(parts):
        if p == "output":
            parts[i] = quality_mod.output_dirname(args.quality, args.noblack, args.noshadow)
    out_dir = os.sep.join(parts)
    os.makedirs(out_dir, exist_ok=True)

    key = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
    if key not in WALL_MATERIALS:
        raise SystemExit("%s has no WALL_MATERIALS entry" % key)
    dry_name, wet_name, dry_image, tint_colour = WALL_MATERIALS[key]
    waterline = waterline_material(bpy.data.materials[wet_name], dry_image, tint_colour)
    swapped = 0
    for ob in bpy.data.objects:
        for slot in ob.material_slots:
            if slot.material and slot.material.name == dry_name:
                slot.material = waterline
                swapped += 1
    if not swapped:
        raise SystemExit("no %s slots found - wrong blend?" % dry_name)
    if args.noblack:
        strip_void(scene)

    if args.material:
        scene.view_settings.view_transform = 'Raw'
        scene.view_settings.look = 'None'
        scene.view_settings.exposure = 0.0
        scene.view_settings.gamma = 1.0
        ims = scene.render.image_settings
        ims.file_format, ims.color_mode = 'OPEN_EXR', 'RGBA'
        ims.color_depth, ims.exr_codec = '32', 'NONE'
        muted = mute_emission([f.strip() for f in args.emission_exclude.split(",") if f.strip()])
        material_tree(scene, view_layer)
        scene.cycles.samples = args.ao_samples
        scene.world.light_settings.distance = args.ao_distance
        key = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
        root = args.payload_root or os.path.join(
            os.path.dirname(os.path.dirname(out_dir)), "payload", args.quality)
        mdir = os.path.join(root, key, "material")
        os.makedirs(mdir, exist_ok=True)
        targets = [(None, mdir)]
        ext = ".exr"
        print("TALLWATER material pass: ao_distance=%s ao_samples=%d emission_muted=%s"
              % (args.ao_distance, args.ao_samples, muted))
    elif args.payload:
        view_layer.use_pass_position = True
        view_layer.use_pass_normal = True
        view_layer.pass_alpha_threshold = 0.5
        scene.view_settings.view_transform = 'Raw'
        scene.view_settings.look = 'None'
        scene.view_settings.exposure = 0.0
        scene.view_settings.gamma = 1.0
        ims = scene.render.image_settings
        ims.file_format, ims.color_mode = 'OPEN_EXR', 'RGBA'
        ims.color_depth, ims.exr_codec = '32', 'NONE'
        ng, rl, out_node = payload_tree(scene, view_layer)
        key = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
        root = args.payload_root or os.path.join(
            os.path.dirname(os.path.dirname(out_dir)), "payload", args.quality)
        targets = [(sock, os.path.join(root, key, sock.lower()))
                   for sock in ("Position", "Normal")]
        for _, d in targets:
            os.makedirs(d, exist_ok=True)
        ext = ".exr"
    else:
        ims = scene.render.image_settings
        ims.file_format, ims.color_mode, ims.color_depth = 'PNG', 'RGBA', '8'
        targets = [(None, out_dir)]
        ext = ".png"

    written = skipped = 0
    for i in range(TILE_COUNT):
        out_no = FIRST_NEW_FRAME + i
        paths = [os.path.join(d, "%04d%s" % (out_no, ext)) for _, d in targets]
        if all(os.path.isfile(x) for x in paths) and not args.force:
            skipped += 1
            continue
        scene.frame_set(SOURCE_BASE + i)
        for (sock, _), path in zip(targets, paths):
            if sock is not None:
                for link in list(ng.links):
                    ng.links.remove(link)
                ng.links.new(rl.outputs[sock], out_node.inputs[0])
            scene.render.filepath = os.path.splitext(path)[0]
            bpy.ops.render.render(write_still=True)
        written += 1
    print("TALLWATER wrote=%d skipped=%d dir=%s frames=%d..%d"
          % (written, skipped, out_dir, FIRST_NEW_FRAME,
             FIRST_NEW_FRAME + TILE_COUNT - 1))


main()
