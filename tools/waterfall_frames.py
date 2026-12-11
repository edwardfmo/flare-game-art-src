# allow: SIZE_OK — one Blender-process renderer owns one atomic 60-frame family.
"""Render the modular waterfall tiles in four directions.

Runs against any tileset's <name>_water.blend holding a Waterfall_Modular
collection (grassland_water.blend, snowplains_water.blend). The payload key is
<name>_waterfall, so each tileset's family lands in its own payload directory.
"""
import argparse
import json
import os
import sys
from math import radians

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402
import resolve_textures  # noqa: E402
from payload_capture import hide_shadow_catchers  # noqa: E402

HEIGHT = 1.2001953125
TILE_WIDTH = 1.50075
BUBBLE_FRAME_NAME = "Waterfall Bubbles"
LEGACY_FRAME_NAMES = ("Waterfall Top", "Waterfall Repeat", BUBBLE_FRAME_NAME)
DIAGONAL_FRAME_NAMES = (
    "Waterfall Diagonal Small Top",
    "Waterfall Diagonal Small Repeat",
    "Waterfall Diagonal Large Top",
    "Waterfall Diagonal Large Repeat",
)
BASE_FRAME_NAMES = LEGACY_FRAME_NAMES + DIAGONAL_FRAME_NAMES
ANIMATED_FRAME_NAMES = (
    "Waterfall Top",
    "Waterfall Repeat",
    "Waterfall Diagonal Small Top",
    "Waterfall Diagonal Small Repeat",
    "Waterfall Diagonal Large Top",
    "Waterfall Diagonal Large Repeat",
)
# Preserve the original 28 frame numbers. The six phase-two modules are
# appended afterwards, followed by bubble phases two and three.
FRAME_SPECS = tuple((name, 0) for name in BASE_FRAME_NAMES) + tuple(
    (name, 1) for name in ANIMATED_FRAME_NAMES
) + ((BUBBLE_FRAME_NAME, 1), (BUBBLE_FRAME_NAME, 2))
# Authored flow is local +Y. With this camera world +X projects southeast.
DIRECTIONS = (("SE", -90.0), ("NE", 0.0), ("NW", 90.0), ("SW", 180.0))
# The foam strip is directionless, so four screen-space axes cover all eight
# waterfall facings. The diagonal variants follow the 2:1 isometric tile
# edges (screen-space +/-26.565 degrees), not geometric 45-degree diagonals.
# Through CAMERA_MATRIX those tile-edge axes are world +X and +Y.
BUBBLE_DIRECTIONS = (
    ("H", 45.0),
    ("V", -45.0),
    ("D_POS", 90.0),
    ("D_NEG", 0.0),
)
BUBBLE_FRAME_SAMPLES = (1, 7, 13)
FRAME_COUNT = len(FRAME_SPECS) * len(DIRECTIONS)
CAMERA_MATRIX = Matrix((
    (0.7071067691, -0.3535533845, 0.6123724579, 5.0),
    (0.7071067691, 0.3535533547, -0.6123724579, -5.0),
    (0.0, 0.8660254478, 0.4999999702, 5.8699998856),
    (0.0, 0.0, 0.0, 1.0),
))


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--quality", default="sd")
    parser.add_argument("--payload", action="store_true")
    parser.add_argument("--material", action="store_true")
    parser.add_argument("--noblack", action="store_true")
    parser.add_argument("-noshadow", "--noshadow", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--new-only", action="store_true",
                        help="render only the four diagonal modules while retaining "
                             "their canonical frame numbers")
    parser.add_argument("--bubble-only", action="store_true",
                        help="render only the three foam phases in four orientations "
                             "while retaining canonical frame numbers")
    parser.add_argument("--payload-root")
    parser.add_argument("--preview")
    parser.add_argument("--balanced-lighting", action="store_true")
    parser.add_argument("--balanced-energy", type=float, default=1.0)
    parser.add_argument("--ao-distance", type=float, default=1.0)
    parser.add_argument("--ao-samples", type=int, default=64)
    return parser.parse_args(argv)


def configure_balanced_lighting(scene, energy):
    """Give horizontal and vertical normals equal diffuse-light opportunity."""
    for obj in scene.objects:
        if obj.type == "LIGHT":
            obj.hide_render = True
    collection = bpy.data.collections.new("Waterfall_Balanced_Lighting")
    scene.collection.children.link(collection)
    for index, direction in enumerate(((0.0, 0.0, 1.0),
                                        (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
                                        (0.0, 1.0, 0.0), (0.0, -1.0, 0.0))):
        data = bpy.data.lights.new("Waterfall Fill %d" % index, "SUN")
        data.energy = energy
        data.angle = radians(90.0)
        light = bpy.data.objects.new(data.name, data)
        collection.objects.link(light)
        light.rotation_mode = "QUATERNION"
        light.rotation_quaternion = Vector(direction).to_track_quat("Z", "Y")


def add_generated_uv(mesh):
    layer = mesh.uv_layers.get("UVTex") or mesh.uv_layers.new(name="UVTex")
    xs = [vertex.co.x for vertex in mesh.vertices]
    ys = [vertex.co.y for vertex in mesh.vertices]
    zs = [vertex.co.z for vertex in mesh.vertices]
    x0, dx = min(xs), max(max(xs) - min(xs), 1e-6)
    y0, dy = min(ys), max(max(ys) - min(ys), 1e-6)
    z0, dz = min(zs), max(max(zs) - min(zs), 1e-6)
    for polygon in mesh.polygons:
        horizontal = abs(polygon.normal.z) > 0.5
        for loop_index in polygon.loop_indices:
            co = mesh.vertices[mesh.loops[loop_index].vertex_index].co
            u = (co.x - x0) / dx * 0.25
            v = ((co.y - y0) / dy if horizontal else (co.z - z0) / dz) * 0.25
            layer.data[loop_index].uv = (u, v)


def clone_module(name, spin, collection):
    source = bpy.data.objects[name]
    top = bpy.data.objects["Waterfall Top"]
    top_z = max(vertex.co.z for vertex in top.data.vertices)
    inlet_y = min(vertex.co.y for vertex in top.data.vertices
                  if abs(vertex.co.z - top_z) < 1e-6)
    grid_offset = -TILE_WIDTH / 2 - inlet_y
    transform = (Matrix.Rotation(radians(spin), 4, "Z")
                 @ Matrix.Translation((0.0, grid_offset, 0.0)))
    clones = []
    if source.type == "MESH":
        clone = source.copy()
        clone.data = source.data.copy()
        add_generated_uv(clone.data)
        collection.objects.link(clone)
        clone.matrix_world = transform
        clones.append(clone)
    else:
        for child in source.children:
            clone = child.copy()
            clone.data = child.data.copy()
            clone.parent = None
            # Freeze the source's evaluated pose into this render clone. If an
            # animated child keeps its action, dependency-graph evaluation
            # overwrites the directional matrix assigned below.
            clone.animation_data_clear()
            collection.objects.link(clone)
            clone.matrix_world = transform @ child.matrix_local
            clones.append(clone)
    return clones


def set_waterfall_phase(phase):
    """Apply the two authored water phases to the dedicated waterfall shaders."""
    offset = float(phase)
    noise_phase = 0.72 * phase
    for material_name in ("Waterfall Animated Top", "Waterfall Animated Curtain"):
        material = bpy.data.materials.get(material_name)
        if material is None or material.node_tree is None:
            raise SystemExit("missing production waterfall material: %s" % material_name)
        nodes = material.node_tree.nodes
        mapping = nodes.get("Mapping")
        if mapping is not None:
            mapping.inputs["Location"].default_value.y = offset
        streak = nodes.get("WF_Streak_Noise")
        if streak is not None:
            streak.inputs["W"].default_value = noise_phase
        lip = nodes.get("WF_Jagged_Lip_Noise")
        if lip is not None:
            lip.inputs["W"].default_value = noise_phase


def payload_tree(scene, view_layer):
    group = bpy.data.node_groups.new("WaterfallPayload", "CompositorNodeTree")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = group
    scene.render.use_compositing = True
    layers = group.nodes.new("CompositorNodeRLayers")
    layers.scene, layers.layer = scene, view_layer.name
    output = group.nodes.new("NodeGroupOutput")
    return group, layers, output


def material_tree(scene, view_layer, args):
    try:
        scene.render.engine = "CYCLES"
    except TypeError as exc:
        raise SystemExit("cannot select Cycles: %s" % exc)
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.ao_samples
    scene.cycles.use_denoising = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("WaterfallMaterialWorld")
    scene.world.light_settings.distance = args.ao_distance
    view_layer.use_pass_ambient_occlusion = True
    view_layer.use_pass_emit = True
    view_layer.use_pass_normal = True
    group = bpy.data.node_groups.new("WaterfallMaterial", "CompositorNodeTree")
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


def ground_z_ranges():
    """Return coalesced frame ranges using the straight waterfall reference height."""
    ranges = []
    for module_index, (name, _phase) in enumerate(FRAME_SPECS):
        start = module_index * len(DIRECTIONS) + 1
        end = start + len(DIRECTIONS) - 1
        ground_z = 0.0 if name == BUBBLE_FRAME_NAME else HEIGHT
        if ranges and ranges[-1][2] == ground_z and ranges[-1][1] + 1 == start:
            ranges[-1][1] = end
        else:
            ranges.append([start, end, ground_z])
    return ranges


def family_key():
    """grassland_water.blend -> grassland_waterfall, and so on per tileset."""
    stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
    if stem.endswith("_water"):
        stem = stem[:-len("_water")]
    return stem + "_waterfall"


def write_calibration(scene, out_dir, payload_dir, divisor, material_info=None):
    camera = scene.camera
    frame = camera.data.view_frame(scene=scene)
    view_h = max(vertex.y for vertex in frame) - min(vertex.y for vertex in frame)
    effective_y = scene.render.resolution_y * scene.render.resolution_percentage / 100
    screen_up = camera.matrix_world.to_quaternion() @ Vector((0.0, 1.0, 0.0))
    screen_right = camera.matrix_world.to_quaternion() @ Vector((1.0, 0.0, 0.0))
    texels_per_bu = effective_y / view_h * abs(screen_up.z)
    matrix = [[float(value) for value in row] for row in camera.matrix_world]
    data = {
        "key": family_key(),
        "blend": bpy.data.filepath,
        "colour_dir": out_dir,
        "payload_dir": payload_dir,
        "texels_per_bu": texels_per_bu,
        "ground_z": 0.0,
        "ground_z_ranges": ground_z_ranges(),
        "raw_to_final_scale": 1.0,
        "screen_px_per_texel": float(divisor),
        "resolution_divisor": divisor,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "frames": [1, FRAME_COUNT],
        "camera_matrix_world": matrix,
        "camera_matrix_by_frame": {
            str(frame_no): matrix for frame_no in range(1, FRAME_COUNT + 1)
        },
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
    if (args.new_only or args.bubble_only) and (args.payload or args.material):
        raise SystemExit("partial render switches are colour-preview shortcuts; "
                         "payload/material passes must render all frames")
    scene = bpy.context.scene
    view_layer = scene.view_layers[0]
    resolve_textures.resolve()
    scene.camera.matrix_world = CAMERA_MATRIX
    scene.camera.data.type = "ORTHO"
    scene.camera.data.sensor_fit = "HORIZONTAL"
    scene.camera.data.ortho_scale = 2.05
    if args.balanced_lighting or not (args.payload or args.material):
        configure_balanced_lighting(scene, args.balanced_energy)
    if args.noshadow:
        hide_shadow_catchers(scene)
    scene.render.resolution_x, scene.render.resolution_y = 192, 384
    scene.render.resolution_percentage = 100
    divisor = quality_mod.divisor(args.quality)
    scene.render.resolution_x //= divisor
    scene.render.resolution_y //= divisor
    scene.render.filter_size /= divisor
    for obj in scene.objects:
        if obj.type in {"MESH", "EMPTY"}:
            obj.hide_render = True
    authored = bpy.data.collections["Waterfall_Modular"]
    authored.hide_render = False
    temp = bpy.data.collections.new("Waterfall_Render_Temp")
    scene.collection.children.link(temp)

    base_output = os.path.join(os.path.dirname(bpy.data.filepath),
                               quality_mod.output_dirname(args.quality, args.noblack, args.noshadow),
                               "waterfall")
    payload_root = args.payload_root or os.path.join(os.path.dirname(bpy.data.filepath),
                                                      "payload_noblack" if args.noblack else "payload",
                                                      args.quality)
    payload_dir = os.path.join(payload_root, family_key())
    preview_dir = os.path.join("/tmp/opencode", "waterfall_preview_frames")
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
        targets = [(name, os.path.join(payload_dir, name.lower())) for name in ("Position", "Normal")]
        extension = ".exr"
    else:
        targets = [(None, preview_dir if args.preview else base_output)]
        extension = ".png"
    for _, directory in targets:
        os.makedirs(directory, exist_ok=True)
    scene.render.image_settings.file_format = "OPEN_EXR" if extension == ".exr" else "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32" if extension == ".exr" else "8"
    if extension == ".exr":
        scene.render.image_settings.exr_codec = "NONE"

    preview_images = []
    written = 0
    for module_index, (name, phase) in enumerate(FRAME_SPECS):
        if args.new_only and name not in DIAGONAL_FRAME_NAMES:
            continue
        if args.bubble_only and name != BUBBLE_FRAME_NAME:
            continue
        if name == BUBBLE_FRAME_NAME:
            scene.frame_set(BUBBLE_FRAME_SAMPLES[phase])
            directions = BUBBLE_DIRECTIONS
        else:
            scene.frame_set(1 if phase == 0 else 17)
            set_waterfall_phase(phase)
            directions = DIRECTIONS
        for direction_index, (direction, spin) in enumerate(directions):
            frame_no = module_index * len(DIRECTIONS) + direction_index + 1
            if args.preview and name != BUBBLE_FRAME_NAME and direction != "SE":
                continue
            clones = clone_module(name, spin, temp)
            for clone in clones:
                clone.hide_render = False
            for socket, directory in targets:
                path = os.path.join(directory, "%04d%s" % (frame_no, extension))
                if not args.force and os.path.isfile(path) and not args.preview:
                    continue
                if args.payload:
                    for link in list(group.links):
                        group.links.remove(link)
                    group.links.new(layers.outputs[socket], output.inputs[0])
                scene.render.filepath = os.path.splitext(path)[0]
                bpy.ops.render.render(write_still=True)
                if args.preview:
                    preview_images.append(path)
                written += 1
            for clone in clones:
                bpy.data.objects.remove(clone, do_unlink=True)
    if args.payload or args.material:
        material_info = ({"engine": "CYCLES", "ao_distance": args.ao_distance,
                          "ao_samples": args.ao_samples, "emission_muted": []}
                         if args.material else None)
        write_calibration(scene, base_output, payload_dir, divisor, material_info)
    if args.preview:
        from PIL import Image
        images = [Image.open(path).convert("RGBA") for path in preview_images]
        canvas = Image.new("RGBA", (sum(image.width for image in images), max(image.height for image in images)))
        x = 0
        for image in images:
            canvas.alpha_composite(image, (x, 0))
            x += image.width
        os.makedirs(os.path.dirname(args.preview), exist_ok=True)
        canvas.save(args.preview)
    print("WATERFALL wrote=%d output=%s" % (written, args.preview or base_output))


main()
