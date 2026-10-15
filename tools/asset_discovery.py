"""Scan .blend files and record where each one renders to.

Run under Blender:
    blender -b --python tools/asset_discovery.py -- --root <dir> [--root <dir>] --out <json>

Opens every blend in one process (far cheaper than a process per file) and
records its output directory, frame range and resolution. The result maps an
output directory back to the blend that fills it, which is what lets the
tileset payload builder resolve a colour frame referenced by
createTilesheets.py - including cross-tileset ones such as teleport and common
- without any hardcoded list.

Blends whose output path points outside the repository are recorded but flagged
`external`: grassland_shapes.blend and tree_branch1.blend render 250 frames to
/tmp as texture-baking helpers and contribute no tiles.
"""
import argparse
import glob
import json
import os
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--root", action="append", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--repo", required=True)
    return p.parse_args(argv)


def describe(path, repo):
    try:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    except Exception as exc:
        return {"blend": path, "error": str(exc)}
    scene = bpy.data.scenes[0]
    out_dir = os.path.normpath(os.path.dirname(
        bpy.path.abspath(scene.render.filepath).rstrip("/") + "/x"))
    texts = [t.name for t in bpy.data.texts]
    cam = scene.camera
    return {
        "blend": path,
        "output_dir": out_dir,
        "external": not out_dir.startswith(os.path.normpath(repo) + os.sep),
        "frames": [scene.frame_start, scene.frame_end],
        "resolution": [
            int(scene.render.resolution_x * scene.render.resolution_percentage / 100),
            int(scene.render.resolution_y * scene.render.resolution_percentage / 100),
        ],
        "texts": texts,
        "render_text": "RenderAll" if "RenderAll" in texts else ("Render" if "Render" in texts else None),
        "camera": None if cam is None else cam.data.type,
        "has_platform": bpy.data.objects.get("RenderPlatform") is not None,
        "has_sets": bpy.data.collections.get("sets") is not None,
    }


def main():
    args = parse_args()
    found = []
    for root in args.root:
        found += sorted(glob.glob(os.path.join(root, "**", "*.blend"), recursive=True))
    entries = []
    for i, path in enumerate(found, 1):
        entries.append(describe(path, args.repo))
        print("SCAN %d/%d %s" % (i, len(found), os.path.relpath(path, args.repo)), flush=True)
    doc = {"entries": entries}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(doc, fh, indent=2)
    ok = [e for e in entries if "error" not in e]
    print("DISCOVERED %d blends (%d readable, %d external outputs)"
          % (len(entries), len(ok), sum(1 for e in ok if e.get("external"))))


main()
