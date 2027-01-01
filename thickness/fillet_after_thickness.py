# fillet_after_thickness.py -- in the program: a fillet on an edge of the hollow, the wall changed
# under it (README.md, sec 136).
#
# A box 20 x 14 x 10 with its four bottom edges rounded 2, in a PartDesign body; a Thickness, the
# top open; a Fillet of 0.05 on one edge of the hollow. The wall goes from under the round's radius
# to the radius and over it and back. At 2 the rounds shrink to the hollow's bottom edges, which
# the kernel makes by sewing the offsets of the flats (BRepOffset_MakeOffset, fix level 5); the
# fillet finds its edge again by the names the Thickness gives, and after every change it must
# either lie on the edge it was put on or say that it lost it. Lying elsewhere, or on nothing
# without saying so, fails.
#
#   upright  the edge where two walls of the hollow meet: there at every wall
#   bottom   the hollow's bottom edge along x: there from a wall of 2 on; under 2 a round of
#            2 - wall lies there between two edges
#
# Run with the program's console: FreeCADCmd fillet_after_thickness.py; a line per step, and
# exit 1 on a failure.
import sys

import FreeCAD as App
import Part

V = App.Vector
R = 0.05  # under the hollow's own round at a wall of 1.9, which is 0.1
failed = []


def stop(what):
    print("FAIL " + what, flush=True)
    sys.exit(1)


def part():
    box = Part.makeBox(20, 14, 10)
    low = [e for e in box.Edges if all(abs(v.Point.z) < 1e-9 for v in e.Vertexes)]
    return box.makeFillet(2, low)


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


def upright(w):
    # under a wall of 2 the hollow's own round, of 2 - wall, begins at the height 2
    return lambda e: straight(e, V(w, w, max(w, 2)), V(w, w, 10))


def bottom(w):
    return lambda e: straight(e, V(w, w, w), V(20 - w, w, w))


def axis_of(which, w):
    """A point and the direction of the axis of the fillet on that edge at the wall w."""
    if which == "upright":
        return V(w + R, w + R, 5), V(0, 0, 1)
    return V(10, w + R, w + R), V(1, 0, 0)


def lies_on(shape, which, w):
    point, direction = axis_of(which, w)
    for f in shape.Faces:
        s = f.Surface
        if s.TypeId == "Part::GeomCylinder" and abs(s.Radius - R) < 1e-6:
            if abs(abs(s.Axis.dot(direction)) - 1) < 1e-6:
                if (point - s.Center).cross(s.Axis).Length < 1e-5:
                    return True
    return False


def walk(which, walls):
    doc = App.newDocument("Walk", hidden=True, temp=True)
    base = doc.addObject("Part::Feature", "Base")
    base.Shape = part()
    body = doc.addObject("PartDesign::Body", "Body")
    body.BaseFeature = base
    doc.recompute()
    wall = doc.getObject("Body").newObject("PartDesign::Thickness", "Thickness")
    top = name_of(
        base.Shape,
        "Face",
        lambda f: f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - 10) < 1e-9,
    )
    wall.Base = (body.Group[0], [top])
    wall.Value = walls[0]
    wall.Reversed = True
    doc.recompute()
    if not wall.isValid():
        stop("no thickness at the first wall %g" % walls[0])
    edge = name_of(wall.Shape, "Edge", (upright if which == "upright" else bottom)(walls[0]))
    fillet = body.newObject("PartDesign::Fillet", "Fillet")
    fillet.Base = (wall, [edge])
    fillet.Radius = R
    doc.recompute()
    for step, w in enumerate(walls):
        if step:
            wall.Value = w
            doc.recompute()
        if not wall.isValid():
            state, right = "the thickness gives no answer", False
        elif not fillet.isValid():
            state, right = (
                "the fillet gives no answer and says so (%s)" % fillet.getStatusString(),
                True,
            )
        elif fillet.Shape.isNull() or not fillet.Shape.isValid():
            state, right = "the fillet gives no valid shape and does not say so", False
        elif lies_on(fillet.Shape, which, w):
            state, right = "the fillet lies on its edge", True
        else:
            state, right = "the fillet is valid and NOT on its edge", False
        print(
            "%s %s, step %d, wall %g: %s" % ("PASS" if right else "FAIL", which, step, w, state),
            flush=True,
        )
        if not right:
            failed.append((which, step, w))
    App.closeDocument(doc.Name)


walk("upright", [1.9, 2, 2.1, 2, 1.9])
walk("bottom", [2, 2.1, 2, 1.9, 2])
print("fillet_after_thickness: %s" % ("OK" if not failed else "%d FAILED" % len(failed)))
if failed:
    sys.exit(1)
