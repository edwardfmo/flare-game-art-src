"""Render the modular house kit into a tile sheet with _h and _m maps.

    blender -b art_src_hd/tilesets/grassland/house_kit.blend \
        --python tools/house_parts.py -- [--quality sd] [--only NAME,...] [--force]

Each piece in the HouseKitParts collection (an Empty tagged `house_piece` with
its meshes as children) is moved to the origin and rendered alone on a
CANVAS-sized tile, with the cell's centre at CELL_ANCHOR. Heights are world Z
from the piece's own base, so every tile reads 0 m where it stands and the game
lifts it by the layer it is painted on.

Shadow variants (walls under an eave, gable fills under a verge) are staged
inside the house that house_layout.shaded_contexts() gives for them: every
other piece of that house is placed around them, invisible to the camera but
casting shadows (and occluding AO), so the tile bakes the overhang's shadow.
Pieces in house_layout.board_contexts() (every verge and board fill of a
gable column) are rendered alone, in place with the neighbours visible, and as
a mask of their gable boards. The boards and a BOARD_RIM-pixel rim take the
in-place colour and AO; coverage and heights stay the piece's own. So the
boards carry the neighbours' shadows, and the pixels two tiles share where
they meet have the same blended colour in both, whichever one the game draws.

Per piece one EEVEE render gives colour, Position and Normal; one Cycles
render gives ambient occlusion (see material_tree in exit_parts.py for why AO
is Cycles). The sheet, its _h and _m twins and a JSON manifest of atlas
coordinates go to art_src_hd/assets/<quality>/tilesets/.
"""
import argparse
import json
import math
import os
import sys

import bpy
import numpy as np
import OpenImageIO as oiio
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import house_layout  # noqa: E402
import payload_codec as codec  # noqa: E402
import quality as quality_mod  # noqa: E402
import resolve_textures  # noqa: E402

SHEET_NAME = "tileset_house_log"
CANVAS_HD = (384, 480)        # 2 x 5 atlas cells of 64 x 32 at SD
CELL_ANCHOR_HD = (192, 336)   # cell centre inside the canvas
PIXELS_PER_BU_HD = 96.0 / math.cos(math.radians(45.0))
SHEET_ROWS = (
    lambda n: n.startswith(("wall_", "corner_")) and "_eave" not in n,
    lambda n: n.startswith(("wall_", "corner_")) and "_eave" in n,
    lambda n: n.startswith("roof_se_"),
    lambda n: n.startswith("roof_sw_"),
)
AO_DISTANCE = 1.0
AO_SAMPLES = 64


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--quality", default="sd")
    parser.add_argument("--only", default="")
    parser.add_argument("--force", action="store_true")
    return parser.parse_args(argv)


def configure_camera(scene, divisor):
    camera = scene.camera
    width, height = CANVAS_HD
    scene.render.resolution_x = width // divisor
    scene.render.resolution_y = height // divisor
    scene.render.resolution_percentage = 100
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = max(width, height) / PIXELS_PER_BU_HD
    camera.rotation_euler = (math.radians(60.0), 0.0, math.radians(45.0))
    camera.data.shift_x = camera.data.shift_y = 0.0
    bpy.context.view_layer.update()
    forward = camera.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))
    camera.location = -20.0 * forward
    camera.data.clip_start, camera.data.clip_end = 0.1, 60.0
    bpy.context.view_layer.update()
    origin = world_to_camera_view(scene, camera, Vector((0.0, 0.0, 0.0)))
    ax, ay = CELL_ANCHOR_HD
    side = max(width, height)
    camera.data.shift_x = (origin.x * width - ax) / side
    camera.data.shift_y = (ay - (1.0 - origin.y) * height) / side
    bpy.context.view_layer.update()
    check = world_to_camera_view(scene, camera, Vector((0.0, 0.0, 0.0)))
    px = (check.x * width, (1.0 - check.y) * height)
    assert abs(px[0] - ax) < 0.01 and abs(px[1] - ay) < 0.01, px


def pieces(only):
    roots = [o for o in bpy.data.collections["HouseKitParts"].objects if o.get("house_piece")]
    roots.sort(key=lambda o: o["house_index"])
    if only:
        wanted = set(only.split(","))
        roots = [o for o in roots if o["house_piece"] in wanted]
    return roots


def isolate(root, all_roots):
    for other in all_roots:
        for child in other.children:
            child.hide_render = other is not root
    root.location = (0.0, 0.0, 0.0)


def stage_context(placements, by_name, layer_z, visible=False):
    """Place the pieces around a shadow variant: game cell (dx, dy) is Blender
    (dy, dx), layer dl is dl * layer_z up. They share the pieces' meshes and
    cast shadows; unless `visible`, they are hidden from the camera (so from
    every pass)."""
    collection = bpy.data.collections.get("HouseKitContext")
    if collection is None:
        collection = bpy.data.collections.new("HouseKitContext")
        bpy.context.scene.collection.children.link(collection)
    staged = []
    for dx, dy, dl, piece in placements:
        for child in by_name[piece].children:
            obj = bpy.data.objects.new("ctx." + child.name, child.data)
            collection.objects.link(obj)
            obj.location = (float(dy), float(dx), dl * layer_z)
            obj.visible_camera = visible
            staged.append(obj)
    return staged


def unstage(staged):
    for obj in staged:
        bpy.data.objects.remove(obj, do_unlink=True)


GABLE_MATERIAL = "WoodYellow"   # in roof pieces only the gable boards use it


def emission_material(name, value):
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        tree = material.node_tree
        tree.nodes.clear()
        emit = tree.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (value, value, value, 1.0)
        out = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(emit.outputs[0], out.inputs[0])
    return material


def render_board_mask(scene, root, path):
    """White where the piece's own gable boards are visible, black elsewhere."""
    white = emission_material("HouseMaskBoard", 1.0)
    black = emission_material("HouseMaskOther", 0.0)
    gable = bpy.data.materials[GABLE_MATERIAL]
    saved = {}
    for child in root.children:
        saved[child.name] = list(child.data.materials)
        for i, material in enumerate(saved[child.name]):
            child.data.materials[i] = white if material == gable else black
    transform = scene.view_settings.view_transform
    scene.view_settings.view_transform = "Standard"
    bpy.ops.render.render()
    save_render(scene, path, "png")
    scene.view_settings.view_transform = transform
    for child in root.children:
        for i, material in enumerate(saved[child.name]):
            child.data.materials[i] = material


BOARD_RIM = 2   # px around the boards that also take the in-place colour


def board_mask(path, covered):
    """(boards, boards grown by BOARD_RIM px), both inside the piece's own
    coverage: the rim reaches the edge pixels the boards share with the verge
    board and the neighbouring tiles."""
    mask = read_png(path)
    boards = (mask[..., 3] >= 128) & (mask[..., 0] >= 128)
    grown = boards
    for _ in range(BOARD_RIM):
        g = grown.copy()
        g[1:, :] |= grown[:-1, :]
        g[:-1, :] |= grown[1:, :]
        g[:, 1:] |= grown[:, :-1]
        g[:, :-1] |= grown[:, 1:]
        grown = g
    return boards & covered, grown & covered


def read_layers(path):
    """Multilayer EXR -> {pass name: HxWxC float32}, top-down."""
    buf = oiio.ImageBuf(path)
    spec = buf.spec()
    data = buf.get_pixels(oiio.FLOAT)
    out = {}
    for c, name in enumerate(spec.channelnames):
        parts = name.split(".")
        pass_name = parts[-2] if len(parts) >= 2 else name
        out.setdefault(pass_name, []).append((parts[-1], data[..., c]))
    order = {"R": 0, "G": 1, "B": 2, "A": 3, "X": 0, "Y": 1, "Z": 2, "V": 0}
    result = {}
    for key, channels in out.items():
        channels.sort(key=lambda kv: order.get(kv[0], 9))
        result[key] = np.stack([c for _, c in channels], axis=-1)
    return result


def read_png(path):
    # OIIO premultiplies PNG alpha on read unless told the file is straight.
    config = oiio.ImageSpec()
    config.attribute("oiio:UnassociatedAlpha", 1)
    buf = oiio.ImageBuf(path, 0, 0, config)
    return buf.get_pixels(oiio.UINT8)


def write_png(path, array):
    """Write bytes exactly. OIIO would otherwise un-premultiply RGB by A on
    write - fatal for _h, whose A is the height low byte, not coverage."""
    h, w, c = array.shape
    spec = oiio.ImageSpec(w, h, c, oiio.UINT8)
    spec.attribute("oiio:UnassociatedAlpha", 1)
    out = oiio.ImageOutput.create(path)
    out.open(path, spec)
    out.write_image(np.ascontiguousarray(array))
    out.close()


def set_eevee(scene, eevee_state):
    scene.render.engine = eevee_state["engine"]
    scene.render.film_transparent = True
    vl = scene.view_layers[0]
    vl.use_pass_position = True
    vl.use_pass_normal = True
    vl.use_pass_ambient_occlusion = False
    vl.use_pass_emit = False


def set_cycles(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = AO_SAMPLES
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    if scene.world is None:
        scene.world = bpy.data.worlds.new("HouseKitAOWorld")
    scene.world.light_settings.distance = AO_DISTANCE
    vl = scene.view_layers[0]
    vl.use_pass_position = False
    vl.use_pass_normal = True
    vl.use_pass_ambient_occlusion = True
    vl.use_pass_emit = True


def save_render(scene, path, fmt):
    settings = scene.render.image_settings
    saved = (settings.media_type, settings.file_format, settings.color_mode, settings.color_depth)
    if fmt == "png":
        settings.media_type = "IMAGE"
        settings.file_format, settings.color_mode, settings.color_depth = "PNG", "RGBA", "8"
    else:
        # Blender 5: multilayer EXR is a media type, not a file format.
        settings.media_type = "MULTI_LAYER_IMAGE"
        settings.file_format, settings.color_mode, settings.color_depth = \
            "OPEN_EXR_MULTILAYER", "RGBA", "32"
        settings.exr_codec = "ZIP"
    bpy.data.images["Render Result"].save_render(path, scene=scene)
    settings.media_type = saved[0]
    settings.file_format, settings.color_mode, settings.color_depth = saved[1:]


def encode(colour, data, ao_data, camera_matrix, divisor):
    """colour HxWx4 uint8, data/ao_data pass dicts -> (_h, _m) HxWx4 uint8."""
    covered = colour[..., 3] >= 128
    height_pixels_per_bu = PIXELS_PER_BU_HD * math.cos(math.radians(30.0))
    z = data["Position"][..., 2].astype(np.float64)
    z_m = codec.height_from_world_z(z, 0.0, height_pixels_per_bu / divisor, 1.0, float(divisor))
    world_n = data["Normal"][..., :3].astype(np.float64)
    m = np.array(camera_matrix, dtype=np.float64)[:3, :3]
    m = m / np.linalg.norm(m, axis=0, keepdims=True)
    view_n = world_n @ m  # R^T n for each row vector
    length = np.linalg.norm(view_n, axis=-1)
    good = length > 1e-6
    view_n[good] /= length[good][..., None]
    back = good & (view_n[..., 2] < 0.0)
    view_n[back] *= -1.0
    flip_ratio = float((back & covered).sum()) / max(int(covered.sum()), 1)

    h = np.zeros(colour.shape[:2] + (4,), dtype=np.uint8)
    raw = np.clip((np.clip(z_m, codec.HEIGHT_MIN_M, codec.HEIGHT_MAX_M) + codec.HEIGHT_OFFSET_M)
                  / (codec.HEIGHT_SCALE_M / 65536.0) + 0.5, 0, 65535).astype(np.int64)
    rg = np.clip(np.floor((view_n[..., :2] * 0.5 + 0.5) * 255.0 + 0.5), 0, 255).astype(np.uint8)
    h[..., 0], h[..., 1] = rg[..., 0], rg[..., 1]
    h[..., 2], h[..., 3] = (raw >> 8) & 0xFF, raw & 0xFF
    h[~covered] = codec.UNCOVERED_RGBA
    zero_normal = covered & (h[..., 0] == 0) & (h[..., 1] == 0)
    assert not zero_normal.any(), "normal encoded to the (0,0) sentinel"

    ao = ao_data["Ambient Occlusion"][..., 0].astype(np.float64)
    nz = np.abs(ao_data["Normal"][..., 2].astype(np.float64))
    flat = np.clip((nz - 0.22) / 0.75, 0.0, 1.0)
    soften = (1.0 - flat) * 0.80
    r = ao * (1.0 - soften) + soften
    emit = ao_data["Emission"][..., :3].astype(np.float64) @ np.array([0.2126, 0.7152, 0.0722])
    mat = np.zeros_like(h)
    mat[..., 0] = np.clip(np.floor(np.clip(r, 0, 1) * 255.0 + 0.5), 0, 255)
    mat[..., 1] = codec.ROUGHNESS_CONST
    mat[..., 2] = np.clip(np.floor(np.clip(emit, 0, 1) * 255.0 + 0.5), 0, 255)
    mat[..., 3] = codec.MATERIAL_SPARE
    mat[~covered] = codec.UNCOVERED_MATERIAL_RGBA
    stats = {"covered": int(covered.sum()), "flip_ratio": flip_ratio,
             "height_min_m": float(z_m[covered].min()) if covered.any() else 0.0,
             "height_max_m": float(z_m[covered].max()) if covered.any() else 0.0}
    return h, mat, stats


def sheet_layout(names):
    rows = []
    for in_row in SHEET_ROWS:
        rows.append([n for n in names if in_row(n)])
    missing = set(names) - {n for row in rows for n in row}
    assert not missing, "pieces with no sheet row: %s" % sorted(missing)
    placed = {}
    for r, row in enumerate(rows):
        for c, name in enumerate(row):
            placed[name] = (c, r)
    cols = max(len(row) for row in rows)
    return placed, cols, len(rows)


def main():
    args = parse_args()
    scene = bpy.context.scene
    resolve_textures.resolve()
    divisor = quality_mod.divisor(args.quality)
    scene.render.filter_size = 1.5 / divisor
    configure_camera(scene, divisor)
    eevee_state = {"engine": scene.render.engine}
    art_dir = os.path.dirname(bpy.data.filepath)
    frame_dir = os.path.join(art_dir, quality_mod.output_dirname(args.quality, False, False), "house_kit")
    payload_dir = os.path.join(art_dir, "payload", args.quality, "house_kit")
    os.makedirs(frame_dir, exist_ok=True)
    os.makedirs(payload_dir, exist_ok=True)

    roots = pieces("")
    by_name = {r["house_piece"]: r for r in roots}
    contexts = house_layout.shaded_contexts()
    boards = house_layout.board_contexts()
    unknown = (set(contexts) | set(boards)) - set(by_name)
    assert not unknown, "shadow contexts for missing pieces: %s" % sorted(unknown)
    layer_z = float(scene["house_layer_z"])
    todo = pieces(args.only)
    camera_matrix = [list(row) for row in scene.camera.matrix_world]
    for root in todo:
        name = root["house_piece"]
        colour_path = os.path.join(frame_dir, name + ".png")
        data_path = os.path.join(payload_dir, name + ".exr")
        ao_path = os.path.join(payload_dir, name + "_ao.exr")
        layout = root.location.copy()
        isolate(root, roots)
        staged = stage_context(contexts.get(name, ()), by_name, layer_z)
        if args.force or not (os.path.isfile(colour_path) and os.path.isfile(data_path)):
            set_eevee(scene, eevee_state)
            bpy.ops.render.render()
            save_render(scene, colour_path, "png")
            save_render(scene, data_path, "exr")
        if args.force or not os.path.isfile(ao_path):
            set_cycles(scene)
            bpy.ops.render.render()
            save_render(scene, ao_path, "exr")
            scene.render.engine = eevee_state["engine"]
        unstage(staged)
        if name in boards:
            ctx_path = os.path.join(frame_dir, name + "_ctx.png")
            mask_path = os.path.join(frame_dir, name + "_mask.png")
            ao_ctx_path = os.path.join(payload_dir, name + "_ao_ctx.exr")
            if args.force or not all(os.path.isfile(p) for p in (ctx_path, mask_path, ao_ctx_path)):
                set_eevee(scene, eevee_state)
                render_board_mask(scene, root, mask_path)
                board_staged = stage_context(boards[name], by_name, layer_z, visible=True)
                bpy.ops.render.render()
                save_render(scene, ctx_path, "png")
                set_cycles(scene)
                bpy.ops.render.render()
                save_render(scene, ao_ctx_path, "exr")
                scene.render.engine = eevee_state["engine"]
                unstage(board_staged)
        root.location = layout
        print("HOUSEPART rendered %s%s" % (name, " (in context)" if staged else
                                           (" (boards in context)" if name in boards else "")))

    # Encode every piece (rendered now or earlier) and pack the sheet.
    names = [r["house_piece"] for r in roots]
    placed, cols, rows = sheet_layout(names)
    w, h = CANVAS_HD[0] // divisor, CANVAS_HD[1] // divisor
    sheet = np.zeros((rows * h, cols * w, 4), dtype=np.uint8)
    sheet_h = np.zeros_like(sheet)
    sheet_h[...] = codec.UNCOVERED_RGBA
    sheet_m = np.zeros_like(sheet)
    sheet_m[...] = codec.UNCOVERED_MATERIAL_RGBA
    manifest = {"sheet": SHEET_NAME + ".png", "quality": args.quality,
                "tile_px": [w, h],
                "cell_anchor_px": [CELL_ANCHOR_HD[0] // divisor, CELL_ANCHOR_HD[1] // divisor],
                "layer_z_bu": float(scene.get("house_layer_z", 0.0)), "pieces": {}}
    height_max = 0.0
    for root in roots:
        name = root["house_piece"]
        paths = (os.path.join(frame_dir, name + ".png"), os.path.join(payload_dir, name + ".exr"),
                 os.path.join(payload_dir, name + "_ao.exr"))
        if not all(os.path.isfile(p) for p in paths):
            print("HOUSEPART %-24s not rendered yet; left blank" % name)
            continue
        colour = read_png(paths[0])
        data = read_layers(paths[1])
        ao_data = read_layers(paths[2])
        if name in boards:
            ctx_paths = (os.path.join(frame_dir, name + "_ctx.png"),
                         os.path.join(frame_dir, name + "_mask.png"),
                         os.path.join(payload_dir, name + "_ao_ctx.exr"))
            if not all(os.path.isfile(p) for p in ctx_paths):
                print("HOUSEPART %-24s boards not rendered in place yet; left blank" % name)
                continue
            # Only the colour of the boards and their rim changes; alpha (the
            # coverage) stays the piece's own, so do the heights.
            board_px, on_board = board_mask(ctx_paths[1], colour[..., 3] >= 128)
            colour = colour.copy()
            colour[..., :3] = np.where(on_board[..., None], read_png(ctx_paths[0])[..., :3],
                                       colour[..., :3])
            # Every edge of the boards is a seam with another tile inside a
            # house, so covered board pixels are fully opaque: the game draws
            # alpha >= 0.5 opaque anyway, but a 2D TileMap blends the
            # anti-aliased edge and shows the background through the seams.
            colour[..., 3] = np.where(board_px, 255, colour[..., 3])
            ao_ctx = read_layers(ctx_paths[2])["Ambient Occlusion"]
            ao_data["Ambient Occlusion"] = np.where(on_board[..., None], ao_ctx,
                                                    ao_data["Ambient Occlusion"])
        tile_h, tile_m, stats = encode(colour, data, ao_data, camera_matrix, divisor)
        c, r = placed[name]
        sl = (slice(r * h, (r + 1) * h), slice(c * w, (c + 1) * w))
        sheet[sl], sheet_h[sl], sheet_m[sl] = colour, tile_h, tile_m
        height_max = max(height_max, stats["height_max_m"])
        meta = {k[len("house_"):]: root[k] for k in root.keys() if k.startswith("house_")
                and k not in ("house_piece", "house_index")}
        manifest["pieces"][name] = dict(meta, sheet_cell=[c, r], **stats)
        print("HOUSEPART %-24s covered=%5d h=[%.3f, %.3f] flip=%.2f%%"
              % (name, stats["covered"], stats["height_min_m"], stats["height_max_m"],
                 100.0 * stats["flip_ratio"]))
    manifest["height_max_m"] = height_max
    out_dir = os.path.join(os.path.dirname(art_dir), "..", "assets", args.quality, "tilesets")
    out_dir = os.path.normpath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, SHEET_NAME + ".png"), sheet)
    write_png(os.path.join(out_dir, SHEET_NAME + "_h.png"), sheet_h)
    write_png(os.path.join(out_dir, SHEET_NAME + "_m.png"), sheet_m)
    with open(os.path.join(out_dir, SHEET_NAME + ".json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    print("HOUSEPARTS sheet=%dx%d pieces=%d height_max=%.3f out=%s"
          % (cols * w, rows * h, len(roots), height_max, out_dir))


main()
