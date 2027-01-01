# fillet_after_touching_chamfer.py -- in the program: a chamfer whose line just touches the rim of
# a hole, and a fillet on a piece of that line (README.md, "A chamfer that touches a hole").
#
# A block 40 x 30 x 20 with a hole of radius 4 along z at (20, 9), in a PartDesign body; a Chamfer
# on the top front edge (y = 0, z = 20). At the size 5 its line on the top face, y = 5, touches
# the hole's rim in the one point (20, 5, 20): the kernel cuts the line and the rim there and gives
# them one vertex (ChFi3d_Builder::Compute, fillet fix level 4), so the line is two edges. A Fillet
# of 0.5 is put on the piece from x = 0 to 20. The chamfer then goes to 4.999, where the line is
# one edge again, and to 5 and back; after every change the fillet must either lie on the line it
# was put on or say that it lost its edge. Lying elsewhere, or on nothing without saying so,
# fails; so does a chamfer that gives no answer.
#
# Run with the program's console: FreeCADCmd fillet_after_touching_chamfer.py; a line per step,
# and exit 1 on a failure.
import math
import sys

import FreeCAD as App
import Part

V = App.Vector
R = 0.5
failed = []


def stop(what):
    print("FAIL " + what, flush=True)
    sys.exit(1)


def part():
    return Part.makeBox(40, 30, 20).cut(Part.makeCylinder(4, 22, V(20, 9, -1)))


def name_of(shape, kind, test):
    found = [i for i, s in enumerate(getattr(shape, kind + "s"), 1) if test(s)]
    if len(found) != 1:
        stop("picked %d %ss" % (len(found), kind))
    return "%s%d" % (kind, found[0])


def straight(e, a, b):
    """e is the straight edge from a to b, either way."""
    if e.Curve.TypeId != "Part::GeomLine" or len(e.Vertexes) != 2:
        return False
    p, q = e.Vertexes[0].Point, e.Vertexes[1].Point
    return (p.distanceToPoint(a) < 1e-6 and q.distanceToPoint(b) < 1e-6) or (
        p.distanceToPoint(b) < 1e-6 and q.distanceToPoint(a) < 1e-6
    )


def lies_on(shape, size):
    """The fillet between the top face and the chamfer of that size: its axis along x."""
    point = V(10, size + R * (math.sqrt(2) - 1), 20 - R)
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId == "Part::GeomCylinder" and abs(s.Radius - R) < 1e-6:
            if abs(abs(s.Axis.dot(V(1, 0, 0))) - 1) < 1e-6:
                if (point - s.Center).cross(s.Axis).Length < 1e-5:
                    return True
    return False


def walk(sizes):
    doc = App.newDocument("Walk", hidden=True, temp=True)
    base = doc.addObject("Part::Feature", "Base")
    base.Shape = part()
    body = doc.addObject("PartDesign::Body", "Body")
    body.BaseFeature = base
    doc.recompute()
    chamfer = body.newObject("PartDesign::Chamfer", "Chamfer")
    front = name_of(base.Shape, "Edge", lambda e: straight(e, V(0, 0, 20), V(40, 0, 20)))
    chamfer.Base = (body.Group[0], [front])
    chamfer.Size = sizes[0]
    doc.recompute()
    if not chamfer.isValid():
        stop("no chamfer at the first size %g (%s)" % (sizes[0], chamfer.getStatusString()))
    shape = chamfer.Shape
    right = 24000 - 16 * math.pi * 20 - sizes[0] ** 2 / 2 * 40
    if not shape.isValid() or abs(shape.Volume - right) > 1e-6:
        stop(
            "the chamfer at %g: valid %s, volume %.6f for %.6f"
            % (sizes[0], shape.isValid(), shape.Volume, right)
        )
    edge = name_of(shape, "Edge", lambda e: straight(e, V(0, sizes[0], 20), V(20, sizes[0], 20)))
    print(
        "PASS the chamfer at %g is made, its line in two pieces; the fillet goes on %s"
        % (sizes[0], edge)
    )
    fillet = body.newObject("PartDesign::Fillet", "Fillet")
    fillet.Base = (chamfer, [edge])
    fillet.Radius = R
    doc.recompute()
    for step, size in enumerate(sizes):
        if step:
            chamfer.Size = size
            doc.recompute()
        right = 24000 - 16 * math.pi * 20 - size**2 / 2 * 40
        if not chamfer.isValid():
            state, good = "the chamfer gives no answer (%s)" % chamfer.getStatusString(), False
        elif not chamfer.Shape.isValid() or abs(chamfer.Shape.Volume - right) > 1e-6:
            state, good = (
                "the chamfer is wrong: volume %.6f for %.6f" % (chamfer.Shape.Volume, right),
                False,
            )
        elif not fillet.isValid():
            state, good = (
                "the fillet gives no answer and says so (%s)" % fillet.getStatusString(),
                True,
            )
        elif fillet.Shape.isNull() or not fillet.Shape.isValid():
            state, good = "the fillet gives no valid shape and does not say so", False
        elif lies_on(fillet.Shape, size):
            state, good = "the fillet lies on its line", True
        else:
            state, good = "the fillet is valid and NOT on its line", False
        print(
            "%s step %d, chamfer %g: %s" % ("PASS" if good else "FAIL", step, size, state),
            flush=True,
        )
        if not good:
            failed.append((step, size))
    App.closeDocument(doc.Name)


walk([5, 4.999, 5, 4.999, 5])
print("fillet_after_touching_chamfer: %s" % ("OK" if not failed else "%d FAILED" % len(failed)))
if failed:
    sys.exit(1)
