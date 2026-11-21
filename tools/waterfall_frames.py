# allow: SIZE_OK — one Blender-process renderer owns one atomic 28-frame family.
"""Render the modular grassland waterfall tiles in four directions."""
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

HEIGHT = 1.2001953125
TILE_WIDTH = 1.50075
LEGACY_FRAME_NAMES = ("Waterfall Top", "Waterfall Repeat", "Waterfall Bubbles")
DIAGONAL_FRAME_NAMES = (
    "Waterfall Diagonal Small Top",
    "Waterfall Diagonal Small Repeat",
    "Waterfall Diagonal Large Top",
    "Waterfall Diagonal Large Repeat",
)
FRAME_NAMES = LEGACY_FRAME_NAMES + DIAGONAL_FRAME_NAMES
# Authored flow is local +Y. With this camera world +X projects southeast.
DIRECTIONS = (("SE", -90.0), ("NE", 0.0), ("NW", 90.0), ("SW", 180.0))
FRAME_COUNT = len(FRAME_NAMES) * len(DIRECTIONS)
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
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--new-only", action="store_true",
                        help="render only the four diagonal modules while retaining "
                             "their canonical frame numbers")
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
            collection.objects.link(clone)
            clone.matrix_world = transform @ child.matrix_local
            clones.append(clone)
    return clones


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
    group = bpy.data.node_groups.new("WaterfallMaterial", "CompositorNodeTree")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = group
    scene.render.use_compositing = True
    layers = group.nodes.new("CompositorNodeRLayers")
    layers.scene, layers.layer = scene, view_layer.name
    bw = group.nodes.new("CompositorNodeRGBToBW")
    combine = group.nodes.new("CompositorNodeCombineColor")
    combine.mode = "RGB"
    output = group.nodes.new("NodeGroupOutput")
    group.links.new(layers.outputs["Ambient Occlusion"], combine.inputs["Red"])
    group.links.new(layers.outputs["Emission"], bw.inputs[0])
    group.links.new(bw.outputs[0], combine.inputs["Green"])
    group.links.new(layers.outputs["Alpha"], combine.inputs["Alpha"])
    group.links.new(combine.outputs[0], output.inputs[0])


def ground_z_ranges():
    """Return coalesced frame ranges using the straight waterfall reference height."""
    ranges = []
    for module_index, name in enumerate(FRAME_NAMES):
        start = module_index * len(DIRECTIONS) + 1
        end = start + len(DIRECTIONS) - 1
        ground_z = 0.0 if name == "Waterfall Bubbles" else HEIGHT
        if ranges and ranges[-1][2] == ground_z and ranges[-1][1] + 1 == start:
            ranges[-1][1] = end
        else:
            ranges.append([start, end, ground_z])
    return ranges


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
        "key": "grassland_waterfall",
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
    if args.new_only and (args.payload or args.material):
        raise SystemExit("--new-only is a colour-preview shortcut; payload/material passes must render all frames")
    scene = bpy.context.scene
    view_layer = scene.view_layers[0]
    resolve_textures.resolve()
    scene.camera.matrix_world = CAMERA_MATRIX
    scene.camera.data.type = "ORTHO"
    scene.camera.data.sensor_fit = "HORIZONTAL"
    scene.camera.data.ortho_scale = 2.05
    if args.balanced_lighting or not (args.payload or args.material):
        configure_balanced_lighting(scene, args.balanced_energy)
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
                               quality_mod.output_dirname(args.quality, args.noblack),
                               "waterfall")
    payload_root = args.payload_root or os.path.join(os.path.dirname(bpy.data.filepath),
                                                      "payload_noblack" if args.noblack else "payload",
                                                      args.quality)
    payload_dir = os.path.join(payload_root, "grassland_waterfall")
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
    for module_index, name in enumerate(FRAME_NAMES):
        if args.new_only and name not in DIAGONAL_FRAME_NAMES:
            continue
        for direction_index, (direction, spin) in enumerate(DIRECTIONS):
            frame_no = module_index * len(DIRECTIONS) + direction_index + 1
            if args.preview and direction != "SE":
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
