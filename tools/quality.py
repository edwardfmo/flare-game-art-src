"""HD / SD render quality: one divisor, and the paths that follow from it.

SD is the default everywhere. It renders at 1/3 the authored resolution, which
divides the two sizes this repository is built on exactly - 384/3 = 128 and
192/3 = 64 - where `resolution_percentage = 33` would give 126 and 63.

The divisor is not just a resolution. A texel covers N screen pixels at 1/N, so
`screen_px_per_texel` must carry the same N or every height bakes at 1/N of its
true value; see the height equation in payload_codec.height_from_world_z.
"""
import os
import re

QUALITIES = {"hd": 1, "sd": 3}
DEFAULT = "sd"

TILE_W_HD = 192
TILE_H_HD = 384

_PATH_REWRITES = (
    (r'^output_path = sys\.path\[0\] \+ "/output/"',
     'output_path = sys.path[0] + "/output_%s/"'),
)

# The mod-tree paths are rewritten as bare literals rather than by assignment,
# because the scripts do not consistently go through their own variables:
# five of six write the tilesetdef with a hardcoded
# `mod_path + 'tilesetdefs/tileset_<name>.txt'`, so patching
# mod_tilesetdef_path alone created an empty tilesetdefs/<q>/ and quietly
# overwrote the full-resolution definition with reduced coordinates.
_LITERAL_REWRITES = ("tilesetdefs/", "images/tilesets/", "tiled/tilesheets/")

def divisor(quality):
    if quality not in QUALITIES:
        raise SystemExit("unknown quality %r; have %s"
                         % (quality, ", ".join(sorted(QUALITIES))))
    return QUALITIES[quality]


def add_argument(ap):
    ap.add_argument("--quality", choices=sorted(QUALITIES), default=DEFAULT,
                    help="hd renders at the authored resolution, sd at 1/3 (default)")


def scale(value, quality):
    """Divide exactly, or refuse: a tile that does not divide would silently
    shift every downstream composite by a fraction of a pixel."""
    d = divisor(quality)
    if value % d:
        raise SystemExit("%d is not divisible by the %s divisor %d" % (value, quality, d))
    return value // d


def variant_suffix(quality):
    return "" if quality == "hd" else "_" + quality


def render_suffix(noblack=False, noshadow=False):
    return ("_noblack" if noblack else "") + ("_noshadow" if noshadow else "")


def output_dirname(quality, noblack=False, noshadow=False):
    return "output" + render_suffix(noblack, noshadow) + variant_suffix(quality)


def base_output_dir(path):
    """Strip every variant suffix from an `output*` path component.

    The payload passes for a _noblack or _sd build live beside the originals,
    and a blend's discovered output_dir is always the plain one, so both the
    capture lookup and the composite replay resolve through here.
    """
    parts = os.path.normpath(path).split(os.sep)
    for i, p in enumerate(parts):
        if p.startswith("output"):
            parts[i] = "output"
    return os.sep.join(parts)


def rewrite_tilesheet_source(src, quality):
    """Retarget a createTilesheets.py at an SD render, by source rewrite.

    The script sets `tile_w`/`tile_h` itself at module scope and derives every
    offset from them, so runpy's init_globals cannot reach them - the
    assignment overwrites whatever is injected. All six tilesets declare these
    six lines identically, and each rewrite is asserted to have applied, so a
    script that drifts fails loudly instead of silently emitting an HD atlas.
    """
    if quality == "hd":
        return src
    out = src
    for pat, repl in _PATH_REWRITES:
        out, n = re.subn(pat, repl % quality, out, count=1, flags=re.M)
        if n != 1:
            raise SystemExit("createTilesheets.py does not match %r; "
                             "the %s rewrite cannot be applied safely" % (pat, quality))
    # Cross-tileset reads: every tileset but `common` pulls the teleporter and
    # the boss chest out of sibling trees with a literal "../../<name>/output/",
    # which the output_path rewrite never touches because it is not anchored on
    # sys.path[0]. Left alone they feed full-size frames into a reduced atlas,
    # and the payload composite then fails on a 3x shape mismatch.
    out = re.sub(r'(\.\./\.\./[A-Za-z0-9_]+/)output/', r'\1output_%s/' % quality, out)
    for literal in _LITERAL_REWRITES:
        out = out.replace(literal, literal + quality + "/")
    for name, hd in (("tile_w", TILE_W_HD), ("tile_h", TILE_H_HD)):
        pat = r'^%s = %d$' % (name, hd)
        out, n = re.subn(pat, "%s = %d" % (name, scale(hd, quality)), out,
                         count=1, flags=re.M)
        if n != 1:
            raise SystemExit("expected `%s = %d` at module scope; the %s rewrite "
                             "cannot be applied safely" % (name, hd, quality))
    if "/output/" in out:
        raise SystemExit("a literal \"/output/\" survives the %s rewrite; it would read "
                         "full-resolution frames into a reduced atlas" % quality)
    for literal in _LITERAL_REWRITES:
        stray = re.search(re.escape(literal) + r'(?!' + re.escape(quality) + r'/)', out)
        if stray:
            raise SystemExit("a literal %r survives the %s rewrite; it would write a "
                             "reduced atlas or tilesetdef over the full-resolution one"
                             % (literal, quality))
    return out
