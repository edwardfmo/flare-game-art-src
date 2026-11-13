"""Render only the new tall-water-ledge frames for grassland_walls.

Run under Blender:
    blender -b grassland_walls.blend --python tools/tall_water_frames.py -- \
        --quality sd [--payload] [--force]

The blend is never saved. The tall water pieces are built in memory from the
existing art: `Wall<shape>` supplies the 2.39-tall geometry, `RockfaceWaterline`
blends rock_diffuse_wet.png to rock_diffuse.png by world Z so the wet band sits
a fixed height above the water instead of stretching to the face, and the
`Water<shape>` piece is stripped to its Water.001 faces to keep the water
surface.

Tile layout and orientation are not re-authored. Each new frame reuses the
scene at the matching existing water frame, so the piece is posed by the
blend's own animation and the water surface is in its correct animation state;
only the ledge geometry is swapped. New frame N_A mirrors water frame 27+i and
N_B mirrors 53+i, which is how the existing water tiles get their two states.
"""
import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402
import resolve_textures  # noqa: E402

WATERLINE_TOP = 1.2
STATE_A_BASE = 27          # existing water frames, animation state A
STATE_B_BASE = 53          # ... and state B
TILES_PER_STATE = 26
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
    p.add_argument("--noblack", action="store_true",
                   help="strip the void filler, matching the _noblack tileset build")
    return p.parse_args(argv)


def waterline_material(wet):
    mat = wet.copy()
    mat.name = "RockfaceWaterline"
    nt = mat.node_tree
    wetnode = next(n for n in nt.nodes
                   if n.type == 'TEX_IMAGE' and n.image and 'wet' in n.image.name.lower())
    reroute = next(n for n in nt.nodes if n.type == 'REROUTE')
    dry = nt.nodes.new('ShaderNodeTexImage')
    dry.image = bpy.data.images['rock_diffuse.png']
    if wetnode.inputs['Vector'].is_linked:
        nt.links.new(wetnode.inputs['Vector'].links[0].from_socket, dry.inputs['Vector'])
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    rng = nt.nodes.new('ShaderNodeMapRange')
    rng.inputs['From Min'].default_value = 0.0
    rng.inputs['From Max'].default_value = WATERLINE_TOP
    rng.clamp = True
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    nt.links.new(geo.outputs['Position'], sep.inputs['Vector'])
    nt.links.new(sep.outputs['Z'], rng.inputs['Value'])
    nt.links.new(rng.outputs['Result'], mix.inputs['Factor'])
    nt.links.new(wetnode.outputs['Color'], mix.inputs[6])
    nt.links.new(dry.outputs['Color'], mix.inputs[7])
    nt.links.new(mix.outputs[2], reroute.inputs[0])
    return mat


def water_only(src, scene):
    """Copy of a water ledge reduced to its Water.001 faces."""
    ob = src.copy()
    ob.data = src.data.copy()
    scene.collection.objects.link(ob)
    # The source is animated, and a copy keeps that action: without clearing it
    # the next depsgraph evaluation overwrites the matrix set below and the
    # piece is driven back off stage, rendering empty.
    ob.animation_data_clear()
    idx = {i for i, s in enumerate(ob.material_slots)
           if s.material and s.material.name.startswith('Water')}
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    kill = [f for f in bm.faces if f.material_index not in idx]
    if kill:
        bmesh.ops.delete(bm, geom=kill, context='FACES')
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def tall_variant(src, scene, waterline, strip_void):
    """Tall cliff, wet-blended, matching the build variant's filler policy.

    The `void` faces are the artist's flat black filler, and they are a
    *toggle*, not waste: the regular tileset keeps them - they are the solid
    black wedge that bases every existing water ledge - and only the _noblack
    build strips them, which is what VOID_MATERIAL does in
    build_tileset_payload.py. Deleting them unconditionally made every
    appended tile a _noblack tile sitting in the regular atlas, so the new
    cliffs floated with no base while their low neighbours had one.
    """
    ob = src.copy()
    ob.data = src.data.copy()
    scene.collection.objects.link(ob)
    ob.animation_data_clear()
    void_idx = {i for i, sl in enumerate(ob.material_slots)
                if sl.material and 'void' in sl.material.name.lower()}
    for slot in ob.material_slots:
        if slot.material and slot.material.name.startswith('Rockface'):
            slot.material = waterline
    if void_idx and strip_void:
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        kill = [f for f in bm.faces if f.material_index in void_idx]
        if kill:
            bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(ob.data)
        bm.free()
    return ob


def rock_azimuth(ob):
    """Compass bearing of the rock face in the mesh's own local space.

    Area-weighted so the large flat face wins over the small bevel faces that
    surround it. Local, not world: the point is to compare how the two meshes
    were authored, with their animation rotation deliberately excluded.
    """
    acc, total = Vector((0.0, 0.0, 0.0)), 0.0
    slots = [s.material.name if s.material else None for s in ob.material_slots]
    for poly in ob.data.polygons:
        name = slots[poly.material_index]
        if name and name.startswith('Rockface'):
            acc = acc + poly.normal * poly.area
            total += poly.area
    if total == 0.0:
        return None
    flat = Vector((acc.x, acc.y))
    return math.atan2(flat.y, flat.x) if flat.length > 1e-6 else None


def transplant_correction(wall, water):
    """Local spin that lands Wall* geometry the way its Water* piece faces.

    Wall* and Water* are authored a quarter turn apart in local space -
    WallStraight1's rock points along local -Y where WaterStraight1's points
    along +X, and the same 90 degrees separates every other pair. So handing
    the Wall mesh the Water piece's matrix_world verbatim, which is how the
    piece gets its animation pose, leaves the cliff facing a quarter turn away
    from the water surface it is standing in.

    The angle is measured per shape rather than assumed, then snapped to the
    90-degree grid the tiles sit on so a few degrees of noise in the normal
    average cannot skew the pose.
    """
    wall_az, water_az = rock_azimuth(wall), rock_azimuth(water)
    if wall_az is None or water_az is None:
        return Matrix.Identity(4), 0.0
    delta = water_az - wall_az
    snapped = round(delta / (math.pi / 2)) * (math.pi / 2)
    return Matrix.Rotation(snapped, 4, 'Z'), math.degrees(snapped)


def on_stage(candidates):
    """The animated ledge the blend has positioned in shot this frame.

    Searching bpy.data.objects by name prefix would also match the clones made
    below - they are called WaterStraight1.001 and friends, and they are parked
    on stage by construction - so the search is restricted to the originals
    captured before any clone exists. Matching a clone freezes the transform at
    whatever frame created it, which silently renders the same tile 26 times.
    """
    bpy.context.view_layer.update()
    for ob in candidates:
        t = ob.matrix_world.translation
        if abs(t.x) < 3.0 and abs(t.y) < 3.0:
            return ob
    return None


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
            parts[i] = quality_mod.output_dirname(args.quality, args.noblack)
    out_dir = os.sep.join(parts)
    os.makedirs(out_dir, exist_ok=True)

    waterline = waterline_material(bpy.data.materials['RockfaceWet'])
    for ob in bpy.data.objects:
        for slot in ob.material_slots:
            if slot.material and slot.material.name == 'RockfaceWet':
                slot.material = waterline

    talls, waters, fixes = {}, {}, {}
    originals = [o for o in bpy.data.objects
                 if o.type == 'MESH' and (o.name.startswith('Wall') or o.name.startswith('Water'))]
    water_originals = [o for o in originals if o.name.startswith('Water')]

    if args.payload:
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
    for state, src_base in enumerate((STATE_A_BASE, STATE_B_BASE)):
        for i in range(TILES_PER_STATE):
            out_no = FIRST_NEW_FRAME + state * TILES_PER_STATE + i
            paths = [os.path.join(d, "%04d%s" % (out_no, ext)) for _, d in targets]
            if all(os.path.isfile(x) for x in paths) and not args.force:
                skipped += 1
                continue
            scene.frame_set(src_base + i)
            piece = on_stage(water_originals)
            if piece is None:
                raise SystemExit("no water ledge on stage at frame %d" % (src_base + i))
            shape = piece.name[len('Water'):]
            if shape not in talls:
                wall = bpy.data.objects['Wall' + shape]
                talls[shape] = tall_variant(wall, scene, waterline, args.noblack)
                waters[shape] = water_only(piece, scene)
                fixes[shape], degrees = transplant_correction(wall, piece)
                print("TALLWATER %-12s local correction %+.0f deg" % (shape, degrees))
            tall, surf = talls[shape], waters[shape]
            for ob in originals:
                ob.hide_render = True
            for ob in list(talls.values()) + list(waters.values()):
                ob.hide_render = True
            tall.hide_render = surf.hide_render = False
            tall.matrix_world = piece.matrix_world @ fixes[shape]
            surf.matrix_world = piece.matrix_world.copy()
            bpy.context.view_layer.update()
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
             FIRST_NEW_FRAME + 2 * TILES_PER_STATE - 1))


main()
