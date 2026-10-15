#!/usr/bin/env python3
"""Export colour and _h sheets for every character and tileset.

    python3 tools/build_all_art.py --list            # what exists, and its cost
    python3 tools/build_all_art.py                   # everything, resumable
    python3 tools/build_all_art.py --kind tilesets   # only tilesets
    python3 tools/build_all_art.py --targets hero,goblin,cave
    python3 tools/build_all_art.py --colour-only

Fully local: the only requirement is `blender` on PATH (override with $BLENDER).

Two families, two engines:

  characters  hero and heroine carry an equipment `sets` collection and emit one
              sheet per part; enemies and NPCs have no such collection and emit
              one sheet for the whole scene. Both use the same 8-direction grid,
              so build_character_sheets.py drives them identically.
              Output: art_src_hd/characters/<name>/sheets/<name>/

  tilesets    each has its own createTilesheets.py; the payload is produced by
              replaying that script's own composites, so the atlases match texel
              for texel without restating any layout.
              Output: art_src_hd/tilesets/<name>/payload/_build/

Interrupt freely - finished work is skipped on the next run.
"""
import argparse
import os
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")
sys.path.insert(0, TOOLS)
import quality as quality_mod  # noqa: E402
CHAR_DIR = os.path.join(REPO, "art_src_hd", "characters")
TILE_DIR = os.path.join(REPO, "art_src_hd", "tilesets")
SECONDS_PER_FRAME = 2.9

# hero and heroine are driven per equipment part; every other character blend is
# a single subject. Listed separately only so --list can report the part counts.
RIGGED = ("hero", "heroine")


def characters():
    """Every character blend with a camera-bearing scene, keyed by directory."""
    out = []
    for name in sorted(os.listdir(CHAR_DIR)):
        d = os.path.join(CHAR_DIR, name)
        if not os.path.isdir(d):
            continue
        blends = sorted(f for f in os.listdir(d) if f.endswith(".blend"))
        if not blends:
            continue
        out.append((name, [os.path.join(d, b) for b in blends]))
    return out


def tilesets():
    return sorted(d for d in os.listdir(TILE_DIR)
                  if os.path.isdir(os.path.join(TILE_DIR, d))
                  and os.path.isfile(os.path.join(TILE_DIR, d, "createTilesheets.py")))


def run(cmd, cwd=None, keep=()):
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in proc.stdout:
        if line.startswith(keep) or "Error" in line or "Traceback" in line:
            print(line.rstrip(), flush=True)
    proc.wait()
    return proc.returncode


def do_character(name, blends, colour_only, force, quality=quality_mod.DEFAULT):
    """hero/heroine go through their own entry point; the rest blend by blend."""
    print("=" * 72, flush=True)
    print("character: %s" % name, flush=True)
    print("=" * 72, flush=True)
    if name in RIGGED:
        cmd = [sys.executable, os.path.join(TOOLS, "build_character_sheets.py"),
               "--character", name, "--quality", quality]
        if colour_only:
            cmd.append("--colour-only")
        if force:
            cmd.append("--force")
        return run(cmd, keep=("CHARACTER", "PART ", "SKIP ", "   wrote", "=", "hero", "heroine"))
    rc = 0
    sys.path.insert(0, TOOLS)
    import publish_assets
    for blend in blends:
        out = os.path.join(os.path.dirname(blend), "sheets", quality)
        div = quality_mod.divisor(quality)
        cmd = [os.environ.get("BLENDER", "blender"), "-b", blend, "--python-exit-code", "1",
               "--python", os.path.join(TOOLS, "character_capture.py"), "--", "--out", out]
        if div > 1:
            cmd += ["--resolution-divisor", str(div)]
        if colour_only:
            cmd.append("--colour-only")
        if force:
            cmd.append("--force")
        rc |= run(cmd, cwd=os.path.dirname(blend),
                  keep=("CHARACTER", "PART ", "SKIP ", "   wrote"))
        publish_assets.publish_character(name, quality=quality)
    return rc


def do_tileset(name, colour_only, force, quality=quality_mod.DEFAULT):
    cmd = [sys.executable, os.path.join(TOOLS, "build_tileset_payload.py"),
           "--tileset", name, "--quality", quality]
    if colour_only:
        cmd.append("--colour-only")
    if force:
        cmd.append("--force")
    return run(cmd, keep=("=", "--", "tileset", "   "))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["all", "characters", "tilesets"], default="all")
    ap.add_argument("--targets", default=None,
                    help="comma-separated character and/or tileset names")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--colour-only", action="store_true")
    ap.add_argument("--force", action="store_true")
    quality_mod.add_argument(ap)
    args = ap.parse_args()

    chars = characters()
    tiles = tilesets()

    if args.list:
        print("CHARACTERS  (output: art_src_hd/characters/<name>/sheets/<name>/)")
        for name, blends in chars:
            kind = "equipment parts" if name in RIGGED else "%d blend(s)" % len(blends)
            print("   %-20s %s" % (name, kind))
        print("\nTILESETS  (output: art_src_hd/tilesets/<name>/payload/_build/)")
        rc = run([sys.executable, os.path.join(TOOLS, "build_tileset_payload.py"), "--list"],
                 keep=("tileset", " ", "cave", "common", "dungeon", "grassland",
                       "ruins", "snow", "teleport"))
        print("\nRun --kind tilesets first: at ~%.1fs a frame they are hours, "
              "the characters are days." % SECONDS_PER_FRAME)
        return rc

    wanted = set(args.targets.split(",")) if args.targets else None
    failed = []
    started = time.time()

    if args.kind in ("all", "tilesets"):
        for name in tiles:
            if wanted and name not in wanted:
                continue
            if do_tileset(name, args.colour_only, args.force, args.quality) != 0:
                failed.append("tileset:" + name)

    if args.kind in ("all", "characters"):
        for name, blends in chars:
            if wanted and name not in wanted:
                continue
            if do_character(name, blends, args.colour_only, args.force, args.quality) != 0:
                failed.append("character:" + name)

    print("\nelapsed %.1f min" % ((time.time() - started) / 60.0))
    if failed:
        raise SystemExit("failed: %s" % ", ".join(failed))
    print("colour and _h sheets are under art_src_hd/<characters|tilesets>/...")


if __name__ == "__main__":
    main()
