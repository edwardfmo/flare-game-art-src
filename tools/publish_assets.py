#!/usr/bin/env python3
"""Collect finished art into art_src_hd/assets/.

    python3 tools/publish_assets.py                 # everything already built
    python3 tools/publish_assets.py --kind tilesets
    python3 tools/publish_assets.py --character hero

Gathers the final outputs, which otherwise sit in several places:

    assets/tilesets/            colour atlases, _h payloads and tilesetdefs
    assets/characters/<name>/   colour sheets, _h payloads and calibration

A tileset's two halves are produced in different trees - createTilesheets.py
writes the colour atlas under mod_data while the payload lands in the tileset's
own payload/_build - so this is the only place they appear side by side.

Copies are skipped when the destination already matches on size and mtime, so
re-running is cheap and the build drivers call it after every stage that
produces a sheet.
"""
import argparse
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402

ASSETS = os.path.join(REPO, "art_src_hd", "assets")
MOD_CORE = os.path.join(REPO, "art_src_hd", "mod_data", "core")


def tile_assets(q):
    return os.path.join(ASSETS, q, "tilesets")


def char_assets(q):
    return os.path.join(ASSETS, q, "characters")


def atlas_src(q):
    """HD keeps the layout Flare loads; SD nests so the two cannot collide."""
    sub = "" if q == "hd" else q
    return os.path.join(MOD_CORE, "images", "tilesets", sub)


def tilesetdef_src(q):
    sub = "" if q == "hd" else q
    return os.path.join(MOD_CORE, "tilesetdefs", sub)
TILESETS = os.path.join(REPO, "art_src_hd", "tilesets")
CHARACTERS = os.path.join(REPO, "art_src_hd", "characters")


def copy(src, dest_dir, copied):
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(src))
    if os.path.exists(dest):
        a, b = os.stat(src), os.stat(dest)
        if a.st_size == b.st_size and int(a.st_mtime) <= int(b.st_mtime):
            return False
    shutil.copy2(src, dest)
    copied.append(dest)
    return True


def publish_tileset(name=None, quiet=False, quality=quality_mod.DEFAULT):
    """Colour atlases, payloads and tilesetdefs for one tileset, or all."""
    copied = []
    prefix = "tileset_%s" % name if name else "tileset_"
    for d in (atlas_src(quality), tilesetdef_src(quality)):
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if fn.startswith(prefix) and os.path.isfile(os.path.join(d, fn)):
                copy(os.path.join(d, fn), tile_assets(quality), copied)
    roots = [name] if name else sorted(
        d for d in os.listdir(TILESETS) if os.path.isdir(os.path.join(TILESETS, d)))
    for ts in roots:
        pay = os.path.join(TILESETS, ts, "payload", quality)
        for build in ("_build", "_build_noblack"):
            bd = os.path.join(pay, build)
            if not os.path.isdir(bd):
                continue
            for fn in sorted(os.listdir(bd)):
                if fn.endswith(("_h.png", "_m.png")):
                    copy(os.path.join(bd, fn), tile_assets(quality), copied)
    if copied and not quiet:
        for c in copied:
            print("   published %s" % os.path.relpath(c, REPO), flush=True)
    return copied


def publish_character(name, quiet=False, quality=quality_mod.DEFAULT):
    """Publish every sheet set under characters/<name>/sheets/.

    The subdirectory is named after the blend, not the character directory:
    wyvern/ holds both wyvern and wyvern_boss, so looking up sheets/<name>
    alone would silently miss the second.
    """
    copied = []
    sheets = os.path.join(CHARACTERS, name, "sheets", quality)
    if not os.path.isdir(sheets):
        return copied
    for sub in sorted(os.listdir(sheets)):
        src = os.path.join(sheets, sub)
        if not os.path.isdir(src):
            continue
        # Mirror nested variant folders too, such as the 1/3-resolution
        # `reduced` set, but never the gitignored per-frame intermediates.
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d != "frames"]
            rel = os.path.relpath(root, src)
            dest = os.path.join(char_assets(quality), sub) if rel == "." \
                else os.path.join(char_assets(quality), sub, rel)
            for fn in sorted(files):
                if fn.endswith(".png") or fn == "calibration.json":
                    copy(os.path.join(root, fn), dest, copied)
    if copied and not quiet:
        for c in copied:
            print("   published %s" % os.path.relpath(c, REPO), flush=True)
    return copied


def publish_all_characters(quiet=False, quality=quality_mod.DEFAULT):
    out = []
    for name in sorted(os.listdir(CHARACTERS)):
        if os.path.isdir(os.path.join(CHARACTERS, name, "sheets", quality)):
            out += publish_character(name, quiet, quality)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["all", "tilesets", "characters"], default="all")
    ap.add_argument("--tileset", default=None)
    ap.add_argument("--character", default=None)
    quality_mod.add_argument(ap)
    args = ap.parse_args()

    n = []
    if args.tileset:
        n += publish_tileset(args.tileset, quality=args.quality)
    elif args.character:
        n += publish_character(args.character, quality=args.quality)
    else:
        if args.kind in ("all", "tilesets"):
            n += publish_tileset(quality=args.quality)
        if args.kind in ("all", "characters"):
            n += publish_all_characters(quality=args.quality)
    print("published %d file(s) into %s" % (len(n), os.path.relpath(ASSETS, REPO)))


if __name__ == "__main__":
    main()
