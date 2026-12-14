"""Install the house kit sheet into TheGame and register it in the TileSet.

    python tools/house_tileset_godot.py --game C:/Games/Godot/TheGame [--source-id 4]

Copies tileset_house_log{,_h,_m}.png from art_src_hd/assets/sd/tilesets into
the game's Assets/tilesets, writes import settings (data maps lossless with no
mipmaps), the _h.meta.tres height sidecar, and adds or replaces one atlas
source in Tiles/grassland_tileset.tres with one tile per kit piece.

Every tile is size_in_atlas (2, 5) with texture_origin (0, 32): the cell's
centre sits at (64, 112) of its 128 x 160 canvas. Wall, door and corner tiles
collide over the half of the cell their face stands on, reaching up into the
level above, and roof tiles over the part their slope covers (tables below):
a house is solid, and its door leads nowhere until a map transition is placed
on it.

It also adds "house_block" on the sheet's first free cell: no art, and a
collision polygon over the whole cell. The game's house builder puts it on
every footprint cell the walls don't cover, so a house is solid to
navigation and physics behind its two visible walls too.
"""
import argparse
import json
import os
import re
import shutil
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "art_src_hd", "assets", "sd", "tilesets")
SHEET = "tileset_house_log"
EXT_ID = "house_log_tex"
CANVAS_ID = "CanvasTexture_house_log"
SOURCE_ID = "TileSetAtlasSource_house_log"

COLOUR_IMPORT = """[remap]

importer="texture"
type="CompressedTexture2D"

[params]

compress/mode=2
compress/high_quality=false
compress/lossy_quality=0.7
compress/normal_map=0
mipmaps/generate=true
process/fix_alpha_border=true
process/premult_alpha=false
detect_3d/compress_to=0
"""

DATA_IMPORT = """[remap]

importer="texture"
type="CompressedTexture2D"

[params]

compress/mode=0
compress/high_quality=false
compress/normal_map=2
mipmaps/generate=false
process/fix_alpha_border=false
process/premult_alpha=false
process/hdr_as_srgb=false
detect_3d/compress_to=0
"""

# Cell-local diamond: N (0,-16), E (32,0), S (0,16), W (-32,0).
W, S, E = (-32.0, 0.0), (0.0, 16.0), (32.0, 0.0)

# Collision as authored in the TileSet editor, point order included so a
# reinstall leaves the tileset byte-identical. The game's navigation baker
# turns every outline the same way, so the order does not matter to it.
#
# Walls cover the half of the cell their face stands on and reach 64 px up
# into the level above; the corner where both faces meet covers both halves.
WALL_COLLISION = {
    "se": [(0, -48), (0, 16), (32, 0), (32, -64)],
    "sw": [(-32, -64), (-32, 0), (0, 16), (0, -48)],
    "sw+se": [(-32, -64), (-32, 0), (0, 16), (32, 0), (32, -64), (0, -48)],
}

# Roofs by (slope_faces, kind family): the slope's footprint in the cell.
ROOF_COLLISION = {
    ("se", "slope"): [(-32, -32), (0, 16), (32, 0), (0, -48)],
    ("se", "gable"): [(-32, 0), (0, 16), (0, -16), (-32, -32)],
    ("se", "ridge_odd"): [(-16, -8), (0, 16), (32, 0), (16, -24)],
    ("se", "verge_back"): [(-32, 0), (0, 16), (0, -16)],
    ("se", "verge_slope"): [(-32, -32), (-32, 0), (0, 16), (32, 0), (0, -48)],
    ("se", "verge_ridge_odd"): [(-32, 0), (0, 16), (32, 0), (16, -24)],
    ("sw", "slope"): [(-32, 0), (0, 16), (32, -32), (0, -48)],
    ("sw", "gable"): [(0, -16), (0, 16), (32, 0), (32, -32)],
    ("sw", "ridge_odd"): [(-32, 0), (0, 16), (16, -8), (-16, -24)],
    ("sw", "verge_back"): [(0, -16), (0, 16), (32, 0)],
    ("sw", "verge_slope"): [(-32, 0), (0, 16), (32, 0), (32, -32), (0, -48)],
    ("sw", "verge_ridge_odd"): [(-32, 0), (0, 16), (32, 0), (-16, -24)],
}

# Which family each roof kind takes its collision from.
ROOF_FAMILY = {
    "eave": "slope", "eave_ridge": "slope", "ridge": "slope", "slope": "slope",
    "gable": "gable", "gable_under_back": "gable", "gable_under_front": "gable",
    "gable_under_ridge": "gable",
    "ridge_odd": "ridge_odd",
    "verge_back": "verge_back", "verge_back_by_ridge": "verge_back",
    "verge_back_eave": "verge_back", "verge_back_eave_by_ridge": "verge_back",
    "verge_eave": "verge_slope", "verge_eave_ridge": "verge_slope",
    "verge_ridge": "verge_slope", "verge_slope": "verge_slope",
    "verge_ridge_odd": "verge_ridge_odd",
}


BLOCK_PIECE = "house_block"
DIAMOND = [W, (0.0, -16.0), E, S]


def png_size(path):
    with open(path, "rb") as handle:
        head = handle.read(24)
    return struct.unpack(">II", head[16:24])


def add_block_piece(manifest, sheet_path):
    """Give the manifest an invisible full-cell blocker on a free sheet cell."""
    manifest["pieces"].pop(BLOCK_PIECE, None)
    tw, th = manifest["tile_px"]
    width, height = png_size(sheet_path)
    used = {tuple(meta["sheet_cell"]) for meta in manifest["pieces"].values()}
    free = [(c, r) for r in range(height // th) for c in range(width // tw) if (c, r) not in used]
    if not free:
        raise SystemExit("no free sheet cell for %s" % BLOCK_PIECE)
    manifest["pieces"][BLOCK_PIECE] = {"group": "block", "sheet_cell": list(free[0])}


def collision(name, meta):
    if meta.get("group") == "block":
        return [DIAMOND]
    if meta.get("group") == "wall":
        return [WALL_COLLISION[meta["face"]]]
    if meta.get("group") == "roof":
        family = ROOF_FAMILY[meta["kind"]]  # a new kind must be given a shape
        return [ROOF_COLLISION[(meta["slope_faces"], family)]]
    return []


def fmt_points(points):
    return "PackedVector2Array(%s)" % ", ".join("%g, %g" % p for p in points)


def source_block(manifest):
    lines = ['[sub_resource type="CanvasTexture" id="%s"]' % CANVAS_ID,
             'diffuse_texture = ExtResource("%s")' % EXT_ID, "",
             '[sub_resource type="TileSetAtlasSource" id="%s"]' % SOURCE_ID,
             'texture = SubResource("%s")' % CANVAS_ID,
             "texture_region_size = Vector2i(64, 32)"]
    tw, th = manifest["tile_px"]
    ax, ay = manifest["cell_anchor_px"]
    origin = (ax - tw // 2, ay - th // 2)
    size = (tw // 64, th // 32)
    for name, meta in sorted(manifest["pieces"].items(), key=lambda kv: kv[1]["sheet_cell"][::-1]):
        c, r = meta["sheet_cell"]
        key = "%d:%d" % (c * size[0], r * size[1])
        lines.append("%s/size_in_atlas = Vector2i(%d, %d)" % (key, size[0], size[1]))
        lines.append("%s/0 = 0" % key)
        lines.append("%s/0/texture_origin = Vector2i(%d, %d)" % (key, origin[0], origin[1]))
        for i, polygon in enumerate(collision(name, meta)):
            lines.append("%s/0/physics_layer_0/polygon_%d/points = %s" % (key, i, fmt_points(polygon)))
    return "\n".join(lines) + "\n"


def patch_tileset(path, manifest, source_id):
    text = open(path, encoding="utf-8").read()
    ext = '[ext_resource type="Texture2D" path="res://Assets/tilesets/%s.png" id="%s"]' % (SHEET, EXT_ID)
    if 'id="%s"' % EXT_ID not in text:
        last_ext = list(re.finditer(r"^\[ext_resource [^\n]*\]\n", text, re.M))[-1]
        text = text[:last_ext.end()] + ext + "\n" + text[last_ext.end():]
    # Drop a previous copy of our two sub-resources, then insert before [resource].
    text = re.sub(r'\[sub_resource type="CanvasTexture" id="%s"\]\n.*?\n\n' % CANVAS_ID, "", text, flags=re.S)
    text = re.sub(r'\[sub_resource type="TileSetAtlasSource" id="%s"\]\n.*?\n\n' % SOURCE_ID, "", text,
                  flags=re.S)
    marker = text.index("\n[resource]\n")
    text = text[:marker + 1] + source_block(manifest) + "\n" + text[marker + 1:]
    line = 'sources/%d = SubResource("%s")' % (source_id, SOURCE_ID)
    text = re.sub(r'^sources/\d+ = SubResource\("%s"\)\n' % SOURCE_ID, "", text, flags=re.M)
    existing = re.search(r"^sources/%d = " % source_id, text, re.M)
    if existing:
        raise SystemExit("source id %d is already used by another atlas" % source_id)
    text = text.rstrip("\n") + "\n" + line + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True)
    parser.add_argument("--source-id", type=int, default=4)
    parser.add_argument("--tileset", default="Tiles/grassland_tileset.tres")
    args = parser.parse_args()
    manifest = json.load(open(os.path.join(ASSETS, SHEET + ".json"), encoding="utf-8"))
    add_block_piece(manifest, os.path.join(ASSETS, SHEET + ".png"))
    dest = os.path.join(args.game, "Assets", "tilesets")
    for suffix, settings in (("", COLOUR_IMPORT), ("_h", DATA_IMPORT), ("_m", DATA_IMPORT)):
        name = SHEET + suffix + ".png"
        shutil.copyfile(os.path.join(ASSETS, name), os.path.join(dest, name))
        if not os.path.isfile(os.path.join(dest, name + ".import")):
            with open(os.path.join(dest, name + ".import"), "w", encoding="utf-8", newline="\n") as h:
                h.write(settings)
    height_max = round(manifest["height_max_m"], 3)
    with open(os.path.join(dest, SHEET + "_h.meta.tres"), "w", encoding="utf-8", newline="\n") as h:
        h.write('[gd_resource type="Resource" format=3]\n\n[resource]\n'
                "metadata/height_span_px = %.1f\n"
                "metadata/height_max_m = %.3f\n"
                "metadata/height_scale_m = 65.536\n"
                "metadata/height_offset_m = 32.768\n"
                "metadata/pixels_per_meter = 32.0\n"
                "metadata/schema_version = 4\n" % (height_max * 32.0, height_max))
    with open(os.path.join(dest, SHEET + ".json"), "w", encoding="utf-8", newline="\n") as h:
        json.dump(manifest, h, indent=2)
    patch_tileset(os.path.join(args.game, args.tileset), manifest, args.source_id)
    print("HOUSETILES %d tiles -> source %d in %s" % (len(manifest["pieces"]), args.source_id, args.tileset))


main()
