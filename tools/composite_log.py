"""Record every composite a createTilesheets.py performs, in order.

The payload atlas must land on exactly the same texels as the colour atlas.
Rather than restating ~1000 lines of placement arithmetic - which would drift
the moment either file changed - this runs the real script with PIL
instrumented and writes the resulting operation list to JSON. The payload
compositor then replays that list.

Composites are recorded per destination image, then flattened from each saved
atlas. That matters because a tileset may build an intermediate tile with
Image.new and composite *that* onto the sheet - ruins assembles a tile from two
cropped halves - which would otherwise lose the source frame. Flattening in
place preserves global ordering, so the topmost-wins rule still holds.

Emits, per operation: the destination sheet, the destination pixel, the source
colour frame on disk, and the crop applied to it.
"""
import collections
import glob as _glob
import json
import os
import runpy
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quality as quality_mod  # noqa: E402

_ORIG_GLOB = _glob.glob
_read_rewrite = None
_save_suffix = ""


def _rw(path):
    if _read_rewrite and isinstance(path, str):
        old, new = _read_rewrite
        # createTilesheets.py builds paths with literal forward slashes even
        # on Windows, while stage_log historically supplied os.sep-delimited
        # components. A plain replace therefore missed `/output_sd/`, and a
        # `_noblack` atlas was silently assembled from the regular frames.
        # Accept either separator without normalising the whole path (PIL and
        # glob still receive exactly the spelling the caller otherwise used).
        for source, target in (
                (old, new),
                (old.replace("\\", "/"), new.replace("\\", "/")),
                (old.replace("/", "\\"), new.replace("/", "\\"))):
            rewritten = path.replace(source, target)
            if rewritten != path:
                return rewritten
    return path

ATLAS_DIR = os.path.join("mod_data", "core", "images", "tilesets")

_ORIG_OPEN = Image.open
_ORIG_NEW = Image.new
_ORIG_CROP = Image.Image.crop
_ORIG_COMPOSITE = Image.Image.alpha_composite
_ORIG_PASTE = Image.Image.paste
_ORIG_SAVE = Image.Image.save

_by_dst = collections.defaultdict(list)
_sheet_names = {}
_sizes = {}
_keepalive = []


def _tag(img, path, box):
    img._payload_src = (path, box)
    return img


def _open(fp, *a, **kw):
    fp = _rw(fp)
    img = _ORIG_OPEN(fp, *a, **kw)
    if isinstance(fp, str):
        _tag(img, os.path.abspath(fp), None)
    return img


def _globbed(pattern, *a, **kw):
    return _ORIG_GLOB(_rw(pattern), *a, **kw)


def _new(mode, size, *a, **kw):
    img = _ORIG_NEW(mode, size, *a, **kw)
    # Held so an intermediate's id cannot be recycled onto a later image while
    # its recorded ops are still referenced by that id.
    _keepalive.append(img)
    _sizes[id(img)] = tuple(size)
    return img


def _crop(self, box=None):
    out = _ORIG_CROP(self, box)
    src = getattr(self, "_payload_src", None)
    if src is not None and box is not None:
        if src[1] is not None:
            raise RuntimeError("nested crop on %s is not modelled" % (src[0],))
        _tag(out, src[0], [int(v) for v in box])
    elif src is not None:
        _tag(out, src[0], src[1])
    return out


def _record(self, im, dest):
    src = getattr(im, "_payload_src", None)
    _sizes[id(self)] = tuple(self.size)
    _by_dst[id(self)].append({
        "dest": [int(dest[0]), int(dest[1])],
        "size": [int(im.size[0]), int(im.size[1])],
        "src": None if src is None else src[0],
        "crop": None if src is None else src[1],
        "src_id": id(im),
    })


def _composite(self, im, dest=(0, 0), source=(0, 0)):
    _record(self, im, dest)
    return _ORIG_COMPOSITE(self, im, dest, source)


def _paste(self, im, box=None, mask=None):
    if isinstance(im, Image.Image) and isinstance(box, (tuple, list)) and len(box) == 2:
        _record(self, im, box)
    return _ORIG_PASTE(self, im, box, mask)


def _save(self, fp, *a, **kw):
    if isinstance(fp, str) and _save_suffix:
        root, ext = os.path.splitext(fp)
        fp = root + _save_suffix + ext
    if isinstance(fp, str):
        _sheet_names[id(self)] = os.path.abspath(fp)
        _sizes[id(self)] = tuple(self.size)
    return _ORIG_SAVE(self, fp, *a, **kw)


def _flatten(dst_id, ox, oy, out, unresolved, depth=0):
    if depth > 8:
        raise RuntimeError("composite nesting deeper than 8 levels")
    for op in _by_dst.get(dst_id, ()):
        dx, dy = op["dest"][0] + ox, op["dest"][1] + oy
        if op["src"] is not None:
            out.append({"dest": [dx, dy], "size": op["size"],
                        "src": op["src"], "crop": op["crop"], "source": [0, 0]})
        elif op["src_id"] in _by_dst:
            _flatten(op["src_id"], dx, dy, out, unresolved, depth + 1)
        else:
            unresolved.append({"dest": [dx, dy], "size": op["size"]})


def record(script_path, out_json, wanted_basenames=None,
           read_rewrite=None, save_suffix="", quality="hd"):
    """Run script_path with PIL instrumented and write its composite list.

    wanted_basenames selects which saved images count as atlases; passing None
    accepts anything written under mod_data/core/images/tilesets, which is how
    every tileset distinguishes its Flare atlases from the Tiled editor sheets.
    """
    global _read_rewrite, _save_suffix
    _read_rewrite, _save_suffix = read_rewrite, save_suffix
    Image.open = _open
    _glob.glob = _globbed
    Image.new = _new
    Image.Image.crop = _crop
    Image.Image.alpha_composite = _composite
    Image.Image.paste = _paste
    Image.Image.save = _save
    cwd = os.getcwd()
    script_dir = os.path.dirname(os.path.abspath(script_path))
    saved_path0 = sys.path[0]
    try:
        os.chdir(script_dir)
        # createTilesheets.py derives output_path from sys.path[0]; runpy does
        # not set it the way a direct invocation would.
        sys.path[0] = script_dir
        sys.argv = [os.path.basename(script_path)]
        name = os.path.basename(script_path)
        if quality == "hd":
            runpy.run_path(name, run_name="__main__")
        else:
            # Retargeted at module scope, so runpy cannot be used: the script
            # assigns tile_w/tile_h itself and would overwrite init_globals.
            src = quality_mod.rewrite_tilesheet_source(open(name).read(), quality)
            exec(compile(src, os.path.abspath(name), "exec"),
                 {"__name__": "__main__", "__file__": os.path.abspath(name)})
    finally:
        sys.path[0] = saved_path0
        os.chdir(cwd)
        Image.open = _ORIG_OPEN
        _glob.glob = _ORIG_GLOB
        Image.new = _ORIG_NEW
        Image.Image.crop = _ORIG_CROP
        Image.Image.alpha_composite = _ORIG_COMPOSITE
        Image.Image.paste = _ORIG_PASTE
        Image.Image.save = _ORIG_SAVE

    sheets, ops, unresolved = {}, [], []
    for sid, path in _sheet_names.items():
        base = os.path.basename(path)
        keep = (base in wanted_basenames) if wanted_basenames is not None \
            else (ATLAS_DIR in os.path.normpath(path))
        if not keep or sid not in _by_dst:
            continue
        flat = []
        _flatten(sid, 0, 0, flat, unresolved)
        for o in flat:
            o["sheet"] = str(sid)
        sheets[str(sid)] = {"file": base, "path": path, "size": list(_sizes[sid])}
        ops += flat

    doc = {"sheets": sheets, "ops": ops,
           "ops_total": sum(len(v) for v in _by_dst.values()),
           "ops_without_source": len(unresolved), "unresolved": unresolved[:20]}
    with open(out_json, "w") as fh:
        json.dump(doc, fh)
    return doc
