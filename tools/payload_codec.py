"""Schema-4 payload codec: XY normals in R/G, 16-bit signed height in B/A.

Implements the contract in REPO_GAME/Scripts/Render3D/HEIGHT_ENCODING.md.
Schema 4 uses a 1 mm quantum over [-32.768, +32.767] m; schema 3 used 1 cm
over ten times that range. Zero stays exactly representable at raw16 = 32768,
so the ground sentinel is still B=128, A=0.

Pure stdlib so it imports unchanged under system python3 and Blender's python.
All arithmetic is float64; float32 diverges on ties such as 1.8755 m.
"""

HEIGHT_SCALE_M = 65.536
HEIGHT_OFFSET_M = 32.768
HEIGHT_ZERO_CODE = 32768
HEIGHT_UNIT_M = 0.001
PIXELS_PER_METER = 96.0

HEIGHT_MIN_M = -32.768
HEIGHT_MAX_M = 32.767

GROUND_B, GROUND_A = 128, 0
# Flat / straight up. There is deliberately no reserved "missing normal" code:
# TEXTURE_CHANNELS.md requires an absent normal to be written flat, and a valid
# flat surface encodes to this same pair, so the two are indistinguishable by
# design. Validity is carried by the albedo alpha, never by these channels.
FLAT_NORMAL_R, FLAT_NORMAL_G = 128, 128
# Off-sprite texels carry the flat normal, not zero. TEXTURE_CHANNELS.md forbids
# (0,0): it decodes to (-1,-1,0), facing away from the camera, and 50 assets
# shipped broken that way. Coverage comes from the albedo alpha, not from here -
# this file's alpha is the height low byte - so an uncovered texel reading as
# flat ground at zero height costs nothing.
UNCOVERED_RGBA = (128, 128, GROUND_B, GROUND_A)

# base_m companion map: R = AO, G = roughness, B = emission mask, A = spare.
# Roughness has no render pass; every material in this corpus is fully rough,
# so it is emitted as the constant below until a real source exists.
ROUGHNESS_CONST = 255
MATERIAL_SPARE = 0
# An uncovered texel decodes to identity: AO and roughness at 1.0, no emission.
# Deliberately NOT zero - R=0 means fully occluded, so a consumer that samples
# just off a silhouette would get a black fringe instead of a no-op multiply.
UNCOVERED_MATERIAL_RGBA = (255, ROUGHNESS_CONST, 0, MATERIAL_SPARE)


def pack_unit(value):
    """Linear [0,1] -> byte, round-half-up, saturating.

    Used for AO and the emission mask. Emission is HDR and legitimately
    exceeds 1.0, so it clamps rather than normalising: this is a mask, and a
    lava surface at 40 W and one at 4 W should both read "fully emissive".
    """
    v = float(value)
    if v != v:
        raise ValueError("material channel is NaN")
    if v <= 0.0:
        return 0
    if v >= 1.0:
        return 255
    return int(v * 255.0 + 0.5)


def pack_height(z_m):
    """z_m -> (B, A). Clamp, add offset, divide, round-half-up, clamp.

    The offset is applied before the divide, matching height_codec.gd:21.
    Doing it after shifts every code by the offset's own rounding.
    """
    z = float(z_m)
    if z != z:
        raise ValueError("height is NaN")
    if z < HEIGHT_MIN_M:
        z = HEIGHT_MIN_M
    elif z > HEIGHT_MAX_M:
        z = HEIGHT_MAX_M
    raw = int((z + HEIGHT_OFFSET_M) / (HEIGHT_SCALE_M / 65536.0) + 0.5)
    if raw < 0:
        raw = 0
    elif raw > 65535:
        raw = 65535
    return (raw >> 8) & 0xFF, raw & 0xFF


def unpack_height(b, a):
    return float((b * 256 + a) - HEIGHT_ZERO_CODE) * HEIGHT_UNIT_M


def pack_normal(nx, ny):
    """View-space normal XY -> (R, G), round-half-up.

    Never returns (0, 0) for a unit normal: that decodes to nx = ny = -1,
    giving nx^2 + ny^2 = 2 > 1, which is unreachable by construction. The
    guard catches upstream corruption rather than a codec error.
    """
    x, y = float(nx), float(ny)
    if x != x or y != y:
        raise ValueError("normal component is NaN")
    if x * x + y * y > 1.0 + 1e-6:
        raise ValueError("normal XY is not within the unit disc: (%r, %r)" % (x, y))
    r = int((x * 0.5 + 0.5) * 255.0 + 0.5)
    g = int((y * 0.5 + 0.5) * 255.0 + 0.5)
    r = 0 if r < 0 else (255 if r > 255 else r)
    g = 0 if g < 0 else (255 if g > 255 else g)
    return r, g


def unpack_normal(r, g):
    nx = r / 255.0 * 2.0 - 1.0
    ny = g / 255.0 * 2.0 - 1.0
    nz2 = 1.0 - (nx * nx + ny * ny)
    return nx, ny, (nz2 ** 0.5) if nz2 > 0.0 else 0.0


def height_from_world_z(world_z, ground_z, texels_per_bu, raw_to_final_scale,
                        screen_px_per_texel):
    """The three-factor height equation from the plan.

    Each factor is separate on purpose: two wrong factors can cancel into a
    plausible final figure, which is how four earlier plan revisions passed
    their own end-to-end check.
    """
    blender_rise = (world_z - float(ground_z)) * float(texels_per_bu)
    final_texel_rise = blender_rise * float(raw_to_final_scale)
    return final_texel_rise * float(screen_px_per_texel) / PIXELS_PER_METER
