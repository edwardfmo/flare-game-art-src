"""Repoint image datablocks whose file has gone missing.

Many blends in this repository store **absolute** texture paths from the
machines they were authored on - `/home/justin/...`, `/home/sintel/...`,
`/Users/clintbellanger/...`, `C:/Projects/...`. The image files themselves are
committed here, so the only thing wrong is the recorded path; Blender cannot
find them and falls back to the magenta missing-texture colour.

That stayed invisible for as long as the committed atlases were the ones the
original authors rendered. Rendering them ourselves surfaced it: 47 blends
reference 98 missing files, and the snow rocks came out magenta across 1.8% of
tileset_snowplains and 4.0% of tileset_snowplains_ice.

Resolution is by basename against the directories a texture plausibly lives in,
nearest first, so a stray same-named file elsewhere in the tree cannot win over
the one beside the blend.
"""
import os

import bpy

SUBDIRS = ("", "textures", os.path.join("..", "textures"),
           os.path.join("..", "..", "textures"))


def _missing():
    out = []
    for image in bpy.data.images:
        if image.source not in ('FILE', 'SEQUENCE', 'TILED'):
            continue
        if not image.filepath:
            continue
        if not os.path.isfile(bpy.path.abspath(image.filepath)):
            out.append(image)
    return out


def search_roots(blend_path, extra=()):
    """Directories to look in, nearest to the blend first."""
    base = os.path.dirname(os.path.abspath(blend_path))
    roots = []
    for parent in (base, os.path.dirname(base), os.path.dirname(os.path.dirname(base))):
        for sub in SUBDIRS:
            cand = os.path.normpath(os.path.join(parent, sub))
            if os.path.isdir(cand) and cand not in roots:
                roots.append(cand)
    for e in extra:
        e = os.path.normpath(e)
        if os.path.isdir(e) and e not in roots:
            roots.append(e)
    return roots


def resolve(blend_path=None, extra_roots=(), verbose=True):
    """Point every missing image at a same-named file under the search roots.

    Returns (resolved, still_missing). Never raises: a blend that genuinely
    lacks a texture should still render, exactly as it did before.
    """
    missing = _missing()
    if not missing:
        return 0, []
    roots = search_roots(blend_path or bpy.data.filepath, extra_roots)
    index = {}
    for root in roots:
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                index.setdefault(name.lower(), os.path.join(dirpath, name))
    resolved = 0
    for image in missing:
        found = index.get(os.path.basename(image.filepath.replace("\\", "/")).lower())
        if not found:
            continue
        image.filepath = bpy.path.relpath(found) if bpy.data.filepath else found
        image.reload()
        resolved += 1
    still = [i.name for i in _missing()]
    if verbose and (resolved or still):
        print("TEXTURES resolved=%d still_missing=%d %s"
              % (resolved, len(still), still[:4]))
    return resolved, still
