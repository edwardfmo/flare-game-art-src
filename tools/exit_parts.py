"""Render a tileset's split cave/mine entrance family.

Twelve source frames become sixteen atlas tiles:
  1-4   shared top: left/right in two directions
  5-8   cave/mine middles: two directions (packed to two atlas tiles each)
  9-12  shared bottom: left/right in two directions

The pieces live in the blend's ExitSemanticParts collection and are chosen by
their exit_semantic_part / exit_variant / tile_piece tags, so each tileset can
name its terrain pieces after its own ground (TopGrass, TopSnow, ...).
"""
import argparse
import json
import os
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402
import resolve_textures  # noqa: E402
from payload_capture import hide_shadow_catchers  # noqa: E402


TOP_Z = 2.39
FRAME_COUNT = 12
WIDE_WIDTH = 402
WIDE_HEIGHT = 450
BASE_WIDTH = 288
BASE_HEIGHT = 384
# A Blender cell is 1.5 BU after the source object's scale. In the HD atlas
# its edge advances 96 px horizontally, and two Godot layers rise 192 px.
CELL_WORLD_SIZE = 1.5
EDGE_X_HD = 96
TWO_LAYER_RISE_HD = 192
# The open cave-floor edge is at this local height in both middle meshes.
THRESHOLD_LOCAL_Z = 0.00304

# (output frame, scene frame, part, variant or tile piece, wide capture)
SPECS = (
    (1, 1, "top", "left", True),
    (2, 1, "top", "right", True),
    (3, 2, "top", "left", True),
    (4, 2, "top", "right", True),
    (5, 1, "middle", "cave", False),
    (6, 2, "middle", "cave", False),
    (7, 3, "middle", "mine", False),
    (8, 4, "middle", "mine", False),
    (9, 1, "bottom", "left", True),
    (10, 1, "bottom", "right", True),
    (11, 2, "bottom", "left", True),
    (12, 2, "bottom", "right", True),
)


def family_key():
    """grassland_exits.blend -> grassland_exit_parts, snowplains_exits.blend ->
    snowplains_exit_parts."""
    stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
    return stem.replace("_exits", "") + "_exit_parts"


def spec_objects(objects, part, selector):
    chosen = []
    for obj in objects:
        if obj.get("exit_semantic_part") != part:
            continue
        key = "exit_variant" if part == "middle" else "tile_piece"
        if obj.get(key) == selector:
            chosen.append(obj)
    if not chosen:
        raise SystemExit("no %s/%s exit part in %s" % (part, selector, bpy.data.filepath))
    return {obj.name for obj in chosen}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--quality", default="sd")
    parser.add_argument("--payload", action="store_true")
    parser.add_argument("--material", action="store_true")
    parser.add_argument("--noblack", action="store_true")
    parser.add_argument("-noshadow", "--noshadow", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--payload-root")
    parser.add_argument("--ao-distance", type=float, default=1.0)
    parser.add_argument("--ao-samples", type=int, default=64)
    return parser.parse_args(argv)


def payload_tree(scene, view_layer):
    group = bpy.data.node_groups.new("ExitPartsPayload", "CompositorNodeTree")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = group
    scene.render.use_compositing = True
    layers = group.nodes.new("CompositorNodeRLayers")
    layers.scene, layers.layer = scene, view_layer.name
    output = group.nodes.new("NodeGroupOutput")
    return group, layers, output


def material_tree(scene, view_layer, args):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.ao_samples
    scene.cycles.use_denoising = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("ExitPartsMaterialWorld")
    scene.world.light_settings.distance = args.ao_distance
    view_layer.use_pass_ambient_occlusion = True
    view_layer.use_pass_emit = True
    view_layer.use_pass_normal = True
    group = bpy.data.node_groups.new("ExitPartsMaterial", "CompositorNodeTree")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = group
    scene.render.use_compositing = True
    layers = group.nodes.new("CompositorNodeRLayers")
    layers.scene, layers.layer = scene, view_layer.name
    bw = group.nodes.new("CompositorNodeRGBToBW")
    separate = group.nodes.new("CompositorNodeSeparateColor")
    separate.mode = "RGB"
    abs_z = group.nodes.new("ShaderNodeMath")
    abs_z.operation = "ABSOLUTE"
    subtract_min = group.nodes.new("ShaderNodeMath")
    subtract_min.operation = "SUBTRACT"
    subtract_min.inputs[1].default_value = 0.22
    normalise = group.nodes.new("ShaderNodeMath")
    normalise.operation = "DIVIDE"
    normalise.inputs[1].default_value = 0.75
    normalise.use_clamp = True
    invert = group.nodes.new("ShaderNodeMath")
    invert.operation = "SUBTRACT"
    invert.inputs[0].default_value = 1.0
    soften = group.nodes.new("ShaderNodeMath")
    soften.operation = "MULTIPLY"
    soften.inputs[1].default_value = 0.80
    ao_mix = group.nodes.new("ShaderNodeMixRGB")
    ao_mix.blend_type = "MIX"
    ao_mix.inputs[2].default_value = (1.0, 1.0, 1.0, 1.0)
    combine = group.nodes.new("CompositorNodeCombineColor")
    combine.mode = "RGB"
    output = group.nodes.new("NodeGroupOutput")
    group.links.new(layers.outputs["Normal"], separate.inputs[0])
    group.links.new(separate.outputs["Blue"], abs_z.inputs[0])
    group.links.new(abs_z.outputs[0], subtract_min.inputs[0])
    group.links.new(subtract_min.outputs[0], normalise.inputs[0])
    group.links.new(normalise.outputs[0], invert.inputs[1])
    group.links.new(invert.outputs[0], soften.inputs[0])
    group.links.new(soften.outputs[0], ao_mix.inputs[0])
    group.links.new(layers.outputs["Ambient Occlusion"], ao_mix.inputs[1])
    group.links.new(ao_mix.outputs[0], combine.inputs["Red"])
    group.links.new(layers.outputs["Emission"], bw.inputs[0])
    group.links.new(bw.outputs[0], combine.inputs["Green"])
    group.links.new(layers.outputs["Alpha"], combine.inputs["Alpha"])
    group.links.new(combine.outputs[0], output.inputs[0])


def remove_black_faces(obj):
    indices = {
        index for index, material in enumerate(obj.data.materials)
        if material is not None and material.name.lower() in {"blank", "void"}
    }
    if not indices:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    remove = [face for face in bm.faces if face.material_index in indices]
    bmesh.ops.delete(bm, geom=remove, context="FACES")
    isolated = [vertex for vertex in bm.verts if not vertex.link_faces]
    if isolated:
        bmesh.ops.delete(bm, geom=isolated, context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def configure_projection(scene, wide, divisor, pixels_per_bu):
    width, height = (WIDE_WIDTH, WIDE_HEIGHT) if wide else (BASE_WIDTH, BASE_HEIGHT)
    scene.render.resolution_x = width // divisor
    scene.render.resolution_y = height // divisor
    camera = scene.camera
    camera.data.ortho_scale = max(width, height) / pixels_per_bu
    camera.data.shift_x = camera.data.shift_y = 0.0
    origin = world_to_camera_view(scene, camera, Vector((0.0, 0.0, 0.0)))
    # Both views share the same logical origin after packing. The wide
    # capture has extra padding to enclose both separately rendered halves.
    origin_y = 360 if wide else 312
    camera.data.shift_x = (origin.x * width - width / 2) / max(width, height)
    camera.data.shift_y = (origin_y - (1.0 - origin.y) * height) / max(width, height)


def write_calibration(scene, colour_dir, payload_dir, divisor, texels_per_bu,
                      render_top_z, matrices, material_info):
    screen_up = scene.camera.matrix_world.to_quaternion() @ Vector((0.0, 1.0, 0.0))
    screen_right = scene.camera.matrix_world.to_quaternion() @ Vector((1.0, 0.0, 0.0))
    data = {
        "key": family_key(),
        "blend": bpy.data.filepath,
        "colour_dir": colour_dir,
        "payload_dir": payload_dir,
        "texels_per_bu": texels_per_bu,
        "ground_z": 0.0,
        "ground_z_ranges": [[1, 4, render_top_z], [5, 12, 0.0]],
        "raw_to_final_scale": 1.0,
        "screen_px_per_texel": float(divisor),
        "resolution_divisor": divisor,
        "resolution": [BASE_WIDTH // divisor, BASE_HEIGHT // divisor],
        "frames": [1, FRAME_COUNT],
        "camera_matrix_world": matrices["1"],
        "camera_matrix_by_frame": matrices,
        "camera_moves": False,
        "screen_up_dot_world_z": float(screen_up.z),
        "screen_right_dot_world_z": float(screen_right.z),
    }
    if material_info is not None:
        data["material"] = material_info
    os.makedirs(payload_dir, exist_ok=True)
    with open(os.path.join(payload_dir, "calibration.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def main():
    args = parse_args()
    scene = bpy.context.scene
    view_layer = scene.view_layers[0]
    resolve_textures.resolve()
    if args.noshadow:
        hide_shadow_catchers(scene)
    divisor = quality_mod.divisor(args.quality)
    scene.render.resolution_percentage = 100
    scene.render.filter_size /= divisor
    parts = bpy.data.collections["ExitSemanticParts"]
    parts.hide_render = False
    part_objects = list(parts.objects)

    camera_rotation = scene.camera.matrix_world.to_quaternion()
    screen_right = camera_rotation @ Vector((1.0, 0.0, 0.0))
    screen_up = camera_rotation @ Vector((0.0, 1.0, 0.0))
    pixels_per_bu = EDGE_X_HD / (CELL_WORLD_SIZE * abs(screen_right.x))
    height_pixels_per_bu = pixels_per_bu * abs(screen_up.z)
    render_top_z = TWO_LAYER_RISE_HD / height_pixels_per_bu
    height_transform = Matrix.Diagonal((1.0, 1.0, render_top_z / TOP_Z, 1.0))
    for obj in part_objects:
        if obj.get("exit_semantic_part") == "bottom":
            for vertex in obj.data.vertices:
                # Keep the terrain edge on the ground plane and bring the
                # other edge up to the cave/mine floor it meets.
                if abs(vertex.co.y + CELL_WORLD_SIZE) < 0.0001:
                    vertex.co.z = 0.0
                else:
                    vertex.co.z = THRESHOLD_LOCAL_Z
        # The split meshes and their parents use only Z rotation and uniform
        # scale. Apply the vertical correction to render-time geometry so the
        # colour, depth and material passes share it.
        obj.data.transform(height_transform)

    for obj in scene.objects:
        if obj.type in {"MESH", "EMPTY"}:
            obj.hide_render = True
    if args.noblack:
        for obj in part_objects:
            if obj.type == "MESH":
                remove_black_faces(obj)

    art_dir = os.path.dirname(bpy.data.filepath)
    colour_dir = os.path.join(
        art_dir, quality_mod.output_dirname(args.quality, args.noblack, args.noshadow),
        "exit_parts")
    payload_root = args.payload_root or os.path.join(
        art_dir, "payload_noblack" if args.noblack else "payload", args.quality)
    payload_dir = os.path.join(payload_root, family_key())

    if args.material:
        material_tree(scene, view_layer, args)
        scene.view_settings.view_transform = "Raw"
        targets = [(None, os.path.join(payload_dir, "material"))]
        extension = ".exr"
    elif args.payload:
        view_layer.use_pass_position = True
        view_layer.use_pass_normal = True
        view_layer.pass_alpha_threshold = 0.5
        scene.view_settings.view_transform = "Raw"
        group, layers, output = payload_tree(scene, view_layer)
        targets = [(name, os.path.join(payload_dir, name.lower()))
                   for name in ("Position", "Normal")]
        extension = ".exr"
    else:
        targets = [(None, colour_dir)]
        extension = ".png"
    for _socket, directory in targets:
        os.makedirs(directory, exist_ok=True)

    scene.render.image_settings.file_format = "OPEN_EXR" if extension == ".exr" else "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32" if extension == ".exr" else "8"
    if extension == ".exr":
        scene.render.image_settings.exr_codec = "NONE"

    written = 0
    matrices = {}
    for output_frame, scene_frame, part, selector, wide in SPECS:
        visible_names = spec_objects(part_objects, part, selector)
        scene.frame_set(scene_frame)
        for obj in part_objects:
            obj.hide_render = obj.name not in visible_names
        configure_projection(scene, wide, divisor, pixels_per_bu)
        matrices[str(output_frame)] = [list(row) for row in scene.camera.matrix_world]
        for socket, directory in targets:
            path = os.path.join(directory, "%04d%s" % (output_frame, extension))
            if not args.force and os.path.isfile(path):
                continue
            if args.payload:
                for link in list(group.links):
                    group.links.remove(link)
                group.links.new(layers.outputs[socket], output.inputs[0])
            scene.render.filepath = os.path.splitext(path)[0]
            bpy.ops.render.render(write_still=True)
            written += 1

    if args.payload or args.material:
        material_info = ({
            "engine": "CYCLES", "ao_distance": args.ao_distance,
            "ao_samples": args.ao_samples, "emission_muted": [],
        } if args.material else None)
        write_calibration(scene, colour_dir, payload_dir, divisor,
                          height_pixels_per_bu / divisor, render_top_z,
                          matrices, material_info)
    print("EXITPARTS wrote=%d output=%s" % (written, colour_dir if not extension == ".exr" else payload_dir))


main()
