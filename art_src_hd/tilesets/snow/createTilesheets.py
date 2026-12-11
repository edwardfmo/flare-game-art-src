#!/usr/bin/env python

import os, sys, glob
import shutil
from PIL import Image

tile_w = 192
tile_h = 384
tile_tall_h = tile_h * 2
tile_floor_h = int(tile_h/4)
tile_floor_offset = int(tile_h * 0.75)
tile_short_offset = int(tile_h * 0.5)
tile_floor_center_h = int(tile_h * 0.875)
tile_large_offset_step = int(tile_h * 0.125)
tile_small_object_offset = int(tile_h * 0.375)
tile_water_offset = int(tile_h * 0.625)

output_path = sys.path[0] + "/output/"

mod_path = output_path + "../../../mod_data/core/"
mod_image_path = "images/tilesets/"
mod_tilesetdef_path = "tilesetdefs/"

os.makedirs(mod_path, exist_ok=True)
os.makedirs(mod_path + mod_image_path, exist_ok=True)
os.makedirs(mod_path + mod_tilesetdef_path, exist_ok=True)

tiled_path = output_path + "../../../../tiled/tilesheets/"
os.makedirs(tiled_path, exist_ok=True)

tileset_cols = 16
# Rows 0-17 are the original snowplains layout. Rows 23-26 hold the 1-level
# cliffs and the slopes at the same rows as tileset_grassland, so a TileSet
# built against grassland's coordinates for those roles reads snow unchanged.
# Rows 18-22 stay empty for that alignment, and row 27 is reserved for the
# layered cave/mine entrances that grassland appends there.
tileset_rows = 28
# snowplains_walls.blend renders 78 frames: 26 dry, then two 26-frame water
# states. Bounding the loops to it keeps any later appended frames out.
walls_blend_frames = 78
# The water sheet follows tileset_grassland_water row for row: the low water
# ledges in rows 0-5, the straight waterfall family in row 8, the tall
# water-darkened walls in rows 10-11, the diagonal waterfall family in row 12,
# and the waterfalls' second phase in rows 13-14. Same coordinates, so the
# TileSet reuses grassland's tile data for them.
tileset_water_rows = 15
tall_water_first_frame = walls_blend_frames   # walls/0079.png onwards
tall_water_tiles = 26
tall_water_row = 10
# Flare tile ids: snow's own end at 748 across all four images, so the
# appended water tiles start at the next free block.
tall_water_tile_id = 752
waterfall_row = 8
waterfall_tile_id = tall_water_tile_id + tall_water_tiles
# The split cave/mine entrance pieces sit in atlas row 27 like grassland's,
# but snow's ids 432-447 are already taken, so they continue after 805.
exit_tile_id = 808
waterfall_legacy_tiles = 12
waterfall_diagonal_tiles = 16
waterfall_diagonal_row = 12
waterfall_phase2_tiles = 24
waterfall_phase2_diagonal_row = 13
waterfall_phase2_straight_row = 14
waterfall_base_tiles = waterfall_legacy_tiles + waterfall_diagonal_tiles
waterfall_bubble_animation_tiles = 8
waterfall_tiles = (waterfall_base_tiles + waterfall_phase2_tiles
                   + waterfall_bubble_animation_tiles)
tileset_tiled_rows = 10
tileset_tiled_water_rows = 4
tileset_tiled_structures_rows = 4
tileset_tiled_trees_rows = 4
tileset_tiled_ice_rows = 14
tileset_tiled_other_rows = 14


tile_defs = []
tile_defs_water = []
tile_defs_ice = []
tile_defs_other = []
anim_defs = {}
anim_defs_water = {}
blank_tiles = []

water_anim_frame_time = 250

# create blank sheet images. The first one is a single sheet with everything on it for Flare. The others are split for usage in Tiled.
tile_sheet_filename = mod_path + mod_image_path + "tileset_snowplains.png"
print("Writing tile sheet file: " + tile_sheet_filename)
tile_sheet = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_rows))

tile_sheet_water_filename = mod_path + mod_image_path + "tileset_snowplains_water.png"
print("Writing tile sheet file: " + tile_sheet_water_filename)
tile_sheet_water = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_water_rows))

tile_sheet_other_filename = mod_path + mod_image_path + "tileset_snowplains_other.png"
print("Writing tile sheet file: " + tile_sheet_other_filename)
# TODO correct size for sheet
tile_sheet_other = Image.new('RGBA', (tile_w * tileset_cols, tile_h * 8))

tile_sheet_ice_filename = mod_path + mod_image_path + "tileset_snowplains_ice.png"
print("Writing tile sheet file: " + tile_sheet_ice_filename)
# TODO correct size for sheet
tile_sheet_ice = Image.new('RGBA', (tile_w * tileset_cols, tile_h * 10))

tile_sheet_tiled_filename = tiled_path + "snowplains.png"
print("Writing tile sheet file: " + tile_sheet_tiled_filename)
tile_sheet_tiled = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_tiled_rows))

tile_sheet_tiled_water_filename = tiled_path + "snowplains_water.png"
print("Writing tile sheet file: " + tile_sheet_tiled_water_filename)
tile_sheet_tiled_water = Image.new('RGBA', (tile_w * tileset_cols, int(tile_h /2) * tileset_tiled_water_rows))

tile_sheet_tiled_structures_filename = tiled_path + "snowplains_structures.png"
print("Writing tile sheet file: " + tile_sheet_tiled_structures_filename)
tile_sheet_tiled_structures = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_tiled_structures_rows))

tile_sheet_tiled_trees_filename = tiled_path + "snowplains_trees.png"
print("Writing tile sheet file: " + tile_sheet_tiled_trees_filename)
tile_sheet_tiled_trees = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_tiled_trees_rows))

tile_sheet_tiled_ice_filename = tiled_path + "snowplains_ice.png"
print("Writing tile sheet file: " + tile_sheet_tiled_ice_filename)
tile_sheet_tiled_ice = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_tiled_ice_rows))

tile_sheet_tiled_other_filename = tiled_path + "snowplains_other.png"
print("Writing tile sheet file: " + tile_sheet_tiled_other_filename)
tile_sheet_tiled_other = Image.new('RGBA', (tile_w * tileset_cols, tile_h * tileset_tiled_other_rows))

tile_sheet_tiled_2x2_filename = tiled_path + "snowplains_2x2.png"
print("Writing tile sheet file: " + tile_sheet_tiled_2x2_filename)
tile_sheet_tiled_2x2 = Image.new('RGBA', ((tile_w * 2) * 4, tile_h * 4))

tile_sheet_tiled_rottentower_filename = tiled_path + "snowplains_rottentower.png"
print("Writing tile sheet file: " + tile_sheet_tiled_rottentower_filename)
rottentower_src = Image.open(output_path + "rotten_tower/0001.png")
tile_sheet_tiled_rottentower = Image.new('RGBA', (rottentower_src.width, rottentower_src.height))

# floors
tile_filenames = sorted(glob.glob(output_path + "floor/*.png"))
target_x = 0
target_y = 0

# first tile id is offset by one row (for collision tiles)
tile_id = tileset_cols

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y + tile_floor_offset))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# # stone path
tile_filenames = sorted(glob.glob(output_path + "floor_path/*.png"))
target_x = 0
target_y = tile_h
tile_id = tileset_cols * 2

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y + tile_floor_offset))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# walls
target_x = 0
target_y = tile_h * 2
tile_id = tileset_cols * 3

tile_filenames = sorted(glob.glob(output_path + "walls/*.png"))

# Frames 1-26: the 24 original shapes plus the two diagonals (frames 25-26,
# two convex corners on opposite sides of one cell), as in grassland.
for i in range(0, min(len(tile_filenames), walls_blend_frames)):
    tile = Image.open(tile_filenames[i])

    if i == 26:
        break

    tile_sheet.alpha_composite(tile, (target_x, target_y))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# containers
target_x = 0
target_y = tile_h * 5
tile_id = tileset_cols * 6

tile_filenames = sorted(glob.glob(output_path + "containers/*.png"))

for i in range(0, 4):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y + tile_short_offset))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# # objects (camp)
target_x = tile_w * 4
target_y = tile_h * 5
tile_id = (tileset_cols * 6) + 4

tile_filenames = sorted(glob.glob(output_path + "objects/*.png"))

for i in range(0, len(tile_filenames)):
    if i == 4 or i == 6:
        continue
    elif i >= 8:
        break

    tile = Image.open(tile_filenames[i])

    # empty stump and stump with axe are placed further down
    if i == 5:
        target_x = tile_w * 8
        target_y = tile_h * 7
        tile_id = (tileset_cols * 8) + 8
    elif i == 7:
        target_x = tile_w * 9
        target_y = tile_h * 7
        tile_id = (tileset_cols * 8) + 9

    tile_sheet.alpha_composite(tile, (target_x, target_y + tile_short_offset))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# tent
# Columns 8-9 of this row now hold the two diagonal walls, so the tent starts
# at column 10, as in grassland.
target_x = tile_w * 10
target_y = tile_h * 3
tile_id = (tileset_cols * 4) + 10

tall_slices = 3
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "tent/*.png"))

for i in range(0, len(tile_filenames)):

    if i == 0:
        # facing north/south
        corner_slice = 0
    elif i == 1:
        # facing west/east
        corner_slice = 1
    else:
        continue

    tile = Image.open(tile_filenames[i])
    top_pad = tile_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop((j * tall_slice_w, 0, (j * tall_slice_w) + tall_slice_w, tile_h - slice_offset_y))

        tile_sheet.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))
        tile_sheet_tiled.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# TODO!
# # trunk
# target_x = tile_w * 12
# target_y = tile_h * 3
# tile_id = (tileset_cols * 4) + 12
#
# tile_filenames = sorted(glob.glob(output_path + "trunk/*.png"))
#
# for i in range(0, len(tile_filenames)):
#     tile = Image.open(tile_filenames[i])
#
#     tile_sheet.alpha_composite(tile, (target_x, target_y + tile_short_offset))
#     tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_short_offset))
#
#     if tile_id not in blank_tiles:
#         tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))
#
#     tile_id += 1
#     target_x += tile_w
#     if target_x >= (tile_w * tileset_cols):
#         target_x = 0
#         target_y += tile_h
#
# exit markers
target_x = tile_w * 12
target_y = tile_h * 4
tile_id = (tileset_cols * 5) + 12

tile_filenames = sorted(glob.glob(output_path + "exit_markers/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y + tile_floor_offset))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# fence
target_x = tile_w * 8
target_y = tile_h * 5
tile_id = (tileset_cols * 6) + 8

tall_slices = 3
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "fence/*.png"))

for i in range(0, len(tile_filenames)):

    # note: this is slightly different than the other "tall" tiles, in that the output render isn't centered on the tile.
    # slice_offset is used to account for that
    if i == 0 or i == 2:
        # facing north/south
        corner_slice = 0
        slice_offset = tall_slice_w
    elif i == 1 or i == 3:
        # facing west/east
        corner_slice = 1
        slice_offset = 0
    else:
        continue

    tile = Image.open(tile_filenames[i])
    top_pad = tile_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop(((j * tall_slice_w) + slice_offset, 0, (j * tall_slice_w) + tall_slice_w + slice_offset, tile_h - slice_offset_y))

        tile_sheet.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))
        tile_sheet_tiled.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# plants
target_x = 0
target_y = tile_h * 6
tile_id = tileset_cols * 7

tile_filenames = sorted(glob.glob(output_path + "plants/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y + tile_short_offset))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# rocks
target_x = 0
target_y = tile_h * 7
tile_id = tileset_cols * 8

tile_filenames = sorted(glob.glob(output_path + "rocks/*.png"))

for i in range(0, len(tile_filenames)):
    # some of these rocks go in the "other" tileset
    if i == 8:
        break

    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# props
target_x = tile_w * 10
target_y = tile_h * 7
tile_id = (tileset_cols * 8) + 10

tile_filenames = sorted(glob.glob(output_path + "props/*.png"))

for i in range(0, len(tile_filenames)):
    # alternate signposts go in "other" tileset
    if i == 2 or i == 3:
        continue

    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y))
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h



# water walls
# Laid out exactly as tileset_grassland_water: the blend renders 26-tile groups
# (markers at frames 27/53), but the splits stay at 24/48 because that is the
# layout the game's TileSet coordinates were built against for grassland, and
# keeping it identical lets the snow atlas reuse them. Those splits pair frames
# two apart across the water states, so no Flare animation is emitted for these
# tiles (as in grassland, whose map supplies the water under them instead).
target_x = 0
target_y = 0
tile_id = tileset_cols * 9

tile_filenames = sorted(glob.glob(output_path + "walls/*.png"))

for i in range(0, min(len(tile_filenames), walls_blend_frames)):
    tile = Image.open(tile_filenames[i])

    if i < 24:
        continue

    if i < 48:
        tiled_tile = tile.crop((0, int(tile_h / 2), tile_w, tile_h))
        tiled_target_y = int(target_y / 2)
        tile_sheet_tiled_water.alpha_composite(tiled_tile, (target_x, tiled_target_y))

        if tile_id not in blank_tiles:
            tile_defs_water.append((tile_id, target_x, target_y + tile_short_offset, tile_w, tile_short_offset, int(tile_w/2), tile_water_offset - tile_short_offset))
    else:
        if i == 48:
            target_x = 0
            target_y = tile_h * 4
            tile_id = tileset_cols * 9

    tile_sheet_water.alpha_composite(tile, (target_x, target_y))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# boat
target_x = tile_w * 8
target_y = tile_h
tile_id = (tileset_cols * 10) + 8
tiled_y_offset = 0

tall_slices = 4
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "boat/*.png"))

for i in range(0, len(tile_filenames)):

    if i == 0:
        # facing west/east
        corner_slice = 2
    elif i == 1:
        # facing north/south
        corner_slice = 0
    else:
        continue

    tile = Image.open(tile_filenames[i])
    top_pad = tile_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop((j * tall_slice_w, 0, (j * tall_slice_w) + tall_slice_w, tile_h - slice_offset_y))

        tile_sheet_water.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        tile_sheet_tiled_water.alpha_composite(tile_cropped, (target_x + slice_offset_x, tiled_y_offset + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs_water.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_water_offset))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# water
target_x = 0
target_y = tile_h * 2
tile_id = tileset_cols * 11

tile_filenames = sorted(glob.glob(output_path + "water/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    if i < 16:
        tiled_target_y = int(target_y / 2)
        tile_sheet_tiled_water.alpha_composite(tile, (target_x, tiled_target_y + tile_floor_h))

        if tile_id not in blank_tiles:
            tile_defs_water.append((tile_id, target_x, target_y + tile_floor_offset, tile_w, tile_h - tile_floor_offset, int(tile_w/2), tile_water_offset - tile_floor_offset))

        anim_defs_water[tile_id] = [(target_x, target_y + tile_floor_offset, water_anim_frame_time)]
    else:
        if i == 16:
            target_x = 0
            target_y = tile_h * 6
            tile_id = tileset_cols * 11

        if tile_id in anim_defs_water:
            anim_defs_water[tile_id].append((target_x, target_y + tile_floor_offset, water_anim_frame_time))

    tile_sheet_water.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# bridge
target_x = 0
target_y = tile_h * 3
tile_id = tileset_cols * 12

tile_filenames = sorted(glob.glob(output_path + "water_bridge/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    if i < 16:
        tiled_tile = tile.crop((0, int(tile_h / 2), tile_w, tile_h))
        tiled_target_y = int(target_y / 2)
        tile_sheet_tiled_water.alpha_composite(tiled_tile, (target_x, tiled_target_y))


        if tile_id not in blank_tiles:
            tile_defs_water.append((tile_id, target_x, target_y + tile_short_offset, tile_w, tile_short_offset, int(tile_w/2), tile_water_offset - tile_short_offset))

        anim_defs_water[tile_id] = [(target_x, target_y + tile_short_offset, water_anim_frame_time)]
    else:
        if i == 16:
            target_x = 0
            target_y = tile_h * 7
            tile_id = tileset_cols * 12

        if tile_id in anim_defs_water:
            anim_defs_water[tile_id].append((target_x, target_y + tile_short_offset, water_anim_frame_time))

    tile_sheet_water.alpha_composite(tile, (target_x, target_y))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# cabin
target_x = 0
target_y = tile_h * 8
tile_id = tileset_cols * 13
tiled_y_offset = tile_h * 8

tall_slices = 5
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "cabin/*.png"))

for i in range(0, len(tile_filenames)):

    if i == 0:
        # facing north/south
        corner_slice = 1
    elif i == 1:
        # facing west/east
        corner_slice = 2
    else:
        continue

    tile = Image.open(tile_filenames[i])
    top_pad = tile_tall_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop((j * tall_slice_w, 0, (j * tall_slice_w) + tall_slice_w, tile_tall_h - slice_offset_y))

        tile_sheet.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        tile_sheet_tiled_structures.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y - tiled_y_offset + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs.append((tile_id, target_x, target_y, tile_w, tile_tall_h, int(tile_w/2), tile_h + tile_floor_center_h))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_tall_h

# broken_tower
target_x = tile_w * 8
target_y = tile_h * 8
tile_id = (tileset_cols * 13) + 8
tiled_y_offset = tile_h * 8

tall_slices = 8
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "broken_tower/*.png"))

for i in range(0, len(tile_filenames)):

    corner_slice = 3

    tile = Image.open(tile_filenames[i])
    top_pad = tile_tall_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop((j * tall_slice_w, 0, (j * tall_slice_w) + tall_slice_w, tile_tall_h - slice_offset_y))

        tile_sheet.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        tile_sheet_tiled_structures.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y - tiled_y_offset + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs.append((tile_id, target_x, target_y, tile_w, tile_tall_h, int(tile_w/2), int(tile_tall_h - (tile_floor_h/2))))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# cave/mine exits
target_x = 0
target_y = tile_h * 10
tile_id = tileset_cols * 14
tiled_y_offset = tile_h * 7

tall_slices = 3
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "cave_exits/*.png"))

for i in range(0, len(tile_filenames)):

    if i == 0 or i == 2:
        # facing west
        corner_slice = 0
    elif i == 1 or i == 3:
        # facing north
        corner_slice = 1
    else:
        continue

    tile = Image.open(tile_filenames[i])
    top_pad = tile_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop((j * tall_slice_w, 0, (j * tall_slice_w) + tall_slice_w, tile_h - slice_offset_y))

        tile_sheet.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        tile_sheet_tiled_structures.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y - tiled_y_offset + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# temple entrance
target_x = tile_w * 8
target_y = tile_h * 10
tile_id = (tileset_cols * 14) + 8
tiled_y_offset = tile_h * 7

tall_slices = 8
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "temple_entrance/*.png"))

for i in range(0, len(tile_filenames)):

    corner_slice = 3

    tile = Image.open(tile_filenames[i])
    top_pad = tile_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop((j * tall_slice_w, 0, (j * tall_slice_w) + tall_slice_w, tile_h - slice_offset_y))

        tile_sheet.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        tile_sheet_tiled_structures.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y - tiled_y_offset + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# # gum tree
# target_x = 0
# target_y = tile_h * 12
# tile_id = tileset_cols * 15
# tiled_y_offset = tile_h * 11
#
# tile_filenames = sorted(glob.glob(output_path + "tree_gum/*.png"))
#
# for i in range(0, len(tile_filenames)):
#     tile = Image.open(tile_filenames[i])
#
#     tile_sheet.alpha_composite(tile, (target_x, target_y))
#
#     tile_sheet_tiled_trees.alpha_composite(tile, (target_x, target_y - tiled_y_offset))
#
#     if tile_id not in blank_tiles:
#         tile_defs.append((tile_id, target_x, target_y, tile_w*2, tile_h, tile_w, tile_floor_center_h))
#
#     tile_id += 1
#     target_x += tile_w * 2
#     if target_x >= (tile_w * tileset_cols):
#         target_x = 0
#         target_y += tile_h
#
# dead trees
target_x = tile_w * 8
target_y = tile_h * 11
tile_id = (tileset_cols * 15) + 4
tiled_y_offset = tile_h * 11

tile_filenames = sorted(glob.glob(output_path + "tree_dead/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y))

    tile_sheet_tiled_trees.alpha_composite(tile, (target_x, target_y - tiled_y_offset))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w*2, tile_h*2, tile_w, tile_floor_center_h + tile_h))

    tile_id += 1
    target_x += tile_w * 2
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h


# # deciduous and coniferous trees 
# target_x = 0
# target_y = tile_h * 13
# tile_id = (tileset_cols * 15) + 8
# tiled_y_offset = tile_h * 11
#
# tile_filenames = sorted(glob.glob(output_path + "tree_two/*.png"))
#
# for i in range(0, len(tile_filenames)):
#     tile = Image.open(tile_filenames[i])
#
#     tile_sheet.alpha_composite(tile, (target_x, target_y))
#
#     tile_sheet_tiled_trees.alpha_composite(tile, (target_x, target_y - tiled_y_offset))
#
#     if tile_id not in blank_tiles:
#         tile_defs.append((tile_id, target_x, target_y, tile_w*2, tile_h*2, tile_w, tile_floor_center_h + tile_h))
#
#     tile_id += 1
#     target_x += tile_w * 2
#     if target_x >= (tile_w * tileset_cols):
#         target_x = 0
#         target_y += tile_h

# 2x2 (teleporter circle)
target_x = 0
target_y = tile_h * 15
tile_id = 264
anim_id = 265
anim_defs[anim_id] = []

tile_filenames = sorted(glob.glob(output_path + "../../teleport/output/*.png"))

# create the background for 2x2 tiles
tile_floor = Image.open(output_path + "floor/0001.png")
tile_floor_2x2 = Image.new('RGBA', (tile_w * 2, tile_h * 2))
tile_floor_2x2_offsets = [ (int(tile_w/2), 0), (0, int(tile_floor_h/2)), (tile_w, int(tile_floor_h/2)), (int(tile_w/2), tile_floor_h) ]
for tile_offset in tile_floor_2x2_offsets:
    tile_floor_2x2.alpha_composite(tile_floor, (tile_offset[0], tile_offset[1]))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    for tile_offset in tile_floor_2x2_offsets:
        tile_sheet.alpha_composite(tile_floor, (target_x + tile_offset[0], target_y + tile_offset[1]))
    tile_sheet.alpha_composite(tile, (target_x, target_y))

    if i < 2:
        for tile_offset in tile_floor_2x2_offsets:
            tile_sheet_tiled_2x2.alpha_composite(tile_floor, (target_x + tile_offset[0], tile_offset[1]))
        tile_sheet_tiled_2x2.alpha_composite(tile, (target_x, 0))

        if tile_id not in blank_tiles:
            tile_defs.append((tile_id, target_x, target_y, tile_w*2, tile_floor_h*2, int(tile_w/2), tile_floor_h))

    if i > 0:
        anim_defs[anim_id].append((target_x, target_y, 66))

    tile_id += 1
    target_x += (tile_w * 2)
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h


# rotten tower
target_x = tile_w * 10
target_y = tile_h * 15
tile_id = 744

tower_tex_size = 1074
tower_w = 960
tower_h = 1056
tower_offset_x = int((tower_tex_size - tower_w)/2)

tile_filenames = sorted(glob.glob(output_path + "rotten_tower/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y))

    tile_sheet_tiled_rottentower.alpha_composite(tile, (0, 0))

    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x + tower_offset_x, target_y, tower_w, tower_h, int(tower_w * 0), int(tower_h * (300/352)) ))

    tile_id += 1
    target_x += tower_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tower_h



######
## SNOWPLAINS ICE
######

tile_id_ice = 296

# floors
tile_filenames = sorted(glob.glob(output_path + "ice_floor/*.png"))
target_x = 0
target_y = tile_h * 3

# first tile id is offset by one row (for collision tiles)
tile_id = tile_id_ice + (tileset_cols * 3)

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_ice.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    tile_sheet_tiled_ice.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    if tile_id not in blank_tiles:
        tile_defs_ice.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_water_offset))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# floors edges
tile_filenames = sorted(glob.glob(output_path + "ice_floor_edges/*.png"))
target_x = 0
target_y = tile_h * 5

# first tile id is offset by one row (for collision tiles)
tile_id = tile_id_ice + (tileset_cols * 5)

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_ice.alpha_composite(tile, (target_x, target_y))
    tile_sheet_tiled_ice.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs_ice.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_water_offset))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# walls
tile_filenames = sorted(glob.glob(output_path + "ice_walls/*.png"))
target_x = 0
target_y = tile_h * 8

# first tile id is offset by one row (for collision tiles)
tile_id = tile_id_ice + (tileset_cols * 8)

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_ice.alpha_composite(tile, (target_x, target_y))
    tile_sheet_tiled_ice.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs_ice.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_water_offset))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h




######
## SNOWPLAINS OTHER
######

tile_id_others = 520

# containers
target_x = 0
target_y = 0
tile_id = tile_id_others

tile_filenames = sorted(glob.glob(output_path + "containers/*.png"))

for i in range(4, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# fence
target_x = tile_w * 4
target_y = 0
tile_id = tile_id_others + 4

tall_slices = 3
tall_slice_w = int(tile_w/2)

tile_filenames = sorted(glob.glob(output_path + "fence2/*.png"))

for i in range(0, len(tile_filenames)):

    # note: this is slightly different than the other "tall" tiles, in that the output render isn't centered on the tile.
    # slice_offset is used to account for that
    if i == 0 or i == 2:
        # facing north/south
        corner_slice = 0
        slice_offset = tall_slice_w
    elif i == 1 or i == 3:
        # facing west/east
        corner_slice = 1
        slice_offset = 0
    else:
        continue

    tile = Image.open(tile_filenames[i])
    top_pad = tile_h - tile.size[1]

    for j in range(0, tall_slices):
        # left or right
        slice_col = j % 2

        if j == corner_slice:
            slice_offset_x = 0
            slice_offset_y = 0
        elif j > corner_slice:
            slice_offset_x = tall_slice_w
            slice_offset_y = abs(j - corner_slice - 1) * tile_large_offset_step
        else:
            slice_offset_x = 0
            slice_offset_y = abs(j - corner_slice) * tile_large_offset_step

        tile_cropped = tile.crop(((j * tall_slice_w) + slice_offset, 0, (j * tall_slice_w) + tall_slice_w + slice_offset, tile_h - slice_offset_y))

        tile_sheet_other.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        tile_sheet_tiled_other.alpha_composite(tile_cropped, (target_x + slice_offset_x, target_y + slice_offset_y + top_pad))

        if j < corner_slice or j >= corner_slice + 1:
            if tile_id not in blank_tiles:
                tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

            # whole tile complete, increment to next tile
            tile_id += 1
            target_x += tile_w
            if target_x >= (tile_w * tileset_cols):
                target_x = 0
                target_y += tile_h

# props (alternate signposts)
target_x = 0
target_y = tile_h
tile_id = tile_id_others + tileset_cols

tile_filenames = sorted(glob.glob(output_path + "props/*.png"))

for i in range(2, 4):
    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# objects (camp)
# stump with anvil (alt)
target_x = tile_w * 3
target_y = tile_h
tile_id = tile_id_others + tileset_cols + 3

tile_filenames = sorted(glob.glob(output_path + "objects/*.png"))

for i in range(0, len(tile_filenames)):
    if i <= 3 or i == 5 or i == 7:
        continue

    if i == 6:
        # stump
        target_x = tile_w * 15
        target_y = 0
        tile_id = tile_id_others + 15
    elif i == 8:
        # stump with axe
        target_x = tile_w * 2
        target_y = tile_h
        tile_id = tile_id_others + tileset_cols + 2
    elif i == 9:
        # snowman
        target_x = tile_w * 12
        target_y = 0
        tile_id = tile_id_others + 12
    elif i == 12:
        # cart
        target_x = tile_w * 4
        target_y = tile_h
        tile_id = tile_id_others + tileset_cols + 4

    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y + tile_short_offset))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h


# guard_tower
target_x = tile_w * 8
target_y = tile_h
tile_id = tile_id_others + tileset_cols + 8

tile_filenames = sorted(glob.glob(output_path + "guard_tower/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))
        tile_defs_other.append((tile_id+1, target_x+tile_w, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 2
    target_x += tile_w * 2
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# rocks (ice)
target_x = 0
target_y = tile_h * 2
tile_id = tileset_cols * 8
tile_id = tile_id_others + (tileset_cols * 2)

tile_filenames = sorted(glob.glob(output_path + "rocks2/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# rocks
target_x = tile_w * 8
target_y = tile_h * 2
tile_id = tileset_cols * 8
tile_id = tile_id_others + (tileset_cols * 2) + 8

tile_filenames = sorted(glob.glob(output_path + "rocks/*.png"))

for i in range(8, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# grass floors
tile_filenames = sorted(glob.glob(output_path + "floor_grass/*.png"))
target_x = 0
target_y = tile_h * 3
tile_id = tile_id_others + (tileset_cols * 3)

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# floors fringe
tile_filenames = sorted(glob.glob(output_path + "floor_fringe/*.png"))
target_x = 0
target_y = tile_h * 4
tile_id = tile_id_others + (tileset_cols * 4)

for i in range(0, len(tile_filenames)):
    if i == 4:
        tile_id = tile_id_others + (tileset_cols * 4) + 12
        target_x = tile_w * 12

    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    if i < 4:
        tile_sheet_other.alpha_composite(tile, (target_x + (tile_w * 4), target_y + tile_floor_offset))
        tile_sheet_other.alpha_composite(tile, (target_x + (tile_w * 8), target_y + tile_floor_offset))

        tile_sheet_tiled_other.alpha_composite(tile, (target_x + (tile_w * 4), target_y + tile_floor_offset))
        tile_sheet_tiled_other.alpha_composite(tile, (target_x + (tile_w * 8), target_y + tile_floor_offset))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))
        if i < 4:
            tile_defs_other.append((tile_id + 4, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))
            tile_defs_other.append((tile_id + 8, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# floors (grass) fringe
tile_filenames = sorted(glob.glob(output_path + "floor_grass_fringe/*.png"))
target_x = tile_w * 4
target_y = tile_h * 5
tile_id = tile_id_others + (tileset_cols * 5) + 4

for i in range(0, len(tile_filenames)):
    if i == 4:
        tile_id = tile_id_others + (tileset_cols * 6)
        target_x = 0
        target_y = tile_h * 6

    tile = Image.open(tile_filenames[i])

    tile_sheet_other.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    tile_sheet_tiled_other.alpha_composite(tile, (target_x, target_y + tile_floor_offset))

    if i < 4:
        tile_sheet_other.alpha_composite(tile, (target_x + (tile_w * 4), target_y + tile_floor_offset))
        tile_sheet_other.alpha_composite(tile, (target_x + (tile_w * 8), target_y + tile_floor_offset))

        tile_sheet_tiled_other.alpha_composite(tile, (target_x + (tile_w * 4), target_y + tile_floor_offset))
        tile_sheet_tiled_other.alpha_composite(tile, (target_x + (tile_w * 8), target_y + tile_floor_offset))

    if tile_id not in blank_tiles:
        tile_defs_other.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))
        if i < 4:
            tile_defs_other.append((tile_id + 4, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))
            tile_defs_other.append((tile_id + 8, target_x, target_y, tile_w, tile_h, int(tile_w/2), tile_floor_center_h))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# boss chest
target_x = 0
target_y = tile_h * 17
tile_id = 745

tile_filenames = sorted(glob.glob(output_path + "../../common/output/boss_chest/*.png"))

for i in range(0, len(tile_filenames)):
    if tile_id not in blank_tiles:
        tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h, int(tile_w/2), int(tile_floor_center_h)))

        tile = Image.open(tile_filenames[i])

        tile_sheet.alpha_composite(tile, (target_x, target_y + tile_short_offset))
        # TODO separate tilesheet for boss chest
        # tile_sheet_tiled.alpha_composite(tile, (target_x, target_y))

    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h



# walls, no water variant (1-level cliffs)
# snowplains_walls_no_water.blend renders 26-tile groups like
# snowplains_walls.blend; its water-group frames 27-52 are the waterline pieces
# with the water plane deleted and dry rock, i.e. cliffs one level high.
# These are composited onto the sheets only; no tilesetdef entries are emitted.
target_x = 0
target_y = 0
tiled_y_offset = tile_h * 8
sheet_y_offset = tile_h * 23

tile_filenames = sorted(glob.glob(output_path + "walls_no_water/*.png"))

for i in range(0, len(tile_filenames)):
    if i < 26:
        continue
    # Frames 53-78 are the second water animation state. These tiles carry no
    # water, so that state is a byte-for-byte duplicate of the first and is not
    # rendered or composited; its sheet region is left empty so tile ids either
    # side of it keep their positions.
    if i >= 52:
        break

    tile = Image.open(tile_filenames[i])
    tile_sheet_tiled.alpha_composite(tile, (target_x, target_y + tiled_y_offset))
    tile_sheet.alpha_composite(tile, (target_x, target_y + sheet_y_offset))

    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# slopes
# The slope renders are two tiles wide, so these sit 8 per row.
target_x = 0
target_y = tile_h * 25

tile_filenames = sorted(glob.glob(output_path + "walls_slopes/*.png"))

for i in range(0, len(tile_filenames)):
    tile = Image.open(tile_filenames[i])

    tile_sheet.alpha_composite(tile, (target_x, target_y))

    target_x += tile_w * 2
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h


# Layered cave/mine entrances. One appended row contains four shared top
# pieces, eight cave/mine-specific middle pieces, and four shared bottom
# pieces. Top and bottom are authored as true world-space left/right meshes;
# the middle keeps the legacy three-strip packing used by the original exits.
exit_row = 27
target_x = 0
target_y = tile_h * exit_row
tile_id = exit_tile_id
exit_filenames = sorted(glob.glob(output_path + "exit_parts/*.png"))
if len(exit_filenames) < 12:
    raise SystemExit(
        "snowplains atlas is missing split entrance frames: expected 12 in %s, got %d"
        % (output_path + "exit_parts", len(exit_filenames))
    )


def exit_border_crop(tile, left_hd, top_hd):
    left = int(round(left_hd * tile_w / 192.0))
    top = int(round(top_hd * tile_h / 384.0))
    return tile.crop((left, top, left + tile_w, top + tile_h))


# exit_parts.py projects the wide capture's world origin to (201, 360) at HD.
# The two cell centers are x=153/249, y=360 +/- 24. Top frames rise by
# 192 px and use a 96 px atlas anchor; bottom frames use a 336 px anchor.
top_border_crops = ((57, 96), (153, 48), (57, 48), (153, 96))
bottom_border_crops = ((57, 48), (153, 0), (57, 0), (153, 48))

# Shared top: source frames 1-4.
for index, crop_origin in enumerate(top_border_crops):
    tile = exit_border_crop(Image.open(exit_filenames[index]), *crop_origin)
    tile_sheet.alpha_composite(tile, (target_x, target_y))
    tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h,
                      int(tile_w / 2), tile_floor_center_h))
    tile_id += 1
    target_x += tile_w

# Cave/mine middles: source frames 5-8, two atlas pieces per direction.
tall_slices = 3
tall_slice_w = int(tile_w / 2)
for source_index in range(4, 8):
    corner_slice = 0 if source_index in (4, 6) else 1
    tile = Image.open(exit_filenames[source_index])
    top_pad = tile_h - tile.size[1]
    for strip in range(tall_slices):
        if strip == corner_slice:
            offset_x = 0
            offset_y = 0
        elif strip > corner_slice:
            offset_x = tall_slice_w
            offset_y = abs(strip - corner_slice - 1) * tile_large_offset_step
        else:
            offset_x = 0
            offset_y = abs(strip - corner_slice) * tile_large_offset_step
        cropped = tile.crop((strip * tall_slice_w, 0,
                             (strip + 1) * tall_slice_w,
                             tile_h - offset_y))
        tile_sheet.alpha_composite(
            cropped, (target_x + offset_x, target_y + offset_y + top_pad))
        if strip < corner_slice or strip >= corner_slice + 1:
            tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h,
                              int(tile_w / 2), tile_floor_center_h))
            tile_id += 1
            target_x += tile_w

# Shared notched bottom: source frames 9-12.
for index, crop_origin in enumerate(bottom_border_crops):
    tile = exit_border_crop(Image.open(exit_filenames[8 + index]), *crop_origin)
    tile_sheet.alpha_composite(tile, (target_x, target_y))
    tile_defs.append((tile_id, target_x, target_y, tile_w, tile_h,
                      int(tile_w / 2), tile_floor_center_h))
    tile_id += 1
    target_x += tile_w


# save the tilesheet files
tile_sheet.save(tile_sheet_filename)
# tall water-darkened walls - appended rows, rendered separately by
# tools/tall_water_frames.py as walls/0079..0104.png so that adding them does
# not re-render the 78 frames the blend already produces. They carry no water
# surface of their own, so unlike the low ledges there is nothing to animate
# and they need only one state.
available_wall_frames = {
    os.path.basename(filename) for filename in glob.glob(output_path + "walls/*.png")
}
tall_water_filenames = [
    output_path + "walls/%04d.png" % frame
    for frame in range(tall_water_first_frame + 1,
                       tall_water_first_frame + tall_water_tiles + 1)
]
missing_tall_water_frames = [
    os.path.basename(filename)
    for filename in tall_water_filenames
    if os.path.basename(filename) not in available_wall_frames
]
if missing_tall_water_frames:
    raise SystemExit(
        "snowplains water atlas is missing required tall-water frames: %s. "
        "Run tools/tall_water_frames.py (normally via build_tileset_payload.py) "
        "before assembling the atlas."
        % ", ".join(missing_tall_water_frames)
    )
target_x = 0
target_y = tile_h * tall_water_row
tile_id = tall_water_tile_id
for k in range(tall_water_tiles):
    tile = Image.open(tall_water_filenames[k])
    tile_sheet_water.alpha_composite(tile, (target_x, target_y))
    tile_defs_water.append((tile_id, target_x, target_y, tile_w, tile_h,
                            int(tile_w / 2), tile_floor_center_h))
    tile_id += 1
    target_x += tile_w
    if target_x >= (tile_w * tileset_cols):
        target_x = 0
        target_y += tile_h

# Dedicated full-height waterfall renders. The original 12 tiles stay in row 8
# for compatibility; the four diagonal modules in four directions stay in row
# 12. Phase two starts on the next row: the 16 diagonal tiles occupy row 13 and
# the eight straight tiles occupy row 14. The bubble phases reuse the empty
# right side of legacy row 8 and row 14. Keeping these separate from
# water/*.png avoids extending the original 32-frame floor-water loop.
tile_filenames = sorted(glob.glob(output_path + "waterfall/*.png"))
if len(tile_filenames) >= waterfall_tiles:
    tile_id = waterfall_tile_id
    for k in range(waterfall_base_tiles):
        if k < waterfall_legacy_tiles:
            target_x = k * tile_w
            target_y = tile_h * waterfall_row
        else:
            diagonal_index = k - waterfall_legacy_tiles
            target_x = (diagonal_index % tileset_cols) * tile_w
            target_y = tile_h * (
                waterfall_diagonal_row + diagonal_index // tileset_cols
            )
        tile = Image.open(tile_filenames[k])
        tile_sheet_water.alpha_composite(tile, (target_x, target_y))
        anchor_y = (
            tile_floor_center_h
            if 8 <= k < waterfall_legacy_tiles
            else tile_water_offset
        )
        tile_defs_water.append((tile_id, target_x, target_y, tile_w, tile_h,
                                int(tile_w / 2), anchor_y))
        tile_id += 1

    # Renderer frames 29-36 are the straight top/repeat phase, followed by the
    # 16 diagonal phase frames. Put the diagonals directly beneath their phase
    # one row so Godot can address them with a simple animation separation.
    phase2_start = waterfall_base_tiles
    straight_phase2 = tile_filenames[phase2_start:phase2_start + 8]
    diagonal_phase2 = tile_filenames[phase2_start + 8:phase2_start + 24]
    bubble_phase2 = tile_filenames[phase2_start + 24:phase2_start + 28]
    bubble_phase3 = tile_filenames[phase2_start + 28:phase2_start + 32]
    for k, tile_filename in enumerate(diagonal_phase2):
        target_x = k * tile_w
        target_y = tile_h * waterfall_phase2_diagonal_row
        tile_sheet_water.alpha_composite(Image.open(tile_filename),
                                         (target_x, target_y))
    for k, tile_filename in enumerate(straight_phase2):
        target_x = k * tile_w
        target_y = tile_h * waterfall_phase2_straight_row
        tile_sheet_water.alpha_composite(Image.open(tile_filename),
                                         (target_x, target_y))
    for k, tile_filename in enumerate(bubble_phase2):
        target_x = (12 + k) * tile_w
        target_y = tile_h * waterfall_row
        tile_sheet_water.alpha_composite(Image.open(tile_filename),
                                         (target_x, target_y))
    for k, tile_filename in enumerate(bubble_phase3):
        target_x = (8 + k) * tile_w
        target_y = tile_h * waterfall_phase2_straight_row
        tile_sheet_water.alpha_composite(Image.open(tile_filename),
                                         (target_x, target_y))

    # The six water-carrying modules use two frames.
    for k in range(8):
        base_id = waterfall_tile_id + k
        base_x = k * tile_w
        base_y = tile_h * waterfall_row + tile_water_offset
        phase_x = k * tile_w
        phase_y = tile_h * waterfall_phase2_straight_row + tile_water_offset
        anim_defs_water[base_id] = [
            (base_x, base_y, water_anim_frame_time),
            (phase_x, phase_y, water_anim_frame_time),
        ]
    # Foam uses three position-animated phases. The atlas layout mirrors the
    # Godot TileSet's two-column animation grid: base, same-row phase two, then
    # phase three beneath the base.
    for k in range(4):
        base_id = waterfall_tile_id + 8 + k
        base_x = (8 + k) * tile_w
        base_y = tile_h * waterfall_row + tile_floor_center_h
        phase2_x = (12 + k) * tile_w
        phase2_y = base_y
        phase3_x = (8 + k) * tile_w
        phase3_y = (tile_h * waterfall_phase2_straight_row
                    + tile_floor_center_h)
        anim_defs_water[base_id] = [
            (base_x, base_y, water_anim_frame_time),
            (phase2_x, phase2_y, water_anim_frame_time),
            (phase3_x, phase3_y, water_anim_frame_time),
        ]
    for k in range(waterfall_diagonal_tiles):
        base_id = waterfall_tile_id + waterfall_legacy_tiles + k
        base_x = k * tile_w
        base_y = tile_h * waterfall_diagonal_row + tile_water_offset
        phase_x = k * tile_w
        phase_y = tile_h * waterfall_phase2_diagonal_row + tile_water_offset
        anim_defs_water[base_id] = [
            (base_x, base_y, water_anim_frame_time),
            (phase_x, phase_y, water_anim_frame_time),
        ]

tile_sheet_water.save(tile_sheet_water_filename)
tile_sheet_other.save(tile_sheet_other_filename)
tile_sheet_ice.save(tile_sheet_ice_filename)

tile_sheet_tiled.save(tile_sheet_tiled_filename)
tile_sheet_tiled_water.save(tile_sheet_tiled_water_filename)
tile_sheet_tiled_structures.save(tile_sheet_tiled_structures_filename)
tile_sheet_tiled_trees.save(tile_sheet_tiled_trees_filename)
tile_sheet_tiled_ice.save(tile_sheet_tiled_ice_filename)
tile_sheet_tiled_other.save(tile_sheet_tiled_other_filename)
tile_sheet_tiled_2x2.save(tile_sheet_tiled_2x2_filename)
tile_sheet_tiled_rottentower.save(tile_sheet_tiled_rottentower_filename)

# tilesetdef
tile_count = tileset_cols * tileset_rows
target_x = 0
target_y = 0

tile_defs.sort(key=lambda x:x[0])

tileset_images = [
    ('tileset_snowplains.png', tile_defs, anim_defs),
    ('tileset_snowplains_water.png', tile_defs_water, anim_defs_water),
    ('tileset_snowplains_ice.png', tile_defs_ice, None),
    ('tileset_snowplains_other.png', tile_defs_other, None),
]

tileset_def_filename = mod_path + 'tilesetdefs/tileset_snowplains.txt'
print('Writing tileset defintion file: ' + tileset_def_filename)
f = open(tileset_def_filename, 'w')
for img in tileset_images:
    f.write('[tileset]\n')
    f.write('img=' + mod_image_path + img[0] + '\n\n')
    for tile in img[1]:
        f.write('tile=' + str(tile[0]) + ',')
        f.write(str(tile[1]) + ',' + str(tile[2]) + ',')
        f.write(str(tile[3]) + ',' + str(tile[4]) + ',')
        f.write(str(tile[5]) + ',' + str(tile[6]) + '\n')
    if img[2]:
        for key, val in img[2].items():
            f.write('animation=' + str(key) + ';')
            for frame in val:
                f.write(str(frame[0]) + ',' + str(frame[1]) + ',' + str(frame[2]) + 'ms;')
            f.write('\n')
    f.write('\n')

f.close()

flare_mod_path = "../../../mods/hd-flare-game/"
print("Copying to: " + flare_mod_path)
shutil.copytree(mod_path + mod_image_path, flare_mod_path + mod_image_path, dirs_exist_ok=True)
shutil.copytree(mod_path + mod_tilesetdef_path, flare_mod_path + mod_tilesetdef_path, dirs_exist_ok=True)
