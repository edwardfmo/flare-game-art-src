#!/usr/bin/env python3
"""Render the HD hero and heroine equipment sheets, colour plus _h payload.

    python3 tools/build_character_sheets.py                 # everything, resumable
    python3 tools/build_character_sheets.py --list          # show the parts
    python3 tools/build_character_sheets.py --character hero --parts kite_shield
    python3 tools/build_character_sheets.py --colour-only
    python3 tools/build_character_sheets.py --holdout       # original mask behaviour

Parts render whole by default: the blend's body holdout masks are left off, so
occlusion between slots is resolved at runtime from the height payload instead
of being baked in. Measured separation between overlapping slots is 32-250 mm
against a 2 mm resolving threshold, and clipping against a fixed body mesh is
what leaves gaps when the equipped torso is slimmer than that mesh. Pass
--holdout to restore the original behaviour.

Fully local: the only requirement is `blender` on PATH (override with $BLENDER).
No network access and nothing outside this repository is needed.

Each part is 8 directions x 32 frames, rendered twice - once for colour, once
for the packed height/normal payload - so expect roughly 25 minutes per part on
a machine that renders a 384x384 EEVEE frame in ~3s. The full 131 parts is a
multi-day run. It is safe to interrupt with Ctrl-C and re-run: completed parts
are skipped, and a part that was interrupted re-renders only its missing frames.

Output goes to art_src_hd/characters/<char>/sheets/<char>/, leaving the
committed sheets under mod_data untouched.
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import quality as quality_mod  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")
CHARACTERS = {
    "hero": os.path.join(REPO, "art_src_hd", "characters", "hero", "hero.blend"),
    "heroine": os.path.join(REPO, "art_src_hd", "characters", "heroine", "heroine.blend"),
}


def blender():
    return os.environ.get("BLENDER", "blender")


def run(name, blend, args, extra):
    out = os.path.join(os.path.dirname(blend), "sheets", args.quality)
    cmd = [blender(), "-b", blend, "--python-exit-code", "1", "--python",
           os.path.join(TOOLS, "character_capture.py"), "--", "--out", out] + extra
    print("=" * 72, flush=True)
    print("%s  ->  %s" % (name, out), flush=True)
    print("=" * 72, flush=True)
    proc = subprocess.Popen(cmd, cwd=os.path.dirname(blend), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    started = time.time()
    interesting = ("CHARACTER", "PART ", "SKIP ", "   wrote", "TOTAL", "Error", "Traceback")
    for line in proc.stdout:
        if line.startswith(interesting) or "Error" in line:
            print(line.rstrip(), flush=True)
    proc.wait()
    print("%s finished in %.1f min (exit %d)" % (name, (time.time() - started) / 60.0,
                                                 proc.returncode), flush=True)
    return proc.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--character", choices=sorted(CHARACTERS) + ["both"], default="both")
    ap.add_argument("--parts", default=None, help="comma-separated part names")
    ap.add_argument("--list", action="store_true", help="list parts and exit")
    ap.add_argument("--colour-only", action="store_true", help="skip the _h payload")
    ap.add_argument("--only-visible", action="store_true",
                    help="honour the viewport hide flag, as the blend's RenderAll does")
    ap.add_argument("--holdout", action="store_true",
                    help="restore RenderAll's body holdout masks; off by default")
    quality_mod.add_argument(ap)
    ap.add_argument("--no-shadow", action="store_true",
                    help="drop the contact shadow from the sprite")
    ap.add_argument("--batch", type=int, default=0, metavar="N",
                    help="render N animation frames per render; 0 disables")
    ap.add_argument("--force", action="store_true", help="re-render parts already finished")
    args = ap.parse_args()

    div = quality_mod.divisor(args.quality)
    extra = []
    for flag, val in (("--parts", args.parts),
                      ("--batch", str(args.batch) if args.batch else None),
                      ("--resolution-divisor", str(div) if div > 1 else None)):
        if val:
            extra += [flag, val]
    for flag, on in (("--list", args.list), ("--colour-only", args.colour_only),
                     ("--only-visible", args.only_visible), ("--holdout", args.holdout),
                     ("--no-shadow", args.no_shadow), ("--force", args.force)):
        if on:
            extra.append(flag)

    names = sorted(CHARACTERS) if args.character == "both" else [args.character]
    failed = []
    sys.path.insert(0, TOOLS)
    import publish_assets
    for name in names:
        blend = CHARACTERS[name]
        if not os.path.isfile(blend):
            raise SystemExit("missing %s" % blend)
        if run(name, blend, args, extra) != 0:
            failed.append(name)
        if not args.list:
            publish_assets.publish_character(name, quality=args.quality)
    if failed:
        raise SystemExit("failed: %s" % ", ".join(failed))
    if not args.list:
        print("\nAll requested sheets are in "
              "art_src_hd/characters/<char>/sheets/%s/<char>/" % args.quality)


if __name__ == "__main__":
    main()
