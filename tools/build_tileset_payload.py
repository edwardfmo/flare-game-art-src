#!/usr/bin/env python3
"""Build colour and height/normal atlases for any tileset.

    python3 tools/build_tileset_payload.py --tileset grassland
    python3 tools/build_tileset_payload.py --tileset cave --stage colour
    python3 tools/build_tileset_payload.py --list

Stages, each resumable:
  discover  - record every blend's output directory, frame range and resolution
  colour    - render the blends, then run the tileset's own createTilesheets.py
  capture   - render the Position and Normal passes
  log       - record what createTilesheets.py composites, by instrumenting PIL
  composite - replay that onto float buffers and quantise once
  encode    - raw RGBA8 -> PNG

Blends are rendered directly through their scene settings rather than through a
`Render` text datablock. Only 56 of the 97 blends have one: cave/renderAll.py
invokes `--python-text Render` on all 13 cave blends and none of them has it, so
that script renders nothing as shipped.
"""
import argparse
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import quality as quality_mod  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")
TILESETS = os.path.join(REPO, "art_src_hd", "tilesets")
DISCOVERY = os.path.join(REPO, "art_src_hd", "tilesets", ".discovery.json")
ATLAS_DIR = os.path.join("mod_data", "core", "images", "tilesets")
# Faces the artist already separated out as the flat black filler panels.
VOID_MATERIAL = "void"

# Cycles AO radius in Blender units for the base_m pass. Tiles are ~1.5 BU
# across, and each is rendered in isolation with no neighbours, so a radius
# far beyond one tile would darken nothing extra while making tile edges read
# as open space. 1.0 captures within-tile crevices and contact without that.
AO_DISTANCE = 1.0
AO_SAMPLES = 64

# Materials that drive an Emission shader for flat, unlit shading rather than
# to glow. The B channel is a glow mask for lava, windows and magic, so these
# are muted before the material pass or the grass would bloom.
EMISSION_EXCLUDE = ["Bush", "grass_006"]
# The modular waterfall family and the water-darkened tall walls are rendered
# outside each blend's own animation, for every tileset that has them. Snow's
# blends carry the same modules and meshes with snow materials.
WATERFALL_BLENDS = {
    "grassland": os.path.join(TILESETS, "grassland", "grassland_water.blend"),
    "snow": os.path.join(TILESETS, "snow", "snowplains_water.blend"),
}
WATERFALL_RENDERER = os.path.join(TOOLS, "waterfall_frames.py")
EXIT_PARTS_BLENDS = {
    "grassland": os.path.join(TILESETS, "grassland", "grassland_exits.blend"),
    "snow": os.path.join(TILESETS, "snow", "snowplains_exits.blend"),
}
EXIT_PARTS_RENDERER = os.path.join(TOOLS, "exit_parts.py")
TALL_WATER_BLENDS = {
    "grassland": os.path.join(TILESETS, "grassland", "grassland_walls.blend"),
    "snow": os.path.join(TILESETS, "snow", "snowplains_walls.blend"),
}
TALL_WATER_RENDERER = os.path.join(TOOLS, "tall_water_frames.py")

# Declared persistent ground anchors in Blender units (plan D4), never a
# per-frame visible extremum. Any blend not listed is anchored at the world
# origin, which is correct unless its art has a raised walkable plane.
# Grassland's three were measured; other tilesets need the same pass before
# their cliffs and stairs read 0 at the top rather than at the base.
GRASSLAND_CLIFF_TOP_Z = 2.390000
GRASSLAND_WATER_CLIFF_TOP_Z = 1.2001953125
GRASSLAND_SLOPE_TOP_Z = 1.224609375
# The dock decking over water. Measured as the plan requires, from the rendered
# plateau rather than the mesh: pooled over 16 frames the modal world Z is
# 1.188477 (median, std 1.1 mm), which is exactly 1217/1024 - the same binary
# fraction the cliff and slope anchors land on. The 1.193 spike in frames 1-4
# is the grass bank beside the planks, not the deck.
GRASSLAND_DOCK_TOP_Z = 1.1884765625
GROUND_Z = {
    "grassland_bridge": GRASSLAND_DOCK_TOP_Z,
    "grassland_slopes": GRASSLAND_SLOPE_TOP_Z,
    # Frames 27-78 share the low wet-wall anchor. Their former bottom water
    # surface is now supplied by a separate map water tile, so the second state
    # is retained only for atlas compatibility and is not animated at runtime.
    # Frames 79-104 are the water-darkened tall walls appended by
    # tools/tall_water_frames.py. They are full-height cliffs, so they anchor on
    # the cliff top like frames 1-26, not on the low water top.
    "grassland_walls": [[1, 26, GRASSLAND_CLIFF_TOP_Z],
                        [27, 78, GRASSLAND_WATER_CLIFF_TOP_Z],
                        [79, 104, GRASSLAND_CLIFF_TOP_Z]],
    # 53-78 is the second water animation state, which carries no water here
    # and so is not rendered; the range is kept so any stale frame still decodes.
    "grassland_walls_no_water": [[1, 26, GRASSLAND_CLIFF_TOP_Z],
                                 [27, 78, GRASSLAND_WATER_CLIFF_TOP_Z]],
    # The snow cliffs, waterline pieces and slopes are the same meshes as
    # grassland's (identical heights and footprints; only materials differ, and
    # the grassland slope file was the source of snowplains_slopes.blend), with
    # the same 26-frame groups, so they share grassland's anchors.
    "snowplains_slopes": GRASSLAND_SLOPE_TOP_Z,
    "snowplains_walls": [[1, 26, GRASSLAND_CLIFF_TOP_Z],
                         [27, 78, GRASSLAND_WATER_CLIFF_TOP_Z],
                         [79, 104, GRASSLAND_CLIFF_TOP_Z]],
    "snowplains_walls_no_water": [[1, 26, GRASSLAND_CLIFF_TOP_Z],
                                  [27, 78, GRASSLAND_WATER_CLIFF_TOP_Z]],
}

# The *_walls_no_water frames 53-78 are the second water animation state.
# These tiles carry no water, so that state duplicates the first exactly: the
# render stops at 52 and createTilesheets.py leaves its sheet region empty.
RENDER_FRAME_END = {
    "grassland_walls_no_water": 52,
    "snowplains_walls_no_water": 52,
}


def frame_end_for(entry):
    return RENDER_FRAME_END.get(os.path.splitext(os.path.basename(entry["blend"]))[0])


def blender():
    return os.environ.get("BLENDER", "blender")


def tileset_names():
    return sorted(d for d in os.listdir(TILESETS)
                  if os.path.isdir(os.path.join(TILESETS, d))
                  and os.path.isfile(os.path.join(TILESETS, d, "createTilesheets.py")))


def load_discovery(refresh=False):
    if refresh or not os.path.isfile(DISCOVERY):
        cmd = [blender(), "-b", "--python-exit-code", "1", "--python",
               os.path.join(TOOLS, "asset_discovery.py"), "--",
               "--root", TILESETS, "--repo", REPO, "--out", DISCOVERY]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            print(proc.stdout[-2000:]); print(proc.stderr[-2000:])
            raise SystemExit("discovery failed")
        print([l for l in proc.stdout.splitlines() if l.startswith("DISCOVERED")][-1])
    return json.load(open(DISCOVERY))


# Trees that hold shared inputs rather than an atlas of their own. Every
# tileset but `common` reads the teleporter out of teleport/ with a literal
# "../../teleport/output/", and teleport has no createTilesheets.py, so no
# tileset's own colour stage ever fills it. At HD that went unnoticed because
# the frames were already on disk; at any other quality the atlas silently
# loses those tiles, so the colour stage renders them alongside its own.
SHARED_TREES = ("teleport", "common")


def shared_blends(disc):
    roots = tuple(os.path.join(TILESETS, t) + os.sep for t in SHARED_TREES)
    out = [e for e in disc["entries"]
           if "error" not in e and not e.get("external") and e.get("camera")
           and e["blend"].startswith(roots)]
    return sorted(out, key=lambda e: e["blend"])


def blends_for(disc, tileset):
    """Renderable blends of one tileset: inside the repo, with a camera."""
    root = os.path.join(TILESETS, tileset) + os.sep
    out = []
    for e in disc["entries"]:
        if "error" in e or e.get("external") or not e.get("camera"):
            continue
        if e["blend"].startswith(root):
            out.append(e)
    return sorted(out, key=lambda e: e["blend"])


def frames_present(entry):
    d = entry["output_dir"]
    if not os.path.isdir(d):
        return 0
    return len([f for f in os.listdir(d) if f.lower().endswith(".png")])


def expected_frames(entry):
    return entry["frames"][1] - entry["frames"][0] + 1


def colour_dir_for(entry, quality, noblack=False, noshadow=False):
    base = quality_mod.base_output_dir(entry["output_dir"])
    parts = base.split(os.sep)
    for i, part in enumerate(parts):
        if part == "output":
            parts[i] = quality_mod.output_dirname(quality, noblack, noshadow)
    return os.sep.join(parts)


def render_waterfall(quality, noblack=False, payload=False, material=False,
                     force=False, noshadow=False, tileset="grassland"):
    """Render the modular waterfall family outside the floor-water animation."""
    cmd = [blender(), "-b", WATERFALL_BLENDS[tileset], "--python-exit-code", "1",
           "--python", WATERFALL_RENDERER, "--", "--quality", quality,
           "--balanced-energy", "1.5"]
    if noblack:
        cmd.append("--noblack")
    if noshadow:
        cmd.append("--noshadow")
    if payload:
        cmd += ["--payload", "--payload-root",
                payload_root(tileset, noblack, quality, noshadow)]
    if material:
        cmd += ["--material", "--payload-root",
                payload_root(tileset, noblack, quality, noshadow),
                "--ao-distance", repr(AO_DISTANCE), "--ao-samples", str(AO_SAMPLES)]
    if force:
        cmd.append("--force")
    proc = subprocess.run(cmd, cwd=os.path.dirname(WATERFALL_BLENDS[tileset]),
                          capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if line.startswith("WATERFALL"):
            print("   " + line, flush=True)
    if proc.returncode != 0:
        print(proc.stdout[-1500:]); print(proc.stderr[-1500:])
        raise SystemExit("waterfall render failed")


def render_exit_parts(quality, noblack=False, payload=False, material=False,
                      force=False, noshadow=False, tileset="grassland"):
    """Render the layered cave/mine entrance family appended to the main atlas."""
    cmd = [blender(), "-b", EXIT_PARTS_BLENDS[tileset], "--python-exit-code", "1",
           "--python", EXIT_PARTS_RENDERER, "--", "--quality", quality]
    if noblack:
        cmd.append("--noblack")
    if noshadow:
        cmd.append("--noshadow")
    if payload:
        cmd += ["--payload", "--payload-root",
                payload_root(tileset, noblack, quality, noshadow)]
    if material:
        cmd += ["--material", "--payload-root",
                payload_root(tileset, noblack, quality, noshadow),
                "--ao-distance", repr(AO_DISTANCE),
                "--ao-samples", str(AO_SAMPLES)]
    if force:
        cmd.append("--force")
    proc = subprocess.run(cmd, cwd=os.path.dirname(EXIT_PARTS_BLENDS[tileset]),
                          capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if line.startswith("EXITPARTS"):
            print("   " + line, flush=True)
    if proc.returncode != 0:
        print(proc.stdout[-1500:]); print(proc.stderr[-1500:])
        raise SystemExit("exit-parts render failed")


def render_tall_water(quality, noblack=False, payload=False, material=False,
                      force=False, noshadow=False, tileset="grassland"):
    """Render frames 79-104 required by the tileset's water atlas.

    These frames are derived from the dry full-height walls and therefore are
    outside the walls blend's authored 1-78 animation range.  They must be
    regenerated explicitly for every colour/payload/material variant; otherwise
    createTilesheets.py retains their TileSet coordinates but composites no
    pixels there.
    """
    cmd = [blender(), "-b", TALL_WATER_BLENDS[tileset], "--python-exit-code", "1",
           "--python", TALL_WATER_RENDERER, "--", "--quality", quality]
    if noblack:
        cmd.append("--noblack")
    if noshadow:
        cmd.append("--noshadow")
    if payload:
        cmd += ["--payload", "--payload-root",
                payload_root(tileset, noblack, quality, noshadow)]
    if material:
        cmd += ["--material", "--payload-root",
                payload_root(tileset, noblack, quality, noshadow),
                "--ao-distance", repr(AO_DISTANCE),
                "--ao-samples", str(AO_SAMPLES),
                "--emission-exclude", ",".join(EMISSION_EXCLUDE)]
    if force:
        cmd.append("--force")
    proc = subprocess.run(cmd, cwd=os.path.dirname(TALL_WATER_BLENDS[tileset]),
                          capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if line.startswith("TALLWATER"):
            print("   " + line, flush=True)
    if proc.returncode != 0:
        print(proc.stdout[-1500:]); print(proc.stderr[-1500:])
        raise SystemExit("tall-water render failed")


def render_appended(tileset, quality, **kw):
    """Render the families a tileset's atlases append outside its blends' own
    animation: tall water, waterfalls and cave/mine entrance parts where the
    tileset has them."""
    if tileset in TALL_WATER_BLENDS:
        render_tall_water(quality, tileset=tileset, **kw)
    if tileset in WATERFALL_BLENDS:
        render_waterfall(quality, tileset=tileset, **kw)
    if tileset in EXIT_PARTS_BLENDS:
        render_exit_parts(quality, tileset=tileset, **kw)


def stage_colour(disc, tileset, force, quality=quality_mod.DEFAULT,
                 noblack=False, noshadow=False):
    entries = blends_for(disc, tileset)
    seen = {e["blend"] for e in entries}
    entries = entries + [e for e in shared_blends(disc) if e["blend"] not in seen]
    div = quality_mod.divisor(quality)
    for i, e in enumerate(entries, 1):
        stop = frame_end_for(e)
        want = expected_frames(e) if stop is None else stop - e["frames"][0] + 1
        cdir = colour_dir_for(e, quality, noblack, noshadow)
        rel = os.path.relpath(e["blend"], REPO)
        if quality != "hd" or noblack or noshadow:
            # Two blends render into directories with no `output*` component
            # (cave/outwatertiled, snow/out_props), so the quality rewrite
            # cannot separate them and an SD pass would overwrite the HD
            # frames in place. Neither is referenced by any createTilesheets.py
            # - they are orphans - so refusing them costs nothing, whereas
            # rendering them would silently corrupt the HD set.
            if os.path.normpath(cdir) == quality_mod.base_output_dir(e["output_dir"]):
                print("   SKIP %s (output dir %r cannot be separated by quality)"
                      % (rel, os.path.basename(cdir)), flush=True)
                continue
            rx, ry = e.get("resolution", [0, 0])
            if rx % div or ry % div:
                print("   SKIP %s (%dx%d is not divisible by %d)"
                      % (rel, rx, ry, div), flush=True)
                continue
        have = len([f for f in os.listdir(cdir)
                    if f.lower().endswith(".png")]) if os.path.isdir(cdir) else 0
        if have >= want and not force:
            print("   SKIP %s (%d frames)" % (rel, have), flush=True)
            continue
        print("   RENDER %s (%d frames, %s)" % (rel, want, quality), flush=True)
        prepare = ""
        if noblack:
            prepare += "from payload_capture import strip_material\nstrip_material(%r)\n" % VOID_MATERIAL
        if noshadow:
            prepare += "from payload_capture import hide_shadow_catchers\nhide_shadow_catchers(s)\n"
        expr = ("import bpy,os,sys\n"
                "sys.path.insert(0,%r)\n" % TOOLS +
                "import resolve_textures; resolve_textures.resolve()\n"
                "s=bpy.context.scene\n"
                "%s"
                "d=%d\n"
                "assert s.render.resolution_x %% d == 0 and s.render.resolution_y %% d == 0, 'resolution not divisible by %%d' %% d\n"
                "s.render.resolution_x//=d; s.render.resolution_y//=d\n"
                # filter_size is in pixels and does not scale with the render,
                # so at 1/N it is N times too wide and smears thin geometry -
                # fences, chains, grass - below the 128 alpha cutoff.
                "s.render.filter_size/=d\n"
                "s.render.filepath=%r\n"
                "os.makedirs(%r, exist_ok=True)\n"
                "bpy.ops.render.render(animation=True)") % (prepare, div, cdir + os.sep, cdir)
        if stop is not None:
            expr = expr.replace("bpy.ops.render.render(animation=True)",
                                "s.frame_end=%d\nbpy.ops.render.render(animation=True)" % stop)
        cmd = [blender(), "-b", e["blend"], "--python-exit-code", "1", "--python-expr", expr]
        proc = subprocess.run(cmd, cwd=os.path.dirname(e["blend"]),
                              capture_output=True, text=True)
        if proc.returncode != 0:
            print(proc.stdout[-1500:]); print(proc.stderr[-1500:])
            raise SystemExit("colour render failed for %s" % rel)
    render_appended(tileset, quality, noblack=noblack, force=force, noshadow=noshadow)
    if quality != "hd" or noblack or noshadow:
        # The atlas is assembled by the log stage, which runs the script through
        # the quality rewrite. Running the original here would read the
        # full-resolution `output/` tree and write a full-resolution atlas over
        # the reduced one - and for a tileset never rendered at HD it simply
        # fails on a missing frame.
        print("   createTilesheets.py deferred to the log stage (%s rewrite)" % quality,
              flush=True)
        return
    script = os.path.join(TILESETS, tileset, "createTilesheets.py")
    print("   createTilesheets.py", flush=True)
    proc = subprocess.run([sys.executable, "createTilesheets.py"],
                          cwd=os.path.dirname(script), capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout[-2000:]); print(proc.stderr[-2000:])
        raise SystemExit("createTilesheets.py failed for %s" % tileset)


def payload_root(tileset, noblack=False, quality=quality_mod.DEFAULT, noshadow=False):
    return os.path.join(TILESETS, tileset,
                        "payload" + quality_mod.render_suffix(noblack, noshadow), quality)


def build_dir(tileset, noblack=False, quality=quality_mod.DEFAULT, noshadow=False):
    return os.path.join(TILESETS, tileset, "payload", quality,
                        "_build" + quality_mod.render_suffix(noblack, noshadow))


def stage_capture(disc, tileset, needed_dirs, force, noblack=False, material=False,
                  force_material=False, quality=quality_mod.DEFAULT, noshadow=False):
    """Capture payload for every blend whose colour frames the atlas consumes."""
    entries = [e for e in disc["entries"]
               if "error" not in e and not e.get("external") and e.get("camera")
               and quality_mod.base_output_dir(e["output_dir"]) in needed_dirs]
    if not entries:
        raise SystemExit("no blend produces any of the %d colour directories the "
                         "atlas reads" % len(needed_dirs))
    for e in entries:
        key = os.path.splitext(os.path.basename(e["blend"]))[0]
        anchor = GROUND_Z.get(key, 0.0)
        cmd = [blender(), "-b", e["blend"], "--python-exit-code", "1", "--python",
               os.path.join(TOOLS, "payload_capture.py"), "--",
               "--out", payload_root(tileset, noblack, quality, noshadow),
               "--resolution-divisor", str(quality_mod.divisor(quality)),
               "--quality", quality]
        if noblack:
            cmd += ["--remove-material", VOID_MATERIAL]
            if not noshadow:
                cmd.append("--also-colour")
        if noshadow:
            cmd.append("--noshadow")
        if material:
            cmd += ["--material", "--ao-distance", repr(AO_DISTANCE),
                    "--ao-samples", str(AO_SAMPLES),
                    "--emission-exclude", ",".join(EMISSION_EXCLUDE)]
            if force_material:
                cmd.append("--force-material")
        cmd += (["--ground-z-ranges", json.dumps(anchor)] if isinstance(anchor, list)
                else ["--ground-z", repr(anchor)])
        if force:
            cmd.append("--force")
        proc = subprocess.run(cmd, cwd=os.path.dirname(e["blend"]),
                              capture_output=True, text=True)
        for l in proc.stdout.splitlines():
            if l.startswith(("CAPTURED", "SKIP")):
                print("   " + l, flush=True)
        if proc.returncode != 0:
            print(proc.stdout[-1500:]); print(proc.stderr[-1500:])
            raise SystemExit("payload capture failed for %s" % e["blend"])
    if noblack and not noshadow:
        render_appended(tileset, quality, noblack=True, force=force)
    render_appended(tileset, quality, noblack=noblack, payload=True, force=force,
                    noshadow=noshadow)
    if material:
        render_appended(tileset, quality, noblack=noblack, material=True,
                        force=force or force_material, noshadow=noshadow)


def stage_log(tileset, noblack=False, quality=quality_mod.DEFAULT, noshadow=False):
    sys.path.insert(0, TOOLS)
    import importlib, composite_log
    importlib.reload(composite_log)
    bd = build_dir(tileset, noblack, quality, noshadow)
    os.makedirs(bd, exist_ok=True)
    out = os.path.join(bd, "composite_log.json")
    script = os.path.join(TILESETS, tileset, "createTilesheets.py")
    src_dir = quality_mod.output_dirname(quality)
    rewrite = ((os.sep + src_dir + os.sep,
                os.sep + quality_mod.output_dirname(quality, noblack, noshadow) + os.sep)
               if noblack or noshadow else None)
    doc = composite_log.record(script, out, None, read_rewrite=rewrite,
                               save_suffix=quality_mod.render_suffix(noblack, noshadow),
                               quality=quality)
    if doc["ops_without_source"]:
        raise SystemExit("%d composites have no source frame" % doc["ops_without_source"])
    if not doc["sheets"]:
        # common/ has a createTilesheets.py but emits only a Tiled editor sheet;
        # it supplies shared inputs (boss_chest, lighting) rather than an atlas
        # of its own, so there is nothing to carry a payload.
        print("   no Flare atlas under %s - nothing to build" % ATLAS_DIR)
        return None
    print("   %d ops onto %d sheets: %s"
          % (len(doc["ops"]), len(doc["sheets"]),
             sorted(s["file"] for s in doc["sheets"].values())))
    return doc


def stage_composite(tileset, noblack=False, quality=quality_mod.DEFAULT, noshadow=False):
    bd = build_dir(tileset, noblack, quality, noshadow)
    cmd = [blender(), "-b", "--python-exit-code", "1", "--python",
           os.path.join(TOOLS, "payload_composite.py"), "--",
           "--log", os.path.join(bd, "composite_log.json"),
           "--payload", payload_root(tileset, noblack, quality, noshadow), "--out", bd]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    for l in proc.stdout.splitlines():
        if l.startswith(("===", "   ", "calibrations")):
            print(l)
    if proc.returncode != 0:
        print(proc.stdout[-3000:]); print(proc.stderr[-3000:])
        raise SystemExit("composite failed for %s" % tileset)


def stage_material(tileset, noblack=False, quality=quality_mod.DEFAULT, noshadow=False):
    if tileset in TALL_WATER_BLENDS:
        render_tall_water(quality, tileset=tileset, noblack=noblack, material=True,
                          noshadow=noshadow)
    if tileset in WATERFALL_BLENDS:
        render_waterfall(quality, tileset=tileset, noblack=noblack, material=True,
                         noshadow=noshadow)
    bd = build_dir(tileset, noblack, quality, noshadow)
    cmd = [blender(), "-b", "--python-exit-code", "1", "--python",
           os.path.join(TOOLS, "material_composite.py"), "--",
           "--log", os.path.join(bd, "composite_log.json"),
           "--payload", payload_root(tileset, noblack, quality, noshadow), "--out", bd]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    for l in proc.stdout.splitlines():
        if l.startswith(("===", "   ", "calibrations")):
            print(l)
    if proc.returncode != 0:
        print(proc.stdout[-3000:]); print(proc.stderr[-3000:])
        raise SystemExit("material composite failed for %s" % tileset)


def stage_encode(tileset, noblack=False, quality=quality_mod.DEFAULT, noshadow=False):
    from PIL import Image
    bd = build_dir(tileset, noblack, quality, noshadow)
    for raw in sorted(glob.glob(os.path.join(bd, "*.raw"))):
        stem = os.path.splitext(os.path.basename(raw))[0]
        meta = json.load(open(os.path.join(bd, stem + ".json")))
        w, h = meta["size"]
        data = open(raw, "rb").read()
        if len(data) != w * h * 4:
            raise SystemExit("%s is %d bytes, expected %d" % (raw, len(data), w * h * 4))
        dest = os.path.join(bd, stem + ".png")
        Image.frombytes("RGBA", (w, h), data).save(dest, optimize=True)
        if stem.endswith("_m"):
            print("   wrote %s  %dx%d  covered=%d  ao=[%.3f mean %.3f]"
                  % (dest, w, h, meta["covered_texels"], meta["ao_min"], meta["ao_mean"]))
        else:
            print("   wrote %s  %dx%d  covered=%d  height=[%.3f, %.3f] m"
                  % (dest, w, h, meta["covered_texels"],
                     meta["height_min_m"], meta["height_max_m"]))
    if noshadow:
        return
    sys.path.insert(0, TOOLS)
    import publish_assets
    publish_assets.publish_tileset(tileset, quality=quality)


def run(tileset, stages, force, disc, noblack=False, material=False,
        force_material=False, quality=quality_mod.DEFAULT, noshadow=False):
    print("=" * 72, flush=True)
    print("tileset: %s  [%s, 1/%d]" % (tileset, quality, quality_mod.divisor(quality)),
          flush=True)
    print("=" * 72, flush=True)
    for s in stages:
        print("-- stage %s" % s, flush=True)
        if s == "colour":
            stage_colour(disc, tileset, force, quality, noblack=noblack and noshadow,
                         noshadow=noshadow)
        elif s == "log":
            if stage_log(tileset, noblack, quality, noshadow) is None:
                return
        elif s == "capture":
            # The legacy noblack build creates stripped colour frames during
            # capture. Noshadow builds already have their final colour frames.
            probe = stage_log(tileset, noblack and noshadow, quality, noshadow)
            if probe is None:
                return
            needed = {quality_mod.base_output_dir(os.path.dirname(o["src"]))
                      for o in probe["ops"]}
            stage_capture(disc, tileset, needed, force, noblack, material,
                          force_material, quality, noshadow)
        elif s == "composite":
            stage_composite(tileset, noblack, quality, noshadow)
        elif s == "material":
            stage_material(tileset, noblack, quality, noshadow)
        elif s == "encode":
            stage_encode(tileset, noblack, quality, noshadow)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tileset", default="all")
    ap.add_argument("--stage", default="all",
                    choices=["all", "discover", "colour", "log", "capture",
                             "composite", "material", "encode"])
    ap.add_argument("--colour-only", action="store_true",
                    help="run the colour stages without rendering height or material data")
    ap.add_argument("--material", action="store_true",
                    help="also render the AO + emission pass and emit a *_m atlas")
    ap.add_argument("--noblack", action="store_true",
                    help="also hide faces the sun never reaches, emitting a "
                         "*_noblack atlas and payload")
    ap.add_argument("-noshadow", "--noshadow", action="store_true",
                    help="omit ground shadow catchers while keeping shadows on the sprites")
    quality_mod.add_argument(ap)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--refresh-discovery", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--force-material", action="store_true",
                    help="re-render the material pass only, keeping position/normal")
    args = ap.parse_args()

    names = tileset_names()
    disc = load_discovery(args.refresh_discovery)

    if args.list:
        print("%-12s %8s %8s  %s" % ("tileset", "blends", "frames", "atlas dir"))
        for t in names:
            es = blends_for(disc, t)
            f = sum(expected_frames(e) for e in es)
            print("%-12s %8d %8d  %s" % (t, len(es), f, os.path.join(t, ATLAS_DIR)))
        return

    # Legacy noblack builds get stripped colour frames from capture. The
    # noshadow colour stage renders them directly for colour-only previews.
    first_passes = ["capture", "log"] if args.noblack and not args.noshadow else ["log", "capture"]
    order = ["colour", *first_passes, "composite", "encode"]
    if args.material:
        order.insert(order.index("encode"), "material")
    if args.colour_only:
        order = ["colour", "log"] if args.noshadow else ["colour"]
    stages = order if args.stage == "all" else ([args.stage] if args.stage != "discover" else [])
    targets = names if args.tileset == "all" else [args.tileset]
    for t in targets:
        if t not in names:
            raise SystemExit("unknown tileset %r; have %s" % (t, ", ".join(names)))
        run(t, stages, args.force, disc, args.noblack,
            args.material or args.force_material, args.force_material, args.quality,
            args.noshadow)


if __name__ == "__main__":
    main()
