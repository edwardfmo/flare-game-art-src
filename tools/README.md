# Art export tools

Render colour sprite sheets and matching `_h` height/normal payloads for every
character and tileset in this repository.

Requirements: `blender` on `PATH` (override with `$BLENDER`). Nothing else —
Blender bundles the numpy and PIL these use. No network access needed.

Developed against **Blender 5.1.2**. The compositor API changed substantially in
5.x (`scene.node_tree` → `scene.compositing_node_group`, File Output nodes only
write multilayer EXR and silently produce nothing), so older Blender will need
`payload_capture.py` and `character_capture.py` adjusting.

---

## Quick start

```bash
python3 tools/build_all_art.py --list          # what exists and what it costs
python3 tools/build_all_art.py --kind tilesets # tilesets first: hours, not days
python3 tools/build_all_art.py                 # everything
```

Interrupt with Ctrl-C whenever. Finished work is skipped on the next run; an
interrupted part re-renders only its missing frames.

---

## Characters

```bash
# list the parts before committing to a long run
python3 tools/build_character_sheets.py --list

# one character, one part
python3 tools/build_character_sheets.py --character hero --parts kite_shield

# several parts
python3 tools/build_character_sheets.py --character heroine --parts battle_axe,mace

# a whole character
python3 tools/build_character_sheets.py --character hero

# hero + heroine
python3 tools/build_character_sheets.py

# every character including enemies and NPCs
python3 tools/build_all_art.py --kind characters

# a single enemy
python3 tools/build_all_art.py --targets goblin --kind characters
```

Output: `art_src_hd/characters/<name>/sheets/<name>/`

```
kite_shield.png      colour sheet, 12288x3072  (32 frames x 8 directions)
kite_shield_h.png    height + normal payload, same dimensions
calibration.json     texels_per_bu, camera basis, holdout mode
frames/              per-frame intermediates (gitignored)
```

Useful flags:

| flag | effect | available on |
|---|---|---|
| `--colour-only` | skip the `_h` payload, roughly halves the time | both |
| `--force` | re-render parts already finished | both |
| `--holdout` | restore the blend's body holdout masks (see below) | `build_character_sheets.py` |
| `--only-visible` | honour the viewport hide flags, as the blends' own `RenderAll` does | `build_character_sheets.py` |

### hero/heroine vs everything else

`hero.blend` and `heroine.blend` carry a `sets` collection of equipment parts
and emit **one sheet per part** — 66 and 81 respectively. Every other character
blend has no such collection and emits **one sheet for the whole scene**. Both
use the same 8-direction grid, so one engine drives them.

### Heroine skin variants

14 heroine parts carry a `skin` custom property and are rendered twice, which is
why she has 81 sheets to hero's 66. The blend's saved state is whichever skin
the artist last used, so the variant is driven explicitly rather than inherited:

```
skin 0  ->  <part>.png        the light variant, upstream images/avatar/female/
skin 1  ->  <part>_dark.png   upstream images/avatar/female_dark/
```

That yields 16 `_dark` sheets once `variant` expansion is included, matching the
16 files committed under `female_dark/` exactly. Hero has no skinned parts.

Check before trusting a heroine render:

```bash
python3 tools/build_character_sheets.py --character heroine --list | grep _dark
```

### HD and SD

Every entry point takes `--quality {hd,sd}`, and **SD is the default**:

```bash
python3 tools/build_all_art.py                               # sd, everything
python3 tools/build_character_sheets.py --character heroine  # sd
python3 tools/build_tileset_payload.py --tileset grassland --quality hd
```

| | divisor | character frame | tile |
|---|---|---|---|
| `hd` | 1 | 384x384 | 192x384 |
| `sd` | 3 | 128x128 | 64x128 |

Both repo sizes divide by 3 exactly — 384/3 = 128, 192/3 = 64 — where
`resolution_percentage = 33` would give 126 and 63.

Output is parented by quality, so the two never collide:

```
art_src_hd/assets/<hd|sd>/characters/<blend>/
art_src_hd/assets/<hd|sd>/tilesets/
art_src_hd/characters/<char>/sheets/<hd|sd>/<blend>/
art_src_hd/tilesets/<name>/payload/<hd|sd>/_build[_noblack]/
art_src_hd/tilesets/<name>/output[_noblack][_sd]/          colour frames
```

Two paths deliberately stay put on HD. `mod_data/core/images/tilesets/` and
`tilesetdefs/` are what Flare actually loads, so HD writes there unchanged and
only SD nests into an `sd/` subfolder.

**`filter_size` must move with the divisor too.** It is expressed in pixels,
so it does not scale with the render: at 1/N a feature N pixels wide collapses
to one pixel while the reconstruction filter stays 1.5, three times too wide.
That smears thin geometry below the 128 alpha cutoff which *defines* coverage,
so the feature is still visible in colour but vanishes from the coverage mask -
and with it from the `_h` payload. The heroine longsword blade kept only 63% of
its length at 1/3 before the filter was divided, and 99% after:

| render | filter | opaque blade extent |
|---|---:|---:|
| 384, filter 1.5 | 1.5 | 84.4 px (28.1 at 1/3) |
| 128, filter 1.5 | 1.5 | 17.8 px |
| 128, filter 0.5 | 0.5 | 27.8 px |

Solid parts barely notice - a chest loses 2% - because the effect is confined
to features about one texel wide. Thin art is where it bites: blades, fences,
chains, foliage.

**`screen_px_per_texel` moves with the divisor, and that is load-bearing.** A
texel covers N screen pixels at 1/N, so the height equation carries `spt = N`;
leave it at 1.0 and every height bakes at 1/N of its true value, silently. This
is the §D6 failure the plan calls out. Verified on heroine `default_chest`:
full-res p99 height 1.253 m against reduced 1.252 m, and feet 0.457 m in both.

Note render time barely falls — scene evaluation dominates, not pixel count.
The heroine default set took about as long at 128x128 as at 384x384.

#### Tilesets: the tile constants are rewritten, not injected

Every `createTilesheets.py` sets `tile_w = 192` and `tile_h = 384` at module
scope and derives every offset from them, so `runpy`'s `init_globals` cannot
reach them — the assignment overwrites whatever is injected. SD therefore
rewrites those two lines in the source before executing it, along with the four
path assignments, all six of which are identical across all six tilesets.

Each substitution is asserted to apply exactly once, so a script that drifts
fails loudly rather than silently emitting an HD atlas. On `hd` the rewrite is
the identity, so HD behaviour is unchanged by construction.

**Cross-tileset reads need rewriting too.** Every tileset but `common` pulls the
teleporter and the boss chest out of sibling trees with a literal
`"../../<name>/output/"`, which is not anchored on `sys.path[0]` and so survives
the `output_path` rewrite untouched. Left alone those feed full-size frames into
a reduced atlas - a 384x192 tile pasted into a 64x128 grid - and the payload
composite dies on a 3x shape mismatch. The rewrite retargets them as well, and
then asserts no literal `/output/` survives at all, which is what actually
guarantees a reduced build reads no full-resolution tree.

`teleport/` has no `createTilesheets.py`, so no tileset's colour stage fills
`teleport/output_sd`. The capture stage's `--also-colour` populates
`output_noblack_sd` for it, which is why the **`_noblack` SD build works and the
plain SD one does not**: a plain SD tileset build needs those nine frames
rendered into `output_sd` first.

### Batched rendering (`--batch N`)

```bash
python3 tools/build_character_sheets.py --character heroine --batch 4
python3 tools/build_character_sheets.py --character heroine --batch 32 --no-shadow
```

Renders N animation frames side by side in one render instead of one at a
time. Off by default. `--no-shadow` hides the ground shadow catcher, dropping
the contact shadow from the sprite; it is detected by geometry (a visible,
perfectly flat mesh outside the equipment sets) rather than by name.

The chunks are walked with `frame_step` inside one render call per direction.
Calling the render operator once per chunk instead costs enough per invocation
to erase the entire saving - a batched part measured *slower* than an unbatched
one until that was fixed.

**Per-frame cost is almost entirely fixed overhead, not pixel work.** An empty
128x128 frame still costs 1246 ms against 1902 ms for one with a character in
it, and an extra posed armature adds 3 ms. That is also why SD renders no
faster than HD. Measured on heroine `default_chest`:

| strip | canvas | ms/frame | ms/subject | speedup |
|---|---|---:|---:|---:|
| 1 | 128x128 | 1902 | 1902 | 1.00x |
| 4 | 512x128 | 1927 | 482 | 3.95x |
| 8 | 1024x128 | 1965 | 246 | 7.74x |
| 16 | 2048x128 | 1941 | 121 | 15.68x |
| 32 | 4096x128 | 1996 | 62 | 30.49x |

Clones tile along **the camera's right vector**, which is the only usable axis:
it carries no world Z, so each clone keeps the height the payload reads, and as
a camera basis vector it is perpendicular to the view direction, so no clone is
pushed through a clip plane. Screen-up fails both tests - it tilts world Z by
0.866 per unit and drives clones 0.866 toward the camera, which silently
clipped whole rows of a square grid. The axis is taken **per direction**,
because RenderPlatform orbits the camera: a single captured axis stops being
screen-right the moment the rig turns.

`ortho_scale` and width scale together, so `texels_per_bu` is unchanged -
26.113371 at every strip length - and the capture asserts it rather than
trusting it.

#### What it costs, and why `--no-shadow` changes the answer

Batched output is close to, but not bit-identical to, per-frame output, and the
gap grows with N. Measured on `default_chest` with `--no-shadow`, against the
unbatched render of the same settings:

| N | time | speedup | coverage diff | height p99.9 | normal p99.9 | colour mean |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 588 s | 1.0x | - | - | - | - |
| 4 | 169 s | 3.5x | 15 texels | 1 mm | 4/255 | 0.48/255 |
| 8 | 78 s | 7.6x | 15 texels | 1 mm | 4/255 | 0.91/255 |
| 16 | 36 s | 16.1x | 14 texels | 1 mm | 4/255 | 1.44/255 |
| 32 | 21 s | 28.1x | 15 texels | 1 mm | 4/255 | 1.91/255 |

**Coverage does not degrade with N** - it sits at ~15 texels of 36 358, or
0.04%, whether the strip holds 4 subjects or 32. Height stays within one 1 mm
quantum at p99.9 at every N, and the normal within 4/255. What does grow is the
shading: mean colour deviation over opaque body texels roughly doubles for each
doubling of N, reaching 1.9/255 at N=32.

Neighbours do not contaminate each other - rendering a strip with the other
slots hidden changes a cell by 2 pixels at delta 1. The residual is the TAA
jitter sequence changing with canvas width, which shifts sub-pixel coverage at
silhouettes.

**The shadow catcher is what really bounds N.** `ShadowPlane` is 20x20 at the
origin, so a strip wider than that drops clones off it and they lose their
contact shadow entirely - at `--batch 32` that alone cost 1% of coverage,
concentrated in the frames whose shadow is opaque. widen_ground() stretches it
to fit, but widening feeds a little extra bounce light back into the sprite.
With `--no-shadow` the plane is hidden outright and the constraint disappears,
which is why high N is only really advisable together with it.

### Colour must use the blend's own grade

`hero.blend` and `heroine.blend` ship `view_transform = 'Raw'`. Forcing
`'Standard'` applies a second sRGB encode and washes every sheet out — mean RGB
over opaque pixels goes from `(129.6, 86.2, 53.1)` to `(183.7, 152.4, 122.5)`.
The capture snapshots the blend's view settings and image format at startup and
restores them for each colour pass; only the payload pass overrides them, to
`'Raw'`, because Position and Normal are data rather than colour.

To check a sheet against the committed reference, compare the mean RGB over
opaque pixels with `mods/hd-flare-game/images/avatar/<male|female>/<part>.png`.
They should agree within a few units; a gap of ~50 per channel means the
transform is wrong, and a gap only on body parts means the skin variant is.


### Holdout masks are off by default

The blends contain seven `mask_*` objects — the body mesh with a Holdout
material — that clip each part where the body would cover it. That existed
because the original engine had no depth.

They are now **disabled by default**, because per-pixel depth resolves the same
occlusion at runtime and adapts to whatever is actually equipped, whereas the
mask clips against a fixed body mesh and leaves a hole wherever the equipped
torso is slimmer than that mesh. Measured overlap between slots is 32–250 mm
against a ~2 mm resolving threshold, so depth separates them comfortably.

Dropping the masks recovers **+18.4%** of the kite shield's texels with zero
lost. Pass `--holdout` to restore the original behaviour; `calibration.json`
records which mode produced the sheets.

---

## Tilesets

```bash
python3 tools/build_tileset_payload.py --list
python3 tools/build_tileset_payload.py --tileset grassland
python3 tools/build_tileset_payload.py --tileset cave --stage colour
python3 tools/build_tileset_payload.py --tileset ruins --stage capture
python3 tools/build_tileset_payload.py                      # all tilesets
python3 tools/build_tileset_payload.py --refresh-discovery  # after adding a blend
```

Output: `art_src_hd/tilesets/<name>/payload/_build/`

Colour atlases are written by each tileset's own `createTilesheets.py` to
`art_src_hd/mod_data/core/images/tilesets/` and copied to `mods/hd-flare-game/`.

### Stages

Each is resumable and selectable with `--stage`:

| stage | does |
|---|---|
| `colour` | render every blend, then run the tileset's `createTilesheets.py` |
| `log` | record what that script composites, by instrumenting PIL |
| `capture` | render the Position and Normal passes for the frames the atlas uses |
| `composite` | replay the log onto float buffers, resolve ownership, quantise once |
| `material` | replay the same log for the AO/emission `_m` atlas (`--material`) |
| `encode` | raw RGBA8 → PNG |

The payload never restates any layout. It replays the colour script's own
composites, so the two atlases match texel for texel by construction — including
tiles the colour script silently clips off the sheet edge.

### Tall water ledges (appended tiles)

```bash
blender -b grassland_walls.blend --python tools/tall_water_frames.py -- --quality sd
blender -b grassland_walls.blend --python tools/tall_water_frames.py -- --quality sd --payload
python3 tools/build_tileset_payload.py --tileset grassland --quality sd --stage log
python3 tools/build_tileset_payload.py --tileset grassland --quality sd --stage composite
python3 tools/build_tileset_payload.py --tileset grassland --quality sd --stage encode
```

Adds full-height cliffs standing in water, which the art did not have: `Wall*`
is tall and dry, `Water*` is wet but only 1.225 high.

Nothing is authored into the blend. The pieces are built in memory from the
existing art - `Wall<shape>` for the geometry, the `Water<shape>` piece stripped
to its Water.001 faces for the water surface - and shaded with
`RockfaceWaterline`, which blends rock_diffuse_wet.png to rock_diffuse.png by
**world Z**. That last point is the whole trick: the wet gradient is baked into
the texture and indexed by UV, so assigning RockfaceWet to a 2.39 cliff
stretches the darkening over the entire face. Driving the mix from world Z pins
the band to a fixed height above the water, so it is right at any cliff height
and reproduces the existing low ledges unchanged.

Tile layout is not re-authored either. Each new frame renders the scene at the
matching existing water frame (27+i and 53+i, the two animation states) and
only swaps the ledge geometry, so orientation, tile order and the water state
come from the blend's own animation.

Output is appended rather than rebuilt: frames land as `walls/0079..0130.png`,
and createTilesheets.py composites them into **new rows 10-13** of the water
sheet, which grows from 10 to 14 rows. The 78 frames the blend already produces
are untouched, so adding these costs 52 colour renders and 104 payload renders
rather than a full grassland rebuild.

`GROUND_Z` carries `[79, 130, GRASSLAND_CLIFF_TOP_Z]`: these are full-height
cliffs and must read 0 at the walkable top, not at the low water top. Measured
on the appended rows, the modal plane sits at -0.001 m with the water 2.019 m
below it.

Two things this does not do. `grassland_walls_no_water.blend` has not been
given the same frames, so the `_noblack` water sheet still has 10 rows and no
tall water tiles. And the new tile ids start at `tileset_cols * 28`; nothing in
TheGame references them yet.

### Modular house kit

```bash
blender -b art_src_hd/tilesets/grassland/cabin.blend --python tools/house_kit_build.py
blender -b art_src_hd/tilesets/grassland/house_kit.blend --python tools/house_parts.py [-- --only NAME,... --force]
python tools/house_tileset_godot.py --game ../TheGame
```

`house_kit_build.py` generates `house_kit.blend` from the cabin's materials and
lights: 67 one-cell pieces (log walls with plain/window/door, three corners,
and two mirrored roof families with eaves, ridges, verges, gables). Every piece
has its **base at z = 0**, so it stands on its own anywhere; building taller is
the same pieces painted on higher layers. A storey is two layers, and a roof
rises exactly one layer per cell, so every piece starts on a whole layer.

Walls are hewn, faceted timbers after the cabin's own logs, ten per storey.
SW (and NE) walls lay whole logs; SE (and NW) walls sit half a log higher, so
the logs interlock at corners, and each storey starts and ends on half logs
that close into one log when storeys stack. A log's cross-section where it
crosses a cell edge depends only on its slot, so any pieces meet without a
seam; everything between the edges varies, which gives interchangeable
variants (`wall_<face>_<plain|window|door>_<a|b|c>`). Corner log ends stick out
by random amounts.

`house_layout.py` is the placement rule for an X by Y house (which piece in
which cell and layer, including the variant pick), shared by the renderer and
the reference for the game's builder. The game has a port of it
(`Scripts/Map/House/house_layout.gd`); `python tools/house_layout.py
<TheGame>/Test/Unit/Fixtures/house_layout_reference.json` rewrites the fixture
its test checks the port against, so rerun it after changing the rules.

Shadow variants: `*_eave` walls and corners (top storey under the eave) and
`roof_*_gable_under_{front,back,ridge}` (the board fill right under a verge)
have their base piece's geometry, but `house_parts.py` renders them staged in
a house from `house_layout.shaded_contexts()`: the other pieces stand around
them hidden from the camera but casting shadows, so the overhang shadow is
baked in. The game cannot cast these itself; its runtime shadows come from
terrain and upright sprite silhouettes.

Gable boards: every verge and board fill of a gable column is also rendered in
place with its neighbours visible (`house_layout.board_contexts()`). Its gable
boards (found by a mask render of the boards' material) plus a 2 px rim take
that render's colour and AO; coverage and heights stay the piece's own. So the
shadow under the roof edge runs on across columns, and the pixels two tiles
share at a seam carry the same blended colour in both, whichever one is drawn.
Covered board pixels are fully opaque: every board edge is a seam inside a
house, and a 2D TileMap would otherwise show the background through the
anti-aliased edges as dotted lines. The back column next to an even-width
ridge is shaded differently and has its own
`roof_*_verge_back[_eave]_by_ridge` pieces.

`house_parts.py` renders each piece (EEVEE colour + Position/Normal, Cycles
AO), encodes `_h`/`_m` with `payload_codec`, and packs
`assets/sd/tilesets/tileset_house_log{,_h,_m}.png` plus a JSON manifest of
sheet cells. It writes PNGs through OpenImageIO with `oiio:UnassociatedAlpha`:
by default OIIO un-premultiplies RGB by A on write, which silently destroys
`_h`, whose A is the height low byte.

`house_tileset_godot.py` copies the sheets into the game and adds them to
`Tiles/grassland_tileset.tres` as atlas source 4 (2 x 5 cells per tile,
texture_origin (0, 32); walls, doors and corners collide over the half cell their
face stands on, roofs over the part their slope covers, as authored in the TileSet
editor).
It also adds `house_block` on the sheet's first free cell: no art, collision
over the whole cell. The game's house builder puts it on every footprint cell
the visible walls don't cover, so the hidden back of a house is solid too.

### The `_noblack` variant

```bash
python3 tools/build_tileset_payload.py --tileset grassland --noblack
```

Emits `tileset_<name>_noblack.png` and `tileset_<name>_noblack_h.png` into
`payload/_build_noblack/`, rendering into sibling `output_noblack/` and
`payload_noblack/` trees. The originals are untouched.

**The black wedges on grassland walls and slopes are flat filler panels, not
shading.** The artist already separated them: they carry a material literally
named `void`, and in `WallStraight1` they are 3 faces at world normal Z exactly
0.000 covering more area (28.1) than all 60 rock faces combined (20.1). They
stand *in front of* the real cliff, which is fully modelled behind them.

So the variant deletes every face using that material, in memory, before
rendering. The real rock face is then exposed and renders normally, with its own
normals and heights in the payload. Set by `VOID_MATERIAL` in
`build_tileset_payload.py`; the material exists in exactly four grassland blends
— walls, walls_no_water, slopes and bridge — and nowhere else, so trees, rocks
and plants are untouched by construction.

### Grassland without ground shadow catchers

```bash
python3 tools/build_tileset_payload.py --tileset grassland --quality sd --noblack -noshadow --colour-only
```

`-noshadow` (also `--noshadow`) hides the ground shadow catchers during rendering
and keeps shadows cast onto the sprites. The command above writes the terrain and water
colour atlases with the `_noblack_noshadow.png` suffix under
`art_src_hd/mod_data/core/images/tilesets/sd/`. A full build also writes matching
height and, with `--material`, material maps under
`art_src_hd/tilesets/grassland/payload/sd/_build_noblack_noshadow/`.

Two approaches that do **not** work, both tried:

- **Backface culling.** These are front-facing geometry that is merely unlit.
  Enabling `use_backface_culling` on all six wall materials changed the frame by
  2 pixels while 91.7% stayed black.
- **Masking dark pixels.** Hiding texels by luminance cannot tell an unlit
  filler panel from legitimately dark art, and it deletes the rock face along
  with the panel: `walls/0003` drops from 30 322 opaque texels to 2 535, leaving
  a grass sliver where the cliff should be. Removing the `void` faces leaves
  14 520 — the actual rock.

Effect on the grassland atlas: 4 742 177 covered texels to 4 084 959.

### The material map (`base_m`)

```bash
python3 tools/build_tileset_payload.py --tileset grassland --material
python3 tools/build_tileset_payload.py --tileset grassland --force-material   # material pass only
```

Emits `tileset_<name>_m.png` beside the colour atlas and `_h` payload:

| channel | contents |
|---|---|
| R | ambient occlusion, `0` fully occluded → `255` open |
| G | roughness — constant `255` today, no render pass exists |
| B | emission mask, saturating |
| A | spare, `0` |

Uncovered texels are `(255, 255, 0, 0)`: AO and roughness at **identity**, not
zero. `R=0` means fully occluded, so a consumer sampling a texel off a
silhouette would get a black fringe instead of a no-op multiply. The
consequence is that an uncovered texel is indistinguishable from a fully
unoccluded one — 33% of grassland. That is harmless because both decode to the
same thing, but it means **coverage is not recoverable from `_m`**; take it from
the colour alpha or the `_h` payload, which this is verified to match exactly.

#### The AO pass renders under Cycles, and must

EEVEE's AO pass is a fixed-radius screen-space approximation and is effectively
inert here. On `grassland_walls` frame 3 it reads mean `0.988` with only 2.6% of
texels below 0.9, and **nothing moves it**: `fast_gi_distance` across
0.0–1.2, `thickness_near`, `thickness_far`, `use_raytracing`, resolution, ray
and step counts all change the mean by under 1%.

Cycles traces it properly against `world.light_settings.distance`, giving mean
`0.814` and 47% of texels below 0.9 on the finished atlas. An AO-only pass costs
about **0.6 s/frame**, cheaper than the 2.9 s EEVEE colour frame, so the whole
grassland material capture is ~5 minutes. Colour and `_h` stay on EEVEE; AO is
pure geometry, so no material or lighting mismatch is introduced.

`AO_DISTANCE = 1.0` BU. Tiles are ~1.5 BU across and each renders in isolation
with no neighbours, so a larger radius darkens nothing extra while making tile
edges read as open space. Cross-tile AO is impossible at bake time and belongs
to the runtime.

Blends shipping without a world (`grassland_exits` and others) get a throwaway
one, purely to carry the AO radius; it is never saved and adds no lighting.

#### Prefer the `_noblack` material map for cliffs

`--material --noblack` emits `tileset_grassland_noblack_m.png`. The two
variants genuinely differ, because the `void` filler panels are occluding
geometry: on the regular build they stand in front of the cliff, and being flat
planes square to the camera they read as **fully open, AO = 1.0** — a large
meaningless white region exactly where the colour atlas is flat black. Strip
them and the real rock behind is exposed, so AO lands on actual crevices.

Over the whole atlas: mean AO `0.814` regular against `0.777` noblack, and
texels below 0.9 go from 47.0% to 56.7%. The regular `_m` is **not** reusable
for the `_noblack` atlas; their coverage differs too (4 742 177 vs 4 084 959).

#### Emission needs an exclusion list

`EMISSION_EXCLUDE` in `build_tileset_payload.py` names materials that drive an
Emission shader for **flat, unlit shading rather than glow**. grassland's `Bush`
and `grass_006` do exactly that, and left alone they put 22 197 texels of grass
and shrubs into the glow mask — a consumer would bloom the lawn. Muted, the
channel isolates what it is for: 28 224 texels, all of them the teleporter's
glowing runes.

Counts are from the encoded PNG. `material_composite.py` reports a higher
figure in its `emissive_texels` metadata because it counts the float pass
before quantisation, and emission below `0.5/255` rounds away.

Check a new tileset before trusting its B channel:

```bash
blender -b <blend> --python-expr "import bpy
for m in bpy.data.materials:
    if m.use_nodes and any(n.type=='EMISSION' for n in m.node_tree.nodes): print(m.name)"
```

### Ground anchors — read this before trusting a new tileset


`z = 0` means "the plane this surface sits on". By default that is the world
origin, so a cliff reads 0 at its **base** and positive going up.

For grassland the anchors were measured so cliffs, slopes and no-water cliffs
read 0 at the **walkable top** and negative descending:

```python
GRASSLAND_CLIFF_TOP_Z       = 2.390000      # 8 of 9 Wall* objects share this max_z
GRASSLAND_WATER_CLIFF_TOP_Z = 1.2001953125  # modal rendered top, 20 of 26 frames
GRASSLAND_SLOPE_TOP_Z       = 1.224609375   # slope plateau, all 12 frames
GRASSLAND_DOCK_TOP_Z        = 1.1884765625  # dock decking, modal over 16 frames
```

The dock (`grassland_bridge`, rendering into `output/water_bridge`) was measured
the same way. Its global mode is **not** the deck: the water plane at world
`z = 0` carries 34-54% of each frame's covered texels, against roughly 5% for
the planks, so the search has to be restricted to the upper band first. Frames
1-4 also show a sharp 1.193 spike, which is the grass bank beside the planks,
not the decking. Pooled over 16 frames the deck sits at 1.188477 with a 1.1 mm
standard deviation - exactly 1217/1024, the same binary fraction the cliff and
slope anchors land on.

Anchored there, the decking reads 0 (mean +0.4 mm over 35k texels) and the
water beneath it reads -1.004 m, against a predicted -1.0041. Before the anchor
the deck read +1.004 m. Water *tiles* still read 0, because each tile is
anchored to its own walkable plane - the same convention the cliffs already
follow.

**Every other tileset still defaults to the world origin.** `ruins` has a
`stairs` blend that almost certainly wants the same treatment. To measure one:

1. Render that tileset's `capture` stage.
2. For each frame, histogram world Z over the texels where the colour alpha
   is ≥128. A real plane shows as a plateau carrying several percent of the
   covered texels at one value, consistent across frames.
3. Declare it in `GROUND_Z` in `build_tileset_payload.py`. A blend spanning two
   planes takes frame ranges: `[[1, 26, 2.39], [27, 78, 1.2001953125]]`.

Do **not** derive it from a per-frame maximum — that is a visible extremum, not
an anchor, and it drifts frame to frame.

A caution learned the hard way: trust the *rendered* plateau over the mesh. The
`Water*Base` objects agree exactly on `max_z = 1.224952`, which looks
authoritative, but that lip stands ~2 mm proud of the surface and only 13 texels
ever reach it. Anchoring there put 0.00% of texels on the plane; the modal
rendered top put 17.6% there.

---

## Where the output lands

Every finished sheet is copied into `art_src_hd/assets/`, which is the only
place a tileset's two halves appear together — `createTilesheets.py` writes the
colour atlas under `mod_data` while the payload lands in the tileset's own
`payload/_build`.

```
art_src_hd/assets/<hd|sd>/tilesets/            atlases, _h/_m payloads, tilesetdefs
art_src_hd/assets/<hd|sd>/characters/<name>/   colour sheets, payloads, calibration
```

The build drivers publish automatically after each stage that produces a sheet.
To collect what is already built without re-rendering:

```bash
python3 tools/publish_assets.py                     # everything, sd
python3 tools/publish_assets.py --kind tilesets --quality hd
python3 tools/publish_assets.py --character hero
```

Copies are skipped when the destination already matches on size and mtime, so
re-running costs nothing. The character subdirectory is named after the blend
rather than the character folder, so `wyvern/` publishes both `wyvern` and
`wyvern_boss`.

## Payload format

Schema 4, matching `REPO_GAME/Scripts/Render3D/HEIGHT_ENCODING.md`:

| channel | contents |
|---|---|
| R | view-space normal X, `[-1,1]` → `[0,255]` |
| G | view-space normal Y |
| B | height, high byte |
| A | height, low byte |

```
raw16 = B * 256 + A
z_m   = (raw16 - 32768) * 0.001        # 1 mm quantum, [-32.768, +32.767] m
nxy   = rg * 2 - 1
nz    = sqrt(max(0, 1 - dot(nxy, nxy)))
```

Ground sentinel `B=128, A=0`. Fully uncovered texel `(0, 0, 128, 0)`, which also
means "no normal" — consumers substitute flat `(0.5, 0.5, 1.0)`.

Sample with `filter_nearest`, no mipmaps, lossless only. **Nearest is
load-bearing**: at a silhouette where `nz` crosses zero, neighbouring texels hold
nearly opposite normals, and linear filtering interpolates across that
discontinuity into normals belonging to neither surface.

### The view basis is per direction, and must be

`RenderPlatform` parents the **camera and the lights**, not the character: the
rig orbits a stationary subject. So the world->view basis differs by 45 degrees
per direction, and `character_capture.py` samples `camera.matrix_world` at each
of the eight steps, recording them in `calibration.json` as
`camera_matrix_by_direction` alongside a `rig_orbits_camera` flag.

A single basis captured once was wrong for seven of the eight directions. It is
invisible to `assert_basis()`, because a basis spun about world Z still maps
world up to positive view Z, and the two-sided flip then compounds it by
mirroring normals that only appear to face away. Measured on heroine
`default_chest`: texels reading "faces away" went 2.8% at the one correct
direction up to 83.5% at the opposite one, and fell to 1-4% across all eight
once each direction used its own camera. The end-to-end `flipped=` figure the
capture prints dropped from roughly 45% to 1.8%.

Heights are unaffected: they come from world Z and never touch the camera.

The same exposure exists for tilesets whose camera is animated, so
`payload_capture.py` records `camera_matrix_by_frame` and `payload_composite.py`
reads it per frame, falling back to the single matrix for static rigs. Of the 97
tileset blends only `ruins/old_ruins_stairs` moves its camera; grassland does
not, so its payloads were never affected.

Normals are stored **two-sided**: EEVEE renders unculled, so where single-sided
art does show a back face it is mirrored at encode time, because the hemisphere
encoding cannot represent an away-facing normal and the visible side of a back
face *is* the negated face normal.

**It almost never fires.** An earlier revision of this file claimed the kite
shield measured 31% across a full rotation, "climbing smoothly from 0% facing
the camera to 87% facing away", and read that as genuine single-sided art. That
was the per-direction basis bug above, not the art: the smooth climb was the
camera basis drifting 45 degrees per direction. Re-measured with the correct
basis, `kite_shield` flips **0.01%** and `longsword` 0.02-0.03%. Across the 18
parts rebuilt so far the worst is 3.27%, all of it silhouette interpolation.

So treat a flip ratio above a few percent as a **symptom**, not as single-sided
art. `MAX_FLIP_RATIO = 0.75` is sized for the old misreading and could be
tightened a long way once more parts are rebuilt and confirmed.

`assert_basis()` checks world up maps to positive view Z and does not depend on
the art, but note it cannot catch a basis rotated about world Z — that is what
`camera_matrix_by_direction` is for.

---

## Verifying

```bash
blender -b --python tools/verify_payload.py -- \
  --build  art_src_hd/tilesets/grassland/payload/_build \
  --colour art_src_hd/mod_data/core/images/tilesets
```

Scans every texel. The generic checks apply to any tileset: dimensions match the
colour atlas, coverage equals colour alpha ≥128 exactly, decoded normals inside
the unit disc, no `(0,0)` on covered texels, height finite and unsaturated.

The row-band checks — flat floor on the ground sentinel, cliffs and slopes
topping out at 0 — are grassland-specific and need adapting per tileset.

The strongest signal is **coverage mismatch = 0**. It means the replay
reproduced PIL's compositing exactly across tens of millions of texels, so the
payload is aligned with the colour atlas.

---

## Known gotchas

**Many blends point at textures on the authors' machines.** 47 of them
reference 98 image files by absolute path - `/home/justin/...`,
`/home/sintel/...`, `/Users/clintbellanger/...`, `C:/Projects/...`. The files
are committed here; only the recorded paths are wrong, so Blender substitutes
the magenta missing-texture colour.

This hid for as long as the committed atlases were the ones the original
authors rendered. Rendering them here surfaced it: the snow rocks came out
magenta across 1.8% of `tileset_snowplains`, 2.7% of `_water` and 4.0% of
`_ice`. `resolve_textures.py` repoints every missing image at a same-named file,
searching nearest-to-the-blend first so a stray duplicate elsewhere cannot win,
and runs before every colour, payload and character render.

Check any new output with a magenta scan rather than by eye - at tile scale a
few hundred magenta texels are easy to miss:

```python
mag = (a[...,3] >= 128) & (a[...,0] > 200) & (a[...,2] > 200) & (a[...,1] < 80)
```


**`cave/renderAll.py` renders nothing.** It calls `--python-text Render` on all
13 cave blends and not one has that text block — only 56 of 97 blends do.
`ruins` and `snow` have no `renderAll.py` at all. These tools render each blend
directly through its scene settings and sidestep this entirely.

**`common` is not a tileset.** It has a `createTilesheets.py` but emits only a
Tiled editor sheet; it supplies shared inputs (`boss_chest`, `lighting`). It is
skipped with a message rather than failing a run.

**The boss chest now appears in grassland.** It never rendered before, for the
reason above, so its output directory was empty. Grassland went from 392 to 396
composites and the chest lands at row 8 — a row TheGame's TileSet does not
reference, so nothing breaks, but the grassland colour atlas is no longer
byte-identical to the copy in TheGame.

**`flare-spritesheetpacker` is not installed.** Character sheets come out as raw
12288×3072 grids, not the packed layouts currently committed (`battle_axe.png`
is 1641×1560). The avatar packing loops in `pack_animations.sh` are commented
out, so raw grids are what the pipeline produces either way.

**TheGame's consumers may lag the payload.** `HEIGHT_ENCODING.md` is
authoritative — check its channel table and `HEIGHT_UNIT_M` match
`tools/payload_codec.py` before shipping sheets.

---

## Costs

Measured at ~2.9 s per 384×384 EEVEE frame.

| target | frames | colour | with `_h` |
|---|---:|---:|---:|
| all tilesets | 1 499 | ~1.2 h | ~2.4 h |
| one character part (×8 dirs) | 256 | ~12 min | ~18 min |
| hero (66 parts) + heroine (65) | 33 536 | ~27 h | ~40 h |

The payload costs one extra render per frame, not two: the world normal goes
into RGB and world Z into A of a single packed EXR, verified identical to
separate passes.

---

## Files

| file | role |
|---|---|
| `build_all_art.py` | single entry point, dispatches both families |
| `build_character_sheets.py` | hero/heroine driver |
| `character_capture.py` | per-blend character worker (Blender) |
| `build_tileset_payload.py` | tileset driver, holds the ground anchors |
| `asset_discovery.py` | scans blends for output dir, frames, resolution (Blender) |
| `composite_log.py` | instruments PIL to record a `createTilesheets.py` run |
| `payload_capture.py` | renders Position/Normal passes for a tileset blend (Blender) |
| `payload_composite.py` | replays the log onto float buffers and encodes (Blender) |
| `material_composite.py` | replays the same log for the AO/emission `_m` atlas (Blender) |
| `payload_codec.py` | schema-4 codec, byte-parity with `height_codec.gd` |
| `quality.py` | hd/sd divisor, output paths, createTilesheets source rewrite |
| `resolve_textures.py` | repoints images whose absolute author path is dead |
| `verify_payload.py` | exhaustive payload verification (Blender) |
| `publish_assets.py` | collects finished sheets into `art_src_hd/assets/` |

`payload_codec.py` is pure stdlib and imports unchanged under system python3 and
Blender's python. Everything else marked (Blender) needs `bpy`.
