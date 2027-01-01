# chamfer_sizes_touching_hole.py -- in the program: the chamfer whose line just touches the rim of
# a hole (README.md, "A chamfer that touches a hole"), by two distances and by distance and angle.
#
# A block 40 x 30 x 20 with a hole of radius 4 along z at (20, 9), in a PartDesign body; a Chamfer
# on the top front edge (y = 0, z = 20), a new object, so at the latest fix level. With 5 on the
# top face its line y = 5 touches the rim in the one point (20, 5, 20), whatever the other
# distance is: "Two distances" 5 and 3, and "Distance and Angle" 5 and 30 degrees, each with the
# 5 on the top face and, flipped, on the front face (where the line lies at 3 or 2.89 and touches
# nothing). Every one must be made, valid, with the volume by hand; the touching ones with the
# line and the rim cut at the point (two edges and one vertex more than a hair under) and the
# whole-shape check silent.
#
# Run with the program's console: FreeCADCmd chamfer_sizes_touching_hole.py; a line per case, and
# exit 1 on a failure.
import math
import sys

import FreeCAD as App
import Part

V = App.Vector
HOLE = math.pi * 16 * 20
failed = []


def chamfer(props, flip):
    s = Part.makeBox(40, 30, 20).cut(Part.makeCylinder(4, 22, V(20, 9, -1)))
    edge = [
        i
        for i, e in enumerate(s.Edges, 1)
        if len(e.Vertexes) == 2
        and all(abs(v.Point.y) < 1e-9 and abs(v.Point.z - 20) < 1e-9 for v in e.Vertexes)
    ]
    doc = App.newDocument("Sizes", hidden=True, temp=True)
    base = doc.addObject("Part::Feature", "Base")
    base.Shape = s
    body = doc.addObject("PartDesign::Body", "Body")
    body.BaseFeature = base
    doc.recompute()
    ch = body.newObject("PartDesign::Chamfer", "Chamfer")
    ch.Base = (body.Group[0], ["Edge%d" % edge[0]])
    for k, v in props.items():
        setattr(ch, k, v)
    ch.FlipDirection = flip
    doc.recompute()
    r = ch.Shape.copy() if ch.isValid() else None
    why = ch.getStatusString()
    App.closeDocument(doc.Name)
    return r, why


def case(name, kind, size, other, down):
    """`size` and `other` are the Chamfer's Size and Size2 or Angle; `down` the chamfer's second
    distance they come to."""
    for flip in (False, True):
        r, why = chamfer(dict(ChamferType=kind, Size=size, **other), flip)
        under, _ = chamfer(dict(ChamferType=kind, Size=size - 1e-3, **other), flip)
        label = "%s%s" % (name, ", flipped" if flip else "")
        if r is None or under is None:
            failed.append(label)
            print("FAIL %s: no chamfer (%s)" % (label, why), flush=True)
            continue
        on_top = max(v.Point.y for v in r.Vertexes if abs(v.Point.z - 20) < 1e-9 and v.Point.y < 6)
        touching = abs(on_top - size) < 1e-9
        right = 24000 - HOLE - 0.5 * size * down * 40
        more = (len(r.Edges) - len(under.Edges), len(r.Vertexes) - len(under.Vertexes))
        problems = []
        if not r.isValid():
            problems.append("invalid")
        if abs(r.Volume - right) > 1e-6:
            problems.append("volume %.6f for %.6f" % (r.Volume, right))
        if more != ((2, 1) if touching else (0, 0)):
            problems.append("%d edges and %d vertices more than a hair under" % more)
        if touching:
            try:
                r.check(True)
            except Exception as e:
                problems.append("whole-shape check: " + " ".join(str(e).split())[:60])
        if problems:
            failed.append(label)
        print(
            "%s %s: %s"
            % (
                "FAIL" if problems else "OK  ",
                label,
                "; ".join(problems)
                or "vol=%.6f, %s" % (r.Volume, "touching, joined" if touching else "no touch"),
            ),
            flush=True,
        )


case("two distances 5 and 3", "Two distances", 5, dict(Size2=3), 3)
case(
    "distance 5 and angle 30",
    "Distance and Angle",
    5,
    dict(Angle=30),
    5 * math.tan(math.radians(30)),
)
print("%d failed" % len(failed), flush=True)
if failed:
    sys.exit(1)
