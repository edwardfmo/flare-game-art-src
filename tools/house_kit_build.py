"""Build the modular log-house kit blend from cabin.blend.

    blender -b art_src_hd/tilesets/grassland/cabin.blend \
        --python tools/house_kit_build.py -- [--out house_kit.blend]

Every piece is one tile: one cell of footprint on one stacking layer, with its
base at world z = 0. A piece therefore works on its own - put a wall on the
ground and it stands there - and a taller building is the same pieces placed
on higher layers, never different art.

Grid (cell = 1 BU, the game's layer = LAYER_Z BU of world height):
  * a storey is two layers (ten hewn logs); a second storey is the same walls on
    layer 2;
  * roofs rise exactly one layer per cell, so every roof row starts on a whole
    layer: row k of a roof sits on layer (2 * storeys + k);
  * odd-width roofs put a ridge cap cell in the middle; it rises half a layer.

Axes: Blender +X is the game's cell +y (screen down-right, SE) and Blender +Y
is the game's cell +x (screen up-right, NE). The camera looks from +X/-Y, so
only faces turned towards +X (SE) and -Y (SW) are ever seen: back walls and
back roof slopes have no pieces of their own.

Names: walls are named by the face they stand on (sw / se); roofs by the way
their visible slope faces (roof_se_* slopes down to the SE and has its gable on
the SW face, roof_sw_* the mirror).

The pieces are generated, not modelled, so they meet exactly at cell edges.
They use the cabin's own materials and lights. The cabin itself is kept in a
hidden CabinReference collection for comparison.
"""
import argparse
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import house_layout as layout  # noqa: E402

CELL = 1.0
# One game layer is 32 SD / 96 HD screen pixels. With the 2:1 camera a cell
# edge advances 96 HD px horizontally, i.e. 96 / cos45 px per BU, and world Z
# rises at cos30 of that - so a layer is 96 / (135.76 * 0.866) BU.
PIXELS_PER_BU_HD = 96.0 / math.cos(math.radians(45.0))
LAYER_Z = 96.0 / (PIXELS_PER_BU_HD * math.cos(math.radians(30.0)))
STOREY_Z = 2.0 * LAYER_Z
SLOPE = LAYER_Z / CELL  # rise per BU of run: one layer per cell

# Hewn logs after cabin.blend's Cube.015: squared, chamfered, faceted timbers.
# The cabin fits 7.5 of them into a 1.7-layer wall; a 2-layer storey takes 10.
LOGS_PER_STOREY = 10
LOG_D = STOREY_Z / LOGS_PER_STOREY
LOG_OVERLAP = 0.008              # logs overlap so jitter never opens a gap
LOG_HALF_H = LOG_D / 2.0 + LOG_OVERLAP
LOG_HALF_W = 0.085                # wall thickness 0.17, the cabin's 0.21 x 0.815
LOG_CHAMFER = 0.028
SEAM_JITTER = 0.007               # per log slot: shared by every piece's cell edges
FACET_JITTER = 0.011              # inside a piece: differs per variant
Z_JITTER = 0.3                    # z moves by this share of the jitter (< overlap)
RING_SPACING = 0.28
PROTRUDE_MIN, PROTRUDE_MAX = 0.07, 0.16
DOOR_HALF = 0.25
WINDOW_HALF = 0.2
# Openings in log slots. SW walls lay logs on whole slots, SE (and the hidden
# NW) walls sit half a log higher, as the cabin's do: the two walls alternate at
# every corner. Each storey then starts and ends on a half log, so stacked
# storeys still meet on whole layers and their two halves make one log.
DOOR_TOP = {False: 7.0, True: 7.5}
WINDOW_SPAN = {False: (4.0, 7.0), True: (4.5, 7.5)}

ROOF_ROWS_PER_CELL = 4
EAVE_OVERHANG = CELL / ROOF_ROWS_PER_CELL   # exactly one shingle row
VERGE_OVERHANG = 0.08
SLAB_T = 0.06
SHINGLE_T = 0.025
SHINGLE_COLS = 5
GABLE_Y0 = -0.5 + 0.005
GABLE_Y1 = -0.5 + 0.05
PLANKS_PER_CELL = 8

LAYOUT_SPACING = 3.0
LAYOUT_COLUMNS = 9

# (x, y) -> (-y, -x): maps the SW face onto the SE face and swaps the roof
# orientations. The camera is symmetric under it; the lights are not, so a
# mirrored piece is still rendered and lit on its own.
MIRROR = Matrix(((0.0, -1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))


class MeshBuilder:
    def __init__(self):
        self.verts = []
        self.faces = []
        self.uvs = []
        self.mats = []
        self.smooth = []
        self.materials = []

    def _mat(self, material):
        if material not in self.materials:
            self.materials.append(material)
        return self.materials.index(material)

    def add(self, cos, faces, uvs, material, smooth=False):
        base = len(self.verts)
        self.verts.extend(Vector(c) for c in cos)
        index = self._mat(material)
        for face, uv in zip(faces, uvs):
            self.faces.append([base + i for i in face])
            self.uvs.append(uv)
            self.mats.append(index)
            self.smooth.append(smooth)

    def build(self, name, collection, transform=None):
        if not self.faces:
            return None
        verts = [transform @ v if transform is not None else v for v in self.verts]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(v) for v in verts], [], self.faces)
        uv_layer = mesh.uv_layers.new(name="UVMap")
        loop = 0
        for poly, uv in zip(mesh.polygons, self.uvs):
            for k in range(poly.loop_total):
                uv_layer.data[poly.loop_start + k].uv = uv[k]
            loop += poly.loop_total
        for material in self.materials:
            mesh.materials.append(material)
        mesh.polygons.foreach_set("material_index", self.mats)
        mesh.polygons.foreach_set("use_smooth", self.smooth)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        # Every primitive is closed, so outward normals can be recomputed per
        # island, which also repairs the winding the mirror reverses.
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        return obj


def basis_for(axis):
    axis = Vector(axis).normalized()
    helper = Vector((0.0, 0.0, 1.0)) if abs(axis.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    b1 = axis.cross(helper).normalized()
    b2 = axis.cross(b1).normalized()
    return b1, b2


def cylinder(mb, p0, p1, r, material, cap_material, seg=12, uv_offset=(0.0, 0.0)):
    p0, p1 = Vector(p0), Vector(p1)
    axis = p1 - p0
    length = axis.length
    b1, b2 = basis_for(axis)
    cos = []
    for end in (p0, p1):
        for i in range(seg):
            a = 2.0 * math.pi * i / seg
            cos.append(end + r * (math.cos(a) * b1 + math.sin(a) * b2))
    faces, uvs = [], []
    u0, v0 = uv_offset
    circumference = 2.0 * math.pi * r
    for i in range(seg):
        j = (i + 1) % seg
        faces.append([i, j, seg + j, seg + i])
        ua = u0 + circumference * i / seg
        ub = u0 + circumference * (i + 1) / seg
        uvs.append([(ua, v0), (ub, v0), (ub, v0 + length), (ua, v0 + length)])
    mb.add(cos, faces, uvs, material, smooth=True)
    cap_faces, cap_uvs = [], []
    for start in (0, seg):
        cap_faces.append([start + i for i in range(seg)])
        cap_uvs.append([(0.5 + 0.8 * r * math.cos(2.0 * math.pi * i / seg),
                         0.5 + 0.8 * r * math.sin(2.0 * math.pi * i / seg)) for i in range(seg)])
    mb.add(cos, cap_faces, cap_uvs, cap_material)


def box(mb, center, half, material, basis=None, uv_offset=(0.0, 0.0), grain=2):
    """Box with local half extents; `basis` columns are its axes in world.
    UVs run the texture's grain (V) along local axis `grain`."""
    center = Vector(center)
    m = basis if basis is not None else Matrix.Identity(3)
    hx, hy, hz = half
    local = [Vector((sx * hx, sy * hy, sz * hz))
             for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    cos = [center + m @ v for v in local]

    def idx(sx, sy, sz):
        return ((sx > 0) * 4) + ((sy > 0) * 2) + (sz > 0)

    quads = [
        (0, [(-1, -1, -1), (-1, 1, -1), (-1, 1, 1), (-1, -1, 1)]),
        (0, [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
        (1, [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
        (1, [(-1, 1, -1), (1, 1, -1), (1, 1, 1), (-1, 1, 1)]),
        (2, [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1)]),
        (2, [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
    ]
    faces, uvs = [], []
    u0, v0 = uv_offset
    for normal_axis, corners in quads:
        faces.append([idx(*c) for c in corners])
        plane = [a for a in range(3) if a != normal_axis]
        v_axis = grain if grain in plane else plane[1]
        u_axis = plane[0] if plane[0] != v_axis else plane[1]
        face_uv = []
        for c in corners:
            p = local[idx(*c)]
            face_uv.append((u0 + p[u_axis], v0 + p[v_axis]))
        uvs.append(face_uv)
    mb.add(cos, faces, uvs, material)


def prism(mb, polygon, plane, w0, w1, material, uv_offset=(0.0, 0.0)):
    """Extrude a polygon drawn in the (x, z) or (y, z) plane between w0..w1
    along the remaining horizontal axis. The texture grain runs along z."""
    n = len(polygon)

    def point(p, w):
        a, z = p
        return (a, w, z) if plane == "xz" else (w, a, z)

    cos = [point(p, w0) for p in polygon] + [point(p, w1) for p in polygon]
    u0, v0 = uv_offset
    faces = [list(range(n)), [n + i for i in range(n)]]
    uvs = [[(u0 + p[0], v0 + p[1]) for p in polygon]] * 2
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
        edge = (Vector(polygon[j]) - Vector(polygon[i])).length
        uvs.append([(u0, v0 + polygon[i][1]), (u0 + edge, v0 + polygon[j][1]),
                    (u0 + edge + (w1 - w0), v0 + polygon[j][1]),
                    (u0 + (w1 - w0), v0 + polygon[i][1])])
    mb.add(cos, faces, uvs, material)


# ---------------------------------------------------------------- walls
#
# Canonical frame: a wall on the cell's SW (-Y) edge, logs along X with their
# outer face flush with y = -0.5. SE walls are built here with offset=True and
# mirrored; the hidden NW/NE back-wall stubs at corners are swapped onto Y.

SWAP = Matrix(((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))
LOG_Y = -0.5 + LOG_HALF_W


def base_profile():
    w, h, c = LOG_HALF_W, LOG_HALF_H, LOG_CHAMFER
    return [(w, -(h - c)), (w, h - c), (w - c, h), (-(w - c), h),
            (-w, h - c), (-w, -(h - c)), (-(w - c), -h), (w - c, -h)]


def jitter(points, rng, amount):
    za = amount * Z_JITTER
    return [(y + rng.uniform(-amount, amount), z + rng.uniform(-za, za)) for y, z in points]


def clip_profile(points, clip):
    """Sutherland-Hodgman: clip = (lo, hi) z bounds relative to the log
    centre, either None for unbounded."""
    if clip is None:
        return points
    for bound, sign in ((clip[0], 1.0), (clip[1], -1.0)):
        if bound is None:
            continue
        inside = lambda p: sign * (p[1] - bound) >= 0.0  # noqa: E731
        out = []
        for i, cur in enumerate(points):
            prev = points[i - 1]
            if inside(cur) != inside(prev):
                t = (bound - prev[1]) / (cur[1] - prev[1])
                out.append((prev[0] + t * (cur[0] - prev[0]), bound))
            if inside(cur):
                out.append(cur)
        points = out
    return points


def seam_profile(key):
    """The cross-section every piece shares where this log crosses a cell
    edge - depends only on the log's slot, so any two pieces meet exactly."""
    return jitter(base_profile(), random.Random("seam:%s" % (key,)), SEAM_JITTER)


def log_slots(offset):
    """(z centre, clip, seam key, slot) for one storey of logs, clipped to
    exactly [0, STOREY_Z] so a piece stands on its base and stacks on whole
    layers. Offset walls start and end on half logs that share one seam
    profile: the top half of one storey and the bottom half of the next close
    into a single log."""
    n = LOGS_PER_STOREY
    if not offset:
        slots = [((i + 0.5) * LOG_D, None, ("f", i), i) for i in range(n)]
        slots[0] = (slots[0][0], (-0.5 * LOG_D, None), ("f", 0), 0)
        slots[-1] = (slots[-1][0], (None, 0.5 * LOG_D), ("f", n - 1), n - 1)
        return slots
    slots = [(0.0, (0.0, None), ("o", "half"), 0)]
    slots += [(i * LOG_D, None, ("o", i), i) for i in range(1, n)]
    slots.append((n * LOG_D, (None, 0.0), ("o", "half"), n))
    return slots


def hewn_log(mb, mats, x0, x1, zc, clip, seam_key, rng, seam_ends):
    """One faceted timber from x0 to x1. Ends on a cell edge use the seam
    profile; free ends (corners, openings) and interior rings are jittered."""
    seam = seam_profile(seam_key)
    count = max(0, int((x1 - x0) / RING_SPACING))
    xs = [x0]
    for k in range(count):
        a = x0 + (x1 - x0) * (k + 0.2) / (count + 0.4)
        b = x0 + (x1 - x0) * (k + 1.2) / (count + 0.4)
        xs.append(rng.uniform(a, b))
    xs.append(x1)
    rings = []
    for n, x in enumerate(xs):
        half = clip is not None and 0.0 in clip
        if n == 0 and seam_ends[0] or n == len(xs) - 1 and seam_ends[1] or half:
            # Half logs stay on the seam profile, so the halves of two stacked
            # storeys have the same width where they meet.
            profile = seam
        else:
            profile = jitter(seam, rng, FACET_JITTER)
        rings.append([(x, LOG_Y + y, zc + z) for y, z in clip_profile(profile, clip)])
    k = len(rings[0])
    assert all(len(r) == k for r in rings), "clipping changed a log's ring topology"
    cos = [p for ring in rings for p in ring]
    perimeter = [0.0]
    flat = clip_profile(seam, clip)
    for j in range(1, k + 1):
        a, b = flat[j - 1], flat[j % k]
        perimeter.append(perimeter[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    u0, v0 = rng.uniform(0.0, 1.0), rng.uniform(0.0, 1.0)
    faces, uvs = [], []
    for r in range(len(rings) - 1):
        for j in range(k):
            a, b = r * k + j, r * k + (j + 1) % k
            c, d = (r + 1) * k + (j + 1) % k, (r + 1) * k + j
            ua, ub = u0 + perimeter[j], u0 + perimeter[j + 1]
            va, vb = v0 + xs[r], v0 + xs[r + 1]
            if rng.random() < 0.5:
                faces += [[a, b, c], [a, c, d]]
                uvs += [[(ua, va), (ub, va), (ub, vb)], [(ua, va), (ub, vb), (ua, vb)]]
            else:
                faces += [[a, b, d], [b, c, d]]
                uvs += [[(ua, va), (ub, va), (ua, vb)], [(ub, va), (ub, vb), (ua, vb)]]
    mb.add(cos, faces, uvs, mats["log"])
    caps, cap_uvs = [], []
    for r in (0, len(rings) - 1):
        caps.append([r * k + j for j in range(k)])
        cap_uvs.append([(0.5 + 3.0 * y, 0.5 + 3.0 * z) for y, z in clip_profile(seam, clip)])
    mb.add(cos, caps, cap_uvs, mats["log_end"])


def wall_logs(mb, mats, offset, rng, x0=-0.5, x1=0.5, opening=None, protrude=None, corner_key=""):
    """One storey of logs. protrude: 'lo' / 'hi' end sticks out past the
    perpendicular wall by a per-log random amount. opening: (half, z0, z1)."""
    for zc, clip, key, slot in log_slots(offset):
        prot = random.Random("protrude:%s:%s:%d" % (corner_key, offset, slot))
        a, b = x0, x1
        if protrude == "lo":
            a = x0 - prot.uniform(PROTRUDE_MIN, PROTRUDE_MAX)
        elif protrude == "hi":
            b = x1 + prot.uniform(PROTRUDE_MIN, PROTRUDE_MAX)
        lo = zc - LOG_D / 2.0 if clip is None or clip[0] is None else zc + clip[0]
        hi = zc + LOG_D / 2.0 if clip is None or clip[1] is None else zc + clip[1]
        spans = [(a, b, abs(a - x0) < 1e-9, abs(b - x1) < 1e-9)]
        if opening is not None and lo < opening[2] - 1e-6 and hi > opening[1] + 1e-6:
            spans = [(a, -opening[0], spans[0][2], False), (opening[0], b, False, spans[0][3])]
        for sa, sb, seam_a, seam_b in spans:
            if sb - sa > 1e-6:
                hewn_log(mb, mats, sa, sb, zc, clip, key, rng, (seam_a, seam_b))


def frame_boards(mb, mats, half, z0, z1, sill):
    depth_y0, depth_y1 = -0.5 - 0.02, -0.5 + 2.0 * LOG_HALF_W + 0.02
    yc, hy = (depth_y0 + depth_y1) / 2.0, (depth_y1 - depth_y0) / 2.0
    t = 0.045
    # Jambs run from the sill (or the ground: a door frame must not sink
    # below the piece's base) to the top of the head board.
    jamb_lo, jamb_hi = (z0 - t) if sill else z0, z1 + t
    for sx in (-1, 1):
        box(mb, (sx * (half + t / 2.0), yc, (jamb_lo + jamb_hi) / 2.0),
            (t / 2.0, hy, (jamb_hi - jamb_lo) / 2.0), mats["trim"])
    box(mb, (0.0, yc, z1 + t / 2.0), (half + t, hy, t / 2.0), mats["trim"], grain=0)
    if sill:
        box(mb, (0.0, yc - 0.035, z0 - t / 2.0), (half + t + 0.03, hy + 0.035, t / 2.0),
            mats["trim"], grain=0)
    # Dark interior behind the opening.
    box(mb, (0.0, -0.5 + 2.0 * LOG_HALF_W + 0.04, (z0 + z1) / 2.0),
        (half + 0.02, 0.02, (z1 - z0) / 2.0 + 0.02), mats["dark"])


def window(mb, mats, z0, z1):
    frame_boards(mb, mats, WINDOW_HALF, z0, z1, sill=True)
    y = LOG_Y
    box(mb, (0.0, y, (z0 + z1) / 2.0), (0.013, 0.013, (z1 - z0) / 2.0), mats["trim"])
    box(mb, (0.0, y, (z0 + z1) / 2.0), (WINDOW_HALF, 0.013, 0.013), mats["trim"], grain=0)


def door(mb, mats, z1):
    z0 = 0.0
    frame_boards(mb, mats, DOOR_HALF, z0, z1, sill=False)
    boards = 4
    width = 2.0 * DOOR_HALF / boards
    y = -0.5 + 0.06
    for b in range(boards):
        x = -DOOR_HALF + (b + 0.5) * width
        box(mb, (x, y, (z0 + z1) / 2.0), (width / 2.0 - 0.004, 0.02, (z1 - z0) / 2.0),
            mats["door"], uv_offset=(b * 0.37, 0.0))
    for z in (z0 + 0.18, z1 - 0.18):
        box(mb, (0.0, y - 0.025, z), (DOOR_HALF - 0.04, 0.01, 0.035), mats["door"], grain=0)


def wall_piece(mats, face, opening, variant):
    """[(MeshBuilder, transform)] for one straight wall piece."""
    offset = face == "se"
    mb = MeshBuilder()
    rng = random.Random("wall:%s:%s:%s" % (face, opening, variant))
    if opening == "window":
        z0, z1 = (s * LOG_D for s in WINDOW_SPAN[offset])
        wall_logs(mb, mats, offset, rng, opening=(WINDOW_HALF, z0, z1))
        window(mb, mats, z0, z1)
    elif opening == "door":
        z1 = DOOR_TOP[offset] * LOG_D
        wall_logs(mb, mats, offset, rng, opening=(DOOR_HALF, 0.0, z1))
        door(mb, mats, z1)
    else:
        wall_logs(mb, mats, offset, rng)
    return [(mb, MIRROR if offset else None)]


def corner_piece(mats, which):
    """corner_s: SW + SE walls meeting at the south vertex, ends protruding.
    corner_w: SW wall turning into the hidden NW wall (stub on Y).
    corner_e: SE wall turning into the hidden NE wall (mirror of the above
    with the two log heights swapped)."""
    rng = random.Random("corner:%s" % which)
    if which == "s":
        sw, se = MeshBuilder(), MeshBuilder()
        wall_logs(sw, mats, False, rng, protrude="hi", corner_key="s_sw")
        wall_logs(se, mats, True, rng, protrude="hi", corner_key="s_se")
        return [(sw, None), (se, MIRROR)]
    offset = which == "e"
    wall, stub = MeshBuilder(), MeshBuilder()
    wall_logs(wall, mats, offset, rng, protrude="lo", corner_key=which + "_wall")
    wall_logs(stub, mats, not offset, rng, x0=-0.5, x1=-0.5 + 0.35, protrude="lo",
              corner_key=which + "_stub")
    if which == "w":
        return [(wall, None), (stub, SWAP)]
    return [(wall, MIRROR), (stub, MIRROR @ SWAP)]


# ---------------------------------------------------------------- roofs

def z_line(x_top, z_top, x_bottom, z_bottom):
    def z(x):
        t = (x - x_top) / (x_bottom - x_top)
        return z_top + t * (z_bottom - z_top)
    return z


def roof_surface(mb, mats, x_top, z_top, x_bottom, y0, y1, seed, eave, verge, cap_x=None):
    """A roof slope in the canonical frame (ridge along Y), from its high edge
    x_top down to its low edge x_bottom, covering y0..y1."""
    run = abs(x_bottom - x_top)
    z_bottom = z_top - SLOPE * run
    sign = 1.0 if x_bottom > x_top else -1.0
    zl = z_line(x_top, z_top, x_bottom, z_bottom)
    length = math.hypot(run, z_top - z_bottom)
    down = Vector((sign, 0.0, -SLOPE)).normalized()
    normal = Vector((sign * SLOPE, 0.0, 1.0)).normalized()
    along = Vector((0.0, 1.0, 0.0))
    # Slab under the shingles.
    polygon = [(x_top, z_top), (x_bottom, z_bottom),
               (x_bottom, z_bottom - SLAB_T), (x_top, z_top - SLAB_T)]
    if sign < 0:
        polygon.reverse()
    prism(mb, polygon, "xz", y0, y1, mats["roof"])
    # Shingle rows from the low edge up. Column edges keep to the cell grid
    # (half columns on odd rows), so neighbouring pieces meet seamlessly.
    rng = random.Random(seed)
    row_len = (CELL / ROOF_ROWS_PER_CELL) * math.hypot(1.0, SLOPE)
    rows = max(1, int(round(length / row_len)))
    row_len = length / rows
    top = Vector((x_top, 0.0, z_top))
    col_w = CELL / SHINGLE_COLS
    for row in range(rows):
        u_lo = length - row * row_len           # distance from the high edge
        u_hi = max(0.0, u_lo - row_len - 0.07)  # overlap under the row above
        offset = (row % 2) * col_w / 2.0
        edges = []
        e = math.floor((y0 - offset) / col_w) * col_w + offset
        while e < y1 - 1e-6:
            edges.append(max(e, y0))
            e += col_w
        edges.append(y1)
        edges = sorted(set(round(v, 6) for v in edges if y0 - 1e-6 <= v <= y1 + 1e-6))
        for a, b in zip(edges, edges[1:]):
            if b - a < 0.03:
                continue
            gap = rng.uniform(0.006, 0.016)
            half_w = (b - a) / 2.0 - gap
            u_mid = (u_lo + u_hi) / 2.0 - rng.uniform(0.0, 0.015)
            half_u = (u_lo - u_hi) / 2.0
            tilt = math.radians(rng.uniform(2.5, 5.0))
            twist = math.radians(rng.uniform(-2.0, 2.0))
            rot = Matrix.Rotation(twist, 3, normal) @ Matrix.Rotation(-tilt * sign, 3, along)
            basis = Matrix((down, along, normal)).transposed()
            basis = rot @ basis
            center = top + down * u_mid + along * ((a + b) / 2.0) + normal * (SHINGLE_T / 2.0 + 0.01)
            box(mb, center, (half_u, half_w, SHINGLE_T / 2.0), mats["shingle"], basis=basis,
                uv_offset=(rng.uniform(0, 1), rng.uniform(0, 1)), grain=0)
    if eave:
        box(mb, (x_bottom + sign * 0.015, (y0 + y1) / 2.0, z_bottom - SLAB_T - 0.03),
            (0.02, (y1 - y0) / 2.0, 0.07), mats["trim"], grain=1)
    if verge:
        board = [(x_top, z_top + 0.05), (x_bottom, z_bottom + 0.05),
                 (x_bottom, z_bottom - 0.14), (x_top, z_top - 0.14)]
        if sign < 0:
            board.reverse()
        prism(mb, board, "xz", y0 - 0.035, y0 + 0.005, mats["trim"])
    if cap_x is not None:
        cylinder(mb, (cap_x, y0 - 0.02, zl(cap_x) + 0.045), (cap_x, y1, zl(cap_x) + 0.045), 0.075,
                 mats["log"], mats["log_end"], uv_offset=(0.3, 0.1))
    return zl


def gable_planks(mb, mats, top_z, x0=-0.5, x1=0.5):
    """Vertical boards on the SW face from z = 0 up to top_z(x)."""
    width = CELL / PLANKS_PER_CELL
    k = 0
    x = -0.5
    while x < 0.5 - 1e-6:
        a, b = x, x + width
        x = b
        k += 1
        if b <= x0 + 1e-6 or a >= x1 - 1e-6:
            continue
        a, b = max(a, x0) + 0.004, min(b, x1) - 0.004
        samples = [a + (b - a) * t / 4.0 for t in range(5)]
        tops = [(s, top_z(s)) for s in samples]
        if all(z <= 0.005 for _, z in tops):
            continue
        polygon = [(a, 0.0), (b, 0.0)]
        for s, z in reversed(tops):
            polygon.append((s, max(z, 0.0)))
        # Drop collinear zero-height points so the polygon stays simple.
        cleaned = []
        for p in polygon:
            if not cleaned or (abs(p[0] - cleaned[-1][0]) > 1e-6 or abs(p[1] - cleaned[-1][1]) > 1e-6):
                cleaned.append(p)
        if len(cleaned) >= 3:
            prism(mb, cleaned, "xz", GABLE_Y0, GABLE_Y1, mats["gable"], uv_offset=(k * 0.31, 0.0))


def roof_piece(mb, mats, kind, seed):
    """Canonical roof pieces: the visible slope faces +X, gable on -Y.

    kind: slope | eave | ridge | eave_ridge | ridge_odd, optionally prefixed
    verge_ (the cell on the gable row), plus verge_back, verge_back_eave (the
    gable row behind the ridge) and gable (a one-layer board fill).
    """
    verge = kind.startswith("verge_")
    core = kind[len("verge_"):] if verge else kind
    core = core.replace("_by_ridge", "")  # same geometry; only its baked shadow differs
    y0 = -0.5 - VERGE_OVERHANG if verge else -0.5
    y1 = 0.5
    if core == "gable":
        gable_planks(mb, mats, lambda x: LAYER_Z)
        return
    if core in ("back", "back_eave"):
        x_bottom = -0.5 - (EAVE_OVERHANG if core == "back_eave" else 0.0)
        zl = roof_surface(mb, mats, 0.5, LAYER_Z, x_bottom, y0, y1, seed,
                          eave=core == "back_eave", verge=True)
        gable_planks(mb, mats, lambda x: zl(x) - SLAB_T)
        return
    if core == "ridge_odd":
        roof_surface(mb, mats, 0.0, LAYER_Z / 2.0, 0.5, y0, y1, seed, eave=False, verge=verge,
                     cap_x=0.0)
        roof_surface(mb, mats, 0.0, LAYER_Z / 2.0, -0.5, y0, y1, seed + 1, eave=False, verge=verge)
        if verge:
            gable_planks(mb, mats, lambda x: LAYER_Z / 2.0 - SLOPE * abs(x) - SLAB_T)
        return
    eave = core in ("eave", "eave_ridge")
    ridge = core in ("ridge", "eave_ridge")
    x_bottom = 0.5 + (EAVE_OVERHANG if eave else 0.0)
    zl = roof_surface(mb, mats, -0.5, LAYER_Z, x_bottom, y0, y1, seed, eave=eave, verge=verge,
                      cap_x=-0.5 if ridge else None)
    if verge:
        gable_planks(mb, mats, lambda x: zl(x) - SLAB_T)


# ---------------------------------------------------------------- scene

ROOF_KINDS = ("slope", "eave", "ridge", "eave_ridge", "ridge_odd",
              "verge_slope", "verge_eave", "verge_ridge", "verge_eave_ridge", "verge_ridge_odd",
              "verge_back", "verge_back_eave", "gable")


def piece_specs():
    """(name, builder(mats) -> [(MeshBuilder, transform)], meta)."""
    specs = []

    def single(fn, mirror):
        def make(mats):
            mb = MeshBuilder()
            fn(mb, mats)
            return [(mb, MIRROR if mirror else None)]
        return make

    openings = (("plain", layout.PLAIN_VARIANTS), ("window", layout.WINDOW_VARIANTS),
                ("door", layout.DOOR_VARIANTS))
    # Base walls, then the same walls under an eave: identical geometry, but
    # rendered with the house around them casting its shadow (house_parts.py).
    for eave in (False, True):
        for face in ("sw", "se"):
            for opening, variants in openings:
                for variant in variants:
                    name = "wall_%s_%s_%s" % (face, opening, variant) + ("_eave" if eave else "")
                    specs.append((name, lambda m, f=face, o=opening, v=variant: wall_piece(m, f, o, v),
                                  {"group": "wall", "face": face, "opening": opening,
                                   "variant": variant, "under_eave": eave, "height_layers": 2}))
        corners = (("corner_s", "s", "sw+se"), ("corner_w", "w", "sw"), ("corner_e", "e", "se"))
        if eave:
            corners = (("corner_s_eave_se", "s", "sw+se"), ("corner_s_eave_sw", "s", "sw+se"),
                       ("corner_w_eave", "w", "sw"), ("corner_e_eave", "e", "se"))
        for name, which, face in corners:
            specs.append((name, lambda m, w=which: corner_piece(m, w),
                          {"group": "wall", "face": face, "under_eave": eave, "height_layers": 2}))
    for slope_face, mirror in (("se", False), ("sw", True)):
        for i, kind in enumerate(ROOF_KINDS):
            specs.append(("roof_%s_%s" % (slope_face, kind),
                          single(lambda mb, m, k=kind, s=i: roof_piece(mb, m, k, 7000 + s), mirror),
                          {"group": "roof", "slope_faces": slope_face,
                           "gable_face": "sw" if slope_face == "se" else "se",
                           "ridge_along": "x" if slope_face == "se" else "y", "kind": kind}))
        # The board fill right under a verge, with the verge's shadow across
        # its top corner(s): front of the ridge, behind it, or under an odd ridge.
        for side in ("front", "back", "ridge"):
            specs.append(("roof_%s_gable_under_%s" % (slope_face, side),
                          single(lambda mb, m: roof_piece(mb, m, "gable", 0), mirror),
                          {"group": "roof", "slope_faces": slope_face,
                           "gable_face": "sw" if slope_face == "se" else "se",
                           "ridge_along": "x" if slope_face == "se" else "y",
                           "kind": "gable_under_" + side}))
        # Verges behind the ridge, for the column right next to an even ridge.
        for i, kind in enumerate(("verge_back_by_ridge", "verge_back_eave_by_ridge")):
            specs.append(("roof_%s_%s" % (slope_face, kind),
                          single(lambda mb, m, k=kind, s=ROOF_KINDS.index(kind.replace("_by_ridge", "")):
                                 roof_piece(mb, m, k, 7000 + s), mirror),
                          {"group": "roof", "slope_faces": slope_face,
                           "gable_face": "sw" if slope_face == "se" else "se",
                           "ridge_along": "x" if slope_face == "se" else "y", "kind": kind}))
    return specs


def materials():
    mats = {
        "log": bpy.data.materials["WoodYellow"],
        "log_end": bpy.data.materials["WoodLight"],
        "trim": bpy.data.materials["WoodLight"],
        "door": bpy.data.materials["WoodYellow"],
        "gable": bpy.data.materials["WoodYellow"],
        "roof": bpy.data.materials["Wood"],
        "shingle": bpy.data.materials["Wood"],
    }
    dark = bpy.data.materials.get("HouseInterior") or bpy.data.materials.new("HouseInterior")
    dark.use_nodes = True
    bsdf = dark.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.012, 0.009, 0.007, 1.0)
        bsdf.inputs["Roughness"].default_value = 1.0
    mats["dark"] = dark
    return mats


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="house_kit.blend")
    return parser.parse_args(argv)


def main():
    args = parse_args()
    scene = bpy.context.scene
    reference = bpy.data.collections.new("CabinReference")
    scene.collection.children.link(reference)
    keep = {"Camera", "Lighting", "Sun", "Sun.001", "Sun.002"}
    for obj in list(scene.objects):
        if obj.name in keep:
            continue
        for coll in list(obj.users_collection):
            coll.objects.unlink(obj)
        reference.objects.link(obj)
    reference.hide_render = True
    floor = bpy.data.objects["Floor"]
    floor.location.x -= 6.0
    view_layer = scene.view_layers[0]
    view_layer.layer_collection.children["CabinReference"].hide_viewport = True

    parts = bpy.data.collections.new("HouseKitParts")
    scene.collection.children.link(parts)
    mats = materials()
    specs = piece_specs()
    for n, (name, make, meta) in enumerate(specs):
        root = bpy.data.objects.new(name, None)
        root.empty_display_size = 0.5
        root.empty_display_type = "CUBE"
        parts.objects.link(root)
        root["house_piece"] = name
        root["house_index"] = n
        for key, value in meta.items():
            root["house_" + key] = value if value is not None else ""
        for k, (mb, transform) in enumerate(make(mats)):
            obj = mb.build("%s.mesh%d" % (name, k), parts, transform)
            if obj is not None:
                obj.parent = root
        root.location = ((n % LAYOUT_COLUMNS) * LAYOUT_SPACING,
                         -(n // LAYOUT_COLUMNS) * LAYOUT_SPACING, 0.0)
    scene["house_layer_z"] = LAYER_Z
    scene["house_cell"] = CELL
    out = args.out
    if not os.path.isabs(out):
        out = os.path.join(os.path.dirname(bpy.data.filepath), out)
    bpy.ops.wm.save_as_mainfile(filepath=out, copy=False)
    print("HOUSEKIT pieces=%d layer_z=%.6f out=%s" % (len(specs), LAYER_Z, out))


main()
