# local19: local18's profile pushed straight, 10 long, and offset to the inside
# by 3, more than the bend's radius 2, with every pair of faces intersected.
# The moved floor and the moved wall meet in a line and end there: two
# rectangles, 3 x 10 and 7 x 10, area 100. The fork gives four faces in two
# shells, 120, valid; upstream 8.0.1 gives the 100. Thickened by the kernel's
# own maker (../../thickness/bend_past_its_radius.cpp, its OPEN row) neither
# makes the solid.
# Fixed at fix level 5 (../../thickness/README.md, sec 131): a 3D Offset made
# now gives the 100. The bare call below runs at level 0, as an object of an
# old document does, and still gives the 120; so it is asked both ways.
# Run: FreeCADCmd local19_straight_bend_offset_past_its_radius.py
import math

import FreeCAD
import Part

V = FreeCAD.Vector

h = 2 * math.sqrt(0.5)
profile = Part.Wire(
    [
        Part.makeLine(V(0, 0, 0), V(4, 0, 0)),
        Part.Arc(V(4, 0, 0), V(4 + h, 0, 2 - h), V(6, 0, 2)).toShape(),
        Part.makeLine(V(6, 0, 2), V(6, 0, 10)),
    ]
)
sheet = profile.extrude(V(0, 10, 0))
for t, want in ((1.0, 4 * 10 + math.pi / 2 * 1 * 10 + 8 * 10), (3.0, 100.0)):
    try:
        got = sheet.makeOffsetShape(-t, 1e-7, True, False, 0, 0)
        ok = got.isValid() and abs(got.Area - want) <= 1e-6 * want
        text = "%s shells %d faces %d valid %s area %.4f" % (
            got.ShapeType,
            len(got.Shells),
            len(got.Faces),
            got.isValid(),
            got.Area,
        )
    except Exception as e:
        ok = False
        text = "refused: " + str(e).strip().splitlines()[-1][:80]
    print("by %g  %s  %s (wanted %.4f)" % (t, "right" if ok else "WRONG", text, want))

# the program's way: Part's 3D Offset, an object made now (the latest fix level)
doc = FreeCAD.newDocument("Bend")
src = doc.addObject("Part::Feature", "Sheet")
src.Shape = sheet
off = doc.addObject("Part::Offset", "Offset")
off.Source = src
off.Value = -3.0
off.Mode = "Skin"
off.Join = "Arc"
off.Intersection = True
off.SelfIntersection = False
off.Fill = False
doc.recompute()
got = off.Shape
ok = off.isValid() and got.isValid() and abs(got.Area - 100.0) <= 1e-4
print(
    "3D Offset by 3, a new object  %s  %s shells %d faces %d valid %s area %.4f (wanted 100.0000)"
    % (
        "right" if ok else "WRONG",
        got.ShapeType,
        len(got.Shells),
        len(got.Faces),
        got.isValid(),
        got.Area,
    )
)
