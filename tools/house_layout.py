"""Which kit piece goes in which cell and layer for an X by Y house.

Pure Python, shared by the kit build (to stage shadow-casting context around
the shaded variants), the previews, and as the reference for the game's
house builder.

Game cells: DIAMOND_RIGHT, +x up-right (NE), +y down-right (SE); a house covers
x in [0, X), y in [0, Y). Visible faces: SW is the x == 0 column, SE the
y == Y - 1 row. Layer N is N game layers up; a storey is 2 layers.

Roofs: "se" slopes down to the SE (ridge along x, gable on the SW face);
"sw" slopes down to the SW (ridge along y, gable on the SE face). Row k counts
roof rows from the visible eave, j from the hidden back eave; row r sits on
layer 2 * storeys + r.
"""

PLAIN_VARIANTS = ("a", "b", "c")
WINDOW_VARIANTS = ("a", "b")
DOOR_VARIANTS = ("a",)


def _pick(options, x, y, layer, salt):
    h = (x * 73856093) ^ (y * 19349663) ^ (layer * 83492791) ^ salt
    return options[h % len(options)]


def wall_name(face, opening, x, y, layer, eave):
    """face: sw | se; opening: plain | window | door."""
    variants = {"plain": PLAIN_VARIANTS, "window": WINDOW_VARIANTS, "door": DOOR_VARIANTS}[opening]
    name = "wall_%s_%s_%s" % (face, opening, _pick(variants, x, y, layer, 0x5bd1e995))
    return name + "_eave" if eave else name


def gable_rows(width):
    """[(across index a, kind, row)] for one gable column; kind is the verge
    piece's kind and row the layer offset above the roof base."""
    out = []
    for a in range(width):
        k = width - 1 - a
        j = width - 1 - k
        front = k < width - 1 - k or (width % 2 == 0 and k == width // 2 - 1)
        if width % 2 == 1 and k == width // 2:
            out.append((a, "ridge_odd", k, "ridge"))
        elif front:
            eave, ridge = k == 0, width % 2 == 0 and k == width // 2 - 1
            kind = {(True, True): "eave_ridge", (True, False): "eave",
                    (False, True): "ridge", (False, False): "slope"}[(eave, ridge)]
            out.append((a, kind, k, "front"))
        else:
            # The back column next to an even ridge takes a different shadow
            # on its boards from the ridge column beside it.
            by_ridge = "_by_ridge" if width % 2 == 0 and j == width // 2 - 1 else ""
            out.append((a, ("back_eave" if j == 0 else "back") + by_ridge, j, "back"))
    return out


def house(X, Y, storeys=1, roof="se", door=("sw", 1), window_every=2):
    """-> [(x, y, layer, piece)]. door = (face, index along that face) or None."""
    assert X >= 2 and Y >= 2 and storeys >= 1 and roof in ("se", "sw")
    out = []
    eave_face = "se" if roof == "se" else "sw"
    for s in range(storeys):
        layer = 2 * s
        top = s == storeys - 1
        for y in range(Y):                      # SW face, x == 0
            eave = top and eave_face == "sw"
            if y == 0:
                piece = "corner_w_eave" if eave else "corner_w"
            elif y == Y - 1:
                piece = ("corner_s_eave_%s" % eave_face) if top else "corner_s"
            else:
                opening = "door" if (s == 0 and door == ("sw", y)) else \
                    ("window" if y % window_every == 1 else "plain")
                piece = wall_name("sw", opening, 0, y, layer, eave)
            out.append((0, y, layer, piece))
        for x in range(1, X):                   # SE face, y == Y - 1
            eave = top and eave_face == "se"
            if x == X - 1:
                piece = "corner_e_eave" if eave else "corner_e"
            else:
                opening = "door" if (s == 0 and door == ("se", x)) else \
                    ("window" if x % window_every == 0 else "plain")
                piece = wall_name("se", opening, x, Y - 1, layer, eave)
            out.append((x, Y - 1, layer, piece))
    base = 2 * storeys
    width, along_count = (Y, X) if roof == "se" else (X, Y)
    for a, kind, row, side in gable_rows(width):
        for along in range(along_count):
            x, y = (along, a) if roof == "se" else (width - 1 - a, Y - 1 - along)
            gable_row = along == 0
            if side == "back" and not gable_row:
                continue                         # hidden back slope: no piece
            if gable_row:
                out.append((x, y, base + row, "roof_%s_verge_%s" % (roof, kind)))
                for f in range(row):
                    under = "roof_%s_gable_under_%s" % (roof, side) if f == row - 1 else \
                        "roof_%s_gable" % roof
                    out.append((x, y, base + f, under))
            else:
                out.append((x, y, base + row, "roof_%s_%s" % (roof, kind)))
    return out


def context_for(placements, target):
    """Everything in `placements` except `target` = (x, y, layer), relative to it."""
    tx, ty, tl = target
    return [(x - tx, y - ty, layer - tl, piece) for x, y, layer, piece in placements
            if (x, y, layer) != (tx, ty, tl)]


def shaded_contexts():
    """piece name -> context placements for every shadow-receiving variant.

    Each variant is staged at a cell of a real house, so it receives exactly
    the shadows that house casts on it - from its own cell's roof and from the
    neighbours along the eave or the gable."""
    specs = {}

    def add(names, placements, target):
        for name in names:
            specs[name] = context_for(placements, target)

    # roof "se": eave on the SE face (y == Y-1), gable on the SW face (x == 0).
    h = house(5, 6, 1, "se", door=None)
    add(["wall_se_%s_%s_eave" % (o, v) for o, vs in (("plain", PLAIN_VARIANTS),
        ("window", WINDOW_VARIANTS), ("door", DOOR_VARIANTS)) for v in vs], h, (2, 5, 0))
    add(["corner_e_eave"], h, (4, 5, 0))
    add(["corner_s_eave_se"], h, (0, 5, 0))
    add(["roof_se_gable_under_front"], h, (0, 4, 2))   # front row k = 1
    add(["roof_se_gable_under_back"], h, (0, 1, 2))    # back row j = 1
    add(["roof_se_gable_under_ridge"], house(5, 5, 1, "se", door=None), (0, 2, 3))
    # roof "sw": eave on the SW face (x == 0), gable on the SE face (y == Y-1).
    h = house(6, 5, 1, "sw", door=None)
    add(["wall_sw_%s_%s_eave" % (o, v) for o, vs in (("plain", PLAIN_VARIANTS),
        ("window", WINDOW_VARIANTS), ("door", DOOR_VARIANTS)) for v in vs], h, (0, 2, 0))
    add(["corner_w_eave"], h, (0, 0, 0))
    add(["corner_s_eave_sw"], h, (0, 4, 0))
    add(["roof_sw_gable_under_front"], h, (1, 4, 2))
    add(["roof_sw_gable_under_back"], h, (4, 4, 2))
    add(["roof_sw_gable_under_ridge"], house(5, 5, 1, "sw", door=None), (2, 4, 3))
    return specs


def board_contexts():
    """piece name -> context placements for every piece of a gable column:
    the verges and the board fills. Their gable boards (and a thin rim
    around them) are baked from a render inside a house with the neighbours
    visible, so they carry the neighbours' shadows - the next column's verge
    board continues the shadow under the roof edge - and the same edge blends
    as the neighbours, so where two tiles meet it does not matter which one
    draws the shared pixels. Each is staged at a generic cell; the cell
    (width, k, layer) counts k columns from the visible eave."""
    specs = {}
    for roof in ("se", "sw"):
        def cell(width, k, layer, length=3):
            X, Y = (length, width) if roof == "se" else (width, length)
            target = (0, width - 1 - k, layer) if roof == "se" else (k, Y - 1, layer)
            return context_for(house(X, Y, 1, roof, door=None), target)
        # width 7: front k = 0 (eave), 1, 2, ridge_odd at k = 3, back rows
        # j = 2, 1, 0 at k = 4, 5, 6; row r sits on layer 2 + r.
        specs["roof_%s_verge_eave" % roof] = cell(7, 0, 2)
        specs["roof_%s_verge_slope" % roof] = cell(7, 2, 4)
        specs["roof_%s_verge_ridge_odd" % roof] = cell(7, 3, 5)
        specs["roof_%s_verge_back" % roof] = cell(7, 5, 3)
        specs["roof_%s_verge_back_eave" % roof] = cell(7, 6, 2)
        specs["roof_%s_gable" % roof] = cell(7, 3, 3)          # mid-stack under the ridge
        specs["roof_%s_gable_under_front" % roof] = cell(7, 2, 3)
        specs["roof_%s_gable_under_ridge" % roof] = cell(7, 3, 4)
        specs["roof_%s_gable_under_back" % roof] = cell(7, 5, 2)
        # width 6: even ridge at k = 2, the back column beside it at k = 3.
        specs["roof_%s_verge_ridge" % roof] = cell(6, 2, 4)
        specs["roof_%s_verge_back_by_ridge" % roof] = cell(6, 3, 4)
        # width 2: one front and one back column.
        specs["roof_%s_verge_eave_ridge" % roof] = cell(2, 0, 2)
        specs["roof_%s_verge_back_eave_by_ridge" % roof] = cell(2, 1, 2)
    return specs


def reference_cases():
    """Every shape the game's port (HouseLayout) is checked against."""
    cases = []
    for X in range(2, 9):
        for Y in range(2, 9):
            for storeys in (1, 2):
                for roof in ("se", "sw"):
                    doors = [None] + [("sw", Y - 2)] * (Y > 2) + [("se", 1)] * (X > 2)
                    for door in doors:
                        cases.append({"size": [X, Y], "storeys": storeys, "roof": roof,
                                      "door": list(door) if door else None,
                                      "pieces": [list(p) for p in house(X, Y, storeys, roof, door)]})
    return cases


if __name__ == "__main__":
    # python tools/house_layout.py <out.json>: the game's layout test fixture.
    import json
    import sys
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as handle:
        json.dump(reference_cases(), handle, separators=(",", ":"))
