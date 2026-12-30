# local18: a cup's skin offset to the inside by more than its bend's radius,
# with every pair of faces intersected. The bend turns inside out and is no
# part of the answer; the moved floor and the moved wall meet in a circle and
# end there. The fork gave the floor as the ring between that circle and the
# one the floor had shared with the bend: a valid shell of the wrong area (and
# thickened, a shell that does not close). Upstream 8.0.1 makes these.
# Run: FreeCADCmd local18_cup_offset_past_its_bend.py
import math

import FreeCAD
import Part

V = FreeCAD.Vector


def cup(floor, bend, top):
    """A floor out to `floor`, a bend of radius `bend`, a wall up to `top`, turned about z"""
    h = bend * math.sqrt(0.5)
    profile = Part.Wire(
        [
            Part.makeLine(V(0, 0, 0), V(floor, 0, 0)),
            Part.Arc(V(floor, 0, 0), V(floor + h, 0, bend - h), V(floor + bend, 0, bend)).toShape(),
            Part.makeLine(V(floor + bend, 0, bend), V(floor + bend, 0, top)),
        ]
    )
    return profile.revolve(V(0, 0, 0), V(0, 0, 1), 360)


bad = 0
for name, dims, t in (
    ("cup, bend 2, by 3", (4, 2, 10), 3.0),
    ("cup, bend 2, by 2.5", (4, 2, 10), 2.5),
    ("narrow cup, bend 2, by 4", (3, 2, 10), 4.0),
    ("pan, bend 1, by 3", (5, 1, 8), 3.0),
):
    r = dims[0] + dims[1] - t
    want = math.pi * r * r + 2 * math.pi * r * (dims[2] - t)
    try:
        got = cup(*dims).makeOffsetShape(-t, 1e-7, True, False, 0, 0)
        ok = got.isValid() and abs(got.Area - want) <= 1e-6 * want
        text = "%s faces %d valid %s area %.4f" % (
            got.ShapeType,
            len(got.Faces),
            got.isValid(),
            got.Area,
        )
    except Exception as e:
        ok = False
        text = "refused: " + str(e).strip().splitlines()[-1][:80]
    bad += 0 if ok else 1
    print("%-26s %s  %s (wanted %.4f)" % (name, "right" if ok else "WRONG", text, want))
print("%d wrong" % bad)
